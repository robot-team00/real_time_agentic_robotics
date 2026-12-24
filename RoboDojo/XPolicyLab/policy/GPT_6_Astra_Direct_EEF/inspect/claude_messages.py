"""Claude Messages API surface for the inspect agent.

The agent keeps one conversation in chat-completions form and expects a
chat-shaped answer from its client. This module is the Claude side of that
contract, as ``XPolicyLab.utils.openai_responses`` is the Responses side: it
renders the conversation as a Messages request, makes the call through the
Anthropic SDK and renders the answer back in the ``choices[0].message`` shape.

What it does differently from the two OpenAI surfaces is what Claude Fable 5.2
enforces, not a matter of taste:

* A thinking block is valid only in the conversation that produced it. Every
  assistant turn has to go back exactly as it came, and nothing sent earlier
  may change. The agent's own message list keeps text and tool calls only, so
  the turns as returned live in ``AssistantTurnStore`` and are put back in
  when the conversation is rendered.
* Sampling settings, a switch for thinking and a forced tool choice are all
  rejected, so none is sent. How hard the model thinks is ``effort``.
* ``max_tokens`` is required and covers thinking and the answer together.

It imports nothing from the agent, so it can be exercised without the
simulator, and it raises ``ValueError`` for a setting or a conversation it
cannot render; the agent turns that into its own failure type.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_KEY_ENV = "ANTHROPIC_API_KEY"
#: Longest wait for the next byte of an answer, not a limit on the whole call.
#: The answer is streamed and the API keeps the stream alive while the model
#: thinks, so silence this long means a dead connection. Cutting off a call
#: that is still thinking would pay for the thinking and then throw it away.
DEFAULT_TIMEOUT_S = 300.0
#: Thinking and the tool call share this budget. Small values end a reply in
#: the middle of thinking, which the agent can only answer with another call.
DEFAULT_MAX_OUTPUT_TOKENS = 32000
DEFAULT_CACHE_TTL = "5m"
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")

_MAX_OUTPUT_TOKENS_LIMIT = 128000
_CACHE_TTLS = ("5m", "1h")
_THINKING_DISPLAYS = ("omitted", "summarized")
_SPEEDS = ("standard", "fast")
_OFF_VALUES = {"0", "off", "none", "false", "no"}
_IMAGE_MEDIA_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
_FINISH_REASONS = {
    "tool_use": "tool_calls",
    "end_turn": "stop",
    "stop_sequence": "stop",
    "pause_turn": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "refusal": "refusal",
}


@dataclass(frozen=True)
class RequestSettings:
    """What a run sends besides the conversation.

    Each of these changes how long a call takes or what it costs, so together
    with the model they are the definition of a run and go into its trace.
    """

    effort: str
    max_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    #: ``None`` sends no cache markers at all.
    cache_ttl: str | None = DEFAULT_CACHE_TTL
    #: ``None`` leaves the API's default, which returns thinking blocks empty.
    thinking_display: str | None = None
    #: ``None`` leaves the API's default, standard speed.
    speed: str | None = None

    def as_record(self) -> dict[str, Any]:
        return {
            "effort": self.effort,
            "max_output_tokens": self.max_tokens,
            "prompt_cache": self.cache_ttl or "off",
            "thinking_display": self.thinking_display or "omitted",
            "speed": self.speed or "standard",
            "parallel_tool_use": False,
        }


def _choice(
    env: Mapping[str, str], key: str, allowed: Sequence[str], default: str | None
) -> str | None:
    raw = str(env.get(key, "")).strip().lower()
    if not raw:
        return default
    if raw not in allowed:
        raise ValueError(f"{key}={raw!r} is not one of: {', '.join(allowed)}")
    return raw


def settings_from_env(env: Mapping[str, str], *, effort: str) -> RequestSettings:
    """Resolve the request settings from ``L4_INSPECT_*`` keys.

    ``effort`` is the agent's own ``L4_INSPECT_REASONING_EFFORT``, already
    defaulted, so that one key means the same thing on every surface.
    """
    level = effort.strip().lower()
    if level not in EFFORT_LEVELS:
        raise ValueError(
            f"L4_INSPECT_REASONING_EFFORT={effort!r} is not an effort level of the "
            f"Messages API; expected one of: {', '.join(EFFORT_LEVELS)}"
        )
    raw_tokens = str(env.get("L4_INSPECT_MAX_OUTPUT_TOKENS", "")).strip()
    try:
        max_tokens = int(raw_tokens) if raw_tokens else DEFAULT_MAX_OUTPUT_TOKENS
    except ValueError:
        raise ValueError(
            f"L4_INSPECT_MAX_OUTPUT_TOKENS={raw_tokens!r} is not an integer"
        ) from None
    if not 1 <= max_tokens <= _MAX_OUTPUT_TOKENS_LIMIT:
        raise ValueError(
            f"L4_INSPECT_MAX_OUTPUT_TOKENS={max_tokens} is outside "
            f"[1, {_MAX_OUTPUT_TOKENS_LIMIT}]"
        )
    cache = _choice(
        env,
        "L4_INSPECT_PROMPT_CACHE",
        (*_CACHE_TTLS, *sorted(_OFF_VALUES)),
        DEFAULT_CACHE_TTL,
    )
    display = _choice(env, "L4_INSPECT_THINKING_DISPLAY", _THINKING_DISPLAYS, None)
    speed = _choice(env, "L4_INSPECT_SPEED", _SPEEDS, None)
    return RequestSettings(
        effort=level,
        max_tokens=max_tokens,
        cache_ttl=None if cache in _OFF_VALUES else cache,
        thinking_display=display,
        speed=speed,
    )


class AssistantTurnStore:
    """Hold assistant turns as the API returned them, outside the chat list.

    A chat-shaped assistant message has room for text and tool calls and none
    for a thinking block, and the API accepts a thinking block only unchanged.
    So each turn is kept here whole and found again when the conversation is
    rendered: by the id of its tool call, which is unique, or, for a reply
    without one, by where the agent appended it together with its text.
    """

    def __init__(self) -> None:
        self._by_call: dict[str, list[dict[str, Any]]] = {}
        self._by_position: dict[int, tuple[str, list[dict[str, Any]]]] = {}

    def record(
        self,
        blocks: Sequence[Mapping[str, Any]],
        *,
        tool_call_id: str | None,
        text: str,
        position: int | None,
    ) -> None:
        kept = [dict(block) for block in blocks]
        if tool_call_id:
            self._by_call[str(tool_call_id)] = kept
        elif position is not None:
            self._by_position[int(position)] = (text, kept)

    def for_tool_call(self, tool_call_id: Any) -> list[dict[str, Any]] | None:
        return self._by_call.get(str(tool_call_id))

    def for_reply(self, position: int, text: str) -> list[dict[str, Any]] | None:
        held = self._by_position.get(position)
        if held is None or held[0] != text:
            return None
        return held[1]

    def clear(self) -> None:
        self._by_call.clear()
        self._by_position.clear()


def chat_tools_to_claude_tools(
    tools: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Render chat-completions function tools as Messages tools."""
    rendered: list[dict[str, Any]] = []
    for tool in tools:
        function = tool.get("function")
        if tool.get("type") != "function" or not isinstance(function, Mapping):
            raise ValueError("only function tools can be rendered for the Messages API")
        rendered.append(
            {
                "name": str(function["name"]),
                "description": str(function.get("description") or ""),
                "input_schema": dict(
                    function.get("parameters") or {"type": "object", "properties": {}}
                ),
            }
        )
    return rendered


