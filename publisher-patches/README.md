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
| `main-keeps-the-printed-pins.patch` | publisher `main` at `1131e55`, alone or after the other two patches here | Issue #69. The book prints the publisher's address with no ref, so readers land on `main`. The patch makes `main` the ref that matches the printed book: the README's "Which ref to use" table, the `versions.lock.md` preamble and `docs/version-maintenance.md` say `main` keeps the printed pins and takes fixes only, `v1.0.0` is the end of Chapter 10 before any fix, and re-pins go on a branch `next`. `tests/test_printed_pins.py` fails if `components.yaml` or `charts-vendor/` moves away from the pins at `v1.0.0`. The wording was approved under question 3889, decided by hecaton's research under Michael's standing rules; the person who pushes reads the final text at that step. After pushing `main`, create `next` from it (`git push origin main:next`), then delete `tests/test_printed_pins.py` and `tests/printed-pins.yaml` as `next`'s first commit. The B1 prompt-library patch of #68 carries the whole README as context, so apply that one first; if this one lands first, add #68's paragraph by hand, as #68 describes. |
| `llm-guard-adapter-does-not-ship.patch` | publisher `main` at `1131e55` | Issue #58. The header of `injection-policy.yaml` said its webhook adapter ships in the llm-guard component; nothing builds or runs `llm-guard-adapter`. The header, both READMEs and the llm-guard manifest now say so, and `test_prompt_guard_header_matches_what_ships` holds the header to the declared Services. The patch also drops the Phase 5 spec's `OTEL_SEMCONV_STABILITY_OPT_IN` line, which traceloop-sdk 0.61.0 never reads, and calls llm-guard archived rather than dormant. |
| `cluster-run-phase-7-and-8-defects.patch` | publisher `main` at `1131e55` | Issues #78 and #76. The 2026-11-15 cluster run stopped at phases 7 and 8 on three defects. The Backstage Application now sets `NODE_OPTIONS=--no-node-snapshot`, without which the scaffolder backend refuses every task on Node 20 or newer. The phase 8 audit test queries `/loki/api/v1/query_range` over a 24 hour window, because Loki refuses a log selector on `/loki/api/v1/query` with HTTP 400. The `letsencrypt-staging` ClusterIssuer drops its reserved-domain email, which Let's Encrypt refused. Three cluster-free tests hold each fix. Applies cleanly after the two patches above, and the stack passes the publisher's suite. |
| `guarded-inference-verdict.patch` | publisher `main` at `1131e55`, after the three patches above | Issues #86 and #91. The Phase 5 injection test and the smoke test counted any status of 400 or above as an LLM Guard block, so a FailClosed 503, a missing route's 404 or a model error certified a guardrail that never ran, and both sent `{"prompt": ...}` to `/agents/platform-helper`, a route nothing defines. The patch adds `scripts/guard_verdict.py`, which sends both fixture prompts as chat completions to the guarded `/v1` route and accepts only a 4xx naming LLM Guard's `PromptInjection` scanner for the injection and a 200 completion for the benign control, and moves both checks onto it. The LLM Guard demo README now port-forwards `svc/agentgateway-proxy` and sends those same requests. `scripts/test_guard_verdict.py` covers the verdict, its command line and the README's commands, and joins the suite. Its wording avoids the vocabulary the publisher's `test_no_leaked_context.py` refuses. It needs the `llm-guard-adapter-does-not-ship.patch` header and README, so it does not apply to `1131e55` alone. The four-patch stack passes the publisher's suite: 139 passed, 43 skipped, the skips being the cluster-bound tests. |
