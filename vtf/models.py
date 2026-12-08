"""Model adapters. A model is named `provider:model_id`.

    anthropic:<id>    needs ANTHROPIC_API_KEY
    openai:<id>       needs OPENAI_API_KEY
    gemini:<id>       needs GEMINI_API_KEY
    openrouter:<id>   needs OPENROUTER_API_KEY
    mock:<name>       offline stand-ins for testing the pipeline (no network)

Real adapters receive only the question text and the PNG bytes, never the
answer. Keys are read from the environment or a local `.env` file.

The mock models are NOT vision models. They are given the item (including the
answer) and simulate a model whose accuracy falls with difficulty, so the whole
pipeline, including grading of messy output, can be run and tested without
keys. Their scores say nothing about any real model.
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

from .providers import ANTHROPIC_DEFAULT_MAX_TOKENS
from .providers import PROVIDERS as FORMATS

BLIND_PREFIX = "(No image is attached to this question. Give your single best guess anyway.)\n\n"
MAX_TOKENS = ANTHROPIC_DEFAULT_MAX_TOKENS


def load_env(path=".env"):
    p = Path(path)
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))


def _post(url, headers, body, retries=4):
    data = json.dumps(body).encode()
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers={"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 502, 503, 529) and attempt < retries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            raise RuntimeError(f"HTTP {e.code} from {url.split('/')[2]}: {detail}") from None
        except urllib.error.URLError:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt * 2)


def _key(name):
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"{name} is not set. Put it in .env (see .env.example).")
    return v


def _adapter(name):
    """Bind one provider format (vtf/providers.py) to this module's retrying client and env keys."""
    provider = FORMATS[name]

    def call(model, prompt, png):
        c = provider.request(model, _key(provider.key_env), prompt, png)   # same payloads as before the split
        return provider.reply_text(_post(c.url, c.headers, c.body))
    return call


PROVIDERS = {name: _adapter(name) for name, p in FORMATS.items() if p.key_env}

# ---------------------------------------------------------------- mock models
MOCKS = {  # name: (accuracy at level 1, accuracy lost per level, share of off-format replies)
    "perfect": (1.0, 0.0, 0.0),
    "sim-strong": (0.99, 0.07, 0.05),
    "sim-weak": (0.90, 0.16, 0.15),
}
NUMBER_WORDS = "zero one two three four five six seven eight nine ten".split()


def _wrong(item, rng):
    t, a = item.answer_type, item.answer
    if t == "int":
        return str(max(0, int(a) + rng.choice((-2, -1, 1, 2))))
    if t == "number":
        return str(round(float(a) + rng.choice((-1, 1)) * (item.tolerance * rng.uniform(1.5, 6) + 1)))
    if t == "pair":
        r, c = map(int, a.split("x"))
        return f"{max(1, r + rng.choice((-1, 0, 1)))}x{max(1, c + rng.choice((-1, 1)))}"
    letters = item.scene["layout"].get("labels") or item.scene["layout"].get("letters")
    return rng.choice([x for x in letters if x != a])


def _prior_guess(item, rng):
    """What a model can do without the image: guess a plausible value."""
    t = item.answer_type
    if t == "int":
        return str(rng.choice((3, 4, 5, 5, 6)))
    if t == "number":
        return "50"
    if t == "pair":
        return rng.choice(("3x3", "4x4", "5x5"))
    letters = item.scene["layout"].get("labels") or item.scene["layout"].get("letters")
    return rng.choice(list(letters))


def _mock(name, item, blind):
    if name == "blind":
        blind = True
    p1, slope, messy = MOCKS.get(name, MOCKS["sim-weak"])
    rng = random.Random(f"{name}|{item.id}|{blind}")
    fam_shift = random.Random(f"{name}|{item.family}").uniform(-0.12, 0.08) if name.startswith("sim") else 0
    if blind:
        ans = _prior_guess(item, rng)
    elif rng.random() < max(0.02, min(1, p1 + fam_shift - slope * (item.level - 1))):
        ans = item.answer
    else:
        ans = _wrong(item, rng)
    if rng.random() < messy:                           # exercise the fallback parser
        if item.answer_type == "int" and int(ans) <= 10:
            return f"Looking carefully at the image.\nI count {NUMBER_WORDS[int(ans)]}."
        if item.answer_type == "pair":
            r, c = ans.split("x")
            return f"The grid has {c} columns and {r} rows."
        return f"It looks like the answer is **{ans}**."
    return f"Let me look at the image carefully.\nANSWER: {ans}"


def ask(model: str, item, png: bytes | None) -> str:
    """Query one model. `png=None` runs the blind (no-image) baseline."""
    provider, _, model_id = model.partition(":")
    blind = png is None
    if provider == "mock":
        return _mock(model_id, item, blind)
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider '{provider}' in '{model}'")
    prompt = (BLIND_PREFIX if blind else "") + item.question
    return PROVIDERS[provider](model_id, prompt, png)
