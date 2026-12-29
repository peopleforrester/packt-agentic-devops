# ABOUTME: Sends A2A requests through the generated route to the pinned kagent agent image: the route
# ABOUTME: strips its prefix, and a request's X-Request-ID reaches request.id on the agent's spans.
#
# Checked on 2026-12-29 at kagent v0.10.0 (packt-agentic-devops#145). The Go runtime, which an Agent
# gets when it names none, answers JSON-RPC on any path and its card at the root alone. The Python
# runtime answers 404 to both under a prefix.
#
# The Go runtime records no request header on its spans (packt-agentic-devops#154), so the gateway
# puts the identifier in tracestate, which every span of the agent's trace carries, and the collector
# copies it to request.id. The gateway policy and the collector processor here are the shipped ones.
#
# This needs rootless podman and the network: the agent and collector images come from GHCR (92 MB and
# about 100 MB) and the gateway from cr.agentgateway.dev (103 MB). scripts/run-network-tests.sh runs it; the Test command does not.
import json
import os
import socket
import subprocess
import time
import urllib.request
import uuid

import pytest
import yaml

from conftest import REPO_ROOT
from test_agent_service_skeleton import PARAMETERS, render_agent_service

READY_SECONDS = 60
SPAN_SECONDS = 30
CARD = "/.well-known/agent-card.json"
CARD_NAME = PARAMETERS["name"].replace("-", "_")
# A2A's code for a task that does not exist. Only the agent's own handler gives it, and no model is
# needed to get it.
TASK_NOT_FOUND = -32001


