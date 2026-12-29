# ABOUTME: Renders the agent-service skeleton the way Backstage's fetch step does and checks the result:
# ABOUTME: its own contract test passes, its route strips its prefix, its Application carries its labels.
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from conftest import REPO_ROOT

SELF_SERVICE = Path(REPO_ROOT, "solution", "platform", "3-self-service")
AGENT_SERVICE = SELF_SERVICE / "agent-service"
PARAMETERS = {
    "name": "incident-triage",
    "description": "Governed agent service for incident triage",
    "owner": "group:default/network-operations",
    "systemMessage": "Summarize workload symptoms and recommend the next human check.",
    "modelConfig": "vllm-qwen3",
}
EXPRESSION = re.compile(r"\$\{\{\s*(\w+)\.(\w+)\s*\}\}")


def _substitute(text, scope, values):
    """Fill in `scope.name` expressions, the only kind this template uses.

    Any other expression stays as it is, so the skeleton's placeholder test reports it. A name the
    template does not define raises KeyError.
    """
    return EXPRESSION.sub(lambda m: values[m[2]] if m[1] == scope else m[0], text)


def render_agent_service(out):
    """Write the generated repository to `out`, with the values the template's fetch step passes."""
    template = yaml.safe_load((AGENT_SERVICE / "template.yaml").read_text())
    (fetch,) = [s for s in template["spec"]["steps"] if s["action"] == "fetch:template"]
    values = {
        name: _substitute(expression, "parameters", PARAMETERS)
        for name, expression in fetch["input"]["values"].items()
    }
    skeleton = AGENT_SERVICE / fetch["input"]["url"]
    for source in sorted(skeleton.rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts:
            target = out / source.relative_to(skeleton)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(_substitute(source.read_text(), "values", values))
    return out


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    return render_agent_service(tmp_path_factory.mktemp("rendered") / PARAMETERS["name"])


def test_a_generated_service_passes_its_own_contract_test(rendered):
    """The command is the one the generated README gives, less uv.

    The generated repository sits inside this one here, so its pytest is told not to read this
    repository's configuration.
    """
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-c", os.devnull,
         "--rootdir=.", "--confcutdir=.", "tests/test_contract.py"],
        cwd=rendered, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r"^4 passed in ", result.stdout, re.M), result.stdout


def test_the_generated_route_strips_its_prefix(rendered):
    """The agent serves its card at /.well-known/agent-card.json and nowhere under /agents/<name>.

    tests/network/test_agent_service_route.py shows this against the pinned kagent image.
    """
    route = yaml.safe_load((rendered / "manifests" / "httproute.yaml").read_text())
    (rule,) = route["spec"]["rules"]
    assert rule.get("filters") == [{
        "type": "URLRewrite",
        "urlRewrite": {"path": {"type": "ReplacePrefixMatch", "replacePrefixMatch": "/"}},
    }]


def test_a_generated_application_carries_its_repository_label():
    """The book prints both labels, and its tests select the Application by the repository one."""
    appset = yaml.safe_load((SELF_SERVICE / "applicationset.yaml").read_text())
    assert appset["spec"]["template"]["metadata"].get("labels") == {
        "app.kubernetes.io/managed-by": "agent-services",
        "agentic-platform.io/repository": "{{ .repository }}",
    }
