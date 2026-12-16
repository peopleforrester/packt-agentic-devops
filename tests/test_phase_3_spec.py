# ABOUTME: Static gate that the Phase 3 spec and the Backstage Application describe what the build
# ABOUTME: produces, so a regeneration from them cannot bring back TechDocs, PostgreSQL or a false reason.
#
# The build agent and readers both take the spec and the manifest comments as truth. The image has
# no mkdocs, so TechDocs does not render; the chart's bundled PostgreSQL is disabled; and Backstage
# replaces config arrays wholesale, so the scaffold config's example locations could never leak in.
import os
import re

import yaml

from conftest import REPO_ROOT

PHASE_3_SPEC = os.path.join(REPO_ROOT, "spec", "phases", "phase-3-portal.md")
WORKSHOP_SPEC = os.path.join(REPO_ROOT, "spec", "WORKSHOP-SPEC.md")
BACKSTAGE_APP = os.path.join(
    REPO_ROOT, "solution", "platform", "1-foundation", "backstage", "application.yaml"
)


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _section(text, heading):
    """The body of a `**Heading:**` block, up to the next bold heading."""
    match = re.search(rf"\*\*{heading}:\*\*(.*?)(?=\n\*\*[A-Z][^*]*:\*\*|\Z)", text, re.S)
    assert match, f"phase-3-portal.md has no **{heading}:** section"
    return match.group(1)


def _backstage_values():
    with open(BACKSTAGE_APP, encoding="utf-8") as fh:
        app = yaml.safe_load(fh)
    return app["spec"]["source"]["helm"]["valuesObject"]


def test_backstage_runs_without_the_bundled_postgresql():
    assert _backstage_values()["postgresql"]["enabled"] is False


def test_phase_3_outputs_do_not_promise_postgresql():
    outputs = _section(_read(PHASE_3_SPEC), "Outputs")
    assert "postgres" not in outputs.lower(), (
        "Phase 3 lists PostgreSQL as an output, but the Backstage Application sets "
        "postgresql.enabled: false and the catalog runs on in-memory SQLite"
    )


def test_phase_3_outputs_do_not_promise_techdocs():
    outputs = _section(_read(PHASE_3_SPEC), "Outputs")
    assert "techdocs" not in outputs.lower(), (
        "Phase 3 lists TechDocs as an output, but the Backstage image carries no mkdocs"
    )


def test_workshop_spec_phase_3_row_does_not_promise_techdocs():
    row = next(
        line for line in _read(WORKSHOP_SPEC).splitlines() if line.startswith("| 3 |")
    )
    assert "techdocs" not in row.lower()


def test_backstage_application_gives_no_example_locations_reason():
    text = _read(BACKSTAGE_APP)
    assert "example file locations" not in text, (
        "The Backstage Application says loading the scaffold config pulls in its example "
        "locations. Backstage replaces arrays wholesale, so it would not."
    )
