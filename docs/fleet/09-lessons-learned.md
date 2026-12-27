# 09 · Lessons learned, fleet run 2026-07-22

A running log, appended as the rollout proceeds. Every entry is something that actually happened
on this run, with the symptom first, because a symptom is what you will recognise next time.

The theme so far: **`terraform validate`, `plan`, and shellcheck all passed on code that was
broken in five different ways.** Every defect below needed real infrastructure and a real request
to surface. That is the entire argument for the canary stage.

---

## Defects that would have reached students

### 1. The router dialled port 0 on every request

**Symptom:** valid certificate, correct SAN, HTTP redirecting properly, and every page a 502.
Router log: `dial tcp 184.34.19.222:0: i/o timeout`.

**Cause:** `reverse_proxy {upstream}` where `{upstream}` is a placeholder does **not** default to
port 80. Caddy dials port 0.

**Fix:** put the port in the map value (`<nlb-host>:80`), not in the `reverse_proxy` line.

**Related:** Caddy also rejects a placeholder upstream that carries a scheme
(`reverse_proxy http://{upstream}` fails to parse). No scheme, explicit port.

### 2. The sweep would have destroyed live clusters

**Symptom:** a dry run against a populated account listed the `eks-cluster-sg-*` groups of five
**running** clusters as orphans to revoke and delete.

**Cause:** the sweep is written for a post-teardown account and identifies orphans structurally
(everything of a given shape inside the lab VPC). Nothing enforced that teardown had happened.
Run at the wrong moment it severs every node's networking and deletes live load balancers.

**Fix:** a hard guard that refuses to sweep an account with live student clusters, overridable
only by an explicit `SWEEP_FORCE=1`. Operator discipline is not a control.

### 3. The sweep silently dropped the last resource in every list

**Symptom:** one NLB present in the lab VPC, sweep reported nothing to delete.

**Cause:** the retry helper ended with `printf '%s' "${out}"`. Command substitution strips the
trailing newline, and a `while read` loop handed a final line without one **sets the variable but
returns non-zero**, so the body never runs for that element:

```
printf 'a\nb\nc'   | while read -r x; ... -> processes 2 of 3
printf 'a\nb\nc\n' | while read -r x; ... -> processes 3 of 3
```

Every list in the sweep is consumed that way, so the last load balancer, target group, volume and
security group were always skipped. With exactly one of something, that is all of them, and the
account reports clean while the resource keeps billing.

**Fix:** `printf '%s\n'`. Worth grepping any script for `printf '%s' "$(...)"` feeding a loop.

### 4. `disk_size` is ignored, so nodes came up at 20 GB

Known and already fixed in `dev-cluster/`, but the **fleet** module still carried it. When the EKS
module manages a launch template, `disk_size` is silently dropped and the node takes the AMI
default of 20 GB. DiskPressure then evicts the platform while terraform reports success.

**Fix:** `block_device_mappings`. Verified live: 50 GB gp3, 110 allocatable pods.

### 5. Node instances were invisible to the orphan sweep

Managed node groups do **not** propagate provider `default_tags` to EC2 instances or their
volumes, because launch-template `tag_specifications` are data inside the template rather than
resources the provider tags. Previously tagged by hand; at 250 that does not happen, and the sweep
filters on `Workshop=packt`.

**Fix:** `launch_template_tags` plus explicit `tag_specifications`. Verified: the node's volume now
carries `Student=student1`.

---

## Test defects, which are worse than they look

A broken test either hides a real failure or invents a fake one. Both cost a debug cycle at the
moment you can least afford it.

### 6. Two different waits sharing one budget

`up_one` polled "is the surface healthy" on a single timer that started before the NLB even
existed. The clock was half spent waiting for AWS to assign the load balancer, leaving too little
for the DNS propagation that only **starts** at that point, so a perfectly healthy cluster recorded
a failure. Separate the wait for assignment from the wait for resolution, and log progress so a
slow cluster is visible rather than failing silently at the boundary.

### 7. `|| echo 000` on top of `%{http_code}`

curl already writes `000` via `%{http_code}` when a request fails, so the fallback appended a
second value and produced the status `000000`. Harmless to the comparison, actively misleading in
the failure message. Let curl own the value; swallow only its exit code.

### 8. Websocket checks must pin HTTP/1.1

`curl` negotiated HTTP/2 via ALPN, where the upgrade handshake is not valid, and the edge answered
404. This read as "the terminal is broken" for a terminal that was working perfectly. Browsers open
websockets over HTTP/1.1; the test must too.

### 9. A test that aborts silently reports nothing, and the gate calls it a failure

The claim test died after its first assertion with no error. The `railway` CLI resolves its project
from the working directory, and the test ran from `fleet/tests`. Under `set -euo pipefail` the
failed call inside a command substitution killed the script mid-run. Any external CLI in a test
needs its exit code contained.

### 10. Grepping a page for a bare number passes for the wrong reason

