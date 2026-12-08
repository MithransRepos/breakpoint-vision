"""The seven task families.

Each family has three pure functions:
    build(rng, level)      -> scene dict  {geom, layout, answer, chance, tolerance}
    render(scene, style)   -> PIL image
    question(scene, k)     -> question text (k selects a paraphrase)

`geom` holds the full geometry (it implies the answer). `layout` holds only what
a reader of the image is also told (label names, where the axis is) and is the
only part the pixel verifier is allowed to see.

Difficulty is one integer `level` >= 1 per family, and is open-ended: the
parameters are formulas of the level, so the adaptive search can keep going
past the levels in the fixed dataset.
"""
from __future__ import annotations

import math
import string

from PIL import Image, ImageDraw

from .core import ANSWER_SUFFIX, H, W, font, tag


class Reject(Exception):
    """Raised by build() when a sampled scene is ambiguous or degenerate."""


def _canvas(style):
    img = Image.new("RGB", (W, H), style["bg"])
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # no anti-aliasing: every pixel is an exact, known colour
    return img, d


def _text(d, xy, s, style, size=22, anchor="mm"):
    d.text(xy, s, fill=style["text"], font=font(size), anchor=anchor)


# --------------------------------------------------------------------------
# 1. Overlapping circles: how many circles?
# Weakness targeted: counting overlapping shapes (accuracy falls as count grows).
# --------------------------------------------------------------------------
class CircleCount:
    name = "circle_count"
    title = "Count overlapping circles"
    answer_type = "int"
    mirror_safe = True
    max_level = 12
    fmt = "<whole number>"
    phrasings = (
        "How many circles are in this image?",
        "Count the circles drawn in the picture. What is the total?",
    )

    def level_note(self, level):
        return f"{2 * level + 1} to {2 * level + 3} overlapping circles, drawn smaller and closer together as the level rises."

    def build(self, rng, level):
        lo, hi = 2 * level + 1, 2 * level + 3
        n = rng.randint(lo, hi)                      # answer chosen first, uniformly
        r = max(26, 84 - 6 * level)
        m = r + 14
        cs = [(rng.uniform(m + 120, W - m - 120), rng.uniform(m + 120, H - m - 120))]
        tries = 0
        while len(cs) < n:
            tries += 1
            if tries > 5000:
                raise Reject("could not place circles")
            px, py = rng.choice(cs)
            dist, ang = rng.uniform(0.5 * r, 1.6 * r), rng.uniform(0, 2 * math.pi)
            x, y = px + dist * math.cos(ang), py + dist * math.sin(ang)
            if not (m <= x <= W - m and m <= y <= H - m):
                continue
            # no two circles nearly coincide, so each stays individually visible
            if all(math.hypot(x - cx, y - cy) >= 0.3 * r for cx, cy in cs):
                cs.append((x, y))
        return dict(geom=dict(circles=[[round(x, 1), round(y, 1)] for x, y in cs], r=r),
                    layout={}, answer=str(n), chance=1 / (hi - lo + 1), tolerance=0)

    def render(self, scene, style):
        img, d = _canvas(style)
        r = scene["geom"]["r"]
        for i, (x, y) in enumerate(scene["geom"]["circles"]):
            d.ellipse([x - r, y - r, x + r, y + r], outline=tag(style, i), width=style["width"])
        return img


