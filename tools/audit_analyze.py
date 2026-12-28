#!/usr/bin/env python3
"""What did each look buy? Classify the looks of recorded and replayed episodes.

    python tools/audit_analyze.py <audit_requests.jsonl> ... [--tol-mm 5] [--json out.json]

For every look it compares the answers given with the full observation (the
recorded one and the ``full`` replays) with those given without it
(``audit_replay.py``), separately for each arm that withholds something:

    confirm       without the observation the answer is the same, within the
                  tolerance, and the full answers agree among themselves as well
    informative   it differs, by more than the tolerance and by more than full
                  answers differ from each other (95th percentile over all looks)
    undetermined  neither can be shown. Not a confirmation: noise alone would
                  otherwise turn every look into one

Two answers are the same if they use the same tool, move the same grippers the
same way and end at the same place. The share of confirming looks is reported by
count and by the model time they took. Works for ``targets`` (one move a call),
``keyposes`` and ``waypoints`` (several), and for tools that do not move.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from itertools import combinations, product
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "RoboDojo"))
sys.path.insert(0, str(REPO / "tools"))

from audit_replay import OUTPUT_NAME, WITHHELD, cost_usd, decision, is_look  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF import pose  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import audit_log  # noqa: E402

_STATE_LINE = re.compile(
    r"^((?:left|right)_(?:x|y|z|pitch_deg|roll_deg|yaw_deg|gripper))=(-?\d+(?:\.\d+)?)$",
    re.MULTILINE,
)
_POSITION = ("x", "y", "z")
_ANGLES = ("pitch_deg", "roll_deg", "yaw_deg")
_CONTROL_HZ = 25.0


def measured_state(request: dict[str, Any]) -> dict[str, float]:
    """The grasp-point state the newest observation reported."""
    text = "\n".join(
        block["text"] for block in request["messages"][-1]["content"] if block["type"] == "text"
    )
    return {name: float(value) for name, value in _STATE_LINE.findall(text)}


def resolve(answer: dict[str, Any], state: dict[str, float], jaws: dict[str, float]) -> dict[str, Any]:
    """Where an answer would leave the arms, and what it does to the grippers.

    A dimension that is not named holds its measured value, as in the agent.
    ``jaws`` is what each gripper was last told, so that naming it again is no event.
    """
    arguments = answer["arguments"] if isinstance(answer["arguments"], dict) else {}
    steps = arguments.get("waypoints") or arguments.get("keyposes")
    if not steps and isinstance(arguments.get("targets"), dict):
        steps = [arguments["targets"]]
    end, events, told = dict(state), {}, dict(jaws)
    for step in steps or []:
        for name, value in step.items() if isinstance(step, dict) else ():
            if not isinstance(value, (int, float)):
                continue
            if name.endswith("_gripper"):
                change = value - told.get(name, state.get(name, 1.0))
                if abs(change) > 0.05:
                    events[name] = "close" if change < 0 else "open"
                told[name] = float(value)
            else:
                end[name] = float(value)
    return {"tool": answer["tool"], "end": end, "events": events, "jaws": told,
            "steps": len(steps or [])}


def difference(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Same event or not, and how far apart the two end poses are (worse arm)."""
    same = a["tool"] == b["tool"] and a["events"] == b["events"]
    position = angle = 0.0
    for arm in pose.ARMS:
        if not all(f"{arm}_{axis}" in side["end"] for side in (a, b) for axis in _POSITION + _ANGLES):
            continue
        ends = [np.array([side["end"][f"{arm}_{axis}"] for axis in _POSITION]) for side in (a, b)]
        turns = [
            pose.angles_to_quat(*(side["end"][f"{arm}_{axis}"] for axis in _ANGLES)) for side in (a, b)
        ]
        position = max(position, float(np.linalg.norm(ends[0] - ends[1])) * 1000.0)
        angle = max(angle, pose.orientation_error_deg(*turns))
    return {"same_event": same, "mm": position, "deg": angle}


