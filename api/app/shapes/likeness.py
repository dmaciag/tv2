"""Which labeled screenshot a pattern looks most like, and how much.

Each panel of both yellow boxes is squeezed to the same width and compared by dynamic time warping, which lets one line
run a little ahead of the other. It is the shape that counts, not the size, so a box on 2D can match one on 4H:

  price   half is the line, from the top on, between its own low and high (a log scale). The climb before the top is left
          out: it can be any length, and with it in, two charts alike in all else were compared top against middle of the
          fall. The other half is the boxes: whether the first mountain, the hold and the second drop have the same
          shapes, however deep or long each of them is
  macd    against its deepest point
  adx_di  ADX against its highest, and how far -DI leads +DI against the widest lead. Both are smoothed first, since the
          humps are what make two charts look alike, and not their exact height or the wiggles on them

MACD and ADX/DI count double what price does.

The lines are squeezed to one size, so they cannot tell a wide gentle climb from a short steep one, or a deep fall from a
long one. Part of each panel is therefore its traits: a few measures of the parts the eye compares, such as how much of
the box the climb takes, how high each child box sits, how steep MACD falls and whether ADX is up while -DI leads.

The likeness is 100 when the lines are the same, and 0 when they are as far apart as `unrelated`: the typical distance
between a random stretch of chart and a screenshot, measured by pattern_rules/build_references.py.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path

import numpy as np

from app.shapes.finder import Piece
from app.shapes.names import MANY, NAMES, SHORTEST, adx_shape, macd_shape, price_shape, smooth, tilt

POINTS = 48  # each line is squeezed to this many
BAND = 8  # how far one line may run ahead of the other, in points
LEAD = 1.5  # the widest lead of -DI is drawn this much smaller than the highest ADX, as a lead can go both ways
# Level of detail: the same shape drawn with three times the bars is full of noise the other one hasn't got.
SAME_DETAIL = 1.25  # times as many bars is still the same detail
DETAIL = 0.25  # how hard more than that counts: at twice the bars the likeness is an eighth lower, at four times a quarter
BOXES = 0.5  # how much of the price likeness is the shapes of its boxes, and not its line
TRAITS = 0.4  # how much of each panel's likeness is its traits, and not its lines
# The child boxes must be laid out alike on both charts: each one a rectangle in its yellow box, where it begins and
# ends in time and how high and low it reaches, 0 to 1 of the yellow box. That holds their sizes against each other
# (red twice blue on one, twice on the other), their order and where they sit (M1 high, M2 and M3 low). Each panel's
# likeness is multiplied by how well its children agree.
PATH = 0.15  # of the yellow box's height: two lines inside paired children this far apart on average are nothing alike
STEPS = 12  # points each child's line is drawn with to compare its path
LAYOUT = 0.15  # of the yellow box: two children whose edges in time, or in height, are this far apart on average are nothing alike
# Where one chart has more children, neighbors may be joined into one, at this cost: a different number of child boxes
# is no one-to-one match, so at best half of one.
JOINED = 0.5
# A MACD or ADX child counts only if it is the same shape: a ramp is no twin hills, pulses no double valley. One swing
# added or left out (a hill and a hill + hook, or a flat and a fade that only just made it) is this much alike, and
# anything further apart (a ramp and twin hills) nothing.
NEAR_SHAPE = 0.5
# Each trait: its panel, how far apart two charts may be before it counts as nothing alike, and whether that is a
# factor (2 is twice the other) rather than a difference.
TRAIT_SPECS = {
    "climb width": ("price", 0.25, False),  # the climb's share of the box
    "climb height": ("price", 0.6, False),  # the climb against the fall
    # In log terms, so a fall to a third is not one to a half. Ratios fall far deeper than single stocks, so it is loose.
    "fall depth": ("price", np.log(8), True),
    "fall length": ("price", 0.25, False),  # top to low, as a share of the box
    "MACD drop": ("macd", np.log(2.5), True),  # how steep MACD falls to its low, against the box
    "MACD rise": ("macd", np.log(2.5), True),  # and how steep it climbs back
    "MACD levels": ("macd", 0.35, False),  # the middle of each child box, against the deepest MACD
    "MACD lows": ("macd", 1.0, False),  # how many times MACD bottoms near its deepest: 2 is a double bottom
    "A1 ADX": ("adx", 0.3, False),  # how high ADX is in the first ADX box, against its highest
    "A1 -DI": ("adx", 0.3, False),  # how high -DI is there, against its highest
    "green at end": ("adx", 0.3, False),  # how far +DI has come up off its last low by the end
}
WEIGHTS = {"price": 0.2, "macd": 0.4, "adx": 0.4}
# Below this, even the closest screenshot is no likeness at all. On random ratios the best of them gets 15% for half of
# all patterns and 23% for three in four; pairs the user called bad (TTD/AMZN 3D and TSLA/NVDA 6H, TSLA/NVDA 1W and
# TSLA/CHGG 1W) get 9 to 19%, and TTD/(HOOD·TSLA) 2W, which the user called a match, 32 to 37% against NVDA/FVRR.
# A pattern under it is shown as having nothing similar.
SIMILAR = 20.0
FILE = Path(__file__).parent / "references.json"
PANELS = ("price", "macd", "adx")


def squeeze(line: np.ndarray, points: int = POINTS) -> np.ndarray:
    """The average of each of `points` equal parts, so no spike is skipped over."""
    at = np.linspace(0, len(line), points + 1)
    total = np.concatenate([[0.0], np.cumsum(line)])
    return np.diff(np.interp(at, np.arange(len(total)), total)) / (len(line) / points)


def price_line(close: np.ndarray) -> np.ndarray:
    v = np.log(close)
    return squeeze((v - v.min()) / max(float(np.ptp(v)), 1e-12))


def macd_line(macd: np.ndarray) -> np.ndarray:
    return squeeze(np.clip(macd / max(-float(macd.min()), 1e-300), -1, 1))


def adx_lines(adx: np.ndarray, green: np.ndarray, red: np.ndarray) -> np.ndarray:
    white, lead = smooth(adx), smooth(red - green)
    return np.stack([squeeze(white / max(white.max(), 1e-12)), squeeze(lead / max(np.abs(lead).max(), 1e-12) / LEAD)])


@dataclass
class Box:
    """The three panels of a yellow box from the top on, ready to compare."""

    price: np.ndarray
    macd: np.ndarray
    adx: np.ndarray  # ADX, and the lead of -DI
    swings: tuple[str, ...] = ()  # of each price box in turn, as names.py has them: UD is a mountain
    bars: int = 0  # from the start of the climb to the end: the whole box the eye compares
    first_drop: float | None = None  # how much of the fall the first mountain ends with
    traits: dict[str, list[float]] = field(default_factory=dict)  # as TRAIT_SPECS has them
    shapes: dict[str, list[str]] = field(default_factory=dict)  # the swings of each child box, as names.py has them


def box(lines: list[np.ndarray], top: int, end: int, pieces: Sequence[Piece] = ()) -> Box:
    """`pieces` are the boxes of the pattern; only the children on price are used."""
    close, macd, _, adx, green, red = (line[top : end + 1] for line in lines)
    children = [p for p in pieces if p.panel == "price" and p.name != "1"]
    logs = np.log(lines[0])
    swings = tuple(
        price_shape(logs[p.start : p.end + 1])[1] if p.end - p.start + 1 >= SHORTEST else "" for p in children
    )
    height = logs[top] - logs[top : end + 1].min()
    first = float((logs[top] - logs[children[0].end]) / height) if len(children) > 1 and height > 0 else None
    start = min([top, *(p.start for p in pieces if p.panel == "price")])
    lines_in = price_line(close), macd_line(macd), adx_lines(adx, green, red)
    return Box(*lines_in, swings, end - start, first, measure_traits(lines, start, top, end, pieces), child_shapes(lines, pieces))


def child_shapes(lines: list[np.ndarray], pieces: Sequence[Piece]) -> dict[str, list[str]]:
    """The swings of each child box, by panel, in order."""
    close, macd, _, adx, green, red = lines

    def code(p: Piece) -> str:
        if p.end - p.start + 1 < SHORTEST:
            return ""
        part = slice(p.start, p.end + 1)
        if p.panel == "price":
            return price_shape(np.log(close[part]))[1]
        line = macd[part] if p.panel == "macd" else adx[part]
        found = macd_shape(line)[1] if p.panel == "macd" else adx_shape(line, green[part], red[part])[1]
        way = tilt(smooth(line), found)
        return found + {"rising": "+", "falling": "-"}.get(way, "")

    kids = {p: sorted((x for x in pieces if x.panel == p and x.name != "1"), key=lambda x: x.start) for p in PANELS}
    return {p: [code(x) for x in found] for p, found in kids.items()}


def shape_name(panel: str, code: str) -> str:
    way = {"+": "rising ", "-": "falling "}.get(code[-1:], "")
    code = code.rstrip("+-")
    return way + NAMES[panel].get(code, MANY[panel] if code else "flat")


def same_shape(panel: str, a: str, b: str) -> float:
    """1 for the same shape, NEAR_SHAPE for one swing apart, and 0 for anything else. Pulses are pulses however many."""
    if a == "?" or b == "?" or shape_name(panel, a) == shape_name(panel, b):
        return 1.0
    if a.rstrip("+-") == b.rstrip("+-"):
        return NEAR_SHAPE  # the same swings, but one climbs and the other slides: a rising hill is no falling hill
    a, b = a.rstrip("+-"), b.rstrip("+-")
    longest = max(len(a), len(b))
    return NEAR_SHAPE if round((1 - same_swings(a, b)) * longest) <= 1 else 0.0


def _joined_code(codes: list[str]) -> str:
    """The swings of neighbor boxes joined into one: UD and D make UD."""
    out = ""
    for c in "".join(x.rstrip("+-") for x in codes):
        if not out.endswith(c):
            out += c
    return out


def measure_traits(lines: list[np.ndarray], start: int, top: int, end: int, pieces: Sequence[Piece]) -> dict[str, list[float]]:
    """The traits of a yellow box that begins at `start`, has its top at `top` and ends at `end`."""
    close, macd, _, adx, green, red = lines
    logs = np.log(close)
    span = max(end - start, 1)
    low = top + int(logs[top : end + 1].argmin())
    height = max(float(logs[top] - logs[low]), 1e-9)
    children = {p: sorted((x for x in pieces if x.panel == p and x.name != "1"), key=lambda x: x.start) for p in PANELS}

    def middle(line: np.ndarray, p: Piece) -> float:
        part = line[p.start : p.end + 1]
        return float(np.nanmax(part) + np.nanmin(part)) / 2

    m = macd[top : end + 1]
    deepest = int(np.nanargmin(m))
    depth = max(-float(m[deepest]), 1e-12)
    n = len(m)
    out = {
        "climb width": [(top - start) / span],
        "climb height": [float(logs[top] - logs[start : top + 1].min()) / height],
        "fall depth": [height],
        "fall length": [(low - top) / span],
        "MACD drop": [max((m[0] - m[deepest]) / depth, 1e-3) / max(deepest / n, 1 / n)],
        "MACD rise": [max((m[-1] - m[deepest]) / depth, 1e-3) / max((n - 1 - deepest) / n, 1 / n)],
        "MACD levels": [middle(macd, p) / depth for p in children["macd"]],
    }
    drawn = {"price": [logs], "macd": [macd], "adx": [adx, green, red]}
    for panel, ys in drawn.items():
        whole = next((p for p in pieces if p.panel == panel and p.name == "1"), Piece(panel, "1", start if panel == "price" else top, end))
        length = max(whole.end - whole.start, 1)

        def reach(a: int, b: int) -> tuple[float, float]:
            parts = [y[max(a, 0) : b + 1] for y in ys]
            return float(max(np.nanmax(p) for p in parts)), float(min(np.nanmin(p) for p in parts))

        high, low_ = reach(whole.start, whole.end)
        tall = max(high - low_, 1e-12)
        rects, paths = [], []
        for p in children[panel]:
            at = np.linspace(p.start, p.end, STEPS)
            for y in ys:  # each line, at STEPS points across the child, down from the yellow box's top
                v = np.interp(at, np.arange(len(y)), np.nan_to_num(y, nan=float(np.nanmean(y))))
                paths += ((high - v) / tall).tolist()
            h, lo = reach(p.start, p.end)
            # Left and right edges in time, then top and bottom down from the yellow box's top.
            rects += [
                (max(p.start, whole.start) - whole.start) / length,
                (min(p.end, whole.end) - whole.start) / length,
                (high - h) / tall,
                (high - lo) / tall,
            ]
        out[f"{panel} boxes"] = rects
        out[f"{panel} paths"] = paths
    out["MACD lows"] = [float(bottoms(m, depth))]
    a = adx[top : end + 1]
    first = children["adx"][0] if children["adx"] else Piece("adx", "A1", top, top + (end - top) // 3)
    part = slice(max(first.start, top), max(first.end, top + 2) + 1)  # a box before the top still has a few bars
    out["A1 ADX"] = [float(np.nanmean(adx[part]) / max(np.nanmax(a), 1e-12))]
    out["A1 -DI"] = [float(np.nanmean(red[part]) / max(np.nanmax(red[top : end + 1]), 1e-12))]
    g = green[top : end + 1]
    tail = g[-max(3, n // 3) :]
    out["green at end"] = [float((g[-1] - np.nanmin(tail)) / max(np.nanmax(g), 1e-12))]
    return {k: [round(float(v), 4) for v in vs if np.isfinite(v)] for k, vs in out.items()}


DEEP = 0.7  # of the deepest MACD; a low above this is no bottom of the pattern
BOUNCE = 0.2  # of the deepest MACD; it has to rise this much between two bottoms for them to be two


def bottoms(m: np.ndarray, depth: float) -> int:
    """How many separate times MACD comes down near its deepest point."""
    count, low, rose = 0, np.inf, True
    for v in m:
        if not np.isfinite(v):
            continue
        if v <= -DEEP * depth and rose:
            count, low, rose = count + 1, v, False
        elif v <= -DEEP * depth:
            low = min(low, v)
        elif v - low >= BOUNCE * depth:
            rose = True
    return count


def _groupings(n: int, k: int):
    """Every way to cut n children in a row into k groups of neighbors, as the end of each group."""
    if k == 1:
        yield (n,)
        return
    for first in range(1, n - k + 2):
        for rest in _groupings(n - first, k - 1):
            yield (first, *(first + r for r in rest))


Rect = tuple[float, float, float, float]  # left, right, top, bottom: 0 to 1 of the yellow box, top down


def _rects(flat: list[float]) -> list[Rect]:
    return [tuple(flat[i : i + 4]) for i in range(0, len(flat) - 3, 4)]  # type: ignore[misc]


def _join(rects: list[Rect], codes: list[str], ends: tuple[int, ...]) -> tuple[list[Rect], list[str]]:
    """Neighbor boxes as one: the rectangle around them, and their swings run together."""
    starts = (0, *ends[:-1])
    joined = [
        (rects[a][0], rects[b - 1][1], min(r[2] for r in rects[a:b]), max(r[3] for r in rects[a:b])) for a, b in zip(starts, ends)
    ]
    return joined, [_joined_code(codes[a:b]) for a, b in zip(starts, ends)]


def _apart(x: Rect, y: Rect) -> float:
    """How far two boxes are apart: the mean gap of their left and right edges, or of their tops and bottoms if more."""
    gaps = np.abs(np.subtract(x, y))
    return float(max(gaps[:2].mean(), gaps[2:].mean()))


def _placed(panel: str, a: list[Rect], ca: list[str], pa, b: list[Rect], cb: list[str], pb) -> list[float]:
    """Each pair of children: how close their four edges are, times whether they are the same shape, times how close
    the lines inside them run, in the yellow box: where each begins, where it ends and the way between."""
    # Together as a geometric mean: any one of them at nothing is nothing, and three fair ones are fair, not poor.
    return [
        (
            max(0.0, 1 - _apart(x, y) / LAYOUT)
            * same_shape(panel, p, q)
            * (max(0.0, 1 - path_gap(u, v) / PATH) if u is not None and v is not None else 1.0)
        )
        ** (1 / 3)
        for x, y, p, q, u, v in zip(a, b, ca, cb, pa, pb)
    ]


def path_gap(u: np.ndarray, v: np.ndarray) -> float:
    """How far two children's lines run apart in their yellow boxes: where they begin, where they end, and the way between
    with a little give in time, so a cliff that drops early is not held against one that drops late."""
    a, b = u.reshape(-1, STEPS), v.reshape(-1, STEPS)
    ends = (np.abs(a[:, 0] - b[:, 0]) + np.abs(a[:, -1] - b[:, -1])) / 2
    between = warp(np.abs(a[:, :, None] - b[:, None, :]), band=STEPS // 4)
    return float(np.mean((ends + between) / 2))


def _paths(flat: list[float] | None, count: int) -> list:
    """Each child's lines as one array, or None for each where they were not measured."""
    if not flat or len(flat) % max(count, 1):
        return [None] * count
    size = len(flat) // count
    return [np.array(flat[i * size : (i + 1) * size]) for i in range(count)]


