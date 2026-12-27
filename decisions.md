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

## Agentic Covenants goes last in the instructor bios (issue #63)

Date: 2026-12-16

Question: Michael's rule, filed from talks-knowledge on 2026-10-19, is that Agentic Covenants goes last, never first, until he says it is ready. Which material here led with it or with agent governance, and how is it reordered?

Answer: two copies of one instructor bio did, in `docs/packt-event-listing.md` and `docs/workshop-overview.md`. Both opened with "helps enterprises run agentic AI in production without getting burned by it" and called Agentic Covenants "his throughline". Each now opens with the Accenture LearnVantage role, keeps the thirty years and the MCP and Claude Code sentence next, and names Agentic Covenants after them as work he "is also developing", the phrasing of the reference long bio in #63. The opening line about not getting burned is dropped, because it framed the bio around agent risk and the reference bios do not carry it. The speaking line and the closing quote keep their places. The title is left as it was sent with the July listing: the title of record belongs to #37 and mrf-knowledge. The workshop's own governance material (the Kyverno wrap, "The governance model is the differentiator") describes the platform, not Michael's positioning, and is not the lead of any document, so it stays. The rule is recorded in AGENTS.md, "Ordering rule".

Superseded for bios, recorded 2026-12-27: Michael said on 2026-12-01 that no bio names Agentic Covenants (mrf-knowledge#221), and #37 has since put his Neo4j title in both bios on staging. Taking the Agentic Covenants sentence out of the two bios is still open on #63.

Decided by: hecaton's run on #63, under the issue's own instruction.

What it changes: `tests/test_bio_ordering.py` fails if any Markdown doc outside the rule's own records names Agentic Covenants before the role or the MCP work, opens a paragraph with it or with governance, or if the AGENTS.md section goes missing.
