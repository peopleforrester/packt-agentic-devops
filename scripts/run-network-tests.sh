#!/usr/bin/env bash
# ABOUTME: Runs the tests that need the network and no cluster: tests/network/. This is the E2E
# ABOUTME: command declared in AGENTS.md. With no terraform or no registry it fails, never skips.
#
# The phase gates need a live cluster and stay in scripts/run-e2e-tests.sh, which is run by hand.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

command -v terraform >/dev/null || { printf 'terraform is not on PATH; tests/network needs it\n' >&2; exit 1; }

uv run --with pytest --with pyyaml --with jsonschema --with requests python -m pytest -q tests/network
