#!/usr/bin/env bash
# Refresh pod/setup/ (the tracked copy of the shared pod's setup scripts) from the live scripts,
# and pod/workspace-CLAUDE.md from the pod-wide notes for Claude Code next to them (/workspace/CLAUDE.md).
#     tools/sync_pod_setup.sh [/workspace/setup]
# Private or machine-local parts are never copied: SSH keys, logs, per-author config and launchers.
set -euo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
src=${1:-/workspace/setup}
[[ -f $src/bootstrap.sh ]] || { echo "no setup scripts at $src" >&2; exit 1; }
mkdir -p "$repo/pod/setup"
rsync -a --delete \
  --exclude='/ssh/' --exclude='/logs/' --exclude='/authors/' \
  --exclude='/bin/claude-*' --exclude='/bin/shell-*' --exclude='*.new' --exclude='__pycache__/' \
  "$src/" "$repo/pod/setup/"
notes=$(dirname "$src")/CLAUDE.md
[[ -f $notes ]] && install -m 644 "$notes" "$repo/pod/workspace-CLAUDE.md"
git -C "$repo" status --short -- pod | head -20
