# ABOUTME: Shared pytest helpers for the phase gate tests. All cluster access goes
# ABOUTME: through an explicit kubeconfig and a context guard, never the shared default.
import glob
import json
import os
import re
import subprocess
import time
import uuid

import pytest

KUBECONFIG_FILE = os.environ.get("KUBECONFIG_FILE", "")
EXPECTED_CONTEXT = os.environ.get("EXPECTED_CONTEXT", "")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "integration: needs a fully built cluster and in-cluster traffic"
    )


def loose_module_versions(root, required):
    """Name each registry module in a Terraform root that is not given as one exact version.

    `required` is a module the root must declare, so a block this cannot read fails the check
    instead of passing unseen.
    """
    blocks = {}
    for path in glob.glob(os.path.join(root, "*.tf")):
        with open(path, encoding="utf-8") as f:
            blocks.update(re.findall(r'^module "([\w-]+)" \{\n(.*?)^\}', f.read(), re.M | re.S))
    assert blocks, f"no module block found in {root}"
    assert required in blocks, f"module {required} not found in {root}"
    loose = {}
    for name, body in blocks.items():
        if re.search(r'^  source\s*=\s*"\.\.?/', body, re.M):
            continue
        version = re.search(r'^  version\s*=\s*"([^"]*)"', body, re.M)
        if not (version and re.fullmatch(r"\d+\.\d+\.\d+", version[1])):
            loose[name] = version and version[1]
    return loose


def _run(args, timeout=60):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def needs_cluster():
    # Fails, never skips: a phase gate run with no cluster must not exit 0. The Test command keeps
    # these files out of collection instead (scripts/run-tests.sh).
    if not KUBECONFIG_FILE:
        pytest.fail(
            "KUBECONFIG_FILE is not set. The phase gate tests need a live cluster: run them with "
            "scripts/run-e2e-tests.sh after setting KUBECONFIG_FILE and EXPECTED_CONTEXT "
            "(tests/README.md). The cluster-free suite is bash scripts/run-tests.sh.",
            pytrace=False,
        )


@pytest.fixture(scope="session", autouse=True)
def _guard_context():
    # Verify we are pointed at the expected cluster before any test touches it.
    if not KUBECONFIG_FILE:
        return
    res = _run(["kubectl", "--kubeconfig", KUBECONFIG_FILE, "config", "current-context"])
    ctx = res.stdout.strip()
    if EXPECTED_CONTEXT and EXPECTED_CONTEXT not in ctx:
        pytest.exit(
            f"ABORT: context '{ctx}' does not match EXPECTED_CONTEXT '{EXPECTED_CONTEXT}'",
            returncode=2,
        )


def kubectl(*args, check=True, timeout=60):
    """Run kubectl bound to the explicit kubeconfig. Fails if none is set."""
    needs_cluster()
    res = _run(["kubectl", "--kubeconfig", KUBECONFIG_FILE, *args], timeout=timeout)
    if check and res.returncode != 0:
        raise AssertionError(f"kubectl {' '.join(args)} failed: {res.stderr.strip()}")
    return res


def get_json(*args):
    return json.loads(kubectl(*args, "-o", "json").stdout)


def app_status(name):
    obj = get_json("get", "application", name, "-n", "argocd")
    status = obj.get("status", {})
    return (
        status.get("sync", {}).get("status"),
        status.get("health", {}).get("status"),
    )


def assert_apps_healthy(*names):
    bad = []
    for name in names:
        sync, health = app_status(name)
        if sync != "Synced" or health != "Healthy":
            bad.append(f"{name}={sync}/{health}")
    assert not bad, "not Synced/Healthy: " + ", ".join(bad)


def crd_established(name):
    obj = get_json("get", "crd", name)
    conds = obj.get("status", {}).get("conditions", [])
    return any(c.get("type") == "Established" and c.get("status") == "True" for c in conds)


