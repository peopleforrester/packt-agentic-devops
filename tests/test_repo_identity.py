# ABOUTME: Static gate on the repo's identity files: README and AGENTS.md say what this repo is and
# ABOUTME: point at talks-knowledge and conference-knowledge, and the decisions log exists.
#
# The fleet standard for a talk repo (packt-agentic-devops#44) asks every sister repo to name where
# its talk register, abstracts and event state live, so an agent working here does not invent them.
import glob
import os
import re

import pytest
from conftest import REPO_ROOT


def _read(name):
    with open(os.path.join(REPO_ROOT, name), encoding="utf-8") as fh:
        return fh.read()


def _section(text, heading):
    lines = text.splitlines()
    start = lines.index(heading)
    body = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body)


def test_claude_md_is_a_symlink_to_agents_md():
    path = os.path.join(REPO_ROOT, "CLAUDE.md")
    assert os.path.islink(path), "CLAUDE.md must be a symlink so the two never drift"
    assert os.readlink(path) == "AGENTS.md"


def test_agents_md_names_where_things_live():
    section = _section(_read("AGENTS.md"), "## Where things live")
    assert "peopleforrester/talks-knowledge" in section
    assert "talks/register.md" in section
    assert "abstracts" in section
    assert "conference-knowledge" in section
    # conference-knowledge's registry file is a pointer to conference-management, which holds the data.
    assert "conference-management" in section
    assert "packt-agentic-devops-2026" in section


def test_readme_names_the_talk_and_its_sister_repos():
    readme = _read("README.md")
    section = _section(readme, "## Talk record")
    assert "Agentic DevOps with Claude" in readme
    assert "23 July 2026" in section
    assert "Delivered" in section
    assert "peopleforrester/talks-knowledge" in section
    assert "conference-knowledge" in section


def test_decisions_log_exists():
    assert _read("decisions.md").startswith("# Decisions")


# Event state this repo once carried as a live copy (packt-agentic-devops#39): the workshop's date line,
# any clock time of an event day, and the predecessor session's speaking record.
EVENT_STATE = re.compile(
    r"July 23, 2026|\b\d{1,2}:\d{2} ?[AP]M\b|KCD Texas|third-most-requested", re.IGNORECASE
)


def _live_docs():
    """Every doc a reader takes as current. docs/reference/ is a dated record and is left out."""
    paths = glob.glob(os.path.join(REPO_ROOT, "docs", "**", "*.md"), recursive=True)
    names = [os.path.relpath(path, REPO_ROOT) for path in paths]
    reference = os.path.join("docs", "reference") + os.sep
    return ["README.md", "AGENTS.md", "copy-paste-commands.md"] + sorted(
        name for name in names if not name.startswith(reference)
    )


def test_live_docs_carry_no_copy_of_event_state():
    docs = _live_docs()
    assert os.path.join("docs", "packt-event-listing.md") in docs
    copies = [
        f"{name}:{number}: {match.group(0)}"
        for name in docs
        for number, line in enumerate(_read(name).splitlines(), start=1)
        for match in EVENT_STATE.finditer(line)
    ]
    assert not copies, "event state belongs in the conference registry, not here:\n" + "\n".join(copies)


@pytest.mark.parametrize("name", ["workshop-overview.md", "packt-event-listing.md"])
def test_event_docs_point_at_the_registry_entry(name):
    text = _read(os.path.join("docs", name))
    assert "conference-knowledge" in text
    assert "conference-management" in text
    assert "packt-agentic-devops-2026" in text


@pytest.mark.parametrize("name", ["build-spec.md", "decisions.md"])
def test_dated_records_mark_the_kcd_build_time_as_unsupported(name):
    # conference-knowledge#424 found no outside source for the twenty-minute build at KCD Texas.
    lines = _read(os.path.join("docs", "reference", name)).splitlines()
    claims = [line for line in lines if "KCD Texas" in line and "20 minutes" in line]
    assert claims, f"docs/reference/{name} no longer carries the claim; drop it from this test"
    for line in claims:
        assert "conference-knowledge#424" in line


def test_workshop_overview_points_at_conference_knowledge_for_event_state():
    # packt-agentic-devops#39: conference-knowledge owns event dates and the speaking record, so the
    # overview points there instead of carrying its own copy of the date or of earlier deliveries.
    overview = _read(os.path.join("docs", "workshop-overview.md"))
    assert "conference-knowledge" in overview
    assert "packt-agentic-devops-2026" in overview
    for copy in ("July 23, 2026", "11:00 AM EDT", "KCD Texas", "May 15, 2026"):
        assert copy not in overview, f"docs/workshop-overview.md still carries event state: {copy!r}"


# packt-agentic-devops#37: mrf-knowledge bio/michael-forrester-bio-and-availability.md, "Title of
# record", owns the title. When the record changes, change it here and in both bios together.
TITLE_OF_RECORD = "AI Startup Advisor, Neo4j Startup Program"
BIOS = {
    "docs/packt-event-listing.md": "## About the instructor",
    "docs/workshop-overview.md": "## About the presenter",
}
# The forms that record lists as wrong, and the Accenture titles it retired on 2026-11-01.
TITLES_NOT_IN_USE = (
    r"business stream lead",
    r"for organizations, enterprises,? and leaders",
    r"AI for leadership (and|&) organizations",
    r"leads the AI workforce transformation stream",
    r"AI workforce transformation lead",
    r"global lead\b",
)


def test_speaker_bios_carry_the_title_of_record():
    for path, heading in BIOS.items():
        bio = _section(_read(path), heading)
        assert f"Michael Forrester is {TITLE_OF_RECORD}." in bio, f"{path} does not give the title of record"
        assert "Before Neo4j he led" in bio, f"{path} does not tell Accenture LearnVantage as past work"
        assert "at Accenture LearnVantage, he leads" not in bio, f"{path} gives Accenture as current"


def test_no_doc_carries_a_wrong_or_retired_title():
    docs = glob.glob(os.path.join(REPO_ROOT, "docs", "**", "*.md"), recursive=True)
    names = ["README.md"] + [os.path.relpath(path, REPO_ROOT) for path in docs]
    assert set(BIOS) <= set(names)
    found = [
        f"{name}: {match.group(0)!r}"
        for name in names
        for form in TITLES_NOT_IN_USE
        for match in re.finditer(form, _read(name), re.IGNORECASE)
    ]
    assert not found, "titles that are not in use:\n" + "\n".join(found)