The pool-size check grepped the whole admin HTML for `5`, which matches the claimed count, a
region, a timestamp, anything. It passed initially by luck and failed later for an unrelated
reason. Parse the specific field. A check that can pass accidentally is not a check.

### 11. `readonly FLEET_DIR` before sourcing the library

The test scripts declared the variable readonly, then `lib.sh` assigned it and the source failed.
Let the library own its own variables.

---

## Assumptions that were wrong

### 12. Concurrency is CPU-bound on the provisioning host, not RAM-bound and not API-bound

The design assumed ~600 MB per terraform build tree and sized parallelism around memory. Measured
at 25-wide: **90 MB average RSS, 2.1 GB total, 40 GiB still free.** That is 6.7x pessimistic, so
memory is not the constraint.

Neither is the AWS API: zero throttling errors across 26 concurrent cluster builds in one account.

The actual constraint is **local CPU**. At 25 concurrent builds on a 16-core host:

```
load average: 29.9        (~1.9x core count)
%Cpu(s): 67.6 us, 20.4 sy, 10.9 id    -> 88% busy
```

Load average alone would have been misleading, since it counts network-blocked processes; the
`%idle` figure is what confirms real saturation. The cost is concentrated in the **bootstrap**
phase (helm, kubectl, and an `aws eks get-token` credential exec on every kubectl call), not in the
~10 minute control-plane wait, which is nearly idle. So load is bursty and gets worse when many
clusters reach the bootstrap phase together, which is exactly what a single-account wave does.

Consequence for sizing: total concurrency across **all** accounts is the number that matters, not
per-account. Oversubscribing does not just slow things down, it risks tripping the fixed timeouts
in the bootstrap chain (`helm --wait --timeout 10m`, `kubectl rollout status --timeout=180s`) and
turning contention into spurious cluster failures. Running five accounts naturally desynchronises
the phases, which helps, but the ceiling is still the host.

### 13. The Docker Hub rate-limit risk is already retired

Listed as a standing trap for fleet scale. In practice every image pulled at provisioning comes
from in-region ECR (`602401143452.dkr.ecr...`), `public.ecr.aws`, or Gitea's own
`docker.gitea.com`. Docker Hub is not in the path. Worth re-checking whenever an image changes,
but it is not a live risk today.

---

## Operational notes

### 14. `railway up` respects `.gitignore`

The rendered `Caddyfile`, `routes.map` and `pool.csv` are all generated and therefore gitignored,
which is exactly what the deploy needs to ship. Without `--no-gitignore` the router deploys with no
routing table and the claim app seeds zero clusters. `.railwayignore` then becomes the only ignore
list.

### 15. Validate generated config at build time

The router's Dockerfile runs `caddy validate`. It caught a malformed config and failed the build
instead of deploying a router that would have taken every student offline at once. Any generated
config should be validated in the build that ships it.

### 16. Namecheap `setHosts` replaces the entire zone

It is not additive. The zone carries live workshop email (Resend DKIM, SPF, DMARC, an SES MX) and
the claim app's own record, so the change was scripted to read the current zone, reconstruct every
record, add only what was missing, and refuse if anything it expected to preserve had gone. Backup
first, diff, then apply: 11 preserved, 2 added, 0 removed.

### 17. Check what already exists before creating it

The `_railway-verify.packt` TXT record Railway asked for was already present with the exact same
token, from an earlier attempt. Reading the zone first turned a "create three records" job into
"add two".

---

## 18. Most fleet infrastructure is not tagged by whatever created it

Audit of one account holding 50 clusters: **451 resources carried no `Workshop` tag.**

| Resource | Tagged by | Was it tagged? |
|---|---|---|
| EKS clusters, VPC, subnets, NAT, IAM roles | terraform `default_tags` | yes |
| EC2 instances, root volumes | launch template `tag_specifications` | yes (after an earlier fix) |
| Load balancers, target groups | LB controller annotation | yes |
| **PVC volumes** | EBS CSI driver | **no** (100) |
| **Network interfaces** | VPC CNI | **no** (201) |
| **`eks-cluster-sg-*` groups** | EKS itself | **no** (100) |
| **Control-plane log groups** | EKS itself | **no** (50) |

Terraform `default_tags` only reach what terraform creates. Everything provisioned by a Kubernetes
controller or by EKS itself is outside that, and each one needs its own mechanism. There is no
single switch.

This matters because the orphan sweep selects on `Workshop=packt`. Untagged infrastructure is
infrastructure the sweep cannot see, and what it cannot see bills after the workshop ends. Scaled to
the full fleet that is roughly 2,250 resources, including 500 EBS volumes.

`scripts/provision/fleet/tag-audit.sh <account|all> [--fix]` audits every taggable type and repairs
what is missing. It refuses to touch anything not provably ours: an EKS name matching
`^student[0-9]+$`, membership of the lab VPC, a `kubernetes.io/cluster/student<N>` tag, or the
fleet's IAM naming scheme. Anything else is reported and left alone, because these accounts are
shared with a co-tenant project.

