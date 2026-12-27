#!/bin/bash
# ABOUTME: Wires the student VTT: kubectl from the in-cluster ServiceAccount, the AWS CLI from the
# ABOUTME: student's own keys (optional secret), refreshes the pre-cloned repo, then launches ttyd.
set -euo pipefail

SA=/var/run/secrets/kubernetes.io/serviceaccount
export HOME=/home/student
export PATH="$HOME/.local/bin:$HOME/workshop:$PATH"
mkdir -p "$HOME/.kube" "$HOME/.aws" "$HOME/.session"

# kubectl talks to THIS cluster via the pod's own ServiceAccount token. No kubeconfig secret needed.
# The context is named after the cluster (CLUSTER_NAME, defaulting to a friendly label) so the
# Starship prompt reads "☸ <cluster>" rather than a generic placeholder. Default namespace is
# "default": the student builds across many namespaces, so the pod's own namespace would mislead.
CTX_NAME="${CLUSTER_NAME:-your-cluster}"
if [ -f "$SA/token" ]; then
  kubectl config set-cluster "$CTX_NAME" \
    --server="https://kubernetes.default.svc" \
    --certificate-authority="$SA/ca.crt" --embed-certs=true >/dev/null
  kubectl config set-credentials me --token="$(cat "$SA/token")" >/dev/null
  kubectl config set-context "$CTX_NAME" --cluster="$CTX_NAME" --user=me \
    --namespace=default >/dev/null
  kubectl config use-context "$CTX_NAME" >/dev/null
  echo "kubectl is wired to your cluster (context: $CTX_NAME)." > "$HOME/.motd"
else
  echo "WARNING: no in-cluster ServiceAccount token found; kubectl is not auto-configured." > "$HOME/.motd"
fi

# Pre-configure the AWS CLI with the student's OWN keys (mounted as the optional `student-aws-creds`
# secret -> env). Written as the DEFAULT profile so `aws` works with no --profile inside the VTT. On a
# cluster without the secret, aws is installed but unconfigured; kubectl still works via the SA above.
cat > "$HOME/.aws/config" <<CFG
[default]
region = ${AWS_DEFAULT_REGION:-${AWS_REGION:-us-west-2}}
output = json
CFG

if [[ -n "${AWS_ACCESS_KEY_ID:-}" && -n "${AWS_SECRET_ACCESS_KEY:-}" ]]; then
  cat > "$HOME/.aws/credentials" <<CREDS
[default]
aws_access_key_id = ${AWS_ACCESS_KEY_ID}
aws_secret_access_key = ${AWS_SECRET_ACCESS_KEY}
CREDS
  chmod 600 "$HOME/.aws/credentials"
  printf 'aws is configured with your keys (default profile).\n' >> "$HOME/.motd"
elif [[ -n "${AWS_CONTAINER_CREDENTIALS_FULL_URI:-}" ]]; then
  # EKS Pod Identity: the agent injects AWS_CONTAINER_CREDENTIALS_FULL_URI and a token file at admission,
  # and the SDK reads both with no config. Write NO credentials file: an empty or stale one would sit
  # ahead of Pod Identity in the CLI's credential chain and shadow a working identity.
  rm -f "$HOME/.aws/credentials"
  printf 'aws is wired to your cluster via EKS Pod Identity (read-only, no keys to manage).\n' >> "$HOME/.motd"
fi