def _podman(*args, timeout=60):
    result = subprocess.run(["podman", *args], capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, f"podman {' '.join(args)} failed:\n{result.stdout}{result.stderr}"
    return result.stdout.strip()


def _platform(*path):
    with open(os.path.join(REPO_ROOT, "solution", "platform", *path)) as fh:
        return yaml.safe_load(fh)


def _pinned(name):
    with open(os.path.join(REPO_ROOT, "components.yaml")) as fh:
        components = yaml.safe_load(fh)["components"]
    (version,) = [c["app_version"] for c in components if c["name"] == name]
    return version


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _gateway_route(rule, port):
    """The generated HTTPRoute rule in agentgateway's own config, with the agent on a local port."""
    (match,) = rule["matches"]
    assert match["path"]["type"] == "PathPrefix"
    route = {
        "matches": [{"path": {"pathPrefix": match["path"]["value"]}}],
        "backends": [{"host": f"127.0.0.1:{port}"}],
    }
    for rewrite in rule.get("filters", []):
        path = rewrite["urlRewrite"]["path"]
        assert (rewrite["type"], path["type"]) == ("URLRewrite", "ReplacePrefixMatch")
        route["policies"] = {"urlRewrite": {"path": {"prefix": path["replacePrefixMatch"]}}}
    return route


def _request_id_policy():
    """The shipped request-id policy in agentgateway's own config, as policies on the listener."""
    spec = _platform("2-ai-plane", "agentgateway-runtime", "manifests", "request-id-policy.yaml")["spec"]
    (target,) = spec["targetRefs"]
    assert (target["kind"], target["name"]) == ("Gateway", "agentgateway-proxy")
    (entry,) = spec["traffic"]["transformation"]["conditional"]
    headers = {h["name"]: h["value"] for h in entry["policy"]["request"]["set"]}
    return {"transformations": {"conditional": [
        {"condition": entry["condition"], "request": {"set": headers}},
    ]}}


def _collector_config(port):
    """The shipped collector's own span processors, between an OTLP port and a file."""
    config = _platform("1-foundation", "opentelemetry-collector", "application.yaml")
    config = config["spec"]["source"]["helm"]["valuesObject"]["config"]
    transforms = [name for name in config["service"]["pipelines"]["traces"]["processors"]
                  if name.startswith("transform/")]
    return {
        "receivers": {"otlp": {"protocols": {"grpc": {"endpoint": f"127.0.0.1:{port}"}}}},
        "processors": {name: config["processors"][name] for name in transforms},
        "exporters": {"file": {"path": "/out/spans.json", "flush_interval": "200ms"}},
        "service": {"telemetry": {"metrics": {"level": "none"}}, "pipelines": {"traces": {
            "receivers": ["otlp"], "processors": transforms, "exporters": ["file"],
        }}},
    }


@pytest.fixture(scope="module")
def addresses(tmp_path_factory):
    """Start the agent, the gateway and the collector.

    Return the address of the first two with the route's prefix on it, and the file of spans.
    """
    work = tmp_path_factory.mktemp("route")
    work.chmod(0o755)
    route = yaml.safe_load(
        (render_agent_service(work / "service") / "manifests" / "httproute.yaml").read_text()
    )
    (rule,) = route["spec"]["rules"]
    agent_port, port, otlp, admin, stats, ready = (_free_port() for _ in range(6))

    # What kagent's controller writes for an Agent. The model is never called.
    config = work / "config"
    config.mkdir()
    config.chmod(0o755)
    (config / "config.json").write_text(json.dumps({
        "model": {"type": "openai", "model": "unused", "base_url": "http://127.0.0.1:9/v1"},
        "description": PARAMETERS["description"], "instruction": PARAMETERS["systemMessage"],
    }))
    (config / "agent-card.json").write_text(json.dumps({
        "name": CARD_NAME, "description": PARAMETERS["description"], "version": "",
        "url": f"http://{PARAMETERS['name']}.kagent:8080", "protocolVersion": "0.3",
        "capabilities": {}, "skills": [],
        "defaultInputModes": ["text"], "defaultOutputModes": ["text"],
    }))
    gateway = work / "gateway.yaml"
    gateway.write_text(yaml.safe_dump({
        "config": {"adminAddr": f"127.0.0.1:{admin}", "statsAddr": f"127.0.0.1:{stats}",
                   "readinessAddr": f"127.0.0.1:{ready}"},
        # What audit-policy.yaml gives the Gateway: a trace for every request.
        "frontendPolicies": {"tracing": {
            "host": f"127.0.0.1:{otlp}", "protocol": "grpc", "randomSampling": "true",
        }},
        "binds": [{"port": port, "listeners": [{
            "policies": _request_id_policy(), "routes": [_gateway_route(rule, agent_port)],
        }]}],
    }))
    collector = work / "collector.yaml"
    collector.write_text(yaml.safe_dump(_collector_config(otlp)))
    for path in (*config.iterdir(), gateway, collector):
        path.chmod(0o644)
    # The collector writes as its own user.
    out = work / "out"
    out.mkdir()
    spans = out / "spans.json"
    spans.touch()
    spans.chmod(0o666)
    out.chmod(0o755)

    # The chart tags the agent image with its own version, which has no leading v.
    agent_image = f"ghcr.io/kagent-dev/kagent/golang-adk:{_pinned('kagent').removeprefix('v')}"
    gateway_image = f"cr.agentgateway.dev/agentgateway:{_pinned('agentgateway')}"
    collector_image = (
        "ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector-k8s:"
        + _pinned("opentelemetry-collector")
    )
    for image in (agent_image, gateway_image, collector_image):
        if subprocess.run(["podman", "image", "exists", image]).returncode != 0:
            _podman("pull", "--quiet", image, timeout=600)
    started = []
    try:
        started.append(_podman(
            "run", "--detach", "--network=host", f"--volume={collector}:/collector.yaml:ro",
            f"--volume={out}:/out", collector_image, "--config=/collector.yaml",
        ))
        started.append(_podman(
            "run", "--detach", "--network=host", "--env=OPENAI_API_KEY=unused",
            f"--env=KAGENT_NAME={PARAMETERS['name']}", "--env=KAGENT_NAMESPACE=kagent",
            "--env=OTEL_TRACING_ENABLED=true", "--env=OTEL_BSP_SCHEDULE_DELAY=200",
            f"--env=OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://127.0.0.1:{otlp}",
            f"--volume={config}:/config:ro", agent_image,
            "--host", "127.0.0.1", "--port", str(agent_port),
        ))
        started.append(_podman(
            "run", "--detach", "--network=host", f"--volume={gateway}:/config.yaml:ro",
            gateway_image, "-f", "/config.yaml",
        ))
        deadline = time.monotonic() + READY_SECONDS
        for container, listening in zip(started, (otlp, agent_port, port)):
            while True:
                try:
                    socket.create_connection(("127.0.0.1", listening), timeout=2).close()
                    break
                except OSError:
                    assert time.monotonic() < deadline, _podman("logs", container)
                    time.sleep(0.2)
        prefix = rule["matches"][0]["path"]["value"]
        yield {"gateway": f"http://127.0.0.1:{port}{prefix}",
               "agent": f"http://127.0.0.1:{agent_port}{prefix}", "spans": spans}
    finally:
        for container in started:
            _podman("rm", "--force", "--time=0", container)


def _ask(url, body=None, headers=None):
    request = urllib.request.Request(
        url, data=body and json.dumps(body).encode(),
        headers={"content-type": "application/json", **(headers or {})},
    )
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)


