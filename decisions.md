# Decisions

Decisions taken while running this repo's work through hecaton. The platform's own architecture decisions live in `docs/reference/decisions.md`.

## question 552: no E2E command line (issue #48)

Date: 2026-10-22

Question: the heavy gate ran `bash scripts/run-e2e-tests.sh`, which needs a live, fully built EKS platform cluster (`KUBECONFIG_FILE` plus `EXPECTED_CONTEXT`). The gate host has no cluster, so the gate was always red and main could not follow staging. How should this repo's heavy gate work?

Answer: remove the `E2E command:` line from AGENTS.md, so the heavy gate does not run the live-cluster phase gates for this repo. They stay a manual step after a build, as `tests/README.md` describes.

Decided by: hecaton's research under Michael's standing rules, not by Michael.

What it changes: AGENTS.md declares only `Test command: bash scripts/run-tests.sh`, and main is gated on that command and CI. `scripts/run-e2e-tests.sh` stays as the manual runner for the phase gates against a cluster someone has built, and it still exits 1 when `KUBECONFIG_FILE` or `EXPECTED_CONTEXT` is unset. No platform cluster is kept running for a gate, because that would be ongoing AWS spend.

## The identity files for the talk-repo standard (issue #44)

Date: 2026-12-16

Question: the fleet standard for a talk repo, requested by talks-knowledge, asks for a README that states the talk, an AGENTS.md with a "Where things live" section, a `CLAUDE.md` symlink, `PROJECT_STATE.md` and an append-only `decisions.md`. Which of these does this repo carry?

Answer: README.md gains a "Talk record" section (talk, speaker, delivery date, status, the repos it is built from, and where the register and event state live). AGENTS.md gains "Where things live", naming talks-knowledge for the register and abstracts and conference-knowledge for event state. `CLAUDE.md` was already a symlink to AGENTS.md and this file already existed. `PROJECT_STATE.md` stays out of Git: `.gitignore` has excluded it since `69994f2` (2026-06-24) so session state does not ship in the public repo, and that reason still holds.

Decided by: hecaton's run on #44 under the issue's own allowance that an item may be absent with a stated reason.

What it changes: `tests/test_repo_identity.py` fails if the pointers, the symlink or this log go missing.

## The published ClusterIssuer drops its email (issue #78)

Date: 2026-12-16

Question: the publisher's `letsencrypt-staging` ClusterIssuer carries an address on the reserved example domain, which Let's Encrypt refuses, so cert-manager-issuers stays Degraded. The publisher's `tests/test_no_leaked_context.py` refuses any tracked address that is not an example address, so a real address cannot go there. What should the published issuer carry?

Answer: no email. cert-manager's ACME `email` field is optional, and the cluster run's Gitea fix (33a19fb) dropped it and the issuer registered. This repo's own issuer keeps its workshop address, which is a real domain and registers; only the publisher's copy changes. `tests/test_cert_manager_issuers.py`, in both trees, refuses a reserved or placeholder address and accepts none.

Decided by: hecaton's run on #78, following the fix the issue names.

What it changes: `publisher-patches/cluster-run-phase-7-and-8-defects.patch` drops the field on the publisher's main. Pushing that patch stays the review session's act.

## The gateway samples every request so its access logs link to a trace (issue #84)

Date: 2026-12-16

Question: chapter 6 says a gateway access-log line in Loki joins to a Tempo trace. Configuring the Grafana link alone would not make that true, because agentgateway v1.5.0 stamps a trace ID on an access-log record only when it samples the request, and with no tracing policy it samples only requests that arrive with a traceparent. The demo agent's model client (kagent v0.10.0 golang-adk) sends none. Should the platform start a gateway trace per request, or should the chapter stop claiming the join?

Answer: start a trace per request. `gateway-audit-log` gains a `frontend.tracing` block with `randomSampling: "true"`, exporting spans to the collector, whose traces pipeline already reaches Tempo. Grafana's Loki datasource links the `trace_id` structured metadata key to Tempo and the Tempo datasource links back with a query on that key. Full sampling suits a workshop cluster that carries a handful of requests; a production gateway would lower it.

Decided by: hecaton's run on #84, from the agentgateway, kagent, Loki and Grafana sources at the pinned versions; the issue allows either outcome.

What it changes: `tests/test_grafana_trace_links.py` holds the chain from the policy through the collector to both datasources. The link is not yet seen on a live cluster.

## The build spec is a dated record, so its stale vLLM flags get a note, not a rewrite (issue #88)

Date: 2026-12-16

Question: `docs/reference/build-spec.md` still tells a reader to serve vLLM with `--device cpu`, a KV cache of 8 to 16, and `SYS_NICE` for seccomp thread binding. The v0.23 manifest rejects `--device`, runs a cache of 2 with a 16Gi limit, and keeps `SYS_NICE` for `get_mempolicy`. Is the build spec a live spec to correct, or a historical record to annotate?

Answer: a historical record. `docs/reference/README.md` already presents the reference files as dated, to be read for why a choice was made and not for what to install, and `spec/WORKSHOP-SPEC.md` names itself as the spec an agent runs. The paragraph stays as written and gains a note that the InferenceService manifest supersedes it, stating the three differences.

Decided by: hecaton's run on #88; the issue allows either outcome.

What it changes: `tests/test_build_spec_vllm_note.py` fails if the paragraph loses the note or the note stops pointing at a real manifest. `spec/phases/phase-6-model-serving.md`, which is live, still names `--device cpu` and is left for its own issue.