def summarise(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    agree = [pair for pair in pairs if pair["same_event"]]
    return {
        "event_agreement": len(agree) / len(pairs),
        "mm": median(pair["mm"] for pair in agree) if agree else None,
        "deg": median(pair["deg"] for pair in agree) if agree else None,
    }


def verdict(arm: dict[str, Any], full: dict[str, Any], floor: dict[str, float],
            tol_mm: float, tol_deg: float) -> tuple[str, str | None]:
    """``(class, what changed)`` for one look and one arm."""
    if full["event_agreement"] <= 0.5:
        return "undetermined", None
    if arm["event_agreement"] <= 0.5:
        return "informative", "event"
    within = lambda side: side["mm"] <= tol_mm and side["deg"] <= tol_deg  # noqa: E731
    if within(arm):
        return ("confirm", None) if within(full) else ("undetermined", None)
    if arm["mm"] > max(tol_mm, floor["mm"]) or arm["deg"] > max(tol_deg, floor["deg"]):
        return "informative", "pose"
    return "undetermined", None


def load_episode(path: Path) -> dict[str, Any]:
    """Every call's figures, and every look with its answers in all arms."""
    replayed: dict[int, dict[str, list[dict[str, Any]]]] = {}
    output = path.with_name(OUTPUT_NAME)
    if output.exists():
        for line in output.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            replayed.setdefault(row["call_index"], {}).setdefault(row["arm"], []).append(row)
    calls, looks = [], []
    jaws: dict[str, float] = {}
    pending = None
    state: dict[str, float] = {}
    for request, call in audit_log.load_requests(path):
        usage, timing = call["response"]["usage"], call["response"]["timing"]
        blocks = timing["blocks"]
        spent = lambda kind: sum(  # noqa: E731
            block["stop_s"] - block["start_s"] for block in blocks
            if block["type"] == kind and block["stop_s"] is not None
        )
        answer = decision(call["response"])
        look = is_look(request)
        if look:
            # The answer to the look before was carried out: its jaws hold now.
            jaws = pending["jaws"] if pending else jaws
            state = measured_state(request)
        resolved = resolve(answer, state, jaws)
        pending = resolved
        calls.append({
            "call_index": call["call_index"], "look": look, "tool": answer["tool"],
            "latency_s": call["latency_s"], "first_event_s": timing["first_event_s"],
            "thinking_s": spent("thinking"), "tool_s": spent("tool_use"),
            "started_unix_s": timing["started_unix_s"], "request_s": timing["request_s"],
            "request_mb": (timing["request_bytes"] or 0) / 1e6,
            "output_tokens": usage.get("output_tokens") or 0,
            "cost_usd": cost_usd(request["model"], usage),
        })
        if look:
            holding = any(value < 0.5 for value in jaws.values())
            phase = ("grasp" if "close" in resolved["events"].values() else
                     "release" if "open" in resolved["events"].values() else
                     "holding" if holding else "free")
            arms = {
                arm: [resolve(row, state, jaws) for row in rows]
                for arm, rows in replayed.get(call["call_index"], {}).items()
            }
            looks.append({
                "call_index": call["call_index"], "phase": phase, "tool": answer["tool"],
                "steps": resolved["steps"], "latency_s": call["latency_s"],
                "full": [resolved, *arms.pop("full", [])], "arms": arms,
            })
        model = request["model"]
    return {"path": str(path), "model": model, "calls": calls, "looks": looks}


def percentile(values: list[float]) -> float:
    return float(np.percentile(values, 95)) if values else 0.0


def analyse(paths: list[Path], tol_mm: float, tol_deg: float) -> dict[str, Any]:
    episodes = [load_episode(path) for path in paths]
    models = {episode["model"] for episode in episodes}
    if len(models) > 1:
        raise SystemExit(f"one model at a time: these logs hold {', '.join(sorted(models))}")
    looks = [dict(look, episode=n) for n, episode in enumerate(episodes) for look in episode["looks"]]
    noise = []
    for look in looks:
        pairs = [difference(a, b) for a, b in combinations(look["full"], 2)]
        look["noise"] = summarise(pairs) if pairs else None
        noise += [pair for pair in pairs if pair["same_event"]]
    floor = {"mm": percentile([p["mm"] for p in noise]), "deg": percentile([p["deg"] for p in noise])}
    result: dict[str, Any] = {
        "model": models.pop(), "episodes": len(episodes), "tolerance": {"mm": tol_mm, "deg": tol_deg},
        "noise": {
            "pairs": len(noise),
            "median_mm": median([p["mm"] for p in noise]) if noise else None,
            "p95_mm": floor["mm"], "p95_deg": floor["deg"],
        },
        "arms": {}, "looks": [],
    }
    for look in looks:
        row = {key: look[key] for key in ("episode", "call_index", "phase", "tool", "steps", "latency_s")}
        row["noise"], row["verdicts"] = look["noise"], {}
        for arm, answers in look["arms"].items():
            if look["noise"] is None:
                continue
            compared = summarise([difference(a, b) for a, b in product(answers, look["full"])])
            kind, changed = verdict(compared, look["noise"], floor, tol_mm, tol_deg)
            row["verdicts"][arm] = {"class": kind, "changed": changed, **compared}
        result["looks"].append(row)
    for arm in WITHHELD:
        judged = [row for row in result["looks"] if arm in row["verdicts"]]
        if not judged:
            continue
        time_s = sum(row["latency_s"] for row in judged)
        shares = {}
        for kind in ("confirm", "informative", "undetermined"):
            rows = [row for row in judged if row["verdicts"][arm]["class"] == kind]
            shares[kind] = {
                "looks": len(rows), "share": len(rows) / len(judged),
                "time_share": sum(row["latency_s"] for row in rows) / time_s,
            }
        changed = [row["verdicts"][arm]["changed"] for row in judged]
        result["arms"][arm] = {
            "looks": len(judged), **shares,
            "changed": {"event": changed.count("event"), "pose": changed.count("pose")},
        }
    both = [row["verdicts"] for row in result["looks"] if {"blind", "blind-b"} <= set(row["verdicts"])]
    if both:
        result["wording_agreement"] = sum(
            row["blind"]["class"] == row["blind-b"]["class"] for row in both
        ) / len(both)
    calls = [call for episode in episodes for call in episode["calls"]]
    total = {key: sum(call[key] or 0.0 for call in calls)
             for key in ("latency_s", "first_event_s", "thinking_s", "tool_s", "cost_usd")}
    result["calls"] = {"count": len(calls), **total}
    if len(calls) >= 8:
        # L = a + b * output tokens + c * request size
        x = np.array([[1.0, call["output_tokens"], call["request_mb"]] for call in calls])
        y = np.array([call["latency_s"] for call in calls])
        fit, *_ = np.linalg.lstsq(x, y, rcond=None)
        spread = float(((y - y.mean()) ** 2).sum())
        result["latency_fit"] = {
            "fixed_s": float(fit[0]), "s_per_output_token": float(fit[1]), "s_per_mb": float(fit[2]),
            "r2": 1.0 - float(((y - x @ fit) ** 2).sum()) / spread if spread else None,
        }
    result["episodes_detail"] = [
        {"path": episode["path"], "calls": episode["calls"]} for episode in episodes
    ]
    return result


def show(result: dict[str, Any]) -> None:
    noise, calls = result["noise"], result["calls"]
    print(f"{result['model']}: {result['episodes']} episodes, {calls['count']} calls, "
          f"{len(result['looks'])} looks, ${calls['cost_usd']:.2f} for the episodes")
    print(f"model time {calls['latency_s']:.1f} s = first event {calls['first_event_s']:.1f} "
          f"+ thinking {calls['thinking_s']:.1f} + tool call {calls['tool_s']:.1f} (+ rest)")
    if "latency_fit" in result:
        fit = result["latency_fit"]
        print(f"latency = {fit['fixed_s']:.2f} s + {fit['s_per_output_token'] * 1000:.2f} ms/token "
              f"+ {fit['s_per_mb']:.2f} s/MB, R2 {fit['r2'] if fit['r2'] is None else round(fit['r2'], 3)}")
    if noise["pairs"]:
        print(f"same question again: median {noise['median_mm']:.1f} mm, 95th percentile "
              f"{noise['p95_mm']:.1f} mm and {noise['p95_deg']:.1f} deg ({noise['pairs']} pairs); "
              f"tolerance {result['tolerance']['mm']:g} mm, {result['tolerance']['deg']:g} deg")
    print("\nep call phase    steps   lat  noise mm | " + " | ".join(f"{arm:^24}" for arm in result["arms"]))
    for row in result["looks"]:
        own = row["noise"]["mm"] if row["noise"] else None
        cells = []
        for arm in result["arms"]:
            got = row["verdicts"].get(arm)
            if got is None:
                cells.append(f"{'-':^24}")
                continue
            far = "" if got["mm"] is None else f"{got['mm']:.0f} mm"
            cells.append(f"{got['class']:<12} {got['changed'] or '':<5} {far:>5}")
        print(f"{row['episode']:>2} {row['call_index']:>4} {row['phase']:<8} {row['steps']:>5} "
              f"{row['latency_s']:>5.1f} {'-' if own is None else format(own, '.1f'):>9} | " + " | ".join(cells))
    for arm, got in result["arms"].items():
        print(f"\n{arm}: {got['looks']} looks judged")
        for kind in ("confirm", "informative", "undetermined"):
            part = got[kind]
            print(f"  {kind:<12} {part['looks']:>3}  {part['share']:>4.0%} of looks, "
                  f"{part['time_share']:>4.0%} of their model time")
        print(f"  what changed: {got['changed']['event']} event, {got['changed']['pose']} pose")
    if "wording_agreement" in result:
        print(f"\nblind and blind-b agree on {result['wording_agreement']:.0%} of looks")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--tol-mm", type=float, default=5.0)
    parser.add_argument("--tol-deg", type=float, default=5.0)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = analyse(args.logs, args.tol_mm, args.tol_deg)
    show(result)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
