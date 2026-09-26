# shellcheck shell=bash
# Shared helpers for the Fedora Toolbox (toolbx) per-workspace environment recipe.
# Sourced by the toolbox-*.sh lifecycle scripts; never executed directly.
#
# Model: every Orca workspace gets its own toolbox container created from a local
# image (see toolbox-base-image.sh). Inside it we run `orca serve`, so every
# terminal and agent Orca opens for that workspace runs inside the container.
# Toolbox shares $HOME and the host network, so:
#   - the repo lives at the same absolute path inside and outside the container;
#   - the pairing address is plain ws://127.0.0.1:<port>;
#   - agent logins in $HOME (e.g. ~/.claude) are already available, no auth image.
#
# Rule: stdout is reserved for the final JSON of each script. Log to stderr.

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../.." && pwd)"
state_file="${ORCA_TOOLBOX_STATE_FILE:-$script_dir/toolbox-state.json}"

log() { printf '[orca-toolbox] %s\n' "$*" >&2; }
die() { log "error: $*"; exit 1; }

# json_value <key> [fallback]: value from the repo-local state file.
json_value() {
  local v=""
  [ -f "$state_file" ] && v="$(jq -r --arg k "$1" '.[$k] // empty' "$state_file")"
  printf '%s' "${v:-${2:-}}"
}

# env_value <ENV_NAME> <state-key> [fallback]: env var, then state, then fallback.
env_value() {
  local v="${!1:-}"
  [ -n "$v" ] || v="$(json_value "$2" "${3:-}")"
  printf '%s' "$v"
}

toolbox_image="$(env_value ORCA_TOOLBOX_IMAGE image localhost/orca-toolbox:44)"
# The stable launcher follows desktop Orca updates, so the in-container runtime
# always matches the desktop's version.
orca_bin="$(env_value ORCA_TOOLBOX_ORCA_BIN orcaBin "$HOME/.cache/orca/appimage/launcher/installed")"
# Per-workspace runtime state. Kept short on purpose: Orca creates Unix sockets
# under it and sun_path is limited to 108 bytes.
state_root="${XDG_STATE_HOME:-$HOME/.local/state}/orca-toolbox"

# container_name <recipe-id> <instance-id>: sanitized, length-capped toolbox name.
container_name() {
  local instance="${2:-$(date +%s)}" raw
  raw="orca-${1:-toolbox}-${instance#orca-}"
  raw="$(printf '%s' "$raw" | tr -c 'A-Za-z0-9_.-' '-' | cut -c1-63)"
  printf '%s' "${raw%-}"
}

# state_dir_for <container-name>: short hashed directory for that container.
state_dir_for() {
  printf '%s/%s' "$state_root" "$(printf '%s' "$1" | sha256sum | cut -c1-12)"
}

container_exists() { podman container exists "$1" 2>/dev/null; }

# container_mnt_ns <name>: mount namespace of a running container ("" if stopped).
container_mnt_ns() {
  local pid
  pid="$(podman inspect -f '{{.State.Pid}}' "$1" 2>/dev/null || true)"
  [ -n "$pid" ] && [ "$pid" != 0 ] || return 0
  readlink "/proc/$pid/ns/mnt" 2>/dev/null || true
}

# kill_ns_procs <mnt-ns>: stop every process living in that mount namespace.
#
# Why not `podman stop`/`pkill`: Orca's runtime moves itself and its PTY daemon
# into their own `systemctl --user` scopes, so they leave the container cgroup and
# survive `podman stop`/`rm`. And toolbox shares the host PID namespace, so a
# name-based pkill would hit the desktop Orca. The mount namespace is the one
# identity that is unique to this container.
kill_ns_procs() {
  local ns="$1" p pids=() i
  case "$ns" in mnt:\[[0-9]*\]) ;; *) return 0 ;; esac
  [ "$ns" != "$(readlink /proc/1/ns/mnt 2>/dev/null)" ] || die "refusing to kill the host mount namespace"
  [ "$ns" != "$(readlink /proc/self/ns/mnt)" ] || die "refusing to kill our own mount namespace"
  for p in /proc/[0-9]*; do
    [ "$(readlink "$p/ns/mnt" 2>/dev/null)" = "$ns" ] && pids+=("${p#/proc/}")
  done
  [ "${#pids[@]}" -gt 0 ] || return 0
  log "stopping ${#pids[@]} process(es) in $ns"
  kill -TERM "${pids[@]}" 2>/dev/null || true
  for i in $(seq 1 50); do
    local alive=0
    for p in "${pids[@]}"; do [ -d "/proc/$p" ] && alive=1; done
    [ "$alive" = 1 ] || return 0
    sleep 0.1
  done
  kill -KILL "${pids[@]}" 2>/dev/null || true
}

