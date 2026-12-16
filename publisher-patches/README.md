<!-- ABOUTME: Changes for the publisher's repository that are written and tested here but not yet pushed -->
<!-- ABOUTME: to it. Each patch applies to that repository's main and is removed once it lands there. -->

# Patches waiting for the publisher's repository

`published/` is a submodule of `PacktPublishing/Agentic-DevOps-with-Claude-Code`, and publishing a
change is a push from inside it. A change prepared somewhere that cannot push waits here as a
`git format-patch` file, so it is reviewable and survives until someone with push access applies it.

To publish one, from a checkout of this repo with the submodule initialised:

```bash
cd published
git fetch origin && git checkout main && git pull --ff-only
git am ../publisher-patches/<name>.patch
git commit --amend --reset-author --no-edit   # the publisher's history carries one author identity
uv run python -m pytest -q                    # the publisher's cluster-free suite
git push origin main
cd .. && git add published && git rm publisher-patches/<name>.patch
git commit                                    # moves the published/ pointer and drops the patch
```

| Patch | Applies to | What it fixes |
|---|---|---|
| `inventory-schema-test-needs-jsonschema.patch` | publisher `main` at `1131e55` | Issue #50. Chapter 2 prints `uv run --with pytest python -m pytest tests/test_inventory_summary.py -q` and expects `3 passed`. The schema test skipped when jsonschema was missing, and that command never installed it, so a valid output reported `2 passed, 1 skipped`. The patch makes the `test` dependency group a uv default and turns the skip into a failure. |
| `llm-guard-adapter-does-not-ship.patch` | publisher `main` at `1131e55` | Issue #58. The header of `injection-policy.yaml` said its webhook adapter ships in the llm-guard component; nothing builds or runs `llm-guard-adapter`. The header, both READMEs and the llm-guard manifest now say so, and `test_prompt_guard_header_matches_what_ships` holds the header to the declared Services. The patch also drops the Phase 5 spec's `OTEL_SEMCONV_STABILITY_OPT_IN` line, which traceloop-sdk 0.61.0 never reads, and calls llm-guard archived rather than dormant. |
