# Podman gotchas

Podman is the one container tool for this repo's CI, tests and builds, and it runs rootless. `tests/test_podman_only.py` holds the rules below.

- **Every caller checks for rootless first.** It runs `podman info --format '{{.Host.Security.Rootless}}'` and stops unless it prints `true`. Never `sudo podman`, never a rootful socket, never a user in the `docker` group, which is root on the host. On a self-hosted runner the host needs `uidmap`, `passt`, subuid and subgid ranges and a systemd user session for the runner's account.
- **Short names do not resolve.** Docker expands `debian:bookworm-slim` to Docker Hub. Podman resolves an unqualified name only through `unqualified-search-registries` in `registries.conf`, which Ubuntu leaves empty, so the build fails. Every `FROM` here names `ghcr.io/...` in full.
- **Bases come from GHCR.** `scripts/mirror-images.sh` is the one place that reads Docker Hub: it copies each base with `crane copy`, which keeps the digest. A base that is not in its `SOURCES` list does not exist on GHCR, and the build fails at `FROM`. Run the mirror before the first build that needs a new base.
- **A new GHCR package is private.** The bases for the web-terminal and the router, and the web-terminal pod's nginx sidecar, are tags in the public `packt-agentic-devops` package, so the workflow's `GITHUB_TOKEN`, Railway's builder and the clusters can pull them without a visibility change.
- **Log in with `--password-stdin`.** `podman login ghcr.io --username "$GHCR_USER" --password-stdin` keeps the token out of the process list. Pass `github.actor` through `env:`, not inline in `run:`.
- **Podman writes OCI images by default.** GHCR, EKS and Railway accept OCI manifests; nothing here needs `--format docker`.
- **Kind on Podman** needs `KIND_EXPERIMENTAL_PROVIDER=podman`, and runs only at delivery, never on a push.
