# ABOUTME: Static gate on the student VTT's provisioning contract: Pod Identity for AWS, an
# ABOUTME: in-cluster Gitea remote on main, and no credential ever written into git config.
#
# These run without a cluster on purpose. Every failure they catch cost a live debug cycle on a
# real cluster at least once, and at fleet scale each one would repeat across 250 clusters.
import os
import re
import subprocess

import pytest
import yaml

from conftest import REPO_ROOT

VTT_DIR = os.path.join(REPO_ROOT, "scripts", "provision", "vtt")
ENTRYPOINT = os.path.join(REPO_ROOT, "images", "web-terminal", "entrypoint.sh")
DOCKERFILE = os.path.join(REPO_ROOT, "images", "web-terminal", "Dockerfile")
AWS_CREDS = os.path.join(VTT_DIR, "student-aws-creds.sh")
MANIFEST = os.path.join(VTT_DIR, "web-terminal.yaml")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _code(path):
    # Comment lines explain what we deliberately do NOT do, so a naive substring search on the
    # whole file matches the rationale and fails on correct code. Assert against code only.
    return "\n".join(
        line for line in _read(path).splitlines() if not line.lstrip().startswith("#")
    )


# --- AWS access: Pod Identity, never a static key -------------------------------------------

def test_student_aws_creds_does_not_mint_iam_users_or_access_keys():
    # The old approach created an IAM user per cluster and rotated its access key on every run,
    # because AWS returns a secret key exactly once. That made provisioning non-idempotent and
    # left 250 users and 250 keys to revoke. Pod Identity replaced it (decision D21).
    body = _code(AWS_CREDS)
    for forbidden in ("iam create-user", "iam create-access-key", "AWS_SECRET_ACCESS_KEY"):
        assert forbidden not in body, f"{forbidden} is back; D21 replaced static keys with Pod Identity"


def test_student_aws_creds_uses_pod_identity_association():
    body = _read(AWS_CREDS)
    assert "create-pod-identity-association" in body
    assert "pods.eks.amazonaws.com" in body, "trust policy must name the Pod Identity service principal"


def test_student_aws_role_is_scoped_to_its_own_cluster():
    # ~50 student clusters share one account. A wildcard here lets every student enumerate every
    # other student's resources.
    body = _code(AWS_CREDS)
    assert "eks:DescribeCluster" in body
    assert ':cluster/${CLUSTER}"' in body, "DescribeCluster must be pinned to this cluster's ARN"
    assert "ReadOnlyAccess" not in body, "the managed ReadOnlyAccess policy is far too broad here"


def test_student_aws_creds_verifies_the_identity_from_inside_the_pod():
    # At fleet scale an unverified provisioning step is 250 unverified steps.
    body = _read(AWS_CREDS)
    assert "sts get-caller-identity" in body
    assert "kubectl -n \"${NS}\" exec" in body or "kubectl -n ${NS} exec" in body


def test_student_aws_creds_requires_the_pod_identity_agent():
    # Without the addon the pod silently gets no credentials, so fail at provisioning, not live.
    assert "eks-pod-identity-agent" in _read(AWS_CREDS)


def test_entrypoint_does_not_shadow_pod_identity_with_a_credentials_file():
    # A credentials file sits ahead of Pod Identity in the CLI's credential chain, so a stale one
    # silently masks a working identity.
    body = _read(ENTRYPOINT)
    assert "AWS_CONTAINER_CREDENTIALS_FULL_URI" in body
    assert 'rm -f "$HOME/.aws/credentials"' in body


def test_entrypoint_always_sets_a_region():
    # With no static-key secret there is no other source of region, and every aws call would fail.
    body = _read(ENTRYPOINT)
    config_write = body.index('cat > "$HOME/.aws/config"')
    guard = body.index("if [[ -n \"${AWS_ACCESS_KEY_ID:-}\"")
    assert config_write < guard, "~/.aws/config must be written unconditionally, before the key guard"


# --- Git: the student pushes to in-cluster Gitea, on main, with no password in git config ----

def test_entrypoint_clones_gitea_rather_than_repointing_the_baked_clone():
    # The baked clone is shallow and single-branch, so its refspec only ever requests the branch it
    # was cloned with. Repointing origin at Gitea made every fetch fail with "couldn't find remote
    # ref" behind a `|| true`, leaving the student on a branch ArgoCD does not reconcile.
    body = _code(ENTRYPOINT)
    assert "git clone --quiet \"${_remote}\"" in body
    assert "checkout -q -B main origin/main" not in body, (
        "the checkout-against-a-shallow-clone approach is the bug this replaced"
    )


