# ABOUTME: Fails when components.yaml pins something other than what the manifests install.
# ABOUTME: The lock is generated from components.yaml, so this is what ties the lock to the cluster.
#
# test_versions_lock.py proves versions.lock.md agrees with components.yaml. It cannot see a pin
# that is missing from both, or one both agree on and the manifests do not use. In October 2026 a
# print check of chapter 8 found exactly that: the lock listed vLLM with no image while the
# InferenceService ran a baked image, components.yaml still described a flag v0.23 rejects, and
# kserve-crd was installed at wave 1 but pinned nowhere. Every one of those passed.
import glob
import os
import re
import shlex

import pytest
import yaml

from conftest import REPO_ROOT

PLATFORM = os.path.join(REPO_ROOT, "solution", "platform")
INFERENCE_SERVICE = os.path.join(
    PLATFORM, "2-ai-plane", "vllm", "manifests", "inferenceservice.yaml")
VLLM_DOCKERFILE = os.path.join(REPO_ROOT, "images", "vllm-qwen3", "Dockerfile")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")

# The charts installed before ArgoCD can install anything, by the file that runs the helm command.
# The targetRevision check below reads only Applications, so it cannot see these commands drift.
BOOTSTRAP_INSTALLS = {
    "scripts/provision/vtt/apply.sh": {"aws-load-balancer-controller", "gitea"},
    "copy-paste-commands.md": {"argo-cd"},
    "solution/platform/0-bootstrap/README.md": {"argo-cd"},
}
# The versioned components each phase spec tells the agent to install: the words the spec writes
# before the parenthesis that holds the version, against the name in components.yaml.
PHASE_SPECS = {
    "phase-1-foundation.md": {
        "ArgoCD": "argo-cd",
        "cert-manager": "cert-manager",
        "OpenBao": "openbao",
        "External Secrets Operator": "external-secrets",
        "Kyverno": "kyverno",
    },
    "phase-2-observability.md": {
        "kube-prometheus-stack": "kube-prometheus-stack",
        "Loki": "loki",
        "Tempo": "tempo",
        "OpenTelemetry Collector": "opentelemetry-collector",
        "OpenTelemetry Operator": "opentelemetry-operator",
    },
    "phase-3-portal.md": {
        "Backstage": "backstage",
        "KEDA": "keda",
        "Argo Workflows": "argo-workflows",
        "Argo Events": "argo-events",
        "Argo Rollouts": "argo-rollouts",
    },
    "phase-4-ai-gateway.md": {
        "Gateway API standard CRDs": "gateway-api",
        "kgateway": "kgateway",
        "agentgateway": "agentgateway",
    },
    "phase-5-agent-runtime.md": {
        "kagent": "kagent",
        "LLM Guard": "llm-guard",
        "OpenLLMetry": "openllmetry",
    },
    "phase-6-model-serving.md": {
        "KServe": "kserve",
        "llm-d": "llm-d",
    },
}
# The Phase 6 spec names vLLM by its image tag, with no parenthesis to read.
PHASE_SPEC_IMAGE_TAGS = {"phase-6-model-serving.md": ["vllm"]}
# Versions that date an upstream change, so they stay put when the pin moves.
PHASE_SPEC_HISTORY = {"phase-3-portal.md": {"default since v1.49.0"}}
VERSION = re.compile(r"v?\d+\.\d+\.\d+")
# The component whose namespace each phase spec states, in the order the spec states them.
PHASE_SPEC_NAMESPACES = {
    "phase-0-preflight.md": ["argo-cd"],
    "phase-4-ai-gateway.md": ["kgateway", "agentgateway"],
    "phase-5-agent-runtime.md": ["kagent"],
}
# Reads "into the kagent namespace", "the `argocd` namespace" and "into kgateway-system".
NAMESPACE = re.compile(
    r"([a-z0-9-]+)`? namespace\b"
    r"|\binto (?!the\b|your\b)`?([a-z0-9-]+)(?![a-z0-9-]|`? namespace\b)")


def _components():
    with open(os.path.join(REPO_ROOT, "components.yaml")) as handle:
        return yaml.safe_load(handle)["components"]


def _component(name):
    return next(c for c in _components() if c["name"] == name)


def _application_charts():
    """Return [(path, chart, targetRevision)] for every Helm source an Application installs."""
    found = []
    for path in glob.glob(os.path.join(PLATFORM, "**", "*.yaml"), recursive=True):
        with open(path) as handle:
            try:
                docs = list(yaml.safe_load_all(handle))
            except yaml.YAMLError:
                continue
        for doc in docs:
            if not isinstance(doc, dict) or doc.get("kind") != "Application":
                continue
            spec = doc.get("spec") or {}
            sources = list(spec.get("sources") or []) + [spec.get("source") or {}]
            for source in sources:
                if source.get("chart"):
                    found.append((os.path.relpath(path, REPO_ROOT), source["chart"],
                                  str(source.get("targetRevision"))))
    return found