def _join_paths(paths: list, ends: tuple[int, ...]) -> list:
    """Neighbor children's lines run together and drawn again with as many points as one child's."""
    starts = (0, *ends[:-1])
    out = []
    for a, b in zip(starts, ends):
        parts = paths[a:b]
        if any(p is None for p in parts):
            out.append(None)
            continue
        lines = len(parts[0]) // STEPS
        joined = []
        for k in range(lines):
            run = np.concatenate([p[k * STEPS : (k + 1) * STEPS] for p in parts])
            joined.append(np.interp(np.linspace(0, len(run) - 1, STEPS), np.arange(len(run)), run))
        out.append(np.concatenate(joined))
    return out


def same_children(a: Box, b: Box) -> dict[str, tuple[float, str] | None]:
    """How far the child boxes of each panel are laid out alike and are the same shapes, and the pair most apart."""
    out: dict[str, tuple[float, str] | None] = {}
    for panel in PANELS:
        fa, fb = a.traits.get(f"{panel} boxes"), b.traits.get(f"{panel} boxes")
        if fa is None or fb is None or not (fa or fb):
            out[panel] = None
            continue
        ra, rb = _rects(fa), _rects(fb)
        if not ra or not rb:
            out[panel] = (0.0, f"{len(ra)} child boxes vs {len(rb)}")
            continue
        ca, cb = a.shapes.get(panel), b.shapes.get(panel)
        if ca is None or len(ca) != len(ra) or cb is None or len(cb) != len(rb):
            ca, cb = ["?"] * len(ra), ["?"] * len(rb)  # no shapes drawn for these boxes: held by layout alone
        pa, pb = _paths(a.traits.get(f"{panel} paths"), len(ra)), _paths(b.traits.get(f"{panel} paths"), len(rb))
        cost, joined = 1.0, ""
        if len(ra) != len(rb):
            many_a = len(ra) > len(rb)
            best = None
            for ends in _groupings(max(len(ra), len(rb)), min(len(ra), len(rb))):
                if many_a:
                    ja, jc = _join(ra, ca, ends)
                    pair = (ja, jc, _join_paths(pa, ends), rb, cb, pb)
                else:
                    jb, jc = _join(rb, cb, ends)
                    pair = (ra, ca, pa, jb, jc, _join_paths(pb, ends))
                scores = _placed(panel, *pair)
                if best is None or sum(scores) > sum(best[0]):
                    best = (scores, pair)
            scores, (ra, ca, pa, rb, cb, pb) = best  # type: ignore[misc]
            cost, joined = JOINED, f"{len(fa) // 4} child boxes vs {len(fb) // 4}, joined; "
        else:
            scores = _placed(panel, ra, ca, pa, rb, cb, pb)
        scores = [cost * x for x in scores]
        i = int(np.argmin(scores))
        letter = {"price": "P", "macd": "M", "adx": "A"}[panel]
        u, v = pa[i], pb[i]
        if same_shape(panel, ca[i], cb[i]) < 1:
            worst = f"{letter}{i + 1} {shape_name(panel, ca[i])} vs {shape_name(panel, cb[i])}"
        elif u is not None and v is not None and path_gap(u, v) > PATH / 2:
            worst = (
                f"{letter}{i + 1} line runs {1 - u[0]:.0%}→{1 - u[STEPS - 1]:.0%} of box height"
                f" vs {1 - v[0]:.0%}→{1 - v[STEPS - 1]:.0%}"
            )
        else:
            x, y = ra[i], rb[i]
            worst = f"{letter}{i + 1} at {x[0]:.0%}-{x[1]:.0%} wide, {x[2]:.0%}-{x[3]:.0%} down vs {y[0]:.0%}-{y[1]:.0%}, {y[2]:.0%}-{y[3]:.0%}"
        out[panel] = (float(np.mean(scores)), joined + worst)
    return out


