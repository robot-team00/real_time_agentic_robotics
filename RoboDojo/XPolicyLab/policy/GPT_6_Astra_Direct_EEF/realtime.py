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
``L4_INSPECT_RT_LOOK=1``       look and commit marks: a sequence names the waypoint
    after which the pictures for the next decision are taken, and the first
    waypoint that may not be played before the answer has arrived. The robot
    keeps moving between the two while the model decides. Needs waypoints.
``L4_INSPECT_RT_REPEAT=1``     the tool ``repeat``: replay motions already executed
    in this episode at another place, shifted by anchors and mirrored for the
    other arm when asked. Needs waypoints.
``L4_INSPECT_RT_SLOW=1``       inference-paced motion: steps played while a model
    call is open (after a look, or planned ahead) are slowed so that the robot
    arrives about when the answer is expected, instead of hurrying and then
    standing still. At most ``L4_INSPECT_RT_SLOW_MAX`` times slower (default 3).
    It does not shorten the task; it turns standing still into slow motion.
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
    look: bool = False
    repeat: bool = False
    slow: bool = False
    slow_max: float = 3.0
    guard_mm: float = 25.0

    def problem(self) -> str | None:
        if not 0 <= self.waypoints <= _MAX_WAYPOINTS:
            return f"L4_INSPECT_RT_WAYPOINTS must be 0 (off) to {_MAX_WAYPOINTS}"
        if self.waypoints_free and not self.waypoints:
            return "L4_INSPECT_RT_WAYPOINTS_FREE needs L4_INSPECT_RT_WAYPOINTS"
        if (self.look or self.repeat) and (not self.waypoints or self.waypoints_free):
            return (
                "L4_INSPECT_RT_LOOK and L4_INSPECT_RT_REPEAT need L4_INSPECT_RT_WAYPOINTS "
                "without L4_INSPECT_RT_WAYPOINTS_FREE"
            )
        if self.slow and not (self.look or self.ahead):
            return "L4_INSPECT_RT_SLOW needs L4_INSPECT_RT_LOOK or L4_INSPECT_RT_AHEAD"
        if not np.isfinite(self.slow_max) or self.slow_max < 1.0:
            return "L4_INSPECT_RT_SLOW_MAX must be finite and >= 1"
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
            or self.look
            or self.repeat
            or self.slow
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
            "look": self.look,
            "repeat": self.repeat,
            "slow": self.slow,
            "slow_max": self.slow_max,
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
    if settings.look and settings.waypoints:
        properties.update(_mark_properties("waypoint"))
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
    if settings.repeat:
        result.append(_repeat_tool(function, settings))
    if settings.look:
        result.append(_proceed_tool(function))
    return [*result, *terminal_tools]


REPEAT_NAME = "repeat"
PROCEED_NAME = "proceed"
MAX_REPLAY_MOVES = 16
MAX_ANCHORS = 3
#: The arms stand left and right of the plane x = 0, so a motion is mirrored for
#: the other arm by flipping its x offsets and the two angles that turn about
#: the axes lying in that plane.
_MIRRORED_ANGLES = ("roll_deg", "yaw_deg")


def _mark_properties(unit: str) -> dict[str, Any]:
    return {
        "look_after": {
            "type": "integer",
            "minimum": 1,
            "description": (
                f"Take the pictures for your next decision as soon as this {unit} "
                f"(1 is the first) has been played, without stopping: the robot goes on "
                f"with the {unit}s after it while you look and decide. Leave it out and "
                "you are asked when everything has been played."
            ),
        },
        "commit_from": {
            "type": "integer",
            "minimum": 2,
            "description": (
                f"With look_after: the first {unit} that cannot be undone (a release, an "
                "insertion, a push). The robot does not start it before your answer to "
                f"the look has arrived. Leave it out when every {unit} after the look is "
                "safe to play unseen."
            ),
        },
    }


