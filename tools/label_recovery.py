#!/usr/bin/env python3
"""Label every model call of an episode as progress, check or recovery, from its own note.

    python tools/label_recovery.py <transcript.json> [...]      one table per transcript
    python tools/label_recovery.py --ledger [--stage tasks]     one line per ledger episode
    python tools/label_recovery.py --ledger --csv out.csv

`recovery_phase_calls` adds to the recovery calls the checks that follow one.

A call is
  check     when it moves nothing: `locate`, `proceed`, a hold to look;
  recovery  when its note says that something went wrong and is being put right
            (RECOVERY below: slipped, missed, tilted, unreachable, jammed, retry ...);
  progress  otherwise.
The label of a motion call also covers the simulator steps that follow it until the next
labelled motion call: the wait for the call and the motion it started.

This is a reading of the model's own words by fixed rules, not a measurement. A note that
does not mention the mistake it repairs is counted as progress. OVERRIDES holds calls that
were read by hand and labelled differently: (run_id, call_index) -> label.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

RECOVERY = re.compile(
    r"slip|fell|fallen|dropp|missed|miss again|retry|re-?grasp|recover|failed|refus|unreachable|"
    r"out of reach|stall|jam|wedg|flip|tilt|off-centre|off-center|perched|shifted|undo|retrac|"
    r"stuck|caught|blocked|overturn|invert|pushed|\bhit\b|not held|empty|closed outside|"
    r"too high|too low|disturb|reseat|levelled|still high|wrong|collid|knock",
    re.IGNORECASE,
)
LOOK = re.compile(r"^(hold|keep)\b.*\b(view|look|check|see|measur)|\bhold to view\b", re.IGNORECASE)
OVERRIDES: dict[tuple[str, int], str] = {}
LEDGER = Path(__file__).resolve().parent.parent / "runs" / "paper" / "ledger.jsonl"


def tool_and_note(call: dict) -> tuple[str, str]:
    """The tool the model named and its note, also for a call planned ahead and not used."""
    tool, arguments = call.get("tool"), call.get("arguments")
    if tool is None:
        try:
            said = call["response"]["choices"][0]["message"]["tool_calls"][0]["function"]
            tool, arguments = said["name"], json.loads(said["arguments"] or "{}")
        except (KeyError, IndexError, TypeError, json.JSONDecodeError):
            return "none", ""
    arguments = arguments if isinstance(arguments, dict) else {}
    return str(tool), str(arguments.get("note") or arguments.get("reason") or "")


def label(run_id: str, call: dict) -> tuple[str, str, str]:
    tool, note = tool_and_note(call)
    index = int(call.get("call_index") or 0)
    if (run_id, index) in OVERRIDES:
        return OVERRIDES[(run_id, index)], tool, note
    if tool in ("locate", "proceed", "none"):
        return "check", tool, note
    if tool == "give_up":
        return "recovery", tool, note
    if LOOK.search(note):
        return "check", tool, note
    return ("recovery" if RECOVERY.search(note) else "progress"), tool, note


def episode(path: Path) -> dict:
    t = json.loads(path.read_text())
    run_id = str(t.get("run_id") or path.parent.parent.name)
    calls = []
    by_step: dict[int, list[str]] = {}
    for call in t.get("transcript") or []:
        kind, tool, note = label(run_id, call)
        calls.append({"call": call.get("call_index"), "label": kind, "tool": tool, "note": note,
                      "used": call.get("tool") is not None, "latency_s": call.get("latency_s") or 0.0})
        by_step.setdefault(int(call.get("policy_step") or 0), []).append(kind)
    # A check belongs to what it serves: after a recovery move it is part of the recovery.
    phase = "progress"
    for c in calls:
        if c["label"] == "check":
            c["phase"] = phase
        else:
            phase = c["phase"] = c["label"]
    steps = {"progress": 0, "check": 0, "recovery": 0, "opening": 0}
    current = "opening"
    for turn in t.get("turns") or []:
        made = by_step.get(int(turn.get("policy_step") or 0), [])
        waited = int((turn.get("timing") or {}).get("wait_steps") or 0)
        execution = turn.get("execution") or {}
        moved = int(execution.get("executed_waypoints") or 0)
        if made:
            # The wait belongs to what the calls were; the motion to the last that moves.
            for kind in made:
                steps[kind] += waited // len(made)
            moving = [kind for kind in made if kind != "check"]
            if moving:
                current = moving[-1]
        else:
            steps[current] += waited
        steps[current] += moved
    counts = {kind: sum(1 for c in calls if c["label"] == kind) for kind in ("progress", "check", "recovery")}
    total = sum(steps.values()) or 1
    return {
        "run_id": run_id, "task": t.get("task"), "success": bool(t.get("official_success") and all(t["official_success"])),
        "calls": len(calls), **{f"{k}_calls": v for k, v in counts.items()},
        "recovery_phase_calls": sum(1 for c in calls if c["phase"] == "recovery"),
        "unused_ahead_calls": sum(1 for c in calls if not c["used"]),
        **{f"{k}_s": round(v / 25.0, 1) for k, v in steps.items()},
        "recovery_share": round(steps["recovery"] / total, 3), "rows": calls,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("transcripts", nargs="*", type=Path)
    parser.add_argument("--ledger", action="store_true")
    parser.add_argument("--stage")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    out = []
    if args.ledger:
        for line in LEDGER.read_text().splitlines():
            row = json.loads(line)
            if row.get("problems") or not row.get("transcript") or (args.stage and row["stage"] != args.stage):
                continue
            e = episode(Path(row["transcript"]))
            out.append({"id": row["id"], **{k: v for k, v in e.items() if k != "rows"}})
        keys = ["id", "success", "calls", "progress_calls", "check_calls", "recovery_calls",
                "recovery_phase_calls", "unused_ahead_calls",
                "opening_s", "progress_s", "check_s", "recovery_s", "recovery_share"]
        if args.csv:
            with open(args.csv, "w", newline="") as handle:
                writer = csv.DictWriter(handle, keys, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(out)
        for e in out:
            print(f"{e['id']:55s} ok={e['success']!s:5} calls {e['calls']:2d} = {e['progress_calls']:2d} progress "
                  f"+ {e['check_calls']:2d} check + {e['recovery_calls']:2d} recovery | with its checks "
                  f"{e['recovery_phase_calls']:2d} | recovery {e['recovery_s']:6.1f} s ({e['recovery_share']:.0%}) | "
                  f"unused ahead {e['unused_ahead_calls']}")
        return
    if not args.transcripts:
        parser.error("give transcripts, or --ledger")
    for path in args.transcripts:
        e = episode(path)
        print({k: v for k, v in e.items() if k != "rows"})
        for c in e["rows"]:
            print(f" {c['call']:>3} {c['label']:9s} {c['tool']:9s} {'' if c['used'] else '(ahead, unused) '}{c['note'][:150]}")


if __name__ == "__main__":
    sys.exit(main())
