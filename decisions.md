# Decisions

Decisions taken while running this repo's work through hecaton. The platform's own architecture decisions live in `docs/reference/decisions.md`.

## question 552: no E2E command line (issue #48)

Date: 2026-10-22

Question: the heavy gate ran `bash scripts/run-e2e-tests.sh`, which needs a live, fully built EKS platform cluster (`KUBECONFIG_FILE` plus `EXPECTED_CONTEXT`). The gate host has no cluster, so the gate was always red and main could not follow staging. How should this repo's heavy gate work?

Answer: remove the `E2E command:` line from AGENTS.md, so the heavy gate does not run the live-cluster phase gates for this repo. They stay a manual step after a build, as `tests/README.md` describes.

Decided by: hecaton's research under Michael's standing rules, not by Michael.

What it changes: AGENTS.md declares only `Test command: bash scripts/run-tests.sh`, and main is gated on that command and CI. `scripts/run-e2e-tests.sh` stays as the manual runner for the phase gates against a cluster someone has built, and it still exits 1 when `KUBECONFIG_FILE` or `EXPECTED_CONTEXT` is unset. No platform cluster is kept running for a gate, because that would be ongoing AWS spend.

## issue #40: the component set stays at its current size

Date: 2026-12-16

Request: conference-knowledge asked on 2026-10-05 to evaluate adding five components so `components.yaml` pins 34 entries, matching the talk title "A 34-Component CNCF IDP, Built by an Agent". The issue is done when the file pins 34, or the issue records why not.

Answer: no components are added. `components.yaml` keeps its 29 entries.

Why not:

- D2 in `docs/reference/decisions.md` is locked: the component set has no target number, and its count is the sum of the right set. Build spec section 5 says the same and adds "Do not engineer the list to hit a specific number." Adding five entries to match a title breaks that rule. Changing it needs a superseding D-entry, and a talk title gives the platform no reason for one.
- The title no longer exists. talks-knowledge retired it in `abstracts/scale-24x-2027/a-ai-enhanced-platform-engineer.md`, because it "carried a count the material does not support". The KubeCon NA 2026 submission that used it was declined on 2026-08-05, and talks-knowledge `decisions.md` records that the submission predates this repo. Its craft guide says to state a checkable count with its date, or none.
- Without added software, the only five-entry change splits the `bundled` items of kube-prometheus-stack (Prometheus, Grafana, Alertmanager, kube-state-metrics, node-exporter) into separate entries. They are one Helm release. Commit c033a06 introduced `bundled` to keep one install as one entry with queryable contents. Splitting them raises the count and leaves the deployed platform unchanged.
- Five components that add software would each need manifests, a vendored chart, mirrored images, an ArgoCD health check and phase tests, and would run on the one t3.2xlarge node D3 fixes. D17 measured the node at about 69% of image filesystem with the pinned images, against a kubelet image-GC threshold of 85%. More images push the node toward garbage-collecting the pre-pulled vLLM image during the workshop.
- "CNCF IDP" would not hold either: agentgateway (Linux Foundation, Agentic AI Foundation), vLLM (PyTorch Foundation), the two AWS controllers and Gitea are not CNCF projects.

What it changes: nothing in the platform. The title follows the platform. Any talk that states a count reads it from `components.yaml` on the day it is said; `tests/test_agentgateway_manifests.py::test_stated_component_counts_match_components_yaml` already holds this repo's prose to that file.

Decided by: hecaton's evaluation under the issue's own exit ("or this issue records why not") and the locked decision D2, not by Michael.

## question 3883: the issue comment waits for the fixed record on staging

Date: 2026-12-16

Question: run 55049 escalated an issue comment on #40 that pointed at commit 94c8ce2 of `decisions.md` on branch agent/40-55049. Should the elevated tier post it?

Answer: no, not yet. The branch and commit were absent from GitHub, and the ai-isms gate had rejected that text, so the comment would have pointed readers at a record that was unreachable and due to change. Fix the `decisions.md` prose so it passes the gate, let the dispatcher merge it to staging, then escalate the comment again citing the record on staging.

Decided by: the coordinator under Michael's standing rules, not by Michael.

What it changes: the fix-up run rewrites the three rejected lines of the issue #40 entry. The comment escalated with it cites the entry by its heading on staging, with no commit hash, because the merge can give the commit a different hash.
