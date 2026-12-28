"""Record every model request of an episode so that it can be asked again later.

The transcript leaves out the camera images and the signed thinking blocks, so a
call cannot be repeated from it. With ``L4_INSPECT_AUDIT_LOG=1`` this log keeps
both, next to the transcript, as ``audit_requests.jsonl``:

* ``{"kind": "head", "request": ...}``: model, settings, system message and
  tools. Written once, and again only if one of them changes.
* ``{"kind": "call", "keep": k, "tail": [...], ...}``: the messages of this
  request are the first ``k`` messages of the request before it, then ``tail``.
  A conversation only grows at its end, so an image is stored once.

A line is written after the call's latency has been taken, never inside it.
``load_requests`` puts the requests back together exactly as they were sent.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

FILE_NAME = "audit_requests.jsonl"


class RequestLog:
    """One episode's requests. A new episode starts a new file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._handle: Any = None
        self._head: dict[str, Any] | None = None
        self._messages: list[dict[str, Any]] = []

    def append(self, request: Mapping[str, Any], call: Mapping[str, Any]) -> None:
        if self._handle is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._handle = self.path.open("w", encoding="utf-8")
        head = {key: value for key, value in request.items() if key != "messages"}
        if head != self._head:
            self._write({"kind": "head", "request": head})
            self._head = head
        messages = list(request["messages"])
        keep = 0
        for old, new in zip(self._messages, messages):
            if old != new:
                break
            keep += 1
        self._write({"kind": "call", "keep": keep, "tail": messages[keep:], **call})
        self._handle.flush()
        self._messages = messages

    def _write(self, entry: Mapping[str, Any]) -> None:
        self._handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


def load_requests(path: Path) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Yield ``(request, call)`` for every call, in the order they were made."""
    head: dict[str, Any] | None = None
    messages: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            entry = json.loads(line)
            if entry.pop("kind") == "head":
                head = entry["request"]
                continue
            if head is None:
                raise ValueError(f"{path}: a call comes before the request head")
            messages = messages[: entry.pop("keep")] + entry.pop("tail")
            yield {**head, "messages": messages}, entry
