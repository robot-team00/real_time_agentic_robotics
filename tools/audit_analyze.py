#!/usr/bin/env python3
"""What did each look buy? Classify the looks of recorded and replayed episodes.

    python tools/audit_analyze.py <audit_requests.jsonl> ... [--json out.json]

For every look it compares the answers given with the full observation (the
recorded one and the ``full`` replays) with those given without it
(``audit_replay.py``), separately for each arm that withholds something.

Rules, fixed on 2026-12-28 before the ``expected`` arm was asked for the first time:

* Two answers are the same **action** if they use the same tool, close and open the
  same jaws, and move the same arms. An arm moves if its target is more than 10 mm or
  5 deg from where it is. A jaw is closed at 0.1 or less; widening an open one is no event.
* They are the same **place** if they are the same action and each arm ends within
  5 mm and 5 deg near an object, or 15 mm and 15 deg in free space. Near an object: the
  arm's jaw closes or opens, or it moves to a height below ``--near-z``, which is 45 mm
  above the rims of the bowls: 0.86 m on layout 0 of ``stack_bowls``, 0.87 m on layouts
  1 and 2, whose bowls are 10 mm higher.
* A look is **undetermined** if fewer than half of the pairs of full answers are the
  same: the model does not agree with itself. Otherwise it is **confirm** if at least
  half of the pairs (answer without, answer with the observation) are the same, and
  **informative** if not.

Added the same day, after the first ``expected`` answers and before the second and third
episode were recorded. The rules above stay as they were:

* Two answers have the same **heading** if they are the same action and each arm that
  moves goes the same way, within 45 deg. The action alone takes up and down for the same.
* An answer is **partial** if it leaves out what the other arm does at the same time:
  for the arm it does use, jaw and heading are the same. Partial answers stay
  "informative"; they are counted separately.

All levels are reported, by count and by the model time the looks took. Works for
``targets`` (one move a call), ``keyposes`` and ``waypoints`` (several), and for
tools that do not move.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from itertools import combinations, product
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "RoboDojo"))
sys.path.insert(0, str(REPO / "tools"))

from audit_replay import OUTPUT_NAME, WITHHELD, belongs, cost_usd, decision, is_new_look  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF import pose  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import audit_log  # noqa: E402

_STATE_LINE = re.compile(
    r"^((?:left|right)_(?:x|y|z|pitch_deg|roll_deg|yaw_deg|gripper))=(-?\d+(?:\.\d+)?)$",
    re.MULTILINE,
)
_POSITION = ("x", "y", "z")
_ANGLES = ("pitch_deg", "roll_deg", "yaw_deg")
CLOSED_JAW = 0.1
MOVED_MM, MOVED_DEG = 10.0, 5.0
LEVELS = ("action", "heading", "place")
SAME_WAY = 0.7071  # cosine of 45 deg
CLASSES = ("confirm", "informative", "undetermined")


@dataclass(frozen=True)
class Rules:
    near_mm: float = 5.0
    near_deg: float = 5.0
    free_mm: float = 15.0
    free_deg: float = 15.0
    near_z: float = 0.86


def measured_state(request: dict[str, Any]) -> dict[str, float]:
    """The grasp-point state the newest observation reported."""
    text = "\n".join(
        block["text"] for block in request["messages"][-1]["content"] if block["type"] == "text"
    )
    return {name: float(value) for name, value in _STATE_LINE.findall(text)}


def resolve(answer: dict[str, Any], state: dict[str, float], jaws: dict[str, float],
            played: int | None = None) -> dict[str, Any]:
    """Where an answer would leave the arms, which arms it moves, what the jaws do.

    A dimension that is not named holds its measured value, as in the agent.
    ``jaws`` is what each gripper was last told, so that naming it again is no event.
    ``played``: count only the first so many steps of a sequence.
    """
    arguments = answer["arguments"] if isinstance(answer["arguments"], dict) else {}
    steps = arguments.get("waypoints") or arguments.get("keyposes")
    if not steps and isinstance(arguments.get("targets"), dict):
        steps = [arguments["targets"]]
    end, events, told = dict(state), {}, dict(jaws)
    for step in (steps or [])[:played]:
        if isinstance(step, dict) and isinstance(step.get("targets"), dict):
            step = step["targets"]  # a checked keypose, with its expectation beside it
        for name, value in step.items() if isinstance(step, dict) else ():
            if not isinstance(value, (int, float)):
                continue
            if name.endswith("_gripper"):
                was_closed = told.get(name, state.get(name, 1.0)) <= CLOSED_JAW
                if was_closed != (value <= CLOSED_JAW):
                    events[name] = "open" if was_closed else "close"
                told[name] = float(value)
            else:
                end[name] = float(value)
    moves = set()
    for arm in pose.ARMS:
        gap = _apart(end, state, arm)
        if gap is not None and (gap[0] > MOVED_MM or gap[1] > MOVED_DEG):
            moves.add(arm)
    return {"tool": answer["tool"], "end": end, "events": events, "jaws": told,
            "moves": moves, "from": dict(state), "steps": len(steps or [])}


def _apart(a: dict[str, float], b: dict[str, float], arm: str) -> tuple[float, float] | None:
    """Distance in mm and angle in deg between two poses of one arm."""
    if not all(f"{arm}_{axis}" in side for side in (a, b) for axis in _POSITION + _ANGLES):
        return None
    ends = [np.array([side[f"{arm}_{axis}"] for axis in _POSITION]) for side in (a, b)]
    turns = [pose.angles_to_quat(*(side[f"{arm}_{axis}"] for axis in _ANGLES)) for side in (a, b)]
    return float(np.linalg.norm(ends[0] - ends[1])) * 1000.0, pose.orientation_error_deg(*turns)


def _same_way(a: dict[str, Any], b: dict[str, Any], arm: str) -> bool:
    """Whether an arm goes the same way in both answers; turning on the spot is no way."""
    ways = [
        np.array([side["end"][f"{arm}_{axis}"] - side["from"][f"{arm}_{axis}"] for axis in _POSITION])
        for side in (a, b)
    ]
    far = [float(np.linalg.norm(way)) * 1000.0 > MOVED_MM for way in ways]
    if not all(far):
        return not any(far)
    return float(ways[0] @ ways[1]) >= SAME_WAY * float(np.linalg.norm(ways[0]) * np.linalg.norm(ways[1]))


def _uses(answer: dict[str, Any]) -> set[str]:
    """The arms an answer moves or whose jaw it closes or opens."""
    return answer["moves"] | {name.removesuffix("_gripper") for name in answer["events"]}


def is_partial(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether ``a`` does what ``b`` does with one arm and leaves out the other."""
    used = _uses(a)
    return a["tool"] == b["tool"] and bool(used) and used < _uses(b) and all(
        a["events"].get(f"{arm}_gripper") == b["events"].get(f"{arm}_gripper")
        and (arm in a["moves"]) == (arm in b["moves"])
        and (arm not in a["moves"] or _same_way(a, b, arm))
        for arm in used
    )


