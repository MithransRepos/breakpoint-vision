"""Settings for the live demo, read from the environment when the app is first used.

The server holds no model API key: every model call uses the key the visitor
typed into the page. The one optional secret is POSTHOG_KEY, the token for
anonymous usage events (see analytics.py). A malformed value falls back to its default instead of crashing
every request.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Mapping

ANALYTICS_HOSTS = ("us.i.posthog.com", "eu.i.posthog.com")     # the only places usage events may be sent
_ANALYTICS_KEY = re.compile(r"[A-Za-z0-9_-]{10,200}")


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
    events_per_visitor_hour: int = 600                # anonymous usage events, per visitor
    analytics_key: str = field(default="", repr=False)  # PostHog project token; empty means nothing is recorded
    analytics_host: str = ANALYTICS_HOSTS[0]
    analytics_deadline_seconds: float = 3.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        return cls(
            requests_per_visitor_hour=_int(env, "REQUESTS_PER_HOUR", 3000, 1, 1_000_000),
            asks_per_visitor_hour=_int(env, "ASKS_PER_HOUR", 600, 1, 100_000),
            analytics_key=key if _ANALYTICS_KEY.fullmatch(key := env.get("POSTHOG_KEY", "").strip()) else "",
            analytics_host=host if (host := env.get("POSTHOG_HOST", "").strip()) in ANALYTICS_HOSTS else ANALYTICS_HOSTS[0],
        )