**Run `tag-audit.sh all --fix` after every provisioning run, before teardown.** The source-level
fixes (StorageClass `tagSpecification_*`, CNI `ADDITIONAL_ENI_TAGS`) reduce what it has to repair
but cannot cover resources EKS creates for itself, notably the log groups, which exist precisely
because `create_cloudwatch_log_group = false` keeps a reused cluster name from colliding.

---

## Measured timings (run 1, 2026-07-22)

The numbers to plan the event morning against. All at `MAX_PARALLEL=8` per account across five
accounts, so 40 concurrent builds, on a 16-core / 62 GB host.

| Stage | Built | Wall clock | Notes |
|---|---|---|---|
| Lab VPCs, 5 accounts | 5 VPCs | **2.5 min** | run concurrently, one apply per account |
| S1: 1 per account | 5 | ~25 min | dominated by the ~10 min control-plane create |
| S2: accen-dev to 50 | 49 | ~50 min | 25-wide, single account |
| S3: all accounts to 50 | 200 | **2h 23m** | 40-wide; accen-dev already held 50 |
| Instructor cluster | 1 | **20 min** | single cluster, no contention |
| Router deploy | n/a | ~1.5 min | rebuild + redeploy of the routing table |
| Pool ingest + deploy | 250 rows | ~2.5 min | |
| Full S3 gate (L0–L5) | 250 | ~9 min | health 30-wide, TLS 30-wide |

**A from-cold 250 build is therefore roughly 2h45m at 40-wide**, plus about 15 minutes for routes,
pool and the gate. The per-cluster floor is ~22 minutes (≈13 min terraform, ≈6 min bootstrap, plus
the load-balancer wait), and that floor is irreducible; only concurrency moves the total.

### The converge pass is not optional at scale

4 of 5 accounts needed one, covering **27 of 250 clusters (11%)**, every one of them a fully built
cluster whose fresh NLB hostname had not become resolvable inside the health window. All 27 passed
on the retry. Final result: **250 ok, 0 failed.**

Without the converge pass this run would have reported 27 failures and looked like an 89% success
rate, and the natural response, re-running the whole stage, would have been both slow and wrong.

## Tag coverage after the run

`tag-audit.sh` brought one account from 451 untagged resources to 0 (903 tagged). Run
`tag-audit.sh all --fix` after **every** provisioning run and before teardown, because a resource
the sweep cannot see is a resource that bills after the event.

---

## Prompt walkthrough on a clean-room cluster (2026-07-23)

Stood up an isolated cluster, seeded its Gitea with current `main`, installed ArgoCD, and ran
the Module 1 prompts (P01–P03) as a student would. The filming build (`adwc-dev`) had masked
what follows because its foundation Applications were **suspended and hand-patched**; this was
the first from-scratch foundation sync with no intervention, and it does not cleanly converge.

### Timings

| Step | Wall clock |
|---|---|
| ArgoCD install (the opening "bootstrap exception") | **56 s** to all pods Ready |
| P01 (read manifests, explain) | read-only, no cluster wait |
| P02 (apply root-app, watch foundation) | **~7 min to 15 of 21 Healthy, then STALLS** |
| P03 fault | presents immediately and correctly |

The run-of-show budgets P02 at 20 min and claims "green in well under the 12 min gate." On a
clean cluster it does **not** reach green: three apps stay unhealthy indefinitely, two of them
for real reasons.

### P03 fault: works perfectly

Grafana pod: `ImagePullBackOff`, message `docker.io/grafana/grafana:13.0.2-hotfix: not found`.
The tag is named in the error, discoverable from the ArgoCD UI alone. The fixture is correct.
Sub-note: Grafana pulls from **docker.io** (Docker Hub), the one student-facing image that
does. Small and pulled once, but it is the lone Docker Hub dependency in the student path.

### Bug 1: the LB controller placeholder is never substituted

`platform/1-foundation/aws-load-balancer-controller/application.yaml` ships
`clusterName: REPLACE_WITH_CLUSTER_NAME`. Nothing substitutes it: a repo-wide grep finds the
string only in the file that declares it. The manifest comment says "template vpcId at
provisioning the same way clusterName is templated," but **nothing templates clusterName**.

When ArgoCD syncs this, the controller starts with a literal placeholder cluster name and no
vpcId, falls back to IMDS for the VPC, times out (`failed to fetch VPC ID from instance
metadata: context deadline exceeded`), and crash-loops. The provisioning-time `helm install` in
`vtt/apply.sh` works because it passes `--set clusterName --set vpcId --set region`, so the two
coexist: the working provisioning pods keep the VTT up while ArgoCD's revision crashes and the
Application sits Degraded forever.

Fix: substitute the real cluster name (and vpcId) into the Gitea-seeded manifest at
provisioning, per cluster. The seed step is the right place, since each cluster's name and VPC
differ.

### Bug 2: the OpenBao seed job runs as root under runAsNonRoot

`openbao-seed-demo` is `CreateContainerConfigError`: "container has runAsNonRoot and image will
run as root". Same class as the vLLM and llm-guard fixes earlier in the project: an image with a
root or non-numeric USER under a `runAsNonRoot` security context needs an explicit numeric
`runAsUser`. Blocks `openbao-config` from Healthy.

