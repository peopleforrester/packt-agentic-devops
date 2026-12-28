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
git am -3 ../publisher-patches/<name>.patch
git commit --amend --reset-author --no-edit   # the publisher's history carries one author identity
uv run --group test python -m pytest -q       # the publisher's cluster-free suite
git push origin main
cd .. && git add published && git rm publisher-patches/<name>.patch
git commit                                    # moves the published/ pointer and drops the patch
```

## The series for issue #65

The block below is the one list of these eleven patches and their order. Each applies with
`git am -3` after the ones above it, starting from the publisher's `main` at `1131e55`.

```series
llm-guard-adapter-does-not-ship.patch
cluster-run-phase-7-and-8-defects.patch
guarded-inference-verdict.patch
gateway-log-to-trace-link.patch
backstage-image-matches-the-platform.patch
images-lock.patch
book-print-gateway-port-80.patch
book-print-alertmanager-gp3-volume.patch
book-print-gitea-token-secret.patch
book-print-curl-8.12.1.patch
book-print-golden-path-tests.patch
```

To apply it, from a clean `published/` checkout of the publisher's `main`:

```bash
sed -n '/^```series$/,/^```$/{/^```/!p}' ../publisher-patches/README.md | while read -r name; do
  git am -3 "../publisher-patches/$name" </dev/null || break
  git commit --amend --reset-author --no-edit   # one author identity, as above
