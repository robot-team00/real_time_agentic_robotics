#!/usr/bin/env python3
"""Grasps that differ only in the angle and the depth of the hand, played without a model.

A stand-in for the Claude API (``fake_claude_api.py``) that answers with a fixed list of
grasps: pinch the outer rim of an untouched bowl, lift it, carry it, put it back. It is
started by ``tools/agent_offline_run.sh`` in place of the usual one:

    OFFLINE_STANDIN=tools/grasp_trials.py EVAL_NUM=5 ROBODOJO_LAYOUTS=1,2,4,5,7 \\
    L4_INSPECT_EEF_KEYPOSES=5 L4_INSPECT_KEYPOSE_CHECK=pass \\
        tools/agent_offline_run.sh stack_bowls --layouts 1,2,4,5,7 --round 0

Each of the ten bowls gets the four combinations of angle (straight, 35 degrees along the
wall) and depth (hand at z 0.803, 0.812) in four rounds. The places of the bowls come from
the layout files: this measures the grasp, not the model. ``--score`` reads the transcripts.

``--design distance`` varies how far the hand is from the middle of the bowl instead (74 or
82 mm), at both angles and at two places on the rim, in eight rounds.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_claude_api as api  # noqa: E402

#: Layouts with the 160 mm bowls: for each arm the bowl whose outer rim it takes.
BOWLS = {1: {"left": 0, "right": 2}, 2: {"left": 1, "right": 2}, 4: {"left": 2, "right": 0},
         5: {"left": 1, "right": 0}, 7: {"left": 1, "right": 2}}
TILTS, DEPTHS = (0, 35), (0.803, 0.812)
#: From the middle of the bowl to the hand, mm: what the model used was 69 to 82.
AIMS = (74, 78, 82)
#: The second design: the depth the model used most, and two places on the rim (degrees from
#: the middle of the outer side), so that no grasp of the first design is played again.
FAR, DEPTH, AROUND = (74, 82), 0.808, (8, -8)
HOLD = 0.012  # a held 160 mm bowl never read less in the recorded episodes
HOMES = {"left": (-0.3, -0.202), "right": (0.3, -0.202)}


def trials(layout: int, turn: int) -> list[dict[str, Any]]:
    out = []
    for arm, index in BOWLS[layout].items():
        number = 2 * list(BOWLS).index(layout) + (arm == "right")
        cell = (number + turn) % 4
        out.append({"layout": layout, "round": turn, "arm": arm, "bowl": index,
                    "tilt": TILTS[cell % 2], "z": DEPTHS[cell // 2],
                    "aim_mm": AIMS[(number + turn) % 3]})
    # Rounds 0 and 3 begin with the straight grasp, rounds 1 and 2 with the tilted one, and
    # each arm begins twice: neither the angle nor the arm goes with the order.
    return out if turn < 2 else out[::-1]


def distance_trials(layout: int, turn: int) -> list[dict[str, Any]]:
    """Eight cells for each bowl. The arm that begins follows the parity of the round, so for
    every bowl each distance, angle and place comes first in the episode as often as second."""
    out = []
    for arm, index in BOWLS[layout].items():
        number = 2 * list(BOWLS).index(layout) + (arm == "right")
        cell = turn ^ (3 * number % 8)
        out.append({"layout": layout, "round": turn, "arm": arm, "bowl": index,
                    "tilt": TILTS[cell >> 1 & 1], "z": DEPTH, "aim_mm": FAR[cell & 1],
                    "around": AROUND[cell >> 2]})
    return out[::-1] if turn.bit_count() % 2 else out


DESIGNS = {"tilt": trials, "distance": distance_trials}


def places(layout: int) -> list[tuple[float, float]]:
    root = Path(os.environ["ROBODOJO_ROOT"])
    path = root / f"Assets/Eval_Layout/RoboDojo/arx_x5/0/stack_bowls_{layout}.json"
    return [tuple(b["default_pos"][:2]) for b in json.loads(path.read_text())["Rigid"]["bowl"]]


def carry_direction(layout: int, index: int, start: tuple[float, float]) -> tuple[float, float]:
    """The direction that keeps the carried bowl farthest from the others, inside the reach."""
    all_places = places(layout)
    others = [p for i, p in enumerate(all_places) if i != index]
    best = None
    for degrees in range(0, 360, 15):
        d = (math.cos(math.radians(degrees)), math.sin(math.radians(degrees)))
        path = [(all_places[index][0] + s * d[0], all_places[index][1] + s * d[1])
                for s in (0.09, 0.18)]
        hand = (start[0] + 0.18 * d[0], start[1] + 0.18 * d[1])
        if not (-0.45 <= hand[0] <= 0.45 and -0.27 <= hand[1] <= 0.03):
            continue
        gap = min(math.dist(p, o) for p in path for o in others)
        if best is None or gap > best[0]:
            best = (gap, d)
    return best[1] if best else (0.0, 0.0)


class GraspTrials(api.FakeClaude):
    def __init__(self, layouts: list[int], turn: int, design: str = "tilt", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.trials = DESIGNS[design]
        self.layouts, self.turn, self.episode = layouts, turn, -1
        self.queue: list[tuple[str, list[list[dict[str, Any]]]]] = []

    # A step is (name, alternatives); an alternative is a list of keyposes.
    def _steps(self, trial: dict[str, Any]) -> list[tuple[str, list[list[dict[str, Any]]]]]:
        arm, side = trial["arm"], -1 if trial["arm"] == "left" else 1
        cx, cy = places(trial["layout"])[trial["bowl"]]
        around, reach = math.radians(trial.get("around", 0)), trial["aim_mm"] / 1000
        x, y = cx + side * reach * math.cos(around), cy + reach * math.sin(around)
        z, tilt = trial["z"], trial["tilt"]
        lean = math.radians(tilt)
        dx, dy = carry_direction(trial["layout"], trial["bowl"], (x, y))

        def pose(**axes: float) -> dict[str, float]:
            return {f"{arm}_{name}": round(value, 4) for name, value in axes.items()}

        def back(distance: float) -> dict[str, float]:
            # Back along the tool: up, and for a tilted hand outwards.
            return {"x": x + side * distance * math.sin(lean), "z": z + distance * math.cos(lean)}

        turned = lambda pitch: {"pitch_deg": pitch, "roll_deg": side * tilt, "yaw_deg": 0}  # noqa: E731
        grasp = [
            [pose(y=y, gripper=1.0, **back(0.07), **turned(pitch)), pose(x=x, z=z),
             pose(gripper=0.0), pose(z=z + rise)]
            for pitch in (0, 20, 35) for rise in (0.11, 0.085)
        ]
        carry = [[pose(x=x + s * dx / 2, y=y + s * dy / 2), pose(x=x + s * dx, y=y + s * dy)]
                 for s in (0.18, 0.12, 0.08)]
        level = [[pose(roll_deg=side * a / 2), pose(roll_deg=side * a)] for a in (35, 20)]
        down = [
            [pose(x=x, y=y, roll_deg=side * tilt), pose(z=z + 0.004), pose(gripper=1.0),
             pose(**back(0.09))],
            [pose(x=x, y=y), pose(z=z + 0.004), pose(gripper=1.0), pose(z=z + 0.09)],
        ]
        clear = [[pose(gripper=1.0, z=z + rise)] for rise in (0.13, 0.11, 0.09)] + [[pose(gripper=1.0)]]
        hx, hy = HOMES[arm]
        home = [[pose(x=hx, y=hy, z=high, pitch_deg=pitch, roll_deg=0, yaw_deg=0)]
                for high, pitch in ((0.97, 45), (0.922, 90), (0.95, 60))]
        steps = [("grasp", grasp), ("carry", carry)]
        if not tilt:
            steps.append(("level", level))
        return [*steps, ("down", down), ("clear", clear), ("home", home)]

    def _reply(self, request: dict[str, Any]) -> tuple[list[dict[str, Any]], str, dict | None]:
        messages = request["messages"]
        said = "\n".join(str(b.get("text") or b.get("content") or "")
                         for b in api._blocks(messages[-1].get("content")))
        if not any(m.get("role") == "assistant" for m in messages):
            self.episode += 1
            layout = self.layouts[self.episode % len(self.layouts)]
            self.queue = [(f"{json.dumps(t)} {name}", steps)
                          for t in self.trials(layout, self.turn) for name, steps in self._steps(t)]
            self.alternative = 0
        elif "_z=" not in said:  # refused: no new observation came with the answer
            self.alternative += 1
            name, steps = self.queue[0]
            if self.alternative >= len(steps):
                self.queue.pop(0)
                self.alternative = 0
                if name.endswith(" grasp"):  # out of reach: on to the next bowl
                    while self.queue and not self.queue[0][0].endswith(" grasp"):
                        self.queue.pop(0)
        else:
            self.queue.pop(0)
            self.alternative = 0
            # Nothing is held any more: do not carry, level or lower it.
            while self.queue and self.queue[0][0].rsplit(" ", 1)[1] in ("carry", "level", "down"):
                arm = json.loads(self.queue[0][0].rsplit(" ", 1)[0])["arm"]
                jaw = float(re.findall(rf"^{arm}_gripper=([\d.]+)", said, re.MULTILINE)[-1])
                # The text gives two decimals: 0.01 may be a thin rim that is still held.
                # Going on with an empty hand does no harm, letting go of a held bowl does;
                # ``score`` reads the exact values.
                if jaw >= 0.01:
                    break
                self.queue.pop(0)
        if not self.queue:
            name, arguments = "give_up", {"reason": "All grasps were played.", "hindsight": "None."}
        else:
            label, steps = self.queue[0]
            name = "move_eef"
            arguments = {"note": f"{label} {self.alternative}",
                         "keyposes": [{"targets": k, "expect": "-"} for k in steps[self.alternative]]}
        return [{"type": "tool_use", "id": f"toolu_fake_{uuid.uuid4().hex[:20]}", "name": name,
                 "input": arguments}], "tool_use", None


def score(paths: list[str]) -> list[dict[str, Any]]:
    """One row per grasp: which alternative was reachable and what the jaws read, in order."""
    rows: dict[str, dict[str, Any]] = {}
    for path in paths:
        episode = json.loads(Path(path).read_text())
        layout = int(Path(path).parent.name.split("-")[1])
        turns = episode["turns"]
        for turn, after in zip(turns, turns[1:] + [None]):
            for number, call in enumerate(turn["llm_calls"], 1):
                note = str((call.get("arguments") or {}).get("note") or "")
                if not note.startswith("{"):
                    continue
                key, name, alternative = note.rsplit(" ", 2)
                trial = json.loads(key)
                assert trial["layout"] == layout, (path, trial)
                row = rows.setdefault(key, {**trial, "path": path, "steps": {}})
                # A pose out of reach is asked about again in the same turn: only the
                # last call of a turn was played.
                if number < len(turn["llm_calls"]) or "states" not in (turn["decision"] or {}) and len(
                    call["arguments"]["keyposes"]) > 1:
                    row["steps"].setdefault(name, {"refused": 0})["refused"] += 1
                    continue
                jaw = f"{trial['arm']}_gripper"
                states = (turn["decision"] or {}).get("states") or []
                row["steps"].setdefault(name, {"refused": 0}).update(
                    alternative=int(alternative), step=turn["policy_step"],
                    targets=[k["targets"] for k in call["arguments"]["keyposes"]],
                    jaws=[s["jaws"][trial["arm"]] for s in states]
                    + ([round(after["observation"]["state"][jaw], 3)] if after else []))
    return list(rows.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--log", default=None)
    parser.add_argument("--layouts", default="1,2,4,5,7")
    parser.add_argument("--round", type=int, default=0)
    parser.add_argument("--design", choices=DESIGNS, default="tilt")
    parser.add_argument("--score", nargs="+", help="transcripts to read instead of serving")
    args = parser.parse_args()
    if args.score:
        print(json.dumps(score(args.score), indent=1))
        return
    simulated = os.environ.get("ROBODOJO_LAYOUTS", "").strip()
    if simulated and simulated.split(",") != args.layouts.split(","):
        parser.error(f"--layouts {args.layouts} is not what the simulator will play "
                     f"(ROBODOJO_LAYOUTS={simulated}): the grasps would aim at another layout's bowls")
    fake = GraspTrials([int(v) for v in args.layouts.split(",")], args.round, args.design, log_path=args.log)
    server = api.serve(fake, "127.0.0.1", args.port)
    print(f"stand-in for the Claude Messages API on port {server.server_address[1]}: grasp trials, "
          "no model is called", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
