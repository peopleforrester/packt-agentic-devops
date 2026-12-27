# ABOUTME: Static gate on the ordering rule: no bio names Agentic Covenants, any other doc names it only
# ABOUTME: after the established work, no doc opens with it or with governance, and AGENTS.md records it.
#
# packt-agentic-devops#63: Agentic Covenants never leads until Michael says it is ready. Since
# 2026-12-01 no bio names it at all (mrf-knowledge#221). Each check is a function from a doc's text to
# its violations, so the tests below run it over every real doc and over a real doc broken on purpose.
import os
import re

import pytest
from conftest import REPO_ROOT

# The rule's own record names Agentic Covenants by design; every other doc is held to the rule.
RULE_RECORDS = {"AGENTS.md", "CLAUDE.md", "decisions.md"}
# Phase 8 is the build phase that turns on the platform's Kyverno policies, and its name is its subject.
GOVERNANCE_IS_THE_SUBJECT = {os.path.join("spec", "phases", "phase-8-governance.md")}
# Vendored, published elsewhere, or scratch. Hidden directories are left out as well.
SKIP_DIRS = {"charts-vendor", "published", "node_modules", "tmp"}
COVENANTS = re.compile(r"agentic\s+covenants?", re.IGNORECASE)
ESTABLISHED = ("Accenture LearnVantage", "MCP")

LISTING = os.path.join("docs", "packt-event-listing.md")
OVERVIEW = os.path.join("docs", "workshop-overview.md")
BIO_HEADING = re.compile(
    r"^#+\s+(about (the )?(instructor|presenter|speaker|author|michael)\b|(\w+ )?bio(graphy)?\b)",
    re.IGNORECASE,
)
BIO_SENTENCE = re.compile(r"\bMichael (Rishi )?Forrester (is|helps|leads|builds)\b")
AGENT_RISK = re.compile(r"burned|\brisk|guardrail|governance|covenant", re.IGNORECASE)

# The sentence both bios carried until this rule took it out.
REMOVED_SENTENCE = (
    "He is also developing Agentic Covenants, a governance and security model for agentic AI."
)