def incluster_curl(url, *curl_args, ns="default", timeout=120):
    """One-shot in-cluster curl. Returns the pod's log: the body, then a trailing http code.

    The pod runs detached and its log is read once it has finished. `kubectl run --rm -i` attaches
    to the pod instead, and a curl that finishes quickly races that attach. On 2026-12-29 one check
    got an empty body that way and another got a body with something after it, from endpoints that
    were fine.
    """
    pod = f"phasetest-curl-{uuid.uuid4().hex[:8]}"
    kubectl(
        "run", pod, "-n", ns, "--restart=Never",
        "--image=ghcr.io/peopleforrester/curl:8.11.0", "--command", "--",
        "curl", "-sS", "-m", "30", "-w", "\\n%{http_code}", *curl_args, url,
    )
    try:
        deadline = time.monotonic() + timeout
        phase = ""
        while phase not in ("Succeeded", "Failed"):
            if time.monotonic() > deadline:
                raise AssertionError(f"curl pod {pod} for {url} was still {phase} after {timeout}s")
            time.sleep(1)
            phase = kubectl(
                "get", "pod", pod, "-n", ns, "-o", "jsonpath={.status.phase}"
            ).stdout.strip()
        return kubectl("logs", pod, "-n", ns).stdout.rstrip("\n")
    finally:
        kubectl("delete", "pod", pod, "-n", ns, "--wait=false", check=False)


# The A2A endpoint of the reference agent. kagent creates one Service per Agent, named after the
# agent, on 8080.
AGENT_A2A_URL = "http://platform-helper.kagent.svc:8080/"


def _a2a_message(text, message_id):
    return json.dumps({
        "jsonrpc": "2.0",
        "id": message_id,
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": message_id,
                "kind": "message",
                "parts": [{"kind": "text", "text": text}],
            }
        },
    })


def drive_agent_turn():
    """Ask the reference agent to use its echo tool once.

    The text is lower case because the prompt guard scans the tool's answer too, and LLM Guard's
    classifier calls "Echo: TRACE-PROBE" an injection. It passes "Echo: trace-probe".
    """
    return incluster_curl(
        AGENT_A2A_URL,
        "-X", "POST", "-H", "Content-Type: application/json",
        "--data", _a2a_message("Call the echo tool with text trace-probe.", "m-trace-probe"),
        "-m", "240", ns="kagent", timeout=300,
    )


def search_traces(query, start):
    """Ask Tempo for the traces that match a TraceQL query and are no older than `start`, in epoch
    seconds. Tempo refuses a start without an end. An hour ahead covers a slow local clock.
    """
    return incluster_curl(
        "http://tempo.observability.svc:3200/api/search",
        "--get", "--data-urlencode", f"q={query}",
        "--data-urlencode", f"start={start}", "--data-urlencode", f"end={start + 3600}",
        ns="observability",
    )


@pytest.fixture(scope="session")
def agent_traffic():
    """Drive one real agent turn, wait for its spans to reach Tempo, and return when it started.

    Trace assertions used to read whatever happened to be in Tempo already, so they passed or
    failed on how recently somebody had poked the agent. On 2026-09-17 the same assertions passed
    at 22:40 and failed at 23:20 with nothing about the platform having changed. A reader running
    the suite on a freshly built cluster would have seen a red trace test and concluded the
    observability plane was broken.

    A test that asserts on telemetry has to produce the telemetry. This asks the agent to use a
    tool, so the turn generates the agent span, the model span and the tool span together.

    The wait is for the agent's own operation, because agentgateway records a gen_ai span for each
    guarded prompt the Phase 5 gate sends first. A test that searches Tempo passes the returned
    start to search_traces, so that an earlier turn's trace does not count.
    """
    start = int(time.time())
    drive_agent_turn()

    deadline = time.time() + 120
    while time.time() < deadline:
        found = search_traces('{ span.gen_ai.operation.name = "invoke_agent" }', start)
        if "traceID" in found:
            return start
        time.sleep(10)

    pytest.fail(
        "drove an agent turn but no invoke_agent span from it reached Tempo within 120s. Agent "
        "tracing is off by default in the kagent chart; check OTEL_TRACING_ENABLED on the agent pod "
        f"before suspecting the collector or Tempo. Tempo's last answer: {found}"
    )