# --------------------------------------------------------------------------
# 2. Two zigzag lines: how many times do they cross?
# Weakness targeted: counting line intersections.
# --------------------------------------------------------------------------
class LineIntersections:
    name = "line_intersections"
    title = "Count line crossings"
    answer_type = "int"
    mirror_safe = True
    max_level = 10
    fmt = "<whole number>"
    phrasings = (
        "Two zigzag lines of different colours are drawn. How many times do they cross each other?",
        "Count the points where the two coloured lines intersect.",
    )

    def level_note(self, level):
        return f"Two zigzag lines of {2 * level + 1} segments each, crossing anywhere from 0 to {2 * level + 1} times."

    def build(self, rng, level):
        k = 2 * level + 1                            # segments per line
        t = rng.randint(0, k)                        # answer chosen first, uniformly
        flips = set(rng.sample(range(1, k + 1), t))
        xs = [60 + i * (W - 120) / k for i in range(k + 1)]
        dx = xs[1] - xs[0]
        sign = rng.choice((-1, 1))
        mid = rng.uniform(220, H - 220)
        a, b = [], []
        for j, x in enumerate(xs):
            if j in flips:
                sign = -sign                         # lines swap order => exactly one crossing
            if j:
                mid = min(H - 170, max(170, mid + rng.uniform(-1.1, 1.1) * dx))
            gap = rng.uniform(44, 110)               # never closer than 44px unless crossing
            a.append([round(x, 1), round(mid + sign * gap / 2, 1)])
            b.append([round(x, 1), round(mid - sign * gap / 2, 1)])
        return dict(geom=dict(a=a, b=b), layout={}, answer=str(t), chance=1 / (k + 1), tolerance=0)

    def render(self, scene, style):
        img, d = _canvas(style)
        for pts, col in ((scene["geom"]["a"], style["accent"][0]), (scene["geom"]["b"], style["accent"][1])):
            d.line([tuple(p) for p in pts], fill=col, width=style["width"], joint="curve")
        return img


# --------------------------------------------------------------------------
# 3. Empty grid: how many rows and columns?
# Weakness targeted: counting rows/columns with no text cues in the cells.
# --------------------------------------------------------------------------
class GridDims:
    name = "grid_dims"
    title = "Count grid rows and columns"
    answer_type = "pair"
    mirror_safe = True
    max_level = 12
    fmt = "<rows>x<columns>   (for example 4x6)"
    phrasings = (
        "How many rows and how many columns does this grid have?",
        "Count the rows and the columns of cells in the grid shown.",
    )

    def level_note(self, level):
        lo, hi = 2 * level + 1, 2 * level + 3
        return f"A grid with {lo} to {hi} rows and {lo} to {hi} columns."

    def build(self, rng, level):
        lo, hi = 2 * level + 1, 2 * level + 3
        rows, cols = rng.randint(lo, hi), rng.randint(lo, hi)
        cw = max(12, int(rng.uniform(0.7, 1.0) * 600 / cols))
        ch = max(12, int(rng.uniform(0.7, 1.0) * 600 / rows))
        x0 = (W - cw * cols) // 2 + rng.randint(-20, 20)
        y0 = (H - ch * rows) // 2 + rng.randint(-20, 20)
        return dict(geom=dict(rows=rows, cols=cols, cw=cw, ch=ch, x0=x0, y0=y0), layout={},
                    answer=f"{rows}x{cols}", chance=1 / (hi - lo + 1) ** 2, tolerance=0)

    def render(self, scene, style):
        img, d = _canvas(style)
        g = scene["geom"]
        x1, y1 = g["x0"] + g["cw"] * g["cols"], g["y0"] + g["ch"] * g["rows"]
        w = 2
        for i in range(g["rows"] + 1):
            y = g["y0"] + i * g["ch"]
            d.rectangle([g["x0"], y, x1 + w - 1, y + w - 1], fill=style["ink"])
        for j in range(g["cols"] + 1):
            x = g["x0"] + j * g["cw"]
            d.rectangle([x, g["y0"], x + w - 1, y1 + w - 1], fill=style["ink"])
        return img


