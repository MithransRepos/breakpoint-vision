"""Turn graded runs into a scorecard.

    python -m vtf.report --dataset dataset --runs runs --out report

Writes report/index.html, report/REPORT.md, report/results.csv and charts.

Statistics used:
  * Per-family accuracy is the mean over all variants, with a 95% interval from
    a bootstrap that resamples whole base scenes (variants of one scene are not
    independent, so they are kept together).
  * Per-level cells use Wilson 95% intervals.
  * "Gain from seeing" = accuracy with the image minus accuracy without it.
  * "Consistent" = share of base scenes where every variant got the same verdict.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import random
import shutil
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .dataset import load  # noqa: E402
from .families import FAMILIES  # noqa: E402
from .grading import grade  # noqa: E402

COLOURS = ["#4f8cff", "#ff8a4c", "#2fd58a", "#b38cff", "#ffc043", "#ff6fa3"]
# The chart is drawn for the scorecard's black page: card-grey panels, white text, soft grid.
CHART_STYLE = {
    "figure.facecolor": "#000000", "savefig.facecolor": "#000000", "axes.facecolor": "#181818",
    "axes.edgecolor": "#2a2a2a", "axes.labelcolor": "#999999", "axes.titlecolor": "#ffffff",
    "text.color": "#ffffff", "xtick.color": "#999999", "ytick.color": "#999999", "grid.color": "#ffffff",
    "legend.facecolor": "#1f1f1f", "legend.edgecolor": "#2a2a2a", "legend.labelcolor": "#ffffff",
}


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def cluster_ci(groups: dict, reps=1000, seed=0):
    """Bootstrap 95% interval for mean accuracy, resampling whole base scenes."""
    keys = sorted(groups)
    if not keys:
        return (0.0, 1.0)
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        tot = n = 0
        for k in rng.choices(keys, k=len(keys)):
            tot += sum(groups[k])
            n += len(groups[k])
        means.append(tot / n)
    means.sort()
    return (means[int(0.025 * reps)], means[int(0.975 * reps) - 1])


def pct(x):
    return f"{100 * x:.0f}%"


def analyse(dataset: Path, runs: Path):
    items = {it.id: it for it in load(dataset)}
    models = []
    for d in sorted(p for p in runs.iterdir() if (p / "responses.jsonl").exists()):
        meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else dict(model=d.name)
        rs = [json.loads(line) for line in open(d / "responses.jsonl")]
        # keep only replies given for the exact image now in the dataset, and grade them afresh
        rs = [r for r in rs if r["item_id"] in items and r.get("sha256") == items[r["item_id"]].sha256]
        for r in rs:
            it = items[r["item_id"]]
            r.update(grade(it.answer_type, it.answer, it.tolerance, r["response"]))
        adaptive = json.loads((d / "adaptive.json").read_text()) if (d / "adaptive.json").exists() else None
        fams = {}
        for fam in FAMILIES:
            img = [r for r in rs if r["mode"] == "image" and items[r["item_id"]].family == fam]
            if not img:
                continue
            blind = [r for r in rs if r["mode"] == "blind" and items[r["item_id"]].family == fam]
            groups = defaultdict(list)
            for r in img:
                groups[items[r["item_id"]].base_id].append(r["correct"])
            levels = defaultdict(lambda: [0, 0, defaultdict(list), 0.0])
            for r in img:
                it = items[r["item_id"]]
                c = levels[it.level]
                c[0] += r["correct"]
                c[1] += 1
                c[2][it.base_id].append(r["correct"])
                c[3] += it.chance
            expected = sum(1 for it in items.values() if it.family == fam)
            full = [g for g in groups.values() if len(g) > 1]
            acc = sum(r["correct"] for r in img) / len(img)
            bacc = sum(r["correct"] for r in blind) / len(blind) if blind else None
            fams[fam] = dict(
                n=len(img), missing=expected - len(img), scenes=len(groups), acc=acc, ci=cluster_ci(groups),
                blind=bacc, blind_n=len(blind),
                chance=sum(items[r["item_id"]].chance for r in img) / len(img),
                gain=(acc - bacc) if bacc is not None else None,
                parse_fail=sum(not r["parse_ok"] for r in img) / len(img),
                off_format=sum(not r["on_format"] for r in img) / len(img),
                consistent=(sum(len(set(g)) == 1 for g in full) / len(full)) if full else None,
                all_variants=(sum(all(g) for g in full) / len(full)) if full else None,
                levels={lv: dict(k=k, n=n, acc=k / n, ci=cluster_ci(g), chance=ch / n)
                        for lv, (k, n, g, ch) in sorted(levels.items())},
                failures=[r for r in img if not r["correct"]][:200])
        models.append(dict(name=meta["model"], simulated=meta.get("simulated", False), families=fams,
                           adaptive=adaptive, responses=rs))
    return items, models


def chart_levels(models, out: Path):
    with plt.rc_context(CHART_STYLE):
        fams = [f for f in FAMILIES if any(f in m["families"] for m in models)]
        fig, axes = plt.subplots(2, 4, figsize=(17, 7), sharey=True)
        for ax, fam in zip(axes.flat, fams):
            chance = {}
            for i, m in enumerate(models):
                f = m["families"].get(fam)
                if not f:
                    continue
                lv = sorted(f["levels"])
                acc = [f["levels"][x]["acc"] for x in lv]
                lo = [f["levels"][x]["ci"][0] for x in lv]
                hi = [f["levels"][x]["ci"][1] for x in lv]
                ax.plot(lv, acc, marker="o", color=COLOURS[i % 6], label=m["name"], linewidth=2)
                ax.fill_between(lv, lo, hi, color=COLOURS[i % 6], alpha=0.16)
                chance.update({x: f["levels"][x]["chance"] for x in lv})
            if chance:
                cl = sorted(chance)
                ax.plot(cl, [chance[x] for x in cl], color="#999", linestyle="--", linewidth=1)
                ax.text(cl[-1], chance[cl[-1]] + 0.03, "chance", color="#999", fontsize=8, ha="right")
            ax.set_title(FAMILIES[fam].title, fontsize=11)
            ax.set_ylim(-0.03, 1.03)
            ax.set_xlabel("difficulty level")
            ax.set_xticks(sorted(chance) or [1])
            ax.grid(alpha=0.1)
        for ax in axes.flat[len(fams):]:
            ax.axis("off")
        axes[0][0].set_ylabel("accuracy")
        axes[1][0].set_ylabel("accuracy")
        axes[0][0].legend(fontsize=8, loc="lower left")
        fig.suptitle("Accuracy by difficulty level (shaded: 95% interval, resampling whole scenes)", fontsize=13)
        fig.tight_layout()
        fig.savefig(out / "accuracy_by_level.png", dpi=110)
        plt.close(fig)


def write_csv(items, models, out: Path):
    with open(out / "results.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow("model family level variant base_id item_id mode answer parsed correct parse_ok on_format".split())
        for m in models:
            for r in m["responses"]:
                it = items[r["item_id"]]
                w.writerow([m["name"], it.family, it.level, it.variant, it.base_id, it.id, r["mode"],
                            it.answer, r["parsed"], int(r["correct"]), int(r["parse_ok"]), int(r["on_format"])])


def table_rows(models):
    rows = []
    for m in models:
        for fam, f in m["families"].items():
            rows.append([
                m["name"], FAMILIES[fam].title, str(f["n"]) + (f" ({f['missing']} missing)" if f["missing"] else ""),
                f"{pct(f['acc'])} ({pct(f['ci'][0])}–{pct(f['ci'][1])})",
                pct(f["blind"]) if f["blind"] is not None else "–", pct(f["chance"]),
                (f"{100 * f['gain']:+.0f} pts" if f["gain"] is not None else "–"),
                pct(f["all_variants"]) if f["all_variants"] is not None else "–",
                pct(f["consistent"]) if f["consistent"] is not None else "–",
                pct(f["parse_fail"])])
    return rows


OVERALL_HEAD = ["Model", "Correct with the picture", "Correct with no picture"]
OVERALL_TEXT = ("Every item counts once, all tasks together. The tasks differ a lot, so read this "
                "next to the per-task table below, not instead of it.")


def overall_rows(models):
    """One row per model: share correct over every graded item, with and without the picture."""
    rows = []
    for m in models:
        cell = []
        for mode in ("image", "blind"):
            rs = [r for r in m["responses"] if r["mode"] == mode]
            k = sum(r["correct"] for r in rs)
            cell.append(f"{100 * k / len(rs):.1f}% ({k} of {len(rs)})" if rs else "–")
        rows.append([m["name"], *cell])
    return rows


def prior_rows(items, models):
    """Memory versus seeing: on changed layouts, how often is the usual value given?"""
    rows = []
    for m in models:
        rs = [r for r in m["responses"] if r["mode"] == "image" and items[r["item_id"]].family == "prior_conflict"]
        ctrl = [r for r in rs if items[r["item_id"]].level == 1]
        chg = [r for r in rs if items[r["item_id"]].level > 1]
        if not chg or not ctrl:
            continue
        usual = sum(r["parsed"] == str(items[r["item_id"]].scene["layout"]["usual"]) for r in chg)
        wrong = sum(not r["correct"] for r in chg)
        rows.append([m["name"], f"{pct(sum(r['correct'] for r in ctrl) / len(ctrl))} of {len(ctrl)}",
                     f"{pct(sum(r['correct'] for r in chg) / len(chg))} of {len(chg)}",
                     f"{usual} of {wrong}" if wrong else "no wrong answers"])
    return rows


PRIOR_HEAD = ["Model", "Usual layout (control)", "Changed layout", "Wrong answers that gave the usual value"]
PRIOR_TEXT = ("Familiar objects drawn with one thing changed: a chessboard with 9 columns, a star with 6 points, a clock with 13 marks. "
              "A model that answers from memory gives the usual value instead of counting.")

HEAD = ["Model", "Task", "Items graded", "Accuracy (95% interval)", "No image", "Chance", "Gain from seeing",
        "Scenes with every variant right", "Scenes with the same verdict on every variant", "Unparseable"]


def gauge_rows(items, models):
    """Tolerance sensitivity for gauge reading: strict scoring versus within 5% of the scale."""
    rows = []
    for m in models:
        rs = [r for r in m["responses"] if r["mode"] == "image" and items[r["item_id"]].family == "gauge_read"]
        if not rs:
            continue
        loose = 0
        for r in rs:
            it = items[r["item_id"]]
            span = it.scene["layout"]["vmax"] - it.scene["layout"]["vmin"]
            loose += grade("number", it.answer, 0.05 * span, r["response"])["correct"]
        rows.append([m["name"], f"{pct(sum(r['correct'] for r in rs) / len(rs))} of {len(rs)}", f"{pct(loose / len(rs))} of {len(rs)}"])
    return rows


GAUGE_HEAD = ["Model", "Strict (within 1 to 1.5% of the scale)", "Lenient (within 5% of the scale)"]


def adaptive_rows(models):
    rows = []
    for m in models:
        if not m["adaptive"]:
            continue
        for r in m["adaptive"]["results"]:
            if r.get("breaking_point") is None:
                top = "search failed (API errors)"
            else:
                top = f"level {r['breaking_point']} of {r['max_level']}" + (" (never failed)" if r.get("reached_top") else "")
            rows.append([m["name"], FAMILIES[r["family"]].title, top,
                         "  ".join(f"L{t['level']}: {t['correct']}/{t['asked']}" for t in r["trace"])])
    return rows


ADAPT_HEAD = ["Model", "Task", "Highest level passed", "Correct answers per level climbed"]
ADAPT_TEXT = ("Each model climbs the difficulty ladder on freshly generated items, 8 per level. A level is passed at 60% correct and at least "
              "25 points above chance. The climb stops after two failed levels in a row. With 8 items per level this is a coarse estimate.")


def write_md(items, models, ver, out: Path, sim_note):
    L = ["# Breakpoint: scorecard", ""]
    if sim_note:
        L += [f"> {sim_note}", ""]
    L += ["## Overall", "", OVERALL_TEXT, "", "| " + " | ".join(OVERALL_HEAD) + " |", "|" + "---|" * len(OVERALL_HEAD)]
    L += [f"| {r[0]} | **{r[1]}** | {r[2]} |" for r in overall_rows(models)]
    L += ["", "## Results by model and task", "", "| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)]
    L += ["| " + " | ".join(r) + " |" for r in table_rows(models)]
    if adaptive_rows(models):
        L += ["", "## Breaking point (adaptive search)", "", ADAPT_TEXT, "", "| " + " | ".join(ADAPT_HEAD) + " |", "|" + "---|" * len(ADAPT_HEAD)]
        L += ["| " + " | ".join(r) + " |" for r in adaptive_rows(models)]
    if gauge_rows(items, models):
        L += ["", "## Gauge reading: how strict is the scoring?", "", "| " + " | ".join(GAUGE_HEAD) + " |", "|" + "---|" * len(GAUGE_HEAD)]
        L += ["| " + " | ".join(r) + " |" for r in gauge_rows(items, models)]
    if prior_rows(items, models):
        L += ["", "## Memory versus seeing", "", PRIOR_TEXT, "", "| " + " | ".join(PRIOR_HEAD) + " |", "|" + "---|" * len(PRIOR_HEAD)]
        L += ["| " + " | ".join(r) + " |" for r in prior_rows(items, models)]
    L += ["", "![Accuracy by level](accuracy_by_level.png)", "", "## Dataset validation", "",
          f"Seed {ver['seed']}, {ver['total_items']} items, fingerprint `{ver['manifest_sha256'][:16]}`.", "",
          "| Task | Base scenes | Items | Candidates rejected | Pixel re-check agrees | Distinct answers | Most common answer |", "|---|---|---|---|---|---|---|"]
    for fam, r in ver["families"].items():
        L.append(f"| {FAMILIES[fam].title} | {r['base_scenes']} | {r['items']} | {r['candidates_rejected']} | "
                 f"{r['pixel_agreement']}/{r['pixel_checks']} | {r['distinct_answers']} | {pct(r['most_common_answer_share'])} of scenes |")
    (out / "REPORT.md").write_text("\n".join(L) + "\n")


# Same look as the live app (public/style.css). Kept inline so the page works as a single file opened
# from disk: no scripts, nothing fetched from another site. The Sora files sit next to the report on the
# site (../fonts/); where they are missing the page falls back to the system font.
CSS = "".join(
    f'@font-face{{font-family:Sora;font-weight:{w};font-display:swap;src:url(../fonts/Sora_{w}{n}.ttf) format("truetype")}}\n'
    for w, n in ((400, "Regular"), (500, "Medium"), (600, "SemiBold"), (700, "Bold"), (800, "ExtraBold"))
) + """:root{--bg:#000;--card:#181818;--raised:#1f1f1f;--border:#2a2a2a;--border-soft:rgba(255,255,255,.12);
--text:#fff;--muted:#999;--teal:#00ffc8;--teal-glow:rgba(0,255,200,.3);--red:#ff5a45;--green:#2fd58a;--yellow:#ffc043;
--r-sm:4px;--r-md:8px;--r-xl:12px}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--text);font:400 15px/1.5 Sora,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--teal);text-decoration:none}a:hover{text-decoration:underline}
h1,h2,p{margin:0}
.top{position:sticky;top:0;z-index:5;display:flex;justify-content:space-between;align-items:center;gap:16px;padding:14px 24px;
background:rgba(0,0,0,.78);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px);border-bottom:1px solid var(--border-soft)}
.brand{font-weight:800;letter-spacing:3px;font-size:14px;display:flex;align-items:center;gap:10px;color:var(--text)}
.brand:hover{text-decoration:none}
.dot{width:10px;height:10px;border-radius:50%;background:var(--teal);box-shadow:0 0 14px var(--teal-glow)}
.top nav{display:flex;gap:20px;flex-wrap:wrap;align-items:center;font-size:13px;font-weight:500}
.top nav a{color:var(--muted)}.top nav a:hover{color:var(--text);text-decoration:none}
.top nav a.app{color:#000;background:var(--teal);font-weight:700;padding:6px 14px;border-radius:var(--r-sm)}
.top nav a.app:hover{color:#000;box-shadow:0 0 22px var(--teal-glow)}
a:focus-visible{outline:2px solid var(--teal);outline-offset:2px}
main{max-width:1180px;margin:0 auto;padding:0 24px 72px}
.hero{padding:56px 0 8px}
h1{font-size:clamp(30px,5vw,48px);line-height:1.05;font-weight:800;letter-spacing:-1.2px;margin-bottom:16px}
.accent{color:var(--teal);text-shadow:0 0 34px var(--teal-glow)}
h2{font-size:22px;font-weight:700;letter-spacing:-.4px;margin:48px 0 10px;scroll-margin-top:70px}
p{max-width:860px;margin-top:10px}.muted{color:var(--muted);font-size:14px}
code{font:13px ui-monospace,Menlo,monospace;color:#cbcbcb;background:#0d0d0d;border:1px solid var(--border);border-radius:var(--r-sm);padding:1px 6px}
.note{background:rgba(255,192,67,.1);border:1px solid var(--yellow);border-radius:var(--r-sm);padding:12px 14px;margin-top:18px;font-size:14px}
.tbl{background:var(--card);border:1px solid var(--border);border-radius:var(--r-md);overflow-x:auto;margin-top:16px}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}table.wide td{white-space:nowrap}
th,td{padding:11px 14px;text-align:left;vertical-align:top;border-bottom:1px solid var(--border)}
th{font-size:11px;font-weight:500;letter-spacing:.8px;text-transform:uppercase;color:var(--muted);background:var(--raised);vertical-align:bottom}
tr:last-child td{border-bottom:0}tr:hover td{background:rgba(255,255,255,.03)}
td:first-child{font-weight:600;white-space:nowrap}td b{color:var(--teal);font-weight:700}
.chart{display:block;width:100%;height:auto;margin-top:16px;border:1px solid var(--border);border-radius:var(--r-xl)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px;margin-top:16px}
.item{background:var(--card);border:1px solid var(--border);border-radius:var(--r-md);padding:12px;font-size:13px;color:var(--muted);min-width:0;overflow-wrap:anywhere}
.item img{display:block;width:100%;height:auto;background:#fff;border:1px solid var(--border);border-radius:var(--r-sm);margin-bottom:12px}
.cap{font-size:11px;font-weight:500;letter-spacing:.8px;text-transform:uppercase}.cap b{color:var(--teal);font-weight:700}
.q{color:var(--text);margin:6px 0}
.ok{color:var(--green);font-weight:700}.bad{color:var(--red);font-weight:700}
@media (max-width:760px){.top nav a:not(.app){display:none}.hero{padding-top:36px}th,td{padding:9px 10px}}"""


def write_html(items, models, ver, dataset: Path, out: Path, sim_note):
    e = html.escape
    samples = out / "samples"
    shutil.rmtree(samples, ignore_errors=True)
    samples.mkdir()
    nav = []

    def img(it):
        dst = samples / Path(it.image).name
        shutil.copy(dataset / it.image, dst)
        return f"samples/{dst.name}"

    def h2(title, label=None):
        """Section heading; with a label it also gets a link in the top bar."""
        if not label:
            return f"<h2>{e(title)}</h2>"
        nav.append(f'<a href="#s{len(nav) + 1}">{e(label)}</a>')
        return f'<h2 id="s{len(nav)}">{e(title)}</h2>'

    def table(head, rows, bold=()):
        def cell(i, c):
            return f"<td><b>{e(c)}</b></td>" if i in bold else f"<td>{e(c)}</td>"
        wide = ' class="wide"' if len(head) > 7 else ""
        return (f'<div class="tbl"><table{wide}><tr>' + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr>" +
                "".join("<tr>" + "".join(cell(i, c) for i, c in enumerate(r)) + "</tr>" for r in rows) + "</table></div>")

    def item(it, caption, verdict):
        return (f'<div class="item"><img src="{img(it)}" alt="" loading="lazy"><div class="cap"><b>{e(FAMILIES[it.family].title)}</b>'
                f' · {caption}</div><div class="q">{e(it.question.split(chr(10))[0])}</div><div>{verdict}</div></div>')

    H = ['<header class="hero"><h1>Breakpoint: <span class="accent">scorecard</span></h1>',
         f'<p class="muted">{ver["total_items"]} items · {len(ver["families"])} task families · seed {ver["seed"]} · '
         f'dataset fingerprint <code>{ver["manifest_sha256"][:16]}</code></p></header>']
    if sim_note:
        H.append(f'<div class="note">{e(sim_note)}</div>')
    H += [h2("Overall", "Overall"), f"<p>{e(OVERALL_TEXT)}</p>", table(OVERALL_HEAD, overall_rows(models), bold=(1,)),
          h2("Results by model and task", "By task"), table(HEAD, table_rows(models)),
          '<p class="muted">Accuracy interval: bootstrap over base scenes. “No image” is the same model answering the question with '
          "no picture; “Gain from seeing” is the difference. “Consistent” is the share of scenes where the restyled, reworded "
          "and mirrored versions all got the same verdict, right or wrong. The reworded variant uses the same image as the base with a different question.</p>"]
    if adaptive_rows(models):
        H += [h2("Breaking point (adaptive search)", "Breaking point"), f"<p>{e(ADAPT_TEXT)}</p>", table(ADAPT_HEAD, adaptive_rows(models))]
    if gauge_rows(items, models):
        H += [h2("Gauge reading: how strict is the scoring?"), table(GAUGE_HEAD, gauge_rows(items, models))]
    if prior_rows(items, models):
        H += [h2("Memory versus seeing"), f"<p>{e(PRIOR_TEXT)}</p>", table(PRIOR_HEAD, prior_rows(items, models))]
    H += [h2("Accuracy by difficulty level", "Chart"),
          '<img class="chart" src="accuracy_by_level.png" alt="Accuracy by difficulty level, one panel per task">']

    H += [h2("Dataset validation", "Validation"),
          "<p>Every image was checked by a second program that works the answer out again from the pixels alone. "
          "Candidates where the two disagreed were discarded before the dataset was written.</p>",
          table(["Task", "Base scenes", "Items", "Candidates rejected", "Pixel re-check agrees", "Distinct answers", "Most common answer"],
                [[FAMILIES[f].title, str(r["base_scenes"]), str(r["items"]), str(r["candidates_rejected"]),
                  f"{r['pixel_agreement']}/{r['pixel_checks']}", str(r["distinct_answers"]),
                  f"{pct(r['most_common_answer_share'])} of scenes"] for f, r in ver["families"].items()])]

    H.append(h2("Sample tasks (one per family, easy and hard)", "Samples") + '<div class="grid">')
    for fam in ver["families"]:
        base = [it for it in items.values() if it.family == fam and it.variant == "base"]
        lv = sorted({it.level for it in base})
        for level in (lv[0], lv[-1]):
            it = next(i for i in base if i.level == level)
            H.append(item(it, f"level {level}", f'Answer: <span class="ok">{e(it.answer)}</span>'))
    H.append("</div>")

    first = True
    for m in models:
        fails = []
        for fam, f in m["families"].items():
            fails += f["failures"][:2]
        if not fails:
            continue
        H.append(h2(f"Example failures: {m['name']}", "Failures" if first else None) + '<div class="grid">')
        first = False
        for r in fails:
            it = items[r["item_id"]]
            H.append(item(it, f"level {it.level} · {e(it.variant)}", f'Expected <span class="ok">{e(it.answer)}</span>, '
                          f'model said <span class="bad">{e(str(r["parsed"]))}</span>'))
        H.append("</div>")
    page = ['<!doctype html>', '<html lang="en">', '<head>', '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">', '<title>Breakpoint scorecard</title>',
            '<link rel="icon" href="../favicon.svg" type="image/svg+xml">',
            f"<style>{CSS}</style>", "</head>", "<body>",
            '<div class="top"><a class="brand" href="/"><span class="dot"></span>BREAKPOINT</a><nav>' + "".join(nav) +
            '<a class="app" href="/">Live app</a></nav></div>', "<main>", *H, "</main>", "</body>", "</html>"]
    (out / "index.html").write_text("\n".join(page) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default="dataset")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--out", default="report")
    a = ap.parse_args()
    dataset, out = Path(a.dataset), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    items, models = analyse(dataset, Path(a.runs))
    if not models:
        raise SystemExit("no runs found; run `python -m vtf.evaluate` first")
    ver = json.loads((dataset / "verification.json").read_text())
    sims = [m["name"] for m in models if m["simulated"]]
    sim_note = (f"{', '.join(sims)} are built-in simulated stand-ins used to test the pipeline offline. "
                "Their numbers are not measurements of any real model.") if sims else ""
    chart_levels(models, out)
    write_csv(items, models, out)
    write_md(items, models, ver, out, sim_note)
    write_html(items, models, ver, dataset, out, sim_note)
    for r in table_rows(models):
        print(f"{r[0]:22} {r[1]:30} acc {r[3]:18} no-image {r[4]:>4}  chance {r[5]:>4}")
    print(f"report written to {out}/index.html")


if __name__ == "__main__":
    main()