def _chart_pins():
    """Return {chart_name: version} for every chart components.yaml pins, CRD charts included."""
    pins = {}
    for component in _components():
        if component.get("chart_name"):
            pins[component["chart_name"]] = str(component["chart_version"])
        crd = component.get("crd_chart")
        if crd:
            pins[crd["name"]] = str(crd["version"])
    return pins


def _read(relative_path):
    with open(os.path.join(REPO_ROOT, relative_path), encoding="utf-8") as handle:
        return handle.read()


def _helm_installs(relative_path):
    """Return {chart: version} for each helm install command in a shell script or Markdown file."""
    text = _read(relative_path)
    constants = dict(re.findall(r'^readonly (\w+)="([^"]*)"$', text, re.MULTILINE))
    installs = {}
    for line in text.replace("\\\n", " ").splitlines():
        command = re.match(r"\s*helm (?:upgrade --install|install) (.*)", line)
        if not command:
            continue
        # The arguments are: release name, chart, then flags.
        args = shlex.split(command.group(1))
        assert "--version" in args, f"{relative_path}: helm installs {args[1]} with no --version"
        version = args[args.index("--version") + 1]
        variable = re.fullmatch(r"\$\{(\w+)\}", version)
        installs[args[1].split("/")[-1]] = constants[variable.group(1)] if variable else version
    return installs


def _inference_service_container():
    with open(INFERENCE_SERVICE) as handle:
        doc = yaml.safe_load(handle)
    return doc["spec"]["predictor"]["containers"][0]


def test_application_charts_were_found():
    """A glob that matches nothing would make the pin check below pass vacuously."""
    assert len(_application_charts()) >= 20


def test_every_application_chart_is_pinned_at_its_target_revision():
    """Each chart an Application installs, CRD charts included, is pinned at the same version.

    A CRD chart installed at wave 1 is part of what the platform runs. Leaving it out of
    components.yaml leaves it out of the lock too, and a reader checking what to upgrade misses it.
    """
    pins = _chart_pins()
    problems = []
    for path, chart, revision in _application_charts():
        if chart not in pins:
            problems.append(f"{path}: installs chart {chart}, which components.yaml does not pin")
        elif pins[chart] != revision:
            problems.append(f"{path}: installs {chart} {revision}, components.yaml pins {pins[chart]}")
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("path", BOOTSTRAP_INSTALLS)
def test_bootstrap_helm_commands_install_the_pinned_charts(path):
    """What provisioning installs is what the later sync adopts, so both use the one pin."""
    pins = _chart_pins()
    assert _helm_installs(path) == {chart: pins[chart] for chart in BOOTSTRAP_INSTALLS[path]}


@pytest.mark.parametrize("spec", PHASE_SPECS)
def test_phase_spec_names_the_pinned_versions(spec):
    """The agent builds a phase from this file, so a stale version here is the one it installs."""
    text = _read(os.path.join("spec", "phases", spec))
    problems = []
    pinned = {_component(name)["app_version"] for name in PHASE_SPEC_IMAGE_TAGS.get(spec, [])}
    for label, name in PHASE_SPECS[spec].items():
        pin = _component(name)
        chart, app = pin["chart_version"], pin["app_version"]
        expected = f"chart {chart}, app {app}" if chart else app
        pinned.update(VERSION.findall(expected))
        stated = re.findall(rf"(?<![\w-]){re.escape(label)} \(([^()]+)\)", text)
        if not stated:
            problems.append(f"{label}: no version stated, components.yaml pins {expected}")
        for words in stated:
            if not re.search(rf"(?:^|\s){re.escape(expected)}$", words):
                problems.append(f"{label}: states ({words}), components.yaml pins {expected}")
    # A version written any other way would escape the comparison above.
    for phrase in PHASE_SPEC_HISTORY.get(spec, ()):
        assert phrase in text, f"{spec} no longer says '{phrase}', remove it from the history"
        text = text.replace(phrase, "")
    versions = set(VERSION.findall(text))
    problems += [f"{v} is not a pin of this phase's components" for v in sorted(versions - pinned)]
    problems += [f"{v} is pinned and not stated" for v in sorted(pinned - versions)]
    assert not problems, f"{spec}:\n" + "\n".join(problems)