def difference(a: dict[str, Any], b: dict[str, Any], rules: Rules = Rules()) -> dict[str, Any]:
    """Same action or not, same place or not, and how far apart (the worse arm)."""
    action = a["tool"] == b["tool"] and a["events"] == b["events"] and a["moves"] == b["moves"]
    place, position, angle = action, 0.0, 0.0
    for arm in pose.ARMS:
        gap = _apart(a["end"], b["end"], arm)
        if gap is None:
            continue
        near = any(
            f"{arm}_gripper" in side["events"]
            or (arm in side["moves"] and side["end"][f"{arm}_z"] < rules.near_z)
            for side in (a, b)
        )
        place = place and gap[0] <= (rules.near_mm if near else rules.free_mm)
        place = place and gap[1] <= (rules.near_deg if near else rules.free_deg)
        position, angle = max(position, gap[0]), max(angle, gap[1])
    heading = action and all(_same_way(a, b, arm) for arm in a["moves"])
    return {"action": action, "heading": heading, "place": place, "partial": is_partial(a, b),
            "mm": position, "deg": angle}


def summarise(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    alike = [pair for pair in pairs if pair["action"]]
    return {
        **{key: sum(pair[key] for pair in pairs) / len(pairs) for key in (*LEVELS, "partial")},
        "mm": median(pair["mm"] for pair in alike) if alike else None,
        "deg": median(pair["deg"] for pair in alike) if alike else None,
    }


def verdict(without: dict[str, Any], full: dict[str, Any], level: str) -> str:
    """The class of one look for one arm, at the level ``action`` or ``place``."""
    if full[level] < 0.5:
        return "undetermined"
    return "confirm" if without[level] >= 0.5 else "informative"


def stopped_sequences(path: Path) -> dict[int, int]:
    """The sequences a check stopped: call index -> how many of their keyposes were played."""
    transcript = path.with_name("l4_inspect_transcript.json")
    if not transcript.exists():
        return {}
    stopped = {}
    for turn in json.loads(transcript.read_text(encoding="utf-8"))["turns"]:
        checks = (turn.get("decision") or {}).get("checks") or []
        if checks and checks[-1]["status"] != "as_intended" and turn["llm_calls"]:
            stopped[turn["llm_calls"][-1]["call_index"]] = checks[-1]["keypose"]
    return stopped


def small_calls(path: Path) -> dict[str, Any]:
    """The picture checks and the locating call of the episode, which have logs of their own."""
    count, latency_s = 0, 0.0
    for name, key in (("check_requests.jsonl", "check"), ("locate_requests.jsonl", "locate")):
        if path.with_name(name).exists():
            for _, call in audit_log.load_requests(path.with_name(name)):
                count, latency_s = count + 1, latency_s + (call[key].get("latency_s") or 0.0)
    return {"count": count, "latency_s": latency_s}


def load_episode(path: Path) -> dict[str, Any]:
    """Every planning call's figures, and every look with its answers in all arms."""
    stopped = stopped_sequences(path)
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
        look = is_new_look(request, call)
        if look:
            # The answer to the look before was carried out: its jaws hold now.
            jaws = pending["jaws"] if pending else jaws
            state = measured_state(request)
        resolved = resolve(answer, state, jaws)
        # What a check dropped was never asked of the jaws.
        pending = resolve(answer, state, jaws, stopped.get(call["call_index"]))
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
                arm: [resolve(row, state, jaws) for row in rows if belongs(row, call)]
                for arm, rows in replayed.get(call["call_index"], {}).items()
            }
            arms = {arm: answers for arm, answers in arms.items() if answers}
            looks.append({
                "call_index": call["call_index"], "phase": phase, "tool": answer["tool"],
                "steps": resolved["steps"], "latency_s": call["latency_s"],
                "full": [resolved, *arms.pop("full", [])], "arms": arms,
            })
        model = request["model"]
    return {"path": str(path), "model": model, "calls": calls, "looks": looks,
            "small_calls": small_calls(path)}


