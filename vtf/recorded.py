"""Write public/recorded.json: the breaking-point runs the live demo can replay without an API key.

    python -m vtf.recorded

The file holds, per task and model, what runs/<model>/adaptive.json recorded:
each level's verdict and, per image, the correct answer and the model's final
answer. It holds no images. The page asks the server to redraw an image from
the same seed when a visitor opens a square (vtf/web/items.py, `recorded`).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .evaluate import slug

DEFAULT_MODELS = ("gemini:gemini-3.5-flash-lite", "gemini:gemini-4-hydrogen")   # smallest and largest in the scorecard


def build(models, runs: Path) -> dict:
    loaded = [json.loads((runs / slug(m) / "adaptive.json").read_text()) for m in models]
    seeds, batches = {r["seed"] for r in loaded}, {r["batch"] for r in loaded}
    if len(seeds) != 1 or len(batches) != 1:
        raise SystemExit("The runs must share one seed and one batch size, so both models saw the same images.")
    tasks = {}
    for run in loaded:
        for res in run["results"]:
            levels = [dict(level=t["level"], passed=t["passed"], failed_calls=t["failed_calls"],
                           replies=[[int(r["item"].split("-")[2]), r["answer"], r["said"], r["correct"]] for r in t["replies"]])
                      for t in res["trace"]]
            tasks.setdefault(res["family"], []).append(
                dict(breaking_point=res["breaking_point"], reached_top=res.get("reached_top", False), levels=levels))
    return dict(seed=seeds.pop(), batch=batches.pop(),
                models=[m.split(":", 1)[1] for m in models], tasks=tasks)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", nargs=2, default=DEFAULT_MODELS, help="the two models shown side by side")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--out", default="public/recorded.json")
    a = ap.parse_args()
    Path(a.out).write_text(json.dumps(build(a.models, Path(a.runs)), separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
