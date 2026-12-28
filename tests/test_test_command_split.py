# ABOUTME: Proves the Test command collects no cluster-bound phase gate, and that a phase gate run
# ABOUTME: without a cluster fails instead of passing on skipped tests.
#
# needs_cluster() used to call pytest.skip when KUBECONFIG_FILE was unset, so the Test command
# reported 42 skipped phase gate tests and a manual gate run with no cluster could exit 0
# (packt-agentic-devops#64). The phase gates are now split out by file instead: scripts/run-tests.sh
# leaves tests/test_phase_*.py out of collection, and scripts/run-e2e-tests.sh runs them by hand.
# tests/network/ needs the Terraform registry, so only scripts/run-network-tests.sh collects it.
import glob
import os
import shlex
import subprocess
import sys

import pytest

import conftest

REPO_ROOT = conftest.REPO_ROOT


def _root_pytest_args(script):
    """The arguments the script hands to the root `python -m pytest` call, as the shell splits them."""
    with open(os.path.join(REPO_ROOT, "scripts", script)) as fh:
        lines = [line for line in fh if "python -m pytest" in line and not line.lstrip().startswith("#")]
    assert len(lines) == 1, f"scripts/{script} must make exactly one root pytest call, found {len(lines)}"
    tokens = shlex.split(lines[0])
    start = next(i for i in range(len(tokens) - 2) if tokens[i:i + 3] == ["python", "-m", "pytest"])
    # Verbosity flags are dropped: a second -q changes --collect-only output to per-file counts.
    return [t for t in tokens[start + 3:] if t not in ("-q", "-v")]


def _collected_files(args):
    env = {k: v for k, v in os.environ.items() if k not in ("KUBECONFIG_FILE", "EXPECTED_CONTEXT")}
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *args],
        cwd=REPO_ROOT, capture_output=True, text=True, env=env, timeout=300,
    )
    assert res.returncode == 0, f"collection failed:\n{res.stdout}\n{res.stderr}"
    return {line.split("::", 1)[0] for line in res.stdout.splitlines() if "::" in line}


def _test_files(pattern):
    return {os.path.relpath(p, REPO_ROOT) for p in glob.glob(os.path.join(REPO_ROOT, "tests", pattern))}


def test_test_command_collects_no_phase_gate():
    collected = _collected_files(_root_pytest_args("run-tests.sh"))
    phase_files = _test_files("test_phase_*.py")
    assert phase_files, "no tests/test_phase_*.py found; the split below would prove nothing"
    assert not collected & phase_files, (
        "the Test command collects cluster-bound phase gates: " + ", ".join(sorted(collected & phase_files))
    )
    missing = _test_files("test_*.py") - phase_files - collected
    assert not missing, "the Test command leaves out cluster-free test files: " + ", ".join(sorted(missing))


def test_phase_gate_runner_still_collects_every_phase_gate():
    collected = _collected_files(_root_pytest_args("run-e2e-tests.sh"))
    missing = _test_files("test_phase_*.py") - collected
    assert not missing, "scripts/run-e2e-tests.sh no longer collects: " + ", ".join(sorted(missing))


def test_only_the_network_runner_collects_the_network_tests():
    network = _test_files(os.path.join("network", "test_*.py"))
    assert network, "no tests/network/test_*.py found; the split below would prove nothing"
    assert _collected_files(_root_pytest_args("run-network-tests.sh")) == network
    for script in ("run-tests.sh", "run-e2e-tests.sh"):
        collected = _collected_files(_root_pytest_args(script))
        assert not collected & network, f"scripts/{script} collects tests that need the network"


def test_cluster_helper_fails_without_a_kubeconfig(monkeypatch):
    # kubectl() is the entry point every phase gate goes through; a skip here is what let a gate
    # run with no cluster pass.
    monkeypatch.setattr(conftest, "KUBECONFIG_FILE", "")
    with pytest.raises(pytest.fail.Exception, match="KUBECONFIG_FILE is not set"):
        conftest.kubectl("get", "nodes")