def _read(rel):
    with open(os.path.join(REPO_ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def _docs():
    names = []
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        names += [
            os.path.relpath(os.path.join(root, name), REPO_ROOT)
            for name in files
            if name.endswith((".md", ".html"))
        ]
    return sorted(set(names) - RULE_RECORDS)


def _paragraphs(text):
    return [" ".join(p.split()) for p in re.split(r"\n\s*\n", text) if p.strip()]


def _first_sentence(paragraph):
    return re.split(r"(?<=[.!?])\s+", paragraph)[0]


def _bios(text):
    """Every bio in a doc: a section under a bio heading, or a paragraph that says who Michael is."""
    bios, section = [], None
    for line in text.splitlines():
        if re.match(r"#+\s", line):
            section = [] if BIO_HEADING.match(line) else None
            if section is not None:
                bios.append(section)
        elif section is not None:
            section.append(line)
    found = [" ".join(" ".join(lines).split()) for lines in bios]
    loose = [p for p in _paragraphs(text) if BIO_SENTENCE.search(p)]
    return found + [p for p in loose if not any(p in bio for bio in found)]


def _opening(text):
    """What a reader meets first: the title, then the first sentence of the tagline and the summary."""
    text = re.sub(r"<!--.*?-->|<[^>]+>", "", text, flags=re.DOTALL)
    text = re.sub(r"^ABOUTME:.*$", "", text, flags=re.MULTILINE)
    # A heading is a paragraph of its own, whether or not a blank line follows it.
    text = re.sub(r"^(#+ .*)$", r"\n\1\n", text, flags=re.MULTILINE)
    paragraphs = _paragraphs(text)
    titles = [p for p in paragraphs if p.startswith("#")]
    prose = [_first_sentence(p) for p in paragraphs if not p.startswith("#")]
    return " ".join(titles[:1] + prose[:2])


def bio_violations(text):
    problems = []
    for bio in _bios(text):
        if COVENANTS.search(bio):
            problems.append(f"a bio names Agentic Covenants: {bio[:80]}")
        if AGENT_RISK.search(_first_sentence(bio)):
            problems.append(f"a bio opens with agent risk: {_first_sentence(bio)}")
    return problems


def ordering_violations(text):
    flat = " ".join(text.split())
    first = COVENANTS.search(flat)
    if not first:
        return []
    problems = []
    positions = [flat.find(name) for name in ESTABLISHED if name in flat]
    if not positions or max(positions) > first.start():
        problems.append("names Agentic Covenants before the established work")
    for paragraph in _paragraphs(text):
        mention = COVENANTS.search(paragraph)
        if not mention:
            continue
        if re.search(r"covenant|governance", _first_sentence(paragraph), re.IGNORECASE):
            problems.append(f"a paragraph opens with it or with governance: {paragraph[:80]}")
        for name in ESTABLISHED:
            if paragraph.find(name) > mention.start():
                # find() gives the first mention, so the paragraph has none before this point.
                problems.append(f"a paragraph names Agentic Covenants before {name}: {paragraph[:80]}")
    return problems


def opening_violations(text):
    opening = _opening(text)
    if re.search(r"covenant|\bgovernance\b", opening, re.IGNORECASE):
        return [f"opens with Agentic Covenants or governance: {opening[:120]}"]
    return []


def rule_violations(agents_md):
    heading = "## Ordering rule: Agentic Covenants goes last"
    if heading not in agents_md.splitlines():
        return [f"AGENTS.md has no section {heading!r}"]
    section = re.split(r"^## ", agents_md.split(heading + "\n", 1)[1], flags=re.MULTILINE)[0]
    body = " ".join(section.split())
    required = (
        "goes last, never first, until Michael says it is ready",
        "since 2026-12-01: no bio names it at all",
        "mrf-knowledge#221",
        "Do not delete it there",
        "packt-agentic-devops#63",
        "tests/test_bio_ordering.py",
    )
    return [f"the ordering rule no longer says {phrase!r}" for phrase in required if phrase not in body]


def _all_violations(check, names):
    return [f"{name}: {problem}" for name in names for problem in check(_read(name))]


def test_no_bio_names_agentic_covenants_or_opens_with_agent_risk():
    docs = _docs()
    with_bio = {name for name in docs if _bios(_read(name))}
    assert {LISTING, OVERVIEW} <= with_bio, "the two instructor bios are no longer found"
    problems = _all_violations(bio_violations, docs)
    assert not problems, "\n".join(problems)


def test_other_docs_name_agentic_covenants_after_the_established_work():
    problems = _all_violations(ordering_violations, _docs())
    assert not problems, "\n".join(problems)


def test_no_doc_opens_with_agentic_covenants_or_governance():
    docs = {name for name in _docs() if name.endswith(".md")}
    assert GOVERNANCE_IS_THE_SUBJECT <= docs
    problems = _all_violations(opening_violations, sorted(docs - GOVERNANCE_IS_THE_SUBJECT))
    assert not problems, "\n".join(problems)


def test_agents_md_records_the_ordering_rule():
    assert rule_violations(_read("AGENTS.md")) == []


# The same checks, given a real doc broken the way each rule forbids.


@pytest.mark.parametrize("name", [LISTING, OVERVIEW])
def test_a_bio_that_names_agentic_covenants_is_caught(name):
    text = _read(name)
    speaking = "He speaks at KubeCon"
    assert text.count(speaking) == 1
    broken = text.replace(speaking, f"{REMOVED_SENTENCE} {speaking}")
    assert any("names Agentic Covenants" in problem for problem in bio_violations(broken))


@pytest.mark.parametrize("name", [LISTING, OVERVIEW])
def test_a_bio_that_opens_with_agent_risk_is_caught(name):
    text = _read(name)
    opening = "Michael Forrester is AI Startup Advisor"
    assert text.count(opening) == 1
    old = "Michael Forrester helps enterprises run agentic AI in production without getting burned by it. "
    assert any("agent risk" in problem for problem in bio_violations(text.replace(opening, old + opening)))


def test_a_doc_that_names_agentic_covenants_too_early_is_caught():
    related = _read(os.path.join("docs", "related-content.md"))
    mention = "The next piece is about Agentic Covenants."
    established = "It follows the enterprise work at Accenture LearnVantage."
    # Across paragraphs, within one paragraph, and with no established work in the doc at all.
    assert ordering_violations(f"# Plan\n\nA plan. {mention}\n\n{established}\n")
    assert ordering_violations(f"# Plan\n\nMCP work.\n\nA plan. {mention}\n\n{established}\n")
    assert ordering_violations(f"# Plan\n\nMCP work.\n\nA plan. {mention} {established}\n")
    assert ordering_violations(f"# Plan\n\nA plan. {mention}\n")
    # In the right order, but a paragraph opens with it.
    assert ordering_violations(f"{related}\n{established}\n\n{mention}\n")
    assert ordering_violations(f"{related}\n{established} {mention}\n") == []


@pytest.mark.parametrize(
    "lead", ["Agent governance is the hard part of agentic AI.", "Agentic\nCovenants bind agents."]
)
def test_a_doc_that_opens_with_governance_or_agentic_covenants_is_caught(lead):
    readme = _read("README.md")
    listing = _read(LISTING)
    assert opening_violations(f"{lead}\n\n{readme}")
    title, rest = listing.split("\n", 1)
    assert opening_violations(f"{title}\n{lead}\n\n{rest}")
    assert opening_violations(f"# {' '.join(lead.split())}\n{rest}")


@pytest.mark.parametrize(
    "lost",
    ["## Ordering rule: Agentic Covenants goes last", "since 2026-12-01: no bio names it at all"],
)
def test_a_lost_ordering_rule_is_caught(lost):
    text = _read("AGENTS.md")
    assert lost in text
    assert rule_violations(text.replace(lost, ""))
