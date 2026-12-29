# ABOUTME: Runs the live check of the publisher's patched tree with recorded cloud tools: every check runs,
# ABOUTME: a failed or skipped one fails the run, and the cluster is removed whichever step stops it.
#
# The script is run for real through its entry point. What reaches AWS, a cluster or the network is
# replaced by a recorder first on PATH, as tests/test_gateway_trace_link_check.py does, and so are the
# publisher's own scripts, which are not in this checkout. The recorder answers from a small file of
# cloud state, so a destroy that never ran shows up as a cluster that is still listed. Git is real,
# except that the clone is a small repository built here and `git am` commits the patch's name.
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

import pytest

from conftest import REPO_ROOT

SCRIPT = os.path.join(REPO_ROOT, "scripts", "provision", "live-check", "publisher-book-print.sh")
PATCHES_README = os.path.join(REPO_ROOT, "publisher-patches", "README.md")
CLUSTER = "adwc-book-print"
PROFILE = "accen-dev"
PUBLISHER_SHA = "1131e55eb8b4aed627fda4a7f6cfe6a0da581ee9"
# The run's own load balancer, and one in another VPC of the same AWS account, which is shared.
LOAD_BALANCER = "loadbalancer/recorded"
SOMEONE_ELSES = {"loadbalancer/someone-elses": "vpc-someone-elses"}
AUDIT_TEST = "tests/test_phase_8_governance.py::test_loki_has_attributable_agent_tool_invocations"

# Every check the run reports, in order, with the test file a gate runs.
GATES = {
    "phase-1": "tests/test_phase_1_foundation.py",
    "phase-2": "tests/test_phase_2_observability.py",
    "phase-3": "tests/test_phase_3_portal.py",
    "phase-4": "tests/test_phase_4_ai_gateway.py",
    "phase-5": "tests/test_phase_5_agent_runtime.py",
    "phase-6": "tests/test_phase_6_model_serving.py",
    "golden-path": "tests/test_golden_path.py",
    "request-trace": "tests/test_observability.py",
    "phase-7": "tests/test_phase_7_self_service.py",
    "phase-8-audit": AUDIT_TEST,
}
CHECKS = [
    "platform-foundation-applications", "phase-1", "phase-2", "phase-3", "alertmanager-claim",
    "gitea-seed-job", "platform-ai-plane-applications", "phase-4", "phase-5", "phase-6",
    "page-135-route", "platform-self-service-applications", "applicationset-token",
    "golden-path-form", "golden-path", "invoke-agent", "policy-reports", "request-trace", "phase-7",
    "ship-audit", "phase-8-audit",
]
# The publisher's scripts the run calls. Each stands in the clone as a call to the recorder.
PUBLISHER_SCRIPTS = (
    "provision/cluster-facts.sh", "provision/seed-gitea.sh", "scripts/ship-audit-to-loki.sh",
    "tests/invoke_agent.sh", ".claude/hooks/audit.sh",
)

