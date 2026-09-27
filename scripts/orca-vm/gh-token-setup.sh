#!/usr/bin/env bash
# Hand-run once (and again when the token expires): stores a fine-grained GitHub token,
# scoped to this repo only, in the macOS Keychain, where the docker-*.sh scripts read it.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/docker-lib.sh"

repo="$(state_value repoUrl | sed -E 's#^https://github.com/##; s#\.git$##')"

if [ -z "${FORCE:-}" ] && security find-generic-password -s "$github_token_keychain_service" >/dev/null 2>&1; then
  echo "GitHub token already in Keychain as '$github_token_keychain_service'; FORCE=1 to replace." >&2
  exit 0
fi

cat >&2 <<MSG
Create a fine-grained token:
  https://github.com/settings/personal-access-tokens/new?name=orca-${repo#*/}&target_name=${repo%%/*}&expires_in=90&contents=write&pull_requests=write&issues=write&workflows=write
Repository access: Only select repositories -> $repo
Permissions: Contents, Pull requests, Issues, Workflows = Read and write (Metadata read is implied).
MSG

read -rsp "Paste the token: " token
echo
[ -n "$token" ] || { echo "Empty token, nothing saved" >&2; exit 1; }
GH_TOKEN="$token" gh api "repos/$repo" -q '"token sees \(.full_name), push=\(.permissions.push)"' >&2

security add-generic-password -U -s "$github_token_keychain_service" -a "$USER" -w "$token"
echo "Saved to Keychain as '$github_token_keychain_service'."
