#!/usr/bin/env bash
# Create (or repair) one author's workspace. Safe to re-run at any time.
#
#   bash /workspace/setup/add_author.sh <name> [--claude-config DIR] [--ssh-key FILE]
#                                              [--git-name "Full Name"] [--git-email addr]
#
# What an author gets:
#   /workspace/authors/<name>/            own clone of the project repo, on branch <name>
#   /workspace/authors/<name>/RoboDojo/   own copy of RoboDojo + XPolicyLab (tracked in that branch)
#       Assets, third_party/{IsaacLab,curobo}   links to the shared copies
#   /workspace/authors/<name>/envs/       personal Python environments (git-ignored, persistent)
#       RoboDojo/   overlay venv on top of the shared Isaac Sim env: simulator + eval client
#       policy/     plain venv for XPolicyLab policy servers
#   /workspace/authors/<name>/.env        personal API keys (git-ignored)
#   claude-<name>, shell-<name>           launchers in /workspace/setup/bin
#   own Claude Code config dir            (own login, settings, history, memory)
set -euo pipefail
source /workspace/setup/lib.sh
export PIP_USER=0 PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV CONDA_PREFIX

name=${1:-}; shift || true
[[ $name =~ ^[a-z][a-z0-9_-]{1,30}$ ]] || rtar_die "usage: add_author.sh <name> [...]  (name: lowercase letters, digits, - or _)"
claude_cfg=$RTAR_CLAUDE/config-$name; ssh_key=${name}_ed25519; git_name=""; git_email=""
while [[ $# -gt 0 ]]; do
  case $1 in
    --claude-config) claude_cfg=${2:?}; shift 2 ;;
    --ssh-key)       ssh_key=$(basename "${2:?}"); shift 2 ;;
    --git-name)      git_name=${2:?}; shift 2 ;;
    --git-email)     git_email=${2:?}; shift 2 ;;
    *) rtar_die "unknown argument: $1" ;;
  esac
done
dir=$RTAR_AUTHORS/$name
conf=$RTAR_SETUP/authors/$name.conf
mkdir -p "$RTAR_SETUP/authors" "$RTAR_SETUP/ssh" "$RTAR_AUTHORS"

# -- GitHub SSH key (one per author, so pushes are attributable and revocable separately)
if [[ ! -f $RTAR_SETUP/ssh/$ssh_key ]]; then
  rtar_log "generating SSH key $ssh_key"
  ssh-keygen -q -t ed25519 -N "" -C "rtar-$name" -f "$RTAR_SETUP/ssh/$ssh_key"
fi
bash "$RTAR_SETUP/bootstrap.sh" --fast          # copies the key to ~/.ssh/rtar with mode 600

# -- config read by activate.sh and the launchers
cat > "$conf" <<CONF
# Author "$name" — written by add_author.sh (edit freely; re-run add_author.sh to repair links).
RTAR_AUTHOR=$name
RTAR_AUTHOR_DIR=$dir
RTAR_CLAUDE_CONFIG_DIR=$claude_cfg
RTAR_SSH_KEY=$ssh_key
CONF
mkdir -p "$claude_cfg"

# -- clone + branch
if [[ ! -d $dir/.git ]]; then
  src=$RTAR_REPO_URL_HTTPS
  # Until the vendored base has been pushed to GitHub, clone from the local staging repo instead.
  if ! GIT_TERMINAL_PROMPT=0 git ls-remote --exit-code --heads "$RTAR_REPO_URL_HTTPS" upstream >/dev/null 2>&1; then
    src=$RTAR_SHARED/repo-main
    rtar_warn "GitHub has no 'upstream' branch yet — cloning from the local staging repo $src"
  fi
  rtar_log "cloning $src -> $dir"
  git clone -q "$src" "$dir"
  git -C "$dir" fetch -q origin '+refs/heads/*:refs/remotes/origin/*'
fi
git -C "$dir" remote set-url origin "$RTAR_REPO_URL_SSH"
git -C "$dir" config core.sshCommand "ssh -i $HOME/.ssh/rtar/$ssh_key -o IdentitiesOnly=yes -o UserKnownHostsFile=$HOME/.ssh/rtar/known_hosts -o StrictHostKeyChecking=yes"
git -C "$dir" config push.autoSetupRemote true
git -C "$dir" config pull.ff only
git -C "$dir" config user.useConfigOnly true      # both authors share the root account: never guess an identity
[[ -n $git_name  ]] && git -C "$dir" config user.name  "$git_name"
[[ -n $git_email ]] && git -C "$dir" config user.email "$git_email"
if git -C "$dir" show-ref -q --verify "refs/heads/$name"; then
  [[ $(git -C "$dir" branch --show-current) == "$name" ]] || rtar_warn "$dir is on branch '$(git -C "$dir" branch --show-current)', not '$name' (left as is)"
elif git -C "$dir" show-ref -q --verify "refs/remotes/origin/$name"; then
  git -C "$dir" checkout -q -b "$name" --track "origin/$name"
else
  git -C "$dir" checkout -q -b "$name" origin/main
  git -C "$dir" config "branch.$name.remote" origin
  git -C "$dir" config "branch.$name.merge" "refs/heads/$name"
fi
for b in main upstream; do     # local copies of the shared branches, for `git merge main`
  git -C "$dir" show-ref -q --verify "refs/heads/$b" || git -C "$dir" branch -q --track "$b" "origin/$b" 2>/dev/null || true
done

