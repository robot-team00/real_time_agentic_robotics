"""The start of an episode without the long calls of the audit.

``L4_INSPECT_LOCATE_FIRST=1``, on top of any of the policies here. The audit found two
things in the first calls of ``stack_bowls``: every recorded episode began with the same
move, both tools tilted down so that the hand cameras see the table, and most of the long
calls after it worked out from the pictures where the bowls are.

So the opening move is played without asking. While the arms move, a small separate call
points at the objects in the first head picture, in pixels; code turns the pixels into world
places with the camera's calibration. The planning model gets those places with its first
observation, as text, once: the conversation is only ever added to.

The model does not see the pose the arms began in, but tasks ask it to bring them back
there. So it is told that pose too.

The small call sees one picture and the task. It decides nothing. If it fails or finds
nothing the planning model is told nothing and looks for itself, as the stock agent does.

What this takes for granted: a calibrated head camera, and that the top edges of the
objects lie at a known height (``L4_INSPECT_LOCATE_TOP_Z``), since one picture has no depth.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np

from . import pose
from .inspect import audit_log, claude_messages
from .inspect.policy import (
    InfrastructureFailure,
    _optional_bool,
    _optional_float,
    encode_jpeg_data_uri,
)
from .inspect.types import ActionChunk, Observation
from .policy import EefAgentPolicy

SETTING = "L4_INSPECT_LOCATE_FIRST"
MODEL_SETTING = "L4_INSPECT_LOCATE_MODEL"
TOP_SETTING = "L4_INSPECT_LOCATE_TOP_Z"
DEFAULT_MODEL = "claude-haiku-5-5"
DEFAULT_TOP_Z = 0.82
CAMERA = "cam_head"
EFFORT = "low"
MAX_TOKENS = 4000
ATTEMPTS = 2
#: How long the episode waits for the places once the opening move has ended.
MAX_WAIT_S = 20.0
LOCATE_LOG = "locate_requests.jsonl"
#: The middle of what the recorded episodes began with.
OPENING = {
    "left_pitch_deg": 45.0,
    "left_z": 0.97,
    "right_pitch_deg": 45.0,
    "right_z": 0.97,
}
OPENING_TEXT = (
    "The robot has already played a fixed opening move: both tools were lifted and tilted "
    "so that the hand cameras see the table. The pose the episode began in, and the one to "
    "return to when the task asks for the starting pose, is the one before that move: {start}."
)
#: World x and y of the table, and the radii an answer may give, in metres.
TABLE = ((-0.7, 0.7), (-0.6, 0.5))
RADII = (0.01, 0.25)

# The wording measured offline on 13 recorded first pictures.
LOCATE_SYSTEM = (
    "You point at objects in a picture from a fixed camera that looks down at a robot's "
    "table. The picture is {width} pixels wide and {height} high; u counts from the left "
    "edge, v from the top edge.\n"
    "Find every object on the table that the task is about. For each one give three pixels "
    "of its top edge (for a bowl: the ellipse of its rim): the middle of the ellipse, its "
    "leftmost point and its rightmost point. Give your best estimate; do not calculate "
    "anything else."
)
_PIXEL = {
    "type": "object",
    "properties": {"u": {"type": "number"}, "v": {"type": "number"}},
    "required": ["u", "v"],
    "additionalProperties": False,
}
LOCATE_FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "objects": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "middle": _PIXEL,
                        "leftmost": _PIXEL,
                        "rightmost": _PIXEL,
                    },
                    "required": ["name", "middle", "leftmost", "rightmost"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["objects"],
        "additionalProperties": False,
    },
}

#: Returns the head camera's 3x3 intrinsics and its 4x4 camera-to-world matrix.
Camera = Callable[[], tuple[np.ndarray, np.ndarray]]


def locate_first(env: Mapping[str, str]) -> bool:
    return _optional_bool(env, SETTING, False)


def with_locate_first(policy_class: type[EefAgentPolicy]) -> type[EefAgentPolicy]:
    """The same policy, with the opening described at the top of this file."""
    return type(f"LocateFirst{policy_class.__name__}", (LocateFirst, policy_class), {})


def on_plane(
    pixel: Mapping[str, float], z: float, intrinsics: np.ndarray, camera_to_world: np.ndarray
) -> np.ndarray:
    """World x and y where the line of sight through a pixel meets the plane at height z.

    The simulator's cameras look along their own -z axis, with +y up in the picture.
    """
    right = (float(pixel["u"]) - intrinsics[0, 2]) / intrinsics[0, 0]
    down = (float(pixel["v"]) - intrinsics[1, 2]) / intrinsics[1, 1]
    ray = camera_to_world[:3, :3] @ np.array([right, -down, -1.0])
    origin = camera_to_world[:3, 3]
    if ray[2] >= -1e-6:
        raise ValueError("the pixel does not look down at the table")
    return (origin + (z - origin[2]) / ray[2] * ray)[:2]


def places(
    objects: list[Mapping[str, Any]],
    z: float,
    intrinsics: np.ndarray,
    camera_to_world: np.ndarray,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Name, x, y and radius of every object pointed at, and what was left out and why."""
    found: list[dict[str, Any]] = []
    dropped: list[str] = []
    for item in objects:
        name = " ".join(str(item["name"]).replace("_", " ").split())[:40]
        try:
            middle, left, right = (
                on_plane(item[key], z, intrinsics, camera_to_world)
                for key in ("middle", "leftmost", "rightmost")
            )
        except ValueError as error:
            dropped.append(f"{name}: {error}")
            continue
        radius = float(right[0] - left[0]) / 2
        if not all(low <= at <= high for at, (low, high) in zip(middle, TABLE)):
            dropped.append(f"{name}: x {middle[0]:.3f}, y {middle[1]:.3f} is off the table")
        elif not RADII[0] <= radius <= RADII[1]:
            dropped.append(f"{name}: radius {radius:.3f}")
        else:
            found.append(
                {
                    "name": name,
                    "x": round(float(middle[0]), 4),
                    "y": round(float(middle[1]), 4),
                    "radius": round(radius, 4),
                }
            )
    return found, dropped


