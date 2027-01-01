#!/usr/bin/env python3
"""Run the paper's paid episodes one after another, with a ledger of what each cost.

    python tools/paper_sweep.py <stage> [--dry-run] [--only N]

Stages: trial, tasks, models, ablation, disturb (EPISODES below lists what each holds).
One episode is one call of the agent's eval.sh, real-time clock on, one layout. An episode
that is in the ledger with a result is not run again, so a stopped sweep is started again
with the same command.

The ledger is runs/paper/ledger.jsonl, one line per episode. Cost is an estimate from the
token counts in the transcript and the prices in PRICES. Keys are named by variable, never
read here: `with-keys` puts them into the episode's environment.

The sweep stops by itself (exit code 3, reason in runs/paper/PAUSED) when
- an episode did not run properly (crash, API failure, no result file),
- an episode fails before the combined method has succeeded once for that task,
- a stage has cost 1.5 times its plan, or the total reaches the limit.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time
from pathlib import Path

AUTHOR_DIR = Path(os.environ["RTAR_AUTHOR_DIR"])
ROOT = Path(os.environ["ROBODOJO_ROOT"])
OUT = AUTHOR_DIR / "runs" / "paper"
LEDGER = OUT / "ledger.jsonl"

# $ per million tokens: input, output, cache read, cache write (5 minutes).
PRICES = {
    "claude-opus-5-6": (4.0, 20.0, 0.20, 5.0),
    "claude-fable-5-2": (8.0, 40.0, 0.40, 10.0),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "gpt-6-astra": (10.0, 50.0, 1.0, 12.5),
}
TOTAL_LIMIT_USD = 190.0
#: The first Anthropic key is used until the ledger shows this much on it.
FIRST_KEY, SECOND_KEY, FIRST_KEY_LIMIT_USD = "ANTHROPIC_API_KEY_RAH", "ANTHROPIC_API_KEY_CHO", 65.0
#: Spent on the first key before this ledger existed (2026-12-29), and room for one episode.
FIRST_KEY_BEFORE_USD, EPISODE_ROOM_USD = 1.0, 2.5
OPENAI_KEY = "OPENAI_API_KEY_RAH"

MODELS = {
    "opus": {"L4_INSPECT_PLANNER": "sonnet", "L4_INSPECT_MODEL": "claude-opus-5-6"},
    "fable": {"L4_INSPECT_PLANNER": "fable"},
    "astra": {
        "L4_INSPECT_PLANNER": "astra",
        "L4_INSPECT_BASE_URL": "https://api.openai.com/v1",
        "L4_INSPECT_API_KEY_ENV": OPENAI_KEY,
    },
}
RT = "L4_INSPECT_RT_"
_SEQUENCES = {RT + "WAYPOINTS": "10", RT + "OVERLAY": "1", RT + "LOCATE": "1", RT + "GRASP_CHECK": "1"}
_OVERLAP = {RT + "AHEAD": "1", RT + "LOOK": "1", RT + "SLOW": "1"}
CONDITIONS = {
    "stock": {},
    "combined": {**_SEQUENCES, **_OVERLAP, "L4_INSPECT_LOCATE_FIRST": "1"},
    "no_locate_first": {**_SEQUENCES, **_OVERLAP},
    "no_overlap": {**_SEQUENCES, "L4_INSPECT_LOCATE_FIRST": "1"},
    # the baseline plus one technique (rah, 2027-01-01: which single one cuts the task time)
    "only_waypoints": {RT + "WAYPOINTS": "10"},
    "only_overlay": {RT + "OVERLAY": "1"},
    "only_locate": {RT + "LOCATE": "1"},
    "only_grasp_check": {RT + "GRASP_CHECK": "1"},
    "no_slow": {**_SEQUENCES, RT + "AHEAD": "1", RT + "LOOK": "1", "L4_INSPECT_LOCATE_FIRST": "1"},
}
COMMON = {
    "L4_INSPECT_REALTIME": "1",
    "L4_INSPECT_MAX_LLM_CALLS": "40",
    "L4_INSPECT_REASONING_EFFORT": "medium",
    "EVAL_NUM": "1",
    "ROBODOJO_MAX_BASH_RETRIES": "1",
    "RTAR_SIM_IF_BUSY": "wait",
}

TASKS = [
    "stack_bowls", "stack_blocks", "sort_nesting_dolls_by_size", "put_bottles_into_dustbin",
    "general_pickup", "align_blocks", "swap_blocks", "plug_in_charger",
    # "build_tower" removed by rah, 2026-12-30: the long one (trial 356 s, 30 calls, $1.36).
]
# fill_pen_holder was removed by rah on 2026-12-30 after its trial (long and expensive).
# Cut to one task by rah on 2026-12-30: the Fable and Astra pilots cost $1.85 and $4.18.
MODEL_TASKS = ["stack_bowls"]
# Bowl shapes balanced over the layouts (cho, docs/call-audit/joint-design.md).
BOWLS_A, BOWLS_B = [22, 19, 18, 13], [20, 15, 44, 21]


def layouts(task: str) -> list[int]:
    return BOWLS_A if task == "stack_bowls" else [0, 1, 2, 3]


def episodes(stage: str) -> list[dict]:
    def ep(task, layout, model, condition, disturb=""):
        return dict(stage=stage, task=task, layout=layout, model=model, condition=condition, disturb=disturb)

    if stage == "trial":
        return [ep(task, 0, "opus", "combined") for task in TASKS]
    if stage == "trial_models":
        return [ep("stack_bowls", 0, model, "combined") for model in ("fable", "astra")]
    if stage == "tasks":
        # build_tower last: its trial was the most expensive one that succeeded ($1.36).
        order = [t for t in TASKS if t != "build_tower"] + ["build_tower"]
        return [ep(t, n, "opus", c) for t in order for n in layouts(t) for c in ("combined", "stock")]
    if stage == "models":
        return [
            ep(t, n, m, c)
            for m in ("fable", "astra") for t in MODEL_TASKS for n in layouts(t)
            for c in ("combined", "stock")
        ]
    if stage == "ablation":
        return [ep("stack_bowls", n, "opus", c) for n in BOWLS_B for c in ("combined", "stock")] + [
            ep("stack_bowls", n, "opus", c)
            for n in BOWLS_A + BOWLS_B for c in ("no_locate_first", "no_overlap", "no_slow")
        ]
    if stage == "disturb":
        return [
            ep("stack_bowls", n, "opus", c, d)
            for d in ("shift", "take") for n in BOWLS_A for c in ("combined", "stock")
        ]
    if stage == "redo":
        # rah, 2026-12-31: "No locate first seems the winner to me." The other tasks and models
        # with that variant; stack_bowls with Opus already has it on eight layouts (ablation).
        return [
            ep(t, n, "opus", "no_locate_first") for t in TASKS if t != "stack_bowls" for n in layouts(t)
        ] + [ep("stack_bowls", n, m, "no_locate_first") for m in ("fable", "astra") for n in BOWLS_A]
    if stage == "ablation2":
        # rah, 2026-12-31: "Let's switch the ablation task", to stack_blocks. combined and stock
        # are in stage tasks, no_locate_first in stage redo.
        return [ep("stack_blocks", n, "opus", c) for n in layouts("stack_blocks") for c in ("no_overlap", "no_slow")]
    if stage == "addone":
        return [
            ep("stack_blocks", n, "opus", c)
            for c in ("only_waypoints", "only_overlay", "only_locate", "only_grasp_check")
            for n in layouts("stack_blocks")
        ]
    raise SystemExit(f"unknown stage {stage}")


STAGE_PLAN_USD = {"trial": 14, "trial_models": 6, "tasks": 46, "models": 45, "ablation": 13, "disturb": 12, "redo": 26, "ablation2": 3, "addone": 9}


def ident(e: dict) -> str:
    return "/".join(str(e[k]) for k in ("stage", "task", "layout", "model", "condition", "disturb"))


def ledger() -> list[dict]:
    if not LEDGER.exists():
        return []
    return [json.loads(line) for line in LEDGER.read_text().splitlines() if line.strip()]


def usage_cost(model: str, usage: dict) -> float:
    if not usage:
        return 0.0
    into, out, read, write = PRICES[model]
    if "cache_read_input_tokens" in usage or "cache_creation_input_tokens" in usage:
        fresh = usage.get("input_tokens", 0)
        cached = usage.get("cache_read_input_tokens", 0)
        written = usage.get("cache_creation_input_tokens", 0)
        output = usage.get("output_tokens", 0)
    else:  # OpenAI: the cached tokens are part of the input tokens
        total = usage.get("input_tokens", usage.get("prompt_tokens", 0)) or 0
        details = usage.get("input_tokens_details") or usage.get("prompt_tokens_details") or {}
        cached = details.get("cached_tokens", 0) or 0
        written = details.get("cache_write_tokens", 0) or 0
        fresh = total - cached - written
        output = usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0
    return (fresh * into + output * out + cached * read + written * write) / 1e6


def measure(transcript: Path) -> dict:
    t = json.loads(transcript.read_text())
    model = (t.get("policy_config") or {}).get("model", "")
    calls = t.get("transcript") or []
    planner = sum(usage_cost(model, c.get("usage") or {}) for c in calls)
    turns = t.get("turns") or []
    locate = ((turns[0].get("decision") or {}).get("locate") or {}) if turns else {}
    small = usage_cost(locate.get("model", "claude-haiku-5-5"), locate.get("usage") or {}) if locate else 0.0
    steps = max([(tr.get("execution") or {}).get("env_step_end") or 0 for tr in turns] or [0])
    success = t.get("official_success")
    return {
        "model_id": model,
        "calls": len(calls),
        "env_steps": steps,
        "task_s": steps / 25.0,
        "success": bool(success and all(success)),
        "termination_reason": t.get("termination_reason"),
        "failure_kind": t.get("failure_kind"),
        "planner_usd": round(planner, 4),
        "locate_usd": round(small, 4),
        "locate_status": locate.get("status"),
    }


def spent(rows: list[dict], key: str | None = None, stage: str | None = None) -> float:
    total = 0.0
    for row in rows:
        if row.get("key_switch"):  # not a spend: see anthropic_key
            continue
        if stage is not None and row["stage"] != stage:
            continue
        for name, usd in (row.get("usd_by_key") or {}).items():
            if key is None or name == key:
                total += usd
    return total


def anthropic_key(rows: list[dict]) -> str:
    # rah, 2026-12-30: "Switch the claude api key from rah to cho after the current episode."
    # The flag file does that. A sweep that was already running then is switched by a ledger
    # row marked key_switch, which only that older code counts as spend.
    if (OUT / "USE_SECOND_KEY").exists():
        return SECOND_KEY
    used = FIRST_KEY_BEFORE_USD + spent(rows, FIRST_KEY)
    return FIRST_KEY if used + EPISODE_ROOM_USD <= FIRST_KEY_LIMIT_USD else SECOND_KEY


def pause(reason: str) -> None:
    (OUT / "PAUSED").write_text(reason + "\n")
    print(f"PAUSED: {reason}", flush=True)
    sys.exit(3)


def run(e: dict, rows: list[dict]) -> dict:
    claude_key = anthropic_key(rows)
    env = {**COMMON, **MODELS[e["model"]], **CONDITIONS[e["condition"]]}
    env["ROBODOJO_LAYOUTS"] = str(e["layout"])
    if e["disturb"]:
        env["L4_INSPECT_DISTURB"] = e["disturb"]
    if e["model"] == "astra":
        env["L4_INSPECT_LOCATE_KEY_ENV"] = claude_key
    else:
        env["L4_INSPECT_API_KEY_ENV"] = claude_key
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    env["ROBODOJO_RUN_ID"] = run_id
    out = OUT / f"{run_id}-{ident(e).replace('/', '-')}"
    out.mkdir(parents=True)
    head = subprocess.run(["git", "-C", str(AUTHOR_DIR), "rev-parse", "HEAD"], capture_output=True, text=True)
    (out / "commit.txt").write_text(head.stdout)
    (out / "variant.env").write_text("".join(f"{k}={v}\n" for k, v in sorted(env.items())))
    command = [
        "with-keys", "bash", "policy/GPT_6_Astra_Direct_EEF/eval.sh", "RoboDojo", e["task"],
        "no-checkpoint", "arx_x5", "joint", "0", "0", "0", str(ROOT / "XPolicyLab"), "RoboDojo",
    ]
    started = time.time()
    with open(out / "eval.log", "wb") as log:
        code = subprocess.run(
            command, cwd=ROOT / "XPolicyLab", env={**os.environ, **env}, stdout=log, stderr=subprocess.STDOUT
        ).returncode
    row = {**e, "id": ident(e), "run_id": run_id, "out": str(out), "exit": code,
           "wall_s": round(time.time() - started), "key": claude_key, "usd_by_key": {}}
    transcript = AUTHOR_DIR / "agent_traces" / run_id / f"layout-{e['layout']}" / "l4_inspect_transcript.json"
    results = glob.glob(str(ROOT / "eval_result" / "RoboDojo" / e["task"] / "*" / "*" / "*" / run_id / "_result.json"))
    log_text = (out / "eval.log").read_text(errors="replace")
    problems = []
    if code != 0:
        problems.append(f"exit code {code}")
    if "InfrastructureFailure" in log_text:
        problems.append("InfrastructureFailure in the log")
    if "unhandled exception" in log_text:
        problems.append("unhandled exception in the log")
    if not results:
        problems.append("no _result.json")
    elif "error" in Path(results[0]).read_text():
        problems.append("_result.json has an error entry")
    if transcript.exists():
        row.update(measure(transcript), transcript=str(transcript))
        planner_key = OPENAI_KEY if e["model"] == "astra" else claude_key
        row["usd_by_key"] = {planner_key: row["planner_usd"]}
        row["usd_by_key"][claude_key] = row["usd_by_key"].get(claude_key, 0.0) + row["locate_usd"]
        if e["disturb"]:
            events = transcript.parent.parent / "disturbances.json"
            row["disturbances"] = json.loads(events.read_text()) if events.exists() else []
    else:
        problems.append("no transcript")
    row["problems"] = problems
    with open(LEDGER, "a") as ledger_file:
        ledger_file.write(json.dumps(row) + "\n")
    return row


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("stage")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--only", type=int, help="run at most this many episodes")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    todo = episodes(args.stage)
    ran = 0
    for e in todo:
        rows = ledger()
        if any(row["id"] == ident(e) and not row.get("problems") for row in rows):
            continue
        if args.dry_run:
            print(ident(e), anthropic_key(rows))
            continue
        if args.only is not None and ran >= args.only:
            break
        if spent(rows) >= TOTAL_LIMIT_USD:
            pause(f"total spend ${spent(rows):.2f} reached the limit")
        if spent(rows, stage=args.stage) >= 1.5 * STAGE_PLAN_USD[args.stage]:
            pause(f"stage {args.stage} has cost ${spent(rows, stage=args.stage):.2f}, 1.5 times its plan")
        row = run(e, rows)
        ran += 1
        print(
            f"{row['id']}: success={row.get('success')} task_s={row.get('task_s')} calls={row.get('calls')} "
            f"usd={sum(row['usd_by_key'].values()):.2f} wall={row['wall_s']}s problems={row['problems']}",
            flush=True,
        )
        if row["problems"]:
            pause(f"{row['id']} did not run properly: {'; '.join(row['problems'])} ({row['out']})")
        if not row.get("success"):
            print(f"FAILED: {row['id']}: {row.get('termination_reason')} ({row['out']})", flush=True)
            # rah, 2026-12-30: the combined method is tried first; once it has succeeded for a
            # task, later failures there (other layouts, other models) are results and the sweep goes on.
            tried = any(r.get("success") and r["id"].split("/")[1] == e["task"]
                        and r["id"].split("/")[4] == "combined"
                        for r in ledger())
            if not tried:
                pause(f"{row['id']} did not succeed and the combined method has not yet succeeded "
                      f"for {e['task']}: {row.get('termination_reason')} ({row['out']})")
    rows = ledger()
    print(f"stage {args.stage} done. total ${spent(rows):.2f}; "
          + ", ".join(f"{k} ${spent(rows, k):.2f}" for k in (FIRST_KEY, SECOND_KEY, OPENAI_KEY)), flush=True)


if __name__ == "__main__":
    main()
