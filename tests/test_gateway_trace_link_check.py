# ABOUTME: Runs the live gateway trace-link check with recorded cloud tools and proves it never leaves
# ABOUTME: a cluster behind, never touches one it did not create, and reports a failed check as failed.
#
# The script is run for real through its entry point, and it sources the real vtt/apply.sh. Only the
# tools that reach AWS, a cluster or a browser are replaced, by a recorder first on PATH, as
# tests/test_image_registries.py does. The recorder answers from a small file of cloud state, so a
# destroy that never ran shows up as a cluster that is still listed.
import glob
import json
import os
import re
import subprocess
import sys

import pytest
import yaml

from conftest import REPO_ROOT

SCRIPT = os.path.join(REPO_ROOT, "scripts", "provision", "live-check", "gateway-trace-link.sh")
CLUSTER_ROOT = os.path.join(REPO_ROOT, "scripts", "provision", "dev-cluster", "main.tf")
APPLICATIONS = os.path.join(REPO_ROOT, "solution", "platform", "*", "*", "application.yaml")
CLUSTER = "adwc-trace-link"

RECORDER = f"""#!{sys.executable}
import json, os, sys

tool, args = os.path.basename(sys.argv[0]), sys.argv[1:]
root = os.environ["RECORDER_DIR"]
line = " ".join([tool, *args])
with open(os.path.join(root, "calls"), "a") as log:
    log.write(line.replace("\\n", " ") + "\\n")
if tool in ("kubectl", "helm") and args[:1] != ["version"]:
    with open(os.path.join(root, "contexts"), "a") as log:
        log.write(json.dumps([os.environ.get("KUBECONFIG"), os.environ.get("AWS_PROFILE")]) + "\\n")

def cloud():
    with open(os.path.join(root, "cloud.json")) as f:
        return json.load(f)

def save(state):
    with open(os.path.join(root, "cloud.json"), "w") as f:
        json.dump(state, f)

fail = os.environ.get("RECORDER_FAIL", "")
state = cloud()
if tool == "terraform":
    if "init" in args and fail == "init":
        sys.exit(1)
    path = next((a.split("=", 1)[1] for a in args if a.startswith("-state=")), None)
    if "apply" in args:
        open(path, "w").write("{{}}")
        state["cluster"] = state["volume"] = state["log_group"] = True
        save(state)
        if fail == "apply":
            sys.exit(1)
    elif "destroy" in args:
        if fail == "destroy":
            sys.exit(1)
        state["cluster"] = False
        save(state)
        if state["groups"] and "-target=module.eks" not in args:
            sys.exit("DependencyViolation: the vpc has dependencies and cannot be deleted")
    elif "list" in args and state["cluster"]:
        print("module.eks.aws_eks_cluster.this[0]")
elif tool == "aws":
    if fail == "audit" and "describe-volumes" in args and not state["cluster"]:
        sys.exit("ExpiredToken")
    if "list-clusters" in args and state["cluster"]:
        print("{CLUSTER}")
    elif "cluster.endpoint" in args:
        print("https://endpoint")
    elif "cluster.resourcesVpcConfig.vpcId" in args:
        print("vpc-recorded")
    elif "describe-security-groups" in args and state["groups"]:
        print("sg-recorded")
    elif "delete-security-group" in args:
        if state["cluster"]:
            sys.exit("DependencyViolation: resource sg-recorded has a dependent object")
        state["groups"] = False
        save(state)
    elif "describe-volumes" in args and state["volume"]:
        print("vol-recorded")
    elif "delete-volume" in args:
        state["volume"] = False
        save(state)
    elif "describe-log-groups" in args and state["log_group"]:
        print("/aws/eks/{CLUSTER}/cluster")
    elif "delete-log-group" in args:
        state["log_group"] = False
        save(state)
elif tool == "helm" and args[:1] == ["version"]:
    print("v4.2.1")
elif tool == "helm" and "upgrade" in args and "aws-load-balancer-controller" in args:
    state["groups"] = True
    save(state)
elif tool == "helm" and fail == "argocd" and "argo-cd" in args:
    sys.exit(1)
elif tool == "kubectl":
    if "current-context" in args:
        print("arn:aws:eks:us-west-2:000000000000:cluster/{CLUSTER}")
    elif "view" in args:
        print("https://endpoint")
    elif "logs" in args:
        with open(os.path.join(root, "calls")) as log:
            commit = log.read().split("--from-literal=platform_commit=")[1].split()[0]
        print("  seeding commit " + (commit if fail != "seed" else "0" * 40))
    elif "application" in args and "json" in args:
        print(json.dumps({{"status": {{"health": {{"status": "Healthy"}}, "sync": {{"status": "Synced"}},
                                     "operationState": {{"phase": "Succeeded"}}}}}}))
elif tool == "uv" and "--evidence-dir" in args:
    evidence = args[args.index("--evidence-dir") + 1]
    os.makedirs(evidence, exist_ok=True)
    open(os.path.join(evidence, "failed.png" if fail == "probe" else "result.json"), "w").close()
    sys.exit(1 if fail == "probe" else 0)
elif tool == "uv" and "--check-browser" in args and fail == "browser":
    sys.exit(1)
"""


