# /workspace/setup/lib.sh — constants + helpers shared by every setup script (source me).
# Layout (see /workspace/README.md):
#   /workspace        network volume: persistent, fast for big files, SLOW for many small files
#   /opt/rtar         local disk: fast, WIPED on pod restart -> rebuilt from a snapshot by bootstrap.sh
RTAR_WS=/workspace
RTAR_SETUP=$RTAR_WS/setup
RTAR_SHARED=$RTAR_WS/shared
RTAR_AUTHORS=$RTAR_WS/authors
RTAR_CLAUDE=$RTAR_WS/claude

RTAR_LOCAL=/opt/rtar                              # local, restored from snapshot after every restart
RTAR_CONDA=$RTAR_LOCAL/miniforge3
RTAR_ENV_NAME=RoboDojo                            # name RoboDojo's own scripts expect
RTAR_ENV=$RTAR_CONDA/envs/$RTAR_ENV_NAME
RTAR_THIRD_PARTY=$RTAR_LOCAL/third_party          # IsaacLab + cuRobo sources (editable installs)
RTAR_READY=$RTAR_LOCAL/.ready                     # written when /opt/rtar is complete and usable

RTAR_SNAP_DIR=$RTAR_SHARED/env-snapshots          # tar.zst snapshots of /opt/rtar
RTAR_ASSETS=$RTAR_SHARED/Assets                   # RoboDojo assets (shared, symlinked into each RoboDojo)
RTAR_UPSTREAM=$RTAR_SHARED/upstream               # bare mirrors of upstream RoboDojo / XPolicyLab
RTAR_LOG_DIR=$RTAR_SETUP/logs
RTAR_REPO_URL_HTTPS=https://github.com/robot-team00/real_time_agentic_robotics.git
RTAR_REPO_URL_SSH=git@github.com:robot-team00/real_time_agentic_robotics.git

rtar_log()  { printf '\033[1;32m[rtar %s]\033[0m %s\n' "$(date +%H:%M:%S)" "$*"; }
rtar_warn() { printf '\033[1;33m[rtar %s] WARNING:\033[0m %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
rtar_die()  { printf '\033[1;31m[rtar %s] ERROR:\033[0m %s\n' "$(date +%H:%M:%S)" "$*" >&2; exit 1; }
rtar_have() { command -v "$1" >/dev/null 2>&1; }
