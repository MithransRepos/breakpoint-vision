"""Settings for the live demo, read from the environment when the app is first used.

A malformed value falls back to its default instead of crashing every request.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Mapping

_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")
DEFAULT_HOSTED_MODELS = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen")


def _int(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    try:
        return min(high, max(low, int(env.get(name, default))))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    hosted_key: str = ""                              # the operator's Gemini key; empty hides the option
    hosted_models: tuple = DEFAULT_HOSTED_MODELS      # the only models that key may be used with
    hosted_max_output_tokens: int = 8192              # ceiling on what one reply can cost the operator
    hosted_per_visitor_hour: int = 600                # model calls on the operator key, per visitor
    hosted_global_hour: int = 6000                    # the same, all visitors together (per server instance)
    requests_per_visitor_hour: int = 3000             # every API request, per visitor
    asks_per_visitor_hour: int = 600                  # model calls of any kind, per visitor (each can run for seconds)
    untrusted_deadline_seconds: float = 20.0          # time allowed to a visitor-chosen endpoint
    own_key_max_tokens: int = 16000                   # ceiling for providers that require one (visitor's key)
    max_body_bytes: int = 16_384
    max_reply_chars: int = 8000                       # graded and returned; longer replies are cut

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        models = tuple(m for m in (x.strip() for x in env.get("HOSTED_MODELS", "").split(",")) if _MODEL.fullmatch(m))
        return cls(
            hosted_key=env.get("GEMINI_API_KEY", "").strip(),
            hosted_models=models or DEFAULT_HOSTED_MODELS,
            hosted_max_output_tokens=_int(env, "HOSTED_MAX_OUTPUT_TOKENS", 8192, 256, 65_536),
            hosted_per_visitor_hour=_int(env, "HOSTED_PER_HOUR", 600, 1, 100_000),
            hosted_global_hour=_int(env, "HOSTED_GLOBAL_PER_HOUR", 6000, 1, 1_000_000),
            requests_per_visitor_hour=_int(env, "REQUESTS_PER_HOUR", 3000, 1, 1_000_000),
            asks_per_visitor_hour=_int(env, "ASKS_PER_HOUR", 600, 1, 100_000),
        )
