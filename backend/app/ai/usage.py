"""One ai_usage row for every live AI call, with the token counts the provider returns.

These rows show what an average round costs. The game sets current_round before it asks
the AI for anything, so each row knows which round it belongs to.
"""

from __future__ import annotations

from contextvars import ContextVar

from .. import store

# The round the current request is playing. Empty for calls made outside a round (tests, scripts).
current_round: ContextVar[str | None] = ContextVar("current_round", default=None)


def record(role: str, provider: str, model: str, resp) -> None:
    usage = getattr(resp, "usage", None)  # None if the provider didn't send token counts
    store.record_ai_usage(current_round.get(), role, provider, model,
                          getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None))
