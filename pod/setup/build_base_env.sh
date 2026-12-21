#!/usr/bin/env bash
# Build the SHARED simulation environment on local disk (/opt/rtar):
#   Miniforge + conda env "RoboDojo" (Python 3.11) + PyTorch cu128 + Isaac Sim 5.1 + IsaacLab + cuRobo
# It follows RoboDojo's own scripts/install.sh step by step (same packages, same pins), but installs
# to /opt/rtar instead of $HOME/miniconda3 so the result can be snapshotted to /workspace.
#
# Normally you never run this: bootstrap.sh restores /opt/rtar from the latest snapshot in ~3 minutes.
# Run it only to rebuild from scratch:   bash /workspace/setup/build_base_env.sh [--from <step>]
# Finished steps are remembered in /opt/rtar/.build/ and skipped on re-run.
set -euo pipefail
source /workspace/setup/lib.sh

export PIP_USER=0 PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
export OMNI_KIT_ACCEPT_EULA=YES TERM=xterm-256color
export CUDA_HOME=/usr/local/cuda FORCE_CUDA=1 TORCH_CUDA_ARCH_LIST="7.0;7.5;8.0;8.6;8.9;9.0+PTX"
export PATH="/usr/local/cuda/bin:$PATH"

STEPS=(apt miniforge sources base_deps isaacsim isaaclab curobo verify)
MARK=$RTAR_LOCAL/.build
mkdir -p "$MARK" "$RTAR_THIRD_PARTY" "$RTAR_LOG_DIR"

PY=$RTAR_ENV/bin/python
pip_install() { "$PY" -m pip install "$@"; }

# Versions Isaac Sim 5.1 needs; RoboDojo re-applies them after every step that could move them.
pin_runtime_deps() {
  pip_install "numpy==1.26.0" "packaging==23.0" "typing_extensions==4.12.2" "filelock==3.13.1" \
    "websockets==12.0" "click==8.1.7" "psutil==5.9.8" "wheel==0.45.1" "starlette==0.45.3" \
    "scipy==1.15.3" "warp-lang==1.11.0" "onnx>=1.18,<1.22" "ipython<9" "virtualenv==20.30.0"
  "$PY" -m pip uninstall -y python-discovery 2>/dev/null || true
}
ensure_torch_cuda_stack() {
  if ! "$PY" -m pip show torchaudio &>/dev/null; then
    pip_install torch==2.7.0 torchvision==0.22.0 torchaudio==2.7.0 --index-url https://download.pytorch.org/whl/cu128
  fi
}
activate_env() {
  # shellcheck disable=SC1091
  source "$RTAR_CONDA/etc/profile.d/conda.sh"
  set +u; conda activate "$RTAR_ENV_NAME"; set -u
}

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
  [[ -x $PY ]] || "$RTAR_CONDA/bin/conda" create -n "$RTAR_ENV_NAME" python=3.11 -y
  "$PY" --version
}

step_sources() {
  # Same forks RoboDojo's .gitmodules points at; install.sh takes the tip of their main branches.
  local name url
  for name in IsaacLab curobo; do
    url=https://github.com/yuechen0614/$name.git
    if [[ ! -d $RTAR_THIRD_PARTY/$name/.git ]]; then
      git clone --branch main "$url" "$RTAR_THIRD_PARTY/$name"
    fi
  done
  mkdir -p "$RTAR_UPSTREAM"
  for name in robodojo-benchmark/RoboDojo XPolicyLab/XPolicyLab; do
    local bare=$RTAR_UPSTREAM/${name##*/}.git
    [[ -d $bare ]] || git clone --bare --depth 1 --branch main "https://github.com/$name.git" "$bare"
  done
}

step_base_deps() {
  pip_install --upgrade pip
  local req=/tmp/robodojo-requirements.txt
  git -C "$RTAR_UPSTREAM/RoboDojo.git" show HEAD:scripts/requirements.txt > "$req"
  pip_install -r "$req"
  pip_install opencv-python-headless==4.11.0.86 pillow matplotlib "scipy==1.15.3" scikit-learn
  pip_install numpy==1.26.0
}

step_isaacsim() {
  pip_install "numpy==1.26.0" "typing_extensions==4.12.2" "filelock==3.13.1"
  pip_install torch==2.7.0 torchvision==0.22.0 torchaudio==2.7.0 --index-url https://download.pytorch.org/whl/cu128
  pip_install "isaacsim[all,extscache]==5.1.0" --extra-index-url https://pypi.nvidia.com
  pin_runtime_deps
}

step_isaaclab() {
  activate_env
  ( cd "$RTAR_THIRD_PARTY/IsaacLab" && ./isaaclab.sh --install "${ISAACLAB_RL_FRAMEWORK:-none}" )
  ensure_torch_cuda_stack
  pin_runtime_deps
}

step_curobo() {
  activate_env
  local c=/tmp/rtar-isaac-constraints.txt
  cat > "$c" <<'CONS'
numpy==1.26.0
packaging==23.0
typing_extensions==4.12.2
filelock==3.13.1
websockets==12.0
scipy==1.15.3
warp-lang==1.11.0
click==8.1.7
psutil==5.9.8
wheel==0.45.1
starlette==0.45.3
stable-baselines3<2.8
onnx>=1.18,<1.22
ipython<9
virtualenv==20.30.0
CONS
  "$PY" -m pip uninstall -y nvidia-curobo curobo 2>/dev/null || true
  ( cd "$RTAR_THIRD_PARTY/curobo" && pip_install -e ".[cu12]" --no-build-isolation --constraint "$c" )
  pin_runtime_deps
}

step_verify() {
  activate_env
  python - <<'PYEOF'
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
    echo "IsaacLab=$(git -C "$RTAR_THIRD_PARTY/IsaacLab" rev-parse HEAD)"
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
