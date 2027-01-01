#!/usr/bin/env python3
"""A local stand-in for the Claude Messages API, for runs that must cost nothing.

It does two jobs.

1. It answers ``POST /v1/messages`` with a scripted "model", so the whole agent
   loop can run in the simulator, with the real Anthropic SDK inside the
   simulator's process, without a key and without a bill:

       python tools/fake_claude_api.py --port 8765 --log /tmp/requests.jsonl
       L4_INSPECT_BASE_URL=http://127.0.0.1:8765 ANTHROPIC_API_KEY=offline \
           bash policy/GPT_6_Astra_Direct_EEF/eval.sh ...

2. It checks every request against rules the real API enforces for Claude
   Fable 5.2, and answers a violation the way the API does, with HTTP 400:
   settings the model rejects, tool calls without results, and above all a
   thinking block sent back into a conversation whose earlier part has changed.
   It also keeps the books of the prompt cache, so the log shows whether each
   call would have read what the call before it wrote.

It is an emulation written from the API documentation, not the API. It says
nothing about what the model would answer or how long that takes, its token
counts are rough estimates, and a request it accepts can still be rejected by
the real API. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
# What the scripted "model" does. Every script but "lift" and "refuse" misbehaves
# once, in its first answer, and then goes on as "lift" does:
#   lift          small moves (three up, three down, ...), then give_up
#   text-first    text without a tool call
#   truncate      a reply cut off at max_tokens while still thinking
#   bad-move      a move the agent refuses, which it has to correct
#   refuse        a refusal (stop_reason "refusal"), every time
#   overloaded    HTTP 529 before the stream starts
#   stream-error  an error event inside a stream that has started
#   cut-short     a stream that ends, without an error, before the answer is complete
#   look          with look marks and repeat on offer: a marked sequence, proceed as the
#                 answer to each look, one mirrored repeat, then moves as in lift
#   skills        with the tools grasp and place on offer: one grasp in the air (nothing is
#                 held, so its lift is skipped), one place, then moves as in lift
SCRIPTS = ("lift", "text-first", "truncate", "bad-move", "refuse", "overloaded", "stream-error",
           "cut-short", "skills", "free", "look")
MIN_CACHEABLE_TOKENS = 512
LOOKBACK_POSITIONS = 20
CACHE_TTL_S = {"5m": 300.0, "1h": 3600.0}
_HAND_HEIGHT = re.compile(r"^((?:left|right)_z)=(-?\d+(?:\.\d+)?)$", re.MULTILINE)
_HAND_STATE = re.compile(r"^(right)_(x|y|z)=(-?\d+(?:\.\d+)?)$", re.MULTILINE)
_JOINT_ANGLE = re.compile(r"^Joint state:\n(\w+)=(-?\d+(?:\.\d+)?)$", re.MULTILINE)


class ApiError(Exception):
    def __init__(self, status: int, kind: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.kind = kind
        self.message = message


def _without_markers(value: Any) -> Any:
    """Drop cache markers: moving them is not a change to the conversation."""
    if isinstance(value, dict):
        return {k: _without_markers(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [_without_markers(item) for item in value]
    return value


def _canonical(value: Any) -> str:
    return json.dumps(
        _without_markers(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _digest(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()


def _blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return list(content or [])


def _system_blocks(system: Any) -> list[dict[str, Any]]:
    if not system:
        return []
    return _blocks(system)


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    """Width and height from a JPEG's frame header, without decoding it."""
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            return None
        marker = data[index + 1]
        length = int.from_bytes(data[index + 2 : index + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height = int.from_bytes(data[index + 5 : index + 7], "big")
            width = int.from_bytes(data[index + 7 : index + 9], "big")
            return width, height
        index += 2 + length
    return None


def _block_tokens(block: dict[str, Any]) -> int:
    """A rough count; the real tokenizer is not available offline."""
    kind = block.get("type")
    if kind == "image":
        import base64

        source = block.get("source") or {}
        size = None
        if source.get("type") == "base64":
            try:
                size = _jpeg_size(base64.b64decode(source.get("data") or "", validate=False))
            except ValueError:
                size = None
        width, height = size or (1092, 1092)
        return math.ceil(width / 28) * math.ceil(height / 28)
    if kind == "thinking":
        return max(1, len(str(block.get("signature") or "")) // 4)
    return max(1, len(_canonical(block)) // 4)


EFFORT_CHANGE_BETA = "mid-conversation-output-config-2026-07-01"


def _prefix_hash(request: dict[str, Any], message_index: int, block_index: int) -> str:
    """What a thinking block is bound to: system, tools and everything before it.

    Tools count as a set, whatever their order. Thinking blocks themselves are
    left out: an earlier one may be dropped from the front of a conversation
    without touching the later ones, which the chain below checks instead.
    """
    tools = sorted(request.get("tools") or [], key=lambda tool: str(tool.get("name")))
    before = [
        {
            "role": message.get("role"),
            "content": [
                block
                for block in _blocks(message.get("content"))
                if block.get("type") not in ("thinking", "redacted_thinking")
            ],
        }
        for message in request["messages"][:message_index]
    ]
    own = [
        block
        for block in _blocks(request["messages"][message_index].get("content"))[:block_index]
        if block.get("type") not in ("thinking", "redacted_thinking")
    ] if message_index < len(request["messages"]) else []
    return _digest(
        _canonical(_system_blocks(request.get("system"))),
        _canonical(tools),
        _canonical(before),
        _canonical(own),
    )


class FakeClaude:
    """The checks, the books and the scripted answers, apart from the transport."""

    def __init__(
        self,
        *,
        script: str = "lift",
        moves: int = 3,
        think_s: float = 0.0,
        log_path: str | None = None,
        reject_key: str | None = None,
    ) -> None:
        if script not in SCRIPTS:
            raise ValueError(f"unknown script {script!r}; expected one of {SCRIPTS}")
        self.script = script
        self.moves = moves
        self.think_s = think_s
        self.log_path = log_path
        self.reject_key = reject_key
        self.records: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._signatures: dict[str, dict[str, Any]] = {}
        self._cache: dict[str, float] = {}
        self._previous: list[str] | None = None
        self._failed_once = False
        self._opened = False

    # ------------------------------------------------------------------ #
    # Rules of the API
    # ------------------------------------------------------------------ #

    def _validate(self, request: dict[str, Any]) -> None:
        def bad(message: str) -> ApiError:
            return ApiError(400, "invalid_request_error", message)

        if not isinstance(request.get("model"), str) or not request["model"]:
            raise bad("model: Field required")
        if not isinstance(request.get("max_tokens"), int) or request["max_tokens"] < 1:
            raise bad("max_tokens: Field required")
        for name in ("temperature", "top_p", "top_k"):
            if name in request:
                raise bad(f"`{name}` is not supported for this model.")
        thinking = request.get("thinking")
        if thinking is not None:
            if not isinstance(thinking, dict) or thinking.get("type") != "adaptive":
                raise bad(
                    'thinking.type: this model supports only "adaptive" thinking; '
                    "omit the field or send adaptive."
                )
            if thinking.get("display") not in (None, "omitted", "summarized"):
                raise bad("thinking.display: Input should be 'summarized' or 'omitted'")
            if "budget_tokens" in thinking:
                raise bad("thinking.budget_tokens: Extra inputs are not permitted")
        choice = request.get("tool_choice")
        if choice is not None and choice.get("type") not in ("auto", "none"):
            raise bad('tool_choice: type "tool" and "any" are not supported for this model.')
        effort = (request.get("output_config") or {}).get("effort")
        if effort is not None and effort not in EFFORT_LEVELS:
            raise bad(f"output_config.effort: Input should be one of {EFFORT_LEVELS}")
        form = (request.get("output_config") or {}).get("format")
        if form is not None and (
            form.get("type") != "json_schema" or not isinstance(form.get("schema"), dict)
        ):
            raise bad("output_config.format: a json_schema with a schema is required")
        if request.get("speed") not in (None, "standard", "fast"):
            raise bad("speed: Input should be 'standard' or 'fast'")
        for index, tool in enumerate(request.get("tools") or []):
            if not tool.get("name") or not isinstance(tool.get("input_schema"), dict):
                raise bad(f"tools.{index}: name and input_schema are required")
        messages = request.get("messages")
        if not isinstance(messages, list) or not messages:
            raise bad("messages: at least one message is required")
        # Per-message effort (beta): an empty system message that carries only an
        # effort level. It is checked here and then left out of the turn checks.
        beta = EFFORT_CHANGE_BETA in (request.get("_betas") or "")
        for index, message in enumerate(messages):
            if message.get("role") != "system":
                continue
            if not beta or "output_config" not in message:
                raise bad(
                    f"messages.{index}.output_config: Extra inputs are not permitted"
                    if "output_config" in message
                    else f"messages.{index}.role: Input should be 'user' or 'assistant'"
                )
            if _blocks(message.get("content")):
                raise bad(f"messages.{index}: an effort change carries no content")
            if (message["output_config"] or {}).get("effort") not in EFFORT_LEVELS:
                raise bad(f"messages.{index}.output_config.effort: not an effort level")
            if index == 0:
                raise bad("messages.0: the first message must use the user role")
        messages = [message for message in messages if message.get("role") != "system"]
        if messages[0].get("role") != "user":
            raise bad("messages.0: the first message must use the user role")
        if messages[-1].get("role") != "user":
            raise bad(
                "This model does not support assistant message prefill. "
                "The conversation must end with a user message."
            )
        owed: list[str] = []
        for index, message in enumerate(messages):
            role = message.get("role")
            if role not in ("user", "assistant"):
                raise bad(f"messages.{index}.role: Input should be 'user' or 'assistant'")
            if index and role == messages[index - 1].get("role"):
                # The API joins such turns itself. The agent's client is
                # expected to have done it, so a pair here is its mistake.
                raise bad(f"messages.{index}: two consecutive {role} turns")
            blocks = _blocks(message.get("content"))
            if not blocks:
                raise bad(f"messages.{index}: content must not be empty")
            for position, block in enumerate(blocks):
                kind = block.get("type")
                where = f"messages.{index}.content.{position}"
                if kind == "text" and not str(block.get("text") or "").strip():
                    raise bad(f"{where}: text content blocks must contain non-whitespace text")
                if kind == "image":
                    source = block.get("source") or {}
                    if source.get("type") != "base64" or not source.get("data"):
                        raise bad(f"{where}.source: a base64 image source is required")
                    if source.get("media_type") not in (
                        "image/jpeg", "image/png", "image/gif", "image/webp",
                    ):
                        raise bad(f"{where}.source.media_type: unsupported image type")
                if role == "user" and kind in ("thinking", "tool_use"):
                    raise bad(f"{where}: `{kind}` blocks belong to the assistant")
                if role == "assistant" and kind in ("tool_result", "image"):
                    raise bad(f"{where}: `{kind}` blocks belong to the user")
            if role == "user":
                answered = [b.get("tool_use_id") for b in blocks if b.get("type") == "tool_result"]
                leading = [b.get("type") for b in blocks[: len(answered)]]
                if any(kind != "tool_result" for kind in leading):
                    raise bad(
                        f"messages.{index}: `tool_result` blocks must come first in "
                        "the user turn that answers a tool call"
                    )
                if sorted(map(str, answered)) != sorted(owed):
                    missing = sorted(set(owed) - set(map(str, answered)))
                    extra = sorted(set(map(str, answered)) - set(owed))
                    if missing:
                        raise bad(
                            f"messages.{index - 1}: `tool_use` ids were found without "
                            f"`tool_result` blocks immediately after: {', '.join(missing)}"
                        )
                    raise bad(
                        f"messages.{index}: unexpected `tool_use_id` found in "
                        f"`tool_result` blocks: {', '.join(extra)}"
                    )
                owed = []
            else:
                owed = [str(b.get("id")) for b in blocks if b.get("type") == "tool_use"]
        images = sum(
            1
            for message in messages
            for block in _blocks(message.get("content"))
            if block.get("type") == "image"
        )
        if images > 600:
            raise bad(f"messages: too many images ({images}); the limit is 600")

    def _check_thinking(self, request: dict[str, Any]) -> str | None:
        """Reject a thinking block whose conversation changed; return the last one."""
        previous: str | None = None
        for index, message in enumerate(request["messages"]):
            if message.get("role") != "assistant":
                continue
            for position, block in enumerate(_blocks(message.get("content"))):
                if block.get("type") != "thinking":
                    continue
                where = f"messages.{index}.content.{position}"
                issued = self._signatures.get(str(block.get("signature")))
                if issued is None:
                    raise ApiError(
                        400,
                        "invalid_request_error",
                        f"{where}: Invalid `signature` in `thinking` block.",
                    )
                bound = issued["prefix"] == _prefix_hash(request, index, position)
                chained = previous is None or issued["previous"] == previous
                if not (bound and chained):
                    raise ApiError(
                        400,
                        "invalid_request_error",
                        f"{where}: Invalid `signature` in `thinking` block. The block is "
                        "bound to a different conversation. Remove the block, or set "
                        "`thinking.block_binding.prefix_mismatch_behavior` to "
                        '"drop_block". That setting requires the '
                        "`thinking-binding-controls-2026-08-01` value in the "
                        "`anthropic-beta` header.",
                    )
                previous = str(block.get("signature"))
        return previous

    # ------------------------------------------------------------------ #
    # Prompt cache books
    # ------------------------------------------------------------------ #

    def _usage(self, request: dict[str, Any], output_tokens: int) -> dict[str, Any]:
        """Input tokens split the way the cache would split them.

        Follows the documented rules: the prompt is tools, then system, then
        messages; an entry is written at each marked block; a marker reads the
        nearest earlier entry at most 20 positions back, where a run of tool
        calls or of tool results is one position; under 512 tokens nothing is
        cached.
        """
        flat: list[tuple[dict[str, Any], str, str | None]] = []
        for tool in request.get("tools") or []:
            flat.append((tool, "tool", (tool.get("cache_control") or {}).get("ttl", "5m")
                         if tool.get("cache_control") else None))
        for block in _system_blocks(request.get("system")):
            flat.append((block, "system", (block.get("cache_control") or {}).get("ttl", "5m")
                         if block.get("cache_control") else None))
        for message in request["messages"]:
            for block in _blocks(message.get("content")):
                flat.append((block, str(message.get("role")),
                             (block.get("cache_control") or {}).get("ttl", "5m")
                             if block.get("cache_control") else None))
        top = request.get("cache_control")
        if top and flat:
            # The automatic marker goes on the last block that can carry one.
            target = len(flat) - 1
            while target > 0 and flat[target][0].get("type") == "thinking":
                target -= 1
            block, role, ttl = flat[target]
            flat[target] = (block, role, ttl or top.get("ttl", "5m"))
        hashes: list[str] = []
        totals: list[int] = []
        positions: list[int] = []
        running, total, position, last_kind = "", 0, -1, None
        for block, role, _ttl in flat:
            running = _digest(running, role, _canonical(block))
            total += _block_tokens(block)
            kind = block.get("type")
            if not (kind in ("tool_use", "tool_result") and kind == last_kind):
                position += 1
            last_kind = kind
            hashes.append(running)
            totals.append(total)
            positions.append(position)
        now = time.monotonic()
        marks = [index for index, (_b, _r, ttl) in enumerate(flat) if ttl]
        marks = [index for index in marks if totals[index] >= MIN_CACHEABLE_TOKENS]
        read_at = -1
        for mark in marks:
            for index in range(mark, -1, -1):
                if positions[mark] - positions[index] > LOOKBACK_POSITIONS:
                    break
                if self._cache.get(hashes[index], 0.0) > now:
                    read_at = max(read_at, index)
                    break
        last_mark = marks[-1] if marks else -1
        read = totals[read_at] if read_at >= 0 else 0
        written = (totals[last_mark] - read) if last_mark > read_at else 0
        uncached = total - (totals[last_mark] if last_mark >= 0 else 0)
        if last_mark < read_at:
            uncached = total - read
        for mark in marks:
            self._cache[hashes[mark]] = now + CACHE_TTL_S.get(str(flat[mark][2]), 300.0)
        if read_at >= 0:
            self._cache[hashes[read_at]] = max(self._cache[hashes[read_at]], now + 300.0)
        return {
            "input_tokens": uncached,
            "cache_creation_input_tokens": written,
            "cache_read_input_tokens": read,
            "output_tokens": output_tokens,
            "service_tier": "standard",
            "speed": request.get("speed") or "standard",
        }

    # ------------------------------------------------------------------ #
    # The scripted model
    # ------------------------------------------------------------------ #

    def _reply(self, request: dict[str, Any]) -> tuple[list[dict[str, Any]], str, dict | None]:
        messages = request["messages"]
        tools = {str(tool.get("name")) for tool in request.get("tools") or []}
        schemas = {
            str(tool.get("name")): (tool.get("input_schema") or {}).get("properties") or {}
            for tool in request.get("tools") or []
        }
        moved = sum(
            1
            for message in messages
            if message.get("role") == "assistant"
            and any(block.get("type") == "tool_use" for block in _blocks(message.get("content")))
        )
        # The newest state report. It is not always in the last turn: after a
        # reply without a tool call the last turn is only a reminder.
        observed = ""
        for message in reversed(messages):
            if message.get("role") != "user":
                continue
            text = "\n".join(
                str(block.get("text") or "")
                for block in _blocks(message.get("content"))
                if block.get("type") == "text"
            )
            if "_z=" in text or "Joint state:" in text:
                observed = text
                break
        form = (request.get("output_config") or {}).get("format")
        if form and "objects" in form["schema"].get("properties", {}):
            # The small call that points at the objects (locate_first.py): two rims, always there.
            rims = [("left_bowl", 260, 263, 29), ("right_bowl", 394, 250, 29)]
            text = json.dumps({"objects": [
                {"name": name, "middle": {"u": u, "v": v},
                 "leftmost": {"u": u - r, "v": v}, "rightmost": {"u": u + r, "v": v}}
                for name, u, v, r in rims]})
            return [{"type": "text", "text": text}], "end_turn", None
        opening, self._opened = not self._opened, True
        if self.script == "refuse":
            return [], "refusal", {
                "type": "refusal",
                "category": "general_harms",
                "explanation": "Scripted refusal from the offline stand-in.",
            }
        if self.script == "truncate" and opening:
            return [], "max_tokens", None
        if self.script == "text-first" and opening:
            text = "I will start with one small move."
            return [{"type": "text", "text": text}], "end_turn", None
        # One small, safe motion per turn, measured from the state the request
        # reports: 2 cm for a hand, or 0.01 rad on the first joint. Three moves
        # up, then three down, and so on, so that a long script stays in reach.
        # The last match counts: the newest report is at the end of its turn.
        name, step = "move_eef", 0.02
        found = (_HAND_HEIGHT.findall(observed) or [None])[-1]
        if name not in tools:
            name, step = "move_joints", 0.01
            found = (_JOINT_ANGLE.findall(observed) or [None])[-1]
        if (moved // 3) % 2:
            step = -step
        if self.script == "bad-move" and opening and name in tools:
            # The agent answers this with a tool result that says what is
            # wrong, and asks again without a new observation.
            arguments = {
                "targets": {"no_such_dimension": 0.0},
                "note": "Scripted stand-in, no model: a move the agent refuses.",
            }
        elif self.script == "free" and "translate" in tools and moved < 2:
            # One of each free-space tool: an offset and nothing else.
            name = "translate" if moved == 0 else "rotate"
            arguments = (
                {"arm": "right", "dz": 0.02} if moved == 0 else {"arm": "right", "dyaw_deg": 10}
            )
        elif self.script == "skills" and "grasp" in tools and moved < 2 and observed:
            # A grasp 4 cm below the hand, in the air: the jaws close on nothing,
            # so the agent has to skip the lift and say so. Then a place.
            hand = {axis: float(value) for _, axis, value in _HAND_STATE.findall(observed)[-3:]}
            name = "grasp" if moved == 0 else "place"
            arguments = {
                "arm": "right",
                "x": round(hand["x"], 4),
                "y": round(hand["y"], 4),
                "z": round(hand["z"] - 0.04, 4),
                "approach_m": 0.02,
            }
        elif self.script == "look" and "proceed" in tools and "Look: these pictures" in observed:
            name, arguments = "proceed", {}
        elif (
            self.script == "look"
            and "repeat" in tools
            and moved >= 1
            and not any(
                block.get("name") == "repeat"
                for message in messages
                if message.get("role") == "assistant"
                for block in _blocks(message.get("content"))
            )
        ):
            # The right arm's moves, replayed by the left arm about its own position.
            hands = {
                arm: [float(v) for a, _, v in re.findall(
                    r"^(left|right)_(x|y|z)=(-?\d+(?:\.\d+)?)$", observed, re.MULTILINE
                ) if a == arm][-3:]
                for arm in ("left", "right")
            }
            name = "repeat"
            arguments = {
                "moves": [1, 2, 3, 4],
                "anchors": [{"from": hands["right"], "to": hands["left"]}],
                "mirror": True,
                "look_after": 2,
                "commit_from": 4,
                "note": "Scripted stand-in, no model: a mirrored replay.",
            }
        elif self.script == "look" and "look_after" in schemas.get("move_eef", {}) and moved == 0 and found is not None:
            value = float(found[1])
            arguments = {
                "waypoints": [{found[0]: round(value + 0.02 * k, 4)} for k in (1, 2, 1, 0)],
                "look_after": 2,
                "commit_from": 4,
                "note": "Scripted stand-in, no model: a sequence with a look and a commit mark.",
            }
        elif name in tools and found is not None and moved < self.moves:
            properties = schemas.get(name, {})
            value = float(found[1])
            if "waypoints" in properties:
                # Two waypoints in one call: the second is played without a request.
                arguments = {
                    "waypoints": [
                        {found[0]: round(value + step, 4)},
                        {found[0]: round(value + 2 * step, 4)},
                    ]
                }
            else:
                arguments = {"targets": {found[0]: round(value + step, 4)}}
            if "note" in properties or not properties:
                arguments["note"] = "Scripted stand-in, no model: one small move."
            if "next_step" in properties:
                arguments["next_step"] = "routine" if moved % 2 == 0 else "careful"
            if "expect" in properties:
                arguments["expect"] = "Scripted stand-in: the hand ends where it was sent."
        else:
            arguments = {
                "reason": "Scripted stand-in, no model: the script has ended.",
                "hindsight": "None. No model was asked.",
            }
            name = "give_up"
        if name not in tools:
            return [{"type": "text", "text": "The stand-in has no tool to call."}], "end_turn", None
        block = {
            "type": "tool_use",
            "id": f"toolu_fake_{uuid.uuid4().hex[:20]}",
            "name": name,
            "input": arguments,
        }
        return [block], "tool_use", None

    def answer(self, request: dict[str, Any], api_key: str | None, size: int) -> dict[str, Any]:
        """Check one request and build the message that answers it."""
        record: dict[str, Any] = {
            "n": len(self.records) + 1,
            "bytes": size,
            "status": 200,
            "error": None,
        }
        with self._lock:
            self.records.append(record)
            try:
                if not api_key:
                    raise ApiError(401, "authentication_error", "no API key in the request")
                if self.reject_key is not None and api_key == self.reject_key:
                    raise ApiError(401, "authentication_error", "invalid x-api-key")
                self._validate(request)
                messages = request["messages"]
                rendered = [_canonical(message) for message in messages]
                record.update(
                    messages=len(messages),
                    blocks=sum(len(_blocks(m.get("content"))) for m in messages),
                    images=sum(
                        1
                        for m in messages
                        for b in _blocks(m.get("content"))
                        if b.get("type") == "image"
                    ),
                    turn=sum(1 for m in messages if m.get("role") == "assistant"),
                    effort=(request.get("output_config") or {}).get("effort"),
                    max_tokens=request.get("max_tokens"),
                )
                # Append-only on the wire: the request before this one must
                # reappear unchanged at the start, unless a new conversation
                # began (another first turn, or fewer turns than before). Only
                # the last turn of it may have grown.
                if (
                    self._previous is not None
                    and rendered[0][:2000] == self._previous[0][:2000]
                    and len(rendered) >= len(self._previous)
                ):
                    head = self._previous[:-1]
                    record["earlier_turns_unchanged"] = rendered[: len(head)] == head
                else:
                    record["earlier_turns_unchanged"] = None
                if not (request.get("output_config") or {}).get("format"):
                    # The locating call is a conversation of its own, beside the planner's.
                    self._previous = rendered
                last_thinking = self._check_thinking(request)
                if self.script in ("overloaded", "stream-error") and not self._failed_once:
                    self._failed_once = True
                    if self.script == "overloaded":
                        raise ApiError(529, "overloaded_error", "Overloaded")
                    record["stream_error"] = True
                    return {"stream_error": True}
                content, stop_reason, stop_details = self._reply(request)
                signature = f"fakesig{uuid.uuid4().hex}{uuid.uuid4().hex}"
                self._signatures[signature] = {
                    "prefix": _prefix_hash(request, len(messages), 0),
                    "previous": last_thinking,
                }
                display = (request.get("thinking") or {}).get("display") or "omitted"
                thought = (
                    "Scripted stand-in: no reasoning was done."
                    if display == "summarized"
                    else ""
                )
                if stop_reason != "refusal":
                    content = [
                        {"type": "thinking", "thinking": thought, "signature": signature},
                        *content,
                    ]
                usage = self._usage(request, output_tokens=40 + 12 * len(content))
                record.update(stop_reason=stop_reason, usage=usage)
                return {
                    "id": f"msg_fake_{uuid.uuid4().hex[:20]}",
                    "type": "message",
                    "role": "assistant",
                    "model": request["model"],
                    "content": content,
                    "stop_reason": stop_reason,
                    "stop_sequence": None,
                    "stop_details": stop_details,
                    "usage": usage,
                }
            except ApiError as error:
                record.update(status=error.status, error=f"{error.kind}: {error.message}")
                raise
            finally:
                if self.log_path:
                    with open(self.log_path, "a", encoding="utf-8") as handle:
                        handle.write(json.dumps(record) + "\n")


def stream_events(message: dict[str, Any], think_s: float = 0.0):
    """One message as the server-sent events the API would stream."""
    start = dict(message, content=[], stop_reason=None, stop_details=None)
    start["usage"] = dict(message["usage"], output_tokens=1)
    yield "message_start", {"type": "message_start", "message": start}
    yield "ping", {"type": "ping"}
    for index, block in enumerate(message["content"]):
        kind = block["type"]
        if kind == "thinking":
            opening = {"type": "thinking", "thinking": "", "signature": ""}
            yield "content_block_start", {
                "type": "content_block_start", "index": index, "content_block": opening,
            }
            if think_s > 0:
                time.sleep(think_s)
            if block["thinking"]:
                yield "content_block_delta", {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {"type": "thinking_delta", "thinking": block["thinking"]},
                }
            yield "content_block_delta", {
                "type": "content_block_delta",
                "index": index,
                "delta": {"type": "signature_delta", "signature": block["signature"]},
            }
        elif kind == "text":
            yield "content_block_start", {
                "type": "content_block_start",
                "index": index,
                "content_block": {"type": "text", "text": ""},
            }
            yield "content_block_delta", {
                "type": "content_block_delta",
                "index": index,
                "delta": {"type": "text_delta", "text": block["text"]},
            }
        else:
            yield "content_block_start", {
                "type": "content_block_start",
                "index": index,
                "content_block": dict(block, input={}),
            }
            encoded = json.dumps(block["input"])
            half = len(encoded) // 2
            for piece in (encoded[:half], encoded[half:]):
                yield "content_block_delta", {
                    "type": "content_block_delta",
                    "index": index,
                    "delta": {"type": "input_json_delta", "partial_json": piece},
                }
        yield "content_block_stop", {"type": "content_block_stop", "index": index}
    delta = {"stop_reason": message["stop_reason"], "stop_sequence": None}
    if message.get("stop_details"):
        delta["stop_details"] = message["stop_details"]
    yield "message_delta", {
        "type": "message_delta",
        "delta": delta,
        "usage": {"output_tokens": message["usage"]["output_tokens"]},
    }
    yield "message_stop", {"type": "message_stop"}


def _handler(fake: FakeClaude) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: Any) -> None:
            return

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.send_header("request-id", f"req_fake_{uuid.uuid4().hex[:16]}")
            self.end_headers()
            self.wfile.write(body)

        def _event(self, name: str, payload: dict[str, Any]) -> None:
            data = f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode("utf-8")
            self.wfile.write(f"{len(data):x}\r\n".encode("ascii") + data + b"\r\n")
            self.wfile.flush()

        def _key(self) -> str | None:
            # The SDK from 2.0 on sends the key as a bearer token; older ones
            # and plain HTTP clients use the x-api-key header.
            key = self.headers.get("x-api-key")
            bearer = self.headers.get("authorization") or ""
            if not key and bearer.lower().startswith("bearer "):
                key = bearer[7:].strip()
            return key or None

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            if not self.path.split("?", 1)[0].rstrip("/").endswith("/v1/messages"):
                self._send_json(404, {"type": "error", "error": {
                    "type": "not_found_error", "message": f"no such endpoint: {self.path}"}})
                return
            try:
                request = json.loads(raw)
                request["_betas"] = self.headers.get("anthropic-beta") or ""
                message = fake.answer(request, self._key(), len(raw))
            except ApiError as error:
                self._send_json(error.status, {"type": "error", "error": {
                    "type": error.kind, "message": error.message}})
                return
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                self._send_json(400, {"type": "error", "error": {
                    "type": "invalid_request_error", "message": f"unreadable request: {error}"}})
                return
            if not request.get("stream"):
                self._send_json(200, message)
                return
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.send_header("cache-control", "no-cache")
            self.send_header("transfer-encoding", "chunked")
            self.send_header("request-id", f"req_fake_{uuid.uuid4().hex[:16]}")
            self.end_headers()
            if message.get("stream_error"):
                self._event("error", {"type": "error", "error": {
                    "type": "overloaded_error", "message": "Overloaded"}})
            else:
                events = list(stream_events(message, fake.think_s))
                if fake.script == "cut-short" and not fake._failed_once:
                    fake._failed_once = True
                    events = events[:3]
                for name, payload in events:
                    self._event(name, payload)
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

    return Handler


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        # A client that hangs up, as the SDK does after an error, is not news.
        import sys

        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def serve(fake: FakeClaude, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """Start serving in a background thread; ``server.server_address`` has the port."""
    server = _Server((host, port), _handler(fake))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--script", choices=SCRIPTS, default="lift",
                        help="what the stand-in answers (default: a few small lifts, then give_up)")
    parser.add_argument("--moves", type=int, default=3, help="moves before it gives up")
    parser.add_argument("--think-s", type=float, default=0.0,
                        help="seconds to wait inside each answer, as a model that thinks would")
    parser.add_argument("--log", default=None, help="append one JSON line per request here")
    parser.add_argument("--reject-key", default=None,
                        help="answer this key with HTTP 401, to rehearse a wrong key")
    args = parser.parse_args()
    fake = FakeClaude(script=args.script, moves=args.moves, think_s=args.think_s,
                      log_path=args.log, reject_key=args.reject_key)
    server = serve(fake, args.host, args.port)
    host, port = server.server_address[:2]
    print(f"stand-in for the Claude Messages API on http://{host}:{port} "
          f"(script {args.script}); no model is called", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
