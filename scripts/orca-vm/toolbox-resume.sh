#!/usr/bin/env bash
# Orca recipe `resume`: restart the toolbox and `orca serve`, re-emit recipe JSON.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/toolbox-lib.sh"

payload="$(cat)"
name="$(payload_value "$payload" .recipeResult.userData.resourceId)"
dir="$(payload_value "$payload" .recipeResult.userData.stateDir)"
port="$(payload_value "$payload" .recipeResult.userData.port)"
project_root="$(payload_value "$payload" .recipeResult.projectRoot)"
[ -n "$name" ] || die "no resource id in lifecycle payload"
container_exists "$name" || die "toolbox $name no longer exists"
[ -n "$dir" ] || dir="$(state_dir_for "$name")"
[ -n "$project_root" ] || project_root="$repo_root"
mkdir -p "$dir"

# A runtime left over from an unclean suspend would hold the port and profile.
stop_runtime "$name" "$dir"
if [ -z "$port" ] || ! port_free "$port"; then
  port="$(free_port)"
fi

serve_json="$(start_runtime "$name" "$dir" "$port" "$project_root")"
emit_result "$serve_json" "$name" "$dir" "$port"
