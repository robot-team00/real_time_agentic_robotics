#!/usr/bin/env python3
"""Offline tests of the agent's Claude client. No key, no network, no simulator.

    python tools/test_claude_client.py            (inside claude-<you> or shell-<you>)

The first half tests the rendering in ``inspect/claude_messages.py`` by itself.
The second half runs the agent's real loop (``JointAgentPolicy.act``) with the
real Anthropic SDK against ``tools/fake_claude_api.py``, which answers with a
script and rejects what the Claude API would reject. They show that the client
keeps the rules; they cannot show what the model does or how long it takes.
"""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "RoboDojo"))
sys.path.insert(0, str(REPO / "tools"))

import fake_claude_api  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import (  # noqa: E402
    claude_messages as cm,
)
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import (  # noqa: E402
    policy as agent,
)
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.types import (  # noqa: E402
    JOINT_CHANNELS,
    Observation,
)

# Not a key. Long and odd on purpose: the transcript blanks every string that
# contains the key's value, so a short word here would blank ordinary text.
OFFLINE_KEY = "sk-offline-standin-000000"
IMAGE = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAEB"
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "move_joints",
            "description": "Move.",
            "parameters": {
                "type": "object",
                "properties": {"targets": {"type": "object"}, "note": {"type": "string"}},
                "required": ["targets", "note"],
            },
        },
    }
]


def observation_message(step: int) -> dict:
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": f"Joint state:\nj1={step}.0000"},
            {"type": "text", "text": f"camera 'head' (step {step}):"},
            {"type": "image_url", "image_url": {"url": IMAGE}},
        ],
    }


def reply(*blocks: dict, stop_reason: str = "tool_use", **extra) -> dict:
    return {
        "id": "msg_1",
        "model": "claude-fable-5-2",
        "content": list(blocks),
        "stop_reason": stop_reason,
        "usage": {"input_tokens": 10, "output_tokens": 5},
        **extra,
    }


def thinking(signature: str) -> dict:
    return {"type": "thinking", "thinking": "", "signature": signature}


def tool_use(call_id: str, **targets: float) -> dict:
    return {
        "type": "tool_use",
        "id": call_id,
        "name": "move_joints",
        "input": {"targets": targets, "note": "n"},
    }


