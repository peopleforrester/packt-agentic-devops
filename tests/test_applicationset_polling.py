# ABOUTME: Holds the ApplicationSet's polling interval well inside the form-to-trace target, because
# ABOUTME: Argo CD's default for an SCM generator is 30 minutes and nothing reports the wait.
import os
import re

import yaml

from conftest import REPO_ROOT

APPLICATIONSET = os.path.join(
    REPO_ROOT, "solution", "platform", "3-self-service", "applicationset.yaml"
)
PHASE_SPEC = os.path.join(REPO_ROOT, "spec", "phases", "phase-7-self-service.md")


def _form_to_trace_target_seconds():
    with open(PHASE_SPEC, encoding="utf-8") as f:
        found = re.search(r"form to trace under (\d+) minutes", f.read())
    assert found, f"{PHASE_SPEC} no longer states the form-to-trace target this test reads"
    return int(found.group(1)) * 60


def test_a_generated_repo_is_found_well_inside_the_form_to_trace_target():
    """The interval may use a quarter of the target.

    The rest is for Argo CD to sync the service, the agent to start and its first trace to arrive.
    """
    with open(APPLICATIONSET, encoding="utf-8") as f:
        (generator,) = yaml.safe_load(f)["spec"]["generators"]
    interval = generator["scmProvider"].get("requeueAfterSeconds")
    assert interval, "requeueAfterSeconds is unset, so Argo CD polls Gitea every 30 minutes"
    target = _form_to_trace_target_seconds()
    assert interval <= target / 4, f"polling every {interval}s is too slow for a {target}s target"
