#!/usr/bin/env bash
# Can this pod run RoboDojo's simulator?    rtar-simcheck [--no-render]
#
# Run it once on every NEW pod (a different host can have a different NVIDIA driver):
#   1. shows the GPU, driver, RAM and CPU the container really has
#   2. physics test: Omniverse Kit + GPU PhysX, no renderer        (~1 minute)
#   3. render test : Kit with the RTX renderer, as RoboDojo starts it
#                    (first start on a new host compiles shaders: can take several minutes)
# Exit code 0 = everything passed.
set -uo pipefail
source /workspace/setup/lib.sh
render=1; [[ ${1:-} == --no-render ]] && render=0
[[ -f $RTAR_READY ]] || rtar_die "shared env is not ready — run: bash $RTAR_SETUP/bootstrap.sh"
stamp=$(date -u +%Y%m%d-%H%M%S); mkdir -p "$RTAR_LOG_DIR"
row() { printf '  %-18s %s\n' "$1" "$2"; }
fail=0

echo "== hardware (as this container sees it) =="
gpu=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1 || true)
drv=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1 || true)
mem=$(cat /sys/fs/cgroup/memory.max 2>/dev/null || echo max)
if [[ $mem == max ]]; then mem_gb=$(awk '/MemTotal/{printf "%.0f", $2/1e6}' /proc/meminfo); else mem_gb=$(awk -v m="$mem" 'BEGIN{printf "%.0f", m/1e9}'); fi
read -r cq cp < /sys/fs/cgroup/cpu.max 2>/dev/null || { cq=max; cp=100000; }
if [[ $cq == max ]]; then cpus=$(nproc); else cpus=$(awk -v q="$cq" -v p="$cp" 'BEGIN{printf "%.1f", q/p}'); fi
row "GPU" "${gpu:-NOT FOUND}"
row "NVIDIA driver" "${drv:-NOT FOUND}"
row "RAM limit" "${mem_gb} GB"
row "CPU limit" "${cpus} cores"
row "local disk free" "$(df -h --output=avail / | tail -1 | xargs)"
# Which Isaac Sim is installed decides which host drivers work (VERSIONS is written by build_base_env.sh;
# the Isaac Sim 5.1 environment of git tag setup-isaacsim-5.1 has no "isaacsim=" line in it).
sim_ver=$(sed -n 's/^isaacsim=//p' "$RTAR_LOCAL/VERSIONS" 2>/dev/null | head -1)
row "Isaac Sim" "${sim_ver:-5.1 (environment built before the move to 6.1)}"
sim_major=${sim_ver%%.*}; [[ $sim_major =~ ^[0-9]+$ ]] || sim_major=5
major=${drv%%.*}
if [[ -z $drv ]]; then
  echo "  !! no NVIDIA GPU visible"; fail=1
elif (( sim_major >= 6 )); then
  if (( major >= 595 )); then
    echo "  ok driver $drv is on the branch this Isaac Sim 6.1 environment was validated on (595)"
  else
    echo "  ?? driver $drv is older than the 595 branch this Isaac Sim 6.1 environment was validated on."
    echo "     It has not been tried; the render test below shows what really happens here."
  fi
elif (( major >= 590 )); then
  echo "  !! driver $drv: Isaac Sim 5.1's renderer is known to crash at start-up on the 59x branch (and"
  echo "     nothing newer was validated for it). NVIDIA tested 5.1 on 580.65.06. The driver belongs to the"
  echo "     host, so the fix is a host on driver 580: 'rtar-runpod-hosts' shows whether RunPod has any"
  echo "     (deploy those with Additional filters > CUDA Versions > 13.0). The render test below shows"
  echo "     what really happens here."
elif (( major < 535 )); then
  echo "  !! driver $drv is older than Isaac Sim 5.1 supports (535.161 or newer)"
else
  echo "  ok driver $drv is in the range Isaac Sim 5.1 was released for (tested by NVIDIA on 580.65.06)"
fi
(( mem_gb >= 31 )) || echo "  !! ${mem_gb} GB RAM is below Isaac Sim's stated minimum of 32 GB (64 GB recommended)"
# A simulation that is already running takes GPU memory and CPU time: a failure or a slow start
# below may then come from it and not from the pod.
busy=$(python3 "$RTAR_SETUP/simguard.py" 2>/dev/null | grep -a '   pid ' || true)
if [[ -n $busy ]]; then
  echo "  !! a simulation is already running here; a failure or a slow start below may be caused by it:"
  echo "$busy" | sed 's/^/   /'
fi

export OMNI_KIT_ACCEPT_EULA=YES PYTHONNOUSERSITE=1 PIP_USER=0 TERM=${TERM:-xterm} RTAR_ISAACLAB=$RTAR_THIRD_PARTY/IsaacLab
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV
for icd in /etc/vulkan/icd.d/nvidia_icd.json /usr/share/vulkan/icd.d/nvidia_icd.json; do
  [[ -f $icd ]] && { export VK_ICD_FILENAMES=$icd VK_DRIVER_FILES=$icd; break; }
done
[[ -n ${VK_ICD_FILENAMES:-} ]] || echo "  !! no NVIDIA Vulkan driver manifest found (nvidia_icd.json) — the renderer cannot start without it"

run_step() {   # run_step <name> <script> <timeout-seconds> <success marker>
  local name=$1 script=$2 limit=$3 marker=$4 log=$RTAR_LOG_DIR/simcheck-$stamp-$1.log rc t0=$SECONDS
  echo; echo "== $name test (log: $log) =="
  # (the brace group only hides bash's own "Segmentation fault" job message; the verdict is printed below)
  { ( cd /tmp && timeout --signal=KILL "$limit" "$RTAR_ENV/bin/python" -u "$RTAR_SETUP/simcheck/$script" ) > "$log" 2>&1; } 2>/dev/null
  rc=$?
  grep -a '^\[simcheck\]' "$log" | sed 's/^/  /'
  if grep -aq "^\[simcheck\] $marker" "$log"; then
    echo "  PASS ($((SECONDS - t0))s)"; return 0
  fi
  case $rc in
    139) echo "  FAIL: the process crashed with a segmentation fault (exit 139) after $((SECONDS - t0))s" ;;
    137) echo "  FAIL: no result within ${limit}s (killed), or the pod ran out of memory" ;;
    *)   echo "  FAIL: exit code $rc after $((SECONDS - t0))s" ;;
  esac
  grep -a -m3 -E 'Crash detected|crash\] 00[0-4]:|Traceback|Error:' "$log" | cut -c1-200 | sed 's/^/    /'
  return 1
}

run_step physics physics.py 900 PHYSICS_OK || fail=1
if (( render )); then
  run_step render render.py 2400 RENDER_OK || fail=1
fi

echo
if (( fail )); then
  echo "RESULT: this pod can NOT run RoboDojo evaluations as it is (see above and /workspace/README.md)."
else
  echo "RESULT: OK — Isaac Sim starts on this pod. Next, one real episode from your author shell:"
  echo "  cd \$ROBODOJO_ROOT && bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy \\"
  echo "      --task stack_bowls --ckpt demo --policy-env policy --eval-num 1 --action-type joint"
fi
exit $fail