### cert-manager-issuers: likely expected

`letsencrypt-staging` ClusterIssuer stays `Ready=False` (ACME cannot validate on a throwaway
cluster with no public issuer path); `selfsigned` is Ready. Probably by design, but it shows as
Degraded in the UI and should either be removed from the foundation set or documented as
expected, so it does not read as a failure during P02.

### The meta-lesson

A build validated with suspended, hand-patched Applications does not prove the student's
from-scratch GitOps path. The only faithful test is a clean cluster syncing from an untouched
repo, exactly what a student does. Every run before the event should include one.

---

## Module 1 fully validated on a clean cluster (2026-07-23)

After fixing the bugs below, the foundation converges from scratch to **19 of 21 Applications
Healthy**, the two exceptions being the intentional P03 fault and the separately-broken
Backstage image. P03 then heals in **103 seconds** (student corrects the Grafana tag and commits,
ArgoCD self-heals). Every fix is in code and covered by a contract test; none is a hand-patch.

### The unsubstituted-placeholder class

Three manifests shipped `REPLACE_WITH_*` placeholders that **nothing substituted**. Each left an
Application permanently Degraded on a student's from-scratch sync, and each was masked on the
filming build because those Applications were suspended and hand-patched.

| Placeholder | Manifest | Consequence | Fix |
|---|---|---|---|
| `REPLACE_WITH_CLUSTER_NAME` (+ added `REPLACE_WITH_VPC_ID`) | aws-load-balancer-controller | controller crash-loops on an IMDS VPC-id timeout | seed job substitutes both from `platform-cluster-facts` |
| `REPLACE_WITH_EMAIL` | cert-manager-issuers | ACME registration fails `invalidContact` | static workshop email (no per-cluster value) |

The lesson: a `REPLACE_WITH_*` token is a landmine unless something is proven to replace it. A
repo-wide grep for `REPLACE_WITH` should return only tokens a provisioning step is known to
substitute, and a contract test should assert exactly that.

### The runAsNonRoot-without-runAsUser class (D18, again)

Three more jobs repeated the D18 defect: `runAsNonRoot: true` with no numeric `runAsUser`, on an
image whose USER is non-numeric, which kubelet rejects with `CreateContainerConfigError`.

| Job | Image user | Fix |
|---|---|---|
| openbao-config seed | uid 100 (openbao) | `runAsUser: 100`, `runAsGroup: 1000` |
| gitea-config seed | uid 100 (curl_user), gid 101 | `runAsUser: 100`, `runAsGroup: 101` (verified by running `id` in the image) |

D18 fixed this for vLLM and llm-guard but the two foundation seed jobs were never swept for the
same pattern. Any pod with `runAsNonRoot` and no `runAsUser` is suspect; verify the image's uid
rather than guessing.

### Credential drift, the exact failure the code already warned about

The gitea-config seed job hardcoded `ADMIN_PASS: workshop-dev-only` while the chart's real
password is `Workshop-Dev-Only1!`, so every API call 401'd. The **platform** seed job carries a
comment describing this precise drift and reads its creds from the `gitea-seed-creds` Secret
instead, but the gitea-config job was never given the same treatment. Both now read from that one
Secret, so they cannot disagree. When one instance of a class is fixed with "read from the single
source," grep for every other instance of the class.

### Still open: the Backstage custom image is broken

`backstage` stays Degraded for a reason no manifest fixes: the custom image
`ghcr.io/peopleforrester/backstage:2026-07-23` crashes with
`Error: Cannot find module '/app/packages/backend'`. The image build (the Backstage image tooling, not vendored here; see scripts/provision/README.md) (`
build-and-push.sh`) produced an image with no backend package, so the pod cannot start. The
PostgreSQL secret fix above was necessary but not sufficient. Backstage is the Module 1 finale
(B04, a presenter action, cuttable in the run-of-show), so this does not block P01–P03, but the
"Backstage in the browser" beat fails until the image is rebuilt correctly. Tracked as a
follow-up; it needs the image rebuilt and pushed, not a manifest change.

### ArgoCD cache when hot-patching (rehearsal only, not a workshop issue)

Hot-patching an already-synced Application meant fighting the repo-server manifest cache: a
`refresh=hard` annotation was not always enough, and a `rollout restart` of the repo-server was
sometimes needed before ArgoCD re-read the pushed revision. This is an artifact of iterating on a
live cluster; a from-cold build seeds the fixed manifests once and never hits it.

---

## Run 2: the provisioning system validated end to end from cold (2026-07-23)

