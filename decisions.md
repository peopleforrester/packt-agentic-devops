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

## Podman builds pull their bases from GHCR (issue #80)

Date: 2026-12-16

Question: the fleet ruling of 2026-12-05 makes rootless Podman the one container tool and GHCR the only registry. The web-terminal, vLLM and router images build FROM Docker Hub bases (`debian:bookworm-slim`, `vllm/vllm-openai-cpu`, `caddy:2-alpine`). Where do those bases come from?

Answer: from GHCR mirrors that `scripts/mirror-images.sh` copies in with `crane copy`, which keeps the digest. The vLLM base was already mirrored at `ghcr.io/peopleforrester/vllm-openai-cpu:v0.23.0-x86_64` with the pinned digest, so `components.yaml` and `versions.lock.md` now name that reference. Debian and Caddy go in as tags of the public `packt-agentic-devops` package rather than packages of their own, because GHCR creates a package private and the workflow's `GITHUB_TOKEN` and Railway's builder could not pull it without a visibility change. The router's `caddy:2-alpine` stops tracking Caddy 2 releases and stays at the mirrored build until the mirror runs again.

Decided by: hecaton's run on #80, under the issue's GHCR-only criterion.

What it changes: `build-web-terminal.yml` and `images/vllm-qwen3/build-and-push.sh` build and push with Podman after checking it runs rootless. The mirror must run once before the next web-terminal build or `railway up`, or the build fails at `FROM`. `tests/test_podman_only.py` holds the rules.
