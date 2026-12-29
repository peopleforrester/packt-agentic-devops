# ABOUTME: Runs each command in the repo that pulls or pushes a container image and proves every image
# ABOUTME: it names lives on ghcr.io (packt-agentic-devops#113).
#
# The scripts and the phase gates run for real, through the entry point a person or CI uses. Only
# kubectl, podman and crane are replaced, by a recorder first on PATH, because the real ones need a
# cluster or registry credentials. The recorder logs each argument list, and the assertions read what
# the command asked those tools to pull or push.
#
# Two things are exempt. A `kubectl --dry-run` pulls nothing: the smoke test sends a bare `nginx` pod
# that admission must deny. The source side of `crane copy` in scripts/mirror-images.sh is the one
# sanctioned read of another registry, since it is how an image reaches GHCR.
import glob
import json
import os
import shlex
import shutil
import subprocess
import sys

import pytest
import yaml

from conftest import REPO_ROOT
from test_podman_only import WEB_TERMINAL_WORKFLOW, _bases

CONTEXT = "recorded-cluster"

# Answers just enough for each caller to carry on to its next image: the context guard matches, the
# Applications are healthy, admission denies a dry run, and an in-cluster request finds a trace and a
# catalog entity, which ends the gates' polling. The smoke test and the gates read that answer from the
# log of a pod that has finished.
RECORDER = f"""#!{sys.executable}
import json, os, sys

tool, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(os.environ["IMAGE_CALL_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([tool, *args]) + "\\n")

if tool == "podman" and args[:1] == ["info"]:
    print("true")
elif tool == "kubectl":
    if any(a.startswith("--dry-run") for a in args):
        sys.exit("denied by the admission webhook")
    if "current-context" in args:
        print("{CONTEXT}")
    elif "logs" in args:
        print('{{"traceID": "0", "items": ["recorded"]}}\\n200')
    elif "jsonpath={{.status.phase}}" in args:
        print("Succeeded")
    elif "json" in args:
        print('{{"items": []}}')
    elif "get" in args:
        print("recorded Synced Healthy")
"""


class Recorder:
    def __init__(self, directory):
        self.bin = directory / "bin"
        self.bin.mkdir()
        self.log = directory / "calls.jsonl"
        self.log.touch()
        for tool in ("kubectl", "podman", "crane"):
            path = self.bin / tool
            path.write_text(RECORDER, encoding="utf-8")
            path.chmod(0o755)

    def run(self, *command, timeout=300, **env):
        return subprocess.run(
            command, cwd=REPO_ROOT, capture_output=True, text=True, timeout=timeout,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                 "IMAGE_CALL_LOG": str(self.log), **env},
        )

    def calls(self, tool, *verb):
        """Arguments after the verb of each recorded call, such as calls("podman", "push")."""
        recorded = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        prefix = [tool, *verb]
        return [call[len(prefix):] for call in recorded if call[:len(prefix)] == prefix]

    def kubectl_images(self):
        """(pulled, dry_run): the --image values of every recorded kubectl call."""
        pulled, dry_run = [], []
        for args in self.calls("kubectl"):
            flags = args[:args.index("--")] if "--" in args else args
            images = [value for flag, value in zip(flags, flags[1:]) if flag == "--image"]
            images += [flag.split("=", 1)[1] for flag in flags if flag.startswith("--image=")]
            (dry_run if any(f.startswith("--dry-run") for f in flags) else pulled).extend(images)
        return pulled, dry_run


@pytest.fixture
def recorder(tmp_path):
    return Recorder(tmp_path)


@pytest.fixture
def cluster_env(tmp_path):
    kubeconfig = tmp_path / "kubeconfig"
    kubeconfig.touch()
    return {"KUBECONFIG_FILE": str(kubeconfig), "EXPECTED_CONTEXT": CONTEXT}


def _assert_all_on_ghcr(images, result):
    assert images, f"the command named no image:\n{result.stdout}\n{result.stderr}"
    elsewhere = sorted({image for image in images if not image.startswith("ghcr.io/")})
    assert not elsewhere, (
        "not on ghcr.io; mirror these with scripts/mirror-images.sh and name the mirror: "
        + ", ".join(elsewhere)
    )


