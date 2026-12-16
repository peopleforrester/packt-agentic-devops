# ABOUTME: Static gate on the build spec's vLLM serving paragraph: its June 2026 flags stand only
# ABOUTME: beside a note that the InferenceService manifest supersedes them.
#
# The build spec is a dated record (docs/reference/README.md). Its vLLM paragraph still reads
# `--device cpu` and a KV cache of 8 to 16, which v0.23 rejects and the manifest replaced
# (packt-agentic-devops#88). The note keeps a reader from copying them into a live build.
import os

from conftest import REPO_ROOT

BUILD_SPEC = os.path.join(REPO_ROOT, "docs", "reference", "build-spec.md")
MANIFEST = "solution/platform/2-ai-plane/vllm/manifests/inferenceservice.yaml"


def _cpu_model_section():
    with open(BUILD_SPEC, encoding="utf-8") as fh:
        text = fh.read()
    start = text.index("**CPU model selection.**")
    end = text.index("Gate: first visible token", start)
    return text[start:end]


def test_stale_vllm_flags_carry_a_supersession_note():
    section = _cpu_model_section()
    assert "--device cpu" in section, "the original flags stay, the spec is a record"
    assert "Superseded" in section
    assert MANIFEST in section
    assert os.path.isfile(os.path.join(REPO_ROOT, MANIFEST)), "the note must point at a real file"


def test_note_states_what_the_manifest_runs():
    section = _cpu_model_section()
    note = section[section.index("Superseded"):]
    assert "rejects `--device=cpu`" in note
    assert "`VLLM_CPU_KVCACHE_SPACE` 2" in note
    assert "16Gi" in note
    assert "get_mempolicy" in note