class LocateFirst:
    """Mixin in front of an ``EefAgentPolicy``; see ``with_locate_first``."""

    def __init__(self, *, head_camera: Camera, **kwargs: Any) -> None:
        env = kwargs.get("env") or {}
        self._head_camera = head_camera
        self._locate_model = str(env.get(MODEL_SETTING) or DEFAULT_MODEL).strip()
        self._top_z = _optional_float(env, TOP_SETTING, DEFAULT_TOP_Z)
        super().__init__(**kwargs)
        if not getattr(self._client, "uses_messages_api", lambda: True)():
            raise InfrastructureFailure(f"{SETTING}=1 needs a Claude planner")

    def reset(self) -> None:
        self._started = False
        self._opened = False
        self._told = False
        self._start = ""
        self._pointing: threading.Thread | None = None
        self._answer: dict[str, Any] = {}
        #: What came of the small call; in the transcript under the first turn's decision.
        self._located: dict[str, Any] = {}
        super().reset()

    # ------------------------------------------------------------------ #
    # The opening move, and the small call beside it
    # ------------------------------------------------------------------ #

    def act(self, observation: Observation) -> ActionChunk:
        if self._started:
            return super().act(observation)
        self._started = True
        self.prepare(observation)
        self._start = self._pose_text(observation)
        self._start_pointing(observation)
        # The stock single move, whatever ``move_eef`` takes in the policy underneath.
        outcome = EefAgentPolicy._handle_motion(
            self, "move_eef", {"targets": dict(OPENING)}, observation
        )
        self._opened = outcome.chunk is not None
        # An opening the planner refuses moves nothing; then the model starts, as ever.
        chunk = outcome.chunk if self._opened else super().act(observation)
        trace = chunk.meta.setdefault("trace", {})
        if self._opened:
            trace["opening"] = dict(OPENING)
        trace["locate"] = self._located
        return chunk

    def confirm_executed(self, played: int) -> None:
        self._collect()
        super().confirm_executed(played)

    def _start_pointing(self, observation: Observation) -> None:
        image = observation.images.get(CAMERA)
        if image is None:
            raise InfrastructureFailure(f"{SETTING}=1 needs the picture of {CAMERA}")
        intrinsics, camera_to_world = (np.asarray(m, dtype=np.float64) for m in self._head_camera())
        height, width = np.asarray(image).shape[:2]
        if (width, height) != (round(2 * intrinsics[0, 2]), round(2 * intrinsics[1, 2])):
            raise InfrastructureFailure(
                f"the {CAMERA} picture is {width}x{height}, its calibration is for another size"
            )
        self._located.update(
            model=self._locate_model,
            status="pending",
            top_z=self._top_z,
            intrinsics=intrinsics.round(4).tolist(),
            camera_to_world=camera_to_world.round(6).tolist(),
        )
        request = self._locate_request(image, observation.instruction or "")
        client = self._client._claude_client()
        self._answer = answer = {}

        def point() -> None:
            started = time.monotonic()
            for attempt in range(1, ATTEMPTS + 1):
                answer["attempts"] = attempt
                try:
                    reply = claude_messages.complete(client, request)
                except Exception as error:  # noqa: BLE001 - the planning call reports a dead API
                    keys = [key for _, key in getattr(self._client, "_keys", [])]
                    answer["error"] = claude_messages.error_message(error, keys)
                    continue
                answer.update(
                    usage=reply["usage"], timing=reply["timing"], stop=reply["stop_reason"]
                )
                answer.pop("error", None)
                try:
                    said = json.loads(reply["choices"][0]["message"]["content"])
                    answer["objects"] = list(said["objects"])
                except (json.JSONDecodeError, KeyError, TypeError):
                    answer["error"] = "the call gave no usable answer"
                break
            answer["latency_s"] = time.monotonic() - started

        self._request = request
        self._pointing = threading.Thread(target=point, name="locate-first", daemon=True)
        self._pointing.start()

    def _locate_request(self, image: np.ndarray, instruction: str) -> dict[str, Any]:
        height, width = np.asarray(image).shape[:2]
        request = claude_messages.build_request(
            model=self._locate_model,
            messages=[
                {"role": "system", "content": LOCATE_SYSTEM.format(width=width, height=height)},
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": encode_jpeg_data_uri(image)}},
                        {"type": "text", "text": f"Task: {instruction}"},
                    ],
                },
            ],
            tools=[],
            settings=claude_messages.RequestSettings(
                effort=EFFORT, max_tokens=MAX_TOKENS, cache_ttl=None
            ),
        )
        request["output_config"]["format"] = LOCATE_FORMAT
        return request

    def _collect(self) -> None:
        """Wait for the small call, once, and turn its pixels into places."""
        thread, self._pointing = self._pointing, None
        if thread is None:
            return
        started = time.monotonic()
        thread.join(MAX_WAIT_S)
        self._located["waited_s"] = time.monotonic() - started
        if thread.is_alive():
            self._located["status"] = "late"
            return
        self._located.update(self._answer)
        try:
            found, dropped = places(
                self._answer.get("objects") or [],
                self._top_z,
                np.array(self._located["intrinsics"]),
                np.array(self._located["camera_to_world"]),
            )
        except (KeyError, TypeError, ValueError) as error:
            found, dropped = [], [f"{type(error).__name__}: {error}"]
        self._located.update(
            status="located" if found else "failed" if "error" in self._answer else "nothing",
            places=found,
            dropped=dropped,
        )
        if self._log_requests:
            layout = "unknown" if self._layout_id is None else self._layout_id
            log = audit_log.RequestLog(
                Path(self._env["L4_INSPECT_TRACE_DIR"])
                / self._env.get("ROBODOJO_RUN_ID", "l4-inspect")
                / f"layout-{layout}"
                / LOCATE_LOG
            )
            log.append(self._request, {"call_index": 0, "locate": dict(self._located)})
            log.close()

    # ------------------------------------------------------------------ #
    # What the planning model is told
    # ------------------------------------------------------------------ #

    def _observation_message(self, observation: Observation) -> dict[str, Any]:
        message = super()._observation_message(observation)
        if not self._told:
            self._told = True
            self._collect()
            text = " ".join(part for part in (self._opening_text(), self._places_text()) if part)
            if text:
                message["content"].append({"type": "text", "text": text})
        return message

    def _opening_text(self) -> str:
        return OPENING_TEXT.format(start=self._start) if self._opened else ""

    def _pose_text(self, observation: Observation) -> str:
        """Both arms and jaws, by the names and in the units ``move_eef`` takes."""
        measured = {arm: self._measured_values(observation, arm) for arm in pose.ARMS}
        parts = []
        for label in pose.labels():
            arm, _, axis = label.partition("_")
            if axis == "gripper":
                parts.append(f"{label}={self._measured_gripper(observation, arm):.2f}")
            elif measured[arm] is None:
                raise InfrastructureFailure(f"RoboDojo reported no usable {arm}_ee_pose")
            else:
                parts.append(f"{label}={measured[arm][axis]:.{1 if axis in pose.ANGLE_AXES else 3}f}")
        return ", ".join(parts)

    def _places_text(self) -> str:
        found = self._located.get("places")
        if not found:
            return ""
        listed = "; ".join(
            f"{at['name']}: centre x {at['x']:.3f}, y {at['y']:.3f}, "
            f"rim radius {at['radius']:.3f}"
            for at in found
        )
        return (
            "Measured from the first head picture of this episode with the camera "
            f"calibration, in world metres, good to about 1 cm: {listed}. The rims are at "
            f"about z {self._top_z:.2f}. An object that has been moved since then is no "
            "longer there."
        )

    def audit_config(self) -> dict[str, Any]:
        config = super().audit_config()
        config["policy_config"]["locate_first"] = {
            "model": self._locate_model,
            "effort": EFFORT,
            "top_z": self._top_z,
            "opening": dict(OPENING),
        }
        return config
