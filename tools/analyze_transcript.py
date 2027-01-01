#!/usr/bin/env python3
"""Summarise one agent transcript (l4_inspect_transcript.json): model calls, tokens, timing.

Usage: python tools/analyze_transcript.py <transcript.json> [--log eval.log] [--json out.json]

Prices are per million tokens (POD_STATUS.md, "The model"); cost is an estimate from `usage`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PRICES = {  # input, output, cache read, cache write (5m) in $ per million tokens
    "claude-sonnet-5-6": (2.0, 10.0, 0.10, 2.50),
    "claude-fable-5-2": (8.0, 40.0, 0.40, 10.0),
    "claude-opus-5-6": (4.0, 20.0, 0.20, 5.0),
}


def call_row(c: dict) -> dict:
    u = c.get("usage") or {}
    timing = ((c.get("response") or {}).get("timing")) or {}
    blocks = timing.get("blocks") or []
    think = sum(b["stop_s"] - b["start_s"] for b in blocks if b.get("type") == "thinking")
    tool = sum(b["stop_s"] - b["start_s"] for b in blocks if b.get("type") == "tool_use")
    text = sum(b["stop_s"] - b["start_s"] for b in blocks if b.get("type") == "text")
    args = c.get("arguments") or {}
    return {
        "call": c.get("call_index"),
        "policy_step": c.get("policy_step"),
        "repair": c.get("repair_attempt"),
        "latency_s": c.get("latency_s"),
        "first_event_s": timing.get("first_event_s"),
        "thinking_s": think,
        "tool_s": tool,
        "text_s": text,
        "request_mb": (timing.get("request_bytes") or 0) / 1e6,
        "request_s": timing.get("request_s"),
        "started_unix_s": timing.get("started_unix_s"),
        "in_uncached": u.get("input_tokens", 0),
        "cache_read": u.get("cache_read_input_tokens", 0),
        "cache_write": u.get("cache_creation_input_tokens", 0),
        "out": u.get("output_tokens", 0),
        "think_tok": (u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
        "tool": c.get("tool"),
        "accepted": c.get("accepted"),
        "targets": args.get("targets") if isinstance(args, dict) else None,
        "n_waypoints": len(args.get("waypoints") or []) if isinstance(args, dict) else 0,
        "tool_result": (c.get("tool_result") or "")[:110],
    }


def summarise(path: Path, log: Path | None = None) -> dict:
    t = json.loads(path.read_text())
    rows = [call_row(c) for c in t.get("transcript", [])]
    for prev, cur in zip(rows, rows[1:]):
        # The stream's own duration ends the call; latency_s also holds the time to build
        # the request and any retries before the stream that succeeded.
        if prev["started_unix_s"] and cur["started_unix_s"]:
            cur["gap_before_s"] = cur["started_unix_s"] - (prev["started_unix_s"] + (prev["request_s"] or prev["latency_s"] or 0.0))
    model = (t.get("policy_config") or {}).get("model", "")
    pin, pout, pread, pwrite = PRICES.get(model, (float("nan"),) * 4)
    tot = {k: sum(r[k] or 0 for r in rows) for k in
           ("latency_s", "first_event_s", "thinking_s", "tool_s", "in_uncached", "cache_read", "cache_write", "out", "think_tok")}
    cost = (tot["in_uncached"] * pin + tot["out"] * pout + tot["cache_read"] * pread + tot["cache_write"] * pwrite) / 1e6
    turns = t.get("turns", [])
    steps = 0
    moves = 0
    local_moves = 0
    local_steps = 0
    wall = {"observe_s": 0.0, "act_s": 0.0, "execute_s": 0.0, "planner_s": 0.0}
    for tr in turns:
        ex = tr.get("execution") or {}
        dec = tr.get("decision") or {}
        for key in ("observe_s", "act_s", "execute_s"):
            wall[key] += (tr.get("timing") or {}).get(key) or 0.0
        wall["planner_s"] += dec.get("planner_s") or 0.0
        if ex.get("env_step_end") is not None:
            steps = max(steps, ex["env_step_end"])
            if ex.get("executed_waypoints") and dec.get("tool") != "give_up":
                moves += 1
                if dec.get("local"):
                    local_moves += 1
                    local_steps += ex["executed_waypoints"]
    episode_s = None
    timed = [tr["timing"] for tr in turns if tr.get("timing")]
    if timed:
        last = timed[-1]
        episode_s = last["started_unix_s"] + last["observe_s"] + last["act_s"] + last["execute_s"] - timed[0]["started_unix_s"]
    out = {
        "transcript": str(path),
        "task": t.get("task"),
        "instruction": t.get("instruction"),
        "model": model,
        "request": ((t.get("policy_config") or {}).get("policy_config") or {}).get("request"),
        "adapter_sha1": ((t.get("policy_config") or {}).get("code") or {}).get("adapter_sha1"),
        "llm_calls": t.get("llm_calls"),
        "policy_steps": len(turns),
        "moves_executed": moves,
        "local_moves": local_moves,
        "local_env_steps": local_steps,
        "realtime": ((t.get("policy_config") or {}).get("policy_config") or {}).get("realtime"),
        "wall": wall,
        "episode_loop_s": episode_s,
        "env_steps": steps,
        "official_success": t.get("official_success"),
        "termination_reason": t.get("termination_reason"),
        "failure_kind": t.get("failure_kind"),
        "totals": tot,
        "gaps_total_s": sum(r.get("gap_before_s", 0) for r in rows),
        "span_first_call_to_last_reply_s": (rows[-1]["started_unix_s"] + rows[-1]["latency_s"] - rows[0]["started_unix_s"])
        if rows and rows[0]["started_unix_s"] and rows[-1]["started_unix_s"] else float("nan"),
        "cost_usd_est": cost,
        "calls": rows,
    }
    if log and log.exists():
        txt = log.read_text(errors="replace")
        m = re.findall(r"Success nums: (\d+), Fail nums: (\d+)", txt)
        out["log_success_fail"] = m[-1] if m else None
        out["log_unhandled_exception"] = "unhandled exception" in txt
        out["log_infrastructure_failure"] = "InfrastructureFailure" in txt
    return out


def print_table(s: dict) -> None:
    print(f"{s['transcript']}\n task={s['task']} model={s['model']} request={s['request']}")
    print(f" instruction: {s['instruction']}")
    print(f" calls={s['llm_calls']} policy_steps={s['policy_steps']} moves={s['moves_executed']} env_steps={s['env_steps']} "
          f"success={s['official_success']} termination={s['termination_reason']} failure_kind={s['failure_kind']}")
    hdr = f"{'#':>2} {'lat':>6} {'1st':>5} {'think':>6} {'tool':>5} {'gap':>6} {'MB':>5} {'unc':>5} {'c.read':>7} {'c.write':>7} {'out':>5} {'think_t':>7}  action / result"
    print(hdr)
    for r in s["calls"]:
        act = json.dumps(r["targets"]) if r["targets"] else (f"{r['tool']} wp={r['n_waypoints']}")
        print(f"{r['call']:>2} {r['latency_s']:6.2f} {(r['first_event_s'] or 0):5.2f} {r['thinking_s']:6.2f} {r['tool_s']:5.2f} "
              f"{r.get('gap_before_s', 0):6.2f} {r['request_mb']:5.2f} {r['in_uncached']:5d} {r['cache_read']:7d} {r['cache_write']:7d} "
              f"{r['out']:5d} {r['think_tok']:7d}  {r['tool']} {act[:90]} -> {r['tool_result'][:60]}")
    t = s["totals"]
    w = s["wall"]
    if s.get("episode_loop_s"):
        print(f" variant: {s['realtime']}  moves without a model call: {s['local_moves']} ({s['local_env_steps']} env steps)")
        other = s['episode_loop_s'] - w['observe_s'] - w['act_s'] - w['execute_s']
        print(f" episode loop {s['episode_loop_s']:.1f}s = observe {w['observe_s']:.1f} + act {w['act_s']:.1f} (model {t['latency_s']:.1f}, planner {w['planner_s']:.1f}) + execute {w['execute_s']:.1f} + bookkeeping {other:.1f}")
    print(f" totals: model {t['latency_s']:.1f}s (first event {t['first_event_s']:.1f}, thinking {t['thinking_s']:.1f}, tool call {t['tool_s']:.1f}); "
          f"between calls {s['gaps_total_s']:.1f}s; first call to last reply {s['span_first_call_to_last_reply_s']:.1f}s")
    print(f" tokens: uncached {t['in_uncached']}, cache read {t['cache_read']}, cache write {t['cache_write']}, output {t['out']} (thinking {t['think_tok']}); "
          f"est. cost ${s['cost_usd_est']:.3f}")
    if "log_success_fail" in s:
        print(f" log: success/fail={s['log_success_fail']} unhandled_exception={s['log_unhandled_exception']} infrastructure_failure={s['log_infrastructure_failure']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript", type=Path)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    s = summarise(a.transcript, a.log)
    print_table(s)
    if a.json:
        a.json.write_text(json.dumps(s, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
