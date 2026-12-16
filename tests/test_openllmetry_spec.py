# ABOUTME: Holds the Phase 5 spec's OpenLLMetry instructions to what the pinned SDK actually reads,
# ABOUTME: so the spec does not prescribe a setting that changes nothing.
import os

import yaml

from conftest import REPO_ROOT

PHASE_5_SPEC = os.path.join(REPO_ROOT, "spec", "phases", "phase-5-agent-runtime.md")


def test_phase_5_spec_does_not_prescribe_an_opt_in_the_sdk_ignores():
    """The spec told the builder to set OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental.

    The pinned OpenLLMetry is traceloop-sdk 0.61.0. Its wheel, and the wheels of the
    opentelemetry-instrumentation-openai 0.61.0 and opentelemetry-semantic-conventions-ai 0.5.1
    packages it pulls in, never mention the variable. Setting it changes no span, and a spec line
    that prescribes it teaches a control that does nothing.
    """
    components = yaml.safe_load(open(os.path.join(REPO_ROOT, "components.yaml")))
    openllmetry = next(c for c in components["components"] if c["name"] == "openllmetry")
    assert openllmetry["app_version"].startswith("traceloop-sdk "), (
        "OpenLLMetry is no longer pinned as traceloop-sdk; recheck whether the opt-in is read"
    )
    spec = open(PHASE_5_SPEC).read()
    assert "Set `OTEL_SEMCONV_STABILITY_OPT_IN" not in spec, (
        "phase 5 prescribes OTEL_SEMCONV_STABILITY_OPT_IN, which traceloop-sdk never reads"
    )
