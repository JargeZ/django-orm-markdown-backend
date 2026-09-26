#!/usr/bin/env bash
# Orca recipe `suspend`: stop the runtime and the toolbox container, keep both.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/toolbox-lib.sh"

payload="$(cat)"
name="$(payload_value "$payload" .recipeResult.userData.resourceId)"
dir="$(payload_value "$payload" .recipeResult.userData.stateDir)"
[ -n "$name" ] || die "no resource id in lifecycle payload"
[ -n "$dir" ] || dir="$(state_dir_for "$name")"

stop_runtime "$name" "$dir"
podman stop "$name" >/dev/null 2>&1 || true
log "suspended $name"
