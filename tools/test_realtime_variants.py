#!/usr/bin/env python3
"""Offline tests of the agent's real-time variants (policy/GPT_6_Astra_Direct_EEF/realtime.py).

The Cartesian agent, the real Anthropic SDK and the local stand-in for the Claude
API, with a stub in place of the motion planner and of the simulator: the stub
"robot" lands exactly on every planned target unless a test says otherwise. No
key, no model, no simulator; about two minutes.

    python tools/test_realtime_variants.py
"""

from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "RoboDojo"))
sys.path.insert(0, str(REPO / "tools"))

import fake_claude_api  # noqa: E402
import test_claude_client as base  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF import policy as eef  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF import (  # noqa: E402
    geometry,
    locate_first,
    pose,
    realtime,
)
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.types import Observation  # noqa: E402


real_complete = locate_first.claude_messages.complete


def _camera(position, look_at):
    """A camera in the simulator's convention: looking along -z, +y up."""
    position = np.asarray(position, dtype=np.float64)
    forward = np.asarray(look_at, dtype=np.float64) - position
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = right, np.cross(right, forward), -forward, position
    return np.array([[600.0, 0, 320], [0, 600.0, 240], [0, 0, 1]]), T


CAMERAS = {
    "head": _camera([0.0, -0.9, 1.6], [0.0, -0.1, 0.8]),
    "left_wrist": _camera([-0.5, -0.5, 1.2], [0.0, -0.1, 0.8]),
    "right_wrist": _camera([0.5, -0.5, 1.2], [0.0, -0.1, 0.8]),
}


class World:
    """A robot that reaches every planned pose, and a planner that plans anything."""

    def __init__(self) -> None:
        self.joints = {arm: np.zeros(6, dtype=np.float32) for arm in pose.ARMS}
        self.gripper = {arm: 1.0 for arm in pose.ARMS}
        self.poses = {
            arm: pose.values_to_pose(
                {"x": x, "y": -0.2, "z": 0.92, "pitch_deg": 0.0, "roll_deg": 0.0, "yaw_deg": 0.0}
            )
            for arm, x in (("left", -0.3), ("right", 0.3))
        }
        self.pending: dict[str, np.ndarray] = {}
        self.plans = 0
        self.refuse_plans: set[int] = set()  # 1-based indices of plans to refuse
        self.miss_m = 0.0  # how far the hand lands from every target, along x
        self.short_m = 0.0  # how far above every target the hand stops (contact)
        self.holding = False  # whether a closed jaw has something in it
        self.step = 0
        self.chunks: list[dict] = []

    def plan(self, *, arm: str, target_pose):
        self.plans += 1
        if self.plans in self.refuse_plans:
            return {"status": "Fail"}
        self.pending[arm] = np.asarray(target_pose, dtype=np.float64)
        start = self.joints[arm]
        return {"status": "Success", "position": np.stack([start, start + 0.04])}

    def opening(self, arm: str) -> float:
        """Finger gap in metres: zero when a closed jaw holds nothing."""
        if self.gripper[arm] > 0.5:
            return 0.108
        return 0.004 if self.holding else 0.0

    def observation(self) -> Observation:
        rng = np.random.default_rng(self.step)
        state = {}
        for arm in pose.ARMS:
            state[f"{arm}_arm_joint_state"] = self.joints[arm].copy()
            reading = self.gripper[arm]
            if self.holding and reading < 0.38:
                reading = 0.38
            state[f"{arm}_ee_joint_state"] = np.asarray([reading], dtype=np.float32)
            state[f"{arm}_ee_pose"] = self.poses[arm].copy()
        return Observation(
            images={
                name: rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
                for name in ("head", "left_wrist", "right_wrist")
            },
            state=state,
            instruction="lift the cup",
            step=self.step,
            remaining_steps=300 - self.step,
        )

    def play(self, chunk) -> None:
        last = chunk.actions[-1].data
        for arm in pose.ARMS:
            self.joints[arm] = np.asarray(last[f"{arm}_arm_joint_state"], dtype=np.float32)
            self.gripper[arm] = float(np.asarray(last[f"{arm}_ee_joint_state"]).reshape(-1)[0])
        for arm, target in self.pending.items():
            landed = target.copy()
            landed[0] += self.miss_m
            landed[2] += self.short_m
            self.poses[arm] = landed
        self.pending = {}
        self.step += 1
        self.chunks.append(dict(chunk.meta["trace"]))


