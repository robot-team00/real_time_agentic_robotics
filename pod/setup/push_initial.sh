#!/usr/bin/env bash
# Publish the pod's branches to GitHub:   bash /workspace/setup/push_initial.sh [ssh-key-name]
#
# Pushes `upstream` and `main` from the staging clone and every author's branch from their own
# clone, all with ONE key (default: the first author's), so it works as soon as a single key has write
# access. Safe to re-run: it only ever fast-forwards, never forces.
set -euo pipefail
source /workspace/setup/lib.sh
bash "$RTAR_SETUP/bootstrap.sh" --fast
key=${1:-}
if [[ -z $key ]]; then        # default: the key of the first author
  for conf in "$RTAR_SETUP"/authors/*.conf; do
    [[ -f $conf ]] && { key=$(sed -n 's/^RTAR_SSH_KEY=//p' "$conf"); break; }
  done
fi
[[ -n $key ]] || key=$(ls "$RTAR_SETUP/ssh" | sed -n 's/\.pub$//p' | head -1)
[[ -f $HOME/.ssh/rtar/$key ]] || rtar_die "no such key: $HOME/.ssh/rtar/$key"
export GIT_SSH_COMMAND="ssh -i $HOME/.ssh/rtar/$key -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=$HOME/.ssh/rtar/known_hosts -o StrictHostKeyChecking=yes"
if ! git ls-remote --heads "$RTAR_REPO_URL_SSH" >/dev/null 2>&1; then
  rtar_die "GitHub does not accept $key yet. Add this as a deploy key WITH write access (repository → Settings → Deploy keys):
    $(cat "$RTAR_SETUP/ssh/$key.pub")"
fi
repo=$RTAR_SHARED/repo-main
rtar_log "pushing upstream + main from $repo"
git -C "$repo" push "$RTAR_REPO_URL_SSH" upstream:upstream main:main
for conf in "$RTAR_SETUP"/authors/*.conf; do
  [[ -f $conf ]] || continue
  ( # shellcheck disable=SC1090
    source "$conf"
    [[ -d $RTAR_AUTHOR_DIR/.git ]] || exit 0
    rtar_log "pushing branch $RTAR_AUTHOR from $RTAR_AUTHOR_DIR"
    git -C "$RTAR_AUTHOR_DIR" push -u origin "$RTAR_AUTHOR"
    git -C "$RTAR_AUTHOR_DIR" fetch -q --prune origin )
done
git -C "$repo" remote set-url origin "$RTAR_REPO_URL_HTTPS"
git -C "$repo" fetch -q --prune origin || true
rtar_log "GitHub now has: $(git ls-remote --heads "$RTAR_REPO_URL_SSH" | sed 's#.*refs/heads/##' | xargs)"
