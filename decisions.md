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

- D2 in `docs/reference/decisions.md` is locked: the component set is not a target number, and the count is whatever the right set adds up to. Build spec section 5 says the same and adds "Do not engineer the list to hit a specific number." Adding five entries to match a title is that act. Changing it needs a superseding D-entry, and a talk title is not a reason the platform needs.
- The title no longer exists. talks-knowledge retired it in `abstracts/scale-24x-2027/a-ai-enhanced-platform-engineer.md`, because it "carried a count the material does not support". The KubeCon NA 2026 submission that used it was declined on 2026-08-05, and talks-knowledge `decisions.md` records that the submission predates this repo. Its craft guide says to state a checkable count with its date, or none.
- The only five-entry change available without new software is splitting the `bundled` items of kube-prometheus-stack (Prometheus, Grafana, Alertmanager, kube-state-metrics, node-exporter) into separate entries. They are one Helm release. Commit c033a06 introduced `bundled` so that one install stays one entry with its contents queryable. Splitting them changes the count and nothing the platform does.
- Five components that add real software would each need manifests, a vendored chart, mirrored images, an ArgoCD health check and phase tests, and would run on the single t3.2xlarge node D3 fixes. D17 measured the node at about 69% of image filesystem with the current images, against a kubelet image-GC threshold of 85%. More images move that toward garbage-collecting the pre-pulled vLLM image mid-workshop.
- "CNCF IDP" would not hold either: agentgateway (Linux Foundation, Agentic AI Foundation), vLLM (PyTorch Foundation), the two AWS controllers and Gitea are not CNCF projects.

What it changes: nothing in the platform. The title follows the platform. Any talk that states a count reads it from `components.yaml` on the day it is said; `tests/test_agentgateway_manifests.py::test_stated_component_counts_match_components_yaml` already holds this repo's prose to that file.

Decided by: hecaton's evaluation under the issue's own exit ("or this issue records why not") and the locked decision D2, not by Michael.