def _image_block(url: str) -> dict[str, Any]:
    header, separator, data = url.partition(",")
    media_type = header[len("data:") :].split(";", 1)[0]
    if (
        not header.startswith("data:")
        or not separator
        or not data
        or ";base64" not in header
        or media_type not in _IMAGE_MEDIA_TYPES
    ):
        # A link is refused rather than passed on: the API binds the bytes it
        # fetched, so a link that later serves other bytes edits the turn.
        raise ValueError("camera images must be base64 data URIs of an image type")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": media_type, "data": data},
    }


#: Lets a system message inside ``messages`` change the effort for later turns.
EFFORT_CHANGE_BETA = "mid-conversation-output-config-2026-07-01"


def _user_blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content.strip() else []
    blocks: list[dict[str, Any]] = []
    for part in content or []:
        kind = part.get("type")
        if kind == "text":
            text = str(part.get("text") or "")
            # The API rejects a text block with nothing in it.
            if text.strip():
                blocks.append({"type": "text", "text": text})
        elif kind == "image_url":
            blocks.append(_image_block(str((part.get("image_url") or {}).get("url") or "")))
        else:
            raise ValueError(f"cannot render a {kind!r} content part for the Messages API")
    return blocks


def _rebuilt_assistant_blocks(message: Mapping[str, Any]) -> list[dict[str, Any]]:
    """An assistant turn nothing is held for, from its text and tool calls.

    That is a replayed earlier attempt, or a live turn that could not be kept
    whole. It carries no thinking, which the API accepts as long as the turn
    is sent the same way every time.
    """
    blocks: list[dict[str, Any]] = []
    text = message.get("content")
    if isinstance(text, str) and text.strip():
        blocks.append({"type": "text", "text": text})
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except (TypeError, ValueError):
            arguments = None
        blocks.append(
            {
                "type": "tool_use",
                "id": str(call.get("id")),
                "name": str(function.get("name")),
                "input": arguments if isinstance(arguments, dict) else {},
            }
        )
    return blocks


