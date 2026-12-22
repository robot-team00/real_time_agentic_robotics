#!/usr/bin/env bash
# One paid agent episode with a named real-time variant, logged under runs/rt-<task>-<name>-<time>/.
#   tools/run_rt_episode.sh <name> <task> [VAR=value ...]
# The planner is Fable 5.2 unless L4_INSPECT_PLANNER is given. Calls the real Claude API.
set -uo pipefail
: "${RTAR_AUTHOR_DIR:?run this inside claude-<you> or shell-<you>}"
name=$1; task=$2; shift 2
status=$(rtar-sim-status) || { echo "rtar-sim-status failed" >&2; exit 1; }
if grep -q "running for\|starting" <<< "$status"; then
    echo "a simulation is listed by rtar-sim-status: not starting" >&2
    exit 75
fi
out="$RTAR_AUTHOR_DIR/runs/rt-$task-$name-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$out"
{ git -C "$RTAR_AUTHOR_DIR" rev-parse HEAD; git -C "$RTAR_AUTHOR_DIR" status --short; } > "$out/commit.txt"
git -C "$RTAR_AUTHOR_DIR" diff > "$out/worktree.diff"
# Untracked files are not in the diff: keep them too, so the run records the code that ran.
(cd "$RTAR_AUTHOR_DIR" && git ls-files -o --exclude-standard -z -- tools RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF \
    | tar --null -T - -czf "$out/untracked.tgz" 2>/dev/null)
printf '%s\n' "$@" > "$out/variant.env"
run_id=$(date -u +%Y%m%dT%H%M%SZ)
cd "$ROBODOJO_ROOT/XPolicyLab"
date -u +%s > "$out/start_unix"
env L4_INSPECT_PLANNER="${L4_INSPECT_PLANNER:-fable}" \
    L4_INSPECT_MAX_LLM_CALLS="${L4_INSPECT_MAX_LLM_CALLS:-60}" \
    "$@" EVAL_NUM=1 ROBODOJO_MAX_BASH_RETRIES=1 ROBODOJO_RUN_ID="$run_id" \
    with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh RoboDojo "$task" no-checkpoint arx_x5 joint 0 0 0 \
    "$ROBODOJO_ROOT/XPolicyLab" RoboDojo > "$out/eval.log" 2>&1
rc=$?
date -u +%s > "$out/end_unix"
echo "exit=$rc" > "$out/exit_code"
transcript="$RTAR_AUTHOR_DIR/agent_traces/$run_id/layout-0/l4_inspect_transcript.json"
echo "$transcript" > "$out/transcript_path"
echo "exit=$rc wall=$(( $(cat "$out/end_unix") - $(cat "$out/start_unix") ))s out=$out"
grep -a "InfrastructureFailure\|unhandled exception\|Success nums" "$out/eval.log" | tail -3 | cut -c1-400
[[ -f "$transcript" ]] && python "$RTAR_AUTHOR_DIR/tools/analyze_transcript.py" "$transcript" --log "$out/eval.log" --json "$out/summary.json"
rtar-sim-status | sed -n 1,3p
exit $rc