def test_the_route_reaches_the_agents_card(addresses):
    """An A2A client reads the card before it calls the agent."""
    assert _ask(addresses["gateway"] + CARD).get("name") == CARD_NAME


def test_the_route_reaches_the_agents_a2a_endpoint(addresses):
    reply = _ask(addresses["gateway"], {
        "jsonrpc": "2.0", "id": "1", "method": "tasks/get", "params": {"id": "no-such-task"},
    })
    assert reply["error"]["code"] == TASK_NOT_FOUND, reply


def test_the_agent_does_not_serve_its_card_under_the_prefix(addresses):
    """The reason for the rewrite. If a later kagent passes the prefix through, this fails first."""
    assert "name" not in _ask(addresses["agent"] + CARD)


def _attribute(span, name):
    return {a["key"]: a["value"].get("stringValue") for a in span["attributes"]}.get(name)


def _agent_spans(addresses, headers):
    """Send one message and return the agent's spans of its trace, by name.

    The agent's server span records the user agent, so a unique one finds the trace. The agent has
    no model to call and the turn fails, but its spans are exported all the same.
    """
    sender = uuid.uuid4().hex
    _ask(addresses["gateway"], {
        "jsonrpc": "2.0", "id": "1", "method": "message/send", "params": {"message": {
            "kind": "message", "messageId": sender, "role": "user",
            "parts": [{"kind": "text", "text": "List pods in kagent."}],
        }},
    }, {"User-Agent": sender, **headers})
    deadline = time.monotonic() + SPAN_SECONDS
    while True:
        spans = []
        # The last line may still be being written.
        for line in addresses["spans"].read_text().split("\n")[:-1]:
            for group in json.loads(line)["resourceSpans"]:
                resource = {a["key"]: a["value"].get("stringValue") for a in group["resource"]["attributes"]}
                # The name the book's Tempo query uses. The agent sends incident_triage, and the
                # collector's transform/agent_name turns it back.
                if resource.get("service.name") != PARAMETERS["name"]:
                    continue
                spans += [span for scope in group["scopeSpans"] for span in scope["spans"]]
        # The server span ends last, so the others are there once it is.
        for server in spans:
            if _attribute(server, "user_agent.original") == sender:
                return {s["name"]: s for s in spans if s["traceId"] == server["traceId"]}
        assert time.monotonic() < deadline, f"no server span for {sender} among {len(spans)} spans"
        time.sleep(0.2)


def test_a_request_id_reaches_every_span_of_the_agent(addresses):
    """The book searches Tempo for span.request.id with the X-Request-ID it sent."""
    request_id = str(uuid.uuid4())
    spans = _agent_spans(addresses, {"X-Request-ID": request_id})
    assert spans.keys() >= {"POST /", "invocation"}, sorted(spans)
    assert {_attribute(span, "request.id") for span in spans.values()} == {request_id}


@pytest.mark.parametrize("sent, tracestate, recorded", [
    ("4f9c", "request-id=4f9c,vendor=abc", "4f9c"),
    (None, "vendor=abc", None),
    ("a=b,c", "vendor=abc", None),
])
def test_the_callers_own_tracestate_survives(addresses, sent, tracestate, recorded):
    """W3C allows no comma or equals sign in a value, and one bad entry voids the whole header."""
    headers = {"tracestate": "vendor=abc"} | ({"X-Request-ID": sent} if sent else {})
    span = _agent_spans(addresses, headers)["POST /"]
    assert span["traceState"] == tracestate
    assert _attribute(span, "request.id") == recorded