def chat_messages_to_claude(
    messages: Sequence[Mapping[str, Any]],
    *,
    turns: AssistantTurnStore | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Render a chat conversation as ``(system, messages)`` for the Messages API.

    The rendering is a pure function of the conversation and the store, and it
    never changes what an earlier, shorter conversation rendered to. Those two
    properties are what keep the history append-only on the wire.
    """
    system_parts: list[str] = []
    rendered: list[dict[str, Any]] = []

    def append(role: str, blocks: list[dict[str, Any]]) -> None:
        if not blocks:
            return
        # The API wants the roles to alternate. The agent's list does not: a
        # tool result is followed by the next observation, both from the user.
        if rendered and rendered[-1]["role"] == role:
            rendered[-1]["content"].extend(blocks)
        else:
            rendered.append({"role": role, "content": list(blocks)})

    for position, message in enumerate(messages):
        role = message.get("role")
        if role == "system" and message.get("effort"):
            # A per-message effort change (beta): an empty system message that
            # stays where it was first sent, so the cached prefix still matches.
            if not rendered:
                raise ValueError("an effort change needs a turn before it")
            rendered.append(
                {
                    "role": "system",
                    "content": [],
                    "output_config": {"effort": str(message["effort"])},
                }
            )
        elif role == "system":
            if rendered:
                raise ValueError(
                    "a system message after the first turn cannot be rendered "
                    "for the Messages API"
                )
            system_parts.append(str(message.get("content") or ""))
        elif role == "user":
            append("user", _user_blocks(message.get("content")))
        elif role == "tool":
            append(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": str(message.get("tool_call_id")),
                        "content": str(message.get("content") or ""),
                    }
                ],
            )
        elif role == "assistant":
            held = None
            if turns is not None:
                calls = message.get("tool_calls") or []
                text = message.get("content")
                held = (
                    turns.for_tool_call(calls[0].get("id"))
                    if calls
                    else turns.for_reply(position, text if isinstance(text, str) else "")
                )
            append("assistant", held if held is not None else _rebuilt_assistant_blocks(message))
        else:
            raise ValueError(f"cannot render a {role!r} message for the Messages API")
    for entry in rendered:
        if entry["role"] != "user":
            continue
        # Tool results have to lead the user turn that answers a tool call.
        results = [block for block in entry["content"] if block["type"] == "tool_result"]
        if results:
            others = [block for block in entry["content"] if block["type"] != "tool_result"]
            entry["content"] = results + others
    return "\n\n".join(part for part in system_parts if part.strip()), rendered


def build_request(
    *,
    model: str,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[Mapping[str, Any]],
    settings: RequestSettings,
    turns: AssistantTurnStore | None = None,
) -> dict[str, Any]:
    """The keyword arguments of one streamed Messages call."""
    system, rendered = chat_messages_to_claude(messages, turns=turns)
    cache: dict[str, Any] | None = None
    if settings.cache_ttl:
        cache = {"type": "ephemeral"}
        if settings.cache_ttl != DEFAULT_CACHE_TTL:
            cache["ttl"] = settings.cache_ttl
    request: dict[str, Any] = {
        "model": model,
        "max_tokens": settings.max_tokens,
        "messages": rendered,
        "output_config": {"effort": settings.effort},
    }
    thinking: dict[str, Any] = {"type": "adaptive"}
    if settings.thinking_display:
        thinking["display"] = settings.thinking_display
    request["thinking"] = thinking
    if system:
        block: dict[str, Any] = {"type": "text", "text": system}
        if cache:
            # A read point of its own for the part every episode of a task
            # shares, so a new episode starts from a warm cache.
            block["cache_control"] = dict(cache)
        request["system"] = [block]
    if tools:
        request["tools"] = chat_tools_to_claude_tools(tools)
        # The agent takes one tool call a turn and answers one. A forced call
        # is rejected by this model, so this is "at most one".
        request["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
    if cache:
        # Moves to the end of the conversation with every request, so each
        # call reads what the call before it wrote.
        request["cache_control"] = dict(cache)
    if settings.speed:
        request["speed"] = settings.speed
    if any(entry["role"] == "system" for entry in rendered):
        request["betas"] = [EFFORT_CHANGE_BETA]
    return request


def claude_message_to_chat_completion(
    message: Mapping[str, Any],
    *,
    turns: AssistantTurnStore | None = None,
    position: int | None = None,
) -> dict[str, Any]:
    """Render a Messages reply in the ``choices[0].message`` shape.

    ``position`` is where the agent will append this turn to its list, which
    is the length of the conversation the reply answers.
    """
    stop_reason = message.get("stop_reason")
    blocks = [dict(block) for block in message.get("content") or []]
    texts = [str(block.get("text") or "") for block in blocks if block.get("type") == "text"]
    text = "".join(texts)
    uses = [block for block in blocks if block.get("type") == "tool_use"]
    # Only a reply that stopped in order to call a tool carries a call that
    # may run: one cut off by the output limit holds a partial input.
    runnable = uses if stop_reason == "tool_use" else []
    chat_message: dict[str, Any] = {"role": "assistant", "content": text}
    if runnable:
        chat_message["tool_calls"] = [
            {
                "id": block.get("id"),
                "type": "function",
                "function": {
                    "name": block.get("name"),
                    "arguments": json.dumps(block.get("input") or {}),
                },
            }
            for block in runnable
        ]
    completion: dict[str, Any] = {
        "id": message.get("id"),
        "model": message.get("model"),
        "choices": [
            {
                "index": 0,
                "message": chat_message,
                "finish_reason": _FINISH_REASONS.get(str(stop_reason), "stop"),
            }
        ],
        "usage": dict(message.get("usage") or {}),
        "stop_reason": stop_reason,
    }
    summaries = [
        str(block["thinking"])
        for block in blocks
        if block.get("type") == "thinking" and block.get("thinking")
    ]
    if summaries:
        completion["thinking"] = summaries
    if stop_reason == "refusal":
        details = message.get("stop_details") or {}
        completion["refusal"] = {
            "category": details.get("category"),
            "explanation": details.get("explanation"),
        }
        return completion
    if turns is not None and all(part.strip() for part in texts):
        # Kept only when the agent will append exactly this turn: one tool call
        # it answers, or a reply it stores as text. Anything else is rebuilt
        # from the agent's own copy, the same way on every later request.
        if len(runnable) == 1 and len(uses) == 1:
            turns.record(blocks, tool_call_id=uses[0].get("id"), text=text, position=None)
        elif not uses and text:
            turns.record(blocks, tool_call_id=None, text=text, position=position)
    return completion


def make_client(*, api_key: str, base_url: str, timeout_s: float) -> Any:
    """One SDK client, which the agent keeps for the run.

    The SDK's connection pool is left as it comes. It drops a connection that
    has been idle for five seconds, so a call that follows a robot move opens
    a new one, and the time for that is inside the call's latency.
    """
    import anthropic

    return anthropic.Anthropic(
        api_key=api_key,
        base_url=base_url or DEFAULT_BASE_URL,
        # ``timeout_s`` is the longest wait for the next byte, not a limit on
        # the whole call. Connecting keeps the SDK's own five seconds.
        timeout=anthropic.Timeout(timeout_s, connect=min(timeout_s, 5.0)),
        # The agent's own loop retries, counts and rotates keys. A second,
        # silent layer of retries here would hide inside its latency figure.
        max_retries=0,
    )


def complete(
    client: Any,
    request: Mapping[str, Any],
    *,
    turns: AssistantTurnStore | None = None,
    position: int | None = None,
) -> dict[str, Any]:
    """Make one streamed call and return the chat-shaped completion.

    Streamed because a reply that thinks for long would otherwise sit on a
    silent connection, and because the stream says where the time went: the
    wait for the first event, then each content block's start and end.
    """
    started_unix_s = time.time()
    started = time.monotonic()
    first_event_s: float | None = None
    request_bytes: int | None = None
    timeline: dict[int, dict[str, Any]] = {}
    # A request with a beta feature goes through the SDK's beta namespace.
    streamer = client.beta.messages.stream if request.get("betas") else client.messages.stream
    with streamer(**request) as stream:
        try:
            request_bytes = int(stream.response.request.headers["content-length"])
        except (AttributeError, KeyError, TypeError, ValueError):
            request_bytes = None
        for event in stream:
            elapsed = time.monotonic() - started
            if first_event_s is None:
                first_event_s = elapsed
            if event.type == "content_block_start":
                timeline[event.index] = {
                    "type": event.content_block.type,
                    "start_s": elapsed,
                    "stop_s": None,
                }
            elif event.type == "content_block_stop" and event.index in timeline:
                timeline[event.index]["stop_s"] = elapsed
        try:
            message = stream.get_final_message()
        except AssertionError:
            raise ConnectionError("the stream ended before message_start") from None
        if message.stop_reason is None:
            # The body ended cleanly but early: a partial answer, not a reply.
            raise ConnectionError("the stream ended before message_stop")
        request_id = stream.request_id
    request_s = time.monotonic() - started
    completion = claude_message_to_chat_completion(
        message.to_dict(mode="json"), turns=turns, position=position
    )
    completion["request_id"] = request_id
    completion["timing"] = {
        # Clock time, so that the time between two calls (planning, the robot's
        # motion, the next observation) can be read from the transcript too.
        "started_unix_s": started_unix_s,
        "request_s": request_s,
        # Connecting, uploading the request and the wait for the model to start.
        "first_event_s": first_event_s,
        "request_bytes": request_bytes,
        "blocks": [timeline[index] for index in sorted(timeline)],
    }
    return completion


def error_message(error: Exception, secrets: Sequence[str] = ()) -> str:
    """The API's own sentence about a failed request, safe to log.

    The status and error type alone do not say which field was wrong, and
    every try at finding out costs a simulator start. Any key is cut out
    first, wherever it appears.
    """
    body = getattr(error, "body", None)
    detail = body.get("error") if isinstance(body, Mapping) else None
    text = detail.get("message") if isinstance(detail, Mapping) else None
    if not isinstance(text, str) or not text.strip():
        return ""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    return " ".join(text.split())[:600]


def sdk_version() -> str | None:
    """The installed SDK's version, for the trace; ``None`` if it is missing."""
    try:
        from importlib.metadata import version

        return version("anthropic")
    except Exception:
        return None
