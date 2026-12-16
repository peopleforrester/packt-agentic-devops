# ABOUTME: Static gate on hardcoded ~/repos paths: no tracked file may point at a location the
# ABOUTME: 2026-09-20/21 restructure of the ~/repos tree retired or moved.
#
# A dead path in a doc or script still reads as authoritative and sends work at a directory that is
# not there. These prefixes are the moves the restructure recorded (packt-agentic-devops#35); each
# maps to where the location went, so a failure names the fix.
import os
import re
import subprocess

from conftest import REPO_ROOT

MOVED_PREFIXES = {
    "events/": "talks/, conferences/, agenticburn/ or clients/ (the events group was retired)",
    "mrf/second-brain": "personal/task_management/second-brain",
    "workflow/MRF_Obsidian_Repo": "mrf/MRF_Obsidian_Repo",
    "games/Lancer-game-ttrpg-mech": "games/antiphon/antiphon-game-ttrpg-mech",
}

REPOS_PATH = re.compile(r"(?:~|\$HOME|\$\{HOME\}|/home/[A-Za-z0-9_-]+)/repos/([A-Za-z0-9_./-]+)")

TEXT_SUFFIXES = (".md", ".sh", ".yaml", ".yml", ".py", ".json", ".toml", ".tf", ".txt")
THIS_FILE = os.path.relpath(os.path.abspath(__file__), REPO_ROOT)


def _tracked_text_files():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, check=True, capture_output=True
    ).stdout.decode()
    for rel in out.split("\0"):
        if rel and rel.endswith(TEXT_SUFFIXES) and rel != THIS_FILE:
            path = os.path.join(REPO_ROOT, rel)
            if os.path.isfile(path):
                yield rel, path


def _stale_references():
    found = []
    for rel, path in _tracked_text_files():
        with open(path, encoding="utf-8", errors="replace") as fh:
            for lineno, line in enumerate(fh, 1):
                for match in REPOS_PATH.finditer(line):
                    tail = match.group(1)
                    for prefix, moved_to in MOVED_PREFIXES.items():
                        if tail.startswith(prefix):
                            found.append(f"{rel}:{lineno}: ~/repos/{tail} moved to {moved_to}")
    return found


def test_pattern_matches_a_retired_path():
    # Prove the scan would catch the class it guards, so an empty result means clean, not blind.
    sample = "Port it from `~/repos/events/Unleash_an_Agent_Watch_It_Burn/gitops/ai-layer`"
    tails = [m.group(1) for m in REPOS_PATH.finditer(sample)]
    assert tails == ["events/Unleash_an_Agent_Watch_It_Burn/gitops/ai-layer"]
    assert any(tails[0].startswith(p) for p in MOVED_PREFIXES)


def test_no_tracked_file_points_at_a_moved_repos_path():
    stale = _stale_references()
    assert not stale, "hardcoded ~/repos paths the restructure moved:\n" + "\n".join(stale)
