# ABOUTME: Holds the three files that explain why inject-python does nothing to what kagent does:
# ABOUTME: it copies an Agent's annotations onto the Deployment's metadata, not its pod template.
#
# At v0.10.0 kagent's manifest_builder.go clones the Agent's annotations in objectMeta(), which the
# Deployment's metadata builds on, and buildPodTemplate() leaves them out. The files used to say the
# annotations never reached the Deployment at all (packt-agentic-devops#112).
import os
import re

import pytest

from conftest import REPO_ROOT

FILES = [
    "AGENTS.md",
    "solution/platform/2-ai-plane/kagent/application.yaml",
    "docs/fleet/09-lessons-learned.md",
]
CLAIM = re.compile(
    r"kagent (controller )?copies (the )?Agent (CR's )?annotations onto the metadata of the "
    r"Deployment it generates but not onto its pod template"
)
DENIAL = re.compile(r"does not copy (the )?Agent (CR's )?annotations")


def _unwrapped(path):
    """The file as one line, without the line breaks and YAML comment marks inside a sentence."""
    with open(os.path.join(REPO_ROOT, path), encoding="utf-8") as fh:
        return re.sub(r"\s*\n\s*(#+\s*)?", " ", fh.read())


@pytest.mark.parametrize("path", FILES)
def test_file_says_where_kagent_puts_agent_annotations(path):
    text = _unwrapped(path)
    assert CLAIM.search(text), (
        f"{path} must say kagent copies an Agent's annotations onto the Deployment's metadata "
        "but not onto its pod template"
    )
    assert not DENIAL.search(text), f"{path} says kagent does not copy the Agent's annotations"
