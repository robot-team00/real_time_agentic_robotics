#!/usr/bin/env bash
# Build the SHARED simulation environment on local disk (/opt/rtar):
#   Miniforge + conda env "RoboDojo" (Python 3.12) + Isaac Sim 6.1 + PyTorch 2.11 (CUDA 13)
#   + IsaacLab (RoboDojo's fork, with the Isaac Sim 6.1 compatibility patch) + cuRobo
# It follows the install recipe of RoboDojo pull request 74 (isaacsim61/pr74/install.sh): the same
# packages and the same pins (isaacsim61/pr74/constraints.txt), but installs to /opt/rtar so that the
# result can be snapshotted to /workspace. Why Isaac Sim 6.1 and not RoboDojo's official 5.1: see
# "Isaac Sim version" in /workspace/README.md. The 5.1 recipe is in git at tag setup-isaacsim-5.1.
#
# Normally you never run this: bootstrap.sh restores /opt/rtar from the latest snapshot in ~3 minutes.
# Run it only to rebuild from scratch:   bash /workspace/setup/build_base_env.sh [--from <step>]
# Finished steps are remembered in /opt/rtar/.build/ and skipped on re-run.
set -euo pipefail
source /workspace/setup/lib.sh

export PIP_USER=0 PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export OMNI_KIT_ACCEPT_EULA=YES TERM=xterm-256color
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV PIP_BREAK_SYSTEM_PACKAGES

PYTHON_VERSION=3.12
ISAACSIM_VERSION=6.1.0
# The compatibility patch was written against exactly these revisions of RoboDojo's forks.
ISAACLAB_REV=afca7b09d60d8beb9c1cb28b43066499940b969b
CUROBO_REV=895c6517243f8cb091c73c018c8167192d39599a
PORT_DIR=$RTAR_SETUP/isaacsim61
CONSTRAINTS=$PORT_DIR/pr74/constraints.txt
ISAACLAB_PATCH=$PORT_DIR/pr74/isaaclab61.patch
ENGINE_PINS=$RTAR_LOCAL/isaacsim-engine-pins.txt

STEPS=(apt miniforge sources isaacsim deps editable verify)
MARK=$RTAR_LOCAL/.build
mkdir -p "$MARK" "$RTAR_THIRD_PARTY" "$RTAR_LOG_DIR"

PY=$RTAR_ENV/bin/python
pip_install() { "$PY" -m pip install "$@"; }

step_apt() { bash "$RTAR_SETUP/bootstrap.sh" --apt-only; }

step_miniforge() {
  if [[ ! -x $RTAR_CONDA/bin/conda ]]; then
    local inst=/tmp/miniforge.sh
    curl -fsSL -o "$inst" https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
    bash "$inst" -b -p "$RTAR_CONDA"; rm -f "$inst"
  fi
  # Installation-level config: travels with the snapshot (no ~/.condarc needed after a restart).
  cat > "$RTAR_CONDA/.condarc" <<'RC'
channels: [conda-forge]
auto_activate_base: false
always_yes: true
changeps1: true
RC
  [[ -x $PY ]] || "$RTAR_CONDA/bin/conda" create -n "$RTAR_ENV_NAME" "python=$PYTHON_VERSION" -y
  "$PY" --version
  "$PY" -c "import sys; sys.exit(0 if '%d.%d' % sys.version_info[:2] == '$PYTHON_VERSION' else 1)" \
    || rtar_die "$RTAR_ENV is not Python $PYTHON_VERSION (an older environment?) — remove it and run again"
}

