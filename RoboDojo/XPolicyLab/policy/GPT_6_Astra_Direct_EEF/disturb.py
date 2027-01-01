"""A disturbance from outside during an episode (``L4_INSPECT_DISTURB``), for experiments.

The agent is not told. Both kinds fire once, the first time one of the task's objects (the
labels that begin with ``L4_INSPECT_DISTURB_LABEL``, default ``bowl``) has been lifted
``LIFT_M`` above where it stood, which is when the robot carries it:

``shift``  another object, one that still stands where it began, is moved
           ``L4_INSPECT_DISTURB_SHIFT_M`` metres (default 0.05) along the table, away from
           the middle of the other objects.
``take``   the carried object is put back where it stood, as if taken out of the jaws.

The trigger is an event of the task and not a time, so that it comes at the same point of
the work for an agent that is fast and one that is slow. This reads and writes simulator
state directly; nothing of it reaches the agent except through the cameras.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

SETTING = "L4_INSPECT_DISTURB"
KINDS = ("shift", "take")
LIFT_M = 0.08
#: An object counts as still standing where it began within this distance.
REST_M = 0.02


def install(task_env: Any, env: Mapping[str, str]) -> list[dict[str, Any]] | None:
    """Watch every simulator step of this episode; the returned list gets what happened."""
    kind = str(env.get(SETTING, "")).strip().lower()
    if kind in ("", "0"):
        return None
    if kind not in KINDS:
        raise ValueError(f"{SETTING}={kind!r}: expected one of {', '.join(KINDS)}")
    prefix = str(env.get("L4_INSPECT_DISTURB_LABEL", "bowl")).strip()
    shift_m = float(env.get("L4_INSPECT_DISTURB_SHIFT_M", "0.05"))
    # A negative value fires at the first step: a test of the injector without a model.
    lift_m = float(env.get("L4_INSPECT_DISTURB_LIFT_M", LIFT_M))
    layout = task_env.scene_manager.layout_manager
    labels = sorted(layout.get_labels_by_prefix(0, prefix))
    if len(labels) < (2 if kind == "shift" else 1):
        raise ValueError(f"{SETTING}={kind}: the task has too few objects labelled {prefix}*")
    objects = {
        label: layout.get_scene_object(0, layout.get_instance_name(0, label)) for label in labels
    }

    def pose(label: str) -> tuple[np.ndarray, Any]:
        position, orientation = objects[label].get_local_pose()
        return _numpy(position).reshape(-1)[:3].copy(), orientation

    start = {label: pose(label) for label in labels}
    events: list[dict[str, Any]] = []
    step = task_env.take_action
    count = {"steps": 0}

    def put(label: str, position: np.ndarray, orientation: Any) -> None:
        objects[label].set_local_pose(translation=position, orientation=orientation)
        objects[label]._apply_default_velocities()

    def check() -> None:
        now = {label: pose(label)[0] for label in labels}
        lifted = [label for label in labels if now[label][2] - start[label][0][2] > lift_m]
        if not lifted:
            return
        carried = lifted[0]
        event: dict[str, Any] = {
            "kind": kind,
            "env_step": count["steps"],
            "carried": carried,
            "carried_at": now[carried].round(4).tolist(),
        }
        if kind == "take":
            put(carried, *start[carried])
            event.update(moved=carried, to=start[carried][0].round(4).tolist())
        else:
            resting = [
                label
                for label in labels
                if label != carried and np.linalg.norm(now[label] - start[label][0]) < REST_M
            ]
            if not resting:
                event["skipped"] = "no object still stands where it began"
            else:
                moved = resting[0]
                others = np.mean(
                    [start[label][0][:2] for label in labels if label != moved], axis=0
                )
                away = now[moved][:2] - others
                norm = float(np.linalg.norm(away))
                away = away / norm if norm > 1e-6 else np.array([1.0, 0.0])
                target = now[moved].copy()
                target[:2] += shift_m * away
                put(moved, target, start[moved][1])
                event.update(
                    moved=moved, from_=now[moved].round(4).tolist(), to=target.round(4).tolist()
                )
        events.append(event)
        directory = env.get("L4_INSPECT_TRACE_DIR")
        if directory:
            path = Path(directory) / env.get("ROBODOJO_RUN_ID", "l4-inspect") / "disturbances.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(events, indent=1))
        print(f"[L4 inspect] disturbance: {event}", flush=True)

    def take_action(action: Any) -> Any:
        result = step(action)
        count["steps"] += 1
        if not events:
            check()
        elif "moved" in events[0] and count["steps"] == events[0]["env_step"] + 10:
            # Where the moved object is ten steps later: shows that the simulator took the move.
            events[0]["after_10_steps"] = pose(events[0]["moved"])[0].round(4).tolist()
            print(f"[L4 inspect] disturbance, 10 steps later: {events[0]}", flush=True)
        return result

    task_env.take_action = take_action
    print(f"[L4 inspect] disturbance armed: {kind} on {labels}", flush=True)
    return events


def _numpy(value: Any) -> np.ndarray:
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float64)
