# ABOUTME: Static gate on the GitHub Actions workflows: every action reference names a tag that the
# ABOUTME: action's publisher actually maintains, so a job cannot fail at setup on an unresolvable ref.
#
# astral-sh/setup-uv stopped publishing floating major tags after v7: v8 onward exist only as full
# vX.Y.Z tags. `astral-sh/setup-uv@v10` therefore resolves to nothing, GitHub fails the job while
# preparing it, and no test runs (packt-agentic-devops#83).
import glob
import os
import re

import yaml

from conftest import REPO_ROOT

WORKFLOW_DIR = os.path.join(REPO_ROOT, ".github", "workflows")

# Actions whose publisher maintains only full version tags, so a bare major ref never resolves.
FULL_VERSION_ONLY = {"astral-sh/setup-uv"}
FULL_VERSION = re.compile(r"^v\d+\.\d+\.\d+$")


def _uses_refs():
    refs = []
    for path in sorted(glob.glob(os.path.join(WORKFLOW_DIR, "*.yml"))):
        with open(path, encoding="utf-8") as fh:
            workflow = yaml.safe_load(fh)
        for job in (workflow.get("jobs") or {}).values():
            for step in job.get("steps") or []:
                if "uses" in step:
                    refs.append((os.path.basename(path), step["uses"]))
    return refs


def test_workflows_reference_actions():
    actions = {uses.split("@", 1)[0] for _, uses in _uses_refs()}
    assert "astral-sh/setup-uv" in actions, "the tests workflow installs uv with setup-uv"


def test_full_version_only_actions_are_pinned_to_a_full_version():
    for workflow, uses in _uses_refs():
        action, _, ref = uses.partition("@")
        if action in FULL_VERSION_ONLY:
            assert FULL_VERSION.match(ref), (
                f"{workflow}: {uses} must name a full vX.Y.Z tag; {action} publishes no major tags"
            )
