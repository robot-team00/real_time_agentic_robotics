#!/usr/bin/env bash
# One simulated agent episode against tools/fake_claude_api.py instead of the Claude API.
#
# No key, no cost, no model. The stand-in answers with a script (a few small moves, then
# give_up) and rejects what the Claude API would reject, so this run shows whether the agent,
# the planner, the simulator and the transcript still work together after a change, and whether
# the conversation the agent sends is still one the API accepts. It says nothing about what the
# model would do or how long it would take. Run it before a paid run.
#
#   tools/agent_offline_run.sh [task] [options of fake_claude_api.py]
#   tools/agent_offline_run.sh general_pickup --moves 5 --think-s 2
#
# OFFLINE_STANDIN=<file> starts another stand-in instead (tools/grasp_trials.py).
#
# Run it inside claude-<you> or shell-<you>. It starts the simulator, so the rule of the shared
# pod applies: one simulation at a time (rtar-sim-status).
set -euo pipefail

: "${RTAR_AUTHOR_DIR:?run this inside claude-<you> or shell-<you>}"
: "${ROBODOJO_ROOT:?ROBODOJO_ROOT is not set: run this inside claude-<you> or shell-<you>}"

task=general_pickup
if [[ $# -gt 0 && $1 != --* ]]; then
    task=$1
    shift
fi

out="$RTAR_AUTHOR_DIR/runs/offline-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$out"
port=$(python -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python "${OFFLINE_STANDIN:-$RTAR_AUTHOR_DIR/tools/fake_claude_api.py}" --port "$port" --log "$out/requests.jsonl" "$@" \
    > "$out/standin.log" 2>&1 &
standin=$!
trap 'kill "$standin" 2>/dev/null || true' EXIT
for _ in $(seq 50); do
    if grep -q "stand-in for the Claude Messages API" "$out/standin.log" 2>/dev/null; then
        break
    fi
    if ! kill -0 "$standin" 2>/dev/null; then
        cat "$out/standin.log" >&2
        exit 1
    fi
    sleep 0.2
done

cd "$ROBODOJO_ROOT/XPolicyLab"
set +e
# The placeholder takes the place of any real key in this command's environment, and the
# address is on this machine: nothing of this run can reach the Claude API.
EVAL_NUM="${EVAL_NUM:-1}" ROBODOJO_MAX_BASH_RETRIES=1 \
L4_INSPECT_PLANNER="${L4_INSPECT_PLANNER:-sonnet}" \
L4_INSPECT_BASE_URL="http://127.0.0.1:$port" \
L4_INSPECT_TRACE_DIR="$out/traces" \
L4_INSPECT_API_KEY_ENV=ANTHROPIC_API_KEY \
ANTHROPIC_API_KEY=offline-stand-in-not-a-key-000000 \
    bash policy/GPT_6_Astra_Direct_EEF/eval.sh RoboDojo "$task" no-checkpoint arx_x5 joint 0 0 0 \
    "$ROBODOJO_ROOT/XPolicyLab" RoboDojo > "$out/eval.log" 2>&1
rc=$?
set -e

if [[ ${L4_INSPECT_AUDIT_LOG:-0} == 1 ]]; then
    # The stand-in accepts only thinking blocks it issued itself, so the recorded
    # requests have to be asked again while it is still running.
    logs=()
    for log in "$out/traces"/*/layout-*/audit_requests.jsonl; do
        [[ -e $log ]] || continue
        logs+=("$log")
        L4_INSPECT_BASE_URL="http://127.0.0.1:$port" ANTHROPIC_API_KEY=offline-stand-in-not-a-key-000000 \
            python "$RTAR_AUTHOR_DIR/tools/audit_replay.py" "$log"
    done
    if ((${#logs[@]})); then
        python "$RTAR_AUTHOR_DIR/tools/audit_analyze.py" "${logs[@]}" --json "$out/audit.json"
    fi
fi

echo "eval.sh exit code: $rc (0 does not mean that the episode ran: read the transcript)"
echo "log:         $out/eval.log"
echo "requests:    $out/requests.jsonl ($(wc -l < "$out/requests.jsonl" 2>/dev/null || echo 0) seen by the stand-in)"
newest=$(ls -t "$out/traces"/*/layout-*/l4_inspect_transcript.json 2>/dev/null | head -1 || true)
echo "transcript:  ${newest:-none found under $out/traces}"
exit "$rc"
