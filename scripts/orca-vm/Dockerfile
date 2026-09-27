# Base image for Orca per-workspace Docker environments (SSH mode).
# Repo + `uv sync` are layered on top by docker-base-snapshot.sh.
FROM python:3.13-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        openssh-server sudo git curl ca-certificates \
        # Orca's SSH relay needs Node 18+ with npm (bookworm ships 18); it builds node-pty from source.
        nodejs npm make g++ \
    # Current gh from the upstream repo (bookworm's package is years behind).
    && curl -fsSL --create-dirs -o /etc/apt/keyrings/githubcli-archive-keyring.gpg https://cli.github.com/packages/githubcli-archive-keyring.gpg \
    && chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update && apt-get install -y --no-install-recommends gh \
    && rm -rf /var/lib/apt/lists/* \
    # git over HTTPS authenticates via gh, which reads GH_TOKEN from the environment.
    && git config --system credential.https://github.com.helper '!gh auth git-credential' \
    && pip install --no-cache-dir uv \
    && sh -c "$(curl --location https://taskfile.dev/install.sh)" -- -d -b /usr/local/bin \
    && useradd -m -s /bin/bash dev \
    && echo 'dev ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/dev \
    && mkdir -p /opt/venv && chown dev:dev /opt/venv \
    && mkdir -p /run/sshd && rm -f /etc/ssh/ssh_host_* \
    && printf 'PasswordAuthentication no\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/orca.conf

# One shared venv at /opt/venv: Orca checks out linked worktrees at other paths,
# and `uv run` in any of them must reuse the deps baked into the image.
ENV VIRTUAL_ENV=/opt/venv \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    # Debian's node-gyp imports the distro `gyp` module, absent from the venv's python3.
    npm_config_python=/usr/bin/python3 \
    PATH=/home/dev/.local/bin:/opt/venv/bin:$PATH
# SSH sessions don't inherit image ENV: pam_env reads /etc/environment, login shells read profile.d.
RUN printf 'VIRTUAL_ENV=/opt/venv\nUV_PROJECT_ENVIRONMENT=/opt/venv\nnpm_config_python=/usr/bin/python3\nPATH=%s\n' "$PATH" > /etc/environment \
    && printf 'export VIRTUAL_ENV=/opt/venv UV_PROJECT_ENVIRONMENT=/opt/venv npm_config_python=/usr/bin/python3\nexport PATH="%s"\n' "$PATH" > /etc/profile.d/orca-venv.sh

USER dev
RUN curl -fsSL https://claude.ai/install.sh | bash \
    # Auth comes from CLAUDE_CODE_OAUTH_TOKEN at runtime; skip the interactive first-run wizard.
    && echo '{"hasCompletedOnboarding": true}' > /home/dev/.claude.json
USER root

COPY docker-entrypoint.sh /usr/local/bin/orca-docker-ssh-entrypoint
ENTRYPOINT ["/usr/local/bin/orca-docker-ssh-entrypoint"]
