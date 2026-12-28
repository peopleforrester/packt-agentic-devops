# ABOUTME: Runs scripts/check_web_terminal_lock.py against GHCR: a lock row holding another digest must
# ABOUTME: fail the check. It needs the network, so images-lock-check.yml runs it, not the Test command.
import re
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "check_web_terminal_lock.py"
LOCK = SCRIPT.parent.parent / "images.lock"
IMAGE = "ghcr.io/peopleforrester/packt-agentic-devops:web-terminal"
# What run 52222100361 pushed on 2026-12-28, 23 minutes before the promotion to main replaced it.
REPLACED = "sha256:fd38bfa30f82b896d139182dfb2377ddd0a06e14276208b1df3a9ecd2f6cd397"


def test_a_row_with_a_replaced_digest_fails(tmp_path):
    row = re.compile(rf"^({re.escape(IMAGE)}) \S+", re.M)
    stale, count = row.subn(rf"\1 {REPLACED}", LOCK.read_text(encoding="utf-8"))
    assert count == 1, "images.lock must have exactly one web-terminal row"
    lock = tmp_path / "images.lock"
    lock.write_text(stale, encoding="utf-8")

    result = subprocess.run([sys.executable, str(SCRIPT), "--lock", str(lock)],
                            capture_output=True, text=True, check=False)

    assert result.returncode == 1, result.stdout + result.stderr
    assert REPLACED in result.stderr
    assert len(set(re.findall(r"sha256:[0-9a-f]{64}", result.stderr))) == 2, result.stderr
