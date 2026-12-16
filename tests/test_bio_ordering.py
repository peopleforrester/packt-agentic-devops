# ABOUTME: Static gate on the ordering rule: wherever a doc names Agentic Covenants, it comes after
# ABOUTME: the established work (the role, the MCP work), never first, and AGENTS.md records the rule.
#
# packt-agentic-devops#63: Agentic Covenants stays in the conversation but never leads until Michael
# says it is ready. A bio or positioning paragraph that opens with it, or calls it the throughline,
# fails here.
import os
import re

from conftest import REPO_ROOT

# The rule's own record names Agentic Covenants by design; every other doc is held to the rule.
RULE_RECORDS = {"AGENTS.md", "CLAUDE.md", "decisions.md"}
SKIP_DIRS = {".git", ".claude", "charts-vendor", "published", "node_modules", "tmp"}
COVENANTS = "Agentic Covenants"


def _markdown_files():
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name.endswith(".md"):
                path = os.path.join(root, name)
                rel = os.path.relpath(path, REPO_ROOT)
                if rel not in RULE_RECORDS:
                    yield rel, path


def _paragraphs_naming_covenants():
    found = []
    for rel, path in _markdown_files():
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for paragraph in re.split(r"\n\s*\n", text):
            if COVENANTS in paragraph:
                found.append((rel, " ".join(paragraph.split())))
    return found


def _sentences(paragraph):
    return re.split(r"(?<=[.!?])\s+", paragraph)


def _first_index(sentences, needle):
    for index, sentence in enumerate(sentences):
        if needle in sentence:
            return index
    return None


def test_the_instructor_bios_still_name_agentic_covenants():
    # The rule moves it to the end; it does not delete it.
    files = {rel for rel, _ in _paragraphs_naming_covenants()}
    assert os.path.join("docs", "packt-event-listing.md") in files
    assert os.path.join("docs", "workshop-overview.md") in files


def test_no_paragraph_leads_with_agentic_covenants_or_governance():
    for rel, paragraph in _paragraphs_naming_covenants():
        opening = _sentences(paragraph)[0].lower()
        assert "covenants" not in opening, f"{rel} opens with Agentic Covenants: {opening}"
        assert "governance" not in opening, f"{rel} opens with governance: {opening}"
        assert "burned" not in opening, f"{rel} opens with agent risk: {opening}"
        assert "throughline is agentic covenants" not in paragraph.lower(), (
            f"{rel} makes Agentic Covenants the throughline"
        )


def test_agentic_covenants_comes_after_the_established_work():
    for rel, paragraph in _paragraphs_naming_covenants():
        sentences = _sentences(paragraph)
        covenants = _first_index(sentences, COVENANTS)
        for established in ("Accenture LearnVantage", "MCP"):
            index = _first_index(sentences, established)
            if index is not None:
                assert index < covenants, (
                    f"{rel} names Agentic Covenants before {established}"
                )


def test_agents_md_records_the_ordering_rule():
    with open(os.path.join(REPO_ROOT, "AGENTS.md"), encoding="utf-8") as fh:
        text = fh.read()
    lines = text.splitlines()
    start = lines.index("## Ordering rule: Agentic Covenants goes last")
    section = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        section.append(line)
    body = " ".join(" ".join(section).split())
    assert "never first" in body
    assert "until Michael says it is ready" in body
    assert "Do not delete it" in body
    assert "#63" in body
    assert "tests/test_bio_ordering.py" in body
