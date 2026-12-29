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

Superseded for bios, recorded 2026-12-27: Michael said on 2026-12-01 that no bio names Agentic Covenants (mrf-knowledge#221), and #37 has since put his Neo4j title in both bios on staging. Taking the Agentic Covenants sentence out of the two bios is still open on #63. Done the same day: see "No bio names Agentic Covenants" at the end of this file.

Decided by: hecaton's run on #63, under the issue's own instruction.

What it changes: `tests/test_bio_ordering.py` fails if any Markdown doc outside the rule's own records names Agentic Covenants before the role or the MCP work, opens a paragraph with it or with governance, or if the AGENTS.md section goes missing.

## The published ClusterIssuer drops its email (issue #78)
## The published ClusterIssuer drops its email (issues #78 and #76)

Date: 2026-12-16

Question: the publisher's `letsencrypt-staging` ClusterIssuer carries an address on the reserved example domain, which Let's Encrypt refuses, so cert-manager-issuers stays Degraded. The publisher's `tests/test_no_leaked_context.py` refuses any tracked address that is not an example address, so a real address cannot go there. What should the published issuer carry?

Answer: no email. cert-manager's ACME `email` field is optional, and the cluster run's Gitea fix (33a19fb) dropped it and the issuer registered. This repo's own issuer keeps its workshop address, which is a real domain and registers; only the publisher's copy changes. `tests/test_cert_manager_issuers.py`, in both trees, refuses a reserved or placeholder address and accepts none.

Decided by: hecaton's run on #78, following the fix the issue names.

What it changes: `publisher-patches/cluster-run-phase-7-and-8-defects.patch` drops the field on the publisher's main. Pushing that patch stays the review session's act.

This entry also answers issue #76, which raised the same address from the reader run. On 2026-12-16 the publisher's main was still at 1131e55 with the example address. The patch goes on after the two patches its row names, removes the address, and passes the publisher's `tests/test_cert_manager_issuers.py`. The publisher's main gets the change once the review session pushes the patch, because hecaton runs have no permission to push there.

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

## Event state moves to conference-knowledge (issue #39)

Date: 2026-12-16

Question: conference-knowledge is the source of truth for conference information (event dates, the speaking record, CFPs, travel). Which copies of that does this repo hold, and what happens to each?

Answer: `docs/workshop-overview.md` carried the workshop's date and start time twice, and a speaking-record claim about the predecessor session (KCD Texas, 15 May 2026, "third-most-requested submission", most attendees with a working Backstage IDP in twenty minutes). Those are replaced with pointers to conference-knowledge, whose registry entry for this workshop is `packt-agentic-devops-2026`. talks-knowledge's record of that registry reads the KCD Texas delivery as disputed, so the overview no longer asserts it. Left as they are, because they are dated history rather than live event state: the README "Talk record" delivery date (the talk-repo standard of #44 asks for it), the dated architecture log `docs/reference/decisions.md` and the original `docs/reference/build-spec.md` (both name KCD Texas as a precedent), and the credential app's provenance note in `scripts/provision/distribution/`. Every one of these is listed in the `agent-task` issue filed on conference-knowledge so its owner can reconcile them.

Decided by: hecaton's run on #39, following the issue's instruction to replace a copy with a pointer.

What it changes: `tests/test_repo_identity.py` fails if the overview carries the date, the start time or the KCD Texas record again, or stops pointing at conference-knowledge.
## The publisher's main keeps the printed pins; re-pins go on next (issue #69)

Date: 2026-12-16

Question: Michael decided on 2026-10-25 (question 420, recorded in packt-b41697 `decisions.md` at 2026-10-25T13:00) that the publisher repository's `main` is the book's ref and keeps the pins the chapters print, with re-pins on a separate branch. What does carrying that out settle here?

Answer: the separate branch is named `next`, the issue's own example. "The printed pins" are the pins at the publisher's tag `v1.0.0` (the same commit as `chapter-10`), and its `main` at `1131e55` still carries them: `git diff v1.0.0 origin/main -- components.yaml versions.lock.md charts-vendor` is empty. The freeze is enforced, not only written down: `tests/test_printed_pins.py` in the publisher's repository holds `components.yaml` and the vendored tarball list to a record taken from `v1.0.0`, and `next` deletes it in its first commit. A fix that moves a version toward what the book prints, such as the `curlimages/curl:8.12.1` mirror in #65, still belongs on `main`. The policy applies to the publisher's `main` only: `main` here stays maintained, because the book does not point at this repository.

Decided by: hecaton's run on #69, under Michael's decision above. The README wording is public prose in the publisher's repository and goes to Michael before it is pushed.

What it changes: `publisher-patches/main-keeps-the-printed-pins.patch` carries the change until it is pushed. Work here that re-pins (#40, the monthly drift reports #38, #72 and #79, and the 1.35 floor #52 already raised here) reaches the publisher's `next`, never its `main`.

## question 3889: the wording for the publisher's main as the book's ref (issue #69)

Date: 2026-12-16

Question: do the README, `versions.lock.md` and `docs/version-maintenance.md` texts in `publisher-patches/main-keeps-the-printed-pins.patch` go to the publisher's repository as written?

Answer: approve the wording as written.

Decided by: hecaton's research under Michael's standing rules, not by Michael. Its sources were packt-b41697 `decisions.md` (question 420 of 2026-10-25, and question 414), the publication rules in hecaton's `config/publication.yaml`, and the publisher's tags and `main` read on 2026-12-16.

What it changes: the patch stands as written. Runs never push to the publisher's repository, so a person with push access applies it, reads the final text, pushes `main`, creates `next` from it and removes the two printed-pins test files there. The sha then goes on packt-b41697#54.

## question 3892: the issue comments that point re-pin work at next (issue #69)

Date: 2026-12-16

Question: run 55144 asked a higher tier to post comments on #38, #40, #52, #65, #72 and #79 saying their re-pins reach the publisher's `next` and never its `main`. Why did the tier refuse them?

Answer: the comments cited commit 33f9d5c, which was on no GitHub branch, because the run's branch had not merged. The #40 comment also said that issue raises the pinned set to 34, while the #40 run declined that raise under D2.

Decided by: the coordinator under Michael's standing rules, not by Michael.

What it changes: the comments are escalated again from a run whose branch merges. They cite this file's entry by its heading on staging and name no commit. The #40 comment says only that any re-pin from its work goes to the publisher's `next`.

## Event state: the registry's new holder, two copies the first pass missed, and the KCD Texas answers (issue #39)

Date: 2026-12-27

Question: conference-knowledge closed conference-knowledge#424, the hand-over of this repo's conference material. What do its answers change here, and is any copy left?

Answer:

- **KCD Texas 2026 was delivered**, on 2026-05-15 (settled by Michael on 2026-10-30), so the records that name it as the precedent stand. This replaces "disputed" in the 2026-12-16 entry.
- **The "third-most-requested submission" and twenty-minute build claims are unsupported.** The first was already gone. The second stays in the two dated records that made it, `docs/reference/decisions.md` (D6) and `docs/reference/build-spec.md`, each now with a note saying so.
- **The registry is held by conference-management since 2026-12-04.** `events/registry.yaml` in conference-knowledge is a pointer to it. The pointers here still name conference-knowledge as the owner and add where the data is.
- **Two live copies were missed on 2026-12-16:** the date and hours in `docs/packt-event-listing.md` (last changed at c807471, 2026-09-10; the hours came in at 55b80ef, 2026-06-20) and the event-day clock times in `docs/runbook/preflight-checklist.md` (last changed at 7738925, 2026-06-22). The listing now points at the registry entry, and the checklist counts back from the session start.

Decided by: hecaton's run on #39, from the answers on conference-knowledge#424.

What it changes: `tests/test_repo_identity.py` scans README.md, AGENTS.md, `copy-paste-commands.md` and every file under `docs/` outside `docs/reference/` for the workshop's date line, clock times and the KCD Texas record, where the earlier test read the overview alone.

## The instructor bios carry the Neo4j title of record (issue #37)

Date: 2026-12-27

Question: issue #37, filed 2026-09-28, asks the bios in `docs/packt-event-listing.md` and `docs/workshop-overview.md` to say "AI Workforce Transformation Lead at Accenture LearnVantage". Which title goes in today?

Answer: "AI Startup Advisor, Neo4j Startup Program". The issue names mrf-knowledge as the source of the title. Its record, `bio/michael-forrester-bio-and-availability.md`, changed on 2026-11-01 (mrf-knowledge#184). Since then the Accenture titles are history, used for nothing written after that date and never given as current. The issue wants these bios right in case the listing or overview is reused, and the record says a text reused for anything new takes the Neo4j title. The Accenture work stays in both bios as past work, in the record's own wording of 2026-12-17.

Left as they are: "Thirty years", which the issue puts out of scope, and the Agentic Covenants sentences, which belong to #63. The rest of each bio is older than the site bio of 2026-12-18, the text the record gives for a new event.

Decided by: hecaton's run on #37, under Michael's title of 2026-11-01.

What it changes: `tests/test_repo_identity.py` fails if either bio loses the title of record, or if `README.md` or a file under `docs/` carries a wrong or retired title. A later change of title is made in the test and both bios together.

## The next Packt proposal with Rachita Shukla was drafted, sent and signed in talks-knowledge (issue #74)

Date: 2026-12-16

Question: issue #74, filed 2026-11-12, asks for the next Packt proposal to Rachita Shukla from the thread "January instead of December, and three workshop ideas", and for its talk-management steps. Does this repo still owe a draft?

Answer: no. The proposal and every later step were done in talks-knowledge, which owns the talks, and in the other repos named below. Read from talks-knowledge `main` `b9c2f8c` on 2026-12-16:

- Rachita's reply of 2026-11-04 in that thread picked AI Evals Hands-On as a two-hour January 2027 session (`workshops/2026-11-05_ai-evals-workshop-research-and-outline.md`).
- On 2026-12-01 Michael put a Claude for Infrastructure workshop in its place (`workshops/2026-12-01_claude-for-infrastructure-research.md`).
- The proposal is `workshops/2026-12-02_packt-infra-workshop-proposal.md`. Michael sent it in the same thread on 2026-12-02.
- Rachita answered its six terms on 2026-12-03 and proposed Thursday 28 January 2027 at 9 am Eastern. `workshops/2026-12-04_packt-infra-workshop-terms-answer.md` reconciles her answer. Michael accepted on 2026-12-04 and agreed Packt's title on 2026-12-05.
- `workshops/2026-12-05_packt-infra-agreement-review.md` reviews the agreement. Michael signed it on Signable on 2026-12-07.
- The talk-management steps are done. The register row is `claude-code-infrastructure-automation` in `talks/register.md`. The conference-management registry entry is `packt-claude-code-infrastructure-2027`, status `committed`, and conference-management#239 asks it to record the signature. The workshop repo is `peopleforrester/claude-code-infrastructure-automation-talk`. The campaign is mrf-engagement-orchestrator#582. The personal calendar holds 28 January, 9 to 11 am Eastern.

Decided by: hecaton's run on #74, from the records above. Nothing was sent and no talk record was copied into this repo.

What it changes: nothing in this repo. The workshop is built in `claude-code-infrastructure-automation-talk`, not here.

## No bio names Agentic Covenants (issue #63)

Date: 2026-12-27

Question: Michael said on 2026-12-01 that no bio names Agentic Covenants (mrf-knowledge#221). Is the sentence cut from the two bios here, or is each bio replaced with the current site bio?

Answer: cut. `docs/packt-event-listing.md` and `docs/workshop-overview.md` lose the one sentence and keep the rest, including the title of record from #37. Both files describe a workshop delivered on 23 July 2026, and mrf-knowledge owns the bio for any new event. No other doc in this repo names Agentic Covenants outside the rule's own records.

"The governance model is the differentiator" in the overview stays, for the reason in the entry of 2026-12-16. `spec/phases/phase-8-governance.md` keeps its title: it is the build phase that turns on the platform's Kyverno policies.

Decided by: hecaton's run on #63, under Michael's instruction of 2026-12-01.

What it changes: `tests/test_bio_ordering.py` no longer requires the bios to name Agentic Covenants. It fails if a bio names it or opens with agent risk, if another doc names it before the established work, if a doc other than phase 8 opens with it or with governance, or if the AGENTS.md section or its 2026-12-01 rule for bios goes missing. The same checks run over real docs broken on purpose, so each is shown to fail.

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

## question 3921: the issue comment waits until staging holds the issue #40 entry

Date: 2026-12-17

Question: run 55538 escalated the corrected issue comment on #40, citing the entry "issue #40: the component set stays at its current size" in `decisions.md` on staging. Should the elevated tier post it?

Answer: no, not yet. Run 55538 failed hecaton's `fix-scope` gate because it appended the question 3883 entry during a fix-up that was limited to the flagged lines. Neither of its commits merged, so staging had no issue #40 entry for the comment to cite. Get the entry through validation and merged to staging, read the heading back there, then escalate the same comment with that evidence.

Decided by: the coordinator under Michael's standing rules, not by Michael.

What it changes: run 59988 has no `fix-scope` limit, so it carries the issue #40, question 3883 and question 3921 entries to staging together. The comment is escalated with its report, to be posted once the merge puts the heading on staging.

## The B1 change and the book's errata go to the publisher as one patch (issue #68)

Date: 2026-12-28

Question: the approved Errata section fails two of the publisher's own tests. It quotes two test files and a line of output that match no path in the repository, and the printed audit hook's fallback identity, which contains a word the vocabulary check refuses. Does the errata wording change, or do the tests?

Answer: the tests. Michael approved the wording under question 414, and an erratum has to quote what the book prints. Each test exempts the exact quoted string in `README.md` only. With a missing path and the refused word added to the README, and the printed identity put into the shipped hook, both tests still failed.

The section carries all 67 rows. The publisher's `main` was still at `1131e55` on 2026-12-28, so it has fixed none of them. `publisher-patches/README.md` names the rows to drop as other patches land.

Decided by: hecaton's run on #68.

What it changes: `publisher-patches/prompt-library-and-errata.patch` carries the prompt library, the README paragraph, the Errata section and the two test exemptions in one commit. The live checks of the Chapter 4 and 5 entries wait for the cluster packt-b41697#55 builds, because the `agentic-devops` cluster was destroyed on 2026-11-27. Michael reads the final text after those checks and before the push.

## Podman builds pull their bases from GHCR (issue #80)

Date: 2026-12-28

Question: the fleet ruling of 2026-12-05 makes rootless Podman the one container tool and GHCR the only registry. The web-terminal, vLLM and router images were built on Docker Hub bases (`debian:bookworm-slim`, `vllm/vllm-openai-cpu`, `caddy:2-alpine`), and the web-terminal pod pulled its nginx sidecar from there too. Which registry path supplies each image?

Answer: a GHCR mirror of each one. `scripts/mirror-images.sh` copies them with `crane copy`, which keeps the digest.

- vLLM was already mirrored at `ghcr.io/peopleforrester/vllm-openai-cpu:v0.23.0-x86_64` with the pinned digest, so `components.yaml` and `versions.lock.md` name that reference.
- Debian, Caddy and the nginx sidecar are tags of the public `packt-agentic-devops` package. GHCR creates a separate package private, and the workflow's `GITHUB_TOKEN` and Railway's builder could not pull it without a visibility change.
- The router stays at the mirrored Caddy build until the mirror runs again.

Decided by: hecaton's runs on #80, under the issue's GHCR-only criterion.

What it changes: `build-web-terminal.yml` and `images/vllm-qwen3/build-and-push.sh` build and push with Podman after checking that it runs rootless. The Debian, Caddy and nginx tags did not exist on 2026-12-28. Until the mirror copies them, the web-terminal build and `railway up` fail at `FROM`, and a web-terminal pod cannot pull its sidecar. `tests/test_podman_only.py` holds the rules.

## The GHCR-only test runs each command against a recorder (issue #113)

Date: 2026-12-27

Question: the test for "any image is pulled from or pushed to ghcr.io only" has to run each command, and the light Test command has no cluster and no registry login. What stands in for them?

Answer: a recorder placed first on `PATH` as `kubectl`, `podman` and `crane`. It logs the arguments each command passes and answers just enough for the command to reach its next image. The scripts, the workflow steps and the phase gates themselves run unchanged.

- A `kubectl --dry-run` is exempt, because it pulls nothing. The smoke test sends a bare `nginx` pod that admission must deny.
- The source side of `crane copy` in `scripts/mirror-images.sh` is exempt, because that script is how an image reaches GHCR.

Decided by: hecaton's run on #113.

What it changes: `tests/test_image_registries.py` covers the smoke test, the phase gates, the vLLM build, the web-terminal workflow and the mirror. The in-cluster curl pods of the smoke test and the phase gates pull `ghcr.io/peopleforrester/curl:8.11.0`, which answered an anonymous pull request on 2026-12-27 with the digest in `images.lock`.

## The Backstage row names the publisher's build directory as its source (issue #115)

Date: 2026-12-28

Question: `images.lock` needs a source for `ghcr.io/peopleforrester/backstage:2026-07-27-3`, and this repo has no `images/backstage`. Which build context does the row name?

Answer: `images/backstage` in PacktPublishing/Agentic-DevOps-with-Claude-Code, in both locks. It is the only build context for the image in either repo's current tree. This repo's copy moved to the gitignored `internal/` directory in `69994f2`, and D19 keeps that directory out of the public repo.

The publisher's directory does not rebuild the pinned digest. The `app-config.production.yaml` baked into the image differs from it in the auth policy, the ArgoCD address and the catalog location, and the image has a `chmod 0755 /app` step its Dockerfile lacks. A comment above the row says so in each lock.

Decided by: hecaton's run on #115.

What it changes: both locks have the row, with `-` in the saved column because the image archive holds no tarball of it. The sweep missed the image because it skips an `image:` key whose value is a map. `tests/test_images_lock.py` fails if an Application's Helm values name an image by tag that `images.lock` has no digest and source for.

## The publisher's Backstage directory takes the running image's settings (issue #116)

Date: 2026-12-28

Question: `images/backstage` in PacktPublishing/Agentic-DevOps-with-Claude-Code and the files inside `ghcr.io/peopleforrester/backstage:2026-07-27-3` disagree. Which one changes, and does the publisher's copy take the image's file word for word?

Answer: the directory changes, because the image is what the Backstage Application pulls, and the directory's Argo CD address and catalog repository exist nowhere on the platform. The settings match exactly, checked by parsing both files. The comments do not: the image's describe a workshop, and the publisher's copy describes the reader's own cluster.

`dangerouslyDisableDefaultAuthPolicy` goes with the rest. The Phase 3 gate reads the catalog without a token, and the default policy answers that with a 401. The directory's README and the comment beside the setting both say what it opens.

Decided by: hecaton's run on #116.

What it changes: `publisher-patches/backstage-image-matches-the-platform.patch` carries the config, the `chmod 0755 /app` step and a test for each. `images-lock.patch` loses its comment about the mismatch and is pushed after it. The comment in this repo's `images.lock` names the patch until it lands. This supersedes the second paragraph of the issue #115 entry's answer.

## A hecaton tier builds the cluster for the trace-link check (issue #93, question 4207)

Date: 2026-12-28

Question: seeing a gateway access-log line open its Tempo trace takes a full build on AWS. `.claude/settings.json` asks a person to approve Helm installs and changing `kubectl` commands, the book teaches that rule, and an unattended run has nobody to ask. Who builds the short-lived cluster?

Answer: Elevated tier builds it.

Decided by: hecaton's research under Michael's standing rules, not by Michael.

What it changes: `.claude/settings.json` and `tests/test_agent_permissions.py` stay as they are. The build, the check and the teardown are one reviewed script, `scripts/provision/live-check/gateway-trace-link.sh`, and a run on this repo escalates it and does not start it. Hecaton's rule check sends the script to its custodian tier, one of the tiers above elevated, because Michael's AWS sign-in is on netcup and only that tier runs commands there.

The script removes the cluster whether the check passes or fails, and keeps the Terraform state until AWS lists nothing from it. `scripts/trace_link_probe.py` does the check: it clicks from the log line to the trace and back in Chromium. On 2026-12-28 it passed against the pinned Grafana, Loki, Tempo, collector and agentgateway versions run as local processes with this repo's datasource settings, and failed when the gateway's tracing or the datasource links were taken out. The link is still unseen on a cluster until the script has run.

## Making the publisher's repository match the printed book (issue #65)

Date: 2026-12-28

Question: issue #65 lists eight places where the printed book and `PacktPublishing/Agentic-DevOps-with-Claude-Code` `main` (`1131e55`) disagree. Which of the eight become repository changes, and which stay in the errata?

Answer: items 1, 2, 3, 4 and 8 become repository changes, written as a series of five patches in `publisher-patches/` (`book-print-*.patch`). They are patches because runs do not push to the publisher and the issue requires a cluster run before any push.

- Item 1 moves the shared gateway listener to port 80 and drops the port from every caller.
- Item 2 ships the four files and four fixtures page 235 names, checked against the printer PDF's pages 213 to 242. Six manifest and test defects made the printed tests impossible to pass, so the same patch fixes them. packt-b41697 recorded four Chapter 9 follow-ups on 2026-10-25 as an addition to this issue: three are among those six, and the fourth, the `pip` line in the skeleton's `tests/requirements.txt`, is fixed too.
- Item 3 moves the curl pin to 8.12.1, so the tree carries one curl version. The seed job's uid and gid move to 101 and 102 with it, read from the 8.12.1 image's `/etc/passwd` and `/etc/group` (8.11.0 had 100 and 101).
- Item 4 is the publisher half of #53.
- Item 8 renames the seed job's Secret to `gitea-token`.

Items 5, 6 and 7 stay in the errata, because the printed steps run no repository script. No file in the repository installs Gitea before page 51's root Application, changes page 67's push target from GitHub to the in-cluster Gitea or its path from `solution/` to `platform/`, or logs the reader's `argocd` CLI in to a server.

`tests/invoke_agent.sh` sends the A2A body and not the chat body page 238 prints, because the agent accepts only A2A and the same page says to pin the exact body in the repository. The page 238 errata row stays.

Decided by: hecaton's runs on #65, under the issue's own instruction to change the repository where it can and answer the rest.

What it changes: the publisher's tree once the series is pushed. This repository's own `solution/` keeps its port 8080 gateway, its curl 8.11.0 pin and `gitea-scm-token`. The workshop it records was delivered on 23 July 2026, and the issue asks only for the publisher's repository to match the book.

## question 3887: the issue #65 comment waits until the patches are on staging

Date: 2026-12-28

Question: run 55122 asked for a comment on #65 that says which items are patched and which stay in the errata, and points readers at the patches in `publisher-patches/`. Should it be posted now?

Answer: not until staging holds the patches. The comment cited commit b2274dc, which was not on GitHub, because run 55122 failed validation and nothing it committed had merged. Fix the `decisions.md` prose, get the patches onto staging, then escalate the comment again.

Decided by: the coordinator under Michael's standing rules, not by Michael.

What it changes: the run that carries the patches to staging escalates the comment in the same report, because the dispatcher opens an escalation only after that run's branch has merged. The comment names the files on staging and cites no commit id, since the merge can give the commits new ids.

## The throwaway cluster root pins each module to one version (issue #93)

Date: 2026-12-28

Question: the trace-link check stopped at `terraform init` on its first run from a fresh clone. `scripts/provision/dev-cluster` asked for the EKS module as `~> 21.0`, Terraform took 21.31.0, and that module needs a newer AWS provider than the committed lock file holds (6.55.0). Does the lock move up, or does the module stay where the lock was made?

Answer: the modules stay where the lock was made, each named by one exact version: EKS 21.24.2, VPC 5.21.0 and Pod Identity 1.12.1. A lock file covers providers and not modules, so a refreshed lock would have failed the same way at the module's next provider bump.

Decided by: hecaton's run on #93, from the two corrections the custodian tier named after the failed run.

What it changes: from a fresh clone, `terraform init` installs the locked providers and leaves the lock file as committed, and a read-only plan against the `accen-dev` account lists 63 resources to add. That is the number the earlier throwaway cluster was destroyed with. `tests/test_gateway_trace_link_check.py` fails on a version range in that root. The check also removes its work directory when `terraform init` fails. The link is still unseen on a cluster until the script has run.

## The issue #65 series no longer waits for the prompt library and errata patch (issue #126)

Date: 2026-12-28

Question: `book-print-alertmanager-gp3-volume.patch` and `book-print-gitea-token-secret.patch` edited errata rows and prompt library sentences that only `prompt-library-and-errata.patch` adds, and that patch waits for Michael to read it (#68). Which patch owns those edits?

Answer: `prompt-library-and-errata.patch` does. The two book-print patches change no prose, and the errata patch goes on after the series without the rows for pages 80, 82, 84 and 91 and for page 230 and without the statements that Alertmanager has no claim. Its errata section now has 65 rows where the issue #68 entry above says 67. The rest of its wording is unchanged.

Decided by: the instructions in #126, carried out by hecaton's run on it.

What it changes: eleven patches make the series for #65, and the `series` block in `publisher-patches/README.md` is the one list of them and their order. `tests/test_publisher_patches.py` fails if a series patch edits the publisher's `README.md` or `prompts/prompt-library.md`, or if a patch brings back a row the series fixes. If the errata patch were pushed first, the publisher's `main` would carry those two defects with no erratum for them, so the README puts the series first.

## The Argo CD controller restart note goes in both bootstrap READMEs (issue #131)

Date: 2026-12-28

Question: the note was written during a cluster run of the publisher's repository, which pins Argo CD v3.4.4. This repository pins v3.5.2. Does its own `solution/platform/0-bootstrap/README.md` need the note?

Answer: yes. The v3.4.4 and v3.5.2 sources were compared on 2026-12-28.

- Both raise `unable to resolve parseableType for GroupVersionKind` from `gitops-engine/pkg/diff/diff.go` when the cached schema lacks a resource's type.
- Both reload that schema once per CRD event in `gitops-engine/pkg/cache/cluster.go`, with no retry. The retry v3.5.2 adds covers APIService events only.
- Every AI-plane Application here sets `ServerSideApply=true`, which selects the diff that raises the error.
- Charts 9.5.22 and 10.8.4 both render the StatefulSet as `argo-cd-argocd-application-controller`, so one command serves both.

Decided by: hecaton's run on #131, which the issue asked to decide.

What it changes: this repository's README carries the note and says which version it was seen on. Nobody has seen the error on v3.5.2, and no cluster was built to look for it. The restart falls under the bootstrap exception to the rule against direct `kubectl` changes, because Helm installs Argo CD and Git does not manage it.

## Only staging builds the web-terminal image, and CI compares its tag with the lock (issue #132)

Date: 2026-12-28

Question: `build-web-terminal.yml` ran on the push to staging and again on the promotion to main, and each run pushed the one `web-terminal` tag with a different digest. Which branch builds the image, and what reports an `images.lock` row the tag has moved away from?

Answer: staging builds it, and main builds nothing. An edit to the workflow file alone no longer builds either, because it does not change the image and would move the tag. `scripts/check_web_terminal_lock.py` compares the digest GHCR serves with the row. It runs in the build workflow after the push and in `images-lock-check.yml` on every push to staging or main.

Decided by: hecaton's run on #132.

What it changes: a commit that changes `images/web-terminal/` is red on staging after its build, and the next commit, with the pushed digest in `images.lock`, is green. Promotion waits for that commit. The image's baked workshop clone is of main as it stood before the promotion, and both the terminal's entrypoint and the Gitea seed job refresh it when they start. The check needs the network, so the Test command leaves it out: `tests/test_web_terminal_lock_check.py` covers the triggers and the lock parsing there, and `images-lock-check.yml` runs `scripts/test_check_web_terminal_lock.py`, which gives the check a replaced digest and expects it to fail.

## The trace-link check removes its cluster in two steps and keeps its screenshots (issue #93)

Date: 2026-12-28

Question: the second attempt built the platform and then waited 40 minutes for an Application called `gateway-api`, which no manifest declares, so the browser check never ran. Its teardown spent 20 more minutes on a VPC that three security groups held. What changes before the next attempt?

Answer: three things.

- The script waits for `gateway-api-crds`, the name in `solution/platform/2-ai-plane/gateway-api/application.yaml`.
- The teardown destroys `module.eks` first, then deletes the security groups the load balancer controller made, then destroys the rest. On 2026-12-28 those groups could be deleted once the cluster was gone, and Terraform retried the VPC until they were. The full destroy still clears them and tries again if it stops.
- The screenshots and the probe's result are written outside the work directory, because the teardown deletes that directory and a failure in the browser would leave nothing to read.

Decided by: hecaton's run on #93, from the custodian tier's account of the attempt.

What it changes: `tests/test_gateway_trace_link_check.py` fails when the script waits for a name no manifest under `solution/platform` declares. The attempt did show half of the link on a live build. `gateway-audit-log` reported Accepted, a line in Loki from the demo agent's request carried `trace_id` as structured metadata, and Tempo returned the trace with that ID. The Grafana links in both directions are still unseen on a cluster.

## External Secrets generates Grafana's admin password, and the trace-link check installs its own commit (issue #93)

Date: 2026-12-29

Question: the third attempt built the platform, and Grafana then refused the admin password in its own Secret. The Grafana chart keeps a generated password only by looking its Secret up in the cluster, and Argo CD renders charts without that lookup. Each render wrote another password and restarted Grafana. Where does the password come from instead, and how does the next attempt test the correction before it is on `main`?

Answer:

- `solution/platform/1-foundation/grafana-admin/` declares a `Password` generator and an `ExternalSecret` with `refreshPolicy: CreatedOnce`, and `grafana.admin.existingSecret` names the Secret they make. No credential is in Git. It is its own Application, so the metrics stack does not wait for the External Secrets CRDs. A seed Job was the alternative, and it would need an image and permission to write Secrets.
- The Gitea seed job takes an optional commit. `scripts/provision/live-check/gateway-trace-link.sh` passes the commit it is checked out at and refuses to go on if Gitea was seeded from another. Student clusters pass none and still get current `main`.
- The check waits for Grafana's rollout to finish before the browser opens.

Decided by: hecaton's run on #93, from the custodian tier's account of the attempt.

What it changes: two renders of kube-prometheus-stack 90.0.0 with these values are identical, where they differed before. The External Secrets v2.10.0 controller was run on 2026-12-29 against a local Kubernetes API server with this manifest. It wrote one 32-character password and kept it through a second apply and a metadata change. The API server added no field to either spec, so Argo CD has no drift to correct. Deleting the Secret makes another password, and Grafana has to be restarted to read it. None of this has run on a full cluster yet.

## The check of the publisher's patched tree reports every failure from one cluster (issue #127)

Date: 2026-12-28

Question: `scripts/provision/live-check/publisher-book-print.sh` makes about 20 checks on a cluster that takes over an hour to build. Does it stop at the first failure, as the trace-link check does?

Answer: no. A step that everything after it needs, such as the Terraform apply or the Gitea seed, stops the run. A failed check is recorded, the rest still run, and the run exits nonzero at the end. The three attempts on #93 each found one defect and each needed a new cluster.

- A skipped test fails its gate, and so does a gate that ran no tests.
- The script refuses to start when the publisher's `main` is no longer `1131e55`, because the series was written for that commit.
- It restarts the Argo CD controller once if an Application reports `unable to resolve parseableType`, which is what `publisher-patches/argo-cd-controller-restart-note.patch` tells readers to do, and it logs that it did.
- The audit lines it ships to Loki are its own calls, written through the publisher's `.claude/hooks/audit.sh`.

Decided by: hecaton's run on #127.

What it changes: the build, wait and teardown code moved from `gateway-trace-link.sh` to `throwaway-cluster.sh`, which both scripts source. No cluster has run the script. On 2026-12-28 it ran against a real clone with the real series and the publisher's real shell scripts, with the cloud tools and the test results recorded, and printed tree `657219183083b2707783802f6f6fa75d83268bf4`.

## The student cluster and lab VPC roots pin each module to one version (issue #124)

Date: 2026-12-28

Question: `terraform init` in `scripts/provision/cluster` failed from a fresh clone for the reason recorded under issue #93: the range `~> 21.0` took EKS module 21.31.0, which needs AWS provider 6.59, and the committed lock file holds 6.51.0. Does this root take EKS 21.23.0 and keep its lock, or move module and lock to the versions `dev-cluster` uses?

Answer: EKS 21.23.0 with the lock unchanged. It is the last release that accepts the locked provider (21.24.0 needs 6.52). Pod Identity is 1.12.1, and the VPC module in `scripts/provision/lab-vpc` is 5.21.0, the last release of the 5.x line its range allowed. Issue #124 asks for the committed lock files to stay as they are, which rules out the `dev-cluster` versions.

Decided by: hecaton's run on #124, from the two options the issue names.

What it changes: from a fresh clone, `terraform init` and `terraform validate` succeed in both roots and leave the lock files as committed. No plan or apply has run with these versions. `dev-cluster` stays on EKS 21.24.2 and provider 6.55.0, so the throwaway cluster and the student clusters differ by one minor release of the EKS module. `tests/test_fleet_contract.py` fails on a version range in either root, and `versions.lock.md` lists the EKS module versions in use.

## Two more patches join the publisher series before its first cluster run (issue #128)

Date: 2026-12-28

Question: the run on #127 found two defects in the patched publisher tree that would probably fail the cluster run, and filed them as #133 and #134. Does the first cluster run wait for them, and what about the load balancer controller's certificate, which also changes on every render?

Answer: both fixes join the series now, as `grafana-admin-login.patch` and `applicationset-poll-interval.patch`, because a run costs hours and any patch changed after a pass needs another run. The certificate stays as it is for this run and is filed as a follow-up.

- The Grafana fix is this repository's own from #93. It adds a foundation Application, `grafana-admin`. Page text in Chapter 3 calls its list of Applications a representative excerpt that may evolve, so the printed page still holds.
- The ApplicationSet polls every 60 seconds. Argo CD v3.4.4's default for an SCM generator is 30 minutes (`DefaultSCMProviderRequeueAfter`), and the printed `eventually` waits 360 seconds.
- The publisher's load balancer controller chart, 3.4.0, writes another webhook certificate on each render. The 2026-11-15 cluster run passed phase 1, its check for OutOfSync Applications included, with that chart. Moving the certificate to cert-manager changes how the controller starts, and nothing has shown that it is needed.

Decided by: hecaton's run on #128.

What it changes: the series is thirteen patches and gives tree `f5309dd4ae5842488ce50063162347a7d3c1b101`, where eleven gave `657219183083b2707783802f6f6fa75d83268bf4`. No cluster has run it yet.

## The series keeps one Grafana patch, the one the cluster run is pinned to (issue #133)

Date: 2026-12-28

Question: the runs on #128 and #133 each wrote a `grafana-admin-login.patch` with the same fix. The one from #133 also had a test that rendered the vendored chart twice with helm. Which one stays?

Answer: the one from #128, unchanged. The cluster run is escalated for tree `f5309dd4ae5842488ce50063162347a7d3c1b101`, and any edit to a patch gives another tree. Its test checks that `grafana.admin.existingSecret` names the generated Secret, and needs no helm. It would not notice a later chart that generates some other value on each render. Issue #135 asks for a test that renders every vendored chart twice, in this repository.

Decided by: hecaton's run on #133, while merging with #128.

What it changes: no patch. On the patched tree two renders of chart 86.3.2 are identical, and with `existingSecret` removed they differ and the patch's test fails. The publisher's pinned External Secrets, 2.6.0, was run against a local Kubernetes 1.34 API server with the same `Password` and `ExternalSecret`. It wrote one 32-character password and kept it through a second apply, a metadata change and a controller restart, and the API server added no field to either spec.

## This repository's ApplicationSet polls Gitea every 60 seconds too (issue #134)

Date: 2026-12-28

Question: `solution/platform/3-self-service/applicationset.yaml` here has the gap that `publisher-patches/applicationset-poll-interval.patch` fixes for the publisher. Which interval does it take?

Answer: 60 seconds, the same as the patch. Argo CD v3.5.2, the version pinned here, still defaults an SCM generator to 30 minutes (`DefaultSCMProviderRequeueAfter`), and the Phase 7 target is under 6 minutes from form to trace. Gitea runs in the cluster, so the extra requests reach no external service.

Decided by: hecaton's run on #134.

What it changes: `tests/test_applicationset_polling.py` reads the target from `spec/phases/phase-7-self-service.md` and fails if the interval is unset or more than a quarter of it. The patch series is unchanged and still gives tree `f5309dd4ae5842488ce50063162347a7d3c1b101`. No cluster has run this manifest with the interval set.

## The Grafana patch has two lines of context in one hunk, so it applies to the publisher's main alone (issue #136)

Date: 2026-12-28

Question: `publisher-patches/README.md` said `grafana-admin-login.patch` also applies to the publisher's `main` at `1131e55` alone. In a fresh clone it did not. The values hunk had the Alertmanager claim from `book-print-alertmanager-gp3-volume.patch` in its context, and `git am -3` could not rebuild that file's earlier version. It works only in a clone that has already applied the series. Does the claim go, or does the patch change?

Answer: the patch changes. That hunk now has two lines of context on each side, which are the same in both trees. No added or removed line changed, so the series still gives tree `f5309dd4ae5842488ce50063162347a7d3c1b101`, the one the cluster run is pinned to.

Decided by: hecaton's run on #136.

What it changes: the login fix can be pushed to the publisher before the rest of the series. A patch regenerated with plain `git format-patch` gets three lines of context back and has to be trimmed again. Every other patch the README says applies to `1131e55` alone was tried in a fresh clone the same day, and each one did.

## A network test command, declared as the E2E command (issue #137)

Date: 2026-12-28

Question: the test that runs `terraform init` in a fresh clone needs the Terraform registry. The Test command runs only tests that pass everywhere, and `scripts/run-e2e-tests.sh` refuses to start without a cluster. Where does this test run?

Answer: in `tests/network/`, run by `scripts/run-network-tests.sh`, which AGENTS.md now declares as the `E2E command:`. Question 552 removed that line because the gate host has no cluster. This command needs terraform and the network, which the gate host has. The phase gates stay a manual step.

Decided by: hecaton's run on #137.

What it changes: the gate from staging to main runs the network tests, where it ran the Test command a second time. The Test command still runs on every change and in CI. A registry outage now stops a promotion until the registry answers. Each root downloads its providers again, over 800 MB unpacked, and the test deletes them when it ends.

## cert-manager issues the load balancer controller's webhook certificate (issue #135)

Date: 2026-12-28

Question: the aws-load-balancer-controller chart 3.5.0 generates its webhook certificate at render time, and Argo CD renders without the cluster lookup the chart would use to keep one. Where does the certificate come from, given that `scripts/provision/vtt/apply.sh` installs the same chart before cert-manager exists?

Answer: the Application sets `enableCertManager: true`. Provisioning still lets Helm generate the certificate, and cert-manager issues over it in phase 1, into the same Secret, `aws-load-balancer-tls`.

- `ignoreDifferences` on the certificate fields would hide the change from Argo CD and leave the renders different. Passing a certificate in the values would put its private key in Git.
- The Application moves to sync wave 1 and takes the retry timing of `cert-manager-issuers`. Waves here do not wait for an Application to be Healthy, so its first sync can fail until cert-manager's CRDs and webhook are up.
- `apply.sh` sets `keepTLSSecret=true`, so a second run reads the certificate back from the cluster.
- `tests/test_chart_renders.py` is in the Test command and needs helm. GitHub's `ubuntu-latest` image carries it (3.22.1 in image 20261129.29.1).

Decided by: hecaton's run on #135.

What it changes: two renders of every vendored chart an Application installs are identical. This was run on 2026-12-28 on a local kind cluster with Kubernetes 1.37, using the function from `apply.sh`, then cert-manager v1.20.2 and the Application's render applied server-side with kubectl.

- With no cert-manager in the cluster the controller installed and became ready, and a second provisioning run kept its certificate.
- cert-manager then took over the Secret. Its CA injector kept the old CA beside the one it issued, both controller pods reloaded within 35 seconds, and an Ingress sent every 8 seconds for 90 seconds was accepted each time. A second render showed no diff against the cluster.
- With the old values, a second render replaced the certificate and the webhook refused Ingresses with `x509: certificate signed by unknown authority` for about 10 seconds, until the pods reloaded. So the defect did break the webhook, briefly, each time Argo CD applied a render.

Argo CD itself was not part of that run, and neither was a provisioning run after cert-manager had taken over. No EKS cluster has run this yet.

## question 4256: the push to the publisher's main stays Michael's (issue #78)

Date: 2026-12-28

Question: question 4256 was answered "Go ahead: approving what publishes nothing live: proceeds". Does that let a run push `cluster-run-phase-7-and-8-defects.patch` to the publisher's `main`?

Answer: no. The answer covers work that publishes nothing live, and the publisher's repository is public, so a push there reaches readers at once under Michael's name. The independent judge refused this same push on 2026-12-27 for that reason and named Michael as the one who makes or approves it (peopleforrester/hecaton#1718). The answer was given by rule, and its own text says Michael did not decide it.

Decided by: hecaton's run on #78, applying the refusal and the entries for questions 3889 and #65 above.

What it changes: nothing is pushed. Michael's request, with the changes, both options and the commands, is the comment https://github.com/peopleforrester/packt-agentic-devops/issues/78#issuecomment-8168682680. The issue waits for him to push or to hold the patch for #129.

## The publisher's load balancer certificate patch stays outside the series (issue #138)

Date: 2026-12-28

Question: `publisher-patches/load-balancer-webhook-certificate.patch` carries #135's fix to the publisher's chart, 3.4.0. Does it join the series for #65 before the cluster run on #128, and does the controller start when cert-manager is installed at the same time?

Answer: it stays outside the series, and the controller does start. The patch sets `enableCertManager`, moves the Application from sync wave 0 to wave 1 and gives it the retry of `cert-manager-issuers`, as #135 did here. It leaves out #135's change to `apply.sh`, because the publisher's provisioning does not install this chart.

- The cluster run is pinned to tree `f5309dd4ae5842488ce50063162347a7d3c1b101`, and another patch in the series gives another tree. Issue #138 asks for the fix in the series only if that run fails phase 1 on this Application being OutOfSync.
- The run should not meet the defect. Argo CD keeps a rendered manifest and renders again on a hard refresh or once its cached copy is gone. Neither the check script nor the publisher's scripts ask for a hard refresh.

Decided by: hecaton's run on #138.

What it changes: the patch can be pushed at any point, before or after the series. Both cases were run on 2026-12-28 on a kind cluster with Kubernetes 1.37 and the publisher's Argo CD, v3.4.4.

- The patched Application and the cert-manager Application were applied together to an empty cluster, which is harder on the start order than two waves. The controller's sync succeeded on its second retry, and both were Synced and Healthy after 62 seconds. Four hard refreshes and a sync left the certificate and the CA as they were, and all 12 test Ingresses were accepted.
- With the publisher's current manifest, each hard refresh replaced the certificate, and the webhook refused Ingresses while the pods held the old one. Four ordinary refreshes and a sync did not replace it.

This also covers the Argo CD part that #135 could not run, for chart 3.4.0. No EKS cluster has run the patch.

## Grafana does not update its bundled plugins at startup (issue #93)

Date: 2026-12-28

Question: the cluster check of 2026-12-29 UTC found Grafana 13.2.1 with no Loki, Tempo or Prometheus plugin about 20 seconds after it started, while its Application was Healthy. Grafana updates its bundled plugins in the background at startup. The chart gives it a read-only root filesystem, so each update stops the plugin, fails to delete the old copy and leaves it unregistered. What stops that?

Answer: `grafana.ini` sets `plugins.preinstall_auto_update` to `false`. Grafana then keeps the plugin versions its image ships, which are the ones the chart pin was chosen with.

- `preinstall_disabled: true` would also work, and would remove the Drilldown apps that Grafana downloads at startup. Nothing here needs them gone.
- A writable root filesystem would let the updates through, and each build would then run whatever plugin versions grafana.com had that day.

Decided by: hecaton's run on #93.

What it changes: `tests/test_chart_renders.py` fails if the rendered Grafana has a read-only root filesystem and the update is on. The phase 2 gate asks Grafana for each data source's health, because it still lists a data source whose plugin is gone. `scripts/trace_link_probe.py` names a missing plugin before it sends its request.

This was run on 2026-12-28 on one host with rootless Podman: the pinned Grafana, Loki, Tempo, collector and agentgateway images, with the configuration the charts render from this repository. With the old values Grafana answered 404 for all three plugins. With the setting it answered 200, and the probe clicked from the log line to its trace and back. Loki was reached directly there, without the chart's nginx gateway, and agentgateway ran from a hand-written file with the same settings as the `gateway-audit-log` policy. No cluster has run it yet.

The publisher's repository does not have this fault. Its Grafana, 13.0.2 from chart 86.3.2, has a writable root filesystem, and its Loki, Tempo and Prometheus plugins were still registered 40 seconds after a start with that chart's `grafana.ini`.

## question 4286: the cluster run's command is written out in plain words (issue #128)

Date: 2026-12-29

Question: the command that builds the throwaway cluster for the publisher's patched tree was escalated and refused before it ran. What has to change before it is escalated again?

Answer: "a command whose words are encoded, evaluated or held in a variable cannot be read by the rule check or the judge: write it out, or run a script committed to one of Michael's repos."

Decided by: the coordinator under Michael's standing rules, not by Michael.

What it changes: the command moves into its throwaway clone and starts `scripts/provision/live-check/publisher-book-print.sh` by that path, and the commit sha is written where it is used. Before, the script's path began with a variable and the sha was held in one. The script, the patches and the tree under test stay as they are.

## The publisher's tree ships the prompt guard's adapter, and the cluster run goes again (issue #128, question 4296)

Date: 2026-12-29

Question: the first cluster run of the patched publisher tree failed 8 of its 20 checks. Which fixes join the series, and does the publisher's repository ship `llm-guard-adapter`, which page 166 of the book leaves for the reader to build?

Answer: five patches join the series, and it ships the adapter. The coordinator's answer to question 4296 says to fix the causes in the patches and the test helper, then escalate the run again.

- The adapter is the one decision D23 put in this repository. Without it the guard's Service does not exist, agentgateway v1.3.0 leaves the guard out, and the Phase 5 gate, which has to pass here, cannot. `llm-guard-adapter-does-not-ship.patch` stays first in the series, because it can still go to the publisher alone before the cluster run passes. The book's page 166 and the errata row for page 177 then disagree with the repository, so that row needs new text before it is pushed.
- The model list, the two golden-path addresses and the curl helper each get their own patch, so one can be changed without the others.
- `agent-policy-reports.patch` fixes something the run did not reach. Kyverno may not read kagent Agents, so no policy report could cover a generated service.
- The page 135 check asks again, up to three times, when kubectl returns nothing. An answer of any kind is judged as it stands.

Decided by: hecaton's run on #128, on the coordinator's answer to question 4296. Michael did not decide it.

What it changes: the series is eighteen patches and gives tree `ad4ebbbb406665e3fde82216cfd72bc2dae293f4`. The five are tested without a cluster. The cluster run is escalated again for this tree, and `publisher-patches/README.md` records the pass once there is one.

## The six defects of the publisher's cluster run are fixed here too (issue #140)

Date: 2026-12-29

Question: the first cluster run of the publisher's tree failed on six defects this repository also carries, at later pins. Which of them occur at this repository's versions, and what does fixing them change?

Answer: all six occur, and each takes the publisher's fix. Five were checked at the versions pinned here. The sixth keeps the publisher's evidence, because both repositories run the same LLM Guard image.

- The model list: agentgateway v1.5.0 was run on one host against a stand-in model and guard webhook. `GET /v1/models` got 400, where v1.3.0 gave 503. With `Passthrough` it got 200, a prompt the stand-in guard rejects still got 403, and the gateway's own `Models` type answered 501.
- The clone address: Argo CD v3.5.2 (`applicationset/services/scm_provider/gitea.go`) still returns the SSH address when `cloneProtocol` is unset, and the page address, without `.git`, when it is `https`.
- The project: `agent-services` allowed the `platform` organization, and the ApplicationSet scans `agents`. The corrected address would still have been refused, so the project now allows `agents`, as the book prints it.
- The catalog path: Backstage 1.51.2 (`packages/integration/src/helpers.ts`) resolves a path with a leading slash from the repository's root.
- The curl helper: it attached with `kubectl run --rm -i`, whatever the platform's versions are.
- Kyverno: chart 3.9.0 gives the reports controller no rule for `kagent.dev`, and no vendored kagent chart adds one to the `view` role.
- LLM Guard 0.3.16: the CPU limit is 2, and the trace test sends `trace-probe` in lower case. The scan times and the score come from the publisher's fix for #128 and were not measured again.

Decided by: hecaton's run on #140.

What it changes: `tests/test_golden_path_addresses.py` is added, and the tests for the gateway, the helper, the scanner and the rendered Kyverno chart each hold their fix. No cluster has run any of this.

## The prompt guard remembers the verdict on a message it has scanned (issue #141)

Date: 2026-12-29

Question: an agent resends its whole conversation on every turn, and `llm-guard-adapter` scanned all of it each time inside one eight-second deadline. How does a long chat stay inside the deadline without letting an unscanned message through?

Answer: the adapter keeps LLM Guard's verdict on each call, in memory, and scans only the messages it has no verdict for.

- A verdict is found only by a SHA-256 digest of the exact call: the path and the body. A message that differs by one character is scanned, and a model answer is scanned again when it comes back as part of a prompt, because the two sides run different scanners. No message text is kept.
- Only a reply that carries a verdict is kept. A timeout, an error or a reply with no verdict is refused as before, and the next request scans that message again.
- A verdict lasts one hour from its scan, and using it does not extend it. After a change to the scanner's config, restart the adapter too, or passes from the old config can stand for up to that hour.
- The store holds 4,096 verdicts and drops the one used longest ago.
- A longer deadline would not help: agentgateway gives up on the webhook at 10 seconds.

Decided by: hecaton's run on #141.

What it changes: a turn costs the scans of the messages added since the last one, normally two. A long chat the adapter has not seen, as after a restart, can still pass the deadline and be refused. Each finished scan is kept, so sending it again carries on from there.

This was measured on 2026-12-29 on one host, with the shipped image and config held to the manifest's limit of one CPU. A short message took about 0.7 seconds, and 20 of them 13.9 seconds. The adapter without the store refused the test chat at 17 messages. With it, every turn of the 20-message chat was answered, and the scanner's log shows 20 prompt scans for 20 messages. `tests/network/test_llm_guard_long_chat.py` holds this in the E2E command. agentgateway was not part of that run, and no cluster has run it yet.

The same 20 scans took 1.2 seconds with ONNX Runtime set to one thread. It starts one for each core of the host, whatever the CPU limit. LLM Guard has no setting for it, so that change is left to its own issue.

## The guard's fail-closed message is quoted whole, for each gateway version (issue #142)

Date: 2026-12-29

Question: `scripts/guard_verdict.py` and the LLM Guard demo README quoted `failed to process LLM request` for a prompt guard that is down. What does the pinned agentgateway return in each repository, and how is the publisher's copy corrected while the cluster run on #128 is pinned to its series?

Answer: the two versions word it differently, and each repository quotes its own. Both images were run on one host with a stand-in model and guard.

- v1.5.0, pinned here, answers 503 `failed to process LLM request: prompt guard failed` when the scan of the prompt fails, and `failed to process LLM response: prompt guard failed` when the scan of the answer does. The old text matched only the first.
- v1.3.0, pinned by the publisher, answers 503 `processing failed: prompt guard failed` in both cases.
- The script looks for the whole message. The first words alone also start the gateway's answer to a request it cannot parse, which is 400 on v1.5.0 and 503 on v1.3.0.
- The publisher's two fixes are patches that go on after the series and stay out of its list. Adding them to it would change the tree the cluster run tests.

Decided by: hecaton's run on #142.

What it changes: `tests/network/test_guard_fail_closed_body.py` runs the pinned image in the E2E command, so a re-pin that changes the wording fails there. The publisher's smoke test reads a finished pod's log. This repository's smoke test still attaches, and #144 has that change.

## The generated route strips its prefix, at both kagent runtimes (issue #145)

Date: 2026-12-29

Question: the publisher's patch rewrites `/agents/<name>` to `/` because the agent answers 404 under the prefix. Is that so at kagent v0.10.0, and does this repository take the publisher's other golden-path fixes?

Answer: the 404 holds for one of the two runtimes, and the rewrite is needed for both. Both agent images at 0.10.0 were run on one host and asked for the same things at the root and under the prefix.

- The Go runtime, which v0.10.0 gives an Agent that names none, answers JSON-RPC on any path. It serves its agent card only at `/.well-known/agent-card.json`. Under the prefix, a request for the card gets a JSON-RPC `invalid request` error with status 200, so an A2A client cannot discover the agent through the gateway.
- The Python runtime, the default at the publisher's v0.9.9, answers 404 to both under the prefix.
- With the rewrite, agentgateway v1.5.0 in front of the Go image returned the card and answered the call.

The skeleton's contract test now expects the `agentgateway-proxy` parent its route has. The generated Application carries the two labels the book prints, `agentic-platform.io/repository` and `app.kubernetes.io/managed-by`.

Decided by: hecaton's run on #145.

What it changes: `tests/test_agent_service_skeleton.py` renders the skeleton and runs its contract test without a cluster. `tests/network/test_agent_service_route.py` sends requests through the rendered route to the pinned agent image in the E2E command. The card still names the agent's in-cluster address, because kagent writes it. No cluster has run any of this.

## LLM Guard's memory limit is 3 GiB, because a first start needs more than 2 (issue #147)

Date: 2026-12-29

Question: the shipped LLM Guard was killed for memory once, on a first start with an empty model directory at the manifest's 2 GiB limit. Does that happen again, and what stops it?

Answer: it happens again, and a limit of 3 GiB stops it. The shipped image and config were run with rootless podman on one 24-core host, with no swap and a new model directory for each first start.

- The kill comes after the download, while ONNX Runtime loads the model. Process memory goes from 0.5 GiB to about 2 GiB in one or two seconds. All of it is in use, so the kernel has no file cache left to drop.
- At 2 GiB both first starts were killed with exit 137: one by hand, one in the test below.
- Three first starts measured with larger limits peaked at 1,878, 1,922 and 2,140 MiB of process memory, and settled between 1,760 and 1,788 MiB.
- With the model already there, the peak was 1,783 to 1,814 MiB. Those starts survived at 2 GiB with little to spare.
- A separate container for the download would leave every later start that close to the limit, so the limit goes up and the pod keeps its one container.

Decided by: hecaton's run on #147.

What it changes: `limits.memory` goes from 2Gi to 3Gi. `tests/network/test_llm_guard_first_start.py` runs a first start at the manifest's limit in the E2E command, and the long chat test holds the scanner to that limit too. The memory request stays at 512Mi, which is less than the 1.7 GiB the scanner settles at, so the scheduler counts too little for it. No cluster has run any of this. The publisher's manifest still says 2Gi.

## The errata describe the publisher's repository as the series leaves it (issue #143)

Date: 2026-12-29

Question: the series now ships `llm-guard-adapter` and drops the leading slash from the template's `catalogInfoPath`. What do the errata say about pages 166, 177 and 222, and which copy of the text changes first?

Answer: they describe the repository after the series, because `prompt-library-and-errata.patch` goes on after it.

- Page 166 gets a row. The repository ships the adapter, so the reader has none to build. The policy file on pages 167 to 168 has the same name as the repository's and calls a Service, `llm-guard-webhook`, that the repository does not create, so the row says to apply it only with an adapter of the reader's own.
- Page 177 keeps its approved wording without the clause that said the adapter does not ship.
- Page 222 gets a row marked "breaks a step". With the printed slash, the form's register step failed with a 400 on the 2026-12-29 cluster run.
- The draft is in packt-b41697, which a run here cannot push to. The three rows are in the patch now, and packt-b41697#83 carries the same rows as a diff for the draft.

Decided by: hecaton's run on #143.

What it changes: the Errata section has 67 rows and the draft will have 69. The two left out are the ones the series fixes. The series and its tree are unchanged. `tests/test_publisher_patches.py` fails if a patch's page 177 row says again that the adapter does not ship, or if the rows for pages 166 and 222 stop matching the patches they describe.

## The agent-service skeleton quotes every form value with `dump` (issue #153)

Date: 2026-12-29

Question: a system message of two lines, or a description such as `Triage: incidents`, gave the generated repository YAML that nothing could parse. How does a form value get into the skeleton's YAML files?

Answer: through nunjucks' `dump` filter, which is JSON.stringify. A JSON string is a quoted YAML string, so any text keeps its content.

- Backstage 1.51.2 ships scaffolder backend 4.0.0. It renders the skeleton with autoescape off and the built-in filters on, so `dump` works there and values are otherwise pasted in as they are.
- `indent(6)` under the block scalar would keep the message readable over several lines. A message whose first line is indented would still break the file, so the message is one quoted line with `\n` in it instead.
- The rule covers the owner, the model config and the name too. The first two are free text, and the form accepts a name such as `123`, which unquoted YAML reads as a number.
- The form does not require a description. A blank one was written as null, which the catalog's schema refuses with "/metadata/description must be string". `default("")` makes it an empty string.

Decided by: hecaton's run on #153.

What it changes: `catalog-info.yaml`, `manifests/agent.yaml` and `manifests/httproute.yaml` in the skeleton. `tests/test_agent_service_skeleton.py` renders them with such values. The skeleton was also rendered once with the nunjucks file from scaffolder backend 4.0.0, and the catalog entry passed the schema check in `@backstage/catalog-model` 1.9.0. Backstage itself was not run. The publisher's skeleton still pastes the values in.

## The publisher's LLM Guard gets the 3 GiB limit in a patch outside the series (issue #156)

Date: 2026-12-29

Question: the publisher's manifest has the same LLM Guard image, scanner list and 2Gi limit that were killed on a first start here. Where does the fix go?

Answer: in `llm-guard-first-start-memory.patch`, which goes on after the series and stays out of its list, as the two patches for #142 do. Changing `llm-guard-adapter-ships.patch` or adding to the list would change the tree the cluster run tests.

Decided by: hecaton's run on #156.

What it changes: the limit goes from 2Gi to 3Gi once the patch is pushed. The series tree is unchanged, so a cluster run of the series still starts LLM Guard at 2Gi and may see it killed once. Whether the pod recovers on its second start has not been checked.

## The smoke test's trace check counts only the agent turn it drives (issue #150)

Date: 2026-12-29

Question: the smoke test's Tempo check read whatever traces were already there. After it drives an agent turn, which spans count as that turn's?

Answer: a span whose `gen_ai.operation.name` is `invoke_agent`, in a trace no older than the moment the turn was sent. The phase gates' search, any span with `gen_ai.operation.name`, can pass without the turn.

- agentgateway v1.5.0 has `gen_ai.operation.name` among its trace attributes and samples every request here, so the guarded prompts the smoke test sends just before can match that search with agent tracing off.
- Tempo 2.9.0 was run on one host with the config the vendored chart renders. The old search returned a ten-minute-old agent trace. The same search with a `start` left it out, and a span sent afterwards was found 14 seconds later.
- Tempo answers 400 to a `start` with no `end`. The end is an hour ahead, so a local clock that runs slow does not hide the turn.

The guarded prompts get 90 seconds of curl time and the turn 240, as in the phase gates. The turn's request is written out in the script a second time, and a test compares it with the gates' own.

Decided by: hecaton's run on #150.

What it changes: a smoke test of a healthy platform takes longer by one agent turn and the wait for its span, which can last 120 seconds. `tests/test_smoke_test.py` runs the script and the gates' helpers against one stand-in kubectl and compares what they send. No cluster has run this. The `agent_traffic` fixture still accepts any span with the attribute, and the publisher's smoke test still has both defects.

## The second cluster run's four defects are fixed in the series, and page 239's query stays as printed (issue #128, question 4303)

Date: 2026-12-29

Question: the second cluster run of the patched publisher tree failed 3 of its 20 checks. Where does each fix go, and does the trace query change to the name kagent reports?

Answer: four patches join the end of the series, and the printed query stays.

- The trace name is changed in the collector. The coordinator's answer to question 4303 suggested `incident_triage` in the test, and asked whether the book prints the query. It does, on page 239, with `incident-triage`. A changed test would pass while a reader who types the page still finds nothing.
- Kyverno's silence is upstream defect kyverno#17084, read in the v1.18.1 source and matched to the controller's log. The fix is not in any 1.18 release, and the publisher's `main` keeps the printed pins, so the tree documents a restart of the reports controller. A job that restarts it on a schedule would add a workload the book does not describe.
- The live check does what that README says. It waits three minutes for a report that names the agent, and restarts the controller only if none appears. Its log says which happened, and prints Kyverno's own count of dropped reports first. The run now makes 21 checks.
- `llm-guard-first-start-memory.patch`, `guard-fail-closed-message.patch` and `smoke-test-reads-the-pod-log.patch` stay out of the series. They belong to other issues, and none of the failed checks came from what they fix.

Decided by: hecaton's run on #128, on the coordinator's answer to question 4303. Michael did not decide it.

What it changes: the series is twenty-two patches and gives tree `722d4eec731d0da6631706dbe0b2b021bd311640`. The cluster run is escalated again for this tree. A rehearsal of the Kyverno fault on a local Kubernetes cluster did not happen, because the session's permission check refused the install.

## The scanner starts through a script that sets the classifier's thread count (issue #146)

Date: 2026-12-29

Question: ONNX Runtime runs the prompt-injection classifier on one thread per core of the node, whatever the container's CPU limit. LLM Guard's config has no key for the count. Where is it set?

Answer: in `serve.py`, a short script in the ConfigMap `llm-guard-server`. It replaces the image's `entrypoint.sh`, sets the count on LLM Guard's model definition, and starts the same server with the same settings. The count is `OMP_NUM_THREADS`, which a test holds equal to the CPU limit.

- A model definition's `kwargs` go to optimum, whose `session_options` argument reaches ONNX Runtime. Nothing in the image is patched.
- The issue's measurement used a `sitecustomize.py`. Python prints an error raised in that file and carries on, so a broken one would start the scanner with the old thread count. If `serve.py` fails, or its mount is missing, the container does not start.
- Changing ONNX Runtime's default options does not work: 1.22.0 hands out a copy.
- `serve.py` covers PromptInjection, the only scanner in our config that loads a model. A test fails if another scanner is added.

Decided by: hecaton's run on #146.

What it changes: measured on one 16-CPU host with the shipped image and config, pinned to two CPUs. Before, a scan ran on 16 threads, and a freshly started adapter refused a 20-message chat at its deadline after 13 scans. After, a scan runs on two threads, and the same chat is answered on the first request, in about 1.9 seconds. `tests/network/test_llm_guard_long_chat.py` holds both in the E2E command. No cluster has run it yet.

ONNX Runtime also uses the thread that asks for a scan. The adapter scans one message at a time for each request, so two chats scanned at the same moment use three threads between them.

## A request's identifier reaches the agent's spans through tracestate (issue #154)

Date: 2026-12-29

Question: the publisher's patch tells the generated Agent to operate read-only, and sets a Python instrumentation variable so that an agent's span records `X-Request-ID`. Do both belong here, where an Agent gets kagent v0.10.0's Go runtime?

Answer: the instruction does. The variable does nothing in the Go runtime, so the identifier takes another way to `request.id`.

- The skeleton adds the book's line, "Operate read-only. Cite evidence and escalate uncertainty.", under the text from the form, and the form says so. It is an instruction to a model and enforces nothing. The generated Agent lists no tools, so it has none to change a cluster with.
- The Go runtime wraps its server in `otelhttp`, which records a fixed list of attributes and no request header. The 0.10.0 image was run with the publisher's variable set, and its spans did not have the header.
- The runtime does read the W3C trace headers, and OpenTelemetry keeps `tracestate` on every span of a trace. A gateway policy, `request-id`, puts the identifier there, and the collector copies it to `request.id`. All of the agent's spans get it, where the publisher's variable marks the server span alone.
- Setting `runtime: python` on the generated Agent would make the publisher's variable work. It would also move every generated agent off the default runtime for one attribute.

Limits: only a request that crosses `agentgateway-proxy` gets the attribute. An identifier with a character outside letters, digits and `._:/+-`, or longer than 128, is not copied. A caller that sends both `X-Request-ID` and a `tracestate` with its own `request-id` entry loses the whole `tracestate`, because a key may appear once.

Decided by: hecaton's run on #154.

What it changes: `request-id-policy.yaml` in `agentgateway-runtime`, a `transform/request_id` processor in the collector, and the skeleton's `agent.yaml`. `tests/network/test_agent_service_route.py` sends requests through agentgateway v1.5.0, the Go image and collector 0.159.0 with the shipped policy and processor. The skeleton's message was also rendered once with nunjucks 3.2.4. No cluster has run any of this. The Go runtime reports `incident-triage` as service `incident_triage`, so the query on page 239 still finds nothing here until #161 settles the name.

## LLM Guard requests 2 GiB of memory, and the node has room for it (issue #157)

Date: 2026-12-29

Question: LLM Guard requested 512Mi and settles far above it. What should it request, and does the t3.2xlarge have room for that next to the other pods?

Answer: 2Gi. The node has room.

- The shipped image and config were measured on one host with rootless podman, at the manifest's limits and with the startup script from #146. The kubelet counts a container's working set, which is the memory in use less inactive file cache. It was 1,849 MiB when the scanner became ready on a first start, the same a minute later, and 1,852 MiB after 22 scans. Process memory alone was 1,798 MiB, close to the 1,760 to 1,788 MiB in #147.
- The pods' memory requests came to about 14.9 GiB before this change and come to 16.4 GiB after it. vLLM's 10Gi is most of that. The sum renders every vendored chart with our values, and adds the pods that operators create, the web terminal and the EKS add-ons. Argo CD's chart is not vendored, and our values set no request for it, so it counts as zero.
- The node has 32 GiB. At 110 pods the kubelet reserves 1,465 MiB and holds back 100 MiB for eviction, which leaves about 29 GiB for pods once the kernel has its share. About 13 GiB stays unrequested. Each agent a reader generates requests 384Mi of it, and a rolling update of LLM Guard needs a second 2Gi for a short time.
- Many pods here request nothing, so the sum is lower than what the platform uses. The request does not change what LLM Guard uses. It changes what the scheduler counts, and how early the kubelet picks this pod when the node runs short.

Decided by: hecaton's run on #157.

What it changes: `requests.memory` goes from 512Mi to 2Gi, and the 3Gi limit stays. `tests/network/test_llm_guard_first_start.py` compares the loaded scanner's working set with the request in the E2E command. The node figures are worked out from the manifests and from AWS's and the charts' defaults. No cluster has run this. The publisher's manifest still requests 512Mi.

## The publisher's skeleton quotes its form values in a patch outside the series, and the errata get three rows (issue #158)

Date: 2026-12-29

Question: the publisher's skeleton has the defect #153 fixed here. Where does the fix go, and does the book print the lines it changes?

Answer: in `skeleton-quotes-form-values.patch`, which goes on after the series and stays out of its list, so the tree the cluster run tests does not change. The book does print some of the lines, so the errata get rows.

- The patch uses `dump`, as the skeleton here does. It also quotes the name in the publisher's `manifests/kustomization.yaml`, a file this repo's skeleton does not have. Unquoted, the name `123` becomes a number in its `commonLabels`.
- The printer PDF was searched for every line with a form value. Page 223 prints the Agent, and pages 225 and 226 the route. No page prints the contents of `catalog-info.yaml` or `kustomization.yaml`.
- Page 223's system message is marked "breaks a step". The printed lines were rendered with a purpose of two lines, and the YAML did not parse. Page 227 tells the reader to make that test and calls a failure a quoting defect.
- The name is marked "breaks a step" because page 216's form accepts `true` and `null`. The model config is a clarification, because page 217's form offers one value that is safe unquoted.
- The route's path, `/agents/` and the name, stays unquoted in the patch and gets no row. It is text whatever the name is.

Decided by: hecaton's run on #158.

What it changes: the Errata section has 70 rows and the draft will have 72. packt-b41697#85 carries the three rows for the draft. The errata patch now also waits for this one to land, because its rows say the repository quotes the values. `tests/test_publisher_patches.py` fails if a printed line the patch changes has no row.

## The publisher's smoke test gets its agent turn in a patch of its own (issue #160)

Date: 2026-12-29

Question: the publisher's smoke test has the two defects #150 fixed here. Does the fix join `smoke-test-reads-the-pod-log.patch`, and does it carry over unchanged?

Answer: it is a separate patch, `smoke-test-drives-an-agent-turn.patch`, which goes on after that one. #149 and #142 are finished in the earlier patch, which also does what #152 asks for.

- It stays out of the series, so the tree the cluster run tests does not change.
- The Tempo search asks for `invoke_agent`, as it does here. The v1.3.0 source of agentgateway writes `gen_ai.operation.name` on its own spans, so a search for any value could pass on the guarded prompts alone.
- The publisher's phase gates sent the turn from inside a fixture. The patch moves it into `drive_agent_turn` in `tests/conftest.py`, as here, so a test can compare the script's request with the gates' own. The request does not change.

Decided by: hecaton's run on #160.

What it changes: the publisher's smoke test takes longer by one agent turn and the wait for its span. Its tests use a stand-in kubectl. No cluster has run it.

## Kyverno stays on v1.19.0 with a documented restart, and the collector gives an agent its own name (issue #161)

Date: 2026-12-29

Question: this repo has the faults the publisher's second cluster run found. Does each get the publisher's fix, or does a later version make a better one possible?

Answer: the publisher's fix in each case, at this repo's versions.

- Kyverno v1.20.0 has the fix for kyverno#17084. Its chart README says it no longer runs `ClusterPolicy`, and denies every create and nearly every update of one. All twelve policies here are that kind, so moving the pin would switch them off. They would have to be rewritten as `ValidatingPolicy` first.
- The fix also went to the 1.19 branch on 2026-12-03 (kyverno#19028). v1.19.3-rc.2 has it and v1.19.2 does not. The pins here leave out pre-releases, so the pin waits for v1.19.3 and `solution/platform/1-foundation/README.md` gives the restart until then.
- The restart names two controllers. The reports controller writes what the background scan finds, which covers eleven of the policies. `block-argocd-drift` sets `background: false`, so only the admission controller reports on it, and v1.19.0 counts those reports the same way.
- kagent v0.10.0's Go runtime sets `service.name` to `KAGENT_NAME` with each hyphen turned into an underscore (`go/adk/cmd/main.go`, line 118), and no setting changes that. The collector turns it back on traces whose `service.namespace` is `kagent`, as in the publisher's patch, so the query on page 239 works as printed. Logs keep the underscore. No query here selects an agent's logs by name.

Decided by: hecaton's run on #161.

What it changes: the skeleton's route states the five fields the API server fills in, the phase 8 audit query ends after the second it is asked in, and the collector has a `transform/agent_name` processor. `tests/network/test_agent_service_route.py` looks for the agent's spans under its own name, behind the shipped processor and the pinned kagent image. The Kyverno fault and its restart were read from the v1.19.0 source and have not been seen on a cluster here.
