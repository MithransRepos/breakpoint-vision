"""The test protocol shared by the benchmark and the live demo.

Kept in its own small module so that both callers use one definition and the
demo does not have to import the benchmark's command-line code.
"""
from __future__ import annotations

THRESHOLD = 0.6               # share correct needed to pass a level
MARGIN_OVER_CHANCE = 0.25     # and at least this far above the chance rate
MAX_MISSES = 2                # consecutive failed levels that end the search

BLIND_PREFIX = "(No image is attached to this question. Give your single best guess anyway.)\n\n"


def level_passed(correct: int, asked: int, chance: float, threshold: float = THRESHOLD) -> bool:
    """The one definition of passing a level. The live demo's page applies the same rule."""
    return asked > 0 and correct / asked >= max(threshold, chance + MARGIN_OVER_CHANCE)


def never_failed(trace: list) -> bool:
    """True when a search reached the top level without failing any level on the way."""
    return bool(trace) and all(step["passed"] for step in trace)