def same_traits(a: Box, b: Box) -> dict[str, tuple[float, str] | None]:
    """How alike the traits of two boxes are, by panel, with the trait that differs most; None where either has none."""
    by_panel: dict[str, list[tuple[float, str]]] = {p: [] for p in PANELS}
    for name, (panel, far, factor) in TRAIT_SPECS.items():
        x, y = a.traits.get(name), b.traits.get(name)
        if not x or not y:
            continue
        pairs = list(zip(x, y))
        gaps = [abs(np.log(max(u, 1e-6) / max(v, 1e-6))) if factor else abs(u - v) for u, v in pairs]
        # A child box one chart has and the other has not counts as nothing alike.
        alike = sum(max(0.0, 1 - g / far) for g in gaps) / max(len(x), len(y))
        worst = int(np.argmax(gaps))
        u, v = pairs[worst]
        shown = f"{u:.1f}x vs {v:.1f}x" if factor else f"{u:.2f} vs {v:.2f}"
        if len(x) > 1 or len(y) > 1:
            name = f"{name} #{worst + 1}" if len(x) == len(y) else f"{name} ({len(x)} boxes vs {len(y)})"
        by_panel[panel].append((alike, f"{name} {shown}"))
    return {
        p: (float(np.mean([s for s, _ in found])), min(found)[1]) if found else None for p, found in by_panel.items()
    }