done
```

When one of the eleven lands on its own, delete its line here with its file and its row.

The result passes the publisher's suite: 159 passed, 49 skipped. Of the skips, 48 need a cluster and
one needs the `platform/` working copy a build creates. On 2026-12-28 the request-to-trace chain was
run on one host with kagent v0.9.9's tracing code, collector 0.153.0 and Tempo 2.9.0:
`tests/invoke_agent.sh` sent the request and `tests/test_observability.py` found its trace, and with
the header capture turned off the same query found none. No cluster has run the series. Issue #65
requires a passing cluster run before any `book-print-*` patch is pushed, and those five go together.

No patch in the series edits the publisher's `README.md` or `prompts/prompt-library.md`, so the
series does not wait for `prompt-library-and-errata.patch`, which goes on after it. The other four
patches belong to other issues. They apply before or after the series, and before or after
`prompt-library-and-errata.patch`: on 2026-12-28 all sixteen gave one tree in each of three orders.

## Every patch

| Patch | Applies to | What it fixes |
|---|---|---|
| `inventory-schema-test-needs-jsonschema.patch` | publisher `main` at `1131e55`, alone or before or after the series | Issue #50. Chapter 2 prints `uv run --with pytest python -m pytest tests/test_inventory_summary.py -q` and expects `3 passed`. The schema test skipped when jsonschema was missing, and that command never installed it, so a valid output reported `2 passed, 1 skipped`. The patch makes the `test` dependency group a uv default and turns the skip into a failure. |
| `main-keeps-the-printed-pins.patch` | publisher `main` at `1131e55`, alone or before or after the series | Issue #69. The book prints the publisher's address with no ref, so readers land on `main`. The patch makes `main` the ref that matches the printed book: the README's "Which ref to use" table, the `versions.lock.md` preamble and `docs/version-maintenance.md` say `main` keeps the printed pins and takes fixes only, `v1.0.0` is the end of Chapter 10 before any fix, and re-pins go on a branch `next`. `tests/test_printed_pins.py` fails if `components.yaml` or `charts-vendor/` moves away from the pins at `v1.0.0`. The wording was approved under question 3889, decided by hecaton's research under Michael's standing rules; the person who pushes reads the final text at that step. After pushing `main`, create `next` from it (`git push origin main:next`), then delete `tests/test_printed_pins.py` and `tests/printed-pins.yaml` as `next`'s first commit. It applies before or after `prompt-library-and-errata.patch`. |
| `llm-guard-adapter-does-not-ship.patch` | publisher `main` at `1131e55`, alone. First in the series. | Issue #58. The header of `injection-policy.yaml` said its webhook adapter ships in the llm-guard component; nothing builds or runs `llm-guard-adapter`. The header, both READMEs and the llm-guard manifest now say so, and `test_prompt_guard_header_matches_what_ships` holds the header to the declared Services. The patch also drops the Phase 5 spec's `OTEL_SEMCONV_STABILITY_OPT_IN` line, which traceloop-sdk 0.61.0 never reads, and calls llm-guard archived rather than dormant. |
| `cluster-run-phase-7-and-8-defects.patch` | publisher `main` at `1131e55`, alone. Second in the series, and it can go before the first. | Issues #78 and #76. The 2026-11-15 cluster run stopped at phases 7 and 8 on three defects. The Backstage Application now sets `NODE_OPTIONS=--no-node-snapshot`, without which the scaffolder backend refuses every task on Node 20 or newer. The phase 8 audit test queries `/loki/api/v1/query_range` over a 24 hour window, because Loki refuses a log selector on `/loki/api/v1/query` with HTTP 400. The `letsencrypt-staging` ClusterIssuer drops its reserved-domain email, which Let's Encrypt refused. Three cluster-free tests hold each fix. The publisher's suite passes with this patch alone (108 passed, 43 skipped). |
| `guarded-inference-verdict.patch` | publisher `main` at `1131e55`, after `llm-guard-adapter-does-not-ship.patch`. Third in the series. | Issues #86 and #91. The Phase 5 injection test and the smoke test counted any status of 400 or above as an LLM Guard block, so a FailClosed 503, a missing route's 404 or a model error certified a guardrail that never ran, and both sent `{"prompt": ...}` to `/agents/platform-helper`, a route nothing defines. The patch adds `scripts/guard_verdict.py`, which sends both fixture prompts as chat completions to the guarded `/v1` route and accepts only a 4xx naming LLM Guard's `PromptInjection` scanner for the injection and a 200 completion for the benign control, and moves both checks onto it. The LLM Guard demo README now port-forwards `svc/agentgateway-proxy` and sends those same requests. `scripts/test_guard_verdict.py` covers the verdict, its command line and the README's commands, and joins the suite. Its wording avoids the vocabulary the publisher's `test_no_leaked_context.py` refuses. It needs the `llm-guard-adapter-does-not-ship.patch` header and README, so it does not apply to `1131e55` alone. |
| `gateway-log-to-trace-link.patch` | publisher `main` at `1131e55`, alone. Fourth in the series. | Issues #92, #84 and #56. Chapter 6 readers could not open a gateway access-log line's trace from Grafana. At `1131e55` the publisher has the `gateway-audit-log` policy but no logs pipeline in the collector, so audit records stop at the chart's debug exporter. The patch therefore carries #56's Loki logs pipeline and its test along with #84's `frontend.tracing` block, the `derivedFields` and `tracesToLogsV2` datasource links and `tests/test_grafana_trace_links.py`. Its comments cite the publisher's own pins (agentgateway v1.3.0, Loki v3.7.2, kagent v0.9.9), and the sources at those versions behave as they say. The new pipeline also stores whatever else reaches the collector as OTLP logs. The publisher's kagent values turn on `otel.logging`, and in kagent v0.9.9's Python runtime that puts model input and output in log events, so prompts and responses land in Loki too. The publisher's suite passes with this patch alone (106 passed, 43 skipped), the skips being the cluster-bound tests. The link has not been seen on a live cluster. |
| `demo-agent-runs-the-python-image.patch` | publisher `main` at `1131e55`, alone or before or after the series | Issue #111. `AGENTS.md`, `prompts/prompt-library.md` and the kagent Application said the demo agent is a Go binary. That holds at this repo's kagent v0.10.0, whose Agent CRD defaults `spec.declarative.runtime` to `go`. The publisher pins v0.9.9, where the vendored CRD defaults it to `python`, `EffectiveDeclarativeRuntime` in `go/api/v1alpha2/agent_types.go` returns `python` when it is unset, and `resolveInlineDeployment` then picks the `kagent-dev/kagent/app` image. The publisher's `platform-helper` sets no runtime, so readers get the Python image. The `inject-python` annotation still does nothing, and the patch gives the two reasons the v0.9.9 source supports: `manifest_builder.go` copies the Agent's annotations onto the Deployment's metadata but not onto its pod template, and no `Instrumentation` resource exists. `tests/test_agent_runtime.py` reads the default from the vendored CRD and fails if a document names the other runtime. The publisher's suite passes with this patch alone (103 passed, 43 skipped), the skips being the cluster-bound tests. This was read from the source, not seen on a cluster. |
| `prompt-library-and-errata.patch` | the series, all eleven patches. `git am -3` is needed when `demo-agent-runs-the-python-image.patch` is also applied, because both edit the same section of the prompt library. Git also applies it to `1131e55` alone, but two defects the series fixes are still there and the text does not mention them. | Issue #68. The B1 change and the book's Errata section, in one commit so neither lands alone. `prompts/prompt-library.md` gains two entries each for Chapters 4 and 5 and names Claude Code as the builder; after the series it comes out at 426 lines, sha256 `5b14af33f047`. That is packt-b41697's 430-line text without the Chapter 4 entry's statements that Alertmanager has no claim, which `book-print-alertmanager-gp3-volume.patch` makes untrue. The README gains one paragraph under "Running it yourself" and `## Errata` between `## Honest framing` and `## License`: 125 lines and 65 rows, sha256 `dbf020f86e923574`, copied from packt-b41697 `docs/errata-draft.md` at `c0b51f3` without two of its 67 rows. The row for pages 80, 82, 84 and 91 and the row for page 230 are left out because the series fixes both. The errata quote the printed book, and three quoted strings in `tests/test_no_dangling_paths.py` and one in `tests/test_no_leaked_context.py` are exempted for the README only. The publisher's suite passes with this patch after the series (159 passed, 49 skipped, the same skips as the series). |
| `backstage-image-matches-the-platform.patch` | publisher `main` at `1131e55`, alone. Fifth in the series. | Issue #116. A reader who built `images/backstage` got a different image from `ghcr.io/peopleforrester/backstage:2026-07-27-3`, the one the platform runs. `app-config.production.yaml` named an Argo CD Service and a catalog repository that nothing creates, doubled the `/v1` in the Argo CD proxy path, and left the catalog behind authentication. It now parses to the same settings as the file in the image; the comments are the publisher's own wording. The Dockerfile gains `chmod 0755 /app` after the bundle unpacks, the step the image's build history records. The bundle inside the image has a top-level entry of mode 0700, which is what closes `/app` to the `node` user. The directory's README says the backend's default auth policy is off. `tests/test_backstage_image.py` checks the Argo CD address, the catalog location, the auth policy and the `chmod` step against the rest of the repository. The publisher's suite passes with this patch alone (105 passed, 43 skipped), the skips being the cluster-bound tests. No image was rebuilt. A rebuild has its own digest, and `CREATE_APP_VERSION` defaults to `latest`, so its Backstage packages are later than the image's. When it lands, delete the two comment lines above the Backstage row in this repo's `images.lock`. |
| `images-lock.patch` | publisher `main` at `1131e55`, after `backstage-image-matches-the-platform.patch`. Sixth in the series. | Issues #97 and #115. Adds `images.lock` at the publisher's root: ten image references, each with its digest and source. Nine come from the 2026-11-13 image sweep that #77 records. One of them, `ghcr.io/peopleforrester/busybox:1.36`, is a Kyverno fixture that is never pulled, so its digest is `-`. The tenth, `ghcr.io/peopleforrester/backstage:2026-07-27-3`, was added by hand, because the sweep skips an `image:` key split into registry, repository and tag. Its source is the publisher's `images/backstage`, which matches the image only once `backstage-image-matches-the-platform.patch` has landed, so push that one first. Its tarball went into the image archive on 2026-12-28, the date in its last column. All nine digests were in their registries on 2026-12-28. The header is the one #77 gave. The publisher's `test_no_leaked_context.py` accepts it, so it still names llm-coding-workflow, a private repo whose `scripts/mirror-images.sh` is a different script from the publisher's own. The lock has no row for images that only a Helm chart names. The publisher's suite passes with this patch after that one (105 passed, 43 skipped), the skips being the cluster-bound tests. |
| `phase-4-spec-agentgateway-namespace.patch` | publisher `main` at `1131e55`, alone or before or after the series | Issue #123, the publisher's copy of the mistake #122 fixed here. Line 10 of `spec/phases/phase-4-ai-gateway.md` installed agentgateway into `agentgateway-system`. The publisher's `components.yaml`, its three agentgateway Applications and its Phase 4 gate, `tests/test_phase_4_ai_gateway.py`, all use `agentgateway`, so an agent that followed the spec put the pods where the gate does not look. The line now names the `agentgateway` namespace. `tests/test_phase_spec_namespaces.py` compares every namespace a phase spec states with `components.yaml`, and it failed on the old line. The publisher's suite passes with this patch alone (110 passed, 43 skipped), the skips being the cluster-bound tests. |
| `book-print-gateway-port-80.patch` | the first six patches of the series. Seventh. | Issue #65, item 1. The book prints the `agentgateway-proxy` listener on port 80 and calls it with no port (pages 123, 135 and 195, the Chapter 7 ModelConfig, the Chapter 9 listener excerpt). The listener moves from 8080 to 80 and every caller drops the port, `scripts/guard_verdict.py` included. `tests/test_matches_print.py` holds both. |
| `book-print-alertmanager-gp3-volume.patch` | the series up to `book-print-gateway-port-80.patch`. Eighth. | Issue #65, item 4, and the publisher half of #53. Alertmanager gets a 2Gi gp3 claim, as Chapter 4 prints, and the phase 2 gate requires a claim per component. `prompt-library-and-errata.patch` therefore has no errata row for pages 80, 82, 84 and 91 and no prompt library sentence about a missing Alertmanager claim. |
| `book-print-gitea-token-secret.patch` | the series up to `book-print-alertmanager-gp3-volume.patch`. Ninth. | Issue #65, item 8. Page 230 prints `secretName: gitea-token`; the seed job wrote `gitea-scm-token`. The Secret is renamed everywhere, so `prompt-library-and-errata.patch` has no errata row for page 230. |
| `book-print-curl-8.12.1.patch` | the series up to `book-print-gitea-token-secret.patch`. Tenth. | Issue #65, item 3. Six printed `kubectl run` commands use `curlimages/curl:8.12.1`. Every curl reference moves to 8.12.1, `images.lock` included, and the seed job's uid and gid move to 101 and 102, which is what that tag's `/etc/passwd` and `/etc/group` hold (8.11.0 held 100 and 101). The mirror has carried the tag since 2026-12-16, at the digest `images.lock` names. |
| `book-print-golden-path-tests.patch` | the series up to `book-print-curl-8.12.1.patch`. Eleventh and last. | Issue #65, item 2. Page 235 says `tests/wait_for.py`, `tests/test_golden_path.py`, `tests/invoke_agent.sh`, `tests/test_observability.py` and the fixtures `gitea_head`, `rendered_dir`, `session` and `tempo_url` are in the repository. The patch ships them with the printed functions as printed. It also fixes what made those tests impossible to pass: the AppProject refused the `agents` organization (page 229), the generated Application had no repository label (231), the generated route had no prefix rewrite (226), the generated Agent lacked "Operate read-only" (223), the skeleton's contract test failed against its own route (236), and nothing put `request.id` on a span (239). |

## Before `prompt-library-and-errata.patch` is pushed

1. The series for issue #65 is on the publisher's `main`. The patch already leaves out what the series fixes: the errata rows for pages 80, 82, 84 and 91 and for page 230, and the Alertmanager sentences in the prompt library's Chapter 4 entry.
2. The Chapter 4 and 5 entries' checks are run on a cluster. They have not been run yet.
3. Compare the Errata section with `docs/errata-draft.md` on packt-b41697 `main`, and copy it again if it has changed. Leave out the two rows and the sentences named in step 1.
4. Drop the Chapter 2, page 44, `--with jsonschema` row if `inventory-schema-test-needs-jsonschema.patch` has landed, and any other row the publisher's `main` has fixed by then. List every dropped row in the comment on packt-b41697#48, the two from step 1 included.
5. Michael reads the final README change and prompt library.