def test_every_versioned_phase_spec_is_checked():
    """A phase file that names a version and is missing from PHASE_SPECS would go unread."""
    folder = os.path.join(REPO_ROOT, "spec", "phases")
    versioned = {f for f in os.listdir(folder)
                 if VERSION.search(_read(os.path.join("spec", "phases", f)))}
    assert versioned == set(PHASE_SPECS)


@pytest.mark.parametrize("spec", sorted(os.listdir(os.path.join(REPO_ROOT, "spec", "phases"))))
def test_phase_spec_names_the_pinned_namespaces(spec):
    """The phase gate looks for a component's pods in its pinned namespace, so the spec names it.

    A phase file missing from PHASE_SPEC_NAMESPACES is expected to state no namespace at all, so
    one added to any file fails here until its component is listed.
    """
    text = _read(os.path.join("spec", "phases", spec))
    stated = [before or after for before, after in NAMESPACE.findall(text)]
    components = PHASE_SPEC_NAMESPACES.get(spec, [])
    pinned = [_component(name)["namespace"] for name in components]
    assert stated == pinned, (
        f"{spec} states the namespaces {stated}, components.yaml gives {pinned} for {components}"
    )


def test_crd_charts_move_with_their_parent():
    """A CRD chart is released in lockstep with its parent chart, so the two pins are equal."""
    problems = [
        f"{c['name']}: {c['crd_chart']['name']} {c['crd_chart']['version']} "
        f"against {c['chart_name']} {c['chart_version']}"
        for c in _components()
        if c.get("crd_chart") and str(c["crd_chart"]["version"]) != str(c["chart_version"])
    ]
    assert not problems, "\n".join(problems)


def test_vllm_image_pin_is_the_image_the_inference_service_runs():
    image = _component("vllm").get("image") or {}
    assert image.get("reference") == _inference_service_container()["image"], (
        "components.yaml vllm.image.reference must be the image inferenceservice.yaml runs"
    )


def test_vllm_image_pin_carries_digests():
    """A tag on GHCR can be pushed over; the digest says which build the pin means."""
    image = _component("vllm")["image"]
    for key in ("digest", "base_digest"):
        assert DIGEST.match(str(image.get(key, ""))), f"vllm.image.{key} is not a sha256 digest"
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", str(image.get("resolved_on", ""))), (
        "vllm.image.resolved_on must date when the digests were read"
    )


def test_vllm_image_base_is_what_the_dockerfile_builds_from():
    with open(VLLM_DOCKERFILE) as handle:
        bases = [line.split()[1] for line in handle if line.startswith("FROM ")]
    assert bases == [_component("vllm")["image"]["base"]]


def test_vllm_notes_match_the_manifest_flags():
    """The notes once kept `--device cpu`, which v0.23 rejects, and a KV cache the pod OOMs at."""
    notes = _component("vllm")["notes"]
    container = _inference_service_container()
    assert not re.search(r"--device[ =]cpu", notes), (
        "the vllm notes set --device cpu, which v0.23 vllm serve rejects"
    )
    for arg in container["args"]:
        flag = arg.split("=")[0]
        assert flag not in notes or arg in notes, f"the vllm notes give {flag} a different value"
    cache = next(e["value"] for e in container["env"] if e["name"] == "VLLM_CPU_KVCACHE_SPACE")
    stated = re.findall(r"VLLM_CPU_KVCACHE_SPACE\s+(\d+)", notes)
    assert stated == [cache], (
        f"the vllm notes state VLLM_CPU_KVCACHE_SPACE {stated}, the manifest sets {cache}"
    )


def test_sys_nice_is_explained_by_what_vllm_documents():
    """vLLM's v0.23.0 CPU guide adds SYS_NICE for the get_mempolicy NUMA syscall."""
    with open(INFERENCE_SERVICE) as handle:
        text = handle.read()
    assert "thread affinity" not in text
    assert "get_mempolicy" in text


def test_lock_lists_the_vllm_image_and_its_digests():
    image = _component("vllm")["image"]
    with open(os.path.join(REPO_ROOT, "versions.lock.md")) as handle:
        lock = handle.read()
    for key in ("reference", "digest", "base", "base_digest"):
        assert image[key] in lock, f"versions.lock.md does not list vllm.image.{key}"


def test_lock_lists_every_crd_chart():
    with open(os.path.join(REPO_ROOT, "versions.lock.md")) as handle:
        lock = handle.read()
    missing = [
        c["crd_chart"]["name"] for c in _components()
        if c.get("crd_chart") and f"| {c['crd_chart']['name']} |" not in lock
    ]
    assert not missing, f"CRD charts absent from versions.lock.md: {missing}"