def same_swings(a: str, b: str) -> float:
    """1 if two shapes have the same swings, less for each one that has to be added, left out or turned around."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        corner, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            corner, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, corner + (x != y))
    return 1 - row[-1] / max(len(a), len(b), 1)


def same_boxes(a: Sequence[str], b: Sequence[str]) -> float:
    """How far the price boxes agree, in order. A box that only one of the two has counts as a mismatch."""
    if not a or not b:
        return 0.0
    row = [0.0] * (len(b) + 1)
    for x in a:
        corner = 0.0
        for j, y in enumerate(b, 1):
            corner, row[j] = row[j], max(row[j], row[j - 1], corner + same_swings(x, y))
    return row[-1] / max(len(a), len(b))


def same_detail(a: int, b: int) -> float:
    """1 for patterns of about as many bars, and less the more they differ."""
    return min(1.0, SAME_DETAIL * min(a, b) / max(a, b)) ** DETAIL if a and b else 1.0


def warp(costs: np.ndarray, band: int = BAND) -> np.ndarray:
    """The cheapest average cost of walking through each of several square tables, corner to corner."""
    count, n, _ = costs.shape
    # One diagonal at a time, since the cells of a diagonal do not depend on each other.
    before = np.full((count, n + 1), np.inf)
    last = np.full((count, n + 1), np.inf)
    before[:, 0] = 0  # the start, as diagonal -2 at row 0
    for d in range(2 * n - 1):
        rows = np.arange(max(0, d - n + 1, (d - band + 1) // 2), min(n - 1, d, (d + band) // 2) + 1)
        cost = costs[:, rows, d - rows]
        now = np.full((count, n + 1), np.inf)
        # A diagonal step covers two sides of the table, so it costs double.
        now[:, rows + 1] = np.minimum(
            np.minimum(last[:, rows], last[:, rows + 1]) + cost, before[:, rows] + 2 * cost
        )
        before, last = last, now
    return last[:, n] / (2 * n)


class References:
    def __init__(self, data: dict):
        self.items = data["references"]
        self.unrelated = data["unrelated"]

    @cached_property
    def boxes(self) -> list[Box]:
        return [
            Box(
                *(np.array(r[k]) for k in PANELS),
                swings=tuple(r["swings"]),
                bars=r["bars"],
                first_drop=r["first_drop"],
                traits=r.get("traits", {}),
                shapes=r.get("shapes", {}),
            )
            for r in self.items
        ]

    @cached_property
    def _lines(self) -> dict[str, np.ndarray]:
        return _stacked(self.boxes)

    def distances(self, b: Box) -> np.ndarray:
        """How far the lines of the box are from each screenshot's, by panel: a row per screenshot."""
        return _distances(b, self._lines)

    def likeness(self, b: Box, others: list[Box] | None = None) -> np.ndarray:
        """How alike the box is to each screenshot, or to each of some other boxes, by panel."""
        far = self.distances(b) if others is None else _distances(b, _stacked(others))
        alike = np.clip(1 - far / np.array(self.unrelated), 0, 1)
        held = self.boxes if others is None else others
        same = np.array([same_boxes(b.swings, o.swings) for o in held])
        alike[:, 0] = (1 - BOXES) * alike[:, 0] + BOXES * same
        for j, o in enumerate(held):
            for k, found in enumerate(same_traits(b, o).values()):
                if found:
                    alike[j, k] = (1 - TRAITS) * alike[j, k] + TRAITS * found[0]
            for k, kids in enumerate(same_children(b, o).values()):
                if kids:
                    alike[j, k] *= kids[0]
        return 100 * alike

    def closest(self, b: Box) -> tuple[int, float, dict[str, float]]:
        """Which screenshot is the most alike, how alike it is overall, and by panel."""
        by_panel = self.likeness(b)
        total = overall(by_panel, b, self.boxes)
        best = int(total.argmax())
        return best, float(total[best]), dict(zip(PANELS, by_panel[best].tolist()))