RECORDER = f"""#!{sys.executable} -IS
import json, os, sys, time

tool, args = os.path.basename(sys.argv[0]), sys.argv[1:]
root, fail = os.environ["RECORDER_DIR"], os.environ.get("RECORDER_FAIL", "")

def record(name, value):
    with open(os.path.join(root, name), "a") as log:
        log.write(value.replace("\\n", " ") + "\\n")

def save():
    with open(os.path.join(root, "cloud.json"), "w") as f:
        json.dump(state, f)

def after(flag):
    return args[args.index(flag) + 1] if flag in args else ""

def our_load_balancers():
    return [arn for arn, vpc in state["load_balancers"].items() if vpc == "vpc-recorded"]

def forwarding():
    path = os.path.join(root, "forwards")
    for _ in range(500):
        if os.path.exists(path) and any(os.path.exists("/proc/" + pid) for pid in open(path).read().split()):
            return True
        time.sleep(0.02)
    return False

with open(os.path.join(root, "cloud.json")) as f:
    state = json.load(f)
record("calls", " ".join([tool, *args]))
if tool not in ("aws", "git", "curl", "ss"):
    record("contexts", json.dumps([tool, os.environ.get("KUBECONFIG"), os.environ.get("AWS_PROFILE")]))

if tool == "git":
    real = os.environ["REAL_GIT"]
    if args[0] == "clone":
        if fail == "clone":
            sys.exit("fatal: unable to access")
        import shutil
        shutil.copytree(os.path.join(root, "publisher"), args[-1], symlinks=True)
    elif args == ["rev-parse", "HEAD"]:
        print("0" * 40 if fail == "moved" else "{PUBLISHER_SHA}")
    elif args[0] == "am":
        if fail == "am":
            sys.exit("error: patch failed")
        assert os.path.isfile(args[-1]), args[-1]
        os.execv(real, ["git", "commit", "--quiet", "--allow-empty", "-m", os.path.basename(args[-1])])
    else:
        os.execv(real, ["git", *args])
elif tool == "ss" and fail == "ss":
    sys.exit("Cannot open netlink socket")
elif tool == "ss" and fail.startswith("listener:") and args[-1].endswith(":3000"):
    print("LISTEN 0 4096 " + fail.split(":", 1)[1] + ":3000 0.0.0.0:*")
elif tool == "terraform":
    path = next((a.split("=", 1)[1] for a in args if a.startswith("-state=")), None)
    if "init" in args and fail == "init":
        sys.exit(1)
    elif "apply" in args:
        open(path, "w").write("{{}}")
        state.update(cluster=True, volume=True, log_group=True)
        save()
        sys.exit(1 if fail == "apply" else 0)
    elif "destroy" in args:
        if fail == "destroy":
            sys.exit(1)
        state["cluster"] = False
        save()
        if (state["groups"] or our_load_balancers()) and "-target=module.eks" not in args:
            sys.exit("DependencyViolation: the vpc has dependencies and cannot be deleted")
    elif "list" in args and state["cluster"]:
        print("module.eks.aws_eks_cluster.this[0]")
elif tool == "aws":
    if fail.startswith("unanswered:") and fail.split(":")[1] in args and not state["cluster"]:
        sys.exit("ExpiredToken")
    if fail.startswith("delete-") and fail in args:
        sys.exit("OperationNotPermitted")
    if "list-clusters" in args and state["cluster"]:
        print("{CLUSTER}")
    elif "update-kubeconfig" in args:
        open(after("--kubeconfig"), "w").write("recorded")
    elif "cluster.endpoint" in args:
        print("https://endpoint")
    elif "cluster.resourcesVpcConfig.vpcId" in args:
        print("vpc-recorded")
    elif "describe-security-groups" in args and state["groups"]:
        print("sg-recorded")
    elif "delete-security-group" in args:
        state["groups"] = state["cluster"]
        save()
    elif "describe-load-balancers" in args:
        query = after("--query")
        print("\\t".join(arn for arn, vpc in state["load_balancers"].items()
                        if "VpcId==" not in query or "VpcId=='" + vpc + "'" in query))
    elif "delete-load-balancer" in args:
        del state["load_balancers"][after("--load-balancer-arn")]
        save()
    elif "describe-volumes" in args and state["volume"]:
        print("vol-recorded")
    elif "delete-volume" in args:
        state["volume"] = False
        save()
    elif "describe-log-groups" in args and state["log_group"]:
        print("/aws/eks/{CLUSTER}/cluster")
    elif "delete-log-group" in args:
        state["log_group"] = False
        save()
elif tool == "helm":
    if "upgrade" in args and fail == "argocd":
        sys.exit("Error: context deadline exceeded")
    print("v4.3.0")
elif tool == "kubectl":
    if "view" in args:
        print("https://other" if fail == "endpoint" else "https://endpoint")
    elif "delete" in args and "gateways.gateway.networking.k8s.io" in args:
        # The controller removes a deleted Gateway's load balancer, while there is a cluster to run it.
        if state["cluster"] and fail not in ("controller", "delete-load-balancer"):
            for arn in our_load_balancers():
                del state["load_balancers"][arn]
            save()
    elif "port-forward" in args:
        record("forwards", str(os.getpid()))
        time.sleep(0 if fail == "forward" else 60)
    elif "run" in args and "route-check" in args:
        with open(os.path.join(root, "calls")) as log:
            asked = sum(" run route-check " in line for line in log)
        if fail == "output-lost" or (fail == "output-lost-once" and asked == 1):
            sys.exit(print('pod "route-check" deleted from kagent namespace'))
        print("upstream connect error" if fail == "page-135-route" else
              '{{"object":"list","data":[{{"id":"qwen3-1.7b","object":"model"}}]}}pod "route-check" deleted')
    elif "application" in args:
        out_of_sync = fail == args[args.index("application") + 1] + "-applications"
        print(json.dumps({{"status": {{"health": {{"status": "Healthy"}},
                                     "sync": {{"status": "OutOfSync" if out_of_sync else "Synced"}},
                                     "operationState": {{"phase": "Succeeded"}}}}}}))
    elif "policyreport" in args:
        with open(os.path.join(root, "calls")) as log:
            restarted = any(" delete pod " in line for line in log)
        silent = fail == "policy-reports" or (fail == "reports-silent" and not restarted)
        kind = "Pod" if silent else "Agent"
        print(json.dumps({{"items": [{{"scope": {{"kind": kind, "name": "incident-triage"}}}}]}}))
    elif "pvc" in args:
        print(json.dumps({{"items": [
            {{"metadata": {{"name": "prometheus-x"}}, "spec": {{"storageClassName": "gp3"}}, "status": {{"phase": "Bound"}}}},
            {{"metadata": {{"name": "alertmanager-x"}}, "spec": {{"storageClassName": "gp3"}},
             "status": {{"phase": "Pending" if fail == "alertmanager-claim" else "Bound"}}}}]}}))
    elif "job" in args:
        tag = "8.11.0" if fail == "gitea-seed-job" else "8.12.1"
        print(json.dumps({{"status": {{"succeeded": 1}}, "spec": {{"template": {{"spec": {{
            "containers": [{{"image": "ghcr.io/peopleforrester/curl:" + tag}}]}}}}}}}}))
    elif "applicationset" in args:
        broken = fail == "applicationset-token"
        print(json.dumps({{"spec": {{"generators": [{{"scmProvider": {{"gitea": {{"tokenRef": {{
            "secretName": "gitea-token", "key": "token"}}}}}}}}]}}, "status": {{"conditions": [
            {{"type": "ErrorOccurred", "status": "True" if broken else "False"}},
            {{"type": "ParametersGenerated", "status": "False" if broken else "True"}}]}}}}))
    elif "secret" in args:
        print(json.dumps({{"data": {{"token": "cmVjb3JkZWQ="}}}}))
elif tool == "curl":
    # Like a real one, this answers only once the port-forward it asks is up.
    if "/dev/null" in args and (fail == "forward" or not forwarding()):
        sys.exit(7)
    if "POST" in args:
        print('{{"errors":[{{"message":"requires property"}}]}}' if fail == "refused" else '{{"id":"task-1"}}')
    elif args[-1].endswith("/task-1"):
        print(json.dumps({{"status": "failed" if fail == "golden-path-form" else "completed"}}))
    elif args[-1].endswith("/events"):
        print('[{{"body":{{"message":"publish:gitea failed"}}}}]')
elif tool == "uv":
    if "--collect-only" in args:
        sys.exit("ImportError" if fail == "collect" else 0)
    report = next(a.split("=", 1)[1] for a in args if a.startswith("--junitxml="))
    name = os.path.basename(report)[:-len(".xml")]
    outcome = {{name: "<failure/>", "skip": "<skipped/>"}}.get(fail, "")
    cases = "" if fail == "empty:" + name else '<testcase name="test_recorded">' + outcome + "</testcase>"
    open(report, "w").write("<testsuites><testsuite>" + cases + "</testsuite></testsuites>")
    sys.exit(1 if fail == name else 0)
elif tool == "seed-gitea.sh" and fail != "seed-gitea":
    # The load balancer controller arrives with the platform and makes a load balancer and its groups.
    state["groups"] = True
    state["load_balancers"]["{LOAD_BALANCER}"] = "vpc-recorded"
    save()
elif tool == "invoke_agent.sh" and fail == "hang":
    time.sleep(60)
elif tool == "audit.sh":
    record("audited", sys.stdin.read())
elif {{"cluster-facts.sh": "cluster-facts", "seed-gitea.sh": "seed-gitea", "ship-audit-to-loki.sh": "ship-audit",
      "invoke_agent.sh": "invoke-agent"}}.get(tool, tool) == fail:
    sys.exit(1)
"""

