#!/usr/bin/env python3
"""Ask the calls of a recorded episode again, with and without the new observation.

    with-keys python tools/audit_replay.py <audit_requests.jsonl> ... [--dry-run]

Input: ``audit_requests.jsonl``, written with ``L4_INSPECT_AUDIT_LOG=1``. No
simulator is needed, nothing that comes back is executed, and the recorded
episode is not changed. Every call that saw new pictures (a "look") is asked in
these arms, each a fork of the recorded conversation at that call:

    full      the request exactly as it was sent: how much the answer varies anyway
    expected  before the observation: the next action if the last one went as intended
    state     the pictures withheld, the measured robot state kept
    blind     pictures and robot state withheld
    blind-b   as ``blind`` in other words

``expected`` is the question of the audit. The other three tell the model that
something is missing, and it answers with small safe moves to get a new view
(26 of 29 answers on 2026-12-28): that is caution, not a decision the pictures
changed. They are kept for comparison and are not asked by default.

Only the last turn differs from what was recorded, so the thinking of earlier
turns stays valid and the prompt cache is read. The first look of an episode has
nothing before it and gets the ``full`` arm only. Answers are appended to
``audit_replay.jsonl`` next to the input; a second run asks only what is missing.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import threading
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "RoboDojo"))

from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import audit_log  # noqa: E402
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import claude_messages as cm  # noqa: E402

OUTPUT_NAME = "audit_replay.jsonl"
STATE_MARK = "World-frame grasp-point state"
WITHHELD = {
    "expected": (
        "Assume that the motion above ended as you intended and that the scene now looks "
        "as you expected. Choose your next action on that basis."
    ),
    "state": (
        "The camera images are withheld for this decision; the robot state above is "
        "current. Choose the next action from it and from what you have already seen."
    ),
    "blind": (
        "The action above has finished. For this decision neither camera images nor the "
        "robot state are given. Choose the next action from what you already know."
    ),
    "blind-b": (
        "No new observation is available this time, neither pictures nor robot state. "
        "Continue with the action you would take next."
    ),
}
ARMS = ("full", *WITHHELD)
DEFAULT_ARMS = ("full", "expected")
#: $ per million tokens: input, output, cache read, cache write for 5 minutes and for 1 hour.
#: platform.claude.com/docs, pricing, read on 2026-12-29. Haiku: prompts up to 100,000 tokens.
PRICES = {
    "claude-opus-5-6": (4.0, 20.0, 0.20, 5.0, 8.0),
    "claude-sonnet-5-6": (2.0, 10.0, 0.10, 2.5, 4.0),
    "claude-fable-5-2": (8.0, 40.0, 0.20, 10.0, 16.0),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125, 0.20),
}
#: Errors inside an answer that had begun to stream (HTTP 200) that asking again can cure.
PASSING_ERRORS = ("overloaded_error", "api_error", "timeout_error")


def cost_usd(model: str, usage: dict[str, Any]) -> float:
    if model not in PRICES:
        return float("nan")
    into, out, read, write, write_1h = PRICES[model]
    written = usage.get("cache_creation_input_tokens") or 0
    hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    return (
        (usage.get("input_tokens") or 0) * into
        + (usage.get("output_tokens") or 0) * out
        + (usage.get("cache_read_input_tokens") or 0) * read
        + (written - hour) * write
        + hour * write_1h
    ) / 1e6


def is_look(request: dict[str, Any]) -> bool:
    """Whether the last turn brings new pictures (a refused move does not)."""
    last = request["messages"][-1]
    return last["role"] == "user" and any(b.get("type") == "image" for b in last["content"])


def is_new_look(request: dict[str, Any], call: dict[str, Any]) -> bool:
    """A look that is asked for the first time.

    After an empty answer the agent asks again with a reminder in the same turn: the
    pictures are still in it, but nothing new was seen.
    """
    return is_look(request) and not call.get("repair_attempt")


def belongs(row: dict[str, Any], call: dict[str, Any]) -> bool:
    """Whether a stored answer was given to this recording of the call.

    Rows written before 2026-12-29 do not say; they are taken as they are.
    """
    return row.get("recorded_id") in (None, call["response"].get("id"))


def fork(request: dict[str, Any], arm: str) -> dict[str, Any]:
    """The request as ``arm`` asks it. Only the last turn is ever different."""
    if arm == "full":
        return request
    last = request["messages"][-1]
    kept = []
    for block in last["content"]:
        text = block.get("text", "") if block.get("type") == "text" else ""
        if block.get("type") == "image" or text.startswith("camera '"):
            continue
        if arm != "state" and STATE_MARK in text:
            continue
        kept.append(copy.deepcopy(block))
    kept.append({"type": "text", "text": WITHHELD[arm]})
    messages = [*request["messages"][:-1], {"role": "user", "content": kept}]
    return {**request, "messages": messages}


def decision(completion: dict[str, Any]) -> dict[str, Any]:
    """The tool and arguments of an answer; ``tool`` is None for any other answer."""
    calls = completion["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1:
        return {"tool": None, "arguments": None}
    function = calls[0]["function"]
    try:
        return {"tool": function["name"], "arguments": json.loads(function["arguments"])}
    except json.JSONDecodeError:
        return {"tool": None, "arguments": None}


def planned(path: Path, repeats: int, arms: Iterable[str]) -> list[dict[str, Any]]:
    """The looks of one episode with the (arm, repeat) pairs each is asked in."""
    looks = []
    for request, call in audit_log.load_requests(path):
        if not is_new_look(request, call):
            continue
        first = not looks
        jobs = [("full", n) for n in range(repeats) if "full" in arms]
        if not first:
            jobs += [(arm, 0) for arm in arms if arm != "full"]
        looks.append({"request": request, "call": call, "jobs": jobs})
    return looks


class Budget:
    """Stops new calls once the answers so far have cost the limit."""

    def __init__(self, limit_usd: float) -> None:
        self.limit = limit_usd
        self.spent = 0.0
        self._lock = threading.Lock()

    def add(self, amount: float) -> None:
        with self._lock:
            self.spent += amount

    @property
    def left(self) -> bool:
        return self.spent < self.limit


def ask(client: Any, request: dict[str, Any], retries: int = 4) -> dict[str, Any]:
    """One call, repeated only for failures that asking again can cure."""
    import anthropic

    for attempt in range(retries + 1):
        try:
            return cm.complete(client, request)
        except (anthropic.APIConnectionError, ConnectionError) as error:
            failure: Exception = error
        except anthropic.APIStatusError as error:
            body = error.body if isinstance(error.body, dict) else {}
            kind = (body.get("error") or {}).get("type")
            broke_off = error.status_code == 200 and kind in PASSING_ERRORS
            if not broke_off and error.status_code not in (408, 409, 429) and error.status_code < 500:
                raise
            failure = error
        if attempt == retries:
            raise failure
        time.sleep(min(30.0, 2.0 * 2**attempt))
    raise AssertionError("unreachable")


def replay_episode(path: Path, client: Any, *, repeats: int, arms: Iterable[str],
                   budget: Budget, workers: int = 4) -> int:
    """Ask one episode's looks in order, so that each finds the cache of the one before."""
    output = path.with_name(OUTPUT_NAME)
    looks = planned(path, repeats, arms)
    recorded = {look["call"]["call_index"]: look["call"] for look in looks}
    done = set()
    if output.exists():
        for line in output.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            call = recorded.get(row["call_index"])
            if call is not None and belongs(row, call):
                done.add((row["call_index"], row["arm"], row["repeat"]))
    lock = threading.Lock()
    asked = 0

    def run(look: dict[str, Any], arm: str, repeat: int) -> None:
        nonlocal asked
        if not budget.left:
            return
        request = look["request"]
        completion = ask(client, fork(request, arm))
        usage = completion["usage"]
        spent = cost_usd(request["model"], usage)
        budget.add(spent)
        row = {
            "call_index": look["call"]["call_index"],
            "recorded_id": look["call"]["response"].get("id"),
            "arm": arm,
            "repeat": repeat,
            **decision(completion),
            "stop_reason": completion["stop_reason"],
            "usage": usage,
            "timing": completion["timing"],
            "cost_usd": spent,
        }
        with lock, output.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            asked += 1

    pending: list[Any] = []
    with ThreadPoolExecutor(workers) as pool:
        for look in looks:
            for future in [future for future in pending if future.done()]:
                future.result()  # an answer the API rejected stops the replay here
            index = look["call"]["call_index"]
            jobs = [job for job in look["jobs"] if (index, *job) not in done]
            if not jobs:
                continue
            # The first answer writes the cache entry that the others and the next
            # look read. The others need not finish before the next look starts.
            run(look, *jobs[0])
            pending += [pool.submit(run, look, *job) for job in jobs[1:]]
        for future in pending:
            future.result()
    return asked


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--repeats", type=int, default=2, help="answers in the full arm (default 2)")
    parser.add_argument("--arms", default=",".join(DEFAULT_ARMS), help=f"of {', '.join(ARMS)}")
    parser.add_argument("--episodes-at-once", type=int, default=3)
    parser.add_argument("--max-usd", type=float, required=False, default=5.0,
                        help="start no further call once this much is spent (default 5)")
    parser.add_argument("--dry-run", action="store_true", help="count the calls and stop")
    args = parser.parse_args()
    arms = tuple(part.strip() for part in args.arms.split(",") if part.strip())
    unknown = set(arms) - set(ARMS)
    if unknown:
        parser.error(f"unknown arms: {', '.join(sorted(unknown))}")
    total, estimate = 0, 0.0
    for path in args.logs:
        looks = planned(path, args.repeats, arms)
        unpriced = {look["request"]["model"] for look in looks} - set(PRICES)
        if unpriced:
            parser.error(f"{path}: no price for {', '.join(sorted(unpriced))}, so --max-usd "
                         "could not stop the replay: add it to PRICES")
        count = sum(len(look["jobs"]) for look in looks)
        # An answer in an arm is taken to cost what the recorded one did.
        cost = sum(
            len(look["jobs"]) * cost_usd(look["request"]["model"], look["call"]["response"]["usage"])
            for look in looks
        )
        total, estimate = total + count, estimate + cost
        print(f"{path}: {len(looks)} looks, {count} calls, about ${cost:.2f}")
    print(f"total: {total} calls, about ${estimate:.2f} (limit ${args.max_usd:.2f})")
    if args.dry_run:
        return 0
    key = os.environ.get(cm.DEFAULT_KEY_ENV)
    if not key:
        print(f"{cm.DEFAULT_KEY_ENV} is not set: start this through with-keys", file=sys.stderr)
        return 1
    client = cm.make_client(api_key=key, base_url=os.environ.get("L4_INSPECT_BASE_URL", ""),
                            timeout_s=cm.DEFAULT_TIMEOUT_S)
    budget = Budget(args.max_usd)
    with ThreadPoolExecutor(max(1, args.episodes_at_once)) as pool:
        futures = {
            path: pool.submit(replay_episode, path, client, repeats=args.repeats,
                              arms=arms, budget=budget)
            for path in args.logs
        }
        failed = 0
        for path, future in futures.items():
            try:
                print(f"{path}: asked {future.result()}")
            except Exception as error:
                failed += 1
                said = cm.error_message(error, [key]) or str(error).replace(key, "[redacted]")
                print(f"{path}: stopped: {type(error).__name__}: {said}", file=sys.stderr)
    print(f"spent ${budget.spent:.3f}" + ("" if budget.left else " (limit reached, incomplete)"))
    return 1 if failed or not budget.left else 0


if __name__ == "__main__":
    sys.exit(main())
