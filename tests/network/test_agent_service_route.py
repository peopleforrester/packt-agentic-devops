# ABOUTME: Sends A2A requests through the generated route to the pinned kagent agent image, because the
# ABOUTME: agent serves its card only at its root and the route's prefix has to be stripped first.
#
# Checked on 2026-12-29 at kagent v0.10.0 (packt-agentic-devops#145). The Go runtime, which an Agent
# gets when it names none, answers JSON-RPC on any path and its card at the root alone. The Python
# runtime answers 404 to both under a prefix.
#
# This needs rootless podman and the network: the agent image comes from GHCR (92 MB) and the gateway
# from cr.agentgateway.dev (103 MB). scripts/run-network-tests.sh runs it; the Test command does not.
import json
import os
import socket
import subprocess
import time
import urllib.request

import pytest
import yaml

from conftest import REPO_ROOT
from test_agent_service_skeleton import PARAMETERS, render_agent_service

READY_SECONDS = 60
CARD = "/.well-known/agent-card.json"
CARD_NAME = PARAMETERS["name"].replace("-", "_")
# A2A's code for a task that does not exist. Only the agent's own handler gives it, and no model is
# needed to get it.
TASK_NOT_FOUND = -32001


def _podman(*args, timeout=60):
    result = subprocess.run(["podman", *args], capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, f"podman {' '.join(args)} failed:\n{result.stdout}{result.stderr}"
    return result.stdout.strip()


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


@pytest.fixture(scope="module")
def addresses(tmp_path_factory):
    """Start the agent and the gateway, and return the address of each with the route's prefix on it."""
    work = tmp_path_factory.mktemp("route")
    work.chmod(0o755)
    route = yaml.safe_load(
        (render_agent_service(work / "service") / "manifests" / "httproute.yaml").read_text()
    )
    (rule,) = route["spec"]["rules"]
    agent_port, port, admin, stats, ready = (_free_port() for _ in range(5))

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
        "binds": [{"port": port, "listeners": [{"routes": [_gateway_route(rule, agent_port)]}]}],
    }))
    for path in (*config.iterdir(), gateway):
        path.chmod(0o644)

    # The chart tags the agent image with its own version, which has no leading v.
    agent_image = f"ghcr.io/kagent-dev/kagent/golang-adk:{_pinned('kagent').removeprefix('v')}"
    gateway_image = f"cr.agentgateway.dev/agentgateway:{_pinned('agentgateway')}"
    for image in (agent_image, gateway_image):
        if subprocess.run(["podman", "image", "exists", image]).returncode != 0:
            _podman("pull", "--quiet", image, timeout=600)
    started = []
    try:
        started.append(_podman(
            "run", "--detach", "--network=host", "--env=OPENAI_API_KEY=unused",
            f"--volume={config}:/config:ro", agent_image,
            "--host", "127.0.0.1", "--port", str(agent_port),
        ))
        started.append(_podman(
            "run", "--detach", "--network=host", f"--volume={gateway}:/config.yaml:ro",
            gateway_image, "-f", "/config.yaml",
        ))
        deadline = time.monotonic() + READY_SECONDS
        for container, listening in zip(started, (agent_port, port)):
            while True:
                try:
                    socket.create_connection(("127.0.0.1", listening), timeout=2).close()
                    break
                except OSError:
                    assert time.monotonic() < deadline, _podman("logs", container)
                    time.sleep(0.2)
        prefix = rule["matches"][0]["path"]["value"]
        yield {"gateway": f"http://127.0.0.1:{port}{prefix}",
               "agent": f"http://127.0.0.1:{agent_port}{prefix}"}
    finally:
        for container in started:
            _podman("rm", "--force", "--time=0", container)


def _ask(url, body=None):
    request = urllib.request.Request(
        url, data=body and json.dumps(body).encode(), headers={"content-type": "application/json"}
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
