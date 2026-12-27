# ABOUTME: Points the root pytest suite's tmp_path at the checkout's git-ignored tmp/, not $TMPDIR,
# ABOUTME: so test scratch never lands in the operator's system tempdir. Helpers: tests/conftest.py.
from pathlib import Path

import pytest

REPO_TMP = Path(__file__).resolve().parent / "tmp"


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # Set here, not as --basetemp in addopts: pytest resolves that against the working directory and
    # does not create its parent, and a fresh clone has no tmp/. pytest empties the basetemp at the
    # start of each run, so it is a subdirectory of tmp/ and differs from the distribution suite's.
    if config.option.basetemp is None:
        REPO_TMP.mkdir(exist_ok=True)
        config.option.basetemp = str(REPO_TMP / "pytest")
