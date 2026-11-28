# shellcheck shell=bash disable=SC2034
# Rendered by copier from .orca-vm/.copier-answers.yml; edit answers via `.orca-vm/update.sh`.
project_slug='django-orm-markdown-backend'
image="localhost/${project_slug}-orca"
repo_url='https://github.com/JargeZ/django-orm-markdown-backend.git'
repo_ref='master'
project_root='/home/dev/django-orm-markdown-backend'
dev_dockerfile='dev.Dockerfile'
sync_command='uv sync'
git_host='github.com'
# Name the token gets inside the container, so the host's CLI (gh/glab) finds it too.
git_token_env='GH_TOKEN'
git_token_keychain_service='django-orm-markdown-orca-gh-token'
# Docker volume with the Claude Code login, shared by all projects.
claude_volume='orca-claude'
# Docker volume with the Cursor Agent login, shared by all projects.
cursor_volume='orca-cursor'
# Docker volume with the OpenCode login and sessions, shared by all projects.
opencode_volume='orca-opencode'
# Rootless Podman + Docker CLI inside each workspace (true/false).
podman=true
