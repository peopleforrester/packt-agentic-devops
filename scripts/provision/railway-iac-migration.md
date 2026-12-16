# Railway Config as Code to Infrastructure as Code migration

ABOUTME: The plan for moving the `ai-enhanced devops` Railway project from per-service
ABOUTME: railway.json files to one .railway/railway.ts, with zero changes planned before any apply.

Issue #49 moves this repo's Railway configuration from Config as Code (`railway.json`)
to Infrastructure as Code (`.railway/railway.ts`). Issue #66 adds the third service in the
project to it. Nothing in this plan has been applied yet; `.railway/railway.ts` does not exist.

## Deadline

Railway's documentation, read 2026-12-16 at `docs.railway.com/infrastructure-as-code`, says
`railway.json` and `railway.toml` stop being read on **2027-01-01** and calls that a hard
cutoff. Issue #49 and issue #66 give 2026-12-01, which has passed. Until the cutoff the
existing files keep working, so no service is broken today by the late migration.

## The project and its services

The Railway project `ai-enhanced devops` holds three services, and this repo owns all
three. The third came here from the archived `peopleforrester/ai-enhanced-devops-website`
repo by question 329 on `peopleforrester/railway-management#20`, a coordinator decision
under Michael's standing rules. It stays on railway-management's keep list, so it must
be declared in the file and never deleted.

| Service | How it deploys | Config as Code today | Live state that must survive |
|---|---|---|---|
| `packt-provisioning` | `railway up --service packt-provisioning --no-gitignore` from `scripts/provision/distribution` | `scripts/provision/distribution/railway.json`: Railpack builder, gunicorn start command, `/healthz` healthcheck with a 30 second timeout, restart on failure up to 5 times | Volume `packt-provisioning-volume` at `/data`, the custom domain `packt.ai-enhanced-devops.com`, its variables (`DATABASE_PATH`, `ADMIN_TOKEN`, `RESEND_API_KEY` and the rest) |
| `packt-router` | `fleet/router-image-deploy.sh` (`railway up`) from `scripts/provision/router` | `scripts/provision/router/railway.json`: Dockerfile builder (`Dockerfile`), restart on failure up to 10 times | The wildcard domain `*.packt.ai-enhanced-devops.com` and its certificate. `03-dns-tls-spec.md` forbids deleting and recreating this service, because a re-added domain needs new DNS validation |
| `ai-enhanced-devops-website` (service id `1c031733-2ed8-4197-933e-ae10e7b8448e`) | Source was the archived `peopleforrester/ai-enhanced-devops-website` repo | `/railway.json` at that repo's root. Its contents are not yet recorded here | Nothing serves from it. Its last deploy, on 2026-07-23, failed. It is kept, not deployed |

## Shape of the file

One whole-project `.railway/railway.ts` at the repo root declares all three services. It
exports no `partial`, because this repo owns every service in the project and Railway
forbids mixing a single file with partials in one environment. In a whole-project file a
resource left out is deleted on apply, so the website service, the volume and both domains
must all be declared even though nothing about them changes.

Variables stay where they are: the file uses `preserve()` for each existing value, which is
what `railway config pull` writes by default, so no secret enters Git.

## Order of work

Every step that reads or writes Railway runs as Michael on netcup, where the Railway CLI is
signed in. This repo's runs have no Railway access.

1. Read the live project: `railway config pull --json --project "ai-enhanced devops" --environment production`.
   This changes nothing in Railway and prints preserved variables as references, not values.
2. Read the website service's `/railway.json` from the archived repo. Config as Code
   overrides dashboard values at deploy time, so the live graph alone may not show the
   settings that service deploys with.
3. Write `.railway/railway.ts` from steps 1 and 2 plus the two `railway.json` files in this
   repo, and add the `railway` TypeScript SDK as a pinned dev dependency.
4. Run `railway config plan --detailed-exit-code` against the project. It must exit 0 and
   report no changes. A plan that deletes or recreates any service, the volume or a domain
   stops the migration until the file is corrected. **Nothing is applied before this holds.**
5. Run `railway config migrate cutover` in the linked environment. It clears each service's
   stored config file path and starts no deployment.
6. Delete `scripts/provision/distribution/railway.json` and `scripts/provision/router/railway.json`
   in the same change, only after step 5. Deleting them first causes build errors.
7. Plan again; it must still show zero changes. Only then apply, if anything is left to apply.

## The website service's railway.json

Its source repo is archived and read-only, so its root `/railway.json` cannot be deleted.
Railway's builder still reads a root-level config file when no path is stored, until the
2027-01-01 cutoff. That matters only if the service deploys again, and nothing pushes to an
archived repo. The `.railway/railway.ts` entry copies that file's settings so the two agree
in the meantime.
