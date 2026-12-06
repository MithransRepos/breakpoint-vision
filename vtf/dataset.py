"""Build a dataset: generate scenes, render variants, verify each from pixels.

    python -m vtf.dataset --out dataset --seed 2026 --levels 6 --per-level 5

The same command with the same arguments always writes byte-identical images
(the manifest stores a SHA-256 per image so this can be checked).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

from PIL import ImageOps

from .core import STYLES, VARIANTS, Item, derive_seed, flatten, rng_for
from .families import FAMILIES, Reject, question_text
from .verify import agrees, verify_image

MAX_ATTEMPTS = 40


def make_scene(family: str, level: int, master: int, stream: str, index: int):
    """Sample one verified base scene. Returns (scene, seed, rejected_attempts).

    A candidate is rejected when the generator's own ambiguity filter fires or
    when the pixel verifier disagrees with the intended answer; the next
    attempt uses the next seed in a deterministic sequence.
    """
    fam = FAMILIES[family]
    rejects = []
    for attempt in range(MAX_ATTEMPTS):
        seed = derive_seed(master, stream, family, level, index, attempt)
        rng = rng_for(master, stream, family, level, index, attempt)
        try:
            scene = fam.build(rng, level)
        except Reject as e:
            rejects.append(f"filter: {e}")
            continue
        bad = None
        for variant in VARIANTS:                 # every variant must pass, or the whole scene is dropped
            if variant == "mirror" and not fam.mirror_safe:
                continue
            img, _, style_name = render_variant(family, scene, variant)
            got = verify_image(family, img, scene["layout"], style_name)
            if not agrees(family, got, scene["answer"], scene["layout"]):
                bad = f"verifier said {got}, generator said {scene['answer']} ({variant})"
                break
        if bad:
            rejects.append(bad)
            continue
        return scene, seed, rejects
    raise RuntimeError(f"{family} level {level}: no valid scene in {MAX_ATTEMPTS} attempts")


def render_variant(family: str, scene: dict, variant: str):
    fam = FAMILIES[family]
    style_name = "restyle" if variant == "restyle" else "base"
    img = fam.render(scene, STYLES[style_name])
    if variant == "mirror":
        img = ImageOps.mirror(img)
    q = question_text(fam, scene, 1 if variant == "rephrase" else 0)
    return img, q, style_name


def png_bytes(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


def make_items(family: str, level: int, master: int, stream: str, index: int, out: Path, variants=VARIANTS):
    """Create the base item and its variants on disk. Returns (items, rejects, checks)."""
    fam = FAMILIES[family]
    scene, seed, rejects = make_scene(family, level, master, stream, index)
    base_id = f"{family}-L{level:02d}-{index:03d}" + ("" if stream == "fixed" else f"-{stream}")
    items, checks = [], []
    for variant in variants:
        if variant == "mirror" and not fam.mirror_safe:
            continue
        img, q, style_name = render_variant(family, scene, variant)
        got = verify_image(family, img, scene["layout"], style_name, mirrored=(variant == "mirror"))
        ok = agrees(family, got, scene["answer"], scene["layout"])
        checks.append(dict(id=f"{base_id}-{variant}", verified=got, answer=scene["answer"], agree=ok))
        data = png_bytes(flatten(img, STYLES[style_name]))   # verified with tags, shipped without
        rel = f"images/{base_id}-{variant}.png"
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(data)
        items.append(Item(
            id=f"{base_id}-{variant}", family=family, level=level, variant=variant, base_id=base_id,
            seed=seed, question=q, answer=scene["answer"], answer_type=fam.answer_type,
            tolerance=scene["tolerance"], chance=round(scene["chance"], 5), image=rel,
            sha256=hashlib.sha256(data).hexdigest(), scene=scene))
    return items, rejects, checks


def build(out: Path, master: int, levels: int, per_level: int, families=None):
    out.mkdir(parents=True, exist_ok=True)
    items, report = [], dict(seed=master, levels=levels, per_level=per_level, families={})
    for family in (families or FAMILIES):
        fam = FAMILIES[family]
        n_reject, reasons, n_check, n_agree = 0, Counter(), 0, 0
        answers = Counter()
        for level in range(1, min(levels, fam.max_level) + 1):
            for index in range(per_level * getattr(fam, "scene_multiplier", 1)):
                its, rejects, checks = make_items(family, level, master, "fixed", index, out)
                items += its
                n_reject += len(rejects)
                reasons.update(r.split(":")[0].split(" said")[0] for r in rejects)
                n_check += len(checks)
                n_agree += sum(c["agree"] for c in checks)
                answers[its[0].answer] += 1
        report["families"][family] = dict(
            base_scenes=sum(1 for i in items if i.family == family and i.variant == "base"),
            items=sum(1 for i in items if i.family == family),
            candidates_rejected=n_reject, reject_reasons=dict(reasons),
            pixel_checks=n_check, pixel_agreement=n_agree,
            distinct_answers=len(answers), most_common_answer_share=round(max(answers.values()) / sum(answers.values()), 3))
    with open(out / "manifest.jsonl", "w") as f:
        for it in items:
            f.write(json.dumps(it.to_json()) + "\n")
    report["total_items"] = len(items)
    report["manifest_sha256"] = hashlib.sha256("".join(i.sha256 for i in items).encode()).hexdigest()
    (out / "verification.json").write_text(json.dumps(report, indent=2))
    return items, report


def load(out: Path):
    return [Item.from_json(json.loads(line)) for line in open(out / "manifest.jsonl")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="dataset")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--levels", type=int, default=6)
    ap.add_argument("--per-level", type=int, default=5)
    ap.add_argument("--families", nargs="*")
    a = ap.parse_args()
    items, rep = build(Path(a.out), a.seed, a.levels, a.per_level, a.families)
    print(f"{len(items)} items written to {a.out}/  (seed {a.seed})")
    print(f"{'family':20} {'scenes':>6} {'items':>6} {'rejected':>9} {'pixel checks agree':>20}")
    for name, r in rep["families"].items():
        print(f"{name:20} {r['base_scenes']:>6} {r['items']:>6} {r['candidates_rejected']:>9} {r['pixel_agreement']:>10}/{r['pixel_checks']}")
    print("manifest fingerprint:", rep["manifest_sha256"][:16])


if __name__ == "__main__":
    main()
