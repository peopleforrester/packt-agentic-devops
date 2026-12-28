# ABOUTME: Clones the repo and runs the real terraform init in each root the fleet driver applies: it
# ABOUTME: must succeed from the committed files alone and leave the committed lock file as it was.
#
# The EKS module's range "~> 21.0" moved to a release that refused the locked AWS provider, so init
# failed for anyone with a fresh clone while every checkout already initialised kept working
# (packt-agentic-devops#124). Only the registry can answer whether a module and a lock still agree,
# so this needs the network: scripts/run-network-tests.sh runs it and the Test command does not.
#
# The clone holds the last commit. An edit that is not committed yet is not tested.
import os
import shutil
import subprocess

import pytest

from conftest import REPO_ROOT


def _run(*args, **kwargs):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kwargs)


@pytest.fixture
def clone(tmp_path):
    path = tmp_path / "clone"
    result = _run("git", "clone", "--quiet", REPO_ROOT, str(path), timeout=120)
    assert result.returncode == 0, result.stdout
    yield path
    # Each init installs over 800 MB of providers, and pytest keeps tmp_path until its next run.
    shutil.rmtree(path)


@pytest.mark.parametrize("root", ["cluster", "lab-vpc"])
def test_terraform_init_succeeds_from_a_fresh_clone_and_keeps_the_lock(clone, root):
    # The operator's TF_ variables are left out: TF_CLI_ARGS_init can add -upgrade, TF_DATA_DIR can
    # point at a root that is already initialised, and a plugin cache may not be writable.
    env = {name: value for name, value in os.environ.items() if not name.startswith("TF_")}
    # The same command as fleet.sh.
    init = _run("terraform", f"-chdir={clone / 'scripts' / 'provision' / root}", "init",
                "-input=false", "-no-color", env=env, timeout=900)
    assert init.returncode == 0, f"terraform init failed in {root}:\n{init.stdout}"

    # Git names a lock file that init rewrote, and one it had to create because none is committed.
    status = _run("git", "-C", str(clone), "status", "--porcelain", timeout=60)
    assert status.returncode == 0, status.stdout
    assert not status.stdout, f"terraform init in {root} changed the clone:\n{status.stdout}"
