"""Variants of the Cartesian agent that cut the time spent waiting for the model.

Every variant is off by default; with all of them off the tools and the system
message are the stock ones, byte for byte. A variant is chosen for a whole
episode: the tools and the system message are part of what Claude binds its
thinking to, so they cannot change between calls.

``L4_INSPECT_RT_WAYPOINTS=N``  move_eef takes up to N waypoints in one call. They
    are played in order with no model call in between; each is planned from the
    pose the robot actually reached.
``L4_INSPECT_RT_WAYPOINTS_FREE=1``  with waypoints on: a sequence is for motion
    through free space only. A call with more than one waypoint may not move a
    gripper, and the prompt keeps contact-rich work (the approach onto an
    object, closing, insertion, release) to one motion per call, as in the
    stock agent.
``L4_INSPECT_RT_NOTE=0``       move_eef has no ``note`` field. Unnamed dimensions
    already hold their value in the stock agent, so the note is what is left of
    the tool call's output.
``L4_INSPECT_RT_PREDICT=1``    the prompt asks the model to predict the outcome of
    its motion and to act on the prediction instead of spending a call to
    confirm it.
``L4_INSPECT_RT_SKILLS=1``     the tools ``grasp`` and ``place``: the model names
    where, and the contact phase (approach, descend, close or open, retreat) is
    run locally, closed-loop on the measured state, without a model call.
``L4_INSPECT_RT_FREE=1``       the tools ``translate`` and ``rotate``: a relative
    motion of one arm's grasp point with nothing else to fill in, for motion
    through free space. move_eef stays the tool for work in contact.
``L4_INSPECT_RT_OVERLAY=1``    each image carries a cross at every arm's grasp
    point that is in view, and the observation gives the crosses' pixels: the
    projection of a point the robot knows, through the camera's calibration.
``L4_INSPECT_RT_LOCATE=1``     the tool ``locate``: pixels in the latest images in,
    world positions out, by two-view triangulation or on a horizontal plane.
    RGB and calibration only. It does not move the robot.
``L4_INSPECT_RT_GRASP_CHECK=1``  the observation reports the measured finger gap,
    and a sequence stops by itself when jaws that were closed hold nothing.
``L4_INSPECT_RT_PACE=1``       self-paced thinking: with every motion the model says
    whether its next decision is ``routine`` or ``careful``, and the next call
    runs at low effort or at the configured one. Claude only (per-message
    effort, a beta feature).
``L4_INSPECT_RT_AHEAD=1``      planning ahead: while an accepted motion plays, the
    model is already asked for the one after it, on the assumption that this
    one succeeds. The answer is played at once when the checks after the
    motion confirm that, and dropped otherwise.
``L4_INSPECT_RT_GUARD_MM``     a local sequence stops when a step ends farther than
    this from its target (default 25).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from . import pose

SKILL_NAMES = ("grasp", "place")
FREE_NAMES = ("translate", "rotate")
_FREE_AXES = {
    "translate": (("dx", "x"), ("dy", "y"), ("dz", "z")),
    "rotate": (
        ("droll_deg", "roll_deg"),
        ("dpitch_deg", "pitch_deg"),
        ("dyaw_deg", "yaw_deg"),
    ),
}
# The two fingers together are less than this far from fully closed only when
# nothing is between them. The gripper reading of the observation cannot show
# that: it is the command after a clamp, and reads 0.00 for any object thinner
# than a fifth of the jaw's range.
EMPTY_FINGER_OPENING_M = 0.0008
_MAX_WAYPOINTS = 12
_DEFAULT_APPROACH_M = 0.06
_DEFAULT_LIFT_M = 0.12
_DEFAULT_RETREAT_M = 0.08


@dataclass(frozen=True)
class Settings:
    waypoints: int = 0
    waypoints_free: bool = False
    note: bool = True
    predict: bool = False
    skills: bool = False
    free: bool = False
    overlay: bool = False
    locate: bool = False
    grasp_check: bool = False
    pace: bool = False
    ahead: bool = False
    guard_mm: float = 25.0

    def problem(self) -> str | None:
        if not 0 <= self.waypoints <= _MAX_WAYPOINTS:
            return f"L4_INSPECT_RT_WAYPOINTS must be 0 (off) to {_MAX_WAYPOINTS}"
        if self.waypoints_free and not self.waypoints:
            return "L4_INSPECT_RT_WAYPOINTS_FREE needs L4_INSPECT_RT_WAYPOINTS"
        if not np.isfinite(self.guard_mm) or self.guard_mm <= 0.0:
            return "L4_INSPECT_RT_GUARD_MM must be finite and > 0"
        return None

    @property
    def any(self) -> bool:
        return (
            bool(self.waypoints)
            or not self.note
            or self.predict
            or self.skills
            or self.free
            or self.overlay
            or self.locate
            or self.grasp_check
            or self.pace
            or self.ahead
        )

    def as_record(self) -> dict[str, Any]:
        return {
            "waypoints": self.waypoints,
            "waypoints_free": self.waypoints_free,
            "note": self.note,
            "predict": self.predict,
            "skills": self.skills,
            "free": self.free,
            "overlay": self.overlay,
            "locate": self.locate,
            "grasp_check": self.grasp_check,
            "pace": self.pace,
            "ahead": self.ahead,
            "guard_mm": self.guard_mm,
        }


def tools(
    settings: Settings,
    move: dict[str, Any],
    terminal_tools: list[dict[str, Any]],
    function: Callable[[str, str, dict[str, Any]], dict[str, Any]],
) -> list[dict[str, Any]]:
    """The tool list for these settings; the stock list when all are off."""
    if not settings.any:
        return [move, *terminal_tools]
    stock = move["function"]
    description = stock["description"]
    properties = dict(stock["parameters"]["properties"])
    required = ["targets", "note"]
    if settings.waypoints:
        dimension_map = properties.pop("targets")
        properties = {
            "waypoints": {
                "type": "array",
                "minItems": 1,
                "maxItems": settings.waypoints,
                "items": {
                    "type": "object",
                    "additionalProperties": {"type": "number"},
                },
                "description": (
                    "Waypoints in the order they are played. Each is a "
                    + dimension_map["description"][0].lower()
                    + dimension_map["description"][1:]
                    + ". A dimension a waypoint does not name holds the value it has "
                    "when that waypoint starts."
                ),
            },
            **properties,
        }
        required[0] = "waypoints"
        description += (
            f" One call takes up to {settings.waypoints} waypoints. They are played in "
            "order without consulting you in between, each planned from the pose the "
            "robot actually reached; a gripper value in a waypoint moves the jaw after "
            "that waypoint's arm motion. The playout cap applies to each waypoint. A "
            "sequence stops early when a waypoint is unreachable or the grasp point "
            f"ends more than {settings.guard_mm:g} mm from a waypoint, and the next "
            "observation says where it stopped."
        )
        if settings.waypoints_free:
            description += (
                " More than one waypoint in a call is for motion through free space "
                "only: such a call may not name a gripper dimension. Move a gripper, "
                "and do anything in contact, in a call with a single waypoint."
            )
    if settings.predict:
        properties["expect"] = {
            "type": "string",
            "description": (
                "What the next observation will show if this goes as intended, in a "
                "few words."
            ),
        }
        required.append("expect")
    if not settings.note:
        properties.pop("note")
        required.remove("note")
    if settings.pace:
        properties[PACE_FIELD] = {
            "type": "string",
            "enum": list(PACE_LEVELS),
            "description": (
                "How much thought your NEXT decision will need. 'routine': it follows "
                "directly from this one (carry on with a plan that is going as expected, "
                "a transit, returning home). 'careful': it needs close reading of the "
                "images or a new plan (first contact, alignment for a grasp or a "
                "placement, anything that went wrong)."
            ),
        }
        required.append(PACE_FIELD)
    result = [
        function(
            "move_eef",
            description,
            {"type": "object", "properties": properties, "required": required},
        )
    ]
    if settings.free:
        result.extend(_free_tools(function))
    if settings.locate:
        result.append(_locate_tool(function))
    if settings.skills:
        result.extend(_skill_tools(function))
    return [*result, *terminal_tools]


PACE_FIELD = "next_step"
PACE_LEVELS = ("routine", "careful")
#: The effort a call runs at after the model called its next decision routine.
PACE_ROUTINE_EFFORT = "low"
AHEAD_TEXT = (
    "Planning ahead: the motion you just commanded is being executed right now, and "
    "the clock keeps running. Do not wait for new images: give the move_eef call that "
    "should follow it, assuming every step arrives where it was sent and every grasp "
    "holds. It is played at once if the checks after the motion confirm that (arrival "
    "within tolerance, closed jaws holding something). Otherwise this answer is "
    "dropped and you are asked again with fresh images, so it costs nothing to be "
    "wrong about a failure. Answer with move_eef only. If what comes next truly "
    "depends on seeing the result first, command only the smallest safe step "
    "(for example the pose the motion ends in), and you will see fresh images after it."
)
LOCATE_NAME = "locate"
MAX_LOCATE_POINTS = 6
# Two pixels are taken as the same point when their rays pass this close.
LOCATE_MAX_GAP_M = 0.015


def _locate_tool(
    function: Callable[[str, str, dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    number = {"type": "number"}
    name = {"type": "string"}
    return function(
        LOCATE_NAME,
        (
            "Measure where things are, without moving the robot. Each point names a pixel "
            "(u from the left edge, v from the top edge) in one of the latest images, and "
            "comes back as a world-frame position in metres, the same frame move_eef uses. "
            "Give the same physical point in a second camera (camera_b, u_b, v_b) and the "
            "two views are triangulated: that is the accurate way, and the answer says how "
            "far apart the two lines of sight pass, so a mismatch shows. With one camera "
            "only, the answer is where the line of sight meets the horizontal plane at "
            "height z (default: the table surface), which is right only for a point at "
            f"that height. Up to {MAX_LOCATE_POINTS} points per call. This uses no env steps."
        ),
        {
            "type": "object",
            "properties": {
                "points": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": MAX_LOCATE_POINTS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": name,
                            "camera": name,
                            "u": number,
                            "v": number,
                            "camera_b": name,
                            "u_b": number,
                            "v_b": number,
                            "z": number,
                        },
                        "required": ["camera", "u", "v"],
                    },
                }
            },
            "required": ["points"],
        },
    )


def _free_tools(
    function: Callable[[str, str, dict[str, Any]], dict[str, Any]],
) -> list[dict[str, Any]]:
    arm = {"type": "string", "enum": list(pose.ARMS)}
    number = {"type": "number"}
    translate = function(
        "translate",
        (
            "Move one arm's grasp point through free space by an offset from where it "
            "is now, in world-frame metres: dx, dy, dz. Omitted offsets are 0. The "
            "orientation and the gripper stay as they are."
        ),
        {
            "type": "object",
            "properties": {"arm": arm, "dx": number, "dy": number, "dz": number},
            "required": ["arm"],
        },
    )
    rotate = function(
        "rotate",
        (
            "Turn one arm's tool in free space about its grasp point by an offset from "
            "its current orientation, in degrees: droll_deg, dpitch_deg, dyaw_deg, each "
            "added to the dimension of the same name that move_eef takes. Omitted "
            "offsets are 0. The grasp point and the gripper stay where they are."
        ),
        {
            "type": "object",
            "properties": {
                "arm": arm,
                "droll_deg": number,
                "dpitch_deg": number,
                "dyaw_deg": number,
            },
            "required": ["arm"],
        },
    )
    return [translate, rotate]


def free_targets(
    name: str,
    arguments: Mapping[str, Any],
    measured: Mapping[str, float] | None,
) -> tuple[dict[str, float], str | None]:
    """Turn a translate or rotate call into absolute move_eef dimensions."""
    arm = arguments.get("arm")
    if arm not in pose.ARMS:
        return {}, f"{name}.arm must be one of {list(pose.ARMS)}, got {arm!r}"
    if measured is None:
        return {}, f"{name}: the {arm} arm's pose is not available"
    unknown = sorted(set(arguments) - {"arm"} - {key for key, _ in _FREE_AXES[name]})
    if unknown:
        return {}, f"{name} does not take {unknown[0]!r}"
    targets: dict[str, float] = {}
    for key, axis in _FREE_AXES[name]:
        try:
            offset = _number(arguments, key, 0.0)
        except ValueError as error:
            return {}, f"{name}: {error}"
        if offset:
            value = float(measured[axis]) + offset
            if axis.endswith("_deg"):
                low, high = pose.bounds(f"{arm}_{axis}")
                # Angles are reported within one turn; an offset may step over the seam.
                if value > high and value - 360.0 >= low:
                    value -= 360.0
                elif value < low and value + 360.0 <= high:
                    value += 360.0
            targets[f"{arm}_{axis}"] = value
    if not targets:
        return {}, f"{name} needs at least one non-zero offset"
    return targets, None


def _skill_tools(
    function: Callable[[str, str, dict[str, Any]], dict[str, Any]],
) -> list[dict[str, Any]]:
    arm = {"type": "string", "enum": list(pose.ARMS)}
    number = {"type": "number"}
    grasp = function(
        "grasp",
        (
            "Grasp an object with one arm, run locally without consulting you: open the "
            "jaws, move to approach_m above the grasp point, descend straight to it, "
            "close, and lift by lift_m (pulling back toward the arm's base if straight "
            "up is out of reach). "
            "x, y, z are the world-frame grasp point in metres, as move_eef takes them: "
            "the object's own position. The tool points straight down unless pitch_deg "
            "is given; yaw_deg turns the jaws about the vertical and keeps its current "
            "value when omitted. A z below what the table or the object allows is safe: "
            "the descent stops on contact. The next observation reports how far apart "
            "the fingers stopped; if they closed completely, nothing is held and the "
            "lift is skipped."
        ),
        {
            "type": "object",
            "properties": {
                "arm": arm,
                "x": number,
                "y": number,
                "z": number,
                "yaw_deg": number,
                "pitch_deg": number,
                "approach_m": {**number, "description": "Default 0.06."},
                "lift_m": {**number, "description": "Default 0.12."},
            },
            "required": ["arm", "x", "y", "z"],
        },
    )
    place = function(
        "place",
        (
            "Put down or insert what one arm holds, run locally without consulting you: "
            "move to approach_m above the release point keeping the grip, descend "
            "straight to it, open the jaws, and retreat upward by retreat_m. x, y, z are "
            "the world-frame position in metres the grasp point has when the jaws open. "
            "Orientation dimensions that are omitted keep their current value."
        ),
        {
            "type": "object",
            "properties": {
                "arm": arm,
                "x": number,
                "y": number,
                "z": number,
                "yaw_deg": number,
                "pitch_deg": number,
                "roll_deg": number,
                "approach_m": {**number, "description": "Default 0.06."},
                "retreat_m": {**number, "description": "Default 0.08."},
            },
            "required": ["arm", "x", "y", "z"],
        },
    )
    return [grasp, place]


def system_text(settings: Settings) -> str:
    """Paragraphs added to the system message; empty when all variants are off."""
    if not (
        settings.waypoints
        or settings.predict
        or settings.skills
        or settings.free
        or settings.overlay
        or settings.locate
        or settings.grasp_check
        or settings.pace
        or settings.ahead
    ):
        return ""
    parts = [
        "\n\nReal-time operation (this section overrides the notes above where they "
        "disagree):\nThe robot stands still while you think, and each of your calls "
        "takes seconds, far longer than the motion it commands. What makes this robot "
        "slow is the number of calls and the thinking in each, not the distance "
        "travelled. Decide quickly and make every call carry as much of the task as "
        "you can foresee."
    ]
    if settings.waypoints and settings.waypoints_free:
        parts.append(
            "Two kinds of motion, two kinds of call. Through free space, where "
            "nothing is touched and a centimetre does not matter (travel across the "
            "table, rising clear, carrying a held object to above its goal, turning "
            f"the tool in the air, moving an arm for a view), put up to {settings.waypoints} "
            "waypoints into one move_eef call: they are played back to back with no "
            "call in between, so foresee the whole free-space leg and send it at once. "
            "Contact-rich work is done one motion per call, looking at the result "
            "before the next: the last centimetres onto an object, closing the jaws, "
            "checking that the grasp holds, aligning over a hole or socket, inserting, "
            "pressing and releasing. A call with more than one waypoint cannot move a "
            "gripper. End a free-space leg a few centimetres short of contact, then "
            "continue with single motions. Never carry on from a grasp you have not "
            "seen hold."
        )
    elif settings.waypoints:
        parts.append(
            f"move_eef takes up to {settings.waypoints} waypoints per call, played back "
            "to back with no call in between. Put the whole motion you can foresee into "
            "one call: for example travel above the object, descend and close the jaws, "
            "then lift, as three waypoints. A single waypoint is for the moments when "
            "you must see the result before you can choose the next motion: above all "
            "the final alignment before an insertion or a release onto a small target, "
            "where you stop just above it and look once before committing. The advice "
            "above to keep corrections to a few millimetres per call applies there and "
            "after a sequence has failed, not to travel and not to ordinary grasps."
        )
    if settings.overlay:
        parts.append(
            "Every image has a cross drawn at the grasp point of each arm that is in "
            "view: magenta for the left arm, cyan for the right. The cross is computed "
            "from the arm's pose and the camera's calibration, so it marks exactly the "
            "point that x, y, z command, and the observation lists its pixel in each "
            "camera. Use it instead of guessing where the grasp point sits in a wrist "
            "view: the object is under the jaws when it is under the cross, and the "
            "offset from the cross to the object in a straight-down wrist view is the "
            "correction to make."
        )
    if settings.locate:
        parts.append(
            "Do not estimate positions by eye when a centimetre matters. Before the "
            "first grasp, and before an insertion or a placement on a small target, "
            "call locate with the pixel of the object or the target in two cameras "
            "and move to the position it returns. One locate call costs far less than "
            "a missed grasp. It takes several points at once, so measure everything "
            "the next motions need in one call."
        )
    if settings.grasp_check:
        parts.append(
            "The observation reports the measured gap between each arm's fingers, "
            "which the gripper reading cannot show: a gap of 0.0 mm after closing "
            "means the jaws met and nothing is held. A sequence of waypoints stops by "
            "itself as soon as jaws that were closed hold nothing, so a grasp and the "
            "lift and carry that follow it may share one call."
        )
    if settings.free:
        parts.append(
            "Two kinds of motion, two kinds of call. Through free space, where nothing "
            "is touched and a centimetre does not matter (travel, approach, retreat, "
            "turning the tool, moving an arm for a view), use translate and rotate: "
            "they take an offset and nothing else, so decide them at a glance and do "
            "not deliberate. Keep move_eef, with its absolute pose, gripper and note, "
            "for the contact-rich part: the last centimetres onto an object, closing "
            "and opening the jaws, insertion, pressing and release, where you look "
            "closely and correct."
        )
    if settings.skills:
        parts.append(
            "Free-space travel is yours; contact is handled locally. Use grasp to take "
            "hold of an object and place to put it down or insert it: each runs its "
            "approach, descent, jaw motion and retreat on the robot without a call, and "
            "reports the outcome in the next observation. Reach for move_eef for "
            "travel and for anything these two do not cover."
        )
    if settings.predict:
        parts.append(
            "Before you answer, predict what the next observation will show if your "
            "motion goes as intended: where the grasp point will be, what the gripper "
            "will read, where the object will be. Write it in 'expect' in a few words, "
            "and act on it: never spend a call only to confirm what you predicted. An "
            "arm motion normally lands within a few millimetres, and the arrival check "
            "is reported to you anyway. Look again only where the outcome is really "
            "uncertain, such as whether a grasp took hold, and when an observation "
            "contradicts your prediction, say what differed and correct for it."
        )
    if settings.pace:
        parts.append(
            f"Self-paced thinking: every motion call carries '{PACE_FIELD}'. Your next "
            "answer is produced quickly when you set it to 'routine' and with full "
            "deliberation when you set it to 'careful'. Thinking time is the largest "
            "cost of the task, so mark as routine everything that really is, and keep "
            "'careful' for the moments that decide success."
        )
    if settings.ahead:
        parts.append(
            "Planning ahead: after you command a motion you are asked for the next one "
            "while the first is still playing, before you can see its result. Such a "
            "request says so. It lets the robot continue without standing still while "
            "you think. When you are asked this way, plan on the assumption that the "
            "motion in progress succeeds."
        )
    return "\n".join(parts)


def _number(arguments: Mapping[str, Any], key: str, default: float | None) -> float | None:
    value = arguments.get(key)
    if value is None:
        value = default
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not np.isfinite(value):
        raise ValueError(f"{key!r} must be a finite number, got {value!r}")
    return float(value)


def expand_skill(
    name: str,
    arguments: Mapping[str, Any],
    measured: Mapping[str, float] | None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Turn a skill call into the steps the local queue plays.

    Each step is a sparse map of move_eef dimensions, so a skill is played by
    the same code as a list of waypoints, with two additions: a step may
    require that something is held, and may name alternative poses to try when
    the planner refuses the first.
    """
    arm = arguments.get("arm")
    if arm not in pose.ARMS:
        return [], f"{name}.arm must be one of {list(pose.ARMS)}, got {arm!r}"
    try:
        x = _number(arguments, "x", None)
        y = _number(arguments, "y", None)
        z = _number(arguments, "z", None)
        yaw = _number(arguments, "yaw_deg", None)
        pitch = _number(arguments, "pitch_deg", None)
        roll = _number(arguments, "roll_deg", None)
        approach = _number(arguments, "approach_m", _DEFAULT_APPROACH_M)
        lift = _number(arguments, "lift_m", _DEFAULT_LIFT_M)
        retreat = _number(arguments, "retreat_m", _DEFAULT_RETREAT_M)
    except ValueError as error:
        return [], f"{name}: {error}"
    if x is None or y is None or z is None:
        return [], f"{name} needs x, y and z"
    if approach is None or lift is None or retreat is None:
        return [], f"{name}: approach_m, lift_m and retreat_m must be numbers"
    if not 0.0 <= approach <= 0.3 or not 0.0 < lift <= 0.3 or not 0.0 < retreat <= 0.3:
        return [], f"{name}: approach_m, lift_m and retreat_m must be within 0 to 0.3 m"
    _, z_high = pose.bounds(f"{arm}_z")

    def dims(**values: float | None) -> dict[str, float]:
        return {f"{arm}_{key}": float(value) for key, value in values.items() if value is not None}

    def capped(height: float) -> float:
        return float(min(height, z_high))

    orientation = {"yaw_deg": yaw, "pitch_deg": pitch, "roll_deg": roll}
    if name == "grasp":
        orientation["pitch_deg"] = 0.0 if pitch is None else pitch
        orientation["roll_deg"] = 0.0
        # Straight up is often out of reach at full extension: the alternatives
        # pull the hand back toward its own base while it rises.
        base_x, base_y, _ = pose.ARM_BASE_ORIGIN[arm]
        toward = np.array([base_x - x, base_y - y], dtype=np.float64)
        norm = float(np.linalg.norm(toward))
        toward = toward / norm if norm > 1e-6 else np.zeros(2)
        alternatives = [
            dims(x=x + pull * toward[0], y=y + pull * toward[1], z=capped(z + lift))
            for pull in (0.05, 0.10)
        ]
        steps = [
            {
                "targets": dims(x=x, y=y, z=capped(z + approach), gripper=1.0, **orientation),
                "label": "open and move above the grasp point",
            },
            {"targets": dims(x=x, y=y, z=z), "label": "descend"},
            {"targets": dims(gripper=0.0), "label": "close the jaws"},
            {
                "targets": dims(z=capped(z + lift)),
                "label": "lift",
                "require": "held",
                "arm": arm,
                "fallbacks": alternatives,
            },
        ]
        if approach == 0.0:
            steps[0]["targets"] = dims(gripper=1.0)
            steps[1]["targets"] = dims(x=x, y=y, z=z, **orientation)
        return steps, None
    steps = [
        {
            "targets": dims(x=x, y=y, z=capped(z + approach), **orientation),
            "label": "move above the release point",
        },
        {"targets": dims(x=x, y=y, z=z), "label": "descend"},
        {"targets": dims(gripper=1.0), "label": "open the jaws"},
        {"targets": dims(z=capped(z + retreat)), "label": "retreat upward"},
    ]
    if approach == 0.0:
        steps = steps[1:]
        steps[0]["targets"] = dims(x=x, y=y, z=z, **orientation)
    del measured
    return steps, None
