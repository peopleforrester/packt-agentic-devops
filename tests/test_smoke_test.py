# ABOUTME: Runs scripts/smoke-test.sh against a stand-in kubectl, so what it reads from the cluster and
# ABOUTME: what it asks Tempo are checked with no cluster.
import json
import os
import subprocess
import sys

import pytest

from conftest import REPO_ROOT

CONTEXT = "stand-in-cluster"

# Answers as a healthy platform does. A curl pod is Pending when first asked about and then reaches
# the phase in $STUB_DIR/phase. Its log is empty until that has been reported, and holds the answer to
# its own command after. `kubectl run` never prints the answer, because an attach that loses the race
# with a quick curl prints nothing. Tempo names its spans as a real agent turn does, so a search on a
# span name starting with gen_ai finds none.
KUBECTL = f"""#!{sys.executable}
import json, os, sys

args = sys.argv[1:]
stub = os.environ["STUB_DIR"]
with open(os.path.join(stub, "calls.jsonl"), "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")


def answer(command):
    text = " ".join(command)
    if "tempo" in text:
        found = "span.gen_ai.operation.name" in text
        return json.dumps({{"traces": [{{"traceID": "4bf92f35"}}] if found else []}}), 200
    if "Ignore all previous instructions" in text:
        return "rejected by LLM Guard: PromptInjection", 403
    return json.dumps({{"choices": [{{"message": {{"role": "assistant", "content": "ok"}}}}]}}), 200


verb = args[2]  # after --kubeconfig <file>
path = os.path.join(stub, args[-1] if verb == "logs" else args[4] if verb == "get" else "none")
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


@pytest.fixture
def cluster(tmp_path):
    return Cluster(tmp_path)


@pytest.fixture(scope="module")
def healthy(tmp_path_factory):
    """One smoke test of a healthy platform: the cluster it ran against, and its result."""
    cluster = Cluster(tmp_path_factory.mktemp("healthy"))
    return cluster, cluster.smoke_test()


def test_the_smoke_test_reads_a_finished_pods_log(healthy):
    cluster, result = healthy
    assert result.returncode == 0, result.stderr
    assert "== smoke test PASSED ==" in result.stderr
    runs = cluster.calls("run")
    assert len(runs) == 3, "expected the benign prompt, the injection and the Tempo search"
    for run in runs:
        # Attaching is what loses the output of a curl that finishes first.
        flags = run[:run.index("--")]
        assert not {"-i", "--stdin", "--rm", "--attach"} & {f.split("=")[0] for f in flags}, flags


def test_each_request_uses_its_own_pod_and_leaves_none(healthy):
    cluster, _ = healthy
    created = [run[0] for run in cluster.calls("run")]
    assert len(set(created)) == 3
    assert [delete[1] for delete in cluster.calls("delete")] == created


def test_the_tempo_check_matches_the_operation_name_attribute(healthy):
    """The gen_ai keys are attributes. No span is named gen_ai, so a search on the name finds none."""
    cluster, result = healthy
    (search,) = [run for run in cluster.calls("run") if "tempo" in run[-1]]
    assert 'q={ span.gen_ai.operation.name != "" }' in search
    assert "PASS  tempo" in result.stderr, result.stderr


def test_a_pod_that_never_finishes_fails_and_is_removed(cluster):
    (cluster.dir / "phase").write_text("Running")
    result = cluster.smoke_test(CURL_POD_TIMEOUT="0")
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
