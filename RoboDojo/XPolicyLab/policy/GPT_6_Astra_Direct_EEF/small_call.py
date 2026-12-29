"""One short call beside the planning conversation: the picture check, the locating call.

It is made again only for a failure that asking again can cure, after the same pauses as the
planning call. The caller goes on without an answer when there is none: a pause longer than
``MAX_PAUSE_S`` costs more than the planning model looking for itself.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import Any

from .inspect import claude_messages
from .inspect.policy import _claude_failure, _retry_delay_seconds

ATTEMPTS = 3
MAX_PAUSE_S = 5.0


def ask(
    client: Any, request: Mapping[str, Any], record: dict[str, Any], secrets: Sequence[str] = ()
) -> dict[str, Any] | None:
    """The reply, or ``None``. ``record`` gets ``attempts``, and ``error`` if there is none."""
    for attempt in range(ATTEMPTS):
        record["attempts"] = attempt + 1
        try:
            reply = claude_messages.complete(client, request)
        except Exception as error:  # noqa: BLE001 - the planning call reports a dead API
            said = claude_messages.error_message(error, secrets)
            record["error"] = said or type(error).__name__
            failure = _claude_failure(error, said)
        else:
            record.pop("error", None)
            return reply
        pause = _retry_delay_seconds(attempt, failure)
        if not failure.retryable or attempt + 1 == ATTEMPTS or pause > MAX_PAUSE_S:
            break
        time.sleep(pause)
    return None