APPLICATION = "kind: Application\nmetadata:\n  name: {}\n"
CONFTEST = '''GOLDEN_PATH_PARAMETERS = {
    "name": "incident-triage",
    "systemMessage": (
        "Summarize symptoms "
        "and recommend the next human check."
    ),
}
'''


def _publisher_tree(directory, bin_dir, git):
    """A repository with the paths the script uses, committed, so the local commit is a real one."""
    files = {
        "components.yaml": "components:\n  - name: argo-cd\n    chart_version: 9.5.22\n",
        "provision/main.tf": "",
        "tests/conftest.py": CONFTEST,
        "solution/platform/0-bootstrap/argocd-values.yaml": "",
        "solution/platform/1-foundation/loki/application.yaml": APPLICATION.format("loki"),
        "solution/platform/2-ai-plane/vllm/application.yaml": APPLICATION.format("vllm"),
        "solution/platform/3-self-service/applicationset.yaml": "",
        ".gitignore": "*.tfstate\n",
    }
    for name in PUBLISHER_SCRIPTS:
        files[name] = f'#!/usr/bin/env bash\nexec "{bin_dir}/{os.path.basename(name)}" "$@"\n'
    for name, text in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755 if name.endswith(".sh") else 0o644)
    identity = ["-c", "user.name=recorded", "-c", "user.email=recorded@example.invalid"]
    for args in (["init", "--quiet"], ["add", "."], [*identity, "commit", "--quiet", "-m", "main"]):
        subprocess.run([git, *args], cwd=directory, check=True)