def overall(by_panel: np.ndarray, b: Box, others: list[Box]) -> np.ndarray:
    """All panels together, lower where one chart is drawn in much more detail than the other."""
    return by_panel @ np.array([WEIGHTS[p] for p in PANELS]) * np.array([same_detail(b.bars, o.bars) for o in others])


def _stacked(boxes: list[Box]) -> dict[str, np.ndarray]:
    return {k: np.array([getattr(b, k) for b in boxes]) for k in PANELS}


def _distances(b: Box, lines: dict[str, np.ndarray]) -> np.ndarray:
    price = np.abs(b.price[None, :, None] - lines["price"][:, None, :])
    macd = np.abs(b.macd[None, :, None] - lines["macd"][:, None, :])
    adx = np.abs(b.adx[None, :, :, None] - lines["adx"][:, :, None, :]).mean(axis=1)
    return warp(np.concatenate([price, macd, adx])).reshape(3, len(price)).T


LONGEST = 200  # characters in a reason; the least telling parts are left out to fit


def _fit(parts: list[str]) -> str:
    """The parts, most telling first, as many as fit in LONGEST characters."""
    out = ""
    for p in parts:
        joined = f"{out}, {p}" if out else p
        if len(joined) > LONGEST:
            break
        out = joined
    return out


def reasons(a: Box, b: Box) -> dict[str, str]:
    """Why each panel scores what it does, in a few technical words. `a` is the ratio and `b` the one it is held against.

    Most telling first: whether the child boxes are in proportion, the trait most apart, then the lines.
    """
    far = zip(_distances(a, _stacked([b]))[0], references().unrelated)
    price_gap, macd_gap, adx_gap = (f"line gap {d:.2f} (random {usual:.2f})" for d, usual in far)
    kids = same_children(a, b)
    first = {
        p: [f"children {kids[p][0]:.0%} laid out alike ({kids[p][1]})"] if kids[p] else [] for p in PANELS
    }
    for p, found in same_traits(a, b).items():
        if found:
            first[p].append(found[1])
    swings = []
    if a.swings and len(a.swings) == len(b.swings):
        swings.append(f"{sum(x == y for x, y in zip(a.swings, b.swings))}/{len(a.swings)} boxes same swings")
    elif a.swings or b.swings:
        swings.append(f"{len(a.swings)} boxes vs {len(b.swings)}")
    if a.first_drop is not None and b.first_drop is not None:
        swings.append(f"1st drop {a.first_drop:.0%} of fall vs {b.first_drop:.0%}")
    adx = max(
        (_gap(a.adx[0], b.adx[0]), _widest(a.adx[0], b.adx[0], "ADX/max")),
        (_gap(a.adx[1], b.adx[1]), _widest(a.adx[1] * LEAD, b.adx[1] * LEAD, "(-DI - +DI)/max")),
    )[1]
    return {
        "price": _fit([*first["price"], *swings, price_gap]),
        "macd": _fit([*first["macd"], macd_gap, _widest(a.macd, b.macd, "MACD/|min|")]),
        "adx": _fit([*first["adx"], adx_gap, adx]),
    }


def _near(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Each point of `a` against the nearest one of `b` within the reach of the warp, so a small delay is no gap."""
    return np.array([np.abs(b[max(0, i - BAND // 2) : i + BAND // 2 + 1] - x).min() for i, x in enumerate(a)])


def _gap(a: np.ndarray, b: np.ndarray) -> float:
    return float(_near(a, b).max())


def _widest(a: np.ndarray, b: np.ndarray, what: str) -> str:
    i = int(_near(a, b).argmax())
    return f"widest at {100 * i // (len(a) - 1)}% of box: {what} {a[i]:.2f} vs {b[i]:.2f}"


@lru_cache
def references() -> References:
    return References(json.loads(FILE.read_text()))