class Run:
    def __init__(self, directory):
        self.dir = directory
        self.work = directory / "work"
        self.evidence = directory / "evidence"
        bin_dir = directory / "bin"
        bin_dir.mkdir()
        for tool in ("terraform", "aws", "helm", "kubectl", "uv"):
            (bin_dir / tool).write_text(RECORDER, encoding="utf-8")
            (bin_dir / tool).chmod(0o755)
        self.cloud(cluster=False)
        self.env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                    "RECORDER_DIR": str(directory), "LIVE_CHECK_DIR": str(self.work),
                    "LIVE_CHECK_EVIDENCE_DIR": str(self.evidence), "LIVE_CHECK_POLL_SECONDS": "0"}

    def cloud(self, cluster):
        (self.dir / "cloud.json").write_text(
            json.dumps({"cluster": cluster, "volume": False, "log_group": False, "groups": False}))

    def state(self):
        return json.loads((self.dir / "cloud.json").read_text())

    def __call__(self, *args, fail=""):
        return subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, timeout=60,
                              stdin=subprocess.DEVNULL, env={**self.env, "RECORDER_FAIL": fail})

    def calls(self, *words):
        path = self.dir / "calls"
        lines = path.read_text().splitlines() if path.exists() else []
        return [line for line in lines if all(w in line.split() for w in words)]


@pytest.fixture
def check(tmp_path):
    return Run(tmp_path)


def _assert_nothing_left(check):
    assert check.state() == {"cluster": False, "volume": False, "log_group": False, "groups": False}
    assert not check.work.exists(), "the Terraform state is only dropped once nothing is left"


def test_a_passing_check_builds_probes_and_leaves_nothing(check):
    result = check("run")
    assert result.returncode == 0, result.stderr
    order = [line.split()[0] + " " + word for line in check.calls()
             for word in ("apply", "--evidence-dir", "destroy")
             if word in line.split() and line.split()[0] in ("terraform", "uv")]
    assert order == ["terraform apply", "uv --evidence-dir", "terraform destroy", "terraform destroy"]
    _assert_nothing_left(check)


def test_every_application_it_waits_for_is_declared(check):
    # The recorder calls any name Healthy, and a cluster does not: on 2026-12-28 the script waited 40
    # minutes for "gateway-api", which no manifest declares, and never reached the browser check.
    declared = set()
    for path in glob.glob(APPLICATIONS):
        with open(path, encoding="utf-8") as f:
            declared |= {doc["metadata"]["name"] for doc in yaml.safe_load_all(f)
                         if doc and doc["kind"] == "Application"}
    assert check("run").returncode == 0
    awaited = {line.split()[3] for line in check.calls("kubectl", "get", "application")}
    assert {"loki", "tempo", "agentgateway-runtime"} <= awaited
    assert awaited <= declared, f"no manifest declares {sorted(awaited - declared)}"


