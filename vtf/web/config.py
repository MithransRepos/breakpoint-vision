"""Settings for the live demo, read from the environment when the app is first used.

The server holds no API key: every model call uses the key the visitor typed
into the page. A malformed value falls back to its default instead of crashing
every request.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


def _int(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    try:
        return min(high, max(low, int(env.get(name, default))))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    requests_per_visitor_hour: int = 3000             # every API request, per visitor
    asks_per_visitor_hour: int = 600                  # model calls, per visitor (each can run for seconds)
    untrusted_deadline_seconds: float = 20.0          # time allowed to a visitor-chosen endpoint
    reply_max_tokens: int = 16000                     # reply ceiling asked of providers that take one
    max_body_bytes: int = 16_384
    max_reply_chars: int = 8000                       # graded and returned; longer replies keep their end

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        return cls(
            requests_per_visitor_hour=_int(env, "REQUESTS_PER_HOUR", 3000, 1, 1_000_000),
            asks_per_visitor_hour=_int(env, "ASKS_PER_HOUR", 600, 1, 100_000),
        )