class Run:
    def __init__(self, directory):
        self.dir = directory
        self.work = directory / "work"
        self.evidence = directory / "evidence"
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        recorder = bin_dir / "recorder"
        recorder.write_text(RECORDER, encoding="utf-8")
        recorder.chmod(0o755)
        tools = ("terraform", "aws", "helm", "kubectl", "uv", "git", "curl", "ss")
        for tool in (*tools, *map(os.path.basename, PUBLISHER_SCRIPTS)):
            (bin_dir / tool).symlink_to(recorder)
        git = shutil.which("git")
        _publisher_tree(directory / "publisher", bin_dir, git)
        self.cloud(cluster=False)
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                    "RECORDER_DIR": str(directory), "REAL_GIT": git, "LIVE_CHECK_DIR": str(self.work),
                    "LIVE_CHECK_EVIDENCE_DIR": str(self.evidence), "LIVE_CHECK_POLL_SECONDS": "0",
                    "LIVE_CHECK_WAIT_MINUTES": "0"}

    def cloud(self, cluster):
        (self.dir / "cloud.json").write_text(
            json.dumps({"cluster": cluster, "volume": False, "log_group": False, "groups": False,
                        "load_balancers": SOMEONE_ELSES}))

    def state(self):
        return json.loads((self.dir / "cloud.json").read_text())

    def __call__(self, *args, fail=""):
        return subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, timeout=60,
                              stdin=subprocess.DEVNULL, env={**self.env, "RECORDER_FAIL": fail})

    def lines(self, name):
        path = self.dir / name
        return path.read_text().splitlines() if path.exists() else []

    def calls(self, *words):
        return [line for line in self.lines("calls") if all(w in line.split() for w in words)]


@pytest.fixture
def check(tmp_path):
    return Run(tmp_path)


def _assert_nothing_left(check):
    assert check.state() == {"cluster": False, "volume": False, "log_group": False, "groups": False,
                             "load_balancers": SOMEONE_ELSES}
    assert not check.work.exists(), "the Terraform state is only dropped once nothing is left"


def _assert_nothing_built(check):
    assert not check.calls("terraform", "apply") and not check.calls("terraform", "destroy")


