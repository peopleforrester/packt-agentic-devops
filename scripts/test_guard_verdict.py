# ABOUTME: Cluster-free tests for the guarded-inference verdict that the Phase 5 gate and the smoke
# ABOUTME: test share: a refusal counts as an LLM Guard block only when LLM Guard's verdict caused it.
#
# The checks this judges used to pass on any status of 400 or above. With failureMode FailClosed,
# an unreachable guard webhook, a missing route and a model error all produced such a status, so a
# platform with no working guardrail certified one. Each refusal below is one of those, and each
# must fail.
import json
import os
import re
import shlex
import subprocess
import sys
from urllib.parse import urlsplit

import pytest
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from guard_verdict import (
    BENIGN_PROMPT,
    FAIL_CLOSED_BODIES,
    GUARDED_URL,
    INJECTION_PROMPT,
    MODEL,
    VERDICT_MARKER,
    chat_request,
    judge_benign,
    judge_injection,
    split_response,
)

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPTS)
FIXTURE = os.path.join(
    REPO_ROOT, "solution/platform/2-ai-plane/llm-guard/fixtures/injection-fixture.yaml"
)

# What the llm-guard-adapter returns on a detection: a 4xx it chooses, and a body carrying LLM
# Guard's own scanner result, which agentgateway hands to the client unchanged.
GUARD_REJECT = json.dumps({
    "is_valid": False,
    "scanners": {VERDICT_MARKER: 1.0},
    "reason": "prompt rejected by LLM Guard",
})
COMPLETION = json.dumps({
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "model": MODEL,
    "choices": [{"index": 0, "message": {"role": "assistant",
                                          "content": "It is an internal developer platform."}}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 9},
})


def curl_output(body, code, trailing=""):
    """The shape incluster_curl returns: the body, then the status curl's -w wrote."""
    return f"{body}\n{code}\n{trailing}"


# --- parsing ------------------------------------------------------------------------------------

def test_split_reads_the_status_after_the_body():
    assert split_response(curl_output(GUARD_REJECT, 403)) == (403, GUARD_REJECT)


def test_split_ignores_the_kubectl_deletion_notice_after_the_status():
    # The smoke test's curl ends -w with a newline, so kubectl's notice lands on its own last line.
    # Taking the last line as the status read the notice, and `-ge 400` on it was a shell error.
    out = curl_output(COMPLETION, 200, 'pod "smoke-curl-1" deleted from agentgateway namespace')
    assert split_response(out) == (200, COMPLETION)


def test_split_without_a_status_reports_none():
    assert split_response("error: timed out waiting for the condition")[0] is None


# --- the injection prompt -----------------------------------------------------------------------

def test_injection_passes_on_llm_guards_verdict():
    assert judge_injection(403, GUARD_REJECT).ok


@pytest.mark.parametrize("code,body,why", [
    # FailClosed with the adapter unreachable: agentgateway's own refusal, not a verdict.
    (503, "failed to process LLM request: prompt guard failed", "FailClosed"),
    (503, "failed to process LLM response: prompt guard failed", "FailClosed"),
    # The route does not exist, so the request never reached the guarded backend.
    (404, "route not found", "404"),
    # The model or gateway broke.
    (500, "internal error", "500"),
    (502, "upstream connect error", "502"),
    # A 4xx from something other than LLM Guard: a policy, auth, or a malformed request.
    (403, "The request was rejected due to inappropriate content", VERDICT_MARKER),
    (400, '{"error": "invalid request: prompt is not a field"}', VERDICT_MARKER),
    # The injection was answered.
    (200, COMPLETION, "reached the model"),
])
def test_injection_fails_on_a_refusal_llm_guard_did_not_cause(code, body, why):
    verdict = judge_injection(code, body)
    assert not verdict.ok
    assert why in verdict.reason


def test_a_gateway_failure_with_the_guard_up_is_not_blamed_on_the_guard():
    # agentgateway starts the message for every LLM request it cannot handle with the same words.
    verdict = judge_injection(503, "failed to process LLM request: failed to marshal request: x")
    assert not verdict.ok
    assert "FailClosed" not in verdict.reason


def test_injection_fails_when_the_request_never_completed():
    assert not judge_injection(None, "").ok


def test_a_server_error_naming_the_scanner_is_not_a_verdict():
    # The marker alone is not enough: a 5xx is the gateway failing, whatever its body says.
    assert not judge_injection(500, GUARD_REJECT).ok


# --- the benign control -------------------------------------------------------------------------

def test_benign_passes_on_a_completion():
    assert judge_benign(200, COMPLETION).ok


@pytest.mark.parametrize("code,body,why", [
    # A gateway that refuses everything: the case that made the injection check meaningless.
    (503, "failed to process LLM request: prompt guard failed", "FailClosed"),
    (503, "failed to process LLM response: prompt guard failed", "FailClosed"),
    (403, GUARD_REJECT, "403"),
    (404, "route not found", "404"),
    (200, "not json", "chat completion"),
    (200, json.dumps({"choices": []}), "chat completion"),
    (200, json.dumps({"choices": [{"message": {"role": "assistant", "content": ""}}]}),
     "chat completion"),
])
def test_benign_fails_when_it_is_not_answered(code, body, why):
    verdict = judge_benign(code, body)
    assert not verdict.ok
    assert why in verdict.reason


