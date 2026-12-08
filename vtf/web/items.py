"""Puzzle items for the live demo: generate, verify, describe, corrupt.

An item is named by (family, level, seed, index). Generation is deterministic,
so the server rebuilds the same verified image on every request and keeps no
state between requests.

An item marked `recorded` is drawn from the seed stream of the breaking-point
search (vtf/adaptive.py) instead of the live one. That is how the page shows
the images of the recorded run in public/recorded.json without storing them.
"""
from __future__ import annotations

import base64
import hashlib
import random
from dataclasses import dataclass
from functools import lru_cache

from ..core import STYLES, flatten
from ..dataset import make_scene, png_bytes, render_variant
from ..families import FAMILIES
from ..mutate import mutate
from ..verify import agrees, verify_image
from .errors import ApiError

MAX_SEED, MAX_INDEX = 2**31 - 1, 99_999


def _whole_number(data: dict, name: str, low: int, high: int) -> int:
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ApiError(f"'{name}' must be a whole number from {low} to {high}.")
    return value


@dataclass(frozen=True)
class ItemRef:
    family: str
    level: int
    seed: int
    index: int
    stream: str = "live"

    @classmethod
    def parse(cls, data: dict) -> "ItemRef":
        family = data.get("family")
        if not isinstance(family, str) or family not in FAMILIES:
            raise ApiError("Unknown task.")
        recorded = data.get("recorded", False)
        if not isinstance(recorded, bool):
            raise ApiError("'recorded' must be true or false.")
        return cls(family, _whole_number(data, "level", 1, FAMILIES[family].max_level),
                   _whole_number(data, "seed", 0, MAX_SEED), _whole_number(data, "index", 0, MAX_INDEX),
                   "adaptive" if recorded else "live")


@dataclass(frozen=True)
class Item:
    ref: ItemRef
    question: str
    answer: str
    answer_type: str
    tolerance: float
    chance: float
    checker_read: str
    checker_agrees: bool
    rejected: tuple
    png: bytes
    scene: dict

    def public(self, with_image: bool = True) -> dict:
        """What the page may see. The scene geometry stays on the server."""
        fam = FAMILIES[self.ref.family]
        out = dict(
            id=f"{self.ref.family}-L{self.ref.level:02d}-{self.ref.index:03d}", family=self.ref.family, title=fam.title,
            level=self.ref.level, max_level=fam.max_level, seed=self.ref.seed, index=self.ref.index,
            question=self.question, answer=self.answer, answer_type=self.answer_type, tolerance=self.tolerance,
            chance=self.chance, sha256=hashlib.sha256(self.png).hexdigest(),
            checker=dict(read=self.checker_read, agrees=self.checker_agrees), rejected=list(self.rejected))
        if with_image:
            out["image"] = _data_url(self.png)
        return out


def _data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


@lru_cache(maxsize=128)
def build_item(ref: ItemRef) -> Item:
    """Generate one verified item. The same reference always gives the same image."""
    try:
        scene, _, rejects = make_scene(ref.family, ref.level, ref.seed, ref.stream, ref.index)
    except RuntimeError:
        raise ApiError("No unambiguous image could be generated for this request. Try again.", 503) from None
    img, question, style = render_variant(ref.family, scene, "base")
    read = verify_image(ref.family, img, scene["layout"], style)
    fam = FAMILIES[ref.family]
    return Item(ref=ref, question=question, answer=scene["answer"], answer_type=fam.answer_type,
                tolerance=scene["tolerance"], chance=round(scene["chance"], 5), checker_read=read,
                checker_agrees=agrees(ref.family, read, scene["answer"], scene["layout"]),
                rejected=tuple(rejects), png=png_bytes(flatten(img, STYLES[style])), scene=scene)


def corrupt_item(ref: ItemRef) -> dict:
    """Break the picture on purpose and report whether the checker notices."""
    item = build_item(ref)
    mutant, what = mutate(ref.family, item.scene, random.Random(f"live|{ref.seed}|{ref.family}|{ref.level}|{ref.index}"))
    img = FAMILIES[ref.family].render(mutant, STYLES["base"])
    read = verify_image(ref.family, img, mutant["layout"], "base")
    return dict(what=what, label=item.answer, checker_read=read,
                caught=not agrees(ref.family, read, item.answer, item.scene["layout"]),
                image=_data_url(png_bytes(flatten(img, STYLES["base"]))))
