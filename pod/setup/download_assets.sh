#!/usr/bin/env bash
# Download the RoboDojo simulation assets (robots, objects, materials, layouts; ~41 GB, ~15k files)
# ONCE into /workspace/shared, where both authors' RoboDojo checkouts link to them (RoboDojo/Assets).
# Only the Assets/ folder of the Hugging Face dataset is fetched (not the 3.7 TB of data/ and ckpt/).
#
#   bash /workspace/setup/download_assets.sh [REVISION]     # default: the revision pinned below
# Re-running resumes / verifies; pass a newer commit sha (or "main") to update.
set -euo pipefail
source /workspace/setup/lib.sh
REV=${1:-7289160159f99f9a65d3dc56921b053e14676326}   # "RoboDojo Verified" assets, 2026-12-01
DEST=$RTAR_SHARED/robodojo-hf
mkdir -p "$DEST"
rtar_log "downloading RoboDojo-Benchmark/RoboDojo Assets/ @ ${REV:0:12} -> $DEST/Assets"
RTAR_DEST=$DEST RTAR_REV=$REV uv run --quiet --no-project --python 3.12 \
  --with "huggingface_hub>=0.34" --with hf_transfer --with hf_xet python - <<'PY'
import os
from huggingface_hub import snapshot_download
p = snapshot_download("RoboDojo-Benchmark/RoboDojo", repo_type="dataset", revision=os.environ["RTAR_REV"],
                      allow_patterns=["Assets/**"], local_dir=os.environ["RTAR_DEST"], max_workers=16)
print("snapshot at", p)
PY
for d in Robots Object Material Eval_Layout; do
  [[ -d $DEST/Assets/$d ]] || rtar_die "Assets/$d missing after download"
done
ln -sfn "$DEST/Assets" "$RTAR_ASSETS"
# RoboDojo reads Assets/Robots/<robot>/curobo.yml. Upstream generates these from curobo_tmp.yml with
# utils/update_embodiment_config_path.py, which bakes in the absolute path of the folder that holds
# Assets/. Generate them here with the shared path instead, so the same files are right for every
# checkout that links RoboDojo/Assets -> $RTAR_ASSETS. Do not run the upstream script in a checkout:
# it would rewrite these shared files with that checkout's path.
root=$(dirname "$RTAR_ASSETS"); n=0
while IFS= read -r tmpl; do
  sed -e "s|\${ASSETS_PATH}|$root|g" -e "s|\$ASSETS_PATH|$root|g" "$tmpl" > "${tmpl%_tmp.yml}.yml"
  n=$((n + 1))
done < <(find "$DEST/Assets/Robots" -name '*_tmp.yml')
(( n > 0 )) || rtar_die "no Assets/Robots/**/*_tmp.yml templates found"
rtar_log "generated $n robot config file(s) with ASSETS_PATH=$root"
echo "$REV" > "$DEST/ASSETS_REVISION"
rtar_log "assets ready: $RTAR_ASSETS -> $DEST/Assets ($(cat "$DEST/Assets/ASSET_VERSION.json" 2>/dev/null | tr -d '\n' | cut -c1-200))"