def test_entrypoint_keeps_credentials_out_of_the_git_remote():
    # Embedding them writes the password into .git/config and prints it from `git remote -v`,
    # putting it on screen whenever a student shares their terminal.
    body = _read(ENTRYPOINT)
    assert "credential.helper store" in body
    assert 'remote set-url origin "${GITEA_REPO_URL}"' in body, (
        "the stored remote must be the clean URL, not the credentialed one"
    )


def test_vtt_runtime_scripts_write_nothing_under_a_system_tempdir():
    # Every repo keeps temp files out of the system tempdir (llm-coding-workflow PRD 526). Inside
    # the VTT the service logs and the status sidecar's kubeconfig belong under the student's home,
    # which the image owns, so a reader finds them in one place. A line that must name the system
    # tempdir carries a `tmp-ok: <reason>` comment.
    status_loop = os.path.join(VTT_DIR, "web", "status-loop.sh")
    offenders = []
    for path in (ENTRYPOINT, status_loop):
        for number, line in enumerate(_code(path).splitlines(), 1):
            if "tmp-ok:" in line:
                continue
            if re.search(r"(?<![\w.$}])/(tmp|var/tmp|dev/shm)\b", line):
                offenders.append(f"{os.path.relpath(path, REPO_ROOT)}: {line.strip()}")
    assert not offenders, f"these lines write under a system tempdir: {offenders}"


def test_entrypoint_creates_the_service_log_directory_before_redirecting_into_it():
    # A redirect into a directory that does not exist fails the service launch, not just its log.
    body = _code(ENTRYPOINT)
    created = body.index('mkdir -p "$LOG_DIR"')
    first_log = body.index('>"$LOG_DIR/')
    assert created < first_log
    for service in ("code-server", "jupyter", "tutor", "tutor-watch"):
        assert f'>"$LOG_DIR/{service}.log" 2>&1 &' in body, f"{service} log is not under $LOG_DIR"


def test_dockerfile_baked_clone_tracks_main():
    # main is what ArgoCD reconciles; the fallback clone must not strand a student on staging.
    assert "--branch main" in _read(DOCKERFILE)


# --- Manifest ------------------------------------------------------------------------------

def test_manifest_has_no_pod_level_run_as_group_without_a_user():
    # runc rejects the sandbox with "group specified without user" and the whole VTT stays down.
    docs = [d for d in yaml.safe_load_all(_read(MANIFEST)) if d]
    for doc in docs:
        if doc.get("kind") != "Deployment":
            continue
        sc = doc["spec"]["template"]["spec"].get("securityContext", {})
        if "runAsGroup" in sc:
            assert "runAsUser" in sc, "pod-level runAsGroup without runAsUser breaks the sandbox"


def test_ttyd_container_allows_privilege_escalation_for_sudo():
    # sudo is setuid. With allowPrivilegeEscalation false a student cannot install anything, and
    # the workshop guarantees a dead end the moment they need a tool we did not predict.
    docs = [d for d in yaml.safe_load_all(_read(MANIFEST)) if d]
    dep = next(d for d in docs if d.get("kind") == "Deployment")
    ttyd = next(c for c in dep["spec"]["template"]["spec"]["containers"] if c["name"] == "ttyd")
    assert ttyd["securityContext"]["allowPrivilegeEscalation"] is True


def test_service_requests_an_external_nlb_not_a_classic_elb():
    # Without these annotations the in-tree provider builds a Classic ELB. AWS discourages Classic
    # and the per-region quota is 20 against a fleet need of 50 per account. The older in-tree
    # `aws-load-balancer-type: nlb` must not come back: on a shared VPC it lands in private subnets.
    docs = [d for d in yaml.safe_load_all(_read(MANIFEST)) if d]
    svc = next(d for d in docs if d.get("kind") == "Service")
    ann = svc["metadata"]["annotations"]
    assert ann["service.beta.kubernetes.io/aws-load-balancer-type"] == "external"
    assert ann["service.beta.kubernetes.io/aws-load-balancer-scheme"] == "internet-facing"
    assert ann["service.beta.kubernetes.io/aws-load-balancer-nlb-target-type"] == "ip"


def test_apply_script_installs_a_default_storageclass_before_the_vtt():
    # EKS ships no default StorageClass since 1.30, so the VTT's PVC hangs Pending on a fresh
    # cluster and the terminal never starts. This would have hit all 250 clusters.
    body = _read(os.path.join(VTT_DIR, "apply.sh"))
    assert "gp3-storageclass.yaml" in body
    assert body.index("gp3-storageclass.yaml") < body.index("web-terminal.yaml")


