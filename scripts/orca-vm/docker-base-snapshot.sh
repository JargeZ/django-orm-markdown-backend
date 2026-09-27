#!/usr/bin/env bash
# Hand-run. Builds the tools image, clones the repo, installs deps,
# and commits the result as the base image. Prints the updated state JSON.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
source "$here/docker-lib.sh"

base_image="${ORCA_BASE_IMAGE:-$(state_value baseImage)}"
repo_url="${ORCA_REPO_URL:-$(state_value repoUrl)}"
repo_ref="${ORCA_REPO_REF:-$(state_value repoRef)}"
project_root="${ORCA_PROJECT_ROOT:-$(state_value projectRoot)}"
GH_TOKEN="$(github_token)"
[ -n "$GH_TOKEN" ] || { echo "No GitHub token: run scripts/orca-vm/gh-token-setup.sh" >&2; exit 1; }
export GH_TOKEN repo_url repo_ref project_root

build="${base_image##*/}-build"  # container names reject the registry prefix
trap 'docker rm -f "$build" >/dev/null 2>&1 || true' EXIT

docker build -t "${base_image}-tools" -f "$here/Dockerfile" "$here" >&2
docker rm -f "$build" >/dev/null 2>&1 || true
# Entrypoint bypassed: sshd never runs here, so no host keys end up in the image.
docker run -i --name "$build" -u dev \
  -e GH_TOKEN -e repo_url -e repo_ref -e project_root \
  --entrypoint bash "${base_image}-tools" -s <<<"$remote_sync_script" >&2
docker commit \
  --change='ENTRYPOINT ["/usr/local/bin/orca-docker-ssh-entrypoint"]' --change='CMD []' --change='USER root' \
  "$build" "$base_image" >&2

state_merge --arg img "$base_image" '.baseImage = $img | .snapshotId = $img'
cat "$state_file"