def test_the_platform_it_installs_is_its_own_commit(check):
    # GitHub main can be behind the fix a run is meant to check, as it was on 2026-12-28.
    head = subprocess.run(["git", "-C", REPO_ROOT, "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    assert check("run").returncode == 0
    facts = [line for line in check.calls("kubectl", "create", "configmap", "platform-cluster-facts")]
    assert len(facts) == 1 and f"--from-literal=platform_commit={head.stdout.strip()}" in facts[0].split()

    refused = check("run", fail="seed")
    assert "Gitea was seeded from" in refused.stderr


def test_the_browser_starts_after_grafana_has_stopped_restarting(check):
    # The probe reads the login once, so it has to face the pod that login belongs to.
    assert check("run").returncode == 0
    calls = check.calls()
    rollout = [i for i, line in enumerate(calls)
               if "rollout status deploy/kube-prometheus-stack-grafana" in line]
    probe = [i for i, line in enumerate(calls) if "--evidence-dir" in line]
    assert rollout and max(rollout) < min(probe)


def test_the_controllers_security_groups_go_before_the_vpc_does(check):
    # They hold the VPC, and Terraform retries a held VPC for 20 minutes before it gives up.
    assert check("run").returncode == 0
    steps = [line for line in check.calls() if "destroy" in line.split() or "delete-security-group" in line]
    assert len(steps) == 3, steps
    assert "-target=module.eks" in steps[0]
    assert "delete-security-group" in steps[1]
    assert "destroy" in steps[2] and "-target" not in steps[2]


@pytest.mark.parametrize("fail, kept", [("", "result.json"), ("probe", "failed.png")])
def test_the_browser_evidence_outlives_the_cluster(check, fail, kept):
    result = check("run", fail=fail)
    files = list(check.evidence.glob(f"*/{kept}"))
    assert len(files) == 1, result.stderr
    assert str(files[0].parent) in result.stderr
    _assert_nothing_left(check)


def test_the_cluster_root_names_one_version_of_every_registry_module():
    # .terraform.lock.hcl covers providers and not modules. With "~> 21.0" a fresh clone took a newer
    # EKS module than the lock was made for, that module refused the locked AWS provider, and
    # terraform init stopped the check on 2026-12-28. An exact version keeps module and lock together.
    with open(CLUSTER_ROOT, encoding="utf-8") as f:
        blocks = re.findall(r'^module "(\w+)" \{\n(.*?)^\}', f.read(), re.M | re.S)
    versions = {name: re.search(r'^  version\s*=\s*"([^"]*)"', body, re.M) for name, body in blocks}
    assert "eks" in versions
    loose = {name: found and found[1] for name, found in versions.items()
             if not (found and re.fullmatch(r"\d+\.\d+\.\d+", found[1]))}
    assert not loose, f"not pinned to one version: {loose}"


def test_a_failed_init_builds_nothing_and_leaves_nothing(check):
    result = check("run", fail="init")
    assert result.returncode != 0
    assert "terraform init failed" in result.stderr
    assert not check.calls("terraform", "apply")
    _assert_nothing_left(check)


@pytest.mark.parametrize("fail", ["apply", "argocd", "seed", "probe"])
def test_a_failure_at_any_step_still_tears_the_cluster_down(check, fail):
    result = check("run", fail=fail)
    assert result.returncode != 0, "a failed check exited 0"
    assert check.calls("terraform", "apply"), result.stderr
    _assert_nothing_left(check)


def test_a_cluster_it_did_not_create_is_refused_and_left_alone(check):
    check.cloud(cluster=True)
    result = check("run")
    assert result.returncode != 0
    assert "already exists" in result.stderr
    assert not check.calls("terraform", "apply") and not check.calls("terraform", "destroy")
    assert check.state()["cluster"]


def test_a_missing_browser_is_found_before_anything_is_built(check):
    result = check("run", fail="browser")
    assert result.returncode != 0
    assert check.calls("uv", "--check-browser"), result.stderr
    assert not check.calls("terraform", "apply")


def test_a_failed_destroy_is_reported_and_down_finishes_it(check):
    result = check("run", fail="destroy")
    assert result.returncode != 0
    assert "STILL THERE" in result.stderr
    assert check.work.exists(), "the state that a second destroy needs was thrown away"

    applied = len(check.calls("terraform", "apply"))
    assert check("run").returncode != 0, "a second run started over the first one's state"
    assert len(check.calls("terraform", "apply")) == applied

    result = check("down")
    assert result.returncode == 0, result.stderr
    _assert_nothing_left(check)


def test_an_audit_that_cannot_ask_aws_does_not_report_clean(check):
    result = check("run", fail="audit")
    assert result.returncode != 0
    assert check.work.exists()


def test_every_cluster_command_names_its_kubeconfig(check):
    # The host is shared, so nothing may reach the caller's default cluster or profile.
    check.env.pop("KUBECONFIG", None)
    check.env.pop("AWS_PROFILE", None)
    assert check("run").returncode == 0
    contexts = {tuple(json.loads(line)) for line in (check.dir / "contexts").read_text().splitlines()}
    assert contexts == {(str(check.work / "kubeconfig"), "accen-dev")}