# stop_runtime <name> <state-dir>: kill the runtime in both the live namespace and
# the one recorded at start (covers escapees of an already-stopped container).
stop_runtime() {
  local ns
  ns="$(container_mnt_ns "$1")"
  [ -z "$ns" ] || kill_ns_procs "$ns"
  if [ -f "$2/mntns" ]; then
    ns="$(cat "$2/mntns")"
    kill_ns_procs "$ns"
  fi
}

# prepare_config_home <state-dir>: private XDG_CONFIG_HOME for the in-container Orca.
#
# Why: packaged Orca keeps its Electron profile in $XDG_CONFIG_HOME/orca. With the
# shared $HOME it would collide with the desktop app's profile (single-instance
# lock, pairing keys, databases). Every other ~/.config entry is symlinked in so
# git, gh, uv and friends in workspace terminals still see the user's config.
prepare_config_home() {
  local cfg="$1/config" host_cfg="${XDG_CONFIG_HOME:-$HOME/.config}" entry base
  mkdir -p "$cfg/orca"
  for entry in "$host_cfg"/* "$host_cfg"/.[!.]*; do
    [ -e "$entry" ] || continue
    base="$(basename "$entry")"
    [ "$base" = orca ] && continue
    [ -e "$cfg/$base" ] && [ ! -L "$cfg/$base" ] && continue
    ln -sfn "$entry" "$cfg/$base"
  done
  printf '%s' "$cfg"
}

free_port() {
  python3 -c 'import socket; s=socket.socket(); s.bind(("0.0.0.0",0)); print(s.getsockname()[1]); s.close()'
}

port_free() {
  python3 -c 'import socket,sys; s=socket.socket(); s.bind(("0.0.0.0",int(sys.argv[1]))); s.close()' "$1" 2>/dev/null
}

# start_runtime <name> <state-dir> <port> <project-root>: run `orca serve` inside the
# toolbox and print its recipe JSON (without userData) to stdout.
start_runtime() {
  local name="$1" dir="$2" port="$3" root="$4" cfg out err launcher i
  [ -x "$orca_bin" ] || die "Orca CLI not found at $orca_bin (open the desktop app once, or set ORCA_TOOLBOX_ORCA_BIN)"
  cfg="$(prepare_config_home "$dir")"
  out="$dir/serve.out"; err="$dir/serve.err"
  : >"$out"; : >"$err"

  # Start the container first so its mount namespace can be recorded for cleanup.
  podman start "$name" >/dev/null
  container_mnt_ns "$name" >"$dir/mntns"
  [ -s "$dir/mntns" ] || die "could not read the mount namespace of $name"

  log "starting orca serve in toolbox $name on port $port"
  setsid toolbox run -c "$name" \
    env XDG_CONFIG_HOME="$cfg" \
    "$orca_bin" serve \
      --port "$port" \
      --project-root "$root" \
      --pairing-address "ws://127.0.0.1:$port" \
      --recipe-json \
    >"$out" 2>"$err" </dev/null &
  launcher=$!

  for i in $(seq 1 180); do
    if jq -e '.pairingCode and .projectRoot' "$out" >/dev/null 2>&1; then
      jq -c . "$out"
      return 0
    fi
    if ! kill -0 "$launcher" 2>/dev/null && ! jq -e . "$out" >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
  log "orca serve did not produce recipe JSON; stderr tail:"
  tail -n 40 "$err" >&2 || true
  return 1
}

# emit_result <serve-json> <name> <state-dir> <port>: merge our userData and print.
emit_result() {
  jq -c --arg name "$2" --arg dir "$3" --argjson port "$4" --arg image "$toolbox_image" \
    '. + {schemaVersion: 1, userData: {provider: "toolbox", resourceId: $name, stateDir: $dir, port: $port, image: $image}}' \
    <<<"$1"
}

# payload_value <payload> <jq-path>: read a field of the lifecycle payload.
payload_value() { jq -r "$2 // empty" <<<"$1"; }

# safe_state_dir <dir>: accept only a direct child of $state_root.
safe_state_dir() {
  local dir="$1"
  case "$dir" in "$state_root"/*) ;; *) return 1 ;; esac
  [ "$(dirname "$dir")" = "$state_root" ] || return 1
  [ -n "$(basename "$dir")" ] || return 1
}
