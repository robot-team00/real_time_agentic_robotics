"""Cartesian action surface for the RGB-only Inspect agent."""

from __future__ import annotations

import dataclasses
import json
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.policy import (
    InfrastructureFailure,
    JointAgentPolicy,
    MotionOutcome,
    RoboDojoActionSpec,
    _optional_bool,
    _optional_float,
    _optional_int,
)
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.trace import named_state, source_revision
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.types import (
    JOINT_CHANNELS,
    Action,
    ActionChunk,
    ActionSpace,
    Observation,
)

from . import geometry, pose, realtime

Planner = Callable[..., Mapping[str, Any]]

# How far one env step may carry a motion comes from the action spec's
# per-dimension ``max_step``, the way the upstream Inspect agent takes it from
# the embodiment's declaration rather than deciding a speed for itself. A fixed
# count cannot work: resampling is uniform, so a 480-waypoint CuRobo plan
# replayed as 15 joint targets asks for a jump the controller cannot track, and
# the arm lands hundreds of millimetres away.
#
# Upstream's playout cap. Nothing in the recorded sweep comes close, so this
# only exists to refuse a motion rather than silently compress it.
_DEFAULT_MAX_DURATION_S = 10.0
# The jaw is not limited by tracking but by dwell: it is one position-controlled
# degree of freedom, so what matters is how long its setpoint is held, not how
# finely its travel is divided. The embodiment declares what the jaw *can* do,
# its full range in four env steps; this asks for half again as many, leaving a
# full close at six steps and a small correction at one. Nothing measured so
# far separates four steps from six on grasp success, so this keeps the count
# the recorded sweep ran with rather than speeding the jaw up on a refactor.
_DEFAULT_GRIPPER_DWELL_STEP = 0.18

_LEGACY_KEYS = ("xyz", "quat", "arm", "left", "right")
# A gripper command at or below this is a request to close on something.
_CLOSED_COMMAND = 0.05


def _function(name: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters,
        },
    }


