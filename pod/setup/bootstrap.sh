#!/usr/bin/env bash
# Bring a freshly (re)started pod back to a working state. Safe to run any number of times.
#
#   bash /workspace/setup/bootstrap.sh            everything (instant parts + apt + restore /opt/rtar)
#   bash /workspace/setup/bootstrap.sh --fast     only the instant parts (links, shell hook, ssh keys)
#   bash /workspace/setup/bootstrap.sh --apt-only only the system packages
#
# Why this exists: only /workspace survives a restart. Everything else (apt packages, ~/.bashrc,
# ~/.ssh, the Isaac Sim environment in /opt/rtar) lives on the pod's local disk and is wiped.
set -euo pipefail
source /workspace/setup/lib.sh
mode=${1:-all}

fast_part() {
  # -- Claude Code: the binary lives on /workspace; ~/.local only holds links to it.
  mkdir -p "$HOME/.local/bin" "$HOME/.local/share"
  [[ -e $HOME/.local/share/claude ]] || ln -s "$RTAR_CLAUDE/share" "$HOME/.local/share/claude"
  if [[ ! -x $HOME/.local/bin/claude ]]; then      # missing or dangling (never fight the auto-updater)
    local latest
    latest=$(ls -v "$RTAR_CLAUDE/share/versions" 2>/dev/null | tail -1 || true)
    [[ -n $latest ]] && ln -sfn "$HOME/.local/share/claude/versions/$latest" "$HOME/.local/bin/claude"
  fi

  # -- Interactive shells: put the rtar commands on PATH.
  if ! grep -q 'rtar shell hook' "$HOME/.bashrc" 2>/dev/null; then
    cat >> "$HOME/.bashrc" <<'RC'

# >>> rtar shell hook (added by /workspace/setup/bootstrap.sh) >>>
[ -f /workspace/setup/shellrc.sh ] && source /workspace/setup/shellrc.sh
# <<< rtar shell hook <<<
RC
  fi

  # -- GitHub SSH keys: ssh refuses private keys on the network volume (it cannot do mode 600),
  #    so keep the master copy in /workspace/setup/ssh and use a local copy with strict modes.
  mkdir -p "$HOME/.ssh/rtar"; chmod 700 "$HOME/.ssh" "$HOME/.ssh/rtar"
  local k
  for k in "$RTAR_SETUP"/ssh/*_ed25519; do
    [[ -f $k ]] && install -m 600 "$k" "$HOME/.ssh/rtar/$(basename "$k")"
  done
  [[ -f $RTAR_SETUP/ssh/known_hosts ]] && install -m 644 "$RTAR_SETUP/ssh/known_hosts" "$HOME/.ssh/rtar/known_hosts"

  # -- RoboDojo's scripts look for conda at $HOME/miniconda3 first.
  [[ -e $HOME/miniconda3 || -L $HOME/miniconda3 ]] || ln -s "$RTAR_CONDA" "$HOME/miniconda3"

  # -- Isaac Sim / Omniverse / Warp caches: keep them inside /opt/rtar so snapshots carry warm caches.
  local pair src dst
  for pair in ".cache/ov:ov" ".cache/warp:warp" ".cache/nvidia:nvidia-gl" ".local/share/ov:ov-data" ".nvidia-omniverse:nvidia-omniverse"; do
    src=$HOME/${pair%%:*}; dst=$RTAR_LOCAL/cache/${pair##*:}
    mkdir -p "$dst" "$(dirname "$src")"
    if [[ -d $src && ! -L $src ]]; then cp -a "$src/." "$dst/" 2>/dev/null || true; rm -rf "$src"; fi
    [[ -L $src ]] || ln -s "$dst" "$src"
  done
}

apt_part() {
  local stamp=/var/lib/rtar-apt.stamp want
  want=$(sha256sum "$RTAR_SETUP/apt-packages.txt" | cut -d' ' -f1)
  [[ -f $stamp && $(cat "$stamp") == "$want" ]] && return 0
  rtar_log "installing system packages (apt) ..."
  export DEBIAN_FRONTEND=noninteractive
  local pkgs
  pkgs=$(grep -v '^[[:space:]]*#' "$RTAR_SETUP/apt-packages.txt" | xargs)
  apt-get update -qq
  # shellcheck disable=SC2086
  apt-get install -y -qq --no-install-recommends $pkgs
  git lfs install --system >/dev/null 2>&1 || true
  echo "$want" > "$stamp"
}

restore_part() {
  if [[ -f $RTAR_READY ]]; then return 0; fi
  if [[ -f $RTAR_SNAP_DIR/CURRENT ]]; then
    bash "$RTAR_SETUP/env_snapshot.sh" restore
  else
    rtar_warn "no environment snapshot yet in $RTAR_SNAP_DIR — build one with: bash $RTAR_SETUP/build_base_env.sh"
    return 1
  fi
}

case $mode in
  --fast)     fast_part ;;
  --apt-only) apt_part ;;
  all|--all|--wait)
    exec 9>/tmp/rtar-bootstrap.lock
    if ! flock -n 9; then rtar_log "another bootstrap is running — waiting for it ..."; flock 9; fi
    t0=$SECONDS
    mkdir -p "$RTAR_LOCAL/cache"
    fast_part
    apt_part
    restore_part
    fast_part            # again: cache links must point into the restored /opt/rtar
    rtar_log "pod is ready (${SECONDS}s, $((SECONDS - t0))s of it in bootstrap). Open a new shell or: source ~/.bashrc"
    ;;
  *) rtar_die "usage: bootstrap.sh [--fast|--apt-only]" ;;
esac
