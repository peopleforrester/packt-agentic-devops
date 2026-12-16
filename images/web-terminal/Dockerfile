# ABOUTME: Browser web-terminal (ttyd) image for the Packt workshop student VTT. Glibc base (AWS CLI v2
# ABOUTME: has no musl build), full cluster/AWS toolset, Claude Code, the workshop repo pre-cloned.
# Docker Hub's debian:bookworm-slim, mirrored to GHCR by scripts/mirror-images.sh: builds pull from ghcr.io only.
FROM ghcr.io/peopleforrester/packt-agentic-devops:debian-bookworm-slim

# Base utilities the lab leans on. glibc base so AWS CLI v2 installs cleanly (it is not built for musl).
# The student's toolbox. Two rules here:
#   1. python3 is not optional: the workshop is test-first and every phase test is a pytest file
#      (spec/phases/*.md -> tests/test_phase_N_*.py). python3-venv is what uv builds environments with.
#   2. sudo IS the point. This is a disposable single-tenant container and a student will always need
#      something we did not predict. Shipping a fixed toolset with no way to extend it guarantees a dead
#      end mid-workshop, so `student` gets passwordless sudo and can apt-install anything.
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl wget unzip zip tar gzip git jq less gnupg bash procps sudo \
      python3 python3-venv \
      bsdextrautils \
      vim nano tree file dnsutils iputils-ping openssl rsync make \
 && rm -rf /var/lib/apt/lists/* \
 && echo 'student ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/student \
 && chmod 0440 /etc/sudoers.d/student

# ttyd (static binary), kubectl (pinned to the cluster minor 1.35), AWS CLI v2, helm, eksctl, k9s, yq.
# Arch-aware so the image builds on amd64 (the t3.2xlarge nodes) or arm64.
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
      amd64) TTYD=x86_64; AWS=x86_64; GOARCH=amd64 ;; \
      arm64) TTYD=aarch64; AWS=aarch64; GOARCH=arm64 ;; \
      *) echo "unsupported arch $arch" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/ttyd "https://github.com/tsl0922/ttyd/releases/download/1.7.7/ttyd.${TTYD}"; \
    chmod +x /usr/local/bin/ttyd; \
    KVER="$(curl -fsSL https://dl.k8s.io/release/stable-1.35.txt)"; \
    curl -fsSL -o /usr/local/bin/kubectl "https://dl.k8s.io/release/${KVER}/bin/linux/${GOARCH}/kubectl"; \
    chmod +x /usr/local/bin/kubectl; \
    curl -fsSL -o /tmp/awscli.zip "https://awscli.amazonaws.com/awscli-exe-linux-${AWS}.zip"; \
    unzip -q /tmp/awscli.zip -d /tmp; /tmp/aws/install; rm -rf /tmp/aws /tmp/awscli.zip; \
    curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash; \
    curl -fsSL "https://github.com/eksctl-io/eksctl/releases/latest/download/eksctl_Linux_${GOARCH}.tar.gz" \
      | tar -xz -C /usr/local/bin eksctl; \
    curl -fsSL "https://github.com/derailed/k9s/releases/latest/download/k9s_Linux_${GOARCH}.tar.gz" \
      | tar -xz -C /usr/local/bin k9s; \
    curl -fsSL -o /usr/local/bin/yq "https://github.com/mikefarah/yq/releases/latest/download/yq_linux_${GOARCH}"; \
    chmod +x /usr/local/bin/yq; \
    curl -fsSL https://starship.rs/install.sh | sh -s -- --yes --bin-dir /usr/local/bin; \
    curl -fsSL -o /tmp/argocd "https://github.com/argoproj/argo-cd/releases/latest/download/argocd-linux-${GOARCH}"; \
    install -m 0755 /tmp/argocd /usr/local/bin/argocd; rm -f /tmp/argocd; \
    curl -fsSL "https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2Fv5.7.1/kustomize_v5.7.1_linux_${GOARCH}.tar.gz" \
      | tar -xz -C /usr/local/bin kustomize; \
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null 2>&1; \
    apt-get install -y --no-install-recommends nodejs >/dev/null; \
    rm -rf /var/lib/apt/lists/*; \
    node --version; npm --version; \
    kubectl version --client; aws --version; helm version --short; eksctl version; yq --version; \
    starship --version; argocd version --client --short 2>/dev/null || argocd version --client; kustomize version

# code-server (VS Code in the browser), pinned. Served under /ide/ by the console nginx; authentication and
# exposure are handled upstream (same model as ttyd). Standalone release tarball, arch-aware, system-wide.
# Pin, do not float: re-verify against github.com/coder/code-server/releases before a rebuild.
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
      amd64) CS=amd64 ;; \
      arm64) CS=arm64 ;; \
      *) echo "unsupported arch $arch" >&2; exit 1 ;; \
    esac; \
    CS_VER=4.133.0; \
    curl -fsSL -o /tmp/code-server.tgz \
      "https://github.com/coder/code-server/releases/download/v${CS_VER}/code-server-${CS_VER}-linux-${CS}.tar.gz"; \
    mkdir -p /usr/lib/code-server; \
    tar -xzf /tmp/code-server.tgz -C /usr/lib/code-server --strip-components=1; \
    ln -sf /usr/lib/code-server/bin/code-server /usr/local/bin/code-server; \
    rm -f /tmp/code-server.tgz; \
    code-server --version

# The scoped student user. Numeric uid 1000 so the pod securityContext can verify runAsNonRoot.
RUN useradd -m -u 1000 -s /bin/bash student \
 && mkdir -p /home/student/.kube /home/student/.aws /home/student/.config \
 && chown -R student:student /home/student

# Starship prompt config, baked in so the shell comes up pretty on first connect.
COPY starship.toml /home/student/.config/starship.toml

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh \
 && chown student:student /home/student/.config/starship.toml

# Workshop Tutor assets: the read-only system prompt, the Bedrock launcher (Claude Code in plan mode),
# the proactive transcript watcher, and the secret scrubber. Read by entrypoint.sh at start.
COPY tutor/ /opt/tutor/
RUN chmod +x /opt/tutor/*.sh

USER student
WORKDIR /home/student

# Claude Code, installed per the workshop's own install path (native installer -> ~/.local/bin). This is
# a pure-Claude-Code workshop: the CLI ships in the image, students authenticate with their OWN
# subscription on first `claude` run. No credentials are baked in.
RUN curl -fsSL https://claude.ai/install.sh | bash \
 && /home/student/.local/bin/claude --version

# uv: the project's package/runner standard, and what the phase tests are driven with (`uv run pytest`).
# Installs to ~/.local/bin, which the shell already has on PATH.
RUN curl -LsSf https://astral.sh/uv/install.sh | sh \
 && /home/student/.local/bin/uv --version \
 && /home/student/.local/bin/uvx --version

# JupyterLab (single-user) in a dedicated, student-owned venv. Student-owned so a notebook `%pip install`
# works, and separate from the phase-test uv environments so it never collides with them. Served under
# /jupyter/ by the console nginx; auth/exposure are upstream.
#
# Pinned to the 4.6 line. This was 4.5 for a real reason that has since REVERSED, so read this before
# moving it either way.
#
# Until roughly July 2026, JupyterLab 4.6 shipped @jupyter/ydoc 4.x while jupyter-collaboration
# required ydoc <4, so the collaboration extension refused to load on 4.6 and 4.5 was the newest
# working line. As of 2026-08-24 jupyter-collaboration 5.0.1 declares jupyterlab >=4.6.0,<5.0.0. The
# constraint now points the other way: holding 4.5 resolves collaboration back to 4.4.2 and keeps both
# packages a generation behind rather than protecting anything.
#
# Verified by resolving the FULL set below, not a subset, because jupyter-ai is the tighter constraint
# here: 4.6.3 takes jupyter-ai 3.1.3, jupyter-collaboration 5.0.1 and jupyter-server-ydoc 3.0.1 with
# every extension loading. The explicit collaboration floor is belt and braces, so a resolver can never
# quietly satisfy this by dropping back to the 4.4 line.
#
# The lesson worth keeping: a version constraint is a dated observation, not a standing fact. This one
# inverted in about four weeks. Re-resolve before trusting either direction.
RUN python3 -m venv /home/student/.jupyter-venv \
 && /home/student/.jupyter-venv/bin/pip install --no-cache-dir --upgrade pip \
 && /home/student/.jupyter-venv/bin/pip install --no-cache-dir 'jupyterlab==4.6.*' ipykernel \
      jupyter-resource-usage jupyterlab-git jupyterlab_execute_time ipywidgets \
      'jupyter-collaboration>=5.0.1' jupyter-ai boto3 \
 && /home/student/.jupyter-venv/bin/python -m ipykernel install --user --name python3 --display-name 'Python 3 (workshop)' \
 && /home/student/.jupyter-venv/bin/jupyter lab --version \
 && /home/student/.jupyter-venv/bin/jupyter labextension list 2>&1 | grep -Ei 'resource-usage|git|execute.time|collaboration|jupyter.ai|jupyter_ai' || true

# The ACP bridge Jupyter AI's Claude persona spawns. Without it the notebook's AI chat has no working
# agent. It is a node CLI, installed into the student's own prefix (no sudo at runtime). The agent it
# starts inherits this container's Bedrock env (see entrypoint.sh), so the notebook AI runs on Bedrock
# through Pod Identity with no key, exactly like the Workshop Tutor.
RUN npm config set prefix /home/student/.npm-global \
 && npm install -g --silent @zed-industries/claude-code-acp \
 && /home/student/.npm-global/bin/claude-code-acp --version 2>/dev/null || true

# The workshop repo, pre-cloned so a student lands with the materials already present. Public repo, so
# no credentials are needed at build or for a later `git pull`. entrypoint.sh refreshes it on start.
RUN git clone --depth 1 --branch main \
      https://github.com/peopleforrester/packt-agentic-devops.git /home/student/workshop

# ttyd listens on 7681; the per-student router fronts it. Auth/exposure are handled upstream.
EXPOSE 7681
ENTRYPOINT ["/entrypoint.sh"]