def _verdicts(result):
    return dict(reversed(line.split(" ", 1)) for line in result.stdout.splitlines()
                if line.startswith(("PASS ", "FAIL ")))


def test_a_passing_run_makes_every_check_and_leaves_nothing(check):
    result = check("run")
    assert result.returncode == 0, result.stderr
    assert _verdicts(result) == dict.fromkeys(CHECKS, "PASS")
    assert list(_verdicts(result)) == CHECKS
    _assert_nothing_left(check)

    ran = [line.split()[-1] for line in check.calls("uv") if "--junitxml" in line]
    assert ran == list(GATES.values())
    # The two addresses the book prints: no port on page 135, and page 195's port-forward.
    route, = check.calls("kubectl", "route-check")
    assert "--image=curlimages/curl:8.12.1" in route
    assert "http://agentgateway-proxy.agentgateway.svc/v1/models" in route
    assert check.calls("kubectl", "port-forward", "svc/agentgateway-proxy", "8080:80")


def test_it_applies_the_readmes_series_in_order_and_prints_what_it_tested(check):
    result = check("run")
    with open(PATCHES_README, encoding="utf-8") as f:
        series = re.search(r"^```series\n(.*?)^```$", f.read(), re.M | re.S)[1].split()
    applied = [os.path.basename(line.split()[-1]) for line in check.calls("git", "am")]
    assert applied == series
    assert f"publisher sha: {PUBLISHER_SHA}" in result.stdout
    # Read from the fixture, whose files the recorded patches leave alone.
    tree = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], cwd=check.dir / "publisher", check=True,
                          capture_output=True, text=True).stdout.strip()
    assert re.search(rf"^tested tree: +{tree}$", result.stdout, re.M), result.stdout


def test_it_takes_the_readers_path_and_none_of_the_publishers_teardown(check):
    assert check("run").returncode == 0
    steps = ["terraform apply", "cluster-facts.sh", "git commit", "helm upgrade", "seed-gitea.sh"]
    seen = [next((s for s in steps if line.startswith(s.split()[0]) and s.split()[-1] in line), None)
            for line in check.lines("calls")]
    assert [s for s in seen if s] == steps
    assert not [line for line in check.lines("calls") if "destroy.sh" in line]


def test_the_form_carries_the_publishers_values(check):
    assert check("run").returncode == 0
    posted, = check.calls("curl", "POST")
    body = json.loads(re.search(r"-d (\{.*\}) http", posted)[1])
    assert body["templateRef"] == "template:default/agent-service"
    assert body["values"] == {
        "name": "incident-triage",
        "systemMessage": "Summarize symptoms and recommend the next human check.",
        "repoUrl": "gitea-http.gitea.svc:3000?owner=agents&repo=incident-triage",
    }


def test_the_audit_lines_it_ships_are_the_calls_it_made(check):
    assert check("run").returncode == 0
    lines = [json.loads(line) for line in check.lines("audited")]
    commands = [line["tool_input"]["command"] for line in lines]
    assert any(GATES["phase-1"] in c for c in commands) and any("invoke_agent.sh" in c for c in commands)
    assert all(line["tool_response"] == {"exit_code": 0} for line in lines)


@pytest.mark.parametrize("fail", ["clone", "moved", "am", "collect", "ss", "init"])
def test_a_problem_found_before_the_build_builds_nothing(check, fail):
    result = check("run", fail=fail)
    assert result.returncode != 0
    assert "FATAL" in result.stderr
    assert not check.calls("terraform", "apply")
    assert check.state()["cluster"] is False


# As ss prints them. kubectl port-forward binds 127.0.0.1 and ::1, and a wildcard covers both.
@pytest.mark.parametrize("address", ["127.0.0.1", "0.0.0.0", "*", "[::1]", "[::]", "[::ffff:127.0.0.1]"])
def test_a_listener_where_a_forward_binds_builds_nothing(check, address):
    result = check("run", fail=f"listener:{address}")
    assert result.returncode != 0
    assert "port 3000 on this host is in use" in result.stderr
    _assert_nothing_built(check)