def _proceed_tool(function: Callable[[str, str, dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
    return function(
        PROCEED_NAME,
        (
            "The answer to a look when the pictures show what you expected: the rest of "
            "the sequence in progress is played as planned, from the commit point on. It "
            "is the fastest answer there is. Only valid as the answer to a look."
        ),
        {"type": "object", "properties": {"note": {"type": "string"}}, "required": []},
    )


def _repeat_tool(
    function: Callable[[str, str, dict[str, Any]], dict[str, Any]], settings: Settings
) -> dict[str, Any]:
    point = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
    properties: dict[str, Any] = {
        "moves": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_REPLAY_MOVES,
            "items": {"type": "integer", "minimum": 1},
            "description": (
                "Numbers of the executed moves to replay, in the order to play them. "
                "Leave out moves that were corrections or did nothing."
            ),
        },
        "anchors": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_ANCHORS,
            "items": {
                "type": "object",
                "properties": {"from": point, "to": point},
                "required": ["from", "to"],
            },
            "description": (
                "Each anchor is one physical reference as [x, y, z] in world-frame "
                "metres: 'from' is where it was for the recorded moves, 'to' is where "
                "its counterpart is now. Typically one anchor for the object picked up "
                "(old object position, next object position) and one for the place it "
                "goes (old place, new place; raise z when the new one lands on top)."
            ),
        },
        "mirror": {
            "type": "boolean",
            "description": (
                "true: the other arm plays the replay, mirrored left to right about each "
                "anchor (x offsets, roll and yaw change sign). Use it when the next "
                "object is on the other arm's side."
            ),
        },
    }
    required = ["moves", "anchors"]
    if settings.look:
        properties.update(_mark_properties("replayed move"))
    if settings.note:
        properties["note"] = {"type": "string", "description": "Why, in a few words."}
        required.append("note")
    return function(
        REPEAT_NAME,
        (
            "Replay motions this robot has already executed in this episode at another "
            "place, without spelling them out again. Every executed motion has a move "
            "number, given in the tool results and in the reports of sequences. Each "
            "replayed move is shifted by the anchor whose 'from' point it was "
            "horizontally nearest to, so the grasp lands on the new object the way it "
            "landed on the old one, and the release lands on the new place the way it "
            "landed on the old one. The replay is played like a sequence of waypoints, "
            f"with the same checks. Up to {MAX_REPLAY_MOVES} moves per call."
        ),
        {"type": "object", "properties": properties, "required": required},
    )


def look_text(after: int, commit: int, total: int, repeat: bool) -> str:
    """What the model is told with the pictures of a look."""
    replace = "a new move_eef" + (" or repeat" if repeat else "")
    text = (
        f"Look: these pictures were taken when step {after} of your sequence of {total} "
        "had been played. The robot has not stopped for them. "
    )
    if commit > total:
        return text + (
            f"It is playing steps {after + 1} to {total} now. Answer with the motion that "
            f"should follow the sequence ({replace}); it starts where step {total} ends. "
            "The clock is running: answer quickly."
        )
    if commit - 1 > after:
        text += (
            f"It is playing steps {after + 1} to {commit - 1} now and waits before step "
            f"{commit}, your commit point, only if your answer has not arrived by then. "
        )
    else:
        text += f"It is waiting before step {commit}, your commit point. "
    return text + (
        f"Answer {PROCEED_NAME} to let steps {commit} to {total} run as planned, or "
        f"{replace} that replaces them and starts where step {commit - 1} ends. "
        "The clock is running: answer quickly."
    )


def parse_marks(arguments: Mapping[str, Any], total: int) -> tuple[int | None, int, str | None]:
    """``(look_after, commit_from, error)``; commit is total + 1 when nothing is held back."""
    look, commit = arguments.get("look_after"), arguments.get("commit_from")
    if look is None:
        if commit is not None:
            return None, total + 1, "commit_from needs look_after"
        return None, total + 1, None
    for key, value in (("look_after", look), ("commit_from", commit)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
            return None, total + 1, f"{key} must be a whole number"
    if not 1 <= look <= total:
        return None, total + 1, f"look_after must be within 1 to {total}, got {look}"
    if commit is None:
        return look, total + 1, None
    if not look < commit <= total:
        return None, total + 1, (
            f"commit_from must be after look_after and at most {total}, got {commit}"
        )
    return look, commit, None


def replay_steps(
    records: list[dict[str, Any]], arguments: Mapping[str, Any]
) -> tuple[list[dict[str, Any]], str | None]:
    """Turn a repeat call into the steps the local queue plays.

    ``records`` holds one entry per executed move: per arm, the dimensions the
    move named and the full pose it was sent to.
    """
    moves = arguments.get("moves")
    if not isinstance(moves, list) or not moves:
        return [], "repeat.moves must be a non-empty list of move numbers"
    if len(moves) > MAX_REPLAY_MOVES:
        return [], f"repeat takes at most {MAX_REPLAY_MOVES} moves per call"
    for number in moves:
        if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= len(records):
            return [], (
                f"repeat.moves: {number!r} is not an executed move "
                f"(moves 1 to {len(records)} exist)"
            )
    raw = arguments.get("anchors")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ANCHORS:
        return [], f"repeat.anchors must list 1 to {MAX_ANCHORS} anchors"
    anchors = []
    for index, entry in enumerate(raw, start=1):
        pair = []
        for key in ("from", "to"):
            point = entry.get(key) if isinstance(entry, Mapping) else None
            if (
                not isinstance(point, list)
                or len(point) != 3
                or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(v)
                    for v in point
                )
            ):
                return [], f"repeat.anchors[{index}].{key} must be [x, y, z] in metres"
            pair.append(np.asarray(point, dtype=np.float64))
        anchors.append(pair)
    mirror = arguments.get("mirror", False)
    if not isinstance(mirror, bool):
        return [], "repeat.mirror must be true or false"
    side = -1.0 if mirror else 1.0
    steps = []
    started: set[str] = set()
    for number in moves:
        targets: dict[str, float] = {}
        for arm, entry in records[number - 1].items():
            out = arm if not mirror else next(other for other in pose.ARMS if other != arm)
            full, named = entry["full"], dict(entry["named"])
            origin, goal = anchors[0]
            if "x" in full and "y" in full:
                origin, goal = min(
                    anchors,
                    key=lambda pair: float(
                        np.hypot(full["x"] - pair[0][0], full["y"] - pair[0][1])
                    ),
                )
            if out not in started:
                # The first replayed move of an arm carries the whole recorded
                # pose, so the replay starts as the original did.
                started.add(out)
                for axis in (*pose.POSITION_AXES, *pose.ANGLE_AXES):
                    if axis in full:
                        named.setdefault(axis, full[axis])
            for axis, value in named.items():
                value = float(value)
                if axis == "x":
                    value = goal[0] + side * (value - origin[0])
                elif axis == "y":
                    value = goal[1] + (value - origin[1])
                elif axis == "z":
                    value = goal[2] + (value - origin[2])
                elif axis in _MIRRORED_ANGLES:
                    value = side * value
                targets[f"{out}_{axis}"] = round(float(value), 5)
        steps.append({"targets": targets, "label": f"replay of move {number}"})
    return steps, None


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
    "wrong about a failure. Answer with a motion call only. If what comes next truly "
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
        or settings.look
        or settings.repeat
        or settings.slow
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
    if settings.look:
        parts.append(
            "Looking without stopping: a sequence can carry two marks. look_after=k "
            "takes the pictures for your next decision as soon as step k has been "
            "played and sends them to you at once, while the robot keeps playing the "
            "steps after k. commit_from=j names the first step that must not be played "
            "unseen, usually the release or the insertion: the robot waits before it "
            "only if your answer has not arrived yet. You answer a look with proceed "
            "(the rest runs as planned) or with a new motion that replaces the rest. "
            "So put a whole pick-and-place into ONE call: travel above the object, "
            "descend and close, lift, carry to above the goal, lower, release, retreat. "
            "Look after the lift, when the pictures show whether the object is held and "
            "how it hangs in the jaws, and commit at the release. The carry then costs "
            "no waiting at all, and you still see the object before anything "
            "irreversible happens. Never stop the robot just to look: a call with a "
            "single holding waypoint wastes seconds that a look mark gets for free."
        )
    if settings.slow:
        parts.append(
            "Motion that is played while you answer is slowed down, so that the robot "
            "arrives about when your answer does instead of hurrying and then standing "
            "still. It costs no time. So give the robot something to do while you "
            "answer"
            + (
                ": put the look early, right after the lift, and leave the carry and the "
                "lowering between the look and the commit point."
                if settings.look
                else "."
            )
        )
    if settings.repeat:
        parts.append(
            "Do not work out the same motion twice. When the task repeats (a second "
            "bowl, block or bottle after the first), call repeat: it replays the moves "
            "that worked for the first object, shifted to the next one, in one short "
            "call. Name the moves of the whole pick-and-place, give the old and the new "
            "object position and the old and the new place as anchors, and set mirror "
            "when the other arm has to do it. Measure the positions of all objects at "
            "the start, so that you have them when you need them."
            + (" Give the replay its look and commit marks as well." if settings.look else "")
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
