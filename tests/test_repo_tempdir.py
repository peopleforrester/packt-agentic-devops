# ABOUTME: Gate on temp files that follow $TMPDIR: every mktemp in scripts/ and both pytest suites
# ABOUTME: must write under the checkout's git-ignored tmp/, never the operator's system tempdir.
#
# A bare `mktemp` or a pytest `tmp_path` with no basetemp lands in $TMPDIR, which on an operator
# machine is the shared system tempdir (packt-agentic-devops#90). Keeping scratch under the repo's
# tmp/ puts it next to the work that made it, and .gitignore keeps it out of commits.
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import REPO_ROOT

REPO_TMP = Path(REPO_ROOT) / "tmp"
SCRIPTS = Path(REPO_ROOT) / "scripts"
FLEET_LIB = SCRIPTS / "provision" / "fleet" / "lib.sh"
DISTRIBUTION = "scripts/provision/distribution"
MKTEMP = re.compile(r"(?<![\w-])mktemp\b")


def _code_lines(path):
    # Comment lines are prose, not invocations.
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.lstrip().startswith("#"):
            yield number, line


def _scripts_calling_mktemp():
    found = []
    for path in sorted(SCRIPTS.rglob("*.sh")):
        if any(MKTEMP.search(line) for _, line in _code_lines(path)):
            found.append(path)
    return found


def test_the_scan_finds_the_known_mktemp_callers():
    # Guards the scan itself: if the regex stopped matching, every check below would pass vacuously.
    names = {p.relative_to(SCRIPTS).as_posix() for p in _scripts_calling_mktemp()}
    assert {
        "provision/fleet/fleet.sh",
        "provision/fleet/tests/watch.sh",
        "provision/fleet/tests/run-gate.sh",
        "provision/gen-pool.sh",
        "ship-audit-to-loki.sh",
    } <= names


def test_every_mktemp_in_scripts_writes_under_repo_tmp():
    offenders = []
    for path in _scripts_calling_mktemp():
        for number, line in _code_lines(path):
            if MKTEMP.search(line) and '-p "${REPO_TMP}"' not in line:
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()}")
    assert not offenders, f'these mktemp calls do not pass -p "${{REPO_TMP}}": {offenders}'


def test_every_mktemp_caller_creates_repo_tmp_before_using_it():
    # tmp/ is git-ignored, so a fresh clone does not have it, and mktemp -p fails on a missing dir.
    offenders = []
    for path in _scripts_calling_mktemp():
        body = path.read_text()
        created = body.find('mkdir -p "${REPO_TMP}"')
        first = MKTEMP.search(body)
        if created == -1 or created > first.start():
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, f'these scripts call mktemp before mkdir -p "${{REPO_TMP}}": {offenders}'


def _repo_tmp_as_defined_by(path):
    # Evaluate only the script's REPO_TMP definition (and what it depends on) in a real bash, so
    # the assertion is on the path the script computes, not on how the line is spelled.
    if path.parent.name == "fleet" or path.parent.parent.name == "fleet":
        snippet = f'source "{FLEET_LIB}"; printf %s "${{REPO_TMP}}"'
    else:
        lines = [
            line for _, line in _code_lines(path)
            if line.startswith(("SCRIPT_DIR=", "REPO_ROOT=", "REPO_TMP="))
        ]
        assert any(l.startswith("REPO_TMP=") for l in lines), f"{path} does not define REPO_TMP"
        snippet = "\n".join(lines) + '\nprintf %s "${REPO_TMP}"'
        # BASH_SOURCE[0] inside `bash -c` is empty; give the snippet the script's own location.
        snippet = snippet.replace("${BASH_SOURCE[0]}", str(path))
    out = subprocess.run(
        ["bash", "-c", snippet], check=True, capture_output=True, text=True, cwd="/"
    )
    return Path(out.stdout)


def test_every_mktemp_caller_resolves_repo_tmp_to_the_checkout_tmp_dir():
    for path in _scripts_calling_mktemp():
        assert _repo_tmp_as_defined_by(path) == REPO_TMP, f"{path} resolves REPO_TMP elsewhere"


def test_repo_tmp_is_git_ignored():
    result = subprocess.run(
        ["git", "check-ignore", "-q", "tmp/probe"], cwd=REPO_ROOT, check=False
    )
    assert result.returncode == 0, "tmp/ is not git-ignored, so scratch files could be committed"


def _tmp_path_in_a_fresh_checkout(checkout, suite_dir, cwd):
    # Runs real pytest on a suite's own conftest.py and pyproject.toml, copied into a checkout that
    # has no tmp/ yet, as after a clone. This checkout may already have a tmp/, and $TMPDIR may
    # point inside it, so asserting on the tmp_path this suite was handed would prove neither.
    suite = checkout / suite_dir
    suite.mkdir(parents=True, exist_ok=True)
    for name in ("conftest.py", "pyproject.toml"):
        shutil.copy(Path(REPO_ROOT) / suite_dir / name, suite / name)
    probe = suite / "test_probe.py"
    probe.write_text(
        "import os\n"
        "from pathlib import Path\n\n\n"
        "def test_probe(tmp_path):\n"
        "    Path(os.environ['PROBE_OUT']).write_text(str(tmp_path))\n"
    )
    system_tmp = checkout.parent / "system-tmp"
    system_tmp.mkdir()
    out = checkout.parent / "probe-out"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env.update(TMPDIR=str(system_tmp), PROBE_OUT=str(out))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(probe)],
        cwd=checkout / cwd, env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not list(system_tmp.iterdir()), "pytest wrote to $TMPDIR"
    return Path(out.read_text())


@pytest.mark.parametrize("cwd", [".", "scripts"])
def test_root_suite_basetemp_is_under_tmp_in_a_fresh_checkout(tmp_path, cwd):
    # components-check.yml runs pytest from scripts/, scripts/run-tests.sh from the repo root.
    checkout = tmp_path / "checkout"
    (checkout / cwd).mkdir(parents=True)
    handed_out = _tmp_path_in_a_fresh_checkout(checkout, ".", cwd)
    assert handed_out.is_relative_to(checkout / "tmp" / "pytest"), handed_out


@pytest.mark.parametrize("cwd", [".", DISTRIBUTION])
def test_distribution_suite_basetemp_is_under_tmp_in_a_fresh_checkout(tmp_path, cwd):
    # Its own subdirectory: pytest empties its basetemp at the start of a run, so a shared one would
    # let either suite delete the other's files.
    checkout = tmp_path / "checkout"
    handed_out = _tmp_path_in_a_fresh_checkout(checkout, DISTRIBUTION, cwd)
    assert handed_out.is_relative_to(checkout / "tmp" / "pytest-distribution"), handed_out