def analyse(paths: list[Path], rules: Rules = Rules()) -> dict[str, Any]:
    episodes = [load_episode(path) for path in paths]
    models = {episode["model"] for episode in episodes}
    if len(models) > 1:
        raise SystemExit(f"one model at a time: these logs hold {', '.join(sorted(models))}")
    calls = [call for episode in episodes for call in episode["calls"]]
    total = {key: sum(call[key] or 0.0 for call in calls)
             for key in ("latency_s", "first_event_s", "thinking_s", "tool_s", "cost_usd")}
    again = [call["latency_s"] for call in calls if not call["look"]]
    result: dict[str, Any] = {
        "model": models.pop(), "episodes": len(episodes), "rules": asdict(rules),
        "calls": {"count": len(calls), **total,
                  "without_new_observation": {"count": len(again), "latency_s": sum(again)}},
        "small_calls": {key: sum(episode["small_calls"][key] for episode in episodes)
                        for key in ("count", "latency_s")},
        "arms": {}, "looks": [],
    }
    for n, episode in enumerate(episodes):
        for look in episode["looks"]:
            row = {"episode": n, **{key: look[key] for key in
                                    ("call_index", "phase", "tool", "steps", "latency_s")}}
            pairs = [difference(a, b, rules) for a, b in combinations(look["full"], 2)]
            row["full"], row["without"] = summarise(pairs) if pairs else None, {}
            for arm, answers in look["arms"].items() if pairs else ():
                compared = summarise([difference(a, b, rules) for a, b in product(answers, look["full"])])
                row["without"][arm] = {
                    **compared, "class": {level: verdict(compared, row["full"], level) for level in LEVELS}
                }
            result["looks"].append(row)
    for arm in WITHHELD:
        judged = [row for row in result["looks"] if arm in row["without"]]
        if not judged:
            continue
        time_s = sum(row["latency_s"] for row in judged)
        summary: dict[str, Any] = {"looks": len(judged)}
        for level in LEVELS:
            summary[level] = {
                "same_with_and_without": sum(row["without"][arm][level] for row in judged) / len(judged),
                "same_when_repeated": sum(row["full"][level] for row in judged) / len(judged),
            }
            for kind in CLASSES:
                rows = [row for row in judged if row["without"][arm]["class"][level] == kind]
                summary[level][kind] = {
                    "looks": len(rows), "share": len(rows) / len(judged),
                    "time_share": sum(row["latency_s"] for row in rows) / time_s,
                }
        summary["partial"] = [
            [row["episode"], row["call_index"]] for row in judged
            if row["without"][arm]["class"]["action"] == "informative"
            and row["without"][arm]["partial"] >= 0.5
        ]
        result["arms"][arm] = summary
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
    calls = result["calls"]
    print(f"{result['model']}: {result['episodes']} episodes, {calls['count']} calls, "
          f"{len(result['looks'])} looks, ${calls['cost_usd']:.2f} for these calls")
    if result["small_calls"]["count"]:
        print(f"not in any figure below or above: {result['small_calls']['count']} picture checks and "
              f"locating calls, {result['small_calls']['latency_s']:.1f} s")
    print(f"model time {calls['latency_s']:.1f} s = first event {calls['first_event_s']:.1f} "
          f"+ thinking {calls['thinking_s']:.1f} + tool call {calls['tool_s']:.1f} (+ rest)")
    again = calls["without_new_observation"]
    print(f"calls without a new observation (the move before was refused): {again['count']}, "
          f"{again['latency_s']:.1f} s")
    if "latency_fit" in result:
        fit = result["latency_fit"]
        print(f"latency = {fit['fixed_s']:.2f} s + {fit['s_per_output_token'] * 1000:.2f} ms/token "
              f"+ {fit['s_per_mb']:.2f} s/MB, R2 {fit['r2'] if fit['r2'] is None else round(fit['r2'], 3)}")
    print("\nsame action / heading / place, share of pairs, and the median distance of same actions")
    print("ep call phase      lat |         repeated         | "
          + " | ".join(f"{arm:^38}" for arm in result["arms"]))

    def rates(side: dict[str, Any] | None) -> str:
        if side is None:
            return " " * 24
        far = "-" if side["mm"] is None else f"{side['mm']:.0f} mm"
        return "/".join(f"{side[level]:.2f}" for level in LEVELS) + f" {far:>7}  "

    for row in result["looks"]:
        cells = []
        for arm in result["arms"]:
            got = row["without"].get(arm)
            kinds = "" if got is None else "/".join(got["class"][level][:4] for level in LEVELS)
            cells.append(f"{rates(got)}{kinds:<14}")
        print(f"{row['episode']:>2} {row['call_index']:>4} {row['phase']:<8} {row['latency_s']:>5.1f} | "
              f"{rates(row['full'])} | " + " | ".join(cells))
    for arm, got in result["arms"].items():
        print(f"\n{arm}: {got['looks']} looks judged; informative by action but partial "
              f"(episode, call): {got['partial']}")
        for level in LEVELS:
            part = got[level]
            print(f"  same {level}: {part['same_with_and_without']:.0%} of pairs with and without the "
                  f"observation, {part['same_when_repeated']:.0%} when only repeated")
            for kind in CLASSES:
                print(f"    {kind:<12} {part[kind]['looks']:>3}  {part[kind]['share']:>4.0%} of looks, "
                      f"{part[kind]['time_share']:>4.0%} of their model time")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("logs", nargs="+", type=Path)
    for name, default in asdict(Rules()).items():
        parser.add_argument(f"--{name.replace('_', '-')}", type=float, default=default)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    result = analyse(args.logs, Rules(**{name: getattr(args, name) for name in asdict(Rules())}))
    show(result)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
