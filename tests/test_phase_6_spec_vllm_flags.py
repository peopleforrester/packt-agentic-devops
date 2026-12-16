# ABOUTME: Static gate on the live phase 6 spec and the alternative-paths doc: the vLLM flags they
# ABOUTME: name must be ones the InferenceService manifest runs, with the cache value it sets.
#
# An agent builds phase 6 from spec/phases/phase-6-model-serving.md. It once told the agent to pass
# `--device cpu`, which v0.23 `vllm serve` rejects, and a KV cache range of 2 to 4, where the pod
# OOMs above 2 (packt-agentic-devops#94).
import os
import re

import yaml

from conftest import REPO_ROOT

PHASE_6_SPEC = os.path.join(REPO_ROOT, "spec", "phases", "phase-6-model-serving.md")
ALTERNATIVE_PATHS = os.path.join(REPO_ROOT, "docs", "alternative-paths.md")
INFERENCE_SERVICE = os.path.join(
    REPO_ROOT, "solution", "platform", "2-ai-plane", "vllm", "manifests", "inferenceservice.yaml")
DEVICE_CPU = re.compile(r"--device[ =]cpu")


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _container():
    with open(INFERENCE_SERVICE, encoding="utf-8") as handle:
        return yaml.safe_load(handle)["spec"]["predictor"]["containers"][0]


def _vllm_decision():
    return next(line for line in _read(PHASE_6_SPEC).splitlines() if line.startswith("- vLLM CPU:"))


def test_manifest_does_not_pass_device_cpu():
    """The two doc checks below lean on the manifest being the flag set that works."""
    assert not any(DEVICE_CPU.match(arg) for arg in _container()["args"])


def test_phase_6_spec_does_not_pass_device_cpu():
    assert not DEVICE_CPU.search(_read(PHASE_6_SPEC)), (
        "the phase 6 spec tells the agent to pass --device cpu, which v0.23 vllm serve rejects"
    )


def test_phase_6_spec_flags_are_the_manifest_flags():
    decision = _vllm_decision()
    args = _container()["args"]
    for flag in re.findall(r"(--[a-z-]+)[ =]\S", decision):
        assert any(arg.split("=")[0] == flag for arg in args), (
            f"the phase 6 spec names {flag}, which the manifest does not pass"
        )
    assert "--dtype=bfloat16" in args and "`--dtype=bfloat16`" in decision


def test_phase_6_spec_kv_cache_is_the_manifest_value():
    decision = _vllm_decision()
    container = _container()
    cache = next(e["value"] for e in container["env"] if e["name"] == "VLLM_CPU_KVCACHE_SPACE")
    assert re.findall(r"`VLLM_CPU_KVCACHE_SPACE` (\d+)\b(?! to)", decision) == [cache], (
        f"the phase 6 spec must state VLLM_CPU_KVCACHE_SPACE {cache}, one value, as the manifest does"
    )
    limit = container["resources"]["limits"]["memory"]
    assert limit in decision, f"the phase 6 spec must pair the cache with the {limit} memory limit"


def test_alternative_paths_does_not_list_device_cpu():
    assert not DEVICE_CPU.search(_read(ALTERNATIVE_PATHS)), (
        "docs/alternative-paths.md lists --device cpu as a CPU flag, the CPU path does not pass it"
    )


def test_research_findings_flags_carry_a_supersession_note():
    """The research findings are a dated record, so the June flags stay beside a pointer."""
    text = _read(os.path.join(REPO_ROOT, "docs", "reference", "research-findings-june-2026.md"))
    flags = text[text.index("vLLM CPU flags:"):]
    note = flags[flags.index("Superseded"):flags.index("\n---")]
    assert "solution/platform/2-ai-plane/vllm/manifests/inferenceservice.yaml" in note
    assert "rejects `--device=cpu`" in note
    assert "`VLLM_CPU_KVCACHE_SPACE` 2" in note and "16Gi" in note
