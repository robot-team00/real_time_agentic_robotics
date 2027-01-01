"""The start of an episode without its two long calls (``L4_INSPECT_LOCATE_FIRST=1``).

Taken from branch ``cho`` (``locate.py`` there, commit 7ce6a42) and fitted to this branch's
real-time variants. The opening move, both tools tilted down so that the hand cameras see
the table, is played without asking the planning model. While the arms move, a small
separate call points at the objects in the first head picture, in pixels; code turns the
pixels into world places with the camera's calibration (``geometry.py``). The planning model
gets those places with its first observation, as text, once: the conversation is only ever
added to.

The model does not see the pose the arms began in, but tasks ask it to bring them back
there. So it is told that pose too.

The small call sees one picture and the task. It decides nothing. If it fails or finds
nothing the planning model is told nothing and looks for itself.

Real time: the small call runs beside the opening move. The simulator is slower than real
time, so by the wall clock the answer always seems to be there when the move ends. What the
clock is charged is the part of the call's own latency that the move did not cover
(``chunk.meta["realtime_charge_s"]`` of the first planning decision), as for planning ahead.

What this takes for granted: a calibrated head camera and a known height, since one
picture has no depth. By default that height is the table's: the small call points at where
each object stands, and the places are good to about 2 cm. With ``L4_INSPECT_LOCATE_TOP_Z``
it points at the top edges instead, which have to lie at that height (0.82 for the rims of
``stack_bowls``, the form taken from branch ``cho``). The opening pose and the table limits
were set for ``stack_bowls``.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Mapping
from typing import Any

import numpy as np

from . import geometry, pose
from .docs import TABLE_SURFACE_Z
from .inspect import claude_messages
from .inspect.policy import (
    InfrastructureFailure,
    _optional_bool,
    _optional_float,
    encode_jpeg_data_uri,
)
from .inspect.types import ActionChunk, Observation
from .policy import EefAgentPolicy
from .small_call import ask

SETTING = "L4_INSPECT_LOCATE_FIRST"
MODEL_SETTING = "L4_INSPECT_LOCATE_MODEL"
TOP_SETTING = "L4_INSPECT_LOCATE_TOP_Z"
#: Names the variable with the Claude key of the small call when the planner is not Claude.
KEY_SETTING = "L4_INSPECT_LOCATE_KEY_ENV"
DEFAULT_MODEL = "claude-haiku-5-5"
CAMERA = "cam_head"
EFFORT = "low"
MAX_TOKENS = 4000
#: How long the episode waits for the places once the opening move has ended.
MAX_WAIT_S = 20.0
#: The middle of what the recorded episodes of ``stack_bowls`` began with.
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

LOCATE_SYSTEM_TABLE = (
    "You point at objects in a picture from a fixed camera that looks down at a robot's "
    "table. The picture is {width} pixels wide and {height} high; u counts from the left "
    "edge, v from the top edge.\n"
    "Find every object and every container or marked spot on the table that the task is "
    "about, each one separately, and name it so that it cannot be confused with another "
    "(colour, kind, left or right). For each one give three pixels: the middle of the "
    "patch of table it stands on (for a bowl or a box: the middle of its bottom; for "
    "something tall: the middle of its foot, not of its top), and the leftmost and the "
    "rightmost point of its outline. Give your best estimate; do not calculate anything "
    "else."
)

# The wording measured offline on 13 recorded first pictures (branch cho).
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


def locate_first(env: Mapping[str, str]) -> bool:
    return _optional_bool(env, SETTING, False)


def with_locate_first(policy_class: type[EefAgentPolicy]) -> type[EefAgentPolicy]:
    """The same policy, with the opening described at the top of this file."""
    return type(f"LocateFirst{policy_class.__name__}", (LocateFirst, policy_class), {})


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
        points = [
            geometry.on_plane(
                geometry.pixel_ray(
                    intrinsics, camera_to_world, float(item[key]["u"]), float(item[key]["v"])
                ),
                z,
            )
            for key in ("middle", "leftmost", "rightmost")
        ]
        if any(point is None for point in points):
            dropped.append(f"{name}: a pixel does not look down at the table")
            continue
        middle, left, right = points
        radius = float(right[0] - left[0]) / 2
        if not all(low <= at <= high for at, (low, high) in zip(middle[:2], TABLE)):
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

    def __init__(self, **kwargs: Any) -> None:
        env = kwargs.get("env") or {}
        self._locate_model = str(env.get(MODEL_SETTING) or DEFAULT_MODEL).strip()
        #: None: the small call points at where things stand on the table.
        self._top_z = (
            _optional_float(env, TOP_SETTING, 0.0) if str(env.get(TOP_SETTING, "")).strip() else None
        )
        self._plane_z = TABLE_SURFACE_Z if self._top_z is None else self._top_z
        super().__init__(**kwargs)
        # The small call is a Claude call whatever plans. A planner on another API brings
        # no Claude client, so the call gets one of its own.
        self._locate_client: Any = None
        self._locate_keys: list[str] = []
        if not getattr(self._client, "uses_messages_api", lambda: True)():
            name = str(env.get(KEY_SETTING) or claude_messages.DEFAULT_KEY_ENV).strip()
            key = str(env.get(name, "")).strip()
            if not key:
                raise InfrastructureFailure(
                    f"{SETTING}=1 with a planner that is not Claude needs a Claude key: "
                    f"{name!r} is unset or empty ({KEY_SETTING} names the variable)"
                )
            self._locate_keys = [key]
            self._locate_client = claude_messages.make_client(
                api_key=key, base_url="", timeout_s=claude_messages.DEFAULT_TIMEOUT_S
            )

    def reset(self) -> None:
        self._started = False
        self._opened = False
        self._told = False
        self._start = ""
        self._pointing: threading.Thread | None = None
        self._pointing_started = 0.0
        self._answer: dict[str, Any] = {}
        # Seconds of the small call that ran while the robot was charged for something
        # else (planning the opening) or moved, and what is still to be charged.
        self._covered_s = 0.0
        self._owed_s: float | None = None
        #: What came of the small call; in the transcript under the first turn's decision.
        self._located: dict[str, Any] = {}
        super().reset()

    # ------------------------------------------------------------------ #
    # The opening move, and the small call beside it
    # ------------------------------------------------------------------ #

    def act(self, observation: Observation) -> ActionChunk:
        if self._started:
            owed, self._owed_s = self._owed_s, None
            started = time.monotonic()
            chunk = super().act(observation)
            if owed:
                # The first planning request could not leave before the places were there.
                spent = chunk.meta.get("realtime_charge_s", time.monotonic() - started)
                chunk.meta["realtime_charge_s"] = float(spent) + owed
            return chunk
        self._started = True
        self.prepare(observation)
        self._start = self._pose_text(observation)
        self._start_pointing(observation)
        # The stock single move, whatever ``move_eef`` takes with the variants on.
        outcome = self._single_motion({"targets": dict(OPENING)}, observation)
        self._opened = outcome.chunk is not None
        if self._opened:
            # Not a move of the model's: ``repeat`` numbers only what the model sent.
            self._moves.pop()
        # The time spent here is charged to the clock by the caller, and the call ran in it.
        self._covered_s = time.monotonic() - self._pointing_started
        # An opening the planner refuses moves nothing; then the model starts, as ever.
        chunk = outcome.chunk if self._opened else super().act(observation)
        trace = chunk.meta.setdefault("trace", {})
        if self._opened:
            trace["opening"] = dict(OPENING)
            trace.pop("move", None)
        trace["locate"] = self._located
        return chunk

    def confirm_executed(self, played: int) -> None:
        if self._pointing is not None:
            if self._opened:
                self._covered_s += played / float(self.action_spec.control_hz)
            self._collect()
        super().confirm_executed(played)

    def _start_pointing(self, observation: Observation) -> None:
        image = observation.images.get(CAMERA)
        if image is None:
            raise InfrastructureFailure(f"{SETTING}=1 needs the picture of {CAMERA}")
        model = self._camera_models(observation).get(CAMERA)
        if model is None:
            raise InfrastructureFailure(f"{SETTING}=1 needs the calibration of {CAMERA}")
        intrinsics, camera_to_world = (np.asarray(m, dtype=np.float64) for m in model)
        self._located.update(
            model=self._locate_model,
            status="pending",
            top_z=self._top_z,
            plane_z=self._plane_z,
            intrinsics=intrinsics.round(4).tolist(),
            camera_to_world=camera_to_world.round(6).tolist(),
        )
        request = self._locate_request(image, observation.instruction or "")
        if self._locate_client is not None:
            client, keys = self._locate_client, self._locate_keys
        else:
            client = self._client._claude_client()
            keys = [key for _, key in getattr(self._client, "_keys", [])]
        self._answer = answer = {}

        def point() -> None:
            started = time.monotonic()
            reply = ask(client, request, answer, keys)
            if reply is not None:
                answer.update(
                    usage=reply["usage"], timing=reply["timing"], stop=reply["stop_reason"]
                )
                try:
                    said = json.loads(reply["choices"][0]["message"]["content"])
                    answer["objects"] = list(said["objects"])
                except (json.JSONDecodeError, KeyError, TypeError):
                    answer["error"] = "the call gave no usable answer"
            answer["latency_s"] = time.monotonic() - started

        self._pointing_started = time.monotonic()
        self._pointing = threading.Thread(target=point, name="locate-first", daemon=True)
        self._pointing.start()

    def _locate_request(self, image: np.ndarray, instruction: str) -> dict[str, Any]:
        height, width = np.asarray(image).shape[:2]
        request = claude_messages.build_request(
            model=self._locate_model,
            messages=[
                {
                    "role": "system",
                    "content": (LOCATE_SYSTEM_TABLE if self._top_z is None else LOCATE_SYSTEM)
                    .format(width=width, height=height),
                },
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
        self._located["waited_wall_s"] = time.monotonic() - started
        if thread.is_alive():
            self._located["status"] = "late"
            latency_s = time.monotonic() - self._pointing_started
        else:
            self._located.update(self._answer)
            latency_s = float(self._answer.get("latency_s", 0.0))
            try:
                found, dropped = places(
                    self._answer.get("objects") or [],
                    self._plane_z,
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
        # Real time: the robot stands still for what the opening did not cover.
        self._owed_s = max(0.0, latency_s - self._covered_s)
        self._located.update(
            covered_s=round(self._covered_s, 3), realtime_charge_s=round(self._owed_s, 3)
        )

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
                message["content"][0]["text"] += "\n" + text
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
        if self._top_z is None:
            listed = "; ".join(
                f"{at['name']}: stands at x {at['x']:.3f}, y {at['y']:.3f}, "
                f"about {2 * at['radius']:.2f} wide"
                for at in found
            )
            text = (
                "Measured from the first head picture of this episode with the camera "
                f"calibration, in world metres: {listed}. These are the places on the table, "
                "good to about 2 cm; heights were not measured. An object that has been moved "
                "since then is no longer there."
            )
            if self._rt.locate:
                text += (
                    " Plan your first motion from these places without calling locate; call "
                    "locate only for something that is not listed, that has moved, or where "
                    "2 cm is not good enough."
                )
            return text
        listed = "; ".join(
            f"{at['name']}: centre x {at['x']:.3f}, y {at['y']:.3f}, "
            f"rim radius {at['radius']:.3f}"
            for at in found
        )
        text = (
            "Measured from the first head picture of this episode with the camera "
            f"calibration, in world metres, good to about 1 cm: {listed}. The rims are at "
            f"about z {self._top_z:.2f}. An object that has been moved since then is no "
            "longer there."
        )
        if self._rt.locate:
            text += (
                " Plan your first motion from these places without calling locate; call "
                "locate only for something that is not listed or that has moved."
            )
        return text

    def audit_config(self) -> dict[str, Any]:
        config = super().audit_config()
        config["policy_config"]["locate_first"] = {
            "model": self._locate_model,
            "effort": EFFORT,
            "top_z": self._top_z,
            "opening": dict(OPENING),
        }
        return config