def test_gitea_admin_credentials_are_nested_under_the_gitea_key():
    # The chart reads admin under `gitea:`. Top-level is valid YAML in the wrong place, so helm
    # lint passes and every API call 401s at runtime.
    with open(os.path.join(VTT_DIR, "gitea", "values.yaml"), encoding="utf-8") as fh:
        values = yaml.safe_load(fh)
    assert "admin" in values.get("gitea", {}), "admin must be nested under the gitea key"
    assert "admin" not in {k for k in values if k != "gitea"}


def test_no_manifest_pins_a_workshop_repo_to_github():
    # ArgoCD must reconcile from the in-cluster Gitea. 250 clusters polling one GitHub repo through
    # 5 NAT IPs gets throttled, and a student cannot push to a repo they do not own.
    offenders = []
    # The reference build lives in solution/platform/ since the restructure; the student's platform/
    # is empty. Walk the reference build, or this test passes vacuously on an empty tree.
    platform = os.path.join(REPO_ROOT, "solution", "platform")
    for root, _dirs, files in os.walk(platform):
        for name in files:
            if not name.endswith((".yaml", ".yml")):
                continue
            path = os.path.join(root, name)
            text = _read(path)
            if re.search(r"repoURL:\s*\S*github\.com[/:]peopleforrester/packt-agentic-devops", text):
                offenders.append(os.path.relpath(path, REPO_ROOT))
    assert not offenders, f"these Applications still source from GitHub: {offenders}"


# --- What the seed job pushes to Gitea ---------------------------------------------------------

SEED_JOB = os.path.join(VTT_DIR, "gitea", "seed-platform-job.yaml")


def _git(*args, cwd):
    identity = ["-c", "user.name=test", "-c", "user.email=test@platform.local"]
    done = subprocess.run(["git", *identity, *args], cwd=cwd, capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture
def seed(tmp_path):
    """Runs the job's own script against a local upstream and a local Gitea repository.

    Only the paths the image fixes and the Gitea API are redirected; git is real.
    """
    upstream, workshop, gitea = tmp_path / "upstream", tmp_path / "workshop", tmp_path / "gitea.git"
    lbc = upstream / "solution/platform/1-foundation/aws-load-balancer-controller"
    lbc.mkdir(parents=True)
    (lbc / "application.yaml").write_text("a: REPLACE_WITH_CLUSTER_NAME\nb: REPLACE_WITH_VPC_ID\n")
    _git("init", "-q", "-b", "main", cwd=upstream)
    commits = {}
    for name in ("baked", "main", "staging"):
        if name == "staging":
            _git("switch", "-q", "-c", "staging", cwd=upstream)
        (upstream / "marker").write_text(name)
        _git("add", "-A", cwd=upstream)
        _git("commit", "-q", "-m", name, cwd=upstream)
        commits[name] = _git("rev-parse", "HEAD", cwd=upstream)
        if name == "baked":
            _git("clone", "-q", "--depth", "1", "--branch", "main", f"file://{upstream}", str(workshop), cwd=tmp_path)
    _git("init", "-q", "--bare", "-b", "main", str(gitea), cwd=tmp_path)

    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "curl").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "bin" / "curl").chmod(0o755)
    (container,) = yaml.safe_load(_read(SEED_JOB))["spec"]["template"]["spec"]["containers"]
    (script,) = container["args"]
    script = script.replace("/home/student/workshop", str(workshop)).replace("/tmp/seed", str(tmp_path / "seed"))
    env = {
        **os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path),
        "GITEA": "http://gitea", "ADMIN_USER": "u", "ADMIN_PASS": "p", "ORG": "platform",
        "REPO": "packt-agentic-devops", "CLUSTER_NAME": "c", "VPC_ID": "v",
        "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.file://{gitea}.insteadOf",
        "GIT_CONFIG_VALUE_0": "http://u:p@gitea-http.gitea.svc:3000/platform/packt-agentic-devops.git",
    }

    def run(commit=""):
        done = subprocess.run([*container["command"], script], env={**env, "PLATFORM_COMMIT": commit},
                              capture_output=True, text=True, timeout=60)
        pushed = subprocess.run(["git", "show", "main:marker"], cwd=gitea, capture_output=True, text=True)
        return done, pushed.stdout

    return run, commits


def test_the_seed_job_pushes_current_main_by_default(seed):
    run, commits = seed
    done, pushed = run()
    assert done.returncode == 0, done.stderr
    assert pushed == "main"


def test_the_seed_job_pushes_the_commit_it_is_given(seed):
    run, commits = seed
    done, pushed = run(commits["staging"])
    assert done.returncode == 0, done.stderr
    assert pushed == "staging"
    assert f"seeding commit {commits['staging']}" in done.stdout


def test_the_seed_job_pushes_nothing_when_the_commit_cannot_be_fetched(seed):
    run, _ = seed
    done, pushed = run("0" * 40)
    assert done.returncode != 0
    assert pushed == ""