# Point the student's working copy at the IN-CLUSTER Gitea, which is what ArgoCD reconciles from. Without
# this the clone still points at the public GitHub repo, so the student can commit but never push, and the
# GitOps loop never closes for them: their change cannot reach ArgoCD. With it, `git push` lands in Gitea
# and ArgoCD applies their own commit, which is the whole point of the workshop.
if [ -d "$HOME/workshop/.git" ]; then
  if [ -n "${GITEA_REPO_URL:-}" ]; then
    # Credentials go in a 0600 credential-store file, NOT in the remote URL. Embedding them in the URL
    # writes the password into .git/config and prints it from `git remote -v`, which puts it on screen
    # any time a student shares their terminal. The store file keeps push promptless without that.
    if [ -n "${GITEA_USER:-}" ] && [ -n "${GITEA_PASSWORD:-}" ]; then
      _host="${GITEA_REPO_URL#http://}"
      _remote="http://${GITEA_USER}:${GITEA_PASSWORD}@${_host}"
      umask 077
      printf 'http://%s:%s@%s\n' "${GITEA_USER}" "${GITEA_PASSWORD}" "${_host%%/*}" > "$HOME/.git-credentials"
      git config --global credential.helper store
    else
      _remote="${GITEA_REPO_URL}"
    fi
    # Clone fresh rather than repointing the baked copy. That copy is a SHALLOW, SINGLE-BRANCH clone of
    # staging, so its refspec only ever requests refs/heads/staging; against Gitea (which has main) the
    # fetch dies with "couldn't find remote ref" and the checkout silently leaves the student on a branch
    # ArgoCD does not reconcile. A fresh clone gets the right branch, refspec and tracking every time.
    # Nothing is lost: the container filesystem is ephemeral, so this only runs on a fresh pod.
    if git ls-remote "${_remote}" >/dev/null 2>&1 \
       && git clone --quiet "${_remote}" "$HOME/workshop.new" 2>/dev/null; then
      rm -rf "$HOME/workshop"
      mv "$HOME/workshop.new" "$HOME/workshop"
      # Store the remote WITHOUT credentials; the credential helper above supplies them on push.
      git -C "$HOME/workshop" remote set-url origin "${GITEA_REPO_URL}"
      printf 'git remote points at your in-cluster Gitea; commit and push to have ArgoCD apply it.\n' >> "$HOME/.motd"
    else
      rm -rf "$HOME/workshop.new"
      git -C "$HOME/workshop" pull --ff-only --quiet 2>/dev/null || true
      printf 'NOTE: in-cluster Gitea unreachable; using the read-only GitHub copy.\n' >> "$HOME/.motd"
    fi
    git -C "$HOME/workshop" config user.email "student@workshop.local" 2>/dev/null || true
    git -C "$HOME/workshop" config user.name  "Workshop Student" 2>/dev/null || true
  else
    # No in-cluster Git wired: fall back to refreshing the public read-only clone.
    git -C "$HOME/workshop" pull --ff-only --quiet 2>/dev/null || true
  fi
fi

cat > "$HOME/.bashrc" <<'BRC'
cat ~/.motd 2>/dev/null
printf '\n\033[38;5;208m▌\033[0m \033[1mAgentic DevOps with Claude\033[0m — your workshop terminal\n'
echo "  kubectl is wired to your cluster   (try: kubectl get nodes)"
echo "  the workshop repo is at ~/workshop (you start here)"
echo "  build it with Claude Code          (run: claude)"
echo "  then follow the phases in the panel on the left, one prompt at a time."
echo
export PATH="$HOME/.local/bin:$HOME/workshop:$PATH"
export KUBE_EDITOR=vim
cd "$HOME/workshop" 2>/dev/null || cd "$HOME"
# Starship: rich prompt with cluster context, AWS, git, and dir. Config baked at ~/.config/starship.toml.
eval "$(starship init bash)"
BRC

# Background workbench services: code-server (VS Code) on :8443 and JupyterLab on :8888, both bound to
# loopback and fronted by the console nginx at /ide/ and /jupyter/. They share THIS container's home and
# the Gitea-wired ~/workshop with the shell and the agent, so a file edited in any tab is visible in the
# others. Auth/exposure are upstream, same as ttyd. Each runs under a restart loop so a crash self-recovers
# without waiting for a pod restart; a pod restart still recovers everything via the ttyd liveness probe.
# Their logs go to the student's XDG state directory, not the system tempdir, so they sit in the home the
# image owns, next to the rest of the student's state.
LOG_DIR="$HOME/.local/state/workshop"
mkdir -p "$LOG_DIR"
run_service() {
  local name="$1"; shift
  while true; do
    "$@" || printf '%s exited (%s); restarting in 2s\n' "$name" "$?" >&2
    sleep 2
  done
}