def _assert_builds_and_pushes_on_ghcr(recorder, result):
    assert result.returncode == 0, result.stderr
    builds, pushes = recorder.calls("podman", "build"), recorder.calls("podman", "push")
    assert builds, "the command built nothing"
    # podman build pulls the base of the context it is given, which is the last argument.
    bases = [base for args in builds
             for base in _bases(os.path.join(REPO_ROOT, args[-1], "Dockerfile"))]
    _assert_all_on_ghcr(bases, result)
    _assert_all_on_ghcr([args[-1] for args in pushes], result)


def _pods_run(recorder):
    """Arguments of each recorded kubectl run that creates a pod."""
    return [args for args in recorder.calls("kubectl")
            if "run" in args and not any(a.startswith("--dry-run") for a in args)]


def test_the_smoke_test_pulls_from_ghcr(recorder, cluster_env):
    result = recorder.run("bash", "scripts/smoke-test.sh", **cluster_env)
    pulled, dry_run = recorder.kubectl_images()
    _assert_all_on_ghcr(pulled, result)
    assert dry_run, "the admission check sent no dry run, so the smoke test stopped early"
    # The Tempo search is the last check, so every request before it was recorded too.
    assert any("tempo" in arg for arg in _pods_run(recorder)[-1]), result.stderr


def test_the_phase_gates_pull_from_ghcr(recorder, cluster_env, tmp_path):
    # The gates' own assertions fail here, since no platform answers them. What matters is the image
    # each in-cluster request asks for. The runner passes tests/, which holds this file too, so every
    # other test file is ignored by its exact path: a run that collected this one would start itself
    # again without end. The nested run needs its own basetemp because pytest empties the one it is given.
    assert "IMAGE_CALL_LOG" not in os.environ, "the nested phase gate run collected its own caller"
    tests = os.path.join(REPO_ROOT, "tests")
    options = [f"--basetemp={tmp_path / 'nested'}", "-p", "no:cacheprovider"]
    options += [f"--ignore={path}" for path in sorted(glob.glob(os.path.join(tests, "test_*.py")))
                if not os.path.basename(path).startswith("test_phase_")]
    result = recorder.run("bash", "scripts/run-e2e-tests.sh", **cluster_env,
                          PYTEST_ADDOPTS=shlex.join(options))
    pulled, _ = recorder.kubectl_images()
    _assert_all_on_ghcr(pulled, result)


def test_the_vllm_build_pulls_and_pushes_on_ghcr(recorder):
    result = recorder.run("bash", "images/vllm-qwen3/build-and-push.sh", GHCR_ORG="example")
    _assert_builds_and_pushes_on_ghcr(recorder, result)


def test_the_web_terminal_workflow_pulls_and_pushes_on_ghcr(recorder):
    with open(WEB_TERMINAL_WORKFLOW, encoding="utf-8") as handle:
        workflow = yaml.safe_load(handle)
    steps = [step for step in workflow["jobs"]["build"]["steps"] if "run" in step]
    for step in steps:
        # GitHub runs a step with `bash -e`, with the workflow's env under the step's own.
        result = recorder.run("bash", "-e", "-c", step["run"],
                              **workflow.get("env", {}), **step.get("env", {}))
        assert result.returncode == 0, f"{step['name']}: {result.stderr}"
    _assert_builds_and_pushes_on_ghcr(recorder, result)
    assert [args[0] for args in recorder.calls("podman", "login")] == ["ghcr.io"]


def test_the_mirror_pushes_to_ghcr(recorder, tmp_path):
    # The script writes image-map.tsv beside its scripts/ directory, so it runs from a copy: preflight
    # reads the checkout's map as proof that the images were mirrored.
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(os.path.join(REPO_ROOT, "scripts", "mirror-images.sh"), scripts)
    result = recorder.run("bash", str(scripts / "mirror-images.sh"), GHCR_ORG="example")
    assert result.returncode == 0, result.stderr
    _assert_all_on_ghcr([args[-1] for args in recorder.calls("crane", "copy")], result)