Two tracks in parallel after the web-terminal image was rebuilt from `main` (so the baked repo
carries every fix rather than relying on the seed job's best-effort pull).

### Track A: cold provision proves the substitution runs itself

Provisioned `student1` cold through `fleet.sh` with zero manual steps. The seed job substituted
the LB controller manifest **by itself**: the manifest in the cluster's own Gitea read
`clusterName: student1`, `vpcId: vpc-043c280bb3a9e9aff`, no placeholders, and the seed log said
`LB controller pinned to cluster=student1 vpc=vpc-043c280bb3a9e9aff`. Every Module 1 fix
(openbao/gitea-config runAsUser, gitea-config secretKeyRef, cert email, P03 fault) was present in
that Gitea automatically.

Then ArgoCD installed in **41 s** and the foundation converged from cold to **19 of 21 Healthy in
6m46s** with no intervention: no manual sed, no job deletes, no cache busting. The two not-green
are the intentional P03 fault and the known broken Backstage image. This is the joined proof the
walkthrough could not give on its own: the fixes and the automatic substitution work together
through the real provisioning path.

### Track B: the AI plane comes up and vLLM serves

Applied the AI-plane App-of-Apps (P05) on the rehearsal cluster. **16 of 17 Applications Healthy**
in ~7 minutes (agentgateway, kagent, kgateway, kserve, llm-guard, llm-d, mcp-server, demo-agent,
ai-policies, the CRD sets). vLLM's InferenceService reads `Ready=False`, but only because
`IngressReady=False`; `PredictorReady=True` and the model serves. A real in-cluster completion
against `qwen3-1.7b` returned an answer with token metadata confirming local inference (and Qwen3's
`<think>` block, matching the filming note). The workshop's demo agent calls this in-cluster
endpoint, so the external ingress condition does not gate it, but it should be documented as
expected so vLLM reading not-Ready in the ArgoCD UI does not look like a failure.

### Timings recorded

| Step | Cold, measured |
|---|---|
| Single cluster provision (terraform + bootstrap) | ~18 min |
| ArgoCD install | 41–56 s |
| Foundation converge from cold | **6m46s** to 19/21 |
| AI plane converge | ~7 min to 16/17, vLLM model load a few min more |

### Still open after run 2

- **Backstage custom image** crashes `Cannot find module '/app/packages/backend'`; needs the image
  rebuilt, not a manifest change. Affects the B04 finale on every cluster.
- **vLLM IngressReady=False** is expected (workshop uses the in-cluster endpoint) but should be
  documented so it does not read as a failure.

---

## Backstage: two bugs, neither a broken image build (2026-07-23)

Backstage stayed Degraded through a chain of misdiagnosis worth recording, because the surface
error pointed away from the real cause every time.

1. **Doubled registry host.** The Application set `registry: ghcr.io` and
   `repository: ghcr.io/peopleforrester/backstage`. The chart builds the ref as
   `registry/repository`, so it read `ghcr.io/ghcr.io/peopleforrester/backstage`. Fixed the
   repository to `peopleforrester/backstage`. A contract test now rejects any repository that
   repeats a registry host. (Both paths happened to resolve to the same digest, so this was not
   the crash cause, but it was a real bug.)

2. **`/app` was mode 0700 root, the container runs as non-root `node`.** The real crash. The
   image's `WORKDIR /app` came out `drwx------ root root`, and with `USER node` the process could
   not traverse `/app`, so `node packages/backend` failed with
   `Cannot find module '/app/packages/backend'`. Everything *under* `/app` was already 0755, so
   only the top directory was at fault. The error names the module, which sends you hunting for a
   missing bundle; the bundle was present and correct all along.

Fix, deterministic and no local Docker (this host has none): the Dockerfile now
`chmod 0755 /app` before dropping to `node`, and for the already-built image a crane-appended
layer sets `/app` to 0755, published as tag `2026-07-23-2` which the manifest points at. Backstage
then serves HTTP 200 with its catalog UI. On a cold cluster the bundled PostgreSQL comes up clean
from the fixed manifest; the stuck postgres-0 seen here was a hot-patch artifact (a StatefulSet pod
predating the existingSecret fix).

Lesson: `Cannot find module <dir>` for a directory that demonstrably contains the module is almost
always a permission or ownership problem on the path, not a missing file. Check who the container
runs as against who owns the tree before assuming the build is broken.

## Final validated state (rehearsal, 2026-07-23)

Foundation + AI plane: **36 Applications Healthy**, plus `kube-prometheus-stack` Degraded (the
intentional P03 fault, which a fresh cluster carries until the student fixes it) and `vllm`
Progressing (the cosmetic IngressReady). Every fix is in code on `main` and covered by a contract
test. Run 2 proved the same set converges from a cold provision with zero manual steps.

---

## GO-LIVE BLOCKER: the web terminals have no authentication (found live, 2026-07-23)

**Symptom:** during the live workshop a student reached the instructor's admin cluster through its
terminal URL. It showed up as "someone hopped into my session." The student had a full shell on a
cluster that was not theirs and could have destroyed it.

**Cause:** every VTT web terminal is served at a predictable, unauthenticated public URL:
`studentN.packt.ai-enhanced-devops.com` (sequential, so trivially enumerable), plus `admin1` and
`admin2`. The path is Railway edge -> Caddy router (`packt-router`) -> cluster NLB -> nginx -> ttyd,
and nothing on it checks who the caller is. Anyone who opens a URL gets an interactive shell that
runs with `allowPrivilegeEscalation: true` and working `sudo`, has kubectl as cluster-admin on that
cluster, and carries the cluster's EKS Pod Identity AWS reach. So a student can open another
student's terminal, or the admin terminal, and wreck it.

**Why the obvious fix fails:** IP allow-listing at the NLB (`loadBalancerSourceRanges`) blocks the
Caddy router itself, because the only source IP the NLB ever sees is the router's, not the browser's
(admin1 went to 502 for everyone the moment the range was applied; reverted immediately). The same
is true at nginx. The browser's real IP is visible ONLY at the Caddy router via `X-Forwarded-For`.

**This blocks the next run.** Do not go live again until a terminal requires authentication.
Directions, pick one before shipping:

1. **Non-enumerable per-terminal URL.** The claim portal issues `https://<random-token>.packt...`
   (or a `/t/<token>` path); the router/nginx serves only that token. Removes URL guessing and binds
   a URL to one claimant.
2. **Per-terminal secret / basic auth**, issued at claim time. `console-conf` is a patchable
   ConfigMap, so basic auth can live at the terminal, isolated per cluster, not spoofable,
   network-independent. Most robust; recommended default.
3. **Router-level auth**: a session cookie/token, or an `X-Forwarded-For` IP binding pinned to
   Railway's edge (spoofable if the edge is not pinned).

**Minimum bar:** a terminal must not be reachable by an unauthenticated, guessable URL.

### Addendum, verified 2026-07-25: the NLB is directly reachable, which eliminates two of the three options

The path recorded above (Railway edge -> Caddy router -> cluster NLB -> nginx -> ttyd) is the path a
learner takes. It is not the only path. Verified against a live cluster:

```
# by NLB hostname, no router involved
curl http://<cluster-nlb>.elb.<region>.amazonaws.com/          -> 200

# by the NLB's bare IP, with no hostname sent at all
curl http://<nlb-ip>/terminal/                                 -> 200
curl http://<nlb-ip>/terminal/token                            -> {"token": ""}
```

Three facts follow. nginx does no server-name matching, so the load balancer's IP alone is a complete
address for the shell. `{"token": ""}` is ttyd reporting it was started with no credential. And the NLB
hostnames are committed to `scripts/provision/router/routes.static` in this repository, which is
public, so the hostname is not a secret either.

The general principle, worth carrying forward past this workshop: **a secret URL is only a credential
if the secret is required to reach the service.** Here it is not. Automated scanners find open ports by
address and port, never by guessing names, so an unguessable hostname in front of an internet-facing
load balancer protects against a person in the room typing a number and against nothing else.

**Consequences for the three options above:**

| Option | Verdict |
|---|---|
| 1. Non-enumerable per-terminal URL | **Does not meet the minimum bar.** A random hostname is not required to reach the service. Automated scanners find open ports by IP, not by name, so an unguessable URL protects only against a person in the room typing a number |
| 2. Per-terminal secret at the terminal, via the `console-conf` ConfigMap | **Holds.** It is the only one of the three that is enforced at the thing being protected, so it survives both the direct hostname dial and the bare-IP dial. The original recommendation was right |
| 3. Router-level auth | **Does not meet the minimum bar.** Bypassed by both commands above |

**A fourth option, stronger than all three:** make the `web-terminal` Service internal, so there is no
public address to reach, and serve the terminal from outside the cluster with a per-learner identity.
That deletes the problem rather than guarding it. Full treatment in
`~/repos/lab_system/architecture/design-explained.md` Parts 4 and 8.

**Correction to "why the obvious fix fails":** the analysis above is right that
`loadBalancerSourceRanges` cannot allow-list *students*, because the NLB only ever sees the router's
IP. It does work as an **emergency lockdown**, where the allow-list is your own address and reaching
the terminal through the router is not required. That is a valid way to take `admin1` and `admin2` out
of reach today without destroying them.

---

## Phase-2/3 defects surfaced by students (validated 2026-07-23)

Four student-reported test failures, each tested on admin1 (the full-solution cluster, all four
Applications Synced + Healthy) and validated or refuted.

### CONFIRMED: Tempo 2.10.x query returns empty (test_trace_reaches_tempo)

**Symptom:** Phase 2 `test_trace_reaches_tempo` fails; a trace written to Tempo is not found on query.
**Root cause:** upstream `grafana/tempo#6436` (open) - in standalone (single-binary) mode, queries
return empty for blocks flushed out of the ingester. The demo Tempo flushes quickly, so even the
test's near-immediate query hits a flushed block. Reproduced directly on admin1: POST the probe span
straight to `tempo.observability.svc:4318` returns 200, then `/api/search` returns `{"traces":[]}`.
**Fix (applied):** re-pin Tempo from app 2.10.7 / chart 2.2.3 to **app 2.9.0 / chart 1.25.0** in
`components.yaml`, `versions.lock.md`, and `solution/platform/1-foundation/tempo/application.yaml`.
2.9.0 predates the 2.10.0 regression. Verified empirically that the downgrade makes the test pass.
Justified regression: the bug is open in 2.10.x, there is no 2.11 patch, and 3.0 removes ingesters
(wrong shape for the single-binary chart). Do not upgrade back into 2.10.x until #6436 is fixed.

### CONFIRMED: OTel collector has no Service in daemonset mode (test ingest path)

**Symptom:** the same Phase 2 test's ingest step targets `opentelemetry-collector.observability.svc:4318`.
**Root cause:** the solution deploys the collector as `mode: daemonset`
(`solution/platform/1-foundation/opentelemetry-collector/application.yaml`). In daemonset mode the
opentelemetry-collector chart creates the `opentelemetry-collector-agent` DaemonSet but NO ClusterIP
Service, so `opentelemetry-collector.observability.svc` does not resolve. Confirmed on admin1
(collector app Synced + Healthy, DaemonSet 1/1 Running, zero collector Services). A student who
generated the collector as `mode: deployment` gets a Service and passes, which is why the reference
path fails but some student builds do not.
**Fix (direction, not yet applied - verify chart values first):** either switch the collector to
`mode: deployment`, or keep the DaemonSet and add a ClusterIP Service exposing 4317/4318 selecting the
agent pods and named so `opentelemetry-collector.observability.svc` resolves (or update the test/spec
to the actual ingest path). Verify the exact opentelemetry-collector chart `service`/`mode` values
against the pinned chart version before committing.

### REFUTED on the baseline: Backstage /app/examples/ and NotAllowedError

Two Phase 3 reports (catalog returns 0 entities with `ls: /app/examples/ No such file`, and
`NotAllowedError` fetching `catalog-info.yaml` from Gitea despite `backend.reading.allow`). Neither
reproduces on the solution baseline: admin1's Backstage (Synced + Healthy, image's baked app-config,
no override) returns `401 AuthenticationError` on `/api/catalog/entities` and logs NO `NotAllowedError`
and NO `/app/examples/` error. The symptoms come from the student's OWN generated app-config (they
wired `catalog.locations -> /app/examples/` and a Gitea URL allowlist that does not match the location
host). Guidance/spec item, not a solution manifest defect.
**Separate observation to verify:** the solution catalog is auth-gated (401 without credentials), so
`test_backstage_catalog_returns_entities` doing an unauthenticated in-cluster curl may itself need
auth or an allowed unauthenticated read. Worth a dedicated check; distinct from the student reports.

