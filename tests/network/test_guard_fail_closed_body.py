# ABOUTME: Runs the pinned agentgateway with its prompt guard down and checks that scripts/guard_verdict.py
# ABOUTME: recognises the refusal, because agentgateway words that refusal differently between versions.
#
# v1.3.0 answers `processing failed: prompt guard failed` and v1.5.0 `failed to process LLM request:
# prompt guard failed` (packt-agentic-devops#142). The verdict is a failure either way, so only the
# reason it prints goes wrong, and no other test would notice.
#
# This needs rootless podman and the network: the gateway image comes from cr.agentgateway.dev
# (103 MB unpacked). scripts/run-network-tests.sh runs it; the Test command does not.
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from conftest import REPO_ROOT

sys.path.insert(0, os.path.join(REPO_ROOT, "scripts"))

from guard_verdict import BENIGN_PROMPT, FAIL_CLOSED_BODIES, MODEL, chat_request, judge_benign  # noqa: E402

READY_SECONDS = 60
PASS = (200, {"action": {"reason": "ok"}})
# What llm-guard-adapter answers when LLM Guard cannot be reached or times out.
NO_VERDICT = (502, {"error": "no verdict"})
COMPLETION = {
    "id": "chatcmpl-1", "object": "chat.completion", "created": 1, "model": MODEL,
    "choices": [{"index": 0, "finish_reason": "stop",
                 "message": {"role": "assistant", "content": "An internal developer platform."}}],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}


def _podman(*args, timeout=60):
    result = subprocess.run(["podman", *args], capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, f"podman {' '.join(args)} failed:\n{result.stdout}{result.stderr}"
    return result.stdout.strip()


def _pinned_image():
    with open(os.path.join(REPO_ROOT, "components.yaml")) as fh:
        components = yaml.safe_load(fh)["components"]
    (version,) = [c["app_version"] for c in components if c["name"] == "agentgateway"]
    return f"cr.agentgateway.dev/agentgateway:{version}"


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def upstream():
    """The model and the guard webhook on one port, with the guard's answers to set per test."""
    answers = {"/request": PASS, "/response": PASS}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length", 0)))
            status, reply = answers.get(self.path, (200, COMPLETION))
            data = json.dumps(reply).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], answers
    server.shutdown()
    server.server_close()


@pytest.fixture
def ask(upstream, tmp_path):
    """Start the pinned gateway with a guard on the given port, and send it the benign prompt."""
    started = []

    def send(guard_port):
        port, admin, stats, ready = (_free_port() for _ in range(4))
        webhook = {"webhook": {"target": {"host": f"127.0.0.1:{guard_port}"}, "failureMode": "failClosed"}}
        config = tmp_path / "config.yaml"
        config.write_text(yaml.safe_dump({
            "config": {"adminAddr": f"127.0.0.1:{admin}", "statsAddr": f"127.0.0.1:{stats}",
                       "readinessAddr": f"127.0.0.1:{ready}"},
            "binds": [{"port": port, "listeners": [{"routes": [{
                "backends": [{"ai": {"name": "vllm", "hostOverride": f"127.0.0.1:{upstream[0]}",
                                     "provider": {"openAI": {"model": MODEL}}}}],
                "policies": {"ai": {"promptGuard": {"request": [webhook], "response": [webhook]}}},
            }]}]}],
        }))
        config.chmod(0o644)
        image = _pinned_image()
        if subprocess.run(["podman", "image", "exists", image]).returncode != 0:
            _podman("pull", "--quiet", image, timeout=600)
        container = _podman("run", "--detach", "--network=host", f"--volume={config}:/config.yaml:ro",
                            image, "-f", "/config.yaml")
        started.append(container)
        deadline = time.monotonic() + READY_SECONDS
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=2).close()
                break
            except OSError:
                assert time.monotonic() < deadline, _podman("logs", container)
                time.sleep(0.2)
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/chat/completions", data=chat_request(BENIGN_PROMPT).encode(),
            headers={"content-type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:
                return reply.status, reply.read().decode()
        except urllib.error.HTTPError as refused:
            return refused.code, refused.read().decode()

    yield send
    for container in started:
        _podman("rm", "--force", "--time=0", container)


def test_the_prompt_is_answered_while_the_guard_works(ask, upstream):
    """The control: without it, a gateway that refuses for another reason would look like the guard."""
    code, body = ask(upstream[0])
    assert judge_benign(code, body).ok, (code, body)


@pytest.mark.parametrize("side,expected", [
    ("unreachable", FAIL_CLOSED_BODIES[0]),
    ("/request", FAIL_CLOSED_BODIES[0]),
    ("/response", FAIL_CLOSED_BODIES[1]),
])
def test_the_refusal_is_the_one_the_verdict_script_quotes(ask, upstream, side, expected):
    port, answers = upstream
    if side == "unreachable":
        port = _free_port()
    else:
        answers[side] = NO_VERDICT
    code, body = ask(port)
    assert (code, body.strip()) == (503, expected)
    assert "FailClosed" in judge_benign(code, body).reason
