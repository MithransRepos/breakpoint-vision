"""Run models over a dataset and grade them.

    python -m vtf.evaluate --dataset dataset --models mock:sim-strong mock:sim-weak
    python -m vtf.evaluate --dataset dataset --models anthropic:<model-id> --limit 60

Each model is run twice: with the image, and blind (question only, base items
only) to measure how much can be guessed without looking. Responses are cached
in runs/<model>/responses.jsonl, so an interrupted run resumes where it left off.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .dataset import load
from .grading import grade
from .models import ask, load_env


def slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def run_one(model, item, mode, dataset: Path):
    png = (dataset / item.image).read_bytes() if mode == "image" else None
    t0 = time.time()
    try:
        text, error = ask(model, item, png), None
        if not text.strip():
            text, error = "", "empty reply"      # retried on the next run, never graded as a wrong answer
    except Exception as e:  # a failed call is recorded, not silently graded wrong
        text, error = "", str(e)[:300]
    try:
        g = grade(item.answer_type, item.answer, item.tolerance, text)
    except (ValueError, OverflowError, RecursionError):   # a freak reply must not end the whole run
        g, error = grade(item.answer_type, item.answer, item.tolerance, ""), "reply could not be graded"
    return dict(item_id=item.id, sha256=item.sha256, mode=mode, response=text, error=error,
                latency_s=round(time.time() - t0, 2), **g)


def evaluate(model: str, items, dataset: Path, runs: Path, workers=4, blind=True, log=print):
    out = runs / slug(model)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "responses.jsonl"
    done, other, sha = {}, [], {it.id: it.sha256 for it in items}
    (out / "meta.json").write_text(json.dumps(dict(model=model, simulated=model.startswith("mock:")), indent=2))
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r["item_id"] not in sha:        # an item outside this run (e.g. --limit): keep its reply untouched
                other.append(r)
                continue
            # a cached reply counts only for the exact image it was given
            if not r.get("error") and r.get("response", "").strip() and sha.get(r["item_id"]) == r.get("sha256"):
                done[(r["item_id"], r["mode"])] = r
    jobs = [(it, "image") for it in items]
    if blind:
        jobs += [(it, "blind") for it in items if it.variant == "base"]
    todo = [(it, m) for it, m in jobs if (it.id, m) not in done]
    log(f"{model}: {len(todo)} calls to make ({len(jobs) - len(todo)} cached)")
    failed = 0
    with ThreadPoolExecutor(workers) as pool, open(path, "a") as live:
        for n, r in enumerate(pool.map(lambda j: run_one(model, j[0], j[1], dataset), todo), 1):
            if not r["error"]:
                done[(r["item_id"], r["mode"])] = r
                live.write(json.dumps(r) + "\n")     # saved as it arrives, so a stopped run loses nothing
                live.flush()
            else:
                failed += 1
                if failed <= 3:
                    log(f"  call failed: {r['error']}")
            if n % 100 == 0:
                log(f"  {n}/{len(todo)}  ({failed} failed so far)")
    with open(path, "w") as f:
        for r in [*other, *done.values()]:
            f.write(json.dumps(r) + "\n")
    wanted = {(it.id, m) for it, m in jobs}
    return [r for k, r in done.items() if k in wanted], len(jobs) - len([k for k in done if k in wanted])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default="dataset")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, help="evaluate only the first N base scenes per family (cheap smoke run)")
    ap.add_argument("--no-blind", action="store_true")
    a = ap.parse_args()
    load_env()
    items = load(Path(a.dataset))
    if a.limit:
        keep, per = set(), {}
        for it in items:
            s = per.setdefault(it.family, [])
            if it.base_id not in s and len(s) < a.limit:
                s.append(it.base_id)
            if it.base_id in s:
                keep.add(it.id)
        items = [it for it in items if it.id in keep]
    for model in a.models:
        res, missing = evaluate(model, items, Path(a.dataset), Path(a.runs), a.workers, not a.no_blind)
        img = [r for r in res if r["mode"] == "image"]
        acc = sum(r["correct"] for r in img) / max(1, len(img))
        print(f"  with image: {acc:.1%} of {len(img)} correct" + (f"   ({missing} calls failed; rerun to retry)" if missing else ""))


if __name__ == "__main__":
    main()
