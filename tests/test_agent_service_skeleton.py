# ABOUTME: Renders the agent-service skeleton the way Backstage's fetch step does and checks the result:
# ABOUTME: its own contract test passes, its route strips its prefix, its Application carries its labels.
import json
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
HTTPROUTE_CRD = Path(
    REPO_ROOT, "solution", "platform", "2-ai-plane", "gateway-api", "manifests",
    "gateway.networking.k8s.io_httproutes.yaml",
)
PARAMETERS = {
    "name": "incident-triage",
    "description": "Governed agent service for incident triage",
    "owner": "group:default/network-operations",
    "systemMessage": "Summarize workload symptoms and recommend the next human check.",
    "modelConfig": "vllm-qwen3",
}
# One form field, alone or with text added as `(values.name + "text")`, then its filters.
FIELD = r'(?:(\w+)\.(\w+)|\(\s*(\w+)\.(\w+)\s*\+\s*("(?:[^"\\]|\\.)*")\s*\))'
EXPRESSION = re.compile(r"\$\{\{\s*" + FIELD + r"((?:\s*\|[^|}]+)*)\s*\}\}")
# None stands for a field the form left blank, which Backstage passes on as undefined. Nunjucks'
# `dump` is JSON.stringify, and it prints nothing for undefined.
FILTERS = {
    'default("")': lambda value: "" if value is None else value,
    "dump": lambda value: None if value is None else json.dumps(value, ensure_ascii=False),
}


def _scope(match):
    return match[1] or match[3]


def _filters(match):
    return [name.strip() for name in match[6].split("|")[1:]]


def _evaluate(match, values):
    """The value an expression stands for. A name the template does not define raises KeyError."""
    value = values[match[2] or match[4]]
    if match[5]:
        value += json.loads(match[5])
    for name in _filters(match):
        value = FILTERS[name](value)
    return value


def _substitute(text, values):
    """Fill in `values.name` expressions with the filters above, the only kind the skeleton uses.

    Any other expression stays as it is, so the skeleton's placeholder test reports it.
    """
    def fill(match):
        if _scope(match) != "values" or not FILTERS.keys() >= set(_filters(match)):
            return match[0]
        value = _evaluate(match, values)
        return "" if value is None else value
    return EXPRESSION.sub(fill, text)


def render_agent_service(out, **form):
    """Write the generated repository to `out`, with the values the template's fetch step passes.

    `form` replaces fields of PARAMETERS.
    """
    parameters = {**PARAMETERS, **form}
    template = yaml.safe_load((AGENT_SERVICE / "template.yaml").read_text())
    (fetch,) = [s for s in template["spec"]["steps"] if s["action"] == "fetch:template"]
    values = {}
    for name, expression in fetch["input"]["values"].items():
        match = EXPRESSION.fullmatch(expression)
        assert match and _scope(match) == "parameters", f"{name} is not one form field: {expression}"
        values[name] = _evaluate(match, parameters)
    skeleton = AGENT_SERVICE / fetch["input"]["url"]
    for source in sorted(skeleton.rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts:
            target = out / source.relative_to(skeleton)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(_substitute(source.read_text(), values))
    return out


# Page 223 of the book prints this line under the form's own text.
READ_ONLY = "Operate read-only. Cite evidence and escalate uncertainty."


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


@pytest.mark.parametrize("message", [
    "Summarize workload symptoms.\nRecommend the next human check.",
    "Rules:\n\n  - Say \"unknown\" when unsure. # always\n\t- Never restart a pod.\n",
    "  An indented first line.\nA second line with a \\ backslash: kept.",
])
def test_a_system_message_of_several_lines_keeps_every_line(tmp_path, message):
    render_agent_service(tmp_path, systemMessage=message)
    agent = yaml.safe_load((tmp_path / "manifests" / "agent.yaml").read_text())
    assert agent["spec"]["declarative"]["systemMessage"] == f"{message}\n{READ_ONLY}"


def test_a_generated_agent_is_told_to_operate_read_only(rendered):
    agent = yaml.safe_load((rendered / "manifests" / "agent.yaml").read_text())
    message = agent["spec"]["declarative"]["systemMessage"]
    assert message.splitlines() == [PARAMETERS["systemMessage"], READ_ONLY]


@pytest.mark.parametrize("description", [
    "Triage: incidents",
    "\"Triage\" is the platform team's first step",
    "Triage #1 # for incidents",
    "# Triage",
    "123",
])
def test_a_description_keeps_its_text(tmp_path, description):
    render_agent_service(tmp_path, description=description)
    component = yaml.safe_load((tmp_path / "catalog-info.yaml").read_text())
    assert component["metadata"]["description"] == description


def test_a_blank_description_is_still_a_string(tmp_path):
    """The form does not require one, and the catalog refuses a null: "must be string"."""
    render_agent_service(tmp_path, description=None)
    component = yaml.safe_load((tmp_path / "catalog-info.yaml").read_text())
    assert component["metadata"]["description"] == ""


def test_every_other_form_value_keeps_its_text(tmp_path):
    """YAML reads each of these as something else, or not at all, when it is not quoted."""
    render_agent_service(tmp_path, name="123", owner="Team: network # 1", modelConfig="true")
    agent, route, component = (
        yaml.safe_load((tmp_path / name).read_text())
        for name in ("manifests/agent.yaml", "manifests/httproute.yaml", "catalog-info.yaml")
    )
    assert agent["metadata"]["name"] == "123"
    assert agent["spec"]["declarative"]["modelConfig"] == "true"
    assert route["metadata"]["name"] == "123"
    assert route["spec"]["rules"][0]["backendRefs"][0]["name"] == "123"
    assert component["metadata"]["name"] == "123"
    assert component["metadata"]["annotations"]["argocd/app-name"] == "123"
    assert component["spec"]["owner"] == "Team: network # 1"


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


def _missing_defaults(schema, value, where):
    """Every field the CRD would fill in under a value: its path and the default."""
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from _missing_defaults(schema.get("items", {}), item, f"{where}[{index}]")
    elif isinstance(value, dict):
        for name, field in schema.get("properties", {}).items():
            if name in value:
                yield from _missing_defaults(field, value[name], f"{where}.{name}")
            elif "default" in field:
                yield f"{where}.{name}", field["default"]


def test_the_generated_route_states_every_default_the_api_server_adds(rendered):
    """Argo CD compares the route in Git with the one in the cluster.

    A field the CRD fills in is missing from Git, so the Application stays OutOfSync after every
    sync. The publisher's cluster run of 2026-12-29 showed it with this same route.
    """
    route = yaml.safe_load((rendered / "manifests" / "httproute.yaml").read_text())
    crd = yaml.safe_load(HTTPROUTE_CRD.read_text())
    version = route["apiVersion"].split("/")[1]
    (schema,) = [
        v["schema"]["openAPIV3Schema"]["properties"]["spec"]
        for v in crd["spec"]["versions"] if v["name"] == version
    ]
    missing = dict(_missing_defaults(schema, route["spec"], "spec"))
    assert not missing, f"the generated route leaves these to the API server: {missing}"


def test_a_generated_application_carries_its_repository_label():
    """The book prints both labels, and its tests select the Application by the repository one."""
    appset = yaml.safe_load((SELF_SERVICE / "applicationset.yaml").read_text())
    assert appset["spec"]["template"]["metadata"].get("labels") == {
        "app.kubernetes.io/managed-by": "agent-services",
        "agentic-platform.io/repository": "{{ .repository }}",
    }
