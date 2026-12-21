#!/usr/bin/env bash
# Import (or update) upstream RoboDojo + XPolicyLab into ./RoboDojo as plain files.
#
# The snapshot is committed on the `upstream` branch, which holds ONLY pristine upstream code
# (never edit it by hand). Your own branch then takes it with a normal merge, so git can combine
# upstream changes with your modifications:
#
#     tools/vendor_upstream.sh                      # newest upstream main of both repos
#     tools/vendor_upstream.sh --robodojo <sha> --xpolicylab <sha>
#     tools/vendor_upstream.sh --locked             # same commits as UPSTREAM.lock (e.g. after editing
#                                                   # tools/xpolicylab_policies.txt to add a policy)
#     git merge upstream                            # bring the new snapshot into the current branch
#
# RoboDojo's three submodules are handled like this:
#   XPolicyLab             -> vendored as plain files, pruned to tools/xpolicylab_policies.txt
#   third_party/IsaacLab,
#   third_party/curobo     -> NOT vendored; they are installed once in the shared pod environment
set -euo pipefail
REPO=$(git rev-parse --show-toplevel)
RD_URL=https://github.com/robodojo-benchmark/RoboDojo.git
XPL_URL=https://github.com/XPolicyLab/XPolicyLab.git
rd_ref=main; xpl_ref=main
lock_get() { git -C "$REPO" show "upstream:UPSTREAM.lock" 2>/dev/null | sed -n "s/^$1=//p"; }
while [[ $# -gt 0 ]]; do
  case $1 in
    --robodojo)   rd_ref=${2:?}; shift 2 ;;
    --xpolicylab) xpl_ref=${2:?}; shift 2 ;;
    --locked)     rd_ref=$(lock_get robodojo_commit); xpl_ref=$(lock_get xpolicylab_commit)
                  [[ -n $rd_ref && -n $xpl_ref ]] || { echo "no UPSTREAM.lock on branch 'upstream' yet" >&2; exit 1; }
                  shift ;;
    -h|--help)    sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
mapfile -t policies < <(grep -v '^[[:space:]]*#' "$REPO/tools/xpolicylab_policies.txt" | awk 'NF {print $1}')

tmp=$(mktemp -d)
cleanup() { git -C "$REPO" worktree remove --force "$tmp/wt" >/dev/null 2>&1 || true; rm -rf "$tmp"; }
trap cleanup EXIT
export GIT_LFS_SKIP_SMUDGE=1

fetch() {   # fetch <url> <ref> <bare dir>  -> prints the resolved commit sha
  git init -q --bare "$3"
  git -C "$3" fetch -q --depth 1 "$1" "$2"
  git -C "$3" rev-parse FETCH_HEAD
}
echo ">> fetching RoboDojo ($rd_ref) and XPolicyLab ($xpl_ref) ..."
rd_sha=$(fetch "$RD_URL" "$rd_ref" "$tmp/rd.git")
xpl_sha=$(fetch "$XPL_URL" "$xpl_ref" "$tmp/xpl.git")

# A temporary worktree on `upstream` (created from the repository's root commit the first time).
if git -C "$REPO" show-ref -q --verify refs/heads/upstream; then
  git -C "$REPO" worktree add -q "$tmp/wt" upstream
elif git -C "$REPO" show-ref -q --verify refs/remotes/origin/upstream; then
  git -C "$REPO" worktree add -q -b upstream "$tmp/wt" origin/upstream
else
  git -C "$REPO" worktree add -q -b upstream "$tmp/wt" "$(git -C "$REPO" rev-list --max-parents=0 HEAD | tail -1)"
fi
cd "$tmp/wt"
git rm -rq --ignore-unmatch RoboDojo UPSTREAM.lock >/dev/null
rm -rf RoboDojo; mkdir -p RoboDojo/XPolicyLab

git --git-dir="$tmp/rd.git" --work-tree="$tmp/wt/RoboDojo" checkout -q "$rd_sha" -- .
for missing in "${policies[@]}"; do
  git -C "$tmp/xpl.git" cat-file -e "$xpl_sha:policy/$missing" 2>/dev/null \
    || { echo "policy '$missing' does not exist in XPolicyLab@${xpl_sha:0:7}" >&2; exit 1; }
done
mapfile -t paths < <(git -C "$tmp/xpl.git" ls-tree --name-only "$xpl_sha" | grep -vx policy)
paths+=(policy/__init__.py policy/lib.sh)
for p in "${policies[@]}"; do paths+=("policy/$p"); done
git --git-dir="$tmp/xpl.git" --work-tree="$tmp/wt/RoboDojo/XPolicyLab" checkout -q "$xpl_sha" -- "${paths[@]}"
# submodule placeholders of the two repos we do not vendor
rmdir RoboDojo/third_party/IsaacLab RoboDojo/third_party/curobo 2>/dev/null || true

cat > UPSTREAM.lock <<LOCK
# Written by tools/vendor_upstream.sh — do not edit by hand.
robodojo_url=$RD_URL
robodojo_commit=$rd_sha
xpolicylab_url=$XPL_URL
xpolicylab_commit=$xpl_sha
xpolicylab_policies=${policies[*]}
LOCK
git add -A -f RoboDojo UPSTREAM.lock
if git diff --cached --quiet; then
  echo ">> upstream branch already matches RoboDojo@${rd_sha:0:7} + XPolicyLab@${xpl_sha:0:7}; nothing to do"
  exit 0
fi
git commit -q -m "Vendor upstream RoboDojo@${rd_sha:0:7} + XPolicyLab@${xpl_sha:0:7}

RoboDojo:   $RD_URL @ $rd_sha (MIT)
XPolicyLab: $XPL_URL @ $xpl_sha (Apache-2.0)
            pruned to core + policies: ${policies[*]}
Pristine upstream files only; local changes live on the other branches."
echo ">> committed on branch 'upstream': $(git log -1 --format='%h %s')"
echo ">> files: $(git ls-files RoboDojo | wc -l).  Next:  git merge upstream"
