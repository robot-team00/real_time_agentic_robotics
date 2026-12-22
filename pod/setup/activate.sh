# shellcheck shell=bash
# Put ONE author's environment into the current shell:   source /workspace/setup/activate.sh <author> [--with-keys]
#
# Sets up, in this order of precedence on PATH:
#   1. <author>/envs/RoboDojo       personal overlay venv (on /workspace, persistent): `pip install` lands HERE
#   2. /opt/rtar/.../envs/RoboDojo  shared Isaac Sim 6.1 env (local disk, restored from snapshot after restart)
#   3. conda itself (so RoboDojo's scripts can `conda activate RoboDojo` / `conda activate policy`)
#
# --with-keys also exports the author's API keys from <author>/.env. The claude-<author> launcher
# does NOT pass it on purpose: an ANTHROPIC_API_KEY in Claude Code's own environment would switch
# Claude Code from your subscription login to pay-per-use API billing. Use `with-keys <cmd>` instead.
source /workspace/setup/lib.sh

_rtar_name=${1:-${RTAR_AUTHOR:-}}
_rtar_keys=${2:-}
if [ -z "$_rtar_name" ] || [ ! -f "$RTAR_SETUP/authors/$_rtar_name.conf" ]; then
  echo "usage: source /workspace/setup/activate.sh <author> [--with-keys]" >&2
  echo "known authors: $(ls "$RTAR_SETUP/authors" 2>/dev/null | sed -n 's/\.conf$//p' | xargs)" >&2
  return 1 2>/dev/null || exit 1
fi

# Undo a previous activation in this shell (switching author, or re-sourcing).
if [ -n "${RTAR_PATH_ORIG:-}" ]; then PATH=$RTAR_PATH_ORIG; fi
export RTAR_PATH_ORIG=$PATH

# shellcheck disable=SC1090
source "$RTAR_SETUP/authors/$_rtar_name.conf"      # RTAR_AUTHOR, RTAR_AUTHOR_DIR, RTAR_CLAUDE_CONFIG_DIR, RTAR_SSH_KEY
export RTAR_AUTHOR RTAR_AUTHOR_DIR
export ROBODOJO_ROOT=$RTAR_AUTHOR_DIR/RoboDojo
export CLAUDE_CONFIG_DIR=$RTAR_CLAUDE_CONFIG_DIR

# --- records of the LLM agent ------------------------------------------------------------------
# XPolicyLab's agent harnesses write one transcript per episode: every model call with its latency
# and token counts, and what the robot did in between. Their own default is a directory under /tmp:
# both authors would write into the same one, and a pod restart wipes it. Keep it per author, on the
# volume. One run can still choose its own place:  L4_INSPECT_TRACE_DIR=<dir> bash .../eval.sh ...
export L4_INSPECT_TRACE_DIR=$RTAR_AUTHOR_DIR/agent_traces
# The harnesses can also save every camera frame as a JPEG next to the transcript, for a live
# viewer: three files per simulation step. On the network volume that costs about 90 ms per step
# (measured 2026-12-22: 25 ms per file), against about 125 ms for the step itself, and the same
# frames are already in the episode's videos. Off unless you set XPL_LIVE_FRAMES=1 yourself.
export XPL_LIVE_FRAMES=${XPL_LIVE_FRAMES:-0}

# --- Isaac Sim / Omniverse -------------------------------------------------------------------
export OMNI_KIT_ACCEPT_EULA=YES                                   # NVIDIA Omniverse license (required to start Kit)
# Exactly one Vulkan driver, the NVIDIA one (its manifest is mounted from the host; the path varies by host).
unset VK_ICD_FILENAMES VK_DRIVER_FILES
for _rtar_icd in /etc/vulkan/icd.d/nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json; do
  if [ -f "$_rtar_icd" ]; then export VK_ICD_FILENAMES=$_rtar_icd VK_DRIVER_FILES=$_rtar_icd; break; fi
done
unset _rtar_icd
export CUDA_HOME=/usr/local/cuda

# --- caches on the network volume (the pod template sets these; keep them if a shell lacks them)
export HF_HOME=${HF_HOME:-/workspace/.cache/huggingface/}
export PIP_CACHE_DIR=${PIP_CACHE_DIR:-/workspace/.cache/pip/}
export UV_CACHE_DIR=${UV_CACHE_DIR:-/workspace/.cache/uv/}

# --- python: two personal environments per author (both on /workspace, persistent) -----------------
#   RoboDojo = <author>/envs/RoboDojo   overlay venv on top of the shared Isaac Sim env in /opt/rtar:
#              the simulator and the eval client run here; `pip install` in this shell lands here
#   policy   = <author>/envs/policy     plain venv for XPolicyLab policy servers (upstream keeps the
#              policy's packages apart from the simulator's, and so do we)
# CONDA_ENVS_PATH makes these two NAMES resolve to YOUR environments, so upstream commands
# (`--eval-env RoboDojo --policy-env policy`, `conda activate RoboDojo`) work unchanged.
# Everything is exported statically (no `conda activate` call here), so it is valid even while
# the shared env is still being restored in the background after a pod restart.
export RTAR_ENVS=$RTAR_AUTHOR_DIR/envs
export RTAR_EVAL_ENV=$RTAR_ENVS/RoboDojo RTAR_POLICY_ENV=$RTAR_ENVS/policy
export CONDA_ENVS_PATH=$RTAR_ENVS
export CONDA_EXE=$RTAR_CONDA/bin/conda CONDA_PYTHON_EXE=$RTAR_CONDA/bin/python
export CONDA_PREFIX=$RTAR_EVAL_ENV CONDA_DEFAULT_ENV=RoboDojo CONDA_SHLVL=1 CONDA_PROMPT_MODIFIER=
export VIRTUAL_ENV=$RTAR_EVAL_ENV VIRTUAL_ENV_DISABLE_PROMPT=1
export PYTHONNOUSERSITE=1 PIP_USER=0
unset PYTHONHOME
PATH=$RTAR_EVAL_ENV/bin:$RTAR_ENV/bin:$RTAR_CONDA/condabin:$RTAR_SETUP/bin:/usr/local/cuda/bin:$PATH
export PATH
# `conda activate ...` as a shell function for interactive use and for sourced scripts
if [ -f "$RTAR_CONDA/etc/profile.d/conda.sh" ]; then
  # shellcheck disable=SC1091
  source "$RTAR_CONDA/etc/profile.d/conda.sh"
fi
hash -r 2>/dev/null || true

# --- API keys (opt-in) --------------------------------------------------------------------------
if [ "$_rtar_keys" = "--with-keys" ] && [ -f "$RTAR_AUTHOR_DIR/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "$RTAR_AUTHOR_DIR/.env"
  set +a
  # remember which variables came from .env so claude-<author> can remove them again
  RTAR_KEY_VARS=$(sed -n 's/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}\([A-Za-z_][A-Za-z0-9_]*\)=.*/\2/p' "$RTAR_AUTHOR_DIR/.env" | xargs)
  export RTAR_KEY_VARS
fi

if [ -n "${PS1:-}" ]; then
  case $PS1 in "($RTAR_AUTHOR) "*) ;; *) PS1="($RTAR_AUTHOR) ${PS1#\(*\) }" ;; esac
  [ -f "$RTAR_READY" ] || echo "[rtar] shared simulation env is not restored yet — run: bash /workspace/setup/bootstrap.sh" >&2
fi
unset _rtar_name _rtar_keys
