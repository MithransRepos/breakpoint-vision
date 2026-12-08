"""Request handling for the live demo API.

Routes (all under /api/index, chosen by the `r` query parameter):
    GET  r=meta     tasks, providers, model suggestions, the pass rule
    POST r=item     generate and verify one image
    POST r=mutate   corrupt that image and show the checker's verdict
    POST r=ask      put the question to one model and grade the reply

Error contract. A request the server refuses (bad input, rate limit, foreign
origin) gets a 4xx/5xx status and {"error": message}. A model call that fails
is a *result*, not a refused request: `ask` returns 200 with an `error` field
and the reply is not graded, the same way the benchmark records failed calls.

Security rules enforced here and in transport.py:
  * A visitor's API key is used for the one outbound call it arrived with. It
    is never logged, stored, cached or echoed, and is scrubbed from error text.
  * The operator's key works only with the allow-listed Gemini models, only
    against Google's host, with a reply-size ceiling and rate limits.
  * Browsers on other sites cannot drive this API (Origin check, JSON only).
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
from dataclasses import dataclass
from functools import lru_cache

from ..adaptive import MARGIN_OVER_CHANCE, MAX_MISSES, THRESHOLD
from ..families import FAMILIES
from ..grading import grade
from ..models import BLIND_PREFIX
from ..providers import PROVIDERS, Provider, ReplyFormatError
from .config import Settings
from .errors import ApiError
from .items import ItemRef, build_item, corrupt_item
from .limits import RateLimiter, visitor_key
from .transport import HttpsTransport, Transport, check_endpoint

HOSTED = "hosted"                                  # the page's name for "Gemini on the operator's key"
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}")
API_KEY = re.compile(r"[\x21-\x7e]{8,400}")         # printable, no spaces: cannot break out of a header
UNGRADED = dict(correct=False, parsed=None, parse_ok=False, on_format=False)


@dataclass(frozen=True)
class ModelChoice:
    """A validated request to call one model."""
    provider: Provider
    model: str
    key: str
    base_url: str | None
    hosted: bool
    max_tokens: int
    untrusted_endpoint: bool = False       # a visitor-chosen URL: shorter deadline, never retried


class App:
    def __init__(self, settings: Settings, transport: Transport, limiter: RateLimiter,
                 providers: dict[str, Provider] = PROVIDERS):
        self._settings, self._transport, self._limiter, self._providers = settings, transport, limiter, providers

    # ------------------------------------------------------------- routing
    def handle(self, method: str, path: str, body: bytes, headers: dict, address: str) -> tuple[int, dict]:
        """Returns (status, JSON-serialisable dict). `headers` has lower-case keys."""
        try:
            visitor = visitor_key(address)
            self._limiter.check("all", visitor, self._settings.requests_per_visitor_hour)
            route = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query).get("r", [""])[0]
            if method == "GET" and route == "meta":
                return 200, self.meta()
            handlers = {"item": self._item, "mutate": self._mutate, "ask": self._ask}
            if method != "POST" or route not in handlers:
                raise ApiError("Not found.", 404)
            return 200, handlers[route](self._json_body(body, headers), visitor)
        except ApiError as e:
            return e.status, dict(error=str(e))
        except Exception as e:             # never return a traceback: it could contain request data
            return 500, dict(error=f"Server error ({type(e).__name__}).")

    def _json_body(self, body: bytes, headers: dict) -> dict:
        # Browsers always send Origin on a cross-site POST. Refusing a foreign one stops other
        # websites from driving this API (and the operator's key) through a visitor's browser.
        origin = headers.get("origin")
        if origin and urllib.parse.urlsplit(origin).netloc not in (headers.get("host"), headers.get("x-forwarded-host")):
            raise ApiError("Cross-site requests are not allowed.", 403)
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise ApiError("Send JSON.", 415)
        if len(body) > self._settings.max_body_bytes:
            raise ApiError("Request too large.", 413)
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            raise ApiError("The request body is not valid JSON.") from None
        if not isinstance(data, dict):
            raise ApiError("The request body must be a JSON object.")
        return data

    # -------------------------------------------------------------- routes
    def meta(self) -> dict:
        s = self._settings
        providers = [dict(name=p.name, label=p.label, note=p.note, placeholder=p.placeholder, needs_key=True,
                          needs_base_url=p.needs_base_url, models=list(p.suggested), allow_other=True)
                     for p in self._providers.values()]
        if s.hosted_key:
            providers.insert(0, dict(
                name=HOSTED, label="Gemini on the demo key (no key needed)", placeholder="", needs_key=False,
                note="No key needed. Runs on the demo key, with an hourly limit per visitor.",
                needs_base_url=False, models=list(s.hosted_models), allow_other=False))
        return dict(
            families=[dict(name=f.name, title=f.title, max_level=f.max_level,
                           levels=[f.level_note(level) for level in range(1, f.max_level + 1)])
                      for f in FAMILIES.values()],
            providers=providers,
            rule=dict(threshold=THRESHOLD, margin_over_chance=MARGIN_OVER_CHANCE, stop_after_failed_levels=MAX_MISSES))

    def _item(self, data: dict, visitor: str) -> dict:
        return build_item(ItemRef.parse(data)).public()

    def _mutate(self, data: dict, visitor: str) -> dict:
        return corrupt_item(ItemRef.parse(data))

    def _ask(self, data: dict, visitor: str) -> dict:
        ref = ItemRef.parse(data)
        mode = data.get("mode", "image")
        if mode not in ("image", "blind"):
            raise ApiError("'mode' must be 'image' or 'blind'.")
        choice = self._model_choice(data)
        item = build_item(ref)
        # Charged last, so a refused request costs the visitor nothing.
        self._limiter.check("ask", visitor, self._settings.asks_per_visitor_hour)
        if choice.hosted:
            self._limiter.check("hosted", visitor, self._settings.hosted_per_visitor_hour)
            self._limiter.check_total("hosted", self._settings.hosted_global_hour)
        prompt = (BLIND_PREFIX if mode == "blind" else "") + item.question
        started = time.monotonic()
        reply, error = self._call(choice, prompt, item.png if mode == "image" else None)
        limit = self._settings.max_reply_chars
        if len(reply) > limit:             # keep the end: that is where the ANSWER line is
            reply = "[start of a long reply cut]\n" + reply[-limit:]
        graded = UNGRADED
        if not error:
            try:
                graded = grade(item.answer_type, item.answer, item.tolerance, reply)
            except (ValueError, OverflowError, RecursionError):
                error = "The reply could not be graded."
        return dict(item=item.public(with_image=data.get("with_image") is True), mode=mode, reply=reply, error=error,
                    seconds=round(time.monotonic() - started, 2), **graded)

    # ------------------------------------------------------------- helpers
    def _model_choice(self, data: dict) -> ModelChoice:
        s, chosen = self._settings, data.get("model")
        name = chosen.get("provider") if isinstance(chosen, dict) else None
        model = chosen.get("id") if isinstance(chosen, dict) else None
        if not isinstance(name, str) or (name != HOSTED and name not in self._providers):
            raise ApiError("Choose a provider.")
        if not isinstance(model, str) or not MODEL_ID.fullmatch(model):
            raise ApiError("Enter a model id (letters, digits and . _ : / @ - only).")
        if name == HOSTED:
            if not s.hosted_key:
                raise ApiError("The demo key is not configured on this server. Use your own API key.", 503)
            if model not in s.hosted_models:
                raise ApiError("That model is not offered on the demo key. Pick one from the list or use your own key.")
            return ModelChoice(self._providers["gemini"], model, s.hosted_key, None, True, s.hosted_max_output_tokens)
        provider, key = self._providers[name], data.get("key")
        if not isinstance(key, str) or not API_KEY.fullmatch(key):
            raise ApiError("Enter the API key for this provider.")
        try:
            provider.check_model(model)
        except ValueError as e:
            raise ApiError(str(e)) from None
        base_url = None
        if provider.needs_base_url:
            base_url = chosen.get("base_url")
            if not isinstance(base_url, str) or not base_url.strip():
                raise ApiError("Enter the endpoint's base URL, for example https://api.example.com/v1")
            base_url = base_url.strip().rstrip("/")
            check_endpoint(base_url)
        return ModelChoice(provider, model, key, base_url, False, s.own_key_max_tokens,
                           untrusted_endpoint=provider.needs_base_url)

    def _call(self, choice: ModelChoice, prompt: str, png: bytes | None) -> tuple[str, str | None]:
        """One question to one model. Returns (reply, error); exactly one of them is empty/None."""
        try:
            call = choice.provider.request(choice.model, choice.key, prompt, png,
                                           max_tokens=choice.max_tokens, base_url=choice.base_url)
            # A visitor-chosen endpoint may be slow or hostile on purpose: less time, no retry.
            response = self._transport.post_json(
                call, secret=choice.key, allow_retry=not choice.untrusted_endpoint,
                deadline_seconds=self._settings.untrusted_deadline_seconds if choice.untrusted_endpoint else None)
            reply = choice.provider.reply_text(response)
        except ApiError as e:
            if choice.hosted:              # the operator's provider errors can name the project or its quota
                status = re.search(r"HTTP (\d{3})", str(e))
                return "", "The demo model call failed" + (f" (HTTP {status.group(1)})" if status else "") + \
                    ". Try again, or use your own API key."
            return "", str(e)
        except ReplyFormatError:
            return "", "The provider's reply was not in the expected format (the model may have refused or returned nothing)."
        if not reply.strip():
            return "", "The model returned an empty reply."
        return reply, None


@lru_cache(maxsize=1)
def get_app() -> App:
    """The process-wide app, built on first use so the environment is read after it is set up."""
    return App(Settings.from_env(), HttpsTransport(), RateLimiter())


def handle(method: str, path: str, body: bytes, headers: dict, address: str) -> tuple[int, dict]:
    return get_app().handle(method, path, body, headers, address)