## A Gateway named after its own controller cannot ever come up (2026-09-17)

Found while verifying the version migration on a cold cluster. The AI plane's plain Gateway was
named `agentgateway` in namespace `agentgateway`. So is the agentgateway chart's Helm release, and
so is the controller Deployment that release creates.

The controller materialises every Gateway into a Deployment named after the Gateway, in the
Gateway's namespace. With both called `agentgateway`, the controller aimed its proxy Deployment at
its own controller Deployment. `spec.selector` is immutable, so the apply failed, and kept failing:

```
Deployment.apps "agentgateway" is invalid: spec.selector: Invalid value:
{"matchLabels":{"app.kubernetes.io/instance":"agentgateway", ...,
"gateway.networking.k8s.io/gateway-name":"agentgateway"}}: field is immutable
```

The collision also corrupted the controller's own Service. The chart ships it as `ClusterIP` on
9978/9093/9092; the deployer adopted it, added a `listener-8080` port and flipped it to
`LoadBalancer`, so the xDS control plane started acquiring a load balancer of its own.

**What made this expensive to find.** Every symptom pointed somewhere other than the name:

- Argo CD reported the sync **succeeded**: `successfully synced (all tasks run)`. Every object had
  applied. Only the Gateway's own `Programmed` status condition carried the reason.