# --------------------------------------------------------------------------
# 4. Bar chart with no value labels: which bar is tallest / shortest?
# Weakness targeted: visual comparison in charts when the text gives nothing away.
# Difficulty: more bars, and a shrinking margin between the winner and runner-up.
# --------------------------------------------------------------------------
class BarChart:
    name = "bar_chart"
    title = "Compare bars in a chart"
    answer_type = "label"
    mirror_safe = False
    max_level = 12
    fmt = "<the bar's letter>"
    PLOT = (80, 70, 680, 610)  # x0, y0, x1, y1

    def level_note(self, level):
        gap = 100 * max(0.012, 0.22 * 0.65 ** (level - 1))
        return (f"{2 * level + 2} bars with no value labels. The winning bar differs from the runner-up by about "
                f"{gap:.0f}% of the chart height." if gap >= 2 else
                f"{2 * level + 2} bars with no value labels. The winning bar differs from the runner-up by about {gap:.1f}% of the chart height.")

    def build(self, rng, level):
        n = 2 * level + 2
        margin = max(0.012, 0.22 * 0.65 ** (level - 1))   # gap between winner and runner-up
        kind = rng.choice(("tallest", "shortest"))
        labels = rng.sample(string.ascii_uppercase, n)    # random letters: no A-B-C order prior
        if kind == "tallest":
            best = rng.uniform(0.6, 0.95)
            second = best - margin * rng.uniform(1.0, 1.3)
            rest = [rng.uniform(0.12, second) for _ in range(n - 2)]
        else:
            best = rng.uniform(0.12, 0.4)
            second = best + margin * rng.uniform(1.0, 1.3)
            rest = [rng.uniform(second, 0.95) for _ in range(n - 2)]
        vals = [second] + rest
        rng.shuffle(vals)
        pos = rng.randrange(n)                            # winner's position is uniform
        vals.insert(pos, best)
        return dict(geom=dict(values=[round(v, 4) for v in vals]),
                    layout=dict(labels=labels, kind=kind),
                    answer=labels[pos], chance=1 / n, tolerance=0)

    def render(self, scene, style):
        img, d = _canvas(style)
        x0, y0, x1, y1 = self.PLOT
        vals, labels = scene["geom"]["values"], scene["layout"]["labels"]
        for i in range(1, 6):
            y = y1 - i * (y1 - y0) // 5
            d.line([x0, y, x1, y], fill=style["grid"], width=1)
        slot = (x1 - x0) / len(vals)
        bw = max(6, int(slot * 0.66))
        for i, v in enumerate(vals):
            cx = x0 + slot * (i + 0.5)
            hpx = round(v * (y1 - y0))
            d.rectangle([cx - bw // 2, y1 - hpx, cx - bw // 2 + bw - 1, y1 - 1], fill=style["fill"])
            _text(d, (cx, y1 + 26), labels[i], style, size=int(min(24, max(13, slot * 0.7))))
        d.line([x0, y1, x1, y1], fill=style["text"], width=2)
        return img

    def question(self, scene, k):
        kind = scene["layout"]["kind"]
        return (f"Which bar in this chart is the {kind}?",
                f"Look at the bar chart. Give the letter under the {kind} bar.")[k]


# --------------------------------------------------------------------------
# 5. Analogue gauge: what value does the needle point to?
# Weakness targeted: mapping a pointer onto a tick scale (models read the units
# and labels fine and still get the value wrong).
# --------------------------------------------------------------------------
class GaugeRead:
    name = "gauge_read"
    title = "Read an analogue gauge"
    answer_type = "number"
    mirror_safe = False
    max_level = 6
    fmt = "<number>"
    C, R = (360, 480), 280
    phrasings = (
        "What value is the needle on this gauge pointing to? Give a number.",
        "Read the dial: what is the reading shown by the pointer?",
    )

    LEVEL_NOTES = (
        "A 0 to 100 dial with every major tick labelled. The needle points at a labelled value.",
        "A 0 to 100 dial. The needle sits on a small unlabelled tick between two labels.",
        "A 0 to 100 dial. The needle can point at any whole number, between ticks.",
        "An unfamiliar scale (for example 20 to 140) with only every other tick labelled.",
        "An unfamiliar scale with only the two end values labelled.",
        "An awkward scale (for example 15 to 95 in steps of 16) with only the end values labelled.",
    )

    def level_note(self, level):
        return self.LEVEL_NOTES[level - 1]

    def build(self, rng, level):
        # (min, max, major step, minor step)
        if level <= 3:
            vmin, vmax, major, minor = 0, 100, 10, (5, 5, 2)[level - 1]
            label_mode = "all"
            step = (10, 5, 1)[level - 1]
        elif level <= 5:
            vmin, vmax, major, minor = rng.choice([(0, 60, 10, 2), (20, 140, 20, 5), (0, 200, 25, 5), (50, 250, 50, 10)])
            label_mode, step = ("alternate" if level == 4 else "ends"), 1
        else:
            vmin, vmax, major, minor = rng.choice([(30, 170, 20, 20), (15, 95, 16, 16), (-40, 80, 24, 24)])
            label_mode, step = "ends", 1
        cands = [v for v in range(vmin, vmax + 1, step)]
        if level == 2:
            cands = [v for v in cands if v % 10]          # sits on a minor tick, not a labelled one
        if level >= 3:
            cands = [v for v in cands if (v - vmin) % major]  # never exactly on a major tick
        value = rng.choice(cands)                          # answer chosen first, uniformly
        span = vmax - vmin
        tol = 1.0 if level <= 2 else max(1.0, round(0.015 * span, 1))
        return dict(geom=dict(value=value),
                    layout=dict(vmin=vmin, vmax=vmax, major=major, minor=minor, label_mode=label_mode),
                    answer=str(value), tolerance=tol,
                    chance=(1 / len(cands)) if level <= 2 else min(1.0, (2 * tol + 1) / (span + 1)))

    @staticmethod
    def angle(v, vmin, vmax):
        return math.pi * (1 - (v - vmin) / (vmax - vmin))   # min at the left, max at the right

    def render(self, scene, style):
        img, d = _canvas(style)
        L = scene["layout"]
        (cx, cy), R = self.C, self.R
        vmin, vmax = L["vmin"], L["vmax"]
        d.arc([cx - R, cy - R, cx + R, cy + R], 180, 360, fill=style["ink"], width=3)

        def pt(v, rad):
            a = self.angle(v, vmin, vmax)
            return (cx + rad * math.cos(a), cy - rad * math.sin(a))

        v = vmin
        while v <= vmax + 1e-9:
            d.line([pt(v, R - 12), pt(v, R)], fill=style["ink"], width=1)
            v += L["minor"]
        majors, v = [], vmin
        while v <= vmax + 1e-9:
            majors.append(v)
            v += L["major"]
        for i, v in enumerate(majors):
            d.line([pt(v, R - 26), pt(v, R)], fill=style["ink"], width=3)
            show = (L["label_mode"] == "all" or (L["label_mode"] == "alternate" and i % 2 == 0))
            if show:
                _text(d, pt(v, R + 30), str(v), style, size=20)
        if L["label_mode"] == "ends":
            _text(d, pt(vmin, R + 30), str(vmin), style, size=20)
            _text(d, pt(vmax, R + 30), str(vmax), style, size=20)
        d.line([(cx, cy), pt(scene["geom"]["value"], R * 0.8)], fill=style["accent"][0], width=5)
        d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=style["ink"])
        return img


# --------------------------------------------------------------------------
# 6. Tangled paths: the path that starts at N ends at which letter?
# Weakness targeted: following a line through crossings.
# --------------------------------------------------------------------------
class PathTrace:
    name = "path_trace"
    title = "Follow a tangled path"
    answer_type = "label"
    mirror_safe = False
    max_level = 8     # beyond this, clean (unambiguous) tangles are too rare to generate
    fmt = "<the end letter>"
    X0, X1 = 90, 630
    NEAR = 10        # px: closer than this counts as touching
    MAX_MERGE = 24   # columns two paths may stay that close while crossing

    def level_note(self, level):
        return f"{level + 1} tangled paths that cross each other. The model must follow one from its start to its end."

    def build(self, rng, level):
        k = level + 1
        ys = [110 + i * 500 / (k - 1) for i in range(k)]
        for _ in range(300):
            perm = list(range(k))
            rng.shuffle(perm)        # the identity is allowed, so no end can be ruled out without looking
            amp = min(16 * level, 90)
            params = [(rng.uniform(0.4, 1) * amp, rng.uniform(1, 1 + level / 2), rng.uniform(0, 2 * math.pi)) for _ in range(k)]
            curves = [self.curve(ys[i], ys[perm[i]], *params[i]) for i in range(k)]
            if self._clean(curves):
                break
        else:
            raise Reject("could not untangle paths")
        q = rng.randrange(k)                               # which start is asked about: uniform
        letters = string.ascii_uppercase[:k]
        return dict(geom=dict(perm=perm, params=[[round(p, 4) for p in ps] for ps in params]),
                    layout=dict(ys=[round(y, 1) for y in ys], query=q, letters=letters),
                    answer=letters[perm[q]], chance=1 / k, tolerance=0)

    def curve(self, ya, yb, amp, freq, phase):
        out = []
        for x in range(self.X0, self.X1 + 1):
            t = (x - self.X0) / (self.X1 - self.X0)
            s = 3 * t * t - 2 * t ** 3
            out.append(ya + (yb - ya) * s + amp * math.sin(math.pi * t) * math.sin(2 * math.pi * freq * t + phase))
        return out

    @staticmethod
    def _clean(curves):
        """Ambiguity filter: paths must stay on the canvas and must cross cleanly
        rather than run on top of each other."""
        if any(min(c) < 40 or max(c) > H - 40 for c in curves):
            return False
        for i in range(len(curves)):
            for j in range(i + 1, len(curves)):
                d = [a - b for a, b in zip(curves[i], curves[j])]
                x = 0
                while x < len(d):
                    if abs(d[x]) >= PathTrace.NEAR:
                        x += 1
                        continue
                    start = x
                    while x < len(d) and abs(d[x]) < PathTrace.NEAR:
                        x += 1
                    if start == 0 or x == len(d):
                        return False                      # paths must be apart at both ends
                    if (d[start - 1] > 0) == (d[x] > 0):
                        return False                      # came close and separated without crossing
                    if x - start > PathTrace.MAX_MERGE:
                        return False                      # crossing too shallow to follow by eye
        return True

    def render(self, scene, style):
        img, d = _canvas(style)
        L, g = scene["layout"], scene["geom"]
        ys = L["ys"]
        for i, ps in enumerate(g["params"]):
            c = self.curve(ys[i], ys[g["perm"][i]], *ps)
            d.line([(self.X0 + n, y) for n, y in enumerate(c)], fill=tag(style, i), width=style["width"], joint="curve")
        size = int(min(26, max(15, 380 / len(ys))))
        for i, y in enumerate(ys):
            _text(d, (self.X0 - 34, y), str(i + 1), style, size=size)
            _text(d, (self.X1 + 34, y), L["letters"][i], style, size=size)
        return img

    def question(self, scene, k):
        n = scene["layout"]["query"] + 1
        return (f"Several paths run from numbers on the left to letters on the right. The path that starts at {n} ends at which letter?",
                f"Follow the line that begins at number {n} on the left. Which letter on the right does it reach?")[k]


# --------------------------------------------------------------------------
# 7. Familiar layouts with one element changed.
# Weakness targeted: answering from memory instead of looking. A chessboard
# "has" 8 columns, a star "has" 5 points; here it may not.
#   level 1 = the usual layout (control)
#   level 2 = changed by one
#   level 3 = changed by two or more
# --------------------------------------------------------------------------
class PriorConflict:
    name = "prior_conflict"
    title = "Familiar layout, one thing changed"
    answer_type = "int"
    mirror_safe = True
    max_level = 3
    scene_multiplier = 3     # only 3 levels, so more scenes per level to cover all five layouts
    fmt = "<whole number>"
    #           usual value(s), level-2 values, level-3 values
    KINDS = {
        "chessboard": ((8,), (7, 9), (6, 10)),
        "die": ((4, 5, 6), (7,), (8, 9)),
        "star": ((5,), (4, 6), (7, 8)),
        "clock": ((12,), (11, 13), (10, 14)),
        "traffic_light": ((3,), (4,), (2, 5)),
    }
    USUAL = {"chessboard": 8, "die": 6, "star": 5, "clock": 12, "traffic_light": 3}
    QUESTIONS = {
        "chessboard": ("How many squares are in the top row of this board?", "Count the columns of squares on this board."),
        "die": ("How many dots are on this die face?", "Count the pips shown on the die."),
        "star": ("How many points does this star have?", "Count the tips of the star."),
        "clock": ("How many tick marks are around this clock face?", "Count the marks around the edge of the dial."),
        "traffic_light": ("How many lights does this signal have?", "Count the round lamps on this traffic signal."),
    }
    PIPS = {4: (0, 2, 6, 8), 5: (0, 2, 4, 6, 8), 6: (0, 2, 3, 5, 6, 8), 7: (0, 2, 3, 4, 5, 6, 8),
            8: (0, 1, 2, 3, 5, 6, 7, 8), 9: tuple(range(9))}
    LAMPS = ((220, 50, 40), (240, 190, 30), (50, 170, 80))

    LEVEL_NOTES = (
        "A familiar layout exactly as usual, such as a clock face with 12 hour marks.",
        "The same layout with one element more or fewer than usual, such as a clock face with 11 or 13 marks.",
        "The same layout changed further, such as a clock face with 10 or 14 marks.",
    )

    def level_note(self, level):
        return self.LEVEL_NOTES[level - 1]

    def build(self, rng, level):
        kind = rng.choice(sorted(self.KINDS))
        n = rng.choice(self.KINDS[kind][level - 1])
        return dict(geom=dict(n=n, turn=round(rng.uniform(0, 360), 1)),
                    layout=dict(kind=kind, usual=self.USUAL[kind]),
                    answer=str(n), tolerance=0,
                    chance=1 / len({v for vals in self.KINDS[kind] for v in vals}))

    def question(self, scene, k):
        return self.QUESTIONS[scene["layout"]["kind"]][k]

    def render(self, scene, style):
        img, d = _canvas(style)
        n, kind = scene["geom"]["n"], scene["layout"]["kind"]
        cx = cy = W // 2
        if kind == "chessboard":
            s = 600 // max(n, 8)
            x0, y0 = cx - n * s // 2, cy - 4 * s
            d.rectangle([x0 - 2, y0 - 2, x0 + n * s + 1, y0 + 8 * s + 1], outline=style["ink"], width=2)
            for r in range(8):
                for c in range(n):
                    if (r + c) % 2:
                        d.rectangle([x0 + c * s, y0 + r * s, x0 + (c + 1) * s - 1, y0 + (r + 1) * s - 1], fill=style["fill"])
        elif kind == "die":
            d.rounded_rectangle([cx - 190, cy - 190, cx + 190, cy + 190], radius=40, outline=style["text"], width=5)
            for p in self.PIPS[n]:
                px, py = cx + (p % 3 - 1) * 110, cy + (p // 3 - 1) * 110
                d.ellipse([px - 32, py - 32, px + 32, py + 32], fill=style["ink"])
        elif kind == "star":
            pts = []
            for i in range(2 * n):
                rad = 250 if i % 2 == 0 else 250 * (0.42 if n <= 6 else 0.55)
                a = -math.pi / 2 + i * math.pi / n
                pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
            d.polygon(pts, fill=style["fill"])
        elif kind == "clock":
            d.ellipse([cx - 255, cy - 255, cx + 255, cy + 255], outline=style["text"], width=4)
            for i in range(n):
                a = -math.pi / 2 + i * 2 * math.pi / n
                d.line([(cx + 200 * math.cos(a), cy + 200 * math.sin(a)), (cx + 236 * math.cos(a), cy + 236 * math.sin(a))],
                       fill=style["ink"], width=7)
            t = math.radians(scene["geom"]["turn"])
            for length, ang, w in ((110, t, 8), (165, t * 12, 5)):
                d.line([(cx, cy), (cx + length * math.cos(ang), cy + length * math.sin(ang))], fill=style["accent"][0], width=w)
            d.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=style["accent"][0])
        else:  # traffic_light
            step, rad = 100, 38
            top = cy - n * step // 2
            d.rounded_rectangle([cx - 70, top - 16, cx + 70, top + n * step + 16], radius=24, fill=style["ink"])
            for i in range(n):
                y = top + i * step + step // 2
                d.ellipse([cx - rad, y - rad, cx + rad, y + rad], fill=self.LAMPS[i % 3])
        return img


FAMILIES = {f.name: f for f in (CircleCount(), LineIntersections(), GridDims(), BarChart(), GaugeRead(), PathTrace(),
                                PriorConflict())}


def question_text(fam, scene, k: int) -> str:
    q = fam.question(scene, k) if hasattr(fam, "question") else fam.phrasings[k]
    return q + ANSWER_SUFFIX.format(fmt=fam.fmt)
