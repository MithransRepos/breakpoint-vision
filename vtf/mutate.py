"""Mutation testing of the pixel verifier.

    python -m vtf.mutate --per-family 40

For each family this builds valid scenes, then deliberately corrupts the scene
so that the picture no longer matches its label (one circle removed, two paths
swapped, the needle moved, and so on). The corrupted picture is rendered and
handed to the verifier together with the ORIGINAL label. A mutant is "killed"
when the verifier disagrees with that label. The kill rate is the share killed.

What this does and does not show. These mutants change the scene, which is how
a generator bug would show up (a wrong count, a wrong permutation, an element
drawn in the wrong place or not at all). For circles and paths the verifier
reads per-element colour tags, so it would NOT notice a stray mark drawn in a
colour that is already in use. The generator has no code path that draws such
a mark, but the check for those two families is an audit of the render against
the scene, not a tag-free reading of the picture.
"""
from __future__ import annotations

import argparse
import copy
import random

from .core import STYLES
from .dataset import make_scene
from .families import FAMILIES
from .verify import agrees, verify_image


def mutate(family: str, scene: dict, rng: random.Random):
    """Return (mutated scene, description). The true answer always changes."""
    s = copy.deepcopy(scene)
    g, L = s["geom"], s["layout"]
    if family == "circle_count":
        g["circles"].pop(rng.randrange(len(g["circles"])))
        return s, "one circle not drawn"
    if family == "line_intersections":
        end = rng.choice((0, -1))
        g["a"][end][1], g["b"][end][1] = g["b"][end][1], g["a"][end][1]
        return s, "lines swapped at one end (one crossing added or removed)"
    if family == "grid_dims":
        key = rng.choice(("rows", "cols"))
        g[key] += rng.choice((-1, 1)) if g[key] > 2 else 1
        g["ch"], g["cw"] = min(g["ch"], 640 // g["rows"]), min(g["cw"], 640 // g["cols"])   # keep it on the canvas
        g["y0"], g["x0"] = (720 - g["ch"] * g["rows"]) // 2, (720 - g["cw"] * g["cols"]) // 2
        return s, f"one more or fewer {key}"
    if family == "bar_chart":
        i = L["labels"].index(s["answer"])
        g["values"][i] = 0.05 if L["kind"] == "tallest" else 0.99
        return s, "winning bar made the opposite extreme"
    if family == "gauge_read":
        span = L["vmax"] - L["vmin"]
        shift = max(4 * s["tolerance"], 0.08 * span) * rng.choice((-1, 1))
        v = g["value"] + shift
        g["value"] = v if L["vmin"] <= v <= L["vmax"] else g["value"] - shift
        return s, "needle moved"
    if family == "path_trace":
        q, p = L["query"], g["perm"]
        other = rng.choice([i for i in range(len(p)) if i != q])
        p[q], p[other] = p[other], p[q]
        return s, "asked path swapped with another"
    if family == "prior_conflict":
        fam = FAMILIES[family]
        options = sorted({v for vals in fam.KINDS[L["kind"]] for v in vals} - {g["n"]})
        g["n"] = rng.choice(options)
        return s, "element count changed"
    raise ValueError(family)


def run(per_family: int, seed: int, log=print):
    rows = []
    for family, fam in FAMILIES.items():
        rng = random.Random(f"mutate|{seed}|{family}")
        killed, survivors = 0, []
        for i in range(per_family):
            level = rng.randint(1, min(6, fam.max_level))
            scene, _, _ = make_scene(family, level, seed, "mutation", i)
            mutant, what = mutate(family, scene, rng)
            style = rng.choice(("base", "restyle"))
            got = verify_image(family, fam.render(mutant, STYLES[style]), mutant["layout"], style)
            if agrees(family, got, scene["answer"], scene["layout"]):
                survivors.append(f"level {level}, index {i}: {what}")
            else:
                killed += 1
        rows.append((family, per_family, killed, survivors))
        log(f"{family:20} mutants {per_family:>3}   killed {killed:>3}   kill rate {killed / per_family:.0%}")
        for sv in survivors:
            log(f"    SURVIVED  {sv}")
    total, dead = sum(r[1] for r in rows), sum(r[2] for r in rows)
    log(f"{'all families':20} mutants {total:>3}   killed {dead:>3}   kill rate {dead / total:.0%}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--per-family", type=int, default=40)
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    run(a.per_family, a.seed)


if __name__ == "__main__":
    main()
