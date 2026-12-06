"""Shared primitives: canvas, styles, deterministic seeding, the Item record.

Design rule used everywhere: the answer is fixed by the *scene* (pure geometry
chosen by a seeded RNG) before a single pixel is drawn. Rendering never feeds
back into the answer. A separate module (verify.py) later re-derives the answer
from the pixels alone, as an independent check.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import asdict, dataclass, field

from PIL import ImageFont

W = H = 720

# Two visual styles. "restyle" is an answer-preserving transformation of "base":
# same geometry, different background, ink, accent colours and stroke width.
STYLES = {
    "base": dict(
        bg=(255, 255, 255), ink=(20, 24, 40), text=(40, 40, 90),
        accent=((214, 39, 40), (31, 119, 180)), fill=(70, 110, 180),
        grid=(228, 228, 228), width=3,
    ),
    "restyle": dict(
        bg=(250, 244, 230), ink=(90, 20, 60), text=(70, 50, 10),
        accent=((230, 120, 0), (0, 140, 90)), fill=(190, 90, 40),
        grid=(226, 216, 196), width=4,
    ),
}

# Variants of one base scene. Every variant must have the same correct answer.
#   restyle  - same geometry, different colours / stroke width
#   rephrase - same image, differently worded question
#   mirror   - image flipped left-to-right (only for families where that keeps the answer)
VARIANTS = ("base", "restyle", "rephrase", "mirror")

ANSWER_SUFFIX = (
    "\n\nYou may reason briefly, but finish with one final line in exactly this "
    "format:\nANSWER: {fmt}"
)


def tag(style: dict, i: int) -> tuple:
    """Ink colour for element i.

    Elements look identical to a viewer (the red channel differs by 1 step) but
    each carries a unique colour, so the pixel verifier can tell them apart
    without being told the answer.
    """
    r, g, b = style["ink"]
    return (r + i, g, b)


def flatten(img, style: dict):
    """Remove the hidden tags: paint every tagged element in the one plain ink colour.

    The tagged render is used only for verification. The image that is saved,
    hashed and shown to models is this flattened copy, so the file carries no
    machine-readable hint about how many elements were drawn.
    """
    import numpy as np
    from PIL import Image
    a = np.asarray(img).copy()
    r, g, b = style["ink"]
    tagged = (a[..., 0] >= r) & (a[..., 0] < r + 64) & (a[..., 1] == g) & (a[..., 2] == b)
    a[tagged] = (r, g, b)
    return Image.fromarray(a)


def font(size: int):
    return ImageFont.load_default(size=size)


def derive_seed(master: int, *parts) -> int:
    """Stable 48-bit seed from the master seed and a path of labels."""
    h = hashlib.sha256(":".join(str(p) for p in (master, *parts)).encode()).hexdigest()
    return int(h[:12], 16)


def rng_for(master: int, *parts) -> random.Random:
    return random.Random(derive_seed(master, *parts))


@dataclass
class Item:
    id: str
    family: str
    level: int
    variant: str
    base_id: str            # variants of one scene share this (used for clustering)
    seed: int
    question: str
    answer: str
    answer_type: str        # int | number | label | pair
    tolerance: float
    chance: float           # probability of a uniformly random valid answer being right
    image: str = ""         # path relative to the dataset folder
    sha256: str = ""
    scene: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(d: dict) -> "Item":
        return Item(**d)