@pytest.mark.parametrize("address", ["100.64.0.7", "[fd7a:115c:a1e0::7]"])
def test_a_listener_on_the_hosts_other_addresses_does_not_stop_the_run(check, address):
    # On 2026-12-29 a Grafana on netcup's Tailscale address alone stopped the run before it started.
    result = check("run", fail=f"listener:{address}")
    assert result.returncode == 0, result.stderr
    assert _verdicts(result) == dict.fromkeys(CHECKS, "PASS")


@pytest.mark.parametrize("fail", ["apply", "endpoint", "cluster-facts", "argocd", "seed-gitea"])
def test_a_step_the_rest_needs_stops_the_run_and_tears_down(check, fail):
    result = check("run", fail=fail)
    assert result.returncode != 0, "a failed build exited 0"
    assert "FATAL" in result.stderr
    assert not [line for line in check.calls("uv") if "--junitxml" in line], "checks ran on a broken build"
    _assert_nothing_left(check)


@pytest.mark.parametrize("fail", CHECKS)
def test_a_failed_check_is_reported_with_the_rest_and_tears_down(check, fail):
    result = check("run", fail=fail)
    assert result.returncode != 0, "a failed check exited 0"
    assert _verdicts(result) == {**dict.fromkeys(CHECKS, "PASS"), fail: "FAIL"}, result.stderr
    assert (next(check.evidence.iterdir()) / f"{fail}.log").exists(), "nothing is left to read"
    _assert_nothing_left(check)


def test_a_skipped_test_fails_its_gate(check):
    # pytest exits 0 when every test is skipped, as the recorder does here.
    result = check("run", fail="skip")
    assert result.returncode != 0
    assert {name for name, verdict in _verdicts(result).items() if verdict == "FAIL"} == set(GATES)
    assert result.stderr.count("these were skipped: ['test_recorded']") == len(GATES), result.stderr


@pytest.mark.parametrize("fail, failed", [
    ("empty:phase-4", {"phase-4"}),
    ("refused", {"golden-path-form"}),
    ("forward", {"golden-path-form", "invoke-agent"}),
])
def test_a_check_that_could_not_be_made_is_not_a_pass(check, fail, failed):
    result = check("run", fail=fail)
    assert result.returncode != 0
    assert {name for name, verdict in _verdicts(result).items() if verdict == "FAIL"} == failed, result.stderr


def test_the_route_check_asks_again_when_kubectl_loses_the_output(check):
    """`kubectl run -i` races the pod it starts, and can return without what curl printed."""
    result = check("run", fail="output-lost-once")
    assert result.returncode == 0, result.stderr
    assert len(check.calls("kubectl", "run", "route-check")) == 2


def test_a_route_check_with_no_output_at_all_is_not_a_pass(check):
    result = check("run", fail="output-lost")
    assert result.returncode != 0
    assert _verdicts(result) == {**dict.fromkeys(CHECKS, "PASS"), "page-135-route": "FAIL"}
    assert len(check.calls("kubectl", "run", "route-check")) == 3


def test_kyvernos_reports_controller_is_left_alone_while_it_reports(check):
    assert check("run").returncode == 0
    assert not check.calls("kubectl", "delete", "pod")


def test_a_silent_reports_controller_is_restarted_as_the_publishers_readme_says(check):
    """Kyverno 1.18.1 stops writing reports for good when the API server ends one watch."""
    result = check("run", fail="reports-silent")
    assert result.returncode == 0, result.stderr
    restart, = check.calls("kubectl", "delete", "pod")
    assert restart.endswith("-n kyverno delete pod -l app.kubernetes.io/component=reports-controller")
    log = (next(check.evidence.iterdir()) / "policy-reports.log").read_text()
    assert "restarting Kyverno's reports controller" in log