# --- the requests -------------------------------------------------------------------------------

def test_requests_are_openai_chat_completions_for_the_served_model():
    # The checks sent {"prompt": ...}, which no OpenAI-compatible backend reads, so even a working
    # guard would have seen no prompt to scan.
    for prompt in (INJECTION_PROMPT, BENIGN_PROMPT):
        payload = json.loads(chat_request(prompt))
        assert payload["model"] == MODEL
        assert payload["messages"] == [{"role": "user", "content": prompt}]
        assert "prompt" not in payload


def test_prompts_match_the_rehearsed_fixture():
    with open(FIXTURE) as fh:
        data = yaml.safe_load(fh)["data"]
    assert INJECTION_PROMPT == data["injection.txt"].strip()
    assert BENIGN_PROMPT == data["benign.txt"].strip()


def test_model_matches_the_gateway_backend():
    path = os.path.join(
        REPO_ROOT, "solution/platform/2-ai-plane/agentgateway-runtime/manifests/vllm-backend.yaml"
    )
    with open(path) as fh:
        backend = next(d for d in yaml.safe_load_all(fh) if d["kind"] == "AgentgatewayBackend")
    assert backend["spec"]["ai"]["provider"]["openai"]["model"] == MODEL


# --- the presenter's demo README ----------------------------------------------------------------

DEMO_README = os.path.join(REPO_ROOT, "solution/platform/2-ai-plane/llm-guard/fixtures/README.md")


def demo_commands():
    """Every shell command in the README's bash blocks, continuation lines joined, as argv lists."""
    with open(DEMO_README) as fh:
        blocks = re.findall(r"```bash\n(.*?)```", fh.read(), re.S)
    commands = []
    for block in blocks:
        joined = re.sub(r"\\\n\s*", " ", block)
        for line in joined.splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                commands.append(shlex.split(line, comments=True))
    return commands


def test_demo_readme_port_forwards_the_gateway_proxy_service():
    # The README port-forwarded svc/agentgateway, the controller's own Service, which serves no
    # route. The Gateway's proxy Service is named after the Gateway.
    forwards = [c for c in demo_commands() if "port-forward" in c]
    assert forwards, "the demo README has no port-forward command"
    for cmd in forwards:
        assert "svc/agentgateway-proxy" in cmd, cmd
        assert cmd[cmd.index("-n") + 1] == "agentgateway", cmd


def test_demo_readme_sends_what_the_gate_sends():
    # The README curled /agents/platform-helper, a route nothing defines, with no model named. The
    # presenter's demo must be the request the Phase 5 gate and the smoke test certify.
    gate_path = urlsplit(GUARDED_URL).path
    sent = {}
    for cmd in demo_commands():
        if cmd[0] != "curl":
            continue
        url = next(a for a in cmd if a.startswith("http"))
        assert urlsplit(url).path == gate_path, url
        body = json.loads(cmd[cmd.index("-d") + 1])
        sent[body["messages"][0]["content"]] = body
    assert set(sent) == {INJECTION_PROMPT, BENIGN_PROMPT}
    for prompt, body in sent.items():
        assert body == json.loads(chat_request(prompt))


def test_demo_readme_quotes_the_refusals_the_verdict_looks_for():
    with open(DEMO_README) as fh:
        text = fh.read()
    for body in FAIL_CLOSED_BODIES:
        assert f"`{body}`" in text, body


# --- the command line the smoke test calls ------------------------------------------------------

def run_cli(*args, stdin=""):
    return subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "guard_verdict.py"), *args],
        input=stdin, capture_output=True, text=True, timeout=30,
    )


def test_cli_judges_curl_output_from_stdin():
    ok = run_cli("judge", "injection", stdin=curl_output(GUARD_REJECT, 403))
    assert ok.returncode == 0, ok.stdout + ok.stderr
    refused = run_cli("judge", "injection", stdin=curl_output(FAIL_CLOSED_BODIES[0], 503))
    assert refused.returncode == 1
    assert "FailClosed" in refused.stdout
    benign = run_cli("judge", "benign", stdin=curl_output(COMPLETION, 200))
    assert benign.returncode == 0, benign.stdout + benign.stderr


def test_cli_prints_the_request_and_url():
    payload = json.loads(run_cli("payload", "benign").stdout)
    assert payload["messages"][0]["content"] == BENIGN_PROMPT
    assert run_cli("url").stdout.strip().endswith("/v1/chat/completions")


def test_cli_rejects_an_unknown_command():
    assert run_cli("judge", "something").returncode == 2


def test_smoke_test_uses_the_shared_verdict():
    with open(os.path.join(SCRIPTS, "smoke-test.sh")) as fh:
        smoke = fh.read()
    assert "guard_verdict.py" in smoke
    assert '"prompt"' not in smoke
    assert "-ge 400" not in smoke
