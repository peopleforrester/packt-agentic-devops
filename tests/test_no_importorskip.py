# ABOUTME: Proves no test file in tests/, scripts/ or the distribution app skips on a missing
# ABOUTME: dependency: pytest collection with yaml, jsonschema and requests gone errors, never skips.
#
# packt-agentic-devops#89 replaced every pytest.importorskip with a plain import, so a run missing a
# dependency fails collection instead of exiting 0 on skipped tests. Each test here drives pytest's
# own collection of those files in a child process, through tests/importorskip_probe.py, which
# records every importorskip call and every collection outcome.
import glob
import json
import os
import re
import subprocess
import sys

import conftest

REPO_ROOT = conftest.REPO_ROOT

# The dependencies the removed importorskip calls guarded.
GUARDED_DEPENDENCIES = ("yaml", "jsonschema", "requests")


def _test_files():
    patterns = ("tests/test_*.py", "scripts/test_*.py", "scripts/provision/distribution/test_*.py")
    return sorted(
        os.path.relpath(path, REPO_ROOT)
        for pattern in patterns
        for path in glob.glob(os.path.join(REPO_ROOT, pattern))
    )


def _collect(tmp_path, blocked=()):
    files = _test_files()
    assert files, "no test files found; the collection below would prove nothing"
    report_path = tmp_path / "importorskip-probe.json"
    env = {k: v for k, v in os.environ.items() if k not in ("KUBECONFIG_FILE", "EXPECTED_CONTEXT")}
    env["PYTHONPATH"] = os.pathsep.join(
        [os.path.join(REPO_ROOT, "tests"), *filter(None, [env.get("PYTHONPATH")])]
    )
    env["IMPORTORSKIP_PROBE_REPORT"] = str(report_path)
    env["IMPORTORSKIP_PROBE_BLOCK"] = ",".join(blocked)
    res = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "-p", "importorskip_probe", *files],
        cwd=REPO_ROOT, capture_output=True, text=True, env=env, timeout=300,
    )
    assert report_path.exists(), f"the probe wrote no report:\n{res.stdout}\n{res.stderr}"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    unreported = set(files) - set(report["modules"])
    assert not unreported, "collection never reached: " + ", ".join(sorted(unreported))
    return report


def _calls(report):
    return [f"{os.path.relpath(c['file'], REPO_ROOT)}:{c['line']}" for c in report["calls"]]


def _skipped(report):
    return sorted(path for path, entry in report["modules"].items() if entry["outcome"] == "skipped")


def test_missing_dependency_fails_collection_instead_of_skipping(tmp_path):
    report = _collect(tmp_path, blocked=GUARDED_DEPENDENCIES)
    assert not report["calls"], "test files call importorskip: " + ", ".join(_calls(report))
    assert not _skipped(report), (
        "collection skipped on a missing dependency instead of failing: " + ", ".join(_skipped(report))
    )
    missing = {
        path: name
        for path, entry in report["modules"].items()
        if entry["outcome"] == "failed"
        and (match := re.search(r"No module named '([\w.]+)'", entry.get("detail", "")))
        and (name := match.group(1)).partition(".")[0] in GUARDED_DEPENDENCIES
    }
    # Without at least one such failure the block above did not take effect and the run proved nothing.
    assert missing, "no test file failed collection on a blocked dependency"


def test_no_loaded_test_module_references_importorskip(tmp_path):
    # Module-level calls show up as calls; a call inside a test or fixture only runs when the test
    # does, so the code of every function the collected modules define is searched for the name too.
    report = _collect(tmp_path)
    assert not report["calls"], "test files call importorskip: " + ", ".join(_calls(report))
    assert not _skipped(report), "collection skipped: " + ", ".join(_skipped(report))
    platform_files = {f for f in _test_files() if not f.startswith("scripts/provision/distribution/")}
    not_loaded = platform_files - set(report["loaded"])
    assert not not_loaded, "platform test files did not load, so were not searched: " + ", ".join(
        sorted(not_loaded)
    )
    assert not report["references"], "test code references importorskip: " + json.dumps(
        report["references"], indent=2
    )
