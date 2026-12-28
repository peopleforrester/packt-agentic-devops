#!/usr/bin/env bash
# ABOUTME: Runs every cluster-free test in the repo: the platform suite and the distribution app's
# ABOUTME: own suite. This is the light Test command declared in AGENTS.md.
#
# One script instead of a chained command line: the gate that runs the declared command passes it
# straight to exec without a shell, so `&&` reached pytest as an argument. The distribution app runs
# in its own uv project because it carries its own dependencies, and pyproject.toml keeps it out of
# the root collection.
#
# The phase gates (tests/test_phase_*.py) need a live cluster, so they are left out of collection
# here and run by hand through scripts/run-e2e-tests.sh. Without a cluster they fail, never skip.
# The tests in tests/network/ need the Terraform registry, and scripts/run-network-tests.sh runs them.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

uv run --with pytest --with pyyaml --with jsonschema --with requests python -m pytest -q --ignore-glob='tests/test_phase_*.py' --ignore=tests/network
uv run --directory scripts/provision/distribution --frozen pytest