class VariantTest(unittest.TestCase):
    def start(self, script: str = "lift", moves: int = 3, **variant: str) -> eef.EefAgentPolicy:
        self.fake = fake_claude_api.FakeClaude(script=script, moves=moves)
        self.server = fake_claude_api.serve(self.fake)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.world = World()
        env = {
            "L4_INSPECT_BASE_URL": f"http://127.0.0.1:{self.server.server_address[1]}",
            "ANTHROPIC_API_KEY": base.OFFLINE_KEY,
            "L4_INSPECT_USE_RECIPE": "0",
            **variant,
        }
        made = eef.EefAgentPolicy
        if locate_first.locate_first(env):
            made = locate_first.with_locate_first(made)
        return made(
            action_spec=base.action_spec(),
            env=env,
            planner=self.world.plan,
            finger_opening=self.world.opening,
            cameras=lambda: CAMERAS,
        )

    def run_episode(self, policy: eef.EefAgentPolicy, turns: int = 30) -> list[dict]:
        for _ in range(turns):
            chunk = policy.act(self.world.observation())
            self.world.play(chunk)
            if chunk.actions[0].meta.get("request_stop"):
                break
        return self.world.chunks

    def assert_history_was_only_appended_to(self) -> None:
        for record in self.fake.records:
            self.assertEqual(record["status"], 200, record)
            self.assertIn(record["earlier_turns_unchanged"], (True, None), record)

    def user_texts(self, policy: eef.EefAgentPolicy) -> list[str]:
        texts = []
        for message in policy._messages:
            if message.get("role") == "user" and isinstance(message.get("content"), list):
                texts.append(message["content"][0].get("text", ""))
        return texts

    # ------------------------------------------------------------------ #

    def test_with_every_variant_off_the_prompt_is_the_stock_one(self) -> None:
        policy = self.start()
        names = [tool["function"]["name"] for tool in policy._tools]
        self.assertEqual(names, ["move_eef", "give_up"])
        move = policy._tools[0]["function"]
        self.assertEqual(move["parameters"]["required"], ["targets", "note"])
        self.assertEqual(sorted(move["parameters"]["properties"]), ["note", "targets"])
        self.assertNotIn("waypoint", move["description"])
        self.assertNotIn("Real-time operation", policy._system_message())
        self.assertTrue(policy._system_message().endswith(policy.action_spec.docs.strip()))
        record = policy.audit_config()["policy_config"]["realtime"]
        self.assertEqual(
            record,
            {
                "waypoints": 0,
                "waypoints_free": False,
                "note": True,
                "predict": False,
                "skills": False,
                "free": False,
                "overlay": False,
                "locate": False,
                "grasp_check": False,
                "pace": False,
                "ahead": False,
                "look": False,
                "repeat": False,
                "slow": False,
                "slow_max": 3.0,
                "guard_mm": 25.0,
            },
        )
        chunks = self.run_episode(policy)
        self.assertEqual([c["tool"] for c in chunks], ["move_eef"] * 3 + ["give_up"])
        self.assertEqual(len(self.fake.records), 4)
        self.assertFalse(any(c.get("local") for c in chunks))
        self.assert_history_was_only_appended_to()

    def test_waypoints_are_played_without_a_model_call(self) -> None:
        policy = self.start(L4_INSPECT_RT_WAYPOINTS="4")
        move = policy._tools[0]["function"]
        self.assertEqual(move["parameters"]["required"], ["waypoints", "note"])
        self.assertEqual(move["parameters"]["properties"]["waypoints"]["maxItems"], 4)
        self.assertIn("Real-time operation", policy._system_message())
        chunks = self.run_episode(policy)
        # Three calls of two waypoints each, then give_up: six motions, four requests.
        self.assertEqual([c["tool"] for c in chunks], ["move_eef"] * 6 + ["give_up"])
        self.assertEqual([bool(c.get("local")) for c in chunks[:6]], [False, True] * 3)
        self.assertEqual(len(self.fake.records), 4)
        self.assertEqual(policy.calls, 4)
        reports = [t for t in self.user_texts(policy) if "Executed without consulting you" in t]
        self.assertEqual(len(reports), 3)
        self.assertIn("step 2 of 2 (waypoint) played; the sequence is complete.", reports[0])
        self.assertIn("Arrival check", reports[0])
        self.assertIn("Accepted a sequence of 2 steps", policy.transcript()[0]["tool_result"])
        self.assert_history_was_only_appended_to()

    def test_a_refused_waypoint_ends_the_sequence_and_is_reported(self) -> None:
        policy = self.start(L4_INSPECT_RT_WAYPOINTS="4", moves=1)
        self.world.refuse_plans = {2}
        chunks = self.run_episode(policy)
        self.assertEqual([c["tool"] for c in chunks], ["move_eef", "give_up"])
        report = self.user_texts(policy)[-1]
        self.assertIn("step 2 of 2 (waypoint) was refused", report)
        self.assertIn("its last 1 step(s) were not executed", report)
        self.assert_history_was_only_appended_to()

    def test_a_missed_waypoint_stops_the_sequence(self) -> None:
        policy = self.start(L4_INSPECT_RT_WAYPOINTS="4", moves=1)
        self.world.miss_m = 0.05
        chunks = self.run_episode(policy)
        self.assertEqual([c["tool"] for c in chunks], ["move_eef", "give_up"])
        self.assertIn("ended 50 mm from the step before", self.user_texts(policy)[-1])

    def test_bad_waypoints_are_repaired(self) -> None:
        policy = self.start(L4_INSPECT_RT_WAYPOINTS="2")
        observation = self.world.observation()
        too_many = policy._handle_motion(
            "move_eef", {"waypoints": [{"right_z": 0.9}] * 3}, observation
        )
        self.assertTrue(too_many.repairable)
        self.assertIn("at most 2 waypoints", too_many.tool_result)
        unknown = policy._handle_motion(
            "move_eef", {"waypoints": [{"right_z": 0.9}, {"nope": 1.0}]}, observation
        )
        self.assertTrue(unknown.repairable)
        self.assertIn("waypoint 2: unknown dimension", unknown.tool_result)
        self.assertEqual(policy._queue, [])

    def test_the_note_can_be_left_out(self) -> None:
        policy = self.start(L4_INSPECT_RT_NOTE="0")
        move = policy._tools[0]["function"]
        self.assertEqual(move["parameters"]["required"], ["targets"])
        self.assertNotIn("note", move["parameters"]["properties"])
        self.assertNotIn("Real-time operation", policy._system_message())
        self.run_episode(policy)
        self.assertNotIn("note", policy.transcript()[0]["arguments"])
        self.assert_history_was_only_appended_to()

    def test_prediction_adds_a_field_and_a_paragraph(self) -> None:
        policy = self.start(L4_INSPECT_RT_PREDICT="1")
        move = policy._tools[0]["function"]
        self.assertEqual(move["parameters"]["required"], ["targets", "note", "expect"])
        self.assertIn("predict what the next observation will show", policy._system_message())
        self.run_episode(policy)
        self.assertIn("expect", policy.transcript()[0]["arguments"])

    def test_a_grasp_on_nothing_skips_the_lift(self) -> None:
        policy = self.start(script="skills", moves=2, L4_INSPECT_RT_SKILLS="1")
        names = [tool["function"]["name"] for tool in policy._tools]
        self.assertEqual(names, ["move_eef", "grasp", "place", "give_up"])
        chunks = self.run_episode(policy)
        labels = [c.get("label") for c in chunks]
        self.assertEqual(
            labels[:3],
            ["open and move above the grasp point", "descend", "close the jaws"],
        )
        self.assertEqual(
            labels[3:7],
            ["move above the release point", "descend", "open the jaws", "retreat upward"],
        )
        self.assertEqual(chunks[-1]["tool"], "give_up")
        # grasp, place and give_up: three requests for seven motions.
        self.assertEqual(len(self.fake.records), 3)
        texts = self.user_texts(policy)
        self.assertTrue(any("so nothing is held; its last 1 step(s) were not executed" in t for t in texts))
        self.assertTrue(any("the right fingers are 0.0 mm apart" in t for t in texts))
        self.assertEqual(policy.transcript()[0]["tool"], "grasp")
        self.assert_history_was_only_appended_to()

    def test_a_grasp_that_holds_lifts(self) -> None:
        policy = self.start(script="skills", moves=2, L4_INSPECT_RT_SKILLS="1")
        self.world.holding = True
        chunks = self.run_episode(policy)
        self.assertEqual(chunks[3].get("label"), "lift")
        self.assertTrue(chunks[3]["local"])
        self.assertEqual(chunks[3]["source"], "grasp")
        self.assertTrue(any("fingers are 4.0 mm apart" in t for t in self.user_texts(policy)))

    def test_a_descent_that_stops_on_contact_does_not_stop_the_sequence(self) -> None:
        policy = self.start(script="skills", moves=2, L4_INSPECT_RT_SKILLS="1")
        self.world.holding = True
        self.world.short_m = 0.04  # every motion ends 4 cm above its target
        chunks = self.run_episode(policy)
        self.assertEqual(
            [c.get("label") for c in chunks[:4]],
            ["open and move above the grasp point", "descend", "close the jaws", "lift"],
        )

    def test_a_refused_lift_tries_the_pull_back(self) -> None:
        policy = self.start(script="skills", moves=2, L4_INSPECT_RT_SKILLS="1")
        self.world.holding = True
        self.world.refuse_plans = {3}  # hover, descend, then the straight lift
        chunks = self.run_episode(policy)
        self.assertEqual(chunks[3].get("label"), "lift, alternative pose")

    def test_skill_arguments_are_checked(self) -> None:
        steps, error = realtime.expand_skill("grasp", {"arm": "middle", "x": 0, "y": 0, "z": 0.8}, None)
        self.assertEqual(steps, [])
        self.assertIn("arm must be one of", error)
        steps, error = realtime.expand_skill("place", {"arm": "left", "x": 0, "y": "a", "z": 0.8}, None)
        self.assertIn("'y' must be a finite number", error)
        steps, error = realtime.expand_skill(
            "grasp", {"arm": "right", "x": 0.3, "y": 0.0, "z": 0.78, "lift_m": None}, None
        )
        self.assertIsNone(error)
        self.assertAlmostEqual(steps[3]["targets"]["right_z"], 0.90)
        policy = self.start(L4_INSPECT_RT_SKILLS="1")
        outcome = policy._handle_motion(
            "grasp", {"arm": "right", "x": 0.3, "y": 0.0, "z": 0.5}, self.world.observation()
        )
        self.assertTrue(outcome.repairable)
        self.assertIn("target for 'right_z' is outside", outcome.tool_result)
        self.assertEqual(policy._queue, [])

    def test_translate_and_rotate_are_offsets_from_the_measured_pose(self) -> None:
        policy = self.start(script="free", moves=2, L4_INSPECT_RT_FREE="1")
        names = [tool["function"]["name"] for tool in policy._tools]
        self.assertEqual(names, ["move_eef", "translate", "rotate", "give_up"])
        self.assertIn("translate and rotate", policy._system_message())
        before = policy._measured_values(self.world.observation(), "right")
        chunks = self.run_episode(policy)
        self.assertEqual([c.get("source") for c in chunks], ["translate", "rotate", None])
        self.assertEqual(
            [c["tool"] for c in policy.transcript()], ["translate", "rotate", "give_up"]
        )
        self.assertEqual(len(self.fake.records), 3)
        after = policy._measured_values(self.world.observation(), "right")
        self.assertAlmostEqual(after["z"] - before["z"], 0.02, places=3)
        self.assertAlmostEqual(after["x"], before["x"], places=3)
        self.assertAlmostEqual(after["yaw_deg"] - before["yaw_deg"], 10.0, places=1)
        self.assertAlmostEqual(after["pitch_deg"], before["pitch_deg"], places=1)
        self.assert_history_was_only_appended_to()

    def test_free_space_arguments_are_checked(self) -> None:
        measured = {"x": 0.3, "y": 0.0, "z": 0.9, "pitch_deg": 0.0, "roll_deg": 0.0, "yaw_deg": 0.0}
        for name, arguments, message in (
            ("translate", {"arm": "middle", "dz": 0.1}, "arm must be one of"),
            ("translate", {"arm": "right"}, "at least one non-zero offset"),
            ("translate", {"arm": "right", "dz": "up"}, "must be a finite number"),
            ("translate", {"arm": "right", "dyaw_deg": 5}, "does not take 'dyaw_deg'"),
            ("rotate", {"arm": "left", "dz": 0.1}, "does not take 'dz'"),
        ):
            targets, error = realtime.free_targets(name, arguments, measured)
            self.assertEqual(targets, {})
            self.assertIn(message, error or "")
        targets, error = realtime.free_targets(
            "translate", {"arm": "left", "dx": -0.05, "dz": 0.1}, measured
        )
        self.assertIsNone(error)
        self.assertEqual(sorted(targets), ["left_x", "left_z"])
        self.assertAlmostEqual(targets["left_x"], 0.25)
        self.assertAlmostEqual(targets["left_z"], 1.0)

    def test_free_space_waypoints_cannot_move_a_gripper(self) -> None:
        policy = self.start(
            moves=1, L4_INSPECT_RT_WAYPOINTS="4", L4_INSPECT_RT_WAYPOINTS_FREE="1"
        )
        self.assertIn("free space", policy._tools[0]["function"]["description"])
        self.assertIn("Two kinds of motion", policy._system_message())
        observation = self.world.observation()
        outcome = policy._handle_motion(
            "move_eef",
            {"waypoints": [{"right_z": 0.95}, {"right_gripper": 0.0}], "note": "x"},
            observation,
        )
        self.assertIsNone(outcome.chunk)
        self.assertTrue(outcome.repairable)
        self.assertIn("waypoint 2 moves a gripper", outcome.tool_result)
        outcome = policy._handle_motion(
            "move_eef", {"waypoints": [{"right_gripper": 0.0}], "note": "x"}, observation
        )
        self.assertIsNotNone(outcome.chunk)
        # The stand-in's two z waypoints are free-space motion and still play locally.
        policy = self.start(
            moves=1, L4_INSPECT_RT_WAYPOINTS="4", L4_INSPECT_RT_WAYPOINTS_FREE="1"
        )
        chunks = self.run_episode(policy)
        self.assertEqual([bool(c.get("local")) for c in chunks[:2]], [False, True])
        self.assert_history_was_only_appended_to()

    def test_the_overlay_marks_each_grasp_point_and_lists_its_pixel(self) -> None:
        policy = self.start(L4_INSPECT_RT_OVERLAY="1")
        observation = self.world.observation()
        marked, text = policy._overlay(observation)
        self.assertIn("Image sizes (width x height): 'head' 640x480", text)
        self.assertIn("left grasp point pixel (u, v): 'head' (", text)
        self.assertIn("right grasp point pixel (u, v): 'head' (", text)
        K, T = CAMERAS["head"]
        u, v = geometry.project(K, T, (0.3, -0.2, 0.92))
        self.assertIn(f"'head' ({u:.0f}, {v:.0f})", text)
        self.assertEqual(tuple(marked.images["head"][int(round(v)), int(round(u))]), (0, 255, 255))
        self.assertFalse(np.array_equal(marked.images["head"], observation.images["head"]))
        # The observation itself is left as it was: the video recorder reads it too.
        again = self.world.observation()
        self.assertTrue(np.array_equal(observation.images["head"], again.images["head"]))
        self.assertIn("magenta for the left arm", policy._system_message())

    def test_locate_triangulates_and_does_not_move_the_robot(self) -> None:
        policy = self.start(L4_INSPECT_RT_LOCATE="1")
        self.assertEqual(
            [tool["function"]["name"] for tool in policy._tools], ["move_eef", "locate", "give_up"]
        )
        observation = self.world.observation()
        point = (0.1, 0.05, 0.80)
        head = geometry.project(*CAMERAS["head"], point)
        wrist = geometry.project(*CAMERAS["right_wrist"], point)
        outcome = policy._handle_motion(
            "locate",
            {
                "points": [
                    {"label": "cup", "camera": "head", "u": head[0], "v": head[1],
                     "camera_b": "right_wrist", "u_b": wrist[0], "v_b": wrist[1]},
                    {"camera": "head", "u": head[0], "v": head[1], "z": 0.80},
                    {"camera": "head", "u": head[0], "v": head[1],
                     "camera_b": "right_wrist", "u_b": wrist[0] + 60, "v_b": wrist[1]},
                ]
            },
            observation,
        )
        self.assertIsNone(outcome.chunk)
        self.assertFalse(outcome.repairable)
        lines = outcome.tool_result.split("\n")
        self.assertIn("cup: x=0.1000, y=0.0500, z=0.8000 (two views", lines[0])
        self.assertIn("point 2: x=0.1000, y=0.0500 if it is at z=0.800", lines[1])
        self.assertIn("probably not the same physical point", lines[2])
        self.assertEqual(self.world.plans, 0)
        for arguments, message in (
            ({"points": []}, "non-empty list"),
            ({"points": [{"camera": "top", "u": 1, "v": 1}]}, "unknown camera 'top'"),
            ({"points": [{"camera": "head", "u": 900, "v": 1}]}, "is outside 'head'"),
            ({"points": [{"camera": "head", "u": "a", "v": 1}]}, "'u' must be a number"),
        ):
            outcome = policy._handle_motion("locate", arguments, observation)
            self.assertTrue(outcome.repairable)
            self.assertIn(message, outcome.tool_result)

    def test_locate_first_opens_without_the_model_and_tells_it_the_places(self) -> None:
        with unittest.mock.patch.object(locate_first, "CAMERA", "head"):
            policy = self.start(
                L4_INSPECT_LOCATE_FIRST="1", L4_INSPECT_RT_WAYPOINTS="6",
                L4_INSPECT_RT_LOCATE="1", L4_INSPECT_RT_AHEAD="1",
            )
            first = policy.act(self.world.observation())
            # The opening is played before the planning model has been asked anything.
            self.assertEqual(first.meta["trace"]["opening"], locate_first.OPENING)
            self.assertEqual(policy.calls, 0)
            self.assertEqual(policy._moves, [])
            self.world.play(first)
            policy.confirm_executed(len(first.actions))
            located = first.meta["trace"]["locate"]
            self.assertEqual((located["status"], len(located["places"]), located["dropped"]),
                             ("located", 2, []))
            K, T = CAMERAS["head"]
            # Without L4_INSPECT_LOCATE_TOP_Z the pixels are places on the table surface.
            at = geometry.on_plane(geometry.pixel_ray(K, T, 260, 263), locate_first.TABLE_SURFACE_Z)
            self.assertAlmostEqual(located["places"][0]["x"], at[0], places=3)
            self.assertAlmostEqual(located["places"][0]["y"], at[1], places=3)
            # What the opening did not cover of the small call is charged with the next decision.
            policy._owed_s = 1.25
            second = policy.act(self.world.observation())
            self.assertGreaterEqual(second.meta["realtime_charge_s"], 1.25)
            self.assertIsNone(policy._owed_s)
            self.world.play(second)
            self.run_episode(policy)
        texts = self.user_texts(policy)
        told = [text for text in texts if "fixed opening move" in text]
        self.assertEqual(len(told), 1)
        self.assertIn("left bowl: stands at x", told[0])
        self.assertIn("without calling locate", told[0])
        self.assertIn("left_z=0.920", told[0])
        self.assert_history_was_only_appended_to()

    def test_locate_first_goes_on_when_the_opening_or_the_answer_fails(self) -> None:
        with unittest.mock.patch.object(locate_first, "CAMERA", "head"), \
                unittest.mock.patch.object(
                    locate_first.claude_messages, "complete",
                    side_effect=lambda client, request, **kw: (
                        (_ for _ in ()).throw(RuntimeError("down"))
                        if "format" in request.get("output_config", {})
                        else real_complete(client, request, **kw)
                    ),
                ):
            policy = self.start(L4_INSPECT_LOCATE_FIRST="1")
            self.world.refuse_plans = {1}
            chunks = self.run_episode(policy)
        self.assertNotIn("opening", chunks[0])
        self.assertEqual(chunks[0]["locate"]["status"], "failed")
        self.assertFalse(any("fixed opening move" in text for text in self.user_texts(policy)))
        self.assert_history_was_only_appended_to()

    def test_a_sequence_stops_when_closed_jaws_hold_nothing(self) -> None:
        policy = self.start(L4_INSPECT_RT_WAYPOINTS="6", L4_INSPECT_RT_GRASP_CHECK="1")
        steps = [{"right_z": 0.80, "right_gripper": 0.0}, {"right_z": 0.95}, {"right_x": 0.2}]
        outcome = policy._handle_motion(
            "move_eef", {"waypoints": steps, "note": "x"}, self.world.observation()
        )
        self.world.play(outcome.chunk)
        self.assertIsNone(policy._next_queued_chunk(self.world.observation()))
        report = " ".join(policy._local_report)
        self.assertIn("the right jaws are closed completely", report)
        self.assertIn("its last 2 step(s) were not executed", report)
        self.assertIn("Measured finger gap: left 108.0 mm, right 0.0 mm", policy._finger_gap_text())
        # With something between the jaws the same sequence runs to its end.
        policy = self.start(L4_INSPECT_RT_WAYPOINTS="6", L4_INSPECT_RT_GRASP_CHECK="1")
        self.world.holding = True
        outcome = policy._handle_motion(
            "move_eef", {"waypoints": steps, "note": "x"}, self.world.observation()
        )
        self.world.play(outcome.chunk)
        for _ in range(2):
            chunk = policy._next_queued_chunk(self.world.observation())
            self.assertIsNotNone(chunk)
            self.world.play(chunk)
        self.assertIn("the sequence is complete.", " ".join(policy._local_report))

    def test_settings_out_of_range_are_refused(self) -> None:
        with self.assertRaises(eef.InfrastructureFailure):
            self.start(L4_INSPECT_RT_WAYPOINTS="99")


if __name__ == "__main__":
    unittest.main(verbosity=2)
