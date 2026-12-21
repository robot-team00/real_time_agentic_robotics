#!/usr/bin/env bash
# Remove one author's launchers and config; with --delete-files also their directory.
#
#   bash /workspace/setup/remove_author.sh <name> [--delete-files] [--force]
#
# Kept on purpose: the author's Claude config dir, their SSH key, and their branch on GitHub
# (delete that yourself:  git push origin --delete <name>).
set -euo pipefail
source /workspace/setup/lib.sh
name=${1:-}; shift || true
[[ $name =~ ^[a-z][a-z0-9_-]{1,30}$ ]] || rtar_die "usage: remove_author.sh <name> [--delete-files] [--force]"
delete=0; force=0
for a in "$@"; do case $a in --delete-files) delete=1 ;; --force) force=1 ;; *) rtar_die "unknown argument: $a" ;; esac; done
dir=$RTAR_AUTHORS/$name
if [[ $delete == 1 && -d $dir/.git && $force == 0 ]]; then
  [[ -z $(git -C "$dir" status --porcelain) ]] || rtar_die "$dir has uncommitted changes (commit them, or pass --force)"
  [[ -z $(git -C "$dir" log --branches --not --remotes --oneline | head -1) ]] || rtar_die "$dir has commits that are not on GitHub (push them, or pass --force)"
fi
rm -f "$RTAR_SETUP/bin/claude-$name" "$RTAR_SETUP/bin/shell-$name" "$RTAR_SETUP/authors/$name.conf"
if [[ $delete == 1 && -d $dir ]]; then
  [[ $dir == "$RTAR_AUTHORS"/?* ]] || rtar_die "refusing to delete $dir"
  rtar_log "deleting $dir (slow on the network volume) ..."
  rm -rf -- "$dir"
fi
rtar_log "author '$name' removed$([[ $delete == 1 ]] || echo " (files kept in $dir)")"
