# ABOUTME: Static gate on the repo's identity files: README and AGENTS.md say what this repo is and
# ABOUTME: point at talks-knowledge and conference-knowledge, and the decisions log exists.
#
# The fleet standard for a talk repo (packt-agentic-devops#44) asks every sister repo to name where
# its talk register, abstracts and event state live, so an agent working here does not invent them.
import os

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


def test_workshop_overview_points_at_conference_knowledge_for_event_state():
    # packt-agentic-devops#39: conference-knowledge owns event dates and the speaking record, so the
    # overview points there instead of carrying its own copy of the date or of earlier deliveries.
    overview = _read(os.path.join("docs", "workshop-overview.md"))
    assert "conference-knowledge" in overview
    assert "packt-agentic-devops-2026" in overview
    for copy in ("July 23, 2026", "11:00 AM EDT", "KCD Texas", "May 15, 2026"):
        assert copy not in overview, f"docs/workshop-overview.md still carries event state: {copy!r}"
