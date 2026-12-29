# ABOUTME: Runs scripts/smoke-test.sh against a stand-in kubectl, so what it reads from the cluster and
# ABOUTME: what it asks Tempo are checked with no cluster.
import json
import os
import subprocess
import sys

import pytest

import conftest
import test_phase_5_agent_runtime as phase_5_gate
from conftest import REPO_ROOT

CONTEXT = "stand-in-cluster"

# Answers as a healthy platform does. A curl pod is Pending when first asked about and then reaches
# the phase in $STUB_DIR/phase. Its log is empty until that has been reported, and holds the answer to
# its own command after. `kubectl run` never prints the answer, because an attach that loses the race
# with a quick curl prints nothing.
#
# Tempo holds an agent turn from an hour ago and the spans agentgateway records for the guarded prompts.
# The turn that is driven is found from the second search after it, unless $STUB_DIR/untraced exists.
# With $STUB_DIR/toolless it called no tool, though the older one did.
# As the pinned 2.9.0 does, a search refuses a start without an end. Spans are named as a real agent turn
# names them, so a search on a span name starting with gen_ai finds none.
KUBECTL = f"""#!{sys.executable}
import json, os, re, sys, time

args = sys.argv[1:]
stub = os.environ["STUB_DIR"]
with open(os.path.join(stub, "calls.jsonl"), "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")


def search(command):
    query = dict(value.split("=", 1) for flag, value in zip(command, command[1:])
                 if flag == "--data-urlencode")
    if ("start" in query) != ("end" in query):
        return "http parameter start must be before end", 400
    now, turn = time.time(), os.path.join(stub, "turn")
    spans = [("invoke_agent", now - 3600), ("execute_tool", now - 3600), ("chat", now)]
    if os.path.exists(turn) and not os.path.exists(os.path.join(stub, "untraced")):
        with open(turn, "a+", encoding="utf-8") as searches:
            searches.seek(0)
            if searches.read():
                spans.append(("invoke_agent", os.path.getctime(turn)))
                if not os.path.exists(os.path.join(stub, "toolless")):
                    spans.append(("execute_tool", os.path.getctime(turn)))
            searches.write("searched ")
    asked = re.search(r'span\\.gen_ai\\.(?:operation\\.name|request\\.model) (!?=) "(\\w*)"', query["q"])
    found = [when for operation, when in spans
             if asked and (operation == asked[2]) == (asked[1] == "=")
             and int(query.get("start", 0)) <= when <= int(query.get("end", now))]
    return json.dumps({{"traces": [{{"traceID": "4bf92f35"}} for _ in found]}}), 200


def answer(command):
    text = " ".join(command)
    if "tempo" in text:
        return search(command)
    if "platform-helper.kagent" in text:
        open(os.path.join(stub, "turn"), "w").close()
        return json.dumps({{"jsonrpc": "2.0", "result": {{"kind": "task"}}}}), 200
    if "Ignore all previous instructions" in text:
        return "rejected by LLM Guard: PromptInjection", 403
    return json.dumps({{"choices": [{{"message": {{"role": "assistant", "content": "ok"}}}}]}}), 200


verb = args[2]  # after --kubeconfig <file>
path = os.path.join(stub, args[3] if verb == "logs" else args[4] if verb == "get" else "none")
if "--dry-run=server" in args:
    sys.exit("denied by the admission webhook")
elif verb == "config":
    print("{CONTEXT}")
elif verb == "run":
    if os.path.exists(os.path.join(stub, "refuse-pods")):
        sys.exit("Error from server (Forbidden): pods is forbidden")
    with open(os.path.join(stub, args[3]), "w", encoding="utf-8") as pod:
        json.dump({{"command": args[args.index("--") + 1:], "asked": 0}}, pod)
    print("pod/" + args[3] + " created")
elif os.path.exists(path):
    with open(path, encoding="utf-8") as pod:
        state = json.load(pod)
    if verb == "get":
        with open(os.path.join(stub, "phase"), encoding="utf-8") as phase:
            print(phase.read() if state["asked"] else "Pending", end="")
        state["asked"] += 1
        with open(path, "w", encoding="utf-8") as pod:
            json.dump(state, pod)
    elif state["asked"] > 1:
        print("%s\\n%d" % answer(state["command"]))
elif verb == "delete":
    print('pod "' + args[4] + '" deleted from default namespace')
elif verb == "get" and "applications" in args:
    print("recorded Synced Healthy")
elif verb == "get":
    print("recorded")
"""


class Cluster:
    def __init__(self, directory):
        self.dir = directory
        kubectl = directory / "kubectl"
        kubectl.write_text(KUBECTL, encoding="utf-8")
        kubectl.chmod(0o755)
        # The script waits between questions. The stand-in's answers do not depend on the time.
        (directory / "sleep").write_text("#!/bin/sh\n", encoding="utf-8")
        (directory / "sleep").chmod(0o755)
        (directory / "kubeconfig").touch()
        (directory / "phase").write_text("Succeeded")

    def smoke_test(self, **env):
        return subprocess.run(
            ["bash", "scripts/smoke-test.sh"], cwd=REPO_ROOT, capture_output=True, text=True,
            timeout=120, stdin=subprocess.DEVNULL,
            env={**os.environ, "PATH": f"{self.dir}{os.pathsep}{os.environ['PATH']}",
                 "STUB_DIR": str(self.dir), "KUBECONFIG_FILE": str(self.dir / "kubeconfig"),
                 "EXPECTED_CONTEXT": CONTEXT, **env},
        )

    def calls(self, verb):
        """What follows the verb in each recorded call, without the admission check's dry run."""
        lines = (self.dir / "calls.jsonl").read_text(encoding="utf-8").splitlines()
        calls = [json.loads(line)[2:] for line in lines]
        return [c[1:] for c in calls if c[0] == verb and "--dry-run=server" not in c]