class EefAgentPolicy(JointAgentPolicy):
    """Inspect policy that asks the model for world-frame grasp-point dimensions."""

    motion_tool_name = "move_eef"

    def __init__(
        self,
        *,
        planner: Planner,
        finger_opening: Callable[[str], float | None] | None = None,
        cameras: Callable[[], Mapping[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        self._planner = planner
        # Proprioception for the local grasp skill: how far apart the fingers of
        # one arm really are, in metres. None when the caller has no robot.
        self._finger_opening = finger_opening
        self._cameras = cameras
        # The tool description quotes the playout cap, so the limits have to be
        # known before the base constructor builds the tools.
        env = kwargs.get("env") or {}
        self._max_duration_s = _optional_float(
            env, "L4_INSPECT_EEF_MAX_DURATION_S", _DEFAULT_MAX_DURATION_S
        )
        self._gripper_dwell_step = _optional_float(
            env, "L4_INSPECT_EEF_GRIPPER_DWELL_STEP", _DEFAULT_GRIPPER_DWELL_STEP
        )
        # Real-time variants (realtime.py). All are off by default, and with all
        # of them off the tools and the system message are the stock ones.
        self._rt = realtime.Settings(
            waypoints=_optional_int(env, "L4_INSPECT_RT_WAYPOINTS", 0),
            waypoints_free=_optional_bool(env, "L4_INSPECT_RT_WAYPOINTS_FREE", False),
            note=_optional_bool(env, "L4_INSPECT_RT_NOTE", True),
            predict=_optional_bool(env, "L4_INSPECT_RT_PREDICT", False),
            skills=_optional_bool(env, "L4_INSPECT_RT_SKILLS", False),
            free=_optional_bool(env, "L4_INSPECT_RT_FREE", False),
            overlay=_optional_bool(env, "L4_INSPECT_RT_OVERLAY", False),
            locate=_optional_bool(env, "L4_INSPECT_RT_LOCATE", False),
            grasp_check=_optional_bool(env, "L4_INSPECT_RT_GRASP_CHECK", False),
            pace=_optional_bool(env, "L4_INSPECT_RT_PACE", False),
            ahead=_optional_bool(env, "L4_INSPECT_RT_AHEAD", False),
            look=_optional_bool(env, "L4_INSPECT_RT_LOOK", False),
            repeat=_optional_bool(env, "L4_INSPECT_RT_REPEAT", False),
            slow=_optional_bool(env, "L4_INSPECT_RT_SLOW", False),
            slow_max=_optional_float(env, "L4_INSPECT_RT_SLOW_MAX", 3.0),
            guard_mm=_optional_float(env, "L4_INSPECT_RT_GUARD_MM", 25.0),
        )
        problem = self._rt.problem()
        if problem:
            raise InfrastructureFailure(problem)
        for key, value in (
            ("L4_INSPECT_EEF_MAX_DURATION_S", self._max_duration_s),
            ("L4_INSPECT_EEF_GRIPPER_DWELL_STEP", self._gripper_dwell_step),
        ):
            if not np.isfinite(value) or value <= 0.0:
                raise InfrastructureFailure(f"{key} must be finite and > 0")
        super().__init__(**kwargs)
        limits = self._declared_step_limits()
        located = ActionSpace(JOINT_CHANNELS).offsets()
        self._arm_step_limits: dict[str, np.ndarray] = {}
        self._gripper_step_limits: dict[str, float] = {}
        for arm in pose.ARMS:
            start, size = located[f"{arm}_arm_joint_state"]
            self._arm_step_limits[arm] = limits[start : start + size]
            start, _ = located[f"{arm}_ee_joint_state"]
            # The declaration is a ceiling on what the jaw can do; the dwell
            # margin is this policy asking for less than that.
            self._gripper_step_limits[arm] = min(
                float(limits[start]), self._gripper_dwell_step
            )

    @property
    def _max_steps(self) -> int:
        return max(1, int(np.ceil(self._max_duration_s * self.action_spec.control_hz)))

    def reset(self) -> None:
        self._last_targets: dict[str, np.ndarray] = {}
        self._gripper_goals: dict[str, float] = {}
        # Motions accepted from the model that are still to be played without
        # asking it again, and what to tell it about them at the next call.
        self._queue: list[dict[str, Any]] = []
        self._queue_total = 0
        self._queue_source = ""
        self._local_report: list[str] = []
        self._reported = ""
        self._closed_arms: set[str] = set()
        self._locate_calls = 0
        self._planner_s = 0.0
        # Self-paced thinking: the effort the conversation is at, and the one the
        # model asked for with its last motion.
        self._effort_base = str(getattr(self._client, "reasoning_effort", "") or "medium")
        self._effort_now = self._effort_base
        self._effort_wanted = self._effort_base
        # Planning ahead: the reply already asked for while a motion plays.
        self._ahead: dict[str, Any] | None = None
        self._sequence_stopped = False
        # Look and commit marks: the marks of the sequence in progress, the reply
        # to a look that is waiting for its commit point, and whether the model
        # asked to see the end of the sequence before it is asked again.
        self._look_plan: dict[str, int] | None = None
        self._look: dict[str, Any] | None = None
        self._no_ahead = False
        # The images a locate call refers to, when they are not the newest ones.
        self._locate_view: tuple[Observation, dict[str, Any]] | None = None
        # Every executed move, for repeat: per arm, what it named and where it went.
        self._moves: list[dict[str, Any]] = []
        # The arm command each step starts from, for slowing a step down.
        self._pace_start: dict[str, np.ndarray] = {}
        super().reset()

    # ------------------------------------------------------------------ #
    # Tool surface
    # ------------------------------------------------------------------ #

    def _build_tools(self, action_spec: RoboDojoActionSpec) -> list[dict[str, Any]]:
        terminal_tools = super()._build_tools(action_spec)[1:]
        move = _function(
            "move_eef",
            (
                "Move to absolute world-frame grasp-point targets. Name only the "
                "dimensions you intend to change; every unnamed dimension holds "
                "its observed value, so lowering one hand 2 cm is a single "
                "entry. Positions are metres. Orientation is three angles in "
                "degrees measured from a straight-down grasp, not absolute "
                "world angles: at "
                "pitch_deg=roll_deg=yaw_deg=0 the outward tool axis points at "
                "world -z. pitch_deg turns about world +x (0 is straight down, "
                "+90 is horizontal pointing at world +y), roll_deg about world "
                "+y, and yaw_deg about world +z, which is the jaw rotation of a "
                "straight-down grasp. Naming dimensions of both arms moves them "
                "simultaneously along time-aligned paths. The motion plays at a "
                "fixed safe speed, so how long it takes follows from how far it "
                f"goes; a move needing over {self._max_duration_s:g}s is refused "
                "and has to be split. A gripper value named alongside a pose "
                "moves the jaw only after the arm has arrived, so naming both "
                "in one call is a safe way to grasp at a pose. "
                f"Per-dimension bounds: {pose.bounds_text()}."
            ),
            {
                "type": "object",
                "properties": {
                    "targets": {
                        "type": "object",
                        "additionalProperties": {"type": "number"},
                        "description": (
                            "Map of dimension name to value. Valid names: "
                            + ", ".join(pose.labels())
                        ),
                    },
                    "note": {
                        "type": "string",
                        "description": (
                            "What you observe right now and why you chose this "
                            "motion, in one or two plain sentences."
                        ),
                    },
                },
                "required": ["targets", "note"],
            },
        )
        return realtime.tools(self._rt, move, terminal_tools, _function)

    def _system_message(self) -> str:
        return (
            "You are controlling a real robot embodiment named "
            "'robodojo-arx-x5'. You receive RGB camera images, the current "
            "world-frame grasp-point state of both arms in the same 14 dimensions "
            "move_eef takes, arm joint angles as context you cannot command, "
            "and a task instruction. Move with move_eef by "
            "naming only the world-frame dimensions you want to change. "
            "Cartesian targets must be estimated from RGB; no depth or "
            "world-coordinate query is available. Respond with exactly one tool "
            "call per turn. After each motion the next observation reports how "
            "far the grasp point ended up from what you asked for, so check it "
            "before assuming a motion landed. Two budgets run down at once and "
            f"whichever empties first ends the episode: {self._max_llm_calls} "
            "LLM calls, one per turn, and the environment's own step limit, "
            "reported with each observation as the env steps remaining. A "
            "motion spends env steps in proportion to how far it travels, so a "
            "small correction is cheap and a long reach is not."
            f"\n\nEmbodiment notes:\n{self.action_spec.docs.strip()}"
            + realtime.system_text(self._rt)
            + self._realtime_clock_text()
        )

    def _realtime_clock_text(self) -> str:
        """What the model is told when the world keeps running while it thinks."""
        if str(self._env.get("L4_INSPECT_REALTIME", "0")).strip().lower() not in (
            "1",
            "true",
            "yes",
        ):
            return ""
        hz = float(self.action_spec.control_hz) * float(
            self._env.get("L4_INSPECT_REALTIME_FACTOR", "1.0")
        )
        return (
            "\n\nReal-time clock: the world does not pause while you think. The env "
            "steps remaining are a time budget, and every second you take to answer "
            f"spends {hz:g} of them with the robot holding still, exactly as a second "
            "of motion does. Anything that is moving, slipping or falling keeps doing "
            "so while you think, and the images you are answering are that much older "
            "when your motion starts. Thinking is by far the largest cost: decide "
            "quickly, and never spend a call on something you could have foreseen."
        )

    # ------------------------------------------------------------------ #
    # Observation
    # ------------------------------------------------------------------ #

    def _state_block(self, observation: Observation) -> str:
        """Render the 14 Cartesian dimensions, then joints as read-only context.

        The Cartesian vector leads and is emitted in ``pose.labels()`` order, so
        it is dimension-for-dimension the space ``move_eef`` targets are
        absolute in. That alignment is the whole point: an absolute target only
        says where to go, so the model needs its starting point named the same
        way to reason about a correction at all.

        Joint angles follow as context the model cannot command. Their two
        gripper dimensions are the same quantity as ``<arm>_gripper`` above, so
        they are left out rather than repeated under a second name.
        """
        measured = {arm: self._measured_values(observation, arm) for arm in pose.ARMS}
        lines = [
            f"Instruction: {observation.instruction or ''}",
            "World-frame grasp-point state, named as move_eef takes them "
            "(metres; degrees from the straight-down reference):",
        ]
        for label in pose.labels():
            arm, _, axis = label.partition("_")
            if axis == "gripper":
                lines.append(f"{label}={self._measured_gripper(observation, arm):.2f}")
            elif measured[arm] is None:
                # Never silently drop a dimension: a missing line reads as
                # "nothing to say about it" when it means the reference the
                # model is about to aim from is not there.
                lines.append(f"{label}=unavailable")
            elif axis in pose.ANGLE_AXES:
                lines.append(f"{label}={measured[arm][axis]:.1f}")
            else:
                lines.append(f"{label}={measured[arm][axis]:.4f}")
        joints = named_state(self.action_spec.labels, observation.state)
        for arm in pose.ARMS:
            joints.pop(f"{arm}_gripper", None)
        lines.append("Arm joint angles, radians, for context; not commandable:")
        lines.extend(f"{label}={value:.4f}" for label, value in joints.items())
        return "\n".join(lines)

    # Crosses of the overlay, per arm: magenta and cyan read on any background.
    _CROSS_COLORS = {"left": (255, 0, 255), "right": (0, 255, 255)}

    def _camera_models(self, observation: Observation) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Intrinsics for each image as sent, and its camera-to-world transform."""
        if self._cameras is None:
            return {}
        try:
            raw = self._cameras() or {}
        except Exception:
            return {}
        models = {}
        for name, image in observation.images.items():
            if name not in raw:
                continue
            K, T = raw[name]
            height, width = np.asarray(image).shape[:2]
            if abs(float(K[0, 0]) - 1.0) < 1e-9:
                continue  # no focal length known for this camera type
            models[name] = (geometry.scaled_intrinsics(K, width, height), np.asarray(T))
        return models

    def _overlay(self, observation: Observation) -> tuple[Observation, str]:
        """Draw each arm's grasp point into the images and list its pixels."""
        models = self._camera_models(observation)
        if not models:
            return observation, ""
        images = {name: np.array(image, copy=True) for name, image in observation.images.items()}
        lines = []
        for arm in pose.ARMS:
            measured = self._measured_values(observation, arm)
            if measured is None:
                continue
            point = (measured["x"], measured["y"], measured["z"])
            seen = []
            for name, (K, T) in models.items():
                pixel = geometry.project(K, T, point)
                if pixel is None:
                    continue
                if geometry.draw_cross(images[name], pixel[0], pixel[1], self._CROSS_COLORS[arm]):
                    seen.append(f"'{name}' ({pixel[0]:.0f}, {pixel[1]:.0f})")
            if seen:
                lines.append(f"{arm} grasp point pixel (u, v): " + ", ".join(seen))
        sizes = ", ".join(
            f"'{name}' {image.shape[1]}x{image.shape[0]}" for name, image in images.items()
        )
        text = f"Image sizes (width x height): {sizes}"
        if lines:
            text += "\n" + "\n".join(lines)
        dump = self._env.get("L4_INSPECT_RT_OVERLAY_DUMP")
        if dump:
            # For checking the calibration by eye: the images as the model gets them.
            from PIL import Image

            Path(dump).mkdir(parents=True, exist_ok=True)
            for name, image in images.items():
                Image.fromarray(image).save(Path(dump) / f"step{observation.step:04d}_{name}.jpg")
        return dataclasses.replace(observation, images=images), text

    def _finger_gap_text(self) -> str:
        if self._finger_opening is None:
            return ""
        gaps = []
        for arm in pose.ARMS:
            opening = self._finger_opening(arm)
            if opening is not None:
                gaps.append(f"{arm} {opening * 1000:.1f} mm")
        return "Measured finger gap: " + ", ".join(gaps) if gaps else ""

    def _locate(self, arguments: Mapping[str, Any], observation: Observation) -> MotionOutcome:
        """Answer a locate call: pixels of the latest images to world positions."""
        points = arguments.get("points")
        if not isinstance(points, list) or not points:
            return self._repair("locate.points must be a non-empty list")
        if len(points) > realtime.MAX_LOCATE_POINTS:
            return self._repair(
                f"locate takes at most {realtime.MAX_LOCATE_POINTS} points per call"
            )
        if self._locate_view is not None:
            # The answer to a look: the pixels are those of the look's pictures.
            observation, models = self._locate_view
        else:
            models = self._camera_models(observation)
        if not models:
            return MotionOutcome(
                chunk=None, tool_result="locate is unavailable: no camera calibration."
            )

        def ray(entry: Mapping[str, Any], camera: str, u: str, v: str):
            name = entry.get(camera)
            if name not in models:
                raise ValueError(f"unknown camera {name!r}; cameras: {', '.join(models)}")
            pixel = []
            for key in (u, v):
                value = entry.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"{key!r} must be a number")
                pixel.append(float(value))
            height, width = np.asarray(observation.images[name]).shape[:2]
            if not (0 <= pixel[0] <= width and 0 <= pixel[1] <= height):
                raise ValueError(
                    f"pixel ({pixel[0]:g}, {pixel[1]:g}) is outside '{name}' ({width}x{height})"
                )
            K, T = models[name]
            return geometry.pixel_ray(K, T, pixel[0], pixel[1])

        lines = []
        for index, entry in enumerate(points, start=1):
            if not isinstance(entry, Mapping):
                return self._repair(f"locate point {index} must be an object")
            label = str(entry.get("label") or f"point {index}")
            try:
                first = ray(entry, "camera", "u", "v")
                if entry.get("camera_b") is not None:
                    if entry.get("camera_b") == entry.get("camera"):
                        raise ValueError("camera_b must be a different camera")
                    found = geometry.triangulate(first, ray(entry, "camera_b", "u_b", "v_b"))
                    if found is None:
                        lines.append(f"{label}: the two lines of sight do not meet; no position.")
                        continue
                    position, gap = found
                    verdict = (
                        ""
                        if gap <= realtime.LOCATE_MAX_GAP_M
                        else " The pixels are probably not the same physical point: "
                        "do not rely on this position."
                    )
                    lines.append(
                        f"{label}: x={position[0]:.4f}, y={position[1]:.4f}, z={position[2]:.4f} "
                        f"(two views; lines of sight pass {gap * 1000:.0f} mm apart).{verdict}"
                    )
                    continue
                z = entry.get("z", pose.TABLE_SURFACE_Z)
                if isinstance(z, bool) or not isinstance(z, (int, float)):
                    raise ValueError("'z' must be a number")
                position = geometry.on_plane(first, float(z))
                if position is None:
                    lines.append(f"{label}: the line of sight does not reach z={float(z):.3f}.")
                else:
                    lines.append(
                        f"{label}: x={position[0]:.4f}, y={position[1]:.4f} if it is at "
                        f"z={float(z):.3f} (one view, on that horizontal plane)."
                    )
            except ValueError as error:
                return self._repair(f"locate {label}: {error}")
        self._locate_calls += 1
        return MotionOutcome(chunk=None, tool_result="\n".join(lines))

    def _observation_message(self, observation: Observation) -> dict[str, Any]:
        extra = []
        if self._rt.overlay:
            observation, text = self._overlay(observation)
            if text:
                extra.append(text)
        elif self._rt.locate:
            sizes = ", ".join(
                f"'{name}' {np.asarray(image).shape[1]}x{np.asarray(image).shape[0]}"
                for name, image in observation.images.items()
            )
            extra.append(f"Image sizes (width x height): {sizes}")
        if self._rt.grasp_check:
            gap = self._finger_gap_text()
            if gap:
                extra.append(gap)
        message = super()._observation_message(observation)
        for text in extra:
            message["content"][0]["text"] += "\n" + text
        arrival = self._arrival_text(observation)
        if arrival:
            message["content"][0]["text"] += "\n" + arrival
        if self._local_report:
            report, self._local_report = self._local_report, []
            message["content"][0]["text"] += (
                "\nExecuted without consulting you since your last call: "
                + " ".join(report)
            )
            # Kept for the trace: the transcript holds no observation text.
            self._reported = " ".join(report)
        return message

    def _arrival_text(self, observation: Observation) -> str:
        """Report how far the previous motion ended up from what was requested."""
        pending, self._last_targets = self._last_targets, {}
        parts = []
        for arm, target in sorted(pending.items()):
            measured = self._measured_pose(observation, arm)
            if measured is None:
                continue
            # Both sides are stored as flange poses because that is what the
            # planner takes, but the model reasons in grasp points, and the
            # two distances differ whenever the orientation missed as well.
            reached = pose.pose_to_values(measured)
            wanted = pose.pose_to_values(target)
            offset = float(
                np.linalg.norm(
                    [reached[axis] - wanted[axis] for axis in pose.POSITION_AXES]
                )
            )
            angle = pose.orientation_error_deg(measured[3:7], target[3:7])
            parts.append(f"{arm} {offset * 1000:.0f} mm and {angle:.1f} deg away")
        if not parts:
            return ""
        return (
            "Arrival check for the previous move_eef target: "
            + "; ".join(parts)
            + "."
        )

    @staticmethod
    def _measured_pose(observation: Observation, arm: str) -> np.ndarray | None:
        raw = np.asarray(
            observation.state.get(f"{arm}_ee_pose", []), dtype=np.float64
        ).reshape(-1)
        if raw.size < 7 or not np.isfinite(raw[:7]).all():
            return None
        if float(np.linalg.norm(raw[3:7])) <= 1e-8:
            return None
        return raw[:7]

    def _measured_values(
        self, observation: Observation, arm: str
    ) -> dict[str, float] | None:
        measured = self._measured_pose(observation, arm)
        if measured is None:
            return None
        return pose.pose_to_values(measured)

    @staticmethod
    def _measured_gripper(observation: Observation, arm: str) -> float:
        raw = np.asarray(
            observation.state.get(f"{arm}_ee_joint_state", [0.0]), dtype=np.float64
        ).reshape(-1)
        return float(raw[0]) if raw.size else 0.0

    # ------------------------------------------------------------------ #
    # Motion
    # ------------------------------------------------------------------ #

    def _is_motion_tool(self, name: str) -> bool:
        return (
            name == self.motion_tool_name
            or (self._rt.skills and name in realtime.SKILL_NAMES)
            or (self._rt.free and name in realtime.FREE_NAMES)
            or (self._rt.locate and name == realtime.LOCATE_NAME)
            or (self._rt.repeat and name == realtime.REPEAT_NAME)
            or (self._rt.look and name == realtime.PROCEED_NAME)
        )

    def act(self, observation: Observation) -> ActionChunk:
        """Play queued motions first; ask the model only when none is left."""
        started = time.monotonic()
        # Model time of this call that runs while the robot moves.
        hidden_s = 0.0
        if self._look is None and self._look_due():
            hidden_s = self._ask_look(observation)
        look = self._look
        if look is None or (self._queue and self._next_index() < look["commit"]):
            chunk = self._next_queued_chunk(observation)
            if chunk is not None:
                if hidden_s:
                    chunk.meta["realtime_charge_s"] = max(
                        0.0, time.monotonic() - started - hidden_s
                    )
                if look is not None:
                    before_commit = look["commit"] - self._next_index()
                    self._pace(chunk, look, observation, 1 + max(0, before_commit))
                elif self._ahead is not None:
                    self._pace(chunk, self._ahead, observation, 1 + len(self._queue))
                return chunk
        self._reported = ""
        chunk = None
        waited_s = 0.0
        unseen: dict[str, Any] | None = None
        ahead, self._ahead = self._ahead, None
        self._look = None
        prepared = look or ahead
        if prepared is not None:
            kind = "look" if look is not None else "ahead"
            record = prepared["record"]
            refuted = self._prepared_refuted(prepared, observation, kind)
            if refuted is None:
                # The reply was asked for while the robot moved. Of its latency
                # only what the motion did not cover is still to be waited for.
                elapsed_s = 0.0
                if prepared["remaining"] is not None and observation.remaining_steps is not None:
                    elapsed_s = (
                        prepared["remaining"] - observation.remaining_steps
                    ) / float(self.action_spec.control_hz)
                waited_s = max(0.0, float(record["latency_s"]) - max(0.0, elapsed_s))
                record[kind] = "used"
                record[f"{kind}_overlap_s"] = float(record["latency_s"]) - waited_s
                record["policy_step_used"] = int(observation.step)
                self._sequence_stopped = False
                # Rendered before the next motion is planned: the arrival report
                # in it is about the motion that has just ended. The model sees
                # it with the request made below.
                unseen = self._observation_message(observation)
                self._locate_view = prepared.get("view")
                try:
                    chunk = super().act(
                        observation,
                        user_turn=prepared["user_turn"],
                        answered=(prepared["response"], record),
                    )
                finally:
                    self._locate_view = None
            else:
                record[kind] = "dropped"
                record["validation_error"] = f"asked while moving, dropped: {refuted}"
                self._effort_now = prepared["effort_before"]
                self._effort_wanted = prepared["effort_wanted_before"]
                if self._queue:
                    self._stop_queue(refuted)
                # What the dropped request had reported is still news to the model.
                self._local_report = [*prepared.get("report", []), *self._local_report]
        if chunk is None:
            self._sequence_stopped = False
            chunk = super().act(observation)
        if self._reported and isinstance(chunk.meta.get("trace"), dict):
            chunk.meta["trace"]["local_report"] = self._reported
        if self._rt.ahead or self._rt.look:
            # What the real-time clock charges for this decision: the time spent
            # here plus the part of an earlier reply that was still outstanding.
            # A request made for a look or ahead runs while the motion plays, so
            # it is not charged now.
            charge_s = max(0.0, time.monotonic() - started - hidden_s) + waited_s
            chunk.meta["realtime_charge_s"] = charge_s
            moving = isinstance(chunk.meta.get("trace"), dict) and not any(
                action.meta.get("request_stop") for action in chunk.actions
            )
            if self._rt.ahead and moving and self._look_plan is None and not self._no_ahead:
                self._ask_ahead(observation, charge_s, unseen)
                if self._ahead is not None:
                    self._pace(chunk, self._ahead, None, 1 + len(self._queue))
        return chunk

    def _pace(
        self,
        chunk: ActionChunk,
        prepared: Mapping[str, Any],
        observation: Observation | None,
        steps_left: int,
    ) -> None:
        """Slow a step that is played while a model call is open.

        The robot should arrive about when the answer does. A robot cannot know
        that time, so it paces itself by the latency of the last calls, and the
        actual latency only caps the result: once the answer is there, nothing
        is slowed any more. ``observation`` is None for the step that starts as
        the request leaves.
        """
        trace = chunk.meta.get("trace")
        if not self._rt.slow or not isinstance(trace, dict) or "arm_waypoints" not in trace:
            return
        hz = float(self.action_spec.control_hz)
        record = prepared["record"]
        earlier = [
            float(entry["latency_s"]) for entry in self._transcript if entry is not record
        ][-3:]
        expected = sum(earlier) / len(earlier) if earlier else float(record["latency_s"])
        elapsed_s = 0.0
        if (
            observation is not None
            and prepared["remaining"] is not None
            and observation.remaining_steps is not None
        ):
            elapsed_s = max(0.0, (prepared["remaining"] - observation.remaining_steps) / hz)
        budget_s = min(expected, float(record["latency_s"])) - elapsed_s
        arm_steps = int(trace["arm_waypoints"])
        wanted = int(round(budget_s / max(1, steps_left) * hz)) - (len(chunk.actions) - arm_steps)
        wanted = min(wanted, int(round(arm_steps * self._rt.slow_max)))
        if arm_steps < 1 or wanted <= arm_steps or observation is None and not chunk.actions:
            return
        arm_keys = [f"{arm}_arm_joint_state" for arm in pose.ARMS]
        first = chunk.actions[0].data
        # Where the arms are now: the last command of the step before.
        knots = {
            key: np.stack(
                [np.asarray(self._pace_start.get(key, first[key]), dtype=np.float32)]
                + [np.asarray(action.data[key], dtype=np.float32) for action in chunk.actions[:arm_steps]]
            )
            for key in arm_keys
        }
        at = np.linspace(0.0, float(arm_steps), wanted + 1)[1:]
        source = np.arange(arm_steps + 1, dtype=np.float64)
        slowed = []
        for index in range(wanted):
            data = {key: np.array(value, copy=True) for key, value in first.items()}
            for key in arm_keys:
                data[key] = np.stack(
                    [np.interp(at[index], source, knots[key][:, joint]) for joint in range(knots[key].shape[1])]
                ).astype(np.float32)
            meta = {"chunk_final": True} if arm_steps == len(chunk.actions) and index == wanted - 1 else {}
            slowed.append(Action(data=data, meta=meta))
        chunk.actions[:arm_steps] = slowed
        trace["slowed_from_waypoints"] = arm_steps
        trace["arm_waypoints"] = wanted
        trace["planned_waypoints"] = len(chunk.actions)

    def _next_index(self) -> int:
        """Number of the sequence step that is played next (1 is the first)."""
        return self._queue_total - len(self._queue) + 1

    def _look_due(self) -> bool:
        plan = self._look_plan
        return bool(plan and self._queue and self._next_index() == plan["after"] + 1)

    def _ask_look(self, observation: Observation) -> float:
        """Send the pictures of a look; the answer is used at the commit point.

        Returns the seconds the request took, which the robot spends moving.
        """
        plan, self._look_plan = self._look_plan, None
        assert plan is not None
        if self._queue_guard(observation) is not None:
            return 0.0  # the step before missed: the sequence stops, no look
        if self._calls >= self._max_llm_calls - 1:
            self._stop_queue("no model call is left for the look")
            return 0.0
        effort_before, wanted_before = self._effort_now, self._effort_wanted
        report = list(self._local_report)
        view = (observation, self._camera_models(observation))
        user = self._observation_message(observation)
        user["content"][0]["text"] += "\n\n" + realtime.look_text(
            plan["after"], plan["commit"], self._queue_total, self._rt.repeat
        )
        user_turn = [user, *self._after_user_turn()]
        started = time.monotonic()
        response = self._client.complete([*self._messages, *user_turn], self._tools)
        latency_s = time.monotonic() - started
        self._calls += 1
        record = self._record_turn(
            response, policy_step=observation.step, repair_attempt=0, latency_s=latency_s
        )
        record["look"] = "pending"
        record["look_after"] = plan["after"]
        record["commit_from"] = plan["commit"]
        self._sequence_stopped = False
        self._look = {
            "user_turn": user_turn,
            "response": response,
            "record": record,
            "remaining": observation.remaining_steps,
            "commit": plan["commit"],
            "view": view,
            "report": report,
            "effort_before": effort_before,
            "effort_wanted_before": wanted_before,
        }
        return latency_s

    def _after_user_turn(self) -> list[dict[str, Any]]:
        """An effort change, when the model asked for another pace."""
        if not self._rt.pace or self._effort_wanted == self._effort_now:
            return []
        self._effort_now = self._effort_wanted
        return [{"role": "system", "effort": self._effort_now}]

    def _ask_ahead(
        self, observation: Observation, charge_s: float, unseen: dict[str, Any] | None
    ) -> None:
        """Ask for the motion after the one just accepted, while that one plays."""
        if self._calls >= self._max_llm_calls - 1:
            return
        effort_before, wanted_before = self._effort_now, self._effort_wanted
        if unseen is not None:
            # The model has not seen this observation yet: the motion now starting
            # was itself planned ahead.
            user = unseen
            user["content"][0]["text"] += "\n\n" + realtime.AHEAD_TEXT
        else:
            user = {"role": "user", "content": [{"type": "text", "text": realtime.AHEAD_TEXT}]}
        user_turn = [user, *self._after_user_turn()]
        started = time.monotonic()
        response = self._client.complete([*self._messages, *user_turn], self._tools)
        latency_s = time.monotonic() - started
        self._calls += 1
        record = self._record_turn(
            response, policy_step=observation.step, repair_attempt=0, latency_s=latency_s
        )
        record["ahead"] = "pending"
        remaining = observation.remaining_steps
        if remaining is not None:
            # The request leaves when this decision's own wait is over.
            remaining -= int(round(charge_s * float(self.action_spec.control_hz)))
        self._ahead = {
            "user_turn": user_turn,
            "response": response,
            "record": record,
            "remaining": remaining,
            "effort_before": effort_before,
            "effort_wanted_before": wanted_before,
        }

    def _prepared_refuted(
        self, prepared: Mapping[str, Any], observation: Observation, kind: str
    ) -> str | None:
        """Why a reply asked for while the robot moved may not be used, or None."""
        response = prepared["response"]
        if kind == "ahead":
            # Planned without pictures of the result: only a motion can be played.
            if isinstance(response.get("refusal"), Mapping):
                return "the model refused"
            calls = (response["choices"][0]["message"].get("tool_calls")) or []
            allowed = {"move_eef"} | ({realtime.REPEAT_NAME} if self._rt.repeat else set())
            if len(calls) != 1 or calls[0]["function"]["name"] not in allowed:
                return "the answer was not a single motion call"
        if self._sequence_stopped:
            return "the motion stopped early"
        missed = self._queue_guard(observation)
        if missed:
            return missed
        if self._finger_opening is not None:
            for arm in sorted(self._closed_arms):
                opening = self._finger_opening(arm)
                if opening is not None and opening < realtime.EMPTY_FINGER_OPENING_M:
                    return f"the {arm} jaws are closed on nothing"
        return None

    def _next_queued_chunk(self, observation: Observation) -> ActionChunk | None:
        if not self._queue:
            return None
        stop = self._queue_guard(observation)
        while self._queue and stop is None:
            item = self._queue[0]
            index = self._queue_total - len(self._queue) + 1
            if item.get("require") == "held":
                # The gripper reading is the command after RoboDojo's clamp, and
                # reads 0.00 for an empty hand and for a thin object alike. Only
                # the fingers' own position can show an empty hand, so without
                # it the lift is always played and the model judges from the
                # images.
                arm = str(item["arm"])
                opening = self._finger_opening(arm) if self._finger_opening else None
                item.pop("require")
                if opening is not None:
                    self._local_report.append(
                        f"after closing, the {arm} fingers are {opening * 1000:.1f} mm apart;"
                    )
                    if opening < realtime.EMPTY_FINGER_OPENING_M:
                        stop = f"the {arm} jaws closed completely, so nothing is held"
                        break
            if self._rt.grasp_check and self._finger_opening is not None:
                lost = None
                for arm in sorted(self._closed_arms):
                    if float(item["targets"].get(f"{arm}_gripper", 0.0)) > _CLOSED_COMMAND:
                        continue  # this step opens the jaws anyway
                    opening = self._finger_opening(arm)
                    if opening is not None and opening < realtime.EMPTY_FINGER_OPENING_M:
                        lost = arm
                        break
                if lost is not None:
                    self._closed_arms.discard(lost)
                    stop = (
                        f"the {lost} jaws are closed completely (finger gap 0.0 mm), "
                        "so nothing is held"
                    )
                    break
            outcome = self._single_motion({"targets": item["targets"]}, observation)
            if outcome.chunk is not None:
                self._note_gripper_commands(item["targets"])
                self._queue.pop(0)
                trace = outcome.chunk.meta["trace"]
                trace["local"] = True
                trace["source"] = self._queue_source
                trace["sequence_index"] = index
                trace["sequence_total"] = self._queue_total
                trace["label"] = item.get("label")
                self._local_report.append(
                    f"step {index} of {self._queue_total}"
                    f" ({item.get('label') or 'waypoint'}) played"
                    + (f" as move {trace.get('move')};" if self._rt.repeat else ";")
                )
                if not self._queue:
                    self._local_report.append("the sequence is complete.")
                return outcome.chunk
            # Another pose can cure a planner refusal, and nothing else.
            item.setdefault("refusal", outcome.tool_result)
            item.setdefault("first_label", item.get("label") or "waypoint")
            fallbacks = item.get("fallbacks") or []
            if fallbacks and not outcome.repairable:
                item["targets"] = fallbacks.pop(0)
                item["label"] = f"{item['first_label']}, alternative pose"
                continue
            stop = (
                f"step {index} of {self._queue_total}"
                f" ({item['first_label']}) was refused: {item['refusal']}"
            )
        self._stop_queue(stop)
        return None

    def _stop_queue(self, stop: str | None) -> None:
        dropped = len(self._queue)
        self._queue = []
        self._look_plan = None
        self._sequence_stopped = True
        self._local_report.append(
            f"the sequence stopped because {stop}; its last {dropped} step(s) were not executed."
        )

    def _queue_guard(self, observation: Observation) -> str | None:
        """Stop a sequence whose last step did not land where it was sent."""
        for arm, target in sorted(self._last_targets.items()):
            measured = self._measured_pose(observation, arm)
            if measured is None:
                continue
            reached = pose.pose_to_values(measured)
            wanted = pose.pose_to_values(target)
            miss = [reached[axis] - wanted[axis] for axis in pose.POSITION_AXES]
            # Stopping short from above is contact with the table or the object,
            # which a descent is meant to end in: the notes tell the model that
            # naming a lower z is safe. Only a sideways miss, or ending below
            # the target, says the motion went wrong.
            miss[2] = min(miss[2], 0.0)
            offset_mm = 1000.0 * float(np.linalg.norm(miss))
            if offset_mm > self._rt.guard_mm:
                return (
                    f"the {arm} grasp point ended {offset_mm:.0f} mm from the step before"
                )
        return None

    def _handle_motion(
        self,
        name: str,
        arguments: Mapping[str, Any],
        observation: Observation,
    ) -> MotionOutcome:
        if self._rt.pace and name == "move_eef":
            arguments = dict(arguments)
            pace = arguments.pop(realtime.PACE_FIELD, None)
            if pace not in realtime.PACE_LEVELS:
                return self._repair(
                    f"'{realtime.PACE_FIELD}' must be one of {list(realtime.PACE_LEVELS)}"
                )
            self._effort_wanted = (
                realtime.PACE_ROUTINE_EFFORT if pace == "routine" else self._effort_base
            )
        if name == realtime.LOCATE_NAME and self._rt.locate:
            return self._locate(arguments, observation)
        if name == realtime.PROCEED_NAME and self._rt.look:
            return self._proceed(observation)
        self._no_ahead = False
        if name == realtime.REPEAT_NAME and self._rt.repeat:
            steps, error = realtime.replay_steps(self._moves, arguments)
            if error:
                return self._repair(error)
            for step in steps:
                _, error = self._parse_targets(step["targets"])
                if error:
                    return self._repair(f"repeat ({step['label']}): {error}")
            return self._start_sequence(steps, observation, source="repeat", marks=arguments)
        if name in realtime.FREE_NAMES and self._rt.free:
            targets, error = realtime.free_targets(
                name, arguments, self._measured_values(observation, str(arguments.get("arm")))
            )
            if error:
                return self._repair(error)
            outcome = self._single_motion({"targets": targets}, observation)
            if outcome.chunk is not None and isinstance(outcome.chunk.meta.get("trace"), dict):
                outcome.chunk.meta["trace"]["source"] = name
            return outcome
        if name in realtime.SKILL_NAMES and self._rt.skills:
            steps, error = realtime.expand_skill(
                name, arguments, self._measured_values(observation, str(arguments.get("arm")))
            )
            if error:
                return self._repair(error)
            for step in steps:
                for targets in (step["targets"], *(step.get("fallbacks") or [])):
                    _, error = self._parse_targets(targets)
                    if error:
                        return self._repair(f"{name} ({step['label']}): {error}")
            return self._start_sequence(steps, observation, source=name)
        if self._rt.waypoints and "waypoints" in arguments:
            raw = arguments.get("waypoints")
            if not isinstance(raw, list) or not raw:
                return self._repair("move_eef.waypoints must be a non-empty list of dimension maps")
            if len(raw) > self._rt.waypoints:
                return self._repair(
                    f"move_eef takes at most {self._rt.waypoints} waypoints per call, got {len(raw)}"
                )
            for index, entry in enumerate(raw, start=1):
                _, error = self._parse_targets(entry)
                if error:
                    return self._repair(f"waypoint {index}: {error}")
            if self._rt.waypoints_free and len(raw) > 1:
                for index, entry in enumerate(raw, start=1):
                    if any(str(key).endswith("_gripper") for key in entry):
                        return self._repair(
                            f"waypoint {index} moves a gripper, but a sequence of waypoints is "
                            "for free-space motion only. Send the free-space part alone, and "
                            "move the gripper in a call with a single waypoint so that you see "
                            "the result before going on."
                        )
            steps = [{"targets": dict(entry), "label": "waypoint"} for entry in raw]
            return self._start_sequence(
                steps, observation, source="waypoints", marks=arguments
            )
        return self._single_motion(arguments, observation)

    def _note_gripper_commands(self, targets: Mapping[str, Any]) -> None:
        """Remember which arms were last told to close, for the grasp check."""
        for arm in pose.ARMS:
            value = targets.get(f"{arm}_gripper")
            if value is None:
                continue
            if float(value) <= _CLOSED_COMMAND:
                self._closed_arms.add(arm)
            else:
                self._closed_arms.discard(arm)

    def _start_sequence(
        self,
        steps: list[dict[str, Any]],
        observation: Observation,
        *,
        source: str,
        marks: Mapping[str, Any] | None = None,
    ) -> MotionOutcome:
        """Plan and return the first step now, and queue the rest.

        Every later step is planned from the pose the robot has actually
        reached, at the next ``act``, so the sequence needs no model call and no
        planning from a predicted start.
        """
        first, rest = steps[0], steps[1:]
        look_after, commit_from = None, len(steps) + 1
        if self._rt.look and marks is not None:
            look_after, commit_from, error = realtime.parse_marks(marks, len(steps))
            if error:
                return self._repair(error)
        outcome = self._single_motion({"targets": first["targets"]}, observation)
        if outcome.chunk is None:
            return outcome
        # Steps of an older sequence that a look's answer replaces.
        replaced = len(self._queue)
        self._look_plan = None
        if look_after is not None and look_after < len(steps):
            self._look_plan = {"after": look_after, "commit": commit_from}
        # A look after the last step is the ordinary question at the end, and
        # says that the model wants to see the result before it plans on.
        self._no_ahead = look_after == len(steps)
        self._note_gripper_commands(first["targets"])
        self._queue = [dict(step) for step in rest]
        self._queue_total = len(steps)
        self._queue_source = source
        self._local_report = []
        trace = outcome.chunk.meta["trace"]
        trace["source"] = source
        trace["sequence_index"] = 1
        trace["sequence_total"] = len(steps)
        trace["label"] = first.get("label")
        text = outcome.tool_result
        if rest:
            text = (
                f"Accepted a sequence of {len(steps)} steps. Step 1: "
                + text.removeprefix("Accepted: ")
                + f" Steps 2 to {len(steps)} follow without consulting you, each planned "
                "from the pose actually reached. The next observation reports where the "
                "sequence ended and why."
            )
        if self._look_plan is not None:
            text += (
                f" Pictures are taken after step {look_after} and sent to you while the "
                "robot plays on"
                + (
                    f"; it does not start step {commit_from} before your answer."
                    if commit_from <= len(steps)
                    else "."
                )
            )
        if replaced:
            text += f" The {replaced} step(s) left of the earlier sequence are dropped."
        return MotionOutcome(chunk=outcome.chunk, tool_result=text)

    def _proceed(self, observation: Observation) -> MotionOutcome:
        """The answer to a look that lets the rest of the sequence run."""
        if not self._queue:
            # Nothing was held back. One held step, so that fresh pictures follow.
            hold = Action(data=self._held_action_data(observation), meta={"chunk_final": True})
            return MotionOutcome(
                chunk=ActionChunk(
                    actions=[hold],
                    control_hz=self.action_spec.control_hz,
                    meta={"trace": {"tool": realtime.PROCEED_NAME, "planned_waypoints": 1}},
                ),
                tool_result="No step of a sequence is waiting. Fresh pictures follow.",
            )
        first = self._next_index()
        chunk = self._next_queued_chunk(observation)
        if chunk is None:
            report, self._local_report = self._local_report, []
            return MotionOutcome(
                chunk=None, tool_result="Not played: " + " ".join(report), repairable=False
            )
        return MotionOutcome(
            chunk=chunk,
            tool_result=(
                f"Proceeding: steps {first} to {self._queue_total} are played as planned. "
                "The next observation reports where the sequence ended and why."
            ),
        )

    def _single_motion(
        self,
        arguments: Mapping[str, Any],
        observation: Observation,
    ) -> MotionOutcome:
        legacy = [key for key in _LEGACY_KEYS if key in arguments]
        if legacy:
            return self._repair(
                f"move_eef no longer takes {legacy[0]!r}. Name world-frame "
                'dimensions instead, for example {"targets": {"left_z": 0.90, '
                '"left_yaw_deg": -90}}.'
            )
        by_arm, error = self._parse_targets(arguments.get("targets"))
        if error:
            return self._repair(error)
        assert by_arm is not None

        paths: dict[str, np.ndarray] = {}
        target_poses: dict[str, np.ndarray] = {}
        for arm in sorted(by_arm):
            axes = {
                axis: value
                for axis, value in by_arm[arm].items()
                if axis != "gripper"
            }
            if not axes:
                continue
            measured = self._measured_values(observation, arm)
            if measured is None:
                raise InfrastructureFailure(
                    f"RoboDojo reported no usable {arm}_ee_pose; an absolute "
                    "Cartesian target cannot be built from a missing flange pose"
                )
            target_pose = pose.values_to_pose({**measured, **axes})
            path, failure = self._plan_arm(arm, target_pose)
            if failure is not None:
                return MotionOutcome(
                    chunk=None,
                    tool_result=f"{arm} arm {failure.tool_result} Neither arm moved.",
                    repairable=failure.repairable,
                )
            assert path is not None
            paths[arm] = path
            target_poses[arm] = target_pose

        grippers = {
            arm: (self._measured_gripper(observation, arm), overrides["gripper"])
            for arm, overrides in by_arm.items()
            if overrides.get("gripper") is not None
        }
        # The jaw moves only once the arm has arrived. Closing it while the
        # hand is still travelling sweeps the object out of the way before the
        # grasp, which is the most common complaint in the recorded give_up
        # reasons. Sequencing costs the jaw's own waypoints on top of the
        # arm's, which is why the derivation adds the two phases.
        arm_steps = self._arm_steps(paths)
        gripper_steps = self._gripper_steps(grippers)
        steps = arm_steps + gripper_steps
        if steps > self._max_steps:
            return self._repair(
                f"this motion needs {steps / self.action_spec.control_hz:.1f}s at "
                f"the safe speed, over the {self._max_duration_s:g}s playout cap; "
                "split it into smaller motions"
            )
        if steps == 0:
            # Every named dimension already holds the value it was asked for.
            arm_steps = steps = 1
        # The count is never clamped to the planner's own point count.
        # Resampling interpolates along the planned polyline, so asking for
        # more waypoints than CuRobo returned adds points on that same
        # collision-checked path; clamping instead would be the compression
        # this derivation exists to avoid, only in miniature.
        synchronized = {
            arm: self._resample_path(path, arm_steps) for arm, path in paths.items()
        }
        actions = []
        for index in range(steps):
            data = self._held_action_data(observation)
            for arm in by_arm:
                if arm in synchronized:
                    # Both arms travel over the same waypoints and arrive
                    # together, then hold while the jaws move.
                    data[f"{arm}_arm_joint_state"] = synchronized[arm][
                        min(index, arm_steps - 1)
                    ]
                if arm in grippers and index >= arm_steps:
                    data[f"{arm}_ee_joint_state"][:] = grippers[arm][1]
            actions.append(
                Action(
                    data=data,
                    meta={"chunk_final": True} if index == steps - 1 else {},
                )
            )

        self._last_targets = dict(target_poses)
        # Latched after the waypoints are built, so the arm travels to the
        # release pose still holding the previous grip and only lets go on
        # arrival.
        for arm, (_, target) in grippers.items():
            self._gripper_goals[arm] = float(target)
        trace = {
            "tool": "move_eef",
            "mode": "bimanual" if len(by_arm) == 2 else "single_arm",
            "arms": {
                arm: {
                    "named": {
                        f"{arm}_{axis}": value
                        for axis, value in sorted(by_arm[arm].items())
                    },
                    "target_pose": (
                        target_poses[arm].round(6).tolist()
                        if arm in target_poses
                        else None
                    ),
                    "source_waypoints": len(paths[arm]) if arm in paths else 0,
                }
                for arm in sorted(by_arm)
            },
            "plan_status": "Success",
            # Planner time since the last accepted motion, refused plans included.
            "planner_s": self._take_planner_s(),
            "planned_waypoints": steps,
            "arm_waypoints": arm_steps,
            "gripper_waypoints": gripper_steps,
            "normalized_from_parallel_calls": bool(
                arguments.get("_normalized_from_parallel_calls")
            ),
        }
        self._pace_start = {
            key: np.asarray(observation.state[key], dtype=np.float32).copy()
            for key in ("left_arm_joint_state", "right_arm_joint_state")
        }
        # Kept for repeat: what this move named, and the whole pose it was sent to.
        executed: dict[str, Any] = {}
        for arm, named in by_arm.items():
            measured = self._measured_values(observation, arm) or {}
            executed[arm] = {
                "named": dict(named),
                "full": {**measured, **{a: v for a, v in named.items() if a != "gripper"}},
            }
        self._moves.append(executed)
        trace["move"] = len(self._moves)
        text = self._accepted_text(steps, gripper_steps, target_poses)
        if self._rt.repeat:
            text += f" This is move {len(self._moves)}."
        return MotionOutcome(
            chunk=ActionChunk(
                actions=actions,
                control_hz=self.action_spec.control_hz,
                meta={"trace": trace},
            ),
            tool_result=text,
        )

    def _take_planner_s(self) -> float:
        spent, self._planner_s = self._planner_s, 0.0
        return round(spent, 4)

    def _accepted_text(
        self,
        steps: int,
        gripper_steps: int,
        target_poses: Mapping[str, np.ndarray],
    ) -> str:
        text = f"Accepted: playing {steps} waypoints"
        text += f" ({steps / self.action_spec.control_hz:.1f}s)."
        if gripper_steps:
            text += (
                f" The last {gripper_steps} move the gripper, once the arm has "
                "arrived."
            )
        if target_poses:
            text += " The next observation reports how close the grasp point landed."
        return text

    def _parse_targets(
        self, raw: Any
    ) -> tuple[dict[str, dict[str, float]] | None, str | None]:
        if not isinstance(raw, Mapping) or not raw:
            return None, (
                "move_eef.targets must be a non-empty object of dimension "
                "name to value"
            )
        valid = pose.labels()
        by_arm: dict[str, dict[str, float]] = {}
        for raw_label, raw_value in raw.items():
            label = str(raw_label)
            if label not in valid:
                return None, (
                    f"unknown dimension {label!r}; valid names: {', '.join(valid)}"
                )
            if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
                return None, (
                    f"value for {label!r} must be a finite number, got {raw_value!r}"
                )
            value = float(raw_value)
            if not np.isfinite(value):
                return None, (
                    f"value for {label!r} must be a finite number, got {raw_value!r}"
                )
            low, high = pose.bounds(label)
            if not low <= value <= high:
                return None, (
                    f"target for {label!r} is outside [{low:.4g}, {high:.4g}]"
                )
            arm, _, axis = label.partition("_")
            by_arm.setdefault(arm, {})[axis] = value
        return by_arm, None

    def _plan_arm(
        self, arm: str, target_pose: np.ndarray
    ) -> tuple[np.ndarray | None, MotionOutcome | None]:
        started = time.monotonic()
        planned = self._planner(arm=arm, target_pose=target_pose)
        self._planner_s += time.monotonic() - started
        if planned.get("status") != "Success" or planned.get("position") is None:
            status = str(planned.get("status", "Fail"))
            return None, MotionOutcome(
                chunk=None,
                tool_result=(
                    f"pose unreachable (planner status: {status}). The robot did "
                    "not move; choose another pose."
                ),
                repairable=False,
            )
        path = np.asarray(planned["position"], dtype=np.float32)
        if path.ndim != 2 or path.shape[1] != 6 or not np.isfinite(path).all():
            raise InfrastructureFailure(
                f"EEF planner returned path shape {path.shape}; expected finite (N, 6)"
            )
        if len(path) == 0:
            raise InfrastructureFailure("EEF planner returned an empty joint path")
        return path, None

    def _declared_step_limits(self) -> np.ndarray:
        """The per-step budget for each of the 14 joint-space dimensions.

        The embodiment's declaration governs. A dimension that declares nothing
        is one whose whole range already fits inside a step, so its range is the
        only bound left to apply.
        """
        labels = self.action_spec.labels
        declared = self.action_spec.max_step or (None,) * len(labels)
        span = self.action_spec.high - self.action_spec.low
        limits = np.asarray(
            [
                span[index] if entry is None else entry
                for index, entry in enumerate(declared)
            ],
            dtype=np.float64,
        )
        if not np.isfinite(limits).all() or bool(np.any(limits <= 0.0)):
            offenders = [
                label for label, limit in zip(labels, limits, strict=True) if limit <= 0.0
            ]
            raise InfrastructureFailure(
                "every action dimension needs a positive per-step budget to "
                f"derive a waypoint count from; {offenders} have none"
            )
        return limits

    def _arm_steps(self, paths: Mapping[str, np.ndarray]) -> int:
        """Waypoints needed to keep every joint under its declared per-step limit.

        Resampling is uniform over the planned path, so the travel one env step
        asks for is the path's travel divided by the count. A CuRobo plan can
        double back, so the per-joint total variation is the honest measure of
        that travel; end-to-end displacement would under-count a detour. Each
        joint is measured against its own limit, since a declaration is
        per-dimension and nothing says the six move alike.
        """
        steps = 0
        for arm, path in paths.items():
            if len(path) < 2:
                continue
            travel = np.abs(np.diff(path, axis=0)).sum(axis=0)
            needed = np.ceil(travel / self._arm_step_limits[arm]).max()
            steps = max(steps, int(needed))
        return steps

    def _gripper_steps(self, grippers: Mapping[str, tuple[float, float]]) -> int:
        """Env steps the jaw's setpoint is held for, scaled to its travel."""
        steps = 0
        for arm, (start, target) in grippers.items():
            travel = abs(target - start)
            steps = max(
                steps, int(np.ceil(travel / self._gripper_step_limits[arm]))
            )
        return steps

    @staticmethod
    def _resample_path(path: np.ndarray, steps: int) -> np.ndarray:
        """Resample to ``steps`` waypoints ending on the planned target.

        The planner's first point is where the arm already is, so it is not a
        waypoint: commanding it spends an env step standing still, and at
        ``steps == 1`` it would be the only thing commanded and the arm would
        never set off. Sampling starts one interval in, as upstream's
        interpolation does, which also makes every interval exactly the travel
        the step count was derived from.
        """
        source = np.linspace(0.0, 1.0, len(path))
        target = np.linspace(0.0, 1.0, steps + 1)[1:]
        return np.stack(
            [np.interp(target, source, path[:, joint]) for joint in range(6)],
            axis=1,
        ).astype(np.float32)

    def _normalize_tool_calls(
        self, tool_calls: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Fold several parallel move_eef calls into the one call per turn."""
        if len(tool_calls) < 2:
            return tool_calls
        merged: dict[str, float] = {}
        notes: list[str] = []
        for call in tool_calls:
            function = call.get("function") or {}
            if function.get("name") != "move_eef":
                return tool_calls
            try:
                arguments = json.loads(function.get("arguments") or "")
            except (TypeError, json.JSONDecodeError):
                return tool_calls
            targets = arguments.get("targets")
            if not isinstance(targets, Mapping):
                return tool_calls
            for label, value in targets.items():
                if str(label) in merged:
                    return tool_calls
                merged[str(label)] = value
            note = arguments.get("note")
            if isinstance(note, str) and note.strip():
                notes.append(note.strip())
        combined: dict[str, Any] = {
            "targets": merged,
            "note": " | ".join(notes),
            "_normalized_from_parallel_calls": True,
        }
        return [
            {
                "id": str(tool_calls[0].get("id") or "bimanual-call"),
                "type": "function",
                "function": {
                    "name": "move_eef",
                    "arguments": json.dumps(combined),
                },
            }
        ]

    @staticmethod
    def _repair(message: str) -> MotionOutcome:
        return MotionOutcome(chunk=None, tool_result=message, repairable=True)

    def _held_action_data(self, observation: Observation) -> dict[str, np.ndarray]:
        """Hold the arms where they are and the jaws on what they were told.

        The jaw cannot hold by echoing its own reading. RoboDojo reports
        ``<arm>_ee_joint_state`` from the previous command after its
        20%-of-range clamp, not from the finger position, so re-sending it
        parks the jaw at the width it already has: the position error, and with
        it the grip force, goes to zero and the object slides out of a closed
        hand during the next transfer. Re-sending the value the model last
        asked for keeps the clamp a full 20% ahead of the fingers, which is the
        same squeeze the closing phase applied. Until the model has named a
        jaw, the reading is all there is.
        """
        data = {
            name: np.asarray(observation.state[name], dtype=np.float32).copy()
            for name in (
                "left_arm_joint_state",
                "left_ee_joint_state",
                "right_arm_joint_state",
                "right_ee_joint_state",
            )
        }
        for arm, goal in self._gripper_goals.items():
            data[f"{arm}_ee_joint_state"][:] = goal
        return data

    def audit_config(self) -> dict[str, Any]:
        config = super().audit_config()
        config["adapter"] = "robodojo-agent-l4-inspect-eef"
        # The base adapter hashes only itself. This surface is the other half
        # of what drives the run, so a trace from it has to cover both.
        config["code"] = source_revision(Path(__file__).resolve().parent)
        labels = pose.labels()
        config["embodiment"] = {
            **config["embodiment"],
            "labels": list(labels),
            "low": [pose.bounds(label)[0] for label in labels],
            "high": [pose.bounds(label)[1] for label in labels],
            # A Cartesian dimension has no honest per-step budget: how far one
            # env step carries it depends on the arm's pose. The budget that
            # governs is declared in joint space and reported below.
            "max_step": None,
            "rotation_reference_quat_wxyz": list(pose.TOP_DOWN_QUAT_WXYZ),
            # Per dimension, where the reference the absolute targets are
            # measured against was read from. Aligned with "labels".
            "state_reference_keys": list(pose.state_reference_keys()),
            "joint_labels": list(self.action_spec.labels),
            # The per-step budget every waypoint count is derived from, so a
            # trace shows what actually governed the run. Aligned with
            # "joint_labels".
            "joint_max_step": [float(value) for value in self._declared_step_limits()],
        }
        config["policy_config"]["model_action_space"] = "eef"
        config["policy_config"]["max_duration_s"] = self._max_duration_s
        config["policy_config"]["gripper_dwell_step"] = self._gripper_dwell_step
        config["policy_config"]["realtime"] = self._rt.as_record()
        return config