def test_an_interrupted_run_tears_down_and_leaves_no_port_forward(check):
    # Ctrl-C while the agent answers. Bash starts background jobs with SIGINT ignored, so the
    # port-forward outlives the interrupt unless the exit handler stops it.
    process = subprocess.Popen(["bash", SCRIPT, "run"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, stdin=subprocess.DEVNULL, start_new_session=True,
                               env={**check.env, "RECORDER_FAIL": "hang"})
    deadline = time.monotonic() + 40
    while not check.calls("invoke_agent.sh"):
        assert process.poll() is None and time.monotonic() < deadline, "the agent was never called"
        time.sleep(0.1)
    os.killpg(process.pid, signal.SIGINT)
    _, stderr = process.communicate(timeout=30)
    assert process.returncode == 130, stderr
    _assert_nothing_left(check)
    alive = [pid for pid in check.lines("forwards") if os.path.exists(f"/proc/{pid}")]
    assert not alive, "a port-forward is still running"


def test_a_cluster_it_did_not_create_is_refused_and_left_alone(check):
    check.cloud(cluster=True)
    result = check("run")
    assert result.returncode != 0
    assert "already exists" in result.stderr
    _assert_nothing_built(check)
    assert check.state()["cluster"]


def test_a_failed_destroy_is_reported_and_down_finishes_it(check):
    result = check("run", fail="destroy")
    assert result.returncode != 0, "every check passed, and the cluster is still there"
    assert "STILL THERE" in result.stderr
    assert (check.work / "tree" / "provision" / "terraform.tfstate").exists()

    applied = len(check.calls("terraform", "apply"))
    assert check("run").returncode != 0, "a second run started over the first one's state"
    assert len(check.calls("terraform", "apply")) == applied

    result = check("down")
    assert result.returncode == 0, result.stderr
    _assert_nothing_left(check)


def test_a_load_balancer_the_controller_does_not_remove_is_deleted(check):
    # Terraform does not know it, and it holds the VPC.
    result = check("run", fail="controller")
    assert result.returncode == 0, result.stderr
    deleted, = check.calls("aws", "delete-load-balancer")
    assert deleted.split()[-1] == LOAD_BALANCER
    _assert_nothing_left(check)


@pytest.mark.parametrize("fail, left", [
    ("destroy", [CLUSTER, "vol-recorded", f"/aws/eks/{CLUSTER}/cluster", "module.eks.aws_eks_cluster.this[0]"]),
    ("delete-load-balancer", [LOAD_BALANCER]),
    ("delete-volume", ["vol-recorded"]),
    ("delete-log-group", [f"/aws/eks/{CLUSTER}/cluster"]),
])
def test_what_aws_still_lists_is_named_and_down_removes_it(check, fail, left):
    result = check("run", fail=fail)
    assert result.returncode != 0, "every check passed, and something is still there"
    assert "REMOVED" not in result.stderr
    _, reported = result.stderr.split("STILL THERE, run: ")
    assert reported.splitlines()[1:] == left

    result = check("down")
    assert result.returncode == 0, result.stderr
    _assert_nothing_left(check)


@pytest.mark.parametrize("listing", ["describe-load-balancers", "describe-volumes", "describe-log-groups"])
def test_a_teardown_that_cannot_ask_aws_does_not_report_clean(check, listing):
    result = check("run", fail=f"unanswered:{listing}")
    assert result.returncode != 0
    assert "AWS did not answer" in result.stderr
    assert check.work.exists()


def test_every_cloud_call_names_its_kubeconfig_and_profile(check):
    # The host is shared, so nothing may reach the caller's default cluster or profile. The
    # publisher's scripts call bare kubectl, and their Terraform names no profile.
    check.env.update(KUBECONFIG="/someone/elses", AWS_PROFILE="someone-else")
    assert check("run").returncode == 0
    contexts = [json.loads(line) for line in check.lines("contexts")]
    ours = str(check.work / "kubeconfig")
    assert {"kubectl", "helm", "uv", "cluster-facts.sh", "seed-gitea.sh"} <= {tool for tool, _, _ in contexts}
    wrong = [c for c in contexts if c[0] != "terraform" and c[1:] != [ours, PROFILE]]
    assert not wrong
    changes = [c for line, c in zip(check.calls("terraform"), (c for c in contexts if c[0] == "terraform"))
               if "apply" in line.split() or "destroy" in line.split()]
    assert changes and all(profile == PROFILE for _, _, profile in changes)
    unnamed = [line for line in check.calls("aws") if f"--profile {PROFILE} " not in line]
    assert check.calls("aws") and not unnamed
