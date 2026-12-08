"""Request and reply formats of the model providers. No networking happens here.

Each provider turns (model, key, prompt, image) into a `Call` (URL, headers,
JSON body) and turns the provider's JSON reply back into text. Whoever sends
the call decides how: the benchmark (models.py) uses a simple retrying client,
the live demo (vtf/web) uses a hardened one. Adding a provider means adding one
class and one line in `PROVIDERS`; neither caller changes.

A provider is given the question and the PNG only. The answer never reaches it.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field

ANTHROPIC_DEFAULT_MAX_TOKENS = 1024       # the Anthropic API requires a value
ANTHROPIC_MAX_TOKENS = 8192               # a larger request is refused by models with a lower ceiling
_GEMINI_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,119}")   # goes into the URL path: no slashes


class ReplyFormatError(ValueError):
    """The provider's JSON did not contain a text reply where one was expected."""


@dataclass(frozen=True)
class Call:
    url: str
    headers: dict
    body: dict


@dataclass(frozen=True)
class Provider:
    """Base class. Subclasses implement `request` and `reply_text`."""
    name: str
    label: str
    note: str = ""
    placeholder: str = "model-id"
    key_env: str = ""                      # environment variable the benchmark reads the key from
    needs_base_url: bool = False
    suggested: tuple = field(default=())   # image-capable models offered in the demo's picker

    def check_model(self, model: str) -> None:
        """Raise ValueError when the model id cannot be used with this provider."""

    def request(self, model: str, key: str, prompt: str, png: bytes | None, *,
                max_tokens: int | None = None, base_url: str | None = None) -> Call:
        raise NotImplementedError

    def reply_text(self, response: dict) -> str:
        raise NotImplementedError


def _b64(png: bytes | None) -> str | None:
    return base64.b64encode(png).decode() if png else None


def _text(value) -> str:
    """Join a reply that may be a string or a list of {"text": ...} parts."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, list):
        return "".join(p.get("text", "") for p in value if isinstance(p, dict) and isinstance(p.get("text", ""), str))
    raise ReplyFormatError("reply content is not text")


class Gemini(Provider):
    def check_model(self, model):
        if not _GEMINI_MODEL.fullmatch(model):
            raise ValueError("A Gemini model id may contain only letters, digits and . _ -")

    def request(self, model, key, prompt, png, *, max_tokens=None, base_url=None):
        self.check_model(model)
        parts = [{"text": prompt}]
        if png:
            parts.insert(0, {"inline_data": {"mime_type": "image/png", "data": _b64(png)}})
        body = {"contents": [{"parts": parts}]}
        if max_tokens:
            body["generationConfig"] = {"maxOutputTokens": max_tokens}
        return Call(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    {"x-goog-api-key": key}, body)

    def reply_text(self, response):
        try:
            return _text(response["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError, TypeError) as e:
            raise ReplyFormatError(str(e)) from None


class Anthropic(Provider):
    def request(self, model, key, prompt, png, *, max_tokens=None, base_url=None):
        content = [{"type": "text", "text": prompt}]
        if png:
            content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": _b64(png)}})
        return Call("https://api.anthropic.com/v1/messages",
                    {"x-api-key": key, "anthropic-version": "2023-06-01"},
                    {"model": model, "max_tokens": min(max_tokens or ANTHROPIC_DEFAULT_MAX_TOKENS, ANTHROPIC_MAX_TOKENS),
                     "messages": [{"role": "user", "content": content}]})

    def reply_text(self, response):
        try:
            return "".join(b.get("text", "") for b in response["content"] if b.get("type") == "text")
        except (KeyError, TypeError, AttributeError) as e:
            raise ReplyFormatError(str(e)) from None


@dataclass(frozen=True)
class OpenAICompatible(Provider):
    """The OpenAI chat-completions format, used by OpenAI, OpenRouter and many others."""
    base: str = ""                         # fixed base URL; empty means the caller supplies one

    def request(self, model, key, prompt, png, *, max_tokens=None, base_url=None):
        url = (self.base or base_url or "").rstrip("/")
        if not url:
            raise ValueError("A base URL is required for this provider.")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        content = [{"type": "text", "text": prompt}]
        if png:
            content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + _b64(png)}})
        # No token limit is sent: the parameter name differs between servers and model generations.
        return Call(url, {"authorization": "Bearer " + key},
                    {"model": model, "messages": [{"role": "user", "content": content}]})

    def reply_text(self, response):
        try:
            return _text(response["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as e:
            raise ReplyFormatError(str(e)) from None


# The suggested ids are for the demo's model picker only, never a whitelist. List only models
# that accept image input, with ids checked against the provider's own documentation
# (last checked 2026-12-08). The Gemini ids are the ones this project has run.
PROVIDERS: dict[str, Provider] = {p.name: p for p in (
    Gemini("gemini", "Google Gemini", key_env="GEMINI_API_KEY", placeholder="gemini-model-id",
           note="Uses your Google AI Studio key. The listed models accept images.",
           suggested=("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen")),
    OpenAICompatible("openai", "OpenAI", key_env="OPENAI_API_KEY", placeholder="gpt-model-id",
                     note="Uses your OpenAI key. The listed models accept images.",
                     suggested=("gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"), base="https://api.openai.com/v1"),
    Anthropic("anthropic", "Anthropic", key_env="ANTHROPIC_API_KEY", placeholder="claude-model-id",
              note="Uses your Anthropic key. The listed models accept images.",
              suggested=("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5")),
    OpenAICompatible("openrouter", "OpenRouter (any vendor)", key_env="OPENROUTER_API_KEY", placeholder="vendor/model-id",
                     note="One OpenRouter key reaches models from every vendor. The listed models accept images.",
                     suggested=("openai/gpt-6.2-sol", "anthropic/claude-sonnet-5.5", "google/gemini-3.8-flash"),
                     base="https://openrouter.ai/api/v1"),
    OpenAICompatible("custom", "Any OpenAI-compatible endpoint", needs_base_url=True,
                     note="Any server that speaks the OpenAI chat format over public HTTPS."),
)}