class RenderingTest(unittest.TestCase):
    def test_tools(self) -> None:
        rendered = cm.chat_tools_to_claude_tools(TOOLS)
        self.assertEqual(set(rendered[0]), {"name", "description", "input_schema"})
        self.assertEqual(rendered[0]["input_schema"], TOOLS[0]["function"]["parameters"])

    def test_first_request(self) -> None:
        system, messages = cm.chat_messages_to_claude(
            [
                {"role": "system", "content": "You control a robot."},
                {"role": "user", "content": "Goal: pick up the cup"},
                observation_message(0),
            ]
        )
        self.assertEqual(system, "You control a robot.")
        # Goal and first observation are both from the user: one turn.
        self.assertEqual([m["role"] for m in messages], ["user"])
        kinds = [block["type"] for block in messages[0]["content"]]
        self.assertEqual(kinds, ["text", "text", "text", "image"])
        source = messages[0]["content"][3]["source"]
        self.assertEqual(source["type"], "base64")
        self.assertEqual(source["media_type"], "image/jpeg")
        self.assertEqual(source["data"], IMAGE.split(",", 1)[1])

    def test_a_link_is_not_an_image(self) -> None:
        linked = {
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": "https://example.com/a.jpg"}}],
        }
        with self.assertRaises(ValueError):
            cm.chat_messages_to_claude([linked])

    def test_turns_go_back_as_returned(self) -> None:
        turns = cm.AssistantTurnStore()
        history = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "Goal"},
            observation_message(0),
        ]
        blocks = [thinking("sig-1"), {"type": "text", "text": "Lifting."}, tool_use("toolu_1", j1=0.1)]
        completion = cm.claude_message_to_chat_completion(
            reply(*blocks), turns=turns, position=len(history)
        )
        message = completion["choices"][0]["message"]
        self.assertEqual(completion["choices"][0]["finish_reason"], "tool_calls")
        self.assertEqual(message["content"], "Lifting.")
        self.assertEqual(message["tool_calls"][0]["id"], "toolu_1")
        # What the agent's loop appends: text and tool calls, no thinking.
        history.append({"role": "assistant", "content": message["content"],
                        "tool_calls": message["tool_calls"]})
        history.append({"role": "tool", "tool_call_id": "toolu_1", "content": "accepted"})
        history.append(observation_message(1))
        _, messages = cm.chat_messages_to_claude(history, turns=turns)
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])
        self.assertEqual(messages[1]["content"], blocks)
        # The tool result leads the turn that also carries the next observation.
        self.assertEqual(
            [block["type"] for block in messages[2]["content"]],
            ["tool_result", "text", "text", "image"],
        )
        self.assertEqual(messages[2]["content"][0]["tool_use_id"], "toolu_1")

    def test_reply_without_a_tool_call_keeps_its_thinking(self) -> None:
        turns = cm.AssistantTurnStore()
        # An earlier attempt replayed into the conversation, with the same text.
        history = [
            {"role": "user", "content": "Goal"},
            {"role": "assistant", "content": "I will think."},
            {"role": "user", "content": "The attempt above is over."},
            observation_message(0),
        ]
        blocks = [thinking("sig-1"), {"type": "text", "text": "I will think."}]
        completion = cm.claude_message_to_chat_completion(
            reply(*blocks, stop_reason="end_turn"), turns=turns, position=len(history)
        )
        self.assertNotIn("tool_calls", completion["choices"][0]["message"])
        history.append({"role": "assistant", "content": "I will think."})
        history.append({"role": "user", "content": "Reply with exactly one tool call."})
        _, messages = cm.chat_messages_to_claude(history, turns=turns)
        self.assertEqual(messages[1]["content"], [{"type": "text", "text": "I will think."}])
        self.assertEqual(messages[3]["content"], blocks)

    def test_rendering_only_ever_appends(self) -> None:
        turns = cm.AssistantTurnStore()
        history = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "Goal"},
            observation_message(0),
        ]
        sent: list[list[dict]] = []
        for step in range(1, 5):
            _, messages = cm.chat_messages_to_claude(history, turns=turns)
            for earlier in sent:
                self.assertEqual(messages[: len(earlier)], earlier)
            sent.append(messages)
            completion = cm.claude_message_to_chat_completion(
                reply(thinking(f"sig-{step}"), tool_use(f"toolu_{step}", j1=0.1 * step)),
                turns=turns,
                position=len(history),
            )
            message = completion["choices"][0]["message"]
            history.append({"role": "assistant", "content": message["content"],
                            "tool_calls": message["tool_calls"]})
            history.append({"role": "tool", "tool_call_id": f"toolu_{step}", "content": "ok"})
            history.append(observation_message(step))

    def test_cut_off_reply_runs_no_tool(self) -> None:
        turns = cm.AssistantTurnStore()
        completion = cm.claude_message_to_chat_completion(
            reply(thinking("sig-1"), tool_use("toolu_1"), stop_reason="max_tokens"),
            turns=turns,
            position=3,
        )
        self.assertEqual(completion["choices"][0]["finish_reason"], "length")
        self.assertNotIn("tool_calls", completion["choices"][0]["message"])
        self.assertIsNone(turns.for_tool_call("toolu_1"))

    def test_two_tool_calls_are_not_kept_whole(self) -> None:
        # The agent folds or refuses two calls, so the turn as returned would
        # leave a call without its result. It is rebuilt from the agent's copy.
        turns = cm.AssistantTurnStore()
        completion = cm.claude_message_to_chat_completion(
            reply(thinking("sig-1"), tool_use("toolu_1"), tool_use("toolu_2")), turns=turns
        )
        self.assertEqual(len(completion["choices"][0]["message"]["tool_calls"]), 2)
        self.assertIsNone(turns.for_tool_call("toolu_1"))

    def test_refusal(self) -> None:
        completion = cm.claude_message_to_chat_completion(
            reply(stop_reason="refusal",
                  stop_details={"type": "refusal", "category": "cyber", "explanation": "e"})
        )
        self.assertEqual(completion["refusal"], {"category": "cyber", "explanation": "e"})
        self.assertEqual(completion["choices"][0]["finish_reason"], "refusal")

    def test_summaries_are_kept_for_the_trace(self) -> None:
        completion = cm.claude_message_to_chat_completion(
            reply({"type": "thinking", "thinking": "The cup is left.", "signature": "s"},
                  tool_use("toolu_1"))
        )
        self.assertEqual(completion["thinking"], ["The cup is left."])


