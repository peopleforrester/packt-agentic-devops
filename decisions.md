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

## Making the publisher's repository match the printed book (issue #65)

Date: 2026-12-16

Question: issue #65 lists eight places where the printed book and `PacktPublishing/Agentic-DevOps-with-Claude-Code` `main` (`1131e55`) disagree, and asks for each to be changed in the repository where it can be, or answered as an erratum where it cannot. How is each handled?

Answer: four are changed, as a series of patches in `publisher-patches/` (`book-print-*.patch`), because this host cannot push to the publisher and the issue requires a cluster run before any push. Item 1 moves the shared gateway listener to port 80 and drops the port from every caller. Item 3 moves the curl pin to 8.12.1 rather than mirroring both tags, so the tree carries one curl version; the seed job's uid and gid move to 101 and 102 with it, read from the 8.12.1 image's `/etc/passwd` and `/etc/group` (8.11.0 had 100 and 101). Item 4 is the publisher half of #53. Item 8 renames the seed job's Secret to `gitea-token`. Items 5, 6 and 7 cannot be fixed in the repository: the printed steps never run a repository script, so nothing the repository ships can install Gitea before page 51's root Application, redirect page 67's `git push origin main` from GitHub to the in-cluster `cluster` remote and from `solution/` to `platform/`, or log the reader's `argocd` CLI in to a server. Those rows stay in the errata. Item 2 waits on the printed Chapter 9 test code: the helpers have to match the signatures the page prints, and the book's text is not readable from this host.

Decided by: hecaton's run on #65, under the issue's own instruction to change the repository where it can and answer the rest.

What it changes: this repository's own `solution/` keeps its port 8080 gateway, its curl 8.11.0 pin and `gitea-scm-token`. The workshop it records was delivered on 23 July 2026, and the issue asks only for the publisher's repository to match the book.
