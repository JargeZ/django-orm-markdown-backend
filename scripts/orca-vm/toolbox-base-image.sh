#!/usr/bin/env bash
# Build the local toolbox image every per-workspace container is created from.
# Run by hand once (and again after changing Containerfile.toolbox). Free and local.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/toolbox-lib.sh"

base_image="$(env_value ORCA_TOOLBOX_BASE_IMAGE baseImage registry.fedoraproject.org/fedora-toolbox:44)"

log "building $toolbox_image from $base_image"
podman build \
  --build-arg "BASE_IMAGE=$base_image" \
  -t "$toolbox_image" \
  -f "$script_dir/Containerfile.toolbox" \
  "$script_dir" >&2

tmp="$(mktemp)"
jq --arg image "$toolbox_image" --arg base "$base_image" \
  '. + {image: $image, baseImage: $base}' "$state_file" >"$tmp"
mv "$tmp" "$state_file"
cat "$state_file"