class RequestTest(unittest.TestCase):
    def request(self, **env: str) -> dict:
        settings = cm.settings_from_env(env, effort=env.get("effort", "medium"))
        return cm.build_request(
            model="claude-fable-5-2",
            messages=[{"role": "system", "content": "s"}, observation_message(0)],
            tools=TOOLS,
            settings=settings,
        )

    def test_defaults(self) -> None:
        request = self.request()
        self.assertEqual(request["model"], "claude-fable-5-2")
        self.assertEqual(request["max_tokens"], cm.DEFAULT_MAX_OUTPUT_TOKENS)
        self.assertEqual(request["output_config"], {"effort": "medium"})
        self.assertEqual(request["thinking"], {"type": "adaptive"})
        self.assertEqual(
            request["tool_choice"], {"type": "auto", "disable_parallel_tool_use": True}
        )
        self.assertEqual(request["cache_control"], {"type": "ephemeral"})
        self.assertEqual(request["system"][0]["cache_control"], {"type": "ephemeral"})
        for rejected in ("temperature", "top_p", "top_k", "speed"):
            self.assertNotIn(rejected, request)

    def test_settings(self) -> None:
        request = self.request(
            L4_INSPECT_PROMPT_CACHE="1h",
            L4_INSPECT_THINKING_DISPLAY="summarized",
            L4_INSPECT_SPEED="fast",
            L4_INSPECT_MAX_OUTPUT_TOKENS="8000",
            effort="high",
        )
        self.assertEqual(request["cache_control"], {"type": "ephemeral", "ttl": "1h"})
        self.assertEqual(request["system"][0]["cache_control"], {"type": "ephemeral", "ttl": "1h"})
        self.assertEqual(request["thinking"], {"type": "adaptive", "display": "summarized"})
        self.assertEqual(request["speed"], "fast")
        self.assertEqual(request["max_tokens"], 8000)
        self.assertEqual(request["output_config"], {"effort": "high"})

    def test_cache_off(self) -> None:
        request = self.request(L4_INSPECT_PROMPT_CACHE="off")
        self.assertNotIn("cache_control", request)
        self.assertNotIn("cache_control", request["system"][0])

    def test_bad_settings_are_refused(self) -> None:
        for env in (
            {"effort": "minimal"},
            {"L4_INSPECT_PROMPT_CACHE": "2h"},
            {"L4_INSPECT_THINKING_DISPLAY": "full"},
            {"L4_INSPECT_SPEED": "turbo"},
            {"L4_INSPECT_MAX_OUTPUT_TOKENS": "many"},
            {"L4_INSPECT_MAX_OUTPUT_TOKENS": "0"},
        ):
            with self.subTest(env=env), self.assertRaises(ValueError):
                self.request(**env)


