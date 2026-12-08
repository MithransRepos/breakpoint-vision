"""Adaptive difficulty search: find each model's breaking point per task family.

    python -m vtf.adaptive --models mock:sim-strong mock:sim-weak

Instead of a fixed grid, this climbs the difficulty ladder with freshly
generated items (a separate seed stream from the fixed dataset):

    at each level, ask `batch` new items;
    the level is passed if accuracy is at least `threshold` AND at least
    0.25 above the chance rate for those items;
    keep climbing until two levels in a row are failed (one failed level does
    not stop the search, because difficulty is not perfectly monotone).

The breaking point reported is the highest level passed. With 8 items per
level this is a coarse estimate: the report shows the per-level counts so the
reader can judge it. Every reply is saved in the trace.

Failed API calls are excluded, never counted as wrong answers. If every call
at a level fails, the search stops and reports the error.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .dataset import make_items
from .evaluate import run_one, slug
from .families import FAMILIES
from .models import load_env

THRESHOLD = 0.6               # share correct needed to pass a level
MARGIN_OVER_CHANCE = 0.25     # and at least this far above the chance rate
MAX_MISSES = 2                # consecutive failed levels that end the search


def level_passed(correct: int, asked: int, chance: float, threshold: float = THRESHOLD) -> bool:
    """The one definition of passing a level. The live demo's page applies the same rule."""
    return asked > 0 and correct / asked >= max(threshold, chance + MARGIN_OVER_CHANCE)


def search(model, family, out: Path, master=2026, batch=8, threshold=THRESHOLD, log=print):
    fam = FAMILIES[family]
    trace, passed, misses, level, index = [], [], 0, 1, 0
    while level <= fam.max_level and misses < MAX_MISSES:
        items = []
        for _ in range(batch):
            items.append(make_items(family, level, master, "adaptive", index, out, variants=("base",))[0][0])
            index += 1
        results = [run_one(model, it, "image", out) for it in items]
        valid = [(it, r) for it, r in zip(items, results) if not r["error"]]
        if not valid:
            log(f"  {family:20} stopped at level {level}: every call failed ({results[-1]['error']})")
            return dict(family=family, breaking_point=None, max_level=fam.max_level, trace=trace, error="calls failed")
        correct = sum(r["correct"] for _, r in valid)
        chance = sum(it.chance for it, _ in valid) / len(valid)
        ok = level_passed(correct, len(valid), chance, threshold)
        trace.append(dict(level=level, asked=len(valid), correct=correct, chance=round(chance, 3), passed=ok,
                          failed_calls=len(results) - len(valid),
                          replies=[dict(item=it.id, answer=it.answer, said=r["parsed"], correct=r["correct"]) for it, r in valid]))
        if ok:
            passed.append(level)
            misses = 0
        else:
            misses += 1
        level += 1
    top = max(passed) if passed else 0
    log(f"  {family:20} highest level passed: {top} of {fam.max_level}   "
        + " ".join(f"L{t['level']}:{t['correct']}/{t['asked']}" for t in trace))
    return dict(family=family, breaking_point=top, max_level=fam.max_level,
                reached_top=bool(passed) and trace[-1]["level"] == fam.max_level and trace[-1]["passed"], trace=trace)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--work", default="dataset/adaptive", help="where the freshly generated items go")
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--threshold", type=float, default=THRESHOLD)
    ap.add_argument("--seed", type=int, default=2026, help="change this to draw a different set of fresh items")
    ap.add_argument("--families", nargs="*")
    a = ap.parse_args()
    load_env()
    for model in a.models:
        print(model, flush=True)
        with ThreadPoolExecutor(8) as pool:      # one ladder per family, climbed side by side
            res = list(pool.map(lambda f: search(model, f, Path(a.work), a.seed, a.batch, a.threshold), a.families or FAMILIES))
        d = Path(a.runs) / slug(model)
        d.mkdir(parents=True, exist_ok=True)
        (d / "adaptive.json").write_text(json.dumps(
            dict(model=model, batch=a.batch, threshold=a.threshold, margin_over_chance=MARGIN_OVER_CHANCE,
                 seed=a.seed, results=res), indent=2))


if __name__ == "__main__":
    main()