# -- shared resources linked into the author's RoboDojo
rd=$dir/RoboDojo
[[ -d $rd/XPolicyLab ]] || rtar_die "$rd has no vendored RoboDojo/XPolicyLab (run tools/vendor_upstream.sh on main first)"
mkdir -p "$rd/third_party" "$dir/envs"
ln -sfn "$RTAR_ASSETS" "$rd/Assets"
ln -sfn "$RTAR_THIRD_PARTY/IsaacLab" "$rd/third_party/IsaacLab"
ln -sfn "$RTAR_THIRD_PARTY/curobo" "$rd/third_party/curobo"

# -- personal environments (on /workspace: they survive restarts; ~50 files/s, so creation is slow)
[[ -f $RTAR_READY ]] || rtar_die "shared env $RTAR_ENV is not ready — run: bash $RTAR_SETUP/bootstrap.sh   then re-run add_author.sh"
base_py=$("$RTAR_ENV/bin/python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
make_venv() {   # make_venv <dir> <prompt> [extra venv args]
  local v=$1 prompt=$2 have old; shift 2
  # A venv belongs to one Python version. When the shared env moves to another one (as it did from
  # Isaac Sim 5.1 / Python 3.11 to Isaac Sim 6.1 / Python 3.12) the old venv cannot be used any more:
  # keep it aside, so that its package list stays readable, and build a new one.
  have=$(sed -n 's/^version *= *\([0-9]*\.[0-9]*\).*/\1/p' "$v/pyvenv.cfg" 2>/dev/null || true)
  if [[ -n $have && $have != "$base_py" ]]; then
    old=$(dirname "$v")/.old/$(basename "$v").python$have
    rtar_warn "$v was built for Python $have; the shared env is now Python $base_py. Keeping the old one as $old and rebuilding."
    mkdir -p "$(dirname "$old")"; rm -rf "$old"; mv "$v" "$old"
  fi
  if [[ ! -x $v/bin/python || ! -f $v/pyvenv.cfg ]]; then
    rtar_log "creating $v (about a minute on the network volume)"
    "$RTAR_ENV/bin/python" -m venv --prompt "$prompt" "$@" "$v"
  fi
  mkdir -p "$v/conda-meta" && : >> "$v/conda-meta/history"     # lets `conda activate <name|path>` accept it
}
# 1) simulator / eval-client env: thin overlay on the shared Isaac Sim env
sim=$dir/envs/RoboDojo
make_venv "$sim" "$name" --system-site-packages
[[ -L $rd/.venv || ! -e $rd/.venv ]] || rtar_die "$rd/.venv exists and is not a link — move it away and re-run"
ln -sfn ../envs/RoboDojo "$rd/.venv"                          # upstream's `uv` convention: <RoboDojo>/.venv
req=$dir/tools/requirements-agent.txt
if [[ -f $req ]]; then
  want=$(sha256sum "$req" | cut -d' ' -f1)
  if [[ $(cat "$sim/.rtar-agent-reqs" 2>/dev/null || true) != "$want" ]]; then
    rtar_log "installing LLM-agent client packages into envs/RoboDojo: $(grep -v '^[[:space:]]*#' "$req" | xargs)"
    "$sim/bin/python" -m pip install -q -r "$req"
    echo "$want" > "$sim/.rtar-agent-reqs"
  fi
fi
# 2) policy-server env: kept apart from the simulator env, as upstream does (a policy's own packages
#    must never be able to break the simulator)
pol=$dir/envs/policy
make_venv "$pol" "$name-policy"
[[ -L $rd/XPolicyLab/.venv || ! -e $rd/XPolicyLab/.venv ]] || rtar_die "$rd/XPolicyLab/.venv exists and is not a link — move it away and re-run"
ln -sfn ../../envs/policy "$rd/XPolicyLab/.venv"              # harnesses that want "<dir>/.venv/bin/python"
if [[ ! -f $pol/.rtar-xpolicylab ]]; then
  rtar_log "installing XPolicyLab (editable: your own copy) into envs/policy"
  "$pol/bin/python" -m pip install -q -e "$rd/XPolicyLab"
  touch "$pol/.rtar-xpolicylab"
fi

# -- personal API keys
if [[ ! -f $dir/.env ]]; then
  cat > "$dir/.env" <<'ENVEOF'
# Personal API keys and agent settings: git-ignored, never commit. Loaded by `with-keys <command>`
# and by `shell-<you>`. They are deliberately NOT loaded into Claude Code's own environment
# (see /workspace/README.md).
#
# The stock LLM agent (RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF) cannot reach a model with
# its own defaults: they point at an address inside its authors' company network. It needs an
# endpoint that speaks the OpenAI Responses API, the name of the variable that holds the key, and
# the key. Remove the leading # and fill in (the values shown are examples):
#L4_INSPECT_BASE_URL=https://api.openai.com/v1
#L4_INSPECT_API_KEY_ENV=OPENAI_API_KEY
#OPENAI_API_KEY=
# The model, if it is not the agent's default (gpt-6-astra):
#L4_INSPECT_MODEL=
#
# Keys for your own code:
#ANTHROPIC_API_KEY=
ENVEOF
fi

# -- launchers
ln -sfn rtar-claude "$RTAR_SETUP/bin/claude-$name"
ln -sfn rtar-shell  "$RTAR_SETUP/bin/shell-$name"

rtar_log "author '$name' is ready:"
echo "    directory : $dir   (branch $(git -C "$dir" branch --show-current))"
echo "    Claude    : claude-$name        (config: $claude_cfg)"
echo "    shell     : shell-$name"
echo "    SSH key   : $(cat "$RTAR_SETUP/ssh/$ssh_key.pub")"
if [[ -z $(git -C "$dir" config user.email || true) ]]; then
  echo "    git identity not set yet (needed before the first commit):"
  echo "        git -C $dir config user.name \"Your Name\"; git -C $dir config user.email you@example.com"
fi