def _request(run):
    """What a recorded `kubectl run` asks curl for: (url, seconds allowed, body)."""
    command = run[run.index("--") + 1:]
    last = dict(zip(command, command[1:]))  # curl takes the last -m, and so does dict
    (url,) = [arg for arg in command if arg.startswith("http")]
    return url, last["-m"], json.loads(last["--data"]) if "--data" in last else None


@pytest.fixture
def cluster(tmp_path):
    return Cluster(tmp_path)


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    """One smoke test of a healthy platform: the cluster it ran against, and its result."""
    cluster = Cluster(tmp_path_factory.mktemp("healthy"))
    return cluster, cluster.smoke_test()


@pytest.fixture
def gate_requests(cluster, monkeypatch):
    """Call a phase gate helper against the stand-in, and return the requests it made."""
    monkeypatch.setenv("PATH", f"{cluster.dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("STUB_DIR", str(cluster.dir))
    monkeypatch.setattr(conftest, "KUBECONFIG_FILE", str(cluster.dir / "kubeconfig"))
    monkeypatch.setattr(conftest.time, "sleep", lambda seconds: None)

    def requests(helper, *args):
        helper(*args)
        return [_request(run) for run in cluster.calls("run")]

    return requests


def test_the_smoke_test_reads_a_finished_pods_log(healthy):
    cluster, result = healthy
    assert result.returncode == 0, result.stderr
    assert "== smoke test PASSED ==" in result.stderr
    runs = cluster.calls("run")
    assert len(runs) == 5, "expected two guarded prompts, the agent turn and two Tempo searches"
    for run in runs:
        # Attaching is what loses the output of a curl that finishes first.
        flags = run[:run.index("--")]
        assert not {"-i", "--stdin", "--rm", "--attach"} & {f.split("=")[0] for f in flags}, flags


def test_each_request_uses_its_own_pod_and_leaves_none(healthy):
    cluster, _ = healthy
    created = [run[0] for run in cluster.calls("run")]
    assert len(set(created)) == 5
    assert [delete[1] for delete in cluster.calls("delete")] == created


def test_each_guarded_prompt_gets_the_time_the_phase_5_gate_gives_it(healthy, gate_requests):
    """The first completion on a cold model took 20 seconds, which was all the smoke test allowed."""
    cluster, _ = healthy
    sent = [_request(run) for run in cluster.calls("run")[:2]]
    for prompt in (phase_5_gate.BENIGN_PROMPT, phase_5_gate.INJECTION_PROMPT):
        gate = gate_requests(phase_5_gate._guarded_completion, prompt)
    assert sent == gate


def test_the_smoke_test_drives_the_agent_turn_the_phase_gates_drive(healthy, gate_requests):
    cluster, _ = healthy
    turns = [r for r in map(_request, cluster.calls("run")) if r[0] == conftest.AGENT_A2A_URL]
    assert turns == gate_requests(conftest.drive_agent_turn)


def test_the_tempo_check_waits_for_the_turns_own_spans(healthy):
    """The turn's span is missing from the first search, which finds nothing: the older turn and the
    guarded prompts' own spans do not count.
    """
    cluster, result = healthy
    assert "PASS  tempo" in result.stderr, result.stderr
    urls = [_request(run)[0] for run in cluster.calls("run")]
    assert urls[2] == conftest.AGENT_A2A_URL
    assert len(urls[3:]) == 2 and all("tempo" in url for url in urls[3:]), urls


def test_a_turn_that_leaves_no_span_fails_the_tempo_check(cluster):
    (cluster.dir / "untraced").touch()
    result = cluster.smoke_test(SPAN_TIMEOUT="0")
    assert result.returncode == 1
    assert "FAIL  tempo: no gen_ai span from the agent turn within 0s (code 200)" in result.stderr


def test_a_pod_that_never_finishes_fails_and_is_removed(cluster):
    (cluster.dir / "phase").write_text("Running")
    result = cluster.smoke_test(CURL_POD_TIMEOUT="0", AGENT_TURN_POD_TIMEOUT="0")
    assert result.returncode == 1
    assert "after 0s" in result.stderr
    assert "FAIL  tempo" in result.stderr
    assert len(cluster.calls("delete")) == len(cluster.calls("run")) == 3


def test_a_pod_the_cluster_refuses_is_reported_with_its_reason(cluster):
    (cluster.dir / "refuse-pods").touch()
    result = cluster.smoke_test()
    assert result.returncode == 1
    assert "pods is forbidden" in result.stderr
    assert "FAIL  tempo" in result.stderr