step_sources() {
  # The forks RoboDojo's .gitmodules points at, at the revisions the patch was written for.
  local name url rev
  for name in IsaacLab curobo; do
    url=https://github.com/yuechen0614/$name.git
    [[ -d $RTAR_THIRD_PARTY/$name/.git ]] || git clone --branch main "$url" "$RTAR_THIRD_PARTY/$name"
  done
  rev=$(git -C "$RTAR_THIRD_PARTY/curobo" rev-parse HEAD)
  if [[ $rev != "$CUROBO_REV" ]]; then
    git -C "$RTAR_THIRD_PARTY/curobo" fetch -q origin "$CUROBO_REV"
    git -C "$RTAR_THIRD_PARTY/curobo" checkout -q --detach "$CUROBO_REV"
  fi
  # IsaacLab: pinned revision + the Isaac Sim 6.1 patch, kept as ONE local commit so that
  # `git status` stays clean and `git log -1` says what this checkout is.
  local lab=$RTAR_THIRD_PARTY/IsaacLab
  if git -C "$lab" log -1 --format=%s | grep -q '^Isaac Sim 6.1 compatibility patch'; then
    rtar_log "IsaacLab already carries the Isaac Sim 6.1 patch"
  else
    rev=$(git -C "$lab" rev-parse HEAD)
    if [[ $rev != "$ISAACLAB_REV" ]]; then
      git -C "$lab" fetch -q origin "$ISAACLAB_REV"
      git -C "$lab" checkout -q --detach "$ISAACLAB_REV"
    fi
    [[ -z $(git -C "$lab" status --porcelain) ]] || rtar_die "$lab has local changes — clean it before patching"
    git -C "$lab" apply --check "$ISAACLAB_PATCH" || rtar_die "$ISAACLAB_PATCH does not apply to IsaacLab $ISAACLAB_REV"
    git -C "$lab" checkout -q -B rtar-isaacsim61
    git -C "$lab" apply "$ISAACLAB_PATCH"
    git -C "$lab" add -A
    git -C "$lab" -c user.name="rtar setup" -c user.email="noreply@example.invalid" commit -q \
      -m "Isaac Sim 6.1 compatibility patch (RoboDojo pull request 74, isaaclab61.patch)" \
      -m "Applied by /workspace/setup/build_base_env.sh on top of $ISAACLAB_REV."
  fi
  mkdir -p "$RTAR_UPSTREAM"
  for name in robodojo-benchmark/RoboDojo XPolicyLab/XPolicyLab; do
    local bare=$RTAR_UPSTREAM/${name##*/}.git
    [[ -d $bare ]] || git clone --bare --depth 1 --branch main "https://github.com/$name.git" "$bare"
  done
}

step_isaacsim() {
  pip_install --upgrade pip
  pip_install -c "$CONSTRAINTS" "isaacsim[all,extscache]==$ISAACSIM_VERSION" --extra-index-url https://pypi.nvidia.com
  "$PY" -m pip freeze > "$ENGINE_PINS"
}

step_deps() {
  # Everything RoboDojo, IsaacLab and cuRobo import, at the pinned versions (PyTorch comes in here).
  pip_install -c "$CONSTRAINTS" -c "$ENGINE_PINS" \
    setuptools wheel setuptools_scm omegaconf==2.3.0 hydra-core==1.3.2 transforms3d \
    msgpack-numpy shapely imageio-ffmpeg gymnasium==1.2.1 prettytable==3.3.0 einops \
    hidapi==0.14.0.post2 pyglet==1.5.31 transformers==4.57.6 h5py importlib_resources \
    numpy-quaternion viser yourdfpy 'cuda-core[cu13]' flatdict==4.0.0 pytest pytest-mock \
    junitparser flaky tensorboard rsl-rl-lib numba moviepy ipywidgets==8.1.5 tomli
  # Development tools from RoboDojo's scripts/requirements.txt that the list above does not bring.
  pip_install -c "$CONSTRAINTS" -c "$ENGINE_PINS" "ruff>=0.11.7" "pre-commit>=4.2.0"
}

step_editable() {
  local lab=$RTAR_THIRD_PARTY/IsaacLab
  pip_install --no-deps --no-build-isolation \
    -e "$lab/source/isaaclab" \
    -e "$lab/source/isaaclab_assets" \
    -e "$lab/source/isaaclab_tasks" \
    -e "$lab/source/isaaclab_rl" \
    -e "$lab/source/isaaclab_mimic" \
    -e "$RTAR_THIRD_PARTY/curobo"
}

step_verify() {
  "$PY" -m pip check
  "$PY" - <<'PYEOF'
import importlib.metadata as md, torch
print("torch", torch.__version__, "cuda", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "-")
for p in ("isaacsim", "isaaclab", "nvidia-curobo", "numpy", "warp-lang", "pillow", "websockets"):
    try: print(f"{p:16s}", md.version(p))
    except Exception as e: print(f"{p:16s} MISSING ({e})")
import isaacsim, isaaclab  # noqa: F401  (import only; does not start Kit)
from curobo.motion_planner import MotionPlanner  # noqa: F401
print("imports OK")
PYEOF
  {
    echo "built_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "isaacsim=$("$PY" -c "import importlib.metadata as m; print(m.version('isaacsim'))")"
    echo "IsaacLab=$(git -C "$RTAR_THIRD_PARTY/IsaacLab" rev-parse HEAD) (= $ISAACLAB_REV + isaaclab61.patch)"
    echo "isaaclab61_patch_sha256=$(sha256sum "$ISAACLAB_PATCH" | cut -d' ' -f1)"
    echo "curobo=$(git -C "$RTAR_THIRD_PARTY/curobo" rev-parse HEAD)"
    echo "python=$("$PY" --version 2>&1)"
  } > "$RTAR_LOCAL/VERSIONS"
  "$PY" -m pip freeze > "$RTAR_LOCAL/pip-freeze.txt" 2>/dev/null || true
  "$RTAR_CONDA/bin/conda" clean -afy >/dev/null 2>&1 || true
  touch "$RTAR_READY"
}

from=""
[[ ${1:-} == --from ]] && { from=${2:?--from needs a step name}; }
if [[ -n $from ]]; then
  found=0
  for s in "${STEPS[@]}"; do [[ $s == "$from" ]] && found=1; [[ $found == 1 ]] && rm -f "$MARK/$s.done"; done
  [[ $found == 1 ]] || rtar_die "unknown step '$from' (steps: ${STEPS[*]})"
fi

for s in "${STEPS[@]}"; do
  if [[ -f $MARK/$s.done ]]; then rtar_log "step $s: already done, skipping"; continue; fi
  rtar_log "===== step $s: start ====="
  t0=$SECONDS
  "step_$s"
  date -u +%FT%TZ > "$MARK/$s.done"
  rtar_log "===== step $s: done in $((SECONDS - t0))s ====="
done
rtar_log "Base environment is built at $RTAR_LOCAL. Save it with: bash $RTAR_SETUP/env_snapshot.sh save"
