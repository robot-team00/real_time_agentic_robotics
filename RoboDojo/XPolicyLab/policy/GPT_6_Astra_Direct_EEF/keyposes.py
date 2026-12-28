"""Several keyposes per call: the audit's second policy (P1).

With ``L4_INSPECT_EEF_KEYPOSES=N`` one ``move_eef`` call carries up to ``N``
grasp-point targets that are played in order without a new observation in
between. Where a call ends, and so where the model looks again, is the model's
own choice; in the stock policy (P0) the interface forces a look after every
move. Off (0) by default: the stock policy then runs with an unchanged prompt.

Two rules keep a sequence safe. The whole sequence is planned before anything
moves, so an unreachable keypose moves nothing. A gripper may be named only in
the last keypose, so a grasp is always looked at before the robot goes on.
``checked.py`` lifts the second rule, because it looks after every keypose.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np

from . import pose
from .inspect.policy import (
    InfrastructureFailure,
    MotionOutcome,
    RoboDojoActionSpec,
    _optional_int,
)
from .inspect.types import Action, ActionChunk, Observation
from .policy import EefAgentPolicy

SETTING = "L4_INSPECT_EEF_KEYPOSES"
MAX_KEYPOSES = 10


def keypose_limit(env: Mapping[str, str]) -> int:
    limit = _optional_int(env, SETTING, 0)
    if not 0 <= limit <= MAX_KEYPOSES:
        raise InfrastructureFailure(f"{SETTING}={limit} is outside 0 (off) to {MAX_KEYPOSES}")
    return limit


class KeyposeAgentPolicy(EefAgentPolicy):
    """``EefAgentPolicy`` whose ``move_eef`` takes a list of keyposes."""

    jaws_in_any_keypose = False

    def __init__(self, **kwargs: Any) -> None:
        self._max_keyposes = keypose_limit(kwargs.get("env") or {})
        if self._max_keyposes < 1:
            raise InfrastructureFailure(f"{SETTING} must be at least 1 for this policy")
        super().__init__(**kwargs)

    def reset(self) -> None:
        #: What each keypose of the sequence being played asks for, in order.
        self._steps: list[dict[str, Any]] = []
        super().reset()

    def _build_tools(self, action_spec: RoboDojoActionSpec) -> list[dict[str, Any]]:
        move, *others = super()._build_tools(action_spec)
        function = move["function"]
        properties = function["parameters"]["properties"]
        targets = properties["targets"]
        function["description"] = (
            f"Play 1 to {self._max_keyposes} keyposes in order, without a new "
            "observation in between. Each keypose is a map of absolute targets as "
            "described below; a dimension it does not name keeps the value of the "
            "keypose before it. A gripper may be named only in the last keypose. "
            "All keyposes are planned before the robot moves: if one is "
            "unreachable, none is played.\n\nEach keypose: "
            + function["description"]
        )
        function["parameters"] = {
            "type": "object",
            "properties": {
                "keyposes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": {"type": "number"},
                        "description": targets["description"],
                    },
                    "description": f"The keyposes in playing order, 1 to {self._max_keyposes}.",
                },
                "note": properties["note"],
            },
            "required": ["keyposes", "note"],
        }
        return [move, *others]

    def _system_message(self) -> str:
        intro, separator, notes = super()._system_message().partition("\n\nEmbodiment notes:")
        return f"{intro} {self._sequence_text()}{separator}{notes}"

    def _sequence_text(self) -> str:
        return (
            f"One move_eef call may carry up to {self._max_keyposes} "
            "keyposes, played in order with no observation in between. Put in one "
            "call what you can already decide from what you see, and end the call "
            "where you need to look again."
        )

    def _read_keypose(self, raw: Any) -> tuple[Any, str, str | None]:
        """The targets of one keypose, what is expected after it, and an error."""
        return raw, "", None

    def _handle_motion(
        self, name: str, arguments: Mapping[str, Any], observation: Observation
    ) -> MotionOutcome:
        del name
        keyposes = arguments.get("keyposes")
        if not isinstance(keyposes, list) or not keyposes:
            return self._repair("move_eef.keyposes must be a non-empty list of target maps")
        if len(keyposes) > self._max_keyposes:
            return self._repair(
                f"move_eef takes at most {self._max_keyposes} keyposes, got {len(keyposes)}"
            )
        values = {arm: self._measured_values(observation, arm) for arm in pose.ARMS}
        joints: dict[str, np.ndarray] = {}
        target_poses: dict[str, np.ndarray] = {}
        actions: list[Action] = []
        records: list[dict[str, Any]] = []
        steps: list[dict[str, Any]] = []
        jaws = dict(self._gripper_goals)
        told: dict[str, float] = {}
        grippers: dict[str, tuple[float, float]] = {}
        gripper_steps = 0
        for number, raw in enumerate(keyposes, start=1):
            targets, expect, error = self._read_keypose(raw)
            if error is None:
                by_arm, error = self._parse_targets(targets)
            if error:
                return self._repair(f"keypose {number}: {error}")
            assert by_arm is not None
            last = number == len(keyposes)
            named = [arm for arm, axes in by_arm.items() if "gripper" in axes]
            if named and not last and not self.jaws_in_any_keypose:
                return self._repair(
                    f"keypose {number} names {named[0]}_gripper, but only the last "
                    "keypose may move a gripper; end the call there and look first"
                )
            paths: dict[str, np.ndarray] = {}
            for arm in sorted(by_arm):
                axes = {axis: value for axis, value in by_arm[arm].items() if axis != "gripper"}
                if not axes:
                    continue
                if values[arm] is None:
                    raise InfrastructureFailure(
                        f"RoboDojo reported no usable {arm}_ee_pose; an absolute "
                        "Cartesian target cannot be built from a missing flange pose"
                    )
                values[arm] = {**values[arm], **axes}
                target = pose.values_to_pose(values[arm])
                path, failure = self._plan_arm(arm, target, start=joints.get(arm))
                if failure is not None:
                    return MotionOutcome(
                        chunk=None,
                        tool_result=(
                            f"keypose {number}: {arm} arm {failure.tool_result} "
                            "No keypose was played."
                        ),
                        repairable=failure.repairable,
                    )
                assert path is not None
                paths[arm] = path
                target_poses[arm] = target
            grippers = {
                arm: (
                    told.get(arm, self._measured_gripper(observation, arm)),
                    by_arm[arm]["gripper"],
                )
                for arm in named
            }
            arm_steps = self._arm_steps(paths)
            gripper_steps = self._gripper_steps(grippers)
            if arm_steps + gripper_steps > self._max_steps:
                return self._repair(
                    f"keypose {number} needs "
                    f"{(arm_steps + gripper_steps) / self.action_spec.control_hz:.1f}s at the "
                    f"safe speed, over the {self._max_duration_s:g}s cap for one keypose; "
                    "split it into smaller ones"
                )
            resampled = {
                arm: self._resample_path(path, arm_steps)
                for arm, path in paths.items()
                if arm_steps
            }
            for index in range(arm_steps + gripper_steps):
                data = self._held_action_data(observation)
                for arm, held in joints.items():
                    data[f"{arm}_arm_joint_state"] = held.copy()
                for arm, goal in jaws.items():
                    data[f"{arm}_ee_joint_state"][:] = goal
                for arm, waypoints in resampled.items():
                    data[f"{arm}_arm_joint_state"] = waypoints[min(index, arm_steps - 1)]
                if index >= arm_steps:
                    for arm, (_, goal) in grippers.items():
                        data[f"{arm}_ee_joint_state"][:] = goal
                actions.append(Action(data=data))
            for arm, path in paths.items():
                joints[arm] = np.asarray(path[-1], dtype=np.float32)
            told.update({arm: float(goal) for arm, (_, goal) in grippers.items()})
            jaws.update(told)
            named_values = {
                f"{arm}_{axis}": value
                for arm in sorted(by_arm)
                for axis, value in sorted(by_arm[arm].items())
            }
            if arm_steps + gripper_steps:
                actions[-1] = Action(data=actions[-1].data, meta={"keypose_end": number})
            steps.append(
                {
                    "named": named_values,
                    "expect": expect,
                    "target_poses": dict(target_poses),
                    "moved": {arm: target_poses[arm] for arm in paths},
                    "jaws": dict(jaws),
                }
            )
            records.append(
                {
                    "named": named_values,
                    **({"expect": expect} if expect else {}),
                    "arm_waypoints": arm_steps,
                    "gripper_waypoints": gripper_steps,
                }
            )
        if not actions:
            # Every named dimension already holds the value it was asked for.
            actions.append(Action(data=self._held_action_data(observation)))
        actions[-1] = Action(
            data=actions[-1].data, meta={**actions[-1].meta, "chunk_final": True}
        )
        self._steps = steps
        self._last_targets = dict(target_poses)
        self._gripper_goals = jaws
        text = self._accepted_text(len(actions), gripper_steps, target_poses)
        if len(keyposes) > 1:
            text = text.replace(" waypoints", f" waypoints through {len(keyposes)} keyposes", 1)
        return MotionOutcome(
            chunk=ActionChunk(
                actions=actions,
                control_hz=self.action_spec.control_hz,
                meta={
                    "trace": {
                        "tool": "move_eef",
                        "keyposes": records,
                        "plan_status": "Success",
                        "planned_waypoints": len(actions),
                        "gripper_waypoints": gripper_steps,
                    }
                },
            ),
            tool_result=text,
        )

    def _normalize_tool_calls(self, tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # Folding parallel calls is defined for single targets only.
        return tool_calls

    def audit_config(self) -> dict[str, Any]:
        config = super().audit_config()
        config["policy_config"]["max_keyposes"] = self._max_keyposes
        return config