- The Application showed `Degraded` with four `OutOfSync` resources and no invalid manifest.
- Every manifest validated against the CRDs, and the whole component had passed a 27-assertion
  schema suite.
- The mTLS Gateway beside it was healthy the entire time, purely because `agentgateway-mtls`
  does not collide. A healthy sibling on the same controller reads as "the controller is fine,
  so this must be the migration".

It was found by provisioning a cluster and reading `.status.conditions` on the Gateway. Nothing
short of that would have found it: the component had only ever been CRD-validated, never deployed.

**Fix.** Rename to `agentgateway-proxy`, and follow it through the two route `parentRefs`, the audit
policy `targetRef`, the demo agent `baseUrl`, the remote MCP server URL, the Backstage golden-path
HTTPRoute template, the smoke test, and the phase 5 test.

**Guard.** `tests/test_agentgateway_manifests.py::test_no_gateway_collides_with_a_helm_release_in_its_namespace`
pairs every Gateway in the repo against the Helm releases the repo installs into that namespace.
Verified by reintroducing the old name: it fails and names both files.

**The general rule.** Any controller that materialises a custom resource into a workload named after
that resource can collide with a Helm release in the same namespace. Do not name a Gateway, or any
other deployer-backed resource, after the chart that installs its controller.

## The AI plane had never actually worked end to end (2026-09-17)

