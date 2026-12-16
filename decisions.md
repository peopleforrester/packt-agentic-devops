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

## One whole-project Railway file, including the website service (issue #66)

Date: 2026-12-16

Question: question 329 on `peopleforrester/railway-management#20` moved the Railway service `ai-enhanced-devops-website` to this repo, so it now owns all three services in the `ai-enhanced devops` project. Does the Infrastructure as Code file from #49 cover the whole project or only this repo's share?

Answer: one whole-project `.railway/railway.ts` with no `partial` export, declaring `packt-provisioning`, `packt-router` and `ai-enhanced-devops-website`. Nothing is applied until `railway config plan` reports zero changes. The plan is `scripts/provision/railway-iac-migration.md`.

Decided by: the coordinator's ownership decision quoted in #66, which says the file can cover the whole project, and Railway's rule that a single file and partials do not mix in one environment.

What it changes: a whole-project file deletes any resource it leaves out on apply, so the kept website service, the provisioning volume and both domains are declared in it. Railway's documentation, read 2026-12-16, puts the Config as Code cutoff at 2027-01-01, not the 2026-12-01 the issues give.