def action_spec() -> agent.RoboDojoActionSpec:
    labels = tuple(f"j{index}" for index in range(1, 15))
    return agent.RoboDojoActionSpec(
        labels=labels,
        low=np.full(len(labels), -1.0),
        high=np.full(len(labels), 1.0),
        control_hz=25.0,
        docs="Offline test embodiment.",
        max_step=tuple(0.05 for _ in labels),
    )


def observation(step: int) -> Observation:
    rng = np.random.default_rng(step)
    return Observation(
        # Camera-sized, so the conversation is long enough to be cached.
        images={
            name: rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
            for name in ("head", "left_wrist", "right_wrist")
        },
        state={name: np.full(size, 0.01 * step) for name, size in JOINT_CHANNELS},
        instruction="lift the cup",
        step=step,
        remaining_steps=200 - step,
    )


class AgentLoopTest(unittest.TestCase):
    """The agent's own loop, the SDK and the stand-in server together."""

    def start(self, script: str = "lift", **settings) -> None:
        self.fake = fake_claude_api.FakeClaude(script=script, moves=3, **settings)
        self.server = fake_claude_api.serve(self.fake)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.env = {
            "L4_INSPECT_BASE_URL": f"http://127.0.0.1:{self.server.server_address[1]}",
            "ANTHROPIC_API_KEY": OFFLINE_KEY,
            "L4_INSPECT_USE_RECIPE": "0",
        }

    def run_episode(self, policy: agent.JointAgentPolicy, turns: int = 8) -> list[str]:
        tools = []
        for step in range(turns):
            chunk = policy.act(observation(step))
            tools.append(chunk.meta["trace"]["tool"])
            if chunk.actions[0].meta.get("request_stop"):
                break
        return tools

    def assert_history_was_only_appended_to(self) -> None:
        for record in self.fake.records:
            self.assertEqual(record["status"], 200, record)
            self.assertIn(record["earlier_turns_unchanged"], (True, None), record)

    def test_episode(self) -> None:
        self.start()
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        tools = self.run_episode(policy)
        self.assertEqual(tools, ["move_joints"] * 3 + ["give_up"])
        self.assert_history_was_only_appended_to()
        self.assertEqual([r["turn"] for r in self.fake.records], [0, 1, 2, 3])
        self.assertEqual([r["images"] for r in self.fake.records], [3, 6, 9, 12])
        self.assertEqual({r["effort"] for r in self.fake.records}, {"medium"})
        # From the second call on, each call reads what the one before wrote.
        for earlier, later in zip(self.fake.records, self.fake.records[1:]):
            wrote = earlier["usage"]["cache_read_input_tokens"] + earlier["usage"][
                "cache_creation_input_tokens"
            ]
            self.assertEqual(later["usage"]["cache_read_input_tokens"], wrote)
        calls = policy.transcript()
        self.assertEqual(len(calls), 4)
        self.assertEqual(
            [call["response"]["timing"]["request_bytes"] for call in calls],
            [record["bytes"] for record in self.fake.records],
        )
        for call in calls:
            self.assertEqual(call["model"], "claude-sonnet-5-6")
            self.assertEqual(call["finish_reason"], "tool_calls")
            self.assertIn("cache_read_input_tokens", call["usage"])
            timing = call["response"]["timing"]
            self.assertGreaterEqual(timing["request_s"], timing["first_event_s"])
            self.assertLess(abs(time.time() - timing["started_unix_s"]), 600)
            self.assertEqual([b["type"] for b in timing["blocks"]], ["thinking", "tool_use"])
            self.assertTrue(call["response"]["request_id"].startswith("req_fake_"))
        audit = policy.audit_config()
        self.assertEqual(audit["planner"], "sonnet")
        self.assertEqual(audit["model"], "claude-sonnet-5-6")
        self.assertEqual(audit["provider_keys"], 1)
        self.assertEqual(audit["policy_config"]["api_style"], "anthropic")
        self.assertEqual(
            audit["policy_config"]["request"],
            {
                "effort": "medium",
                "max_output_tokens": 32000,
                "prompt_cache": "5m",
                "thinking_display": "omitted",
                "speed": "standard",
                "parallel_tool_use": False,
                "timeout_s": 300.0,
                "sdk": cm.sdk_version(),
            },
        )

    def test_sdk_is_loaded_before_the_first_timed_call(self) -> None:
        # Importing the SDK took about a minute on the pod's volume. Inside the
        # first call it was counted as that call's latency.
        self.start()
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        self.assertEqual(list(policy._client._claude_clients), ["ANTHROPIC_API_KEY"])
        self.assertEqual(self.fake.records, [])

    def test_second_episode_starts_clean(self) -> None:
        self.start()
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        self.run_episode(policy)
        policy.reset()
        self.assertEqual(self.run_episode(policy)[-1], "give_up")
        self.assert_history_was_only_appended_to()
        # Same system prompt and tools: the new episode reads them from the cache.
        self.assertGreater(self.fake.records[4]["usage"]["cache_read_input_tokens"], 0)

    def test_text_before_the_tool_call(self) -> None:
        self.start("text-first")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        tools = self.run_episode(policy)
        self.assertEqual(tools, ["move_joints"] * 3 + ["give_up"])
        self.assert_history_was_only_appended_to()
        self.assertEqual(policy.transcript()[0]["validation_error"],
                         "model returned text without a tool call")

    def test_a_refused_move_is_corrected_without_a_new_observation(self) -> None:
        self.start("bad-move")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        tools = self.run_episode(policy)
        # Four calls, three decisions: the first decision took two calls.
        self.assertEqual(tools, ["move_joints"] * 2 + ["give_up"])
        self.assert_history_was_only_appended_to()
        self.assertEqual([r["images"] for r in self.fake.records], [3, 3, 6, 9])
        self.assertEqual([r["messages"] for r in self.fake.records], [1, 3, 5, 7])
        refused, corrected = policy.transcript()[:2]
        self.assertIn("unknown dimension 'no_such_dimension'", refused["validation_error"])
        self.assertFalse(refused["accepted"])
        self.assertEqual((refused["repair_attempt"], corrected["repair_attempt"]), (0, 1))
        self.assertTrue(corrected["accepted"])
        # The correction was asked for inside the cached conversation.
        self.assertGreater(self.fake.records[1]["usage"]["cache_read_input_tokens"], 0)

    def test_reply_cut_off_while_thinking(self) -> None:
        self.start("truncate")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        tools = self.run_episode(policy)
        self.assertEqual(tools[-1], "give_up")
        self.assert_history_was_only_appended_to()
        first = policy.transcript()[0]
        self.assertEqual(first["finish_reason"], "length")
        self.assertEqual(first["validation_error"], "model returned an empty response")

    def test_refusal_is_recorded_and_ends_the_episode(self) -> None:
        self.start("refuse")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        with self.assertRaisesRegex(agent.CapabilityFailure, "category=general_harms"):
            policy.act(observation(0))
        call = policy.transcript()[0]
        self.assertEqual(call["finish_reason"], "refusal")
        self.assertEqual(call["response"]["refusal"]["category"], "general_harms")
        # The refused call was still paid for, and the record says how much.
        self.assertGreater(
            sum(call["usage"][name] for name in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
            0,
        )

    def test_overloaded_is_retried_and_counted(self) -> None:
        self.start("overloaded")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        self.assertEqual(self.run_episode(policy)[-1], "give_up")
        self.assertEqual(policy.audit_config()["provider_status"], {"key0": {"529": 1}})

    def test_error_inside_a_stream_is_retried(self) -> None:
        self.start("stream-error")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        self.assertEqual(self.run_episode(policy)[-1], "give_up")
        self.assertEqual(policy.audit_config()["provider_status"], {"key0": {"no_status": 1}})

    def test_a_stream_that_ends_early_is_asked_for_again(self) -> None:
        self.start("cut-short")
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        self.assertEqual(self.run_episode(policy), ["move_joints"] * 3 + ["give_up"])
        self.assert_history_was_only_appended_to()
        # Five requests, four recorded calls: the partial answer is not one.
        self.assertEqual(len(self.fake.records), 5)
        self.assertEqual(len(policy.transcript()), 4)

    def test_wrong_key_stops_the_run_and_says_why(self) -> None:
        self.start(reject_key=OFFLINE_KEY)
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        with self.assertRaises(agent.InfrastructureFailure) as caught:
            policy.act(observation(0))
        self.assertIn("HTTP 401", str(caught.exception))
        self.assertIn("authentication_error", str(caught.exception))
        # The transcript blanks text that mentions a key: the reason must survive.
        self.assertNotIn("api-key", str(caught.exception))
        self.assertNotIn(OFFLINE_KEY, str(caught.exception))

    def test_missing_key_is_refused_before_any_call(self) -> None:
        self.start()
        del self.env["ANTHROPIC_API_KEY"]
        with self.assertRaisesRegex(agent.InfrastructureFailure, "ANTHROPIC_API_KEY"):
            agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        self.assertEqual(self.fake.records, [])

    def test_settings_the_api_would_reject_are_refused_at_start(self) -> None:
        self.start()
        for extra, pattern in (
            ({"L4_INSPECT_KEEP_ALL_IMAGES": "0"}, "rewrites earlier turns"),
            ({"L4_INSPECT_HARD_TIMEOUT_S": "30"}, "L4_INSPECT_HARD_TIMEOUT_S"),
            ({"L4_INSPECT_REASONING_EFFORT": "minimal"}, "effort level"),
            ({"L4_INSPECT_PROMPT_CACHE": "2h"}, "L4_INSPECT_PROMPT_CACHE"),
        ):
            with self.subTest(extra=extra), self.assertRaisesRegex(
                agent.InfrastructureFailure, pattern
            ):
                agent.JointAgentPolicy(action_spec=action_spec(), env={**self.env, **extra})
        self.assertEqual(self.fake.records, [])

    def test_an_edited_history_is_what_the_stand_in_rejects(self) -> None:
        # Why the image stubbing is refused above: forced on behind the
        # guard, it changes the first observation when the third arrives.
        self.start()
        policy = agent.JointAgentPolicy(action_spec=action_spec(), env=self.env)
        policy._keep_all_images = False
        policy.act(observation(0))
        policy.act(observation(1))
        with self.assertRaisesRegex(
            agent.InfrastructureFailure, "bound to a different conversation"
        ):
            policy.act(observation(2))

    def test_other_planners_are_untouched(self) -> None:
        config = agent.client_config_from_env({"L4_INSPECT_PLANNER": "astra"})
        self.assertEqual(config["model"], "gpt-6-astra")
        self.assertEqual(config["api_style"], "responses")
        self.assertEqual(config["api_key_env"], "ARK_API_KEY,ARK_API_KEY_BACKUP")
        self.assertEqual(config["timeout_s"], 60.0)
        self.assertIsNone(config["request_settings"])

    def test_fast_mode_is_refused_where_the_model_has_none(self) -> None:
        with self.assertRaises(agent.InfrastructureFailure):
            agent.client_config_from_env({"L4_INSPECT_SPEED": "fast"})
        config = agent.client_config_from_env(
            {"L4_INSPECT_PLANNER": "fable", "L4_INSPECT_SPEED": "fast"}
        )
        self.assertEqual(config["request_settings"].speed, "fast")

    def test_fable_is_still_a_planner(self) -> None:
        config = agent.client_config_from_env({"L4_INSPECT_PLANNER": "fable"})
        self.assertEqual(config["model"], "claude-fable-5-2")
        self.assertEqual(config["api_style"], "anthropic")
        self.assertEqual(config["api_key_env"], "ANTHROPIC_API_KEY")


if __name__ == "__main__":
    unittest.main(verbosity=2)
