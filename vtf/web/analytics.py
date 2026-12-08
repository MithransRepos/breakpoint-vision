"""Anonymous usage events for the live demo.

The page reports what a visitor did (opened the page, generated an image, ran
a ladder) so the owner can see whether and how the demo is used. Events go to
this server, which forwards them to PostHog. No third-party code runs in the
visitor's browser.

What is recorded is fixed by the `EVENTS` table below: an event name, a random
per-page-load id, and a few short labels. An API key, an image, a question, a
model reply or a visitor's address is never part of an event (only the country
and city the hosting platform reports), and a request
that carries any field not in the table is refused. Without POSTHOG_KEY set,
nothing is recorded at all.
"""
from __future__ import annotations

import re
import sys
import urllib.parse

from ..families import FAMILIES
from ..providers import PROVIDERS, Call, Provider
from .config import Settings
from .errors import ApiError
from .transport import Transport

SESSION = re.compile(r"[a-f0-9]{16,32}")
COUNTRY = re.compile(r"[A-Z]{2}")
CITY = re.compile(r"[\w .'-]{1,60}")
HOST = re.compile(r"[a-z0-9.-]{1,100}")
OUTCOMES = ("correct", "wrong", "failed", "finished", "top", "stopped")
LINKS = ("scorecard", "github", "how")
SOURCE = re.compile(r"[a-z0-9_-]{1,24}")

# event name -> the properties it may carry, each with the check its value must pass
_bool = lambda v: isinstance(v, bool)                                     # noqa: E731
_small = lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 99   # noqa: E731
_family = lambda v: v in FAMILIES                                         # noqa: E731
_provider = lambda v: v in PROVIDERS                                      # noqa: E731
_outcome = lambda v: v in OUTCOMES                                        # noqa: E731
_model = lambda v: isinstance(v, str) and len(v) <= 120                   # noqa: E731  (reduced to a listed id or "other")
EVENTS: dict[str, dict] = {
    "page_opened": dict(narrow=_bool, referrer=lambda v: isinstance(v, str) and bool(HOST.fullmatch(v))),
    "try_clicked": {},
    "image_generated": dict(family=_family, level=_small),
    "image_corrupted": dict(family=_family, level=_small, caught=_bool),
    "model_asked": dict(provider=_provider, model=_model, family=_family, level=_small,
                        with_image=_outcome, no_image=_outcome),
    "compare_toggled": dict(on=_bool),
    "ladder_started": dict(family=_family, batch=_small, models=_small),
    "ladder_finished": dict(provider=_provider, model=_model, family=_family, batch=_small,
                            outcome=_outcome, breaking_point=_small),
    "square_opened": {},
    "replay_started": dict(family=_family),
    "link_clicked": dict(target=lambda v: v in LINKS),
}
# two short labels any event may carry
TAGS: dict = dict(owner=lambda v: v is True, source=lambda v: isinstance(v, str) and bool(SOURCE.fullmatch(v)))


class Analytics:
    def __init__(self, settings: Settings, transport: Transport, providers: dict[str, Provider] = PROVIDERS):
        self._settings, self._transport, self._providers = settings, transport, providers

    @property
    def enabled(self) -> bool:
        return bool(self._settings.analytics_key)

    def record(self, data: dict, country: str | None = None, city: str | None = None) -> None:
        """Validate one event and forward it. A failure to forward is logged and never reaches the visitor."""
        name, session, props = data.get("event"), data.get("session"), data.get("props", {})
        if not isinstance(name, str) or name not in EVENTS:
            raise ApiError("Unknown event.")
        if not isinstance(session, str) or not SESSION.fullmatch(session):
            raise ApiError("Bad session id.")
        allowed = {**EVENTS[name], **TAGS}
        if not isinstance(props, dict) or any(k not in allowed or not allowed[k](v) for k, v in props.items()):
            raise ApiError("Bad event properties.")
        if not self.enabled:
            return
        clean = dict(props)
        if "model" in clean:                 # a typed model id could be anything: keep only ids this project suggests
            listed = self._providers[clean["provider"]].suggested if clean.get("provider") in self._providers else ()
            clean["model"] = clean["model"] if clean["model"] in listed else "other"
        if isinstance(country, str) and COUNTRY.fullmatch(country):
            clean["country"] = country       # from the hosting platform; the address itself is never sent
        city = urllib.parse.unquote(city) if isinstance(city, str) else ""
        if CITY.fullmatch(city):
            clean["city"] = city
        clean.update({"$process_person_profile": False, "$geoip_disable": True})
        key = self._settings.analytics_key
        call = Call(f"https://{self._settings.analytics_host}/i/v0/e/", {},
                    dict(api_key=key, event=name, distinct_id=session, properties=clean))
        try:
            self._transport.post_json(call, secret=key, allow_retry=False,
                                      deadline_seconds=self._settings.analytics_deadline_seconds)
        except ApiError as e:                # scrubbed of the key by the transport
            print(f"Analytics event not delivered: {e}", file=sys.stderr, flush=True)
