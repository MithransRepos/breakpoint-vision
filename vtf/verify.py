"""Independent answer verification from pixels.

Nothing here imports the generators' answer logic, and no function receives
`scene["geom"]` or `scene["answer"]`. Each verifier gets only the rendered
image, the public `layout` (label names, axis range) and the colour style, and
works the answer out again with plain image analysis. The dataset builder
keeps an item only when this second opinion agrees with the generator.

A disagreement means either a generator bug or an ambiguous picture (for
example two lines that touch without crossing). Both are reasons to discard.
"""
from __future__ import annotations

import math

import numpy as np

from .core import STYLES
from .families import BarChart, GaugeRead, PathTrace


def _arr(img):
    return np.asarray(img.convert("RGB")).astype(np.int32)


def _mask(a, colour):
    return (a[..., 0] == colour[0]) & (a[..., 1] == colour[1]) & (a[..., 2] == colour[2])


def _dilate(m, r):
    out = np.zeros_like(m)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(m, dy, axis=0), dx, axis=1)
    return out


def _components(m) -> int:
    """Number of 8-connected blobs in a boolean mask."""
    todo = set(zip(*np.nonzero(m)))
    n = 0
    while todo:
        n += 1
        stack = [todo.pop()]
        while stack:
            y, x = stack.pop()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    p = (y + dy, x + dx)
                    if p in todo:
                        todo.remove(p)
                        stack.append(p)
    return n


def _runs(flags):
    """Start/end index pairs of consecutive True runs."""
    runs, start = [], None
    for i, f in enumerate(list(flags) + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            runs.append((start, i))
            start = None
    return runs


def circle_count(img, layout, style):
    a = _arr(img).reshape(-1, 3)
    colours, counts = np.unique(a, axis=0, return_counts=True)
    bg = np.array(style["bg"])
    return str(sum(1 for c, n in zip(colours, counts) if n >= 20 and not (c == bg).all()))


def line_intersections(img, layout, style):
    a = _arr(img)
    ma, mb = _mask(a, style["accent"][0]), _mask(a, style["accent"][1])
    return str(_components(_dilate(ma, 2) & _dilate(mb, 2)))


def grid_dims(img, layout, style):
    m = _mask(_arr(img), style["ink"])
    rows, cols = m.sum(axis=1), m.sum(axis=0)
    h = _runs(rows > 0.5 * rows.max())
    v = _runs(cols > 0.5 * cols.max())
    return f"{len(h) - 1}x{len(v) - 1}"


def bar_chart(img, layout, style):
    m = _mask(_arr(img), style["fill"])
    col = m.sum(axis=0)
    heights = [int(col[s:e].max()) for s, e in _runs(col > 0)]
    if len(heights) != len(layout["labels"]):
        return "?"
    order = sorted(range(len(heights)), key=lambda i: heights[i])
    best, runner = (order[-1], order[-2]) if layout["kind"] == "tallest" else (order[0], order[1])
    if abs(heights[best] - heights[runner]) < 4:      # less than 4px apart: too close to call
        return "?"
    return layout["labels"][best]


def gauge_read(img, layout, style):
    m = _mask(_arr(img), style["accent"][0])
    ys, xs = np.nonzero(m)
    if not len(xs):
        return "?"
    cx, cy = GaugeRead.C
    i = int(np.argmax((xs - cx) ** 2 + (ys - cy) ** 2))   # needle tip
    ang = math.atan2(cy - ys[i], xs[i] - cx)
    v = layout["vmin"] + (1 - ang / math.pi) * (layout["vmax"] - layout["vmin"])
    return f"{v:.1f}"


def path_trace(img, layout, style):
    a = _arr(img)
    x0, x1 = PathTrace.X0, PathTrace.X1
    y = int(round(layout["ys"][layout["query"]]))
    patch = a[y - 2:y + 3, x0:x0 + 3].reshape(-1, 3)
    ink = [tuple(p) for p in patch if tuple(p) not in (style["bg"], style["text"])]
    if not ink:
        return "?"
    colour = max(set(ink), key=ink.count)                 # the hidden tag of the queried path
    ys, _ = np.nonzero(_mask(a[:, x1 - 2:x1 + 1], colour))
    if not len(ys):
        return "?"
    end = min(range(len(layout["ys"])), key=lambda i: abs(layout["ys"][i] - ys.mean()))
    return layout["letters"][end]


def prior_conflict(img, layout, style):
    a = _arr(img)
    kind = layout["kind"]
    ink, fill = _mask(a, style["ink"]), _mask(a, style["fill"])
    if kind in ("die", "clock"):                      # count the dark blobs
        return str(_components(ink))
    if kind == "traffic_light":                       # count the coloured lamps inside the housing
        return str(_components(~ink & ~_mask(a, style["bg"])))
    if kind == "chessboard":                          # board width divided by one square's width
        rows = np.nonzero(fill.any(axis=1))[0]
        y = rows[0] + 3
        runs = _runs(fill[y])
        square = sorted(e - s for s, e in runs)[len(runs) // 2]
        xs = np.nonzero(ink[y])[0]
        return str(round((xs.max() - xs.min()) / square))
    # star: distance of the outline from the centre, by direction; each tip is one peak
    ys, xs = np.nonzero(fill)
    cy, cx = ys.mean(), xs.mean()
    deg = np.floor(np.degrees(np.arctan2(ys - cy, xs - cx)) / 2).astype(int) % 180   # 2-degree bins
    rad = np.zeros(180)
    np.maximum.at(rad, deg, np.hypot(ys - cy, xs - cx))
    rad = (np.roll(rad, 1) + rad + np.roll(rad, -1)) / 3                              # smooth out pixel noise
    high = rad > (rad.max() + rad.min()) / 2
    n = len(_runs(high))
    return str(n - 1 if high[0] and high[-1] and n > 1 else n)   # a tip that straddles 0 degrees


VERIFIERS = dict(circle_count=circle_count, line_intersections=line_intersections, grid_dims=grid_dims,
                 bar_chart=bar_chart, gauge_read=gauge_read, path_trace=path_trace, prior_conflict=prior_conflict)


def agrees(family: str, verified: str, answer: str, layout: dict) -> bool:
    if family == "gauge_read":
        try:
            return abs(float(verified) - float(answer)) <= max(0.6, 0.008 * (layout["vmax"] - layout["vmin"]))
        except ValueError:
            return False
    return verified == answer


def verify_image(family: str, img, layout: dict, style_name: str, mirrored: bool = False) -> str:
    # A mirrored image is verified as-is: mirror-safe families have answers that
    # do not depend on left/right.
    return VERIFIERS[family](img, layout, STYLES[style_name])
