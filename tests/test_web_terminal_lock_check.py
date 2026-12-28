# ABOUTME: Checks that a promotion to main cannot move the web-terminal tag, and that CI compares the
# ABOUTME: digest GHCR serves for that tag with its images.lock row after a build and on every push.
#
# A push to staging and the promotion of the same commit to main each built and pushed the one tag, and
# two builds of one commit have different digests (packt-agentic-devops#132). The comparison itself needs
# the network: scripts/test_check_web_terminal_lock.py covers it, and images-lock-check.yml runs that.
import os
import subprocess
import sys

import pytest
import yaml

from conftest import REPO_ROOT
from test_podman_only import WEB_TERMINAL_WORKFLOW, WORKFLOW_DIR

SCRIPT = os.path.join(REPO_ROOT, "scripts", "check_web_terminal_lock.py")
CHECK_COMMAND = "python scripts/check_web_terminal_lock.py"
IMAGE = "ghcr.io/peopleforrester/packt-agentic-devops:web-terminal"
DIGEST = "sha256:" + "a" * 64


def _workflow(path):
    with open(path, encoding="utf-8") as handle:
        workflow = yaml.safe_load(handle)
    # YAML 1.1 reads the bare key `on` as true.
    return workflow, workflow[True]


def _runs(job):
    return [step["run"] for step in job["steps"] if "run" in step]


def test_only_a_push_to_staging_builds_the_image():
    _, triggers = _workflow(WEB_TERMINAL_WORKFLOW)
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"]["branches"] == ["staging"]


def test_only_a_change_to_the_image_builds_it():
    # An edit to the workflow leaves the image's content alone, so it must not move the tag either.
    _, triggers = _workflow(WEB_TERMINAL_WORKFLOW)
    assert triggers["push"]["paths"] == ["images/web-terminal/**"]


def test_no_other_workflow_pushes_an_image():
    pushers = []
    for name in sorted(os.listdir(WORKFLOW_DIR)):
        workflow, _ = _workflow(os.path.join(WORKFLOW_DIR, name))
        if any("podman push" in run for job in workflow["jobs"].values() for run in _runs(job)):
            pushers.append(name)
    assert pushers == [os.path.basename(WEB_TERMINAL_WORKFLOW)]


def test_the_build_checks_the_lock_after_its_push():
    workflow, _ = _workflow(WEB_TERMINAL_WORKFLOW)
    assert workflow["env"]["IMAGE"] == IMAGE
    job = workflow["jobs"]["lock"]
    assert job["needs"] == "build"
    assert CHECK_COMMAND in _runs(job)


def test_every_push_to_either_branch_checks_the_lock():
    workflow, triggers = _workflow(os.path.join(WORKFLOW_DIR, "images-lock-check.yml"))
    assert triggers["push"] == {"branches": ["main", "staging"]}, "a path filter would hide a stale row"
    runs = _runs(workflow["jobs"]["check"])
    assert CHECK_COMMAND in runs
    assert any("scripts/test_check_web_terminal_lock.py" in run for run in runs)


@pytest.mark.parametrize("rows, message", [
    ("", "0 rows"),
    (f"{IMAGE} {DIGEST} repo:x/y -\n{IMAGE} {DIGEST} repo:x/y -\n", "2 rows"),
    (f"{IMAGE} - repo:x/y -\n", "no digest"),
])
def test_a_lock_without_one_pinned_row_fails(tmp_path, rows, message):
    lock = tmp_path / "images.lock"
    lock.write_text(f"# ref digest source saved\n{rows}", encoding="utf-8")
    result = subprocess.run([sys.executable, SCRIPT, "--lock", str(lock)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 1, result.stdout + result.stderr
    assert message in result.stderr
    assert "Traceback" not in result.stderr
