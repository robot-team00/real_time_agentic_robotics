"""A plan of several keyposes, checked with pictures after each one (H4 / I-c of the audit).

``L4_INSPECT_KEYPOSE_CHECK=1`` on top of ``L4_INSPECT_EEF_KEYPOSES=N``. The planning
call (the agent's model, at its own effort) gives up to N keyposes and says for each
what the pictures should show once it has been played. After every keypose but the last
a short separate call at effort ``low`` compares the pictures from before and after it
with that expectation and answers "go on" or "hand back". It sees nothing of the
conversation and never gives a coordinate. "Go on" plays the next keypose; anything else
drops the rest of the plan, and the planning model decides again from a new observation.

A check that cannot be answered counts as "hand back": the planning model then looks.

Before the pictures the robot's own state is read, which costs nothing: an arm that ended
more than ``ARRIVAL_MM`` from its target, or jaws that held something and have gone fully
shut without being told to, hand back at once and no call is made. The pictures miss an arm
that swung out of view. Jaws told to close in this very keypose raise no alarm: they read
shut on a thin rim too, and when they are closed on purpose to push. The pictures decide.

``L4_INSPECT_KEYPOSE_CHECK=pass`` is the control: the planning model is told exactly the
same, but no check is made and every sequence plays to its end. What the check is worth is
the difference between the two. What the state would have said is only written down.

``L4_INSPECT_KEYPOSE_CHECK=state`` keeps the free half: the state is read after every
keypose and hands back as above, but no picture is looked at in between. The planning model
is told so, and it is not asked for expectations, because nobody would read them.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from . import pose
from .inspect import audit_log, claude_messages
from .inspect.policy import InfrastructureFailure, RoboDojoActionSpec, encode_jpeg_data_uri
from .inspect.types import Action, ActionChunk, Observation
from .keyposes import KeyposeAgentPolicy
from .small_call import ask

SETTING = "L4_INSPECT_KEYPOSE_CHECK"
MODEL_SETTING = "L4_INSPECT_KEYPOSE_CHECK_MODEL"
DEFAULT_MODEL = "claude-opus-5-6"
EFFORT = "low"
MAX_TOKENS = 4000
#: Checks an episode may pay for. After that every sequence hands back after its first keypose.
MAX_CHECKS = 60
CHECK_LOG = "check_requests.jsonl"
GO_ON = "as_intended"
FAILED = "check_failed"
STATE_ALARM = "state_alarm"
#: Set on the 746 states recorded in 28 episodes up to 2026-12-29. The first rule (5 mm, or
#: jaws at 0.005 and below) was right 7 times and wrong or needless 15 times there: contact
#: moves an arm by 6 to 19 mm, and a held thin rim reads 0.003 to 0.005. This one keeps the 7
#: and none of the 15. On 377 earlier moves, not used to set it, it raises an alarm in 15 of
#: the 38 unexpected states (first rule: 16) and in 8 of the 339 others (11).
ARRIVAL_MM = 25.0
SHUT_JAW = 0.002
HELD_JAW = 0.01
MODES = ("0", "1", "state", "pass")
#: The rule of the plain sequences that this policy lifts, and what it says instead.
JAWS_LAST = "A gripper may be named only in the last keypose."
JAWS_ANYWHERE = (
    "A gripper may be named in any keypose and moves once the arm has arrived there."
)

# The wording measured offline on 377 recorded moves, plus the expectation, which the
# recorded moves did not have.
CHECK_SYSTEM = (
    "A two-armed robot carries out a task, one move at a time. You check whether its last "
    "move went as intended. You get the task, the plan's note, the targets of that move "
    "(positions in metres; gripper 0 is closed, 1 is open), what the planner expected to see "
    "after it, the pictures from before the move and the pictures from after it: overhead "
    "camera, left hand, right hand.\n"
    "Compare the scene after the move with what the move was meant to do. Look at the objects "
    "above all: is a held object still held and level, did an object slip, fall, tip over or "
    "get pushed, does a placed object sit straight where it belongs, is each arm where it was "
    "sent?\n"
    "status:\n"
    "- as_intended: the move did what it was meant to do and nothing else changed.\n"
    "- minor_deviation: it mostly worked, but something is off that the next move should take "
    "into account.\n"
    "- failed_or_unexpected: the move failed, or something happened that was not intended."
)
CHECK_FORMAT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "seen": {
                "type": "string",
                "description": "At most 20 words: what the pictures after the move show.",
            },
            "status": {
                "type": "string",
                "enum": [GO_ON, "minor_deviation", "failed_or_unexpected"],
            },
        },
        "required": ["seen", "status"],
        "additionalProperties": False,
    },
}


def check_mode(env: Mapping[str, str]) -> str:
    """``0`` (off), ``1`` (pictures and state), ``state`` (state only) or ``pass``.

    ``pass`` gives the same prompt as ``1``, but nothing is checked and every sequence goes on.
    """
    value = str(env.get(SETTING) or "0").strip()
    if value not in MODES:
        raise InfrastructureFailure(f"{SETTING}={value!r} must be one of {', '.join(MODES)}")
    return value


class CheckedKeyposePolicy(KeyposeAgentPolicy):
    """``KeyposeAgentPolicy`` that has every keypose but the last checked."""

    jaws_in_any_keypose = True

    def __init__(self, **kwargs: Any) -> None:
        env = kwargs.get("env") or {}
        self._check_model = str(env.get(MODEL_SETTING) or DEFAULT_MODEL).strip()
        self._mode = check_mode(env)
        self._checking = self._mode == "1"
        super().__init__(**kwargs)
        if self._checking and not getattr(self._client, "uses_messages_api", lambda: True)():
            raise InfrastructureFailure(f"{SETTING}=1 needs a Claude planner")

    def reset(self) -> None:
        self._before: Observation | None = None
        self._note = ""
        self._checks_made = 0
        self._trace: dict[str, Any] = {}
        self._stop_text = ""
        if getattr(self, "_check_log", None) is not None:
            self._check_log.close()
        self._check_log: audit_log.RequestLog | None = None
        super().reset()

    # ------------------------------------------------------------------ #
    # What the planning model is told
    # ------------------------------------------------------------------ #

    def _build_tools(self, action_spec: RoboDojoActionSpec) -> list[dict[str, Any]]:
        move, *others = super()._build_tools(action_spec)
        function = move["function"]
        if self._mode == "state":
            function["description"] = function["description"].replace(JAWS_LAST, JAWS_ANYWHERE)
            return [move, *others]
        _, _, each = function["description"].partition("\n\nEach keypose: ")
        function["description"] = (
            f"Play 1 to {self._max_keyposes} keyposes in order. Each keypose has `targets`, a "
            "map of absolute targets as described below, and `expect`, what the pictures "
            "should show once it has been played. A dimension that is not named keeps the "
            "value of the keypose before it. A gripper may be named in any keypose and moves "
            "once the arm has arrived there. All keyposes are planned before the robot moves: "
            "if one is unreachable, none is played.\n\nTargets of a keypose: " + each
        )
        keyposes = function["parameters"]["properties"]["keyposes"]
        keyposes["items"] = {
            "type": "object",
            "properties": {
                "targets": keyposes["items"],
                "expect": {
                    "type": "string",
                    "description": (
                        "One short sentence: what the pictures should show after this "
                        "keypose, above all for the objects."
                    ),
                },
            },
            "required": ["targets", "expect"],
        }
        return [move, *others]

    def _sequence_text(self) -> str:
        if self._mode == "state":
            return (
                f"One move_eef call may carry up to {self._max_keyposes} keyposes, played in "
                "order with no pictures in between. After each one only the robot's own state "
                "is read: if an arm ended far from its target, or jaws that held something "
                "have gone fully shut, the rest is dropped and you decide again from a new "
                "observation. Nothing else is noticed. So plan as many keyposes in one call as "
                "you can already decide, grasping and releasing included, and end the call "
                "where you need to see the objects."
            )
        return (
            f"One move_eef call may carry up to {self._max_keyposes} keyposes, played in "
            "order. After each one a quick check compares new pictures with your `expect` for "
            "it. If they agree, the next keypose plays; if not, the rest is dropped and you "
            "decide again from a new observation. So plan as many keyposes in one call as you "
            "can already decide, grasping and releasing included."
        )

    def _read_keypose(self, raw: Any) -> tuple[Any, str, str | None]:
        if self._mode == "state":
            return super()._read_keypose(raw)
        if not isinstance(raw, Mapping) or "targets" not in raw:
            return None, "", "must be an object with `targets` and `expect`"
        expect = raw.get("expect")
        if not isinstance(expect, str) or not expect.strip():
            return None, "", "`expect` must say what the pictures should show after it"
        return raw["targets"], expect.strip(), None

    # ------------------------------------------------------------------ #
    # Playing and checking
    # ------------------------------------------------------------------ #

    def act(self, observation: Observation) -> ActionChunk:
        chunk = super().act(observation)
        self._stop_text = ""
        self._before = observation
        self._trace = chunk.meta.get("trace") or {}
        self._note = str((self._transcript[-1].get("arguments") or {}).get("note") or "")
        return chunk

    def _observation_message(self, observation: Observation) -> dict[str, Any]:
        message = super()._observation_message(observation)
        if self._stop_text:
            message["content"][0]["text"] += "\n" + self._stop_text
        return message

    def keep_playing(self, action: Action, after: Observation) -> bool:
        number = action.meta.get("keypose_end")
        if number is None or number >= len(self._steps):
            return True
        step = self._steps[number - 1]
        assert self._before is not None
        before, self._before = self._before, after
        state = self._read_state(step, before, after)
        if not self._checking:
            self._trace.setdefault("states", []).append({"keypose": number, **state})
            if self._mode == "pass" or not state["alarm"]:
                return True
        if state["alarm"]:
            record = {
                "keypose": number,
                "of": len(self._steps),
                "expect": step["expect"],
                "status": STATE_ALARM,
                "seen": state["alarm"],
                "latency_s": 0.0,
            }
        else:
            record = self._check(number, step, before, after)
        record["state"] = state
        self._trace.setdefault("checks", []).append(record)
        if record["status"] == GO_ON:
            return True
        # What was not played was never asked of the arms or the jaws.
        self._last_targets = dict(step["target_poses"])
        self._gripper_goals = dict(step["jaws"])
        said = (
            "the check could not be made"
            if record["status"] == FAILED
            else record["seen"]
            if record["status"] == STATE_ALARM
            else f"the check reported {record['status']}: {record['seen']}"
        )
        self._stop_text = (
            f"The sequence was stopped after keypose {number} of {len(self._steps)}, because "
            f"{said} The keyposes after it were not played."
        )
        return False

    def _read_state(
        self, step: Mapping[str, Any], before: Observation, after: Observation
    ) -> dict[str, Any]:
        """How far the arms of this keypose ended from their targets, and the jaws."""
        arrival: dict[str, float] = {}
        for arm, target in step["moved"].items():
            measured = self._measured_pose(after, arm)
            if measured is None:
                continue
            reached, wanted = pose.pose_to_values(measured), pose.pose_to_values(target)
            gap = [reached[axis] - wanted[axis] for axis in pose.POSITION_AXES]
            arrival[arm] = round(float(np.linalg.norm(gap)) * 1000, 1)
        jaws = {arm: round(self._measured_gripper(after, arm), 3) for arm in pose.ARMS}
        said = [
            f"the {arm} arm ended {gap:.0f} mm from its target."
            for arm, gap in sorted(arrival.items())
            if gap > ARRIVAL_MM
        ]
        # Only when something was held and nobody asked the jaws to close.
        said += [
            f"the {arm} jaws now read fully shut, as they do when nothing is between them."
            for arm in pose.ARMS
            if f"{arm}_gripper" not in step["named"]
            and jaws[arm] <= SHUT_JAW
            and self._measured_gripper(before, arm) > HELD_JAW
        ]
        return {"arrival_mm": arrival, "jaws": jaws, "alarm": " ".join(said)}

    def _check(
        self, number: int, step: Mapping[str, Any], before: Observation, after: Observation
    ) -> dict[str, Any]:
        request = self._check_request(step, before, after)
        record: dict[str, Any] = {
            "keypose": number,
            "of": len(self._steps),
            "expect": step["expect"],
            "status": FAILED,
            "seen": "",
            "model": self._check_model,
        }
        started = time.monotonic()
        if self._checks_made >= MAX_CHECKS:
            return {**record, "error": f"{MAX_CHECKS} checks made", "latency_s": 0.0}
        self._checks_made += 1
        keys = [key for _, key in getattr(self._client, "_keys", [])]
        reply = ask(self._client._claude_client(), request, record, keys)
        if reply is not None:
            record.update(usage=reply["usage"], timing=reply["timing"], stop=reply["stop_reason"])
            try:
                answer = json.loads(reply["choices"][0]["message"]["content"])
                record.update(status=str(answer["status"]), seen=str(answer["seen"]))
            except (json.JSONDecodeError, KeyError, TypeError):
                record["error"] = "the check gave no usable answer"
        record["latency_s"] = time.monotonic() - started
        self._log_check(request, record)
        return record

    def _check_request(
        self, step: Mapping[str, Any], before: Observation, after: Observation
    ) -> dict[str, Any]:
        def text(value: str) -> dict[str, Any]:
            return {"type": "text", "text": value}

        def pictures(observation: Observation) -> list[dict[str, Any]]:
            return [
                {"type": "image_url", "image_url": {"url": encode_jpeg_data_uri(image)}}
                for image in observation.images.values()
            ]

        content = [
            text(
                f"Task: {after.instruction or ''}\nThe plan's note: {self._note}\n"
                f"Targets of the last move: {json.dumps(step['named'])}\n"
                f"Expected after it: {step['expect']}\nPictures BEFORE it:"
            ),
            *pictures(before),
            text("Pictures AFTER it:"),
            *pictures(after),
            text("Did the last move go as intended?"),
        ]
        request = claude_messages.build_request(
            model=self._check_model,
            messages=[
                {"role": "system", "content": CHECK_SYSTEM},
                {"role": "user", "content": content},
            ],
            tools=[],
            settings=claude_messages.RequestSettings(
                effort=EFFORT, max_tokens=MAX_TOKENS, cache_ttl=None
            ),
        )
        request["output_config"]["format"] = CHECK_FORMAT
        return request

    def _log_check(self, request: Mapping[str, Any], record: Mapping[str, Any]) -> None:
        if not self._log_requests:
            return
        if self._check_log is None:
            layout = "unknown" if self._layout_id is None else self._layout_id
            self._check_log = audit_log.RequestLog(
                Path(self._env["L4_INSPECT_TRACE_DIR"])
                / self._env.get("ROBODOJO_RUN_ID", "l4-inspect")
                / f"layout-{layout}"
                / CHECK_LOG
            )
        self._check_log.append(request, {"call_index": self._calls, "check": dict(record)})

    def audit_config(self) -> dict[str, Any]:
        config = super().audit_config()
        config["policy_config"]["keypose_check"] = (
            {
                "model": self._check_model,
                "effort": EFFORT,
                "arrival_mm": ARRIVAL_MM,
                "shut_jaw": SHUT_JAW,
                "held_jaw": HELD_JAW,
            }
            if self._checking
            else {"arrival_mm": ARRIVAL_MM, "shut_jaw": SHUT_JAW, "held_jaw": HELD_JAW}
            if self._mode == "state"
            else "pass"
        )
        return config