run_service code-server code-server \
  --bind-addr 127.0.0.1:8443 \
  --auth none \
  --disable-telemetry --disable-update-check \
  --app-name 'Workshop IDE' \
  "$HOME/workshop" >"$LOG_DIR/code-server.log" 2>&1 &

# Jupyter AI (v3) talks to agent CLIs over ACP rather than calling a model API itself, so it is wired to
# Bedrock the same way the Workshop Tutor is: the agent it spawns inherits these env vars and therefore
# authenticates through the pod's EKS Pod Identity with no key. Exported on the Jupyter server process so
# every ACP persona it launches inherits them. The ACP bridge lives in the student npm prefix.
export CLAUDE_CODE_USE_BEDROCK=1
export ANTHROPIC_MODEL="${TUTOR_MODEL:-us.anthropic.claude-sonnet-5}"
export PATH="$HOME/.npm-global/bin:$PATH"

run_service jupyter "$HOME/.jupyter-venv/bin/jupyter" lab \
  --no-browser \
  --ServerApp.ip=127.0.0.1 --ServerApp.port=8888 \
  --ServerApp.base_url=/jupyter \
  --IdentityProvider.token='' --ServerApp.password='' \
  --ServerApp.allow_remote_access=True \
  --ServerApp.trust_xheaders=True \
  --ServerApp.disable_check_xsrf=True \
  --ServerApp.root_dir="$HOME/workshop" >"$LOG_DIR/jupyter.log" 2>&1 &

# Workshop Tutor: a second ttyd on :7682 (proxied at /tutor/) serving Claude Code on Amazon Bedrock in a
# read-only tutor posture (see /opt/tutor/launch.sh). It shares this container's filesystem, so it reads
# the student's ~/workshop, the phase specs, the terminal transcript below, and the cluster (read-only
# kubectl) as its context. Bedrock auth is the pod's EKS Pod Identity, so there is no key to manage.
run_service tutor ttyd -p 7682 -W -b /tutor \
  -t fontSize=15 \
  -t cursorStyle=bar \
  -t 'theme={"background":"#0f1117","foreground":"#e6e1f0","cursor":"#FA7040","cursorAccent":"#0f1117"}' \
  /opt/tutor/launch.sh >"$LOG_DIR/tutor.log" 2>&1 &

# Proactive watch: when the terminal transcript shows a failure, post a one-line nudge (a lab-page banner)
# offering the Tutor tab. Rate-limited and secret-scrubbed. See /opt/tutor/watch.sh.
run_service tutor-watch /opt/tutor/watch.sh >"$LOG_DIR/tutor-watch.log" 2>&1 &

# -W writable (interactive); -b serves under /terminal so a fronting router can proxy it on a subpath.
# Auth/exposure are handled upstream by the per-student router; this is the student's own cluster.
# The theme is tuned to the Packt palette (orange cursor, ink background) so the terminal matches the
# lab wrapper. A monospace stack with emoji fallback lets the Starship symbols render.
exec ttyd -p 7681 -W -b /terminal \
  -t fontSize=15 \
  -t 'fontFamily=ui-monospace, "SFMono-Regular", "JetBrains Mono", Menlo, Consolas, "Segoe UI Emoji", monospace' \
  -t cursorStyle=bar \
  -t 'theme={"background":"#0f1117","foreground":"#e6e1f0","cursor":"#FA7040","cursorAccent":"#0f1117","selectionBackground":"#FA704055","black":"#191919","brightBlack":"#4A4A4A","red":"#ff6b6b","green":"#2e9e5b","yellow":"#FFB454","blue":"#6db3f2","magenta":"#b48ead","cyan":"#5fb3b3","white":"#e6e1f0","brightWhite":"#ffffff"}' \
  script -q -f -a -c "bash --rcfile $HOME/.bashrc" "$HOME/.session/transcript"
