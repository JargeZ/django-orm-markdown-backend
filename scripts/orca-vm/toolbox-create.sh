#!/usr/bin/env bash
# Orca recipe `create`: new toolbox container + `orca serve` inside it.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/toolbox-lib.sh"

podman image exists "$toolbox_image" \
  || die "image $toolbox_image is missing; run scripts/orca-vm/toolbox-base-image.sh first"

name="$(container_name "${ORCA_RECIPE_ID:-toolbox}" "${ORCA_VM_INSTANCE_ID:-}")"
dir="$(state_dir_for "$name")"
project_root="$(git -C "$PWD" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$repo_root")"

cleanup_on_error() {
  local rc=$?
  [ "$rc" = 0 ] && return
  log "create failed (exit $rc); removing $name"
  stop_runtime "$name" "$dir" || true
  podman rm -f "$name" >/dev/null 2>&1 || true
  safe_state_dir "$dir" && rm -rf -- "$dir"
}
trap cleanup_on_error EXIT

container_exists "$name" && die "toolbox $name already exists"
mkdir -p "$dir"
log "creating toolbox $name from $toolbox_image"
toolbox create -c "$name" --image "$toolbox_image" >&2

port="$(free_port)"
serve_json="$(start_runtime "$name" "$dir" "$port" "$project_root")"
emit_result "$serve_json" "$name" "$dir" "$port"
