# ABOUTME: Points this app's pytest tmp_path at the repo's git-ignored tmp/, not $TMPDIR, so test
# ABOUTME: scratch never lands in the operator's system tempdir.
from pathlib import Path

import pytest

REPO_TMP = Path(__file__).resolve().parents[3] / "tmp"


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # Set here, not as --basetemp in addopts: pytest resolves that against the working directory and
    # does not create its parent, and a fresh clone has no tmp/. pytest empties the basetemp at the
    # start of each run, so it differs from the root suite's.
    if config.option.basetemp is None:
        REPO_TMP.mkdir(exist_ok=True)
        config.option.basetemp = str(REPO_TMP / "pytest-distribution")
