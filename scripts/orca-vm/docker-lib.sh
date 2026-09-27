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

github_token() {
  printf '%s' "${GH_TOKEN:-${GITHUB_TOKEN:-$(gh auth token 2>/dev/null || true)}}"
}

# Runs inside the container (stdin of `bash -s`): clones/fetches with the token
# via GIT_ASKPASS, never in the URL, then syncs deps into /opt/venv.
# shellcheck disable=SC2016
remote_sync_script='set -euo pipefail
export GIT_TERMINAL_PROMPT=0
askpass="$(mktemp)"
trap "rm -f \"$askpass\"" EXIT
cat > "$askpass" <<"ASKPASS"
#!/bin/sh
case "$1" in Username*) echo x-access-token ;; *) printf "%s\n" "$GH_TOKEN" ;; esac
ASKPASS
chmod +x "$askpass"
export GIT_ASKPASS="$askpass"
if [ ! -d "$project_root/.git" ]; then
  git clone --branch "$repo_ref" "$repo_url" "$project_root"
fi
cd "$project_root"
git fetch origin "$repo_ref"
git checkout -B "$repo_ref" FETCH_HEAD
uv sync
'
