#!/usr/bin/env bash
# Save / restore the local simulation environment (/opt/rtar) as one big file on /workspace.
# The network volume does ~950 MB/s on big files but only ~50 small files/s, and Isaac Sim is
# ~300k small files, so the environment runs from local disk and is persisted as a tar.zst.
#
#   bash /workspace/setup/env_snapshot.sh save      after changing the SHARED env (pip install into it)
#   bash /workspace/setup/env_snapshot.sh restore   done automatically by bootstrap.sh after a restart
#   bash /workspace/setup/env_snapshot.sh list
set -euo pipefail
source /workspace/setup/lib.sh
KEEP=${RTAR_SNAPSHOTS_KEEP:-2}
mkdir -p "$RTAR_SNAP_DIR"

case ${1:-} in
  save)
    [[ -f $RTAR_READY ]] || rtar_die "$RTAR_LOCAL is not complete (no .ready) — nothing to save"
    name=rtar-env-$(date -u +%Y%m%d-%H%M%S).tar.zst
    rtar_log "saving $RTAR_LOCAL -> $RTAR_SNAP_DIR/$name (a few minutes) ..."
    t0=$SECONDS
    base=$(basename "$RTAR_LOCAL")
    rm -f "$RTAR_SNAP_DIR"/*.partial
    set +e
    tar -C "$(dirname "$RTAR_LOCAL")" --exclude="$base/miniforge3/pkgs" --exclude="$base/.ready" \
        --exclude="$base/.restored_from" --exclude='*/isaacsim/kit/logs/*' --exclude='*.dmp' \
        -cf - "$base" | zstd -T0 -3 -q -o "$RTAR_SNAP_DIR/$name.partial"
    st=("${PIPESTATUS[@]}")
    set -e
    # tar exits 1 when a file changed while it was read (e.g. a simulation was writing its cache): fine.
    (( st[0] <= 1 && st[1] == 0 )) || rtar_die "snapshot failed (tar=${st[0]} zstd=${st[1]})"
    zstd -t -q "$RTAR_SNAP_DIR/$name.partial" || rtar_die "snapshot did not verify — keeping the previous one"
    mv "$RTAR_SNAP_DIR/$name.partial" "$RTAR_SNAP_DIR/$name"
    echo "$name" > "$RTAR_SNAP_DIR/CURRENT"
    cp -f "$RTAR_LOCAL/pip-freeze.txt" "$RTAR_SNAP_DIR/${name%.tar.zst}.pip-freeze.txt" 2>/dev/null || true
    # keep only the newest $KEEP snapshots
    ls -1t "$RTAR_SNAP_DIR"/rtar-env-*.tar.zst | tail -n +$((KEEP + 1)) | while read -r old; do
      rtar_log "pruning old snapshot $(basename "$old")"; rm -f "$old" "${old%.tar.zst}.pip-freeze.txt"
    done
    rtar_log "saved $(du -h "$RTAR_SNAP_DIR/$name" | cut -f1) in $((SECONDS - t0))s"
    ;;
  restore)
    cur=$(cat "$RTAR_SNAP_DIR/CURRENT" 2>/dev/null) || rtar_die "no snapshot recorded in $RTAR_SNAP_DIR/CURRENT"
    [[ -f $RTAR_SNAP_DIR/$cur ]] || rtar_die "snapshot file missing: $RTAR_SNAP_DIR/$cur"
    if [[ -f $RTAR_READY && ${2:-} != --force ]]; then rtar_log "$RTAR_LOCAL already present (use: restore --force)"; exit 0; fi
    rtar_log "restoring $cur -> $RTAR_LOCAL (about 3 minutes) ..."
    t0=$SECONDS
    rm -rf "$RTAR_LOCAL"; mkdir -p "$(dirname "$RTAR_LOCAL")"
    base=$(basename "$RTAR_LOCAL")
    # .ready is never taken from the archive: it is written below, only after a complete extraction,
    # so an interrupted restore can never look finished.
    if rtar_have pv && [[ -t 2 ]]; then
      pv -f -i 10 "$RTAR_SNAP_DIR/$cur" | zstd -dc -T0 | tar -C "$(dirname "$RTAR_LOCAL")" --exclude="$base/.ready" -xf -
    else
      zstd -dc -T0 "$RTAR_SNAP_DIR/$cur" | tar -C "$(dirname "$RTAR_LOCAL")" --exclude="$base/.ready" -xf -
    fi
    [[ -x $RTAR_ENV/bin/python && -f $RTAR_LOCAL/VERSIONS ]] || rtar_die "restore finished but $RTAR_ENV is incomplete — snapshot is damaged"
    echo "$cur" > "$RTAR_LOCAL/.restored_from"
    touch "$RTAR_READY"
    rtar_log "restored in $((SECONDS - t0))s"
    ;;
  list)
    echo "current: $(cat "$RTAR_SNAP_DIR/CURRENT" 2>/dev/null || echo none)"; ls -lh "$RTAR_SNAP_DIR"/rtar-env-*.tar.zst 2>/dev/null || true ;;
  *) rtar_die "usage: env_snapshot.sh save|restore [--force]|list" ;;
esac