Found by provisioning a cluster, converging the whole platform from Git, and then running the
phase suite against it. Every defect below passed manifest validation, passed a 129-assertion
cluster-free suite, and reported Synced and Healthy in ArgoCD.

The headline is the last one. **ArgoCD reported 39 of 39 Applications Synced and Healthy while the
MCP server's init container had failed 1,584 times over six hours and the demo agent could load no
tools at all.**

### KServe waited forever on an Istio ingress this platform does not run

The InferenceService sat at `Ready=False` with `Predictor ingress not created` while its predictor
pod ran 1/1 and served completions. KServe's ingress defaults assume Istio and Knative:
`ingressClassName: istio`, `knative-serving/knative-local-gateway`. This platform runs neither, by
decision, so the reconciler could never succeed.

Nothing needs that ingress here. `kserve.controller.gateway.disableIngressCreation: true`.

### Agent tracing was off, and the annotation that was supposed to enable it could not work

Tempo held no `gen_ai` spans. The agent pod carried `OTEL_TRACING_ENABLED=false` and
`OTEL_LOGGING_ENABLED=false`, the kagent chart defaults. Nothing in the repo ever set them.

What the repo relied on instead was `instrumentation.opentelemetry.io/inject-python` on the Agent
CR, which cannot work here on three separate counts:

1. The agent runs `ghcr.io/kagent-dev/kagent/golang-adk`, a **Go** binary. Python instrumentation
   does not attach to it.
2. The kagent controller copies the Agent CR's annotations onto the metadata of the Deployment it
   generates but not onto its pod template. The pod template carries only `kagent.dev/config-hash`,
   and the OTel Operator reads annotations from the pod or its namespace, so it never sees this one.
3. No `Instrumentation` resource exists in the cluster for the operator to act on in any case.

A Kyverno policy requires that annotation, so the platform was certifying a control that does
nothing. The annotation stays to satisfy the policy; kagent's native OTLP export is what produces
the traces.

### The MCP server never started, and would not have served tools if it had

An A2A call to the agent returned:

```
failed to extract tools from the tool set "mcp_tool_set": failed to list MCP tools:
failed to init MCP session: calling "initialize": rejected by transport: Internal Server Error
```

which reads as a gateway or protocol fault. agentgateway was right; its upstream was refusing
connections. Two defects, stacked:

1. **Both images in the pod run as root**, and the manifest set `runAsNonRoot` with no numeric
   `runAsUser`, so the kubelet refused the container before it started. This is defect class 2 in
   CLAUDE.md, hit again. The uid has to go on the **pod**, not only the container: KMCP injects a
   `copy-binary` init container that writes its adapter into an emptyDir, and without `fsGroup` a
   uid-1000 process cannot write there.
2. **The stdio command was empty**, so MCP returned `fail to create relay: failed to run command
   '""'`. A comment in the manifest asserted that KMCP falls through to the image entrypoint and no
   `cmd`/`args` were needed. It does not. The correct value was read out of the image rather than
   guessed: WORKDIR `/app`, `package.json` declares `start: node dist/index.js`.

### A dashboard that cannot go red is not a dashboard

ArgoCD reports Healthy for any resource it cannot assess. That is a sensible default and a bad one
to leave in place for a platform whose core components are custom resources. `MCPServer` and
`Agent` now have health checks keyed off the `Ready` condition their controllers already publish.
The MCP server's `Ready` was `False` for the entire six hours.

`tests/test_argocd_health_checks.py` asserts every kind the repo ships is either covered or
explicitly exempt. Writing it immediately surfaced five kinds nobody had considered.

### A trace test that could never have passed

Phase 5 asserted `{ name =~ "gen_ai.*" }` against Tempo. No cluster, however well instrumented,
would satisfy that. The OpenTelemetry GenAI conventions name a span for its **operation and
target** and put `gen_ai.*` in the **attributes**. A real agent turn on this platform produces:

```
span names:  invocation, invoke_agent platform_helper, generate_content qwen3-1.7b,
             execute_tool echo, POST /
attributes:  gen_ai.operation.name, gen_ai.agent.name, gen_ai.tool.name,
             gen_ai.request.model, gen_ai.usage.input_tokens, gen_ai.usage.output_tokens, ...
```

Not one span name starts with `gen_ai`. The test was asserting its own idea of the conventions
rather than the platform's behaviour.

### What the golden path looks like when it works

After the fixes, one A2A call to `platform-helper` reasons on in-cluster vLLM, discovers the `echo`
tool through agentgateway's MCP route, calls it, receives `Echo: HELLO-PLATFORM`, and emits a trace
carrying all four spans above with fourteen `gen_ai.*` attributes. That is the first time this repo
has done it.

### The general lesson

Every one of these was invisible to schema validation and to a large cluster-free suite, and
several were actively masked by green status. A manifest test proves a manifest is well formed. It
proves nothing about whether the thing runs. The only test that found any of this was provisioning
a cluster and asking the agent to do its job.
