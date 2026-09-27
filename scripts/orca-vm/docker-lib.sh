# shellcheck shell=bash
# Sourced by the docker-*.sh scripts. stdout is reserved for each script's final JSON.
state_file="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/docker-state.json"

state_value() { jq -r --arg k "$1" '.[$k] // empty' "$state_file"; }

state_merge() {
  local tmp
  tmp="$(mktemp)"
  jq "$@" "$state_file" > "$tmp" && mv "$tmp" "$state_file"
}

# Same Keychain entry as eido-platform: one long-lived Claude token for all local recipes.
claude_token_keychain_service="eido-orca-claude-token"

claude_token() {
  if [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then
    printf '%s' "$CLAUDE_CODE_OAUTH_TOKEN"
    return
  fi
  security find-generic-password -s "$claude_token_keychain_service" -w 2>/dev/null || true
}

# Fine-grained token scoped to this repo only; never the host's broad `gh auth token`.
github_token_keychain_service="django-orm-markdown-orca-gh-token"

github_token() {
  if [ -n "${GH_TOKEN:-}" ]; then
    printf '%s' "$GH_TOKEN"
    return
  fi
  security find-generic-password -s "$github_token_keychain_service" -w 2>/dev/null || true
}

# Runs inside the container (stdin of `bash -s`): git authenticates through the
# image's gh credential helper with GH_TOKEN, then syncs deps into /opt/venv.
# shellcheck disable=SC2016
remote_sync_script='set -euo pipefail
export GIT_TERMINAL_PROMPT=0
if [ ! -d "$project_root/.git" ]; then
  git clone --branch "$repo_ref" "$repo_url" "$project_root"
fi
cd "$project_root"
git fetch origin "$repo_ref"
git checkout -B "$repo_ref" FETCH_HEAD
uv sync
'
