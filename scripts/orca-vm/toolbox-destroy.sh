#!/usr/bin/env bash
# Orca recipe `destroy`: stop the runtime, remove the toolbox and its state.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/toolbox-lib.sh"

payload="$(cat)"
name="$(payload_value "$payload" .recipeResult.userData.resourceId)"
dir="$(payload_value "$payload" .recipeResult.userData.stateDir)"
[ -n "$name" ] || die "no resource id in lifecycle payload"
[ -n "$dir" ] || dir="$(state_dir_for "$name")"

stop_runtime "$name" "$dir"
podman rm -f "$name" >/dev/null 2>&1 || true
if safe_state_dir "$dir"; then
  rm -rf -- "$dir"
else
  log "not removing unexpected state dir: $dir"
fi
log "destroyed $name"
