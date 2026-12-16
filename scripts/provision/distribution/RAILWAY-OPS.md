# Railway operations for the Packt workshop

ABOUTME: Which Railway service is which, and the CLI gotchas, so a live-event fix
ABOUTME: lands on the right service instead of a stale sibling. Written after 2026-07-23.

Read this before running any `railway` command against this project. Getting the
service wrong or trusting a CLI exit code cost a live-workshop hour on 2026-07-23.

## The three services in the `ai-enhanced devops` project

| Service | Serves | Role | Deploy with |
|---|---|---|---|
| **packt-provisioning** | `https://packt.ai-enhanced-devops.com/` | LIVE claim/provisioning app (email to cluster). Owns the persistent volume `packt-provisioning-volume`, `DATABASE_PATH=/data/pool.db`. | `railway up --service packt-provisioning --no-gitignore` |
| **packt-router** | `*.packt.ai-enhanced-devops.com` (`studentN`, instructor clusters) | Caddy router, hostname to NLB table | routine route change: `fleet/routes-reload.sh` (live reload, no redeploy). Image change: `fleet/router-image-deploy.sh` (`railway up`) |
| **ai-enhanced-devops-website** | nothing live | STALE/failed sibling, owned by this repo since railway-management#20 question 329 and kept on its keep list. Do NOT deploy the claim app here. | do not use |

The tell that you are on the wrong service: `railway ssh -s <svc> -- echo ok`
returns the Railway meta-gateway JSON (account + actions) instead of `ok`.
`packt-provisioning` gives a real container shell; the stale sibling does not.

## CLI gotchas (all verified 2026-07-23)

1. **`railway variables` truncates values in the table view.** To read a full
   `ADMIN_TOKEN`, `RESEND_API_KEY`, etc., use `railway variables --service <svc> --kv`
   or `--json`. A truncated token 403s against `/admin`.

2. **`railway ssh` exec: feed the script over STDIN.**
   `railway ssh -s packt-provisioning -- python3 < script.py`. Inline
   `python3 -c "..."` fails: `railway ssh -- args` re-parses through a remote
   shell, so parens and pipes in the code raise `syntax error near unexpected token`.

3. **`Failed to stream build logs: Failed to retrieve build log` is transient.**
   It is a CLI log-streaming failure, not a deploy failure. The build usually
   succeeds server-side. Verify by hitting the URLs or `railway status`, never by
   the `railway up` exit code. A failed deploy leaves the previous deploy serving
   (zero-downtime), so a redeploy cannot break what already runs.

## Router routes change via live reload, not redeploy

Route changes used to require `railway up`, which rebuilds the Docker image and restarts the
container for what is only a data change (a hostname-to-NLB row). That is slow and disruptive.
It no longer does.

The router runs Caddy from `/config/Caddyfile` on a Railway volume (`packt-router-volume`), with
Caddy's admin API enabled (localhost, in the Caddyfile global block). Changing routes is then:

```bash
scripts/provision/fleet/routes-reload.sh [--allow-empty]
```

which renders the Caddyfile from the live fleet plus `routes.static`, writes it onto the volume
over `railway ssh`, and runs `caddy reload`. Caddy hot-swaps the config through the admin API in
seconds with zero downtime, and no image build. If the rendered config is invalid Caddy keeps the
old one serving, so a broken table cannot take the router down.

- **Use `routes-reload.sh` for every routine route change** (scale up/down, an instructor cluster
  coming or going). No redeploy. It renders via `routes.sh` (render only), writes the table to the
  volume, and reloads.
- **Use `router-image-deploy.sh` only when the image changes** — the Dockerfile, `entrypoint.sh`,
  or the `srv/` 404 assets. That is the one case that needs a new image, and it bakes an empty seed
  (all 404), never live routes.
- An image deploy does not reset routes: the volume persists, `entrypoint.sh` seeds it only when it
  is empty, so the new container keeps reading the volume's table. Routing (data) and the image
  (code) are fully separate.

Verified 2026-07-27: a test route pushed via `routes-reload.sh`'s path (`railway ssh` write plus
`caddy reload`) went live and was then removed, both without a `railway up`.

## The claim pool (packt-provisioning `/data/pool.db`)

The app seeds on EVERY startup but only INSERTs new names (UNIQUE on `name`,
per-row IntegrityError skipped). It never removes or updates rows.

- **Editing `pool.csv` and restarting does NOT shrink the pool.** A stale 250-row
  pool stays 250. To prune, edit the DB directly via `railway ssh` (below) or
  point `DATABASE_PATH` at a fresh path and redeploy with a corrected `pool.csv`.
- **The pool must hold the real banded cluster names**, not sequential `student1-N`.
  Fleet clusters are named in 5 bands (student1-20, 51-70, 101-120, 151-170,
  201-220). A sequential pool hands out names that were never built; the app
  assigns lowest-id-first, so students past the first band get dead URLs.
- Regenerate from the live fleet with `scripts/provision/gen-pool.sh`, or from the
  routed hosts in `scripts/provision/router/routes.map`. Include only clusters
  whose `studentN.packt.ai-enhanced-devops.com` returns HTTP 200.

### Prune / repair in place (surgical, reversible)

Reserve dead unclaimed rows so the claim query skips them, and release students
stuck on dead clusters so re-entering their email reassigns a live one:

```python
# railway ssh -s packt-provisioning -- python3 < fix.py
import sqlite3
live = {...}  # set of live, routed, HTTP-200 cluster names
c = sqlite3.connect('/data/pool.db'); c.isolation_level = None
ph = ','.join('?' * len(live)); lv = list(live)
# 1. release students on dead clusters (they re-claim a live one on re-entry)
c.execute("UPDATE clusters SET claimed_by=NULL, claimed_at=NULL, email_sent=0 "
          "WHERE claimed_by IS NOT NULL AND claimed_by!='__reserved__' "
          f"AND name NOT IN ({ph})", lv)
# 2. reserve every dead unclaimed row so it is never handed out
c.execute(f"UPDATE clusters SET claimed_by='__reserved__' "
          f"WHERE claimed_by IS NULL AND name NOT IN ({ph})", lv)
```

Never touch a row whose cluster is live and claimed. Verify after: every
`claimed_by IS NULL` row is a live cluster, and the next-assignable `terminal_url`
returns 200. `/admin?token=<ADMIN_TOKEN>` shows total/claimed/available;
`/admin/export?token=<ADMIN_TOKEN>` is the CSV of who claimed what.
