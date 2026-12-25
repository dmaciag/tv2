"""Matching on the Superchart: find the shapes the open charts have in common, without naming any shape first.

The rule is pattern_rules/matching/README.md. There are two ways to compare, by how noisy the series is:

- Price and MACD: moves. The big turns are found at several sizes, and every run of 2 to 7 moves between them is laid
  over the runs of the other charts, turn on turn. The outlines decide: how high each turn sits, when it comes, and
  the path between. Small wiggles inside a move never have to agree.
- ADX and +DI − −DI: children first. Legs split at large counter-moves (hierarchical_shape_service.children, as
  Recognize does), in runs of 2 to 4. The turns inside a leg are composed into children (rise, drop, double top,
  double bottom), matched child for child, and only then are the parents compared.

The score is always the worst test, as in the four-phase rule.
"""

from dataclasses import dataclass, field
from itertools import combinations

import numpy as np
from scipy.signal import find_peaks

from app.schemas.chart_matching import ChartBoxes, MatchBox, MatchChart, MatchGroup, MatchMember, MatchResponse
from app.services.hierarchical_shape_service import children as split, relative

LEG_SPLIT = 0.18  # ADX, DI: a counter-move of this share of the series' range starts a new parent leg
FLAT = 0.1  # a leg whose net move is under this share of the series' range is flat
CHILD_TURN = 0.15  # a turn inside a parent piece needs this prominence of the piece's own range
LEVEL = 0.08  # two tops or two lows within this share of the parent's range are at one level
DIVERGE = 0.05  # a second low or top must move this share of each series' range to count as diverging
MIN_BARS = 30  # fewer bars on screen and the series is not matched
MIN_SPAN = 0.15  # a shape covers at least this share of the series' bars on screen
MIN_LEG_BARS = 3
RUN_LEGS = (2, 3, 4)
OUTLINES = ("price", "macd")  # compared by their moves; the other series child by child
MOVE_SPLITS = (0.10, 0.14, 0.20, 0.28, 0.40)  # sizes of counter-move that end a move, as shares of the range
RUN_MOVES = range(2, 8)
MOVE_POINTS = 16  # outline points per move
# Few moves are alike by chance far more often than many, so they have to be closer.
MOVE_SIMILARITY = {2: 0.80, 3: 0.75}
MOVES_SIMILARITY = 0.70  # four moves or more
MIN_SIMILARITY = 0.6
MAX_GROUPS = 3  # per series kind, so the charts stay readable
OVERLAP = 0.3  # two drawn shapes of one series may share at most this share of the shorter
PATH_POINTS = 41
COLORS = ["#f5c518", "#00bcd4", "#e040fb", "#ff7043", "#7cb342", "#5c6bc0", "#ec407a", "#26a69a",
          "#ffa726", "#8d6e63", "#42a5f5", "#d4e157"]
KIND_NAMES = {"price": "Price", "macd": "MACD", "adx": "ADX", "di": "+DI − −DI"}
PANES = {"price": "price", "macd": "macd", "adx": "adx", "di": "adx"}
CHILD_TESTS = ("child sizes", "child durations", "child slopes", "child paths", "child smoothness",
               "unmatched children")
LEG_TESTS = ("leg sizes", "leg durations", "leg paths", "leg smoothness")
MOVE_TESTS = ("turn heights", "turn times", "outline")
ARROWS = {"rise": "↑", "flat": "→", "fall": "↓"}


def _path(y):
    t = np.linspace(0, 1, len(y))
    return np.interp(np.linspace(0, 1, PATH_POINTS), t, y - y[0]) / max(np.ptp(y), 1e-12)


def _smooth(y):
    return float(np.abs(np.diff(y)).sum() / max(np.ptp(y), 1e-12))


def _ratio(x, y):
    return float(1 - min(x, y) / max(x, y)) if max(x, y) > 0 else 0.0


# 1. Turns


def turns(y: np.ndarray, prominence: float) -> list[tuple[int, bool]]:
    """(index, is_peak), peaks and troughs alternating. Of two in a row the more extreme stays."""
    found = sorted([(int(i), True) for i in find_peaks(y, prominence=prominence)[0]]
                   + [(int(i), False) for i in find_peaks(-y, prominence=prominence)[0]])
    out: list[tuple[int, bool]] = []
    for i, is_peak in found:
        if out and out[-1][1] == is_peak:
            if (y[i] > y[out[-1][0]]) == is_peak:
                out[-1] = (i, is_peak)
            continue
        out.append((i, is_peak))
    return out


# 2. Children


@dataclass
class Child:
    start: int  # index into the chart's bars
    end: int
    name: str  # rise, drop, double top, double bottom; a move may add what its last turn makes
    size: float  # net move over the parent's range
    share: float  # share of the parent's bars
    slope: float  # least-squares slope, in parent ranges per parent length
    path: np.ndarray
    smooth: float


def _diverges(y, other, i, j, lows, y_span, o_span) -> bool:
    """The second turn goes against the other series: a higher low here while the other makes a lower low (or the
    other way round), at the same bars give or take two."""
    if other is None:
        return False

    def near(k):
        w = other[max(0, k - 2):k + 3]
        w = w[np.isfinite(w)]
        return None if not len(w) else (w.min() if lows else w.max())

    a, b = near(i), near(j)
    if a is None or b is None:
        return False
    here, there = (y[j] - y[i]) / y_span, (b - a) / o_span
    return abs(here) >= DIVERGE and abs(there) >= DIVERGE and here * there < 0


def compose(y, a, b, inner) -> list[Child]:
    """Tile [a, b] with children, left to right. Two turns of one kind that belong together are one child."""
    middle = [(i, p) for i, p in inner if a < i < b]
    # The piece's own ends are turns too: a rise starts at a low, a fall at a top.
    after = middle[0][0] if middle else b
    before = middle[-1][0] if middle else a
    points = [(a, bool(y[a] > y[after]))] + middle + [(b, bool(y[b] > y[before]))]
    rng = max(np.ptp(y[a:b + 1]), 1e-12)
    out = []
    k = 0
    while k < len(points) - 1:
        i = points[k][0]
        name, step = None, 1
        if k + 2 < len(points) and points[k + 2][1] == points[k][1]:
            j, top = points[k + 2][0], points[k][1]
            if abs(y[j] - y[i]) <= LEVEL * rng:
                name = "double top" if top else "double bottom"
                step = 2
        j = points[k + step][0]
        seg = y[i:j + 1]
        if not name:
            name = "rise" if seg[-1] >= seg[0] else "drop"
        slope = np.polyfit(np.arange(len(seg)), seg, 1)[0] if len(seg) > 1 else 0.0
        out.append(Child(i, j, name, float((seg[-1] - seg[0]) / rng), (j - i) / max(b - a, 1),
                         float(slope * (b - a) / rng), _path(seg), _smooth(seg)))
        k += step
    return out


# 3. Parents


@dataclass
class Part:
    """A parent's piece: a leg (rise, flat, fall) with its children, or one move (rise, fall)."""

    start: int
    end: int
    label: str
    kids: list[Child]
    low: float
    high: float
    first: float
    last: float
    path: np.ndarray
    smooth: float

    @property
    def names(self):
        return tuple(c.name for c in self.kids)


@dataclass
class Shape:
    chart: str
    kind: str
    legs: list[Part]
    outline: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None  # moves: turn heights, turn times, path

    @property
    def parents(self):
        return tuple(p.label for p in self.legs)

    @property
    def start(self):
        return self.legs[0].start

    @property
    def end(self):
        return self.legs[-1].end


def _part(y, a, b, label, offset) -> Part:
    """A piece and its children. Turns are found inside the piece, by its own range."""
    seg = y[a:b + 1]
    inner = [(a + i, p) for i, p in turns(seg, CHILD_TURN * max(np.ptp(seg), 1e-12))]
    kids = compose(y, a, b, inner)
    for c in kids:
        c.start += offset
        c.end += offset
    return Part(offset + a, offset + b, label, kids, float(seg.min()), float(seg.max()), float(seg[0]),
                float(seg[-1]), _path(seg), _smooth(seg))


def legs(y, offset=0) -> list[Part]:
    """ADX and DI parents' pieces: legs split at counter-moves of LEG_SPLIT of the range, labelled."""
    span = np.ptp(y)
    if not span > 0:
        return []
    ends = sorted(set(split(y, LEG_SPLIT)))
    cuts = [ends[0]]
    for e in ends[1:]:
        if e - cuts[-1] >= MIN_LEG_BARS or e == ends[-1]:
            cuts.append(e)
    merged: list[list] = []
    for i, j in zip(cuts, cuts[1:]):
        net = y[j] - y[i]
        label = "flat" if abs(net) < FLAT * span else "rise" if net > 0 else "fall"
        if merged and merged[-1][2] == label:
            merged[-1][1] = j
        else:
            merged.append([i, j, label])
    return [_part(y, i, j, label, offset) for i, j, label in merged if j > i]


def zigzag(y, size) -> list[int]:
    """The turns that end a move: a counter-move of `size` of the range. Highs and lows alternate."""
    out: list[int] = []
    for i in sorted(set(split(y, size))):
        if len(out) > 1 and (y[i] >= y[out[-1]]) == (y[out[-1]] >= y[out[-2]]):
            out[-1] = i
        else:
            out.append(i)
    return out


def _move(y, points, k, other, offset) -> Part:
    """The move from turn k to turn k + 1, named by its direction and by what its last turn makes with the one
    before of the same kind."""
    a, b = points[k], points[k + 1]
    seg = y[a:b + 1]
    up = bool(seg[-1] >= seg[0])
    name = "rise" if up else "drop"
    if k:
        whole = slice(points[0], points[-1] + 1)
        span = max(np.ptp(y[whole]), 1e-12)
        o = other[whole][np.isfinite(other[whole])] if other is not None else np.array([])
        i = points[k - 1]
        if abs(y[b] - y[i]) <= LEVEL * span:
            name += " to double top" if up else " to double bottom"
        elif len(o) and np.ptp(o) > 0 and _diverges(y, other, i, b, not up, span, np.ptp(o)):
            name += " to divergent top" if up else " to divergent low"
    size = float(seg[-1] - seg[0])
    child = Child(offset + a, offset + b, name, size, 1.0, size, _path(seg), _smooth(seg))
    return Part(offset + a, offset + b, "rise" if up else "fall", [child], float(seg.min()), float(seg.max()),
                float(seg[0]), float(seg[-1]), child.path, child.smooth)


def _outline(y, points):
    """Heights and times of the turns, and the path with the same number of points in every move, so that a turn is
    always compared with a turn. All as shares of the shape's own range and length."""
    seg = y[points[0]:points[-1] + 1]
    lo, rng = seg.min(), max(np.ptp(seg), 1e-12)
    at = np.array(points)
    x = np.concatenate([np.linspace(i, j, MOVE_POINTS + 1)[:-1] for i, j in zip(points, points[1:])])
    return (y[at] - lo) / rng, (at - at[0]) / (at[-1] - at[0]), (np.interp(x, np.arange(len(y)), y) - lo) / rng


def moves(chart, kind, y, offset=0, other=None) -> list[Shape]:
    """Every run of 2 to 7 moves, at every size of turn."""
    if not np.ptp(y) > 0:
        return []
    runs = set()
    for size in MOVE_SPLITS:
        found = zigzag(y, size)
        runs |= {tuple(found[k:k + n + 1]) for n in RUN_MOVES for k in range(len(found) - n)}
    return [Shape(chart, kind, [_move(y, p, k, other, offset) for k in range(len(p) - 1)], _outline(y, p))
            for p in sorted(runs)
            if p[-1] - p[0] >= MIN_SPAN * (len(y) - 1) and min(np.diff(p)) >= MIN_LEG_BARS]


def shapes(chart, kind, y, offset=0, other=None) -> list[Shape]:
    """Every run of consecutive pieces: moves for price and MACD, 2 to 4 legs for the rest."""
    if kind in OUTLINES:
        return moves(chart, kind, y, offset, other)
    found = legs(y, offset)
    out = [Shape(chart, kind, found[k:k + n]) for n in RUN_LEGS for k in range(len(found) - n + 1)]
    return [s for s in out if s.end - s.start >= MIN_SPAN * (len(y) - 1)]


# 4. Matching


def tests(kind):
    return MOVE_TESTS if kind in OUTLINES else CHILD_TESTS + LEG_TESTS


def _child_errors(c: Child, d: Child) -> np.ndarray:
    return np.array([
        float(relative(np.array(abs(c.size)), np.array(abs(d.size)))),
        float(relative(np.array(c.share), np.array(d.share))),
        float(relative(np.array(c.slope), np.array(d.slope))),
        min(1.0, 2 * float(np.sqrt(np.mean((c.path - d.path) ** 2)))),
        _ratio(c.smooth, d.smooth),
    ])


def align(xs: list[Child], ys: list[Child]) -> list[tuple[int, int, np.ndarray]]:
    """Pair children in order, as Recognize's ordered_error does. Only children with one name pair, and only if
    the pair passes every child test; every other child is left unpaired. Fewest unpaired first, then the closest
    pairs."""
    n, q = len(xs), len(ys)
    pair = [[None] * q for _ in range(n)]
    for i, c in enumerate(xs):
        for j, d in enumerate(ys):
            if c.name == d.name:
                e = _child_errors(c, d)
                if 1 - e.max() >= MIN_SIMILARITY:
                    pair[i][j] = e
    # cost: (unpaired, summed worst error)
    cost = [[(0, 0.0)] * (q + 1) for _ in range(n + 1)]
    move = [[None] * (q + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(q + 1):
            if i == 0 and j == 0:
                continue
            options = []
            if i:
                options.append(((cost[i - 1][j][0] + 1, cost[i - 1][j][1]), "x"))
            if j:
                options.append(((cost[i][j - 1][0] + 1, cost[i][j - 1][1]), "y"))
            if i and j and pair[i - 1][j - 1] is not None:
                c = cost[i - 1][j - 1]
                options.append(((c[0], c[1] + float(pair[i - 1][j - 1].max())), "p"))
            cost[i][j], move[i][j] = min(options, key=lambda o: o[0])
    out = []
    i, j = n, q
    while i or j:
        m = move[i][j]
        if m == "p":
            out.append((i - 1, j - 1, pair[i - 1][j - 1]))
            i, j = i - 1, j - 1
        elif m == "x":
            i -= 1
        else:
            j -= 1
    return out[::-1]


def compare_children(a: Shape, b: Shape) -> np.ndarray | None:
    """Child against child, in order, piece by piece. The worst paired child decides each test, and the share of
    children left unpaired is a test of its own. None if no child pairs."""
    rows, unpaired, total = [], 0, 0
    for x, y in zip(a.legs, b.legs):
        pairs = align(x.kids, y.kids)
        rows.extend(e for _, _, e in pairs)
        unpaired += len(x.kids) + len(y.kids) - 2 * len(pairs)
        total += len(x.kids) + len(y.kids)
    if not rows:
        return None
    return np.r_[np.max(rows, axis=0), unpaired / max(total, 1)]


def compare_parents(a: Shape, b: Shape) -> np.ndarray:
    def frame(s):
        lo = min(p.low for p in s.legs)
        rng = max(max(p.high for p in s.legs) - lo, 1e-12)
        return lo, rng, max(s.end - s.start, 1)

    (la, ra, na), (lb, rb, nb) = frame(a), frame(b)
    lengths = float(np.mean(relative(np.array([(p.end - p.start) / na for p in a.legs]),
                                     np.array([(p.end - p.start) / nb for p in b.legs]))))
    sizes = float(np.mean(relative(np.array([(p.last - p.first) / ra for p in a.legs]),
                                   np.array([(p.last - p.first) / rb for p in b.legs]))))
    paths = min(1.0, 2 * float(np.sqrt(np.mean((np.concatenate([p.path for p in a.legs])
                                                - np.concatenate([p.path for p in b.legs])) ** 2))))
    smooth = max(_ratio(x.smooth, y.smooth) for x, y in zip(a.legs, b.legs))
    return np.array([sizes, lengths, paths, smooth])


def compare_moves(a: Shape, b: Shape) -> np.ndarray:
    """Turn heights, turn times and the path between, for two runs of the same moves."""
    (ha, ta, pa), (hb, tb, pb) = a.outline, b.outline
    return np.minimum(1.0, [2.5 * np.sqrt(np.mean((ha - hb) ** 2)), 2 * np.abs(ta - tb).max(),
                            3 * np.sqrt(np.mean((pa - pb) ** 2))])


def needed(s: Shape) -> float:
    """The similarity a match of this shape needs."""
    return MIN_SIMILARITY if s.outline is None else MOVE_SIMILARITY.get(len(s.legs), MOVES_SIMILARITY)


def child_pairs(a: Shape, b: Shape, x: Part, y: Part) -> list[tuple[int, int]]:
    """The children of two pieces that belong together. A move is its own only child."""
    return [(0, 0)] if a.outline is not None else [(i, j) for i, j, _ in align(x.kids, y.kids)]


def compare(a: Shape, b: Shape) -> np.ndarray | None:
    """Moves by their outline. The rest children first, and the parents only if those match child for child."""
    if a.outline is not None and b.outline is not None:
        return compare_moves(a, b)
    kids = compare_children(a, b)
    if kids is None or 1 - kids.max() < MIN_SIMILARITY:
        return None
    return np.r_[kids, compare_parents(a, b)]


@dataclass
class Group:
    members: dict[str, Shape]
    scores: list[np.ndarray] = field(default_factory=list)  # each pair's test errors

    @property
    def errors(self):
        return np.max(self.scores, axis=0)  # every pair must pass every test

    @property
    def similarity(self):
        return float(1 - self.errors.max())


def _overlap(a: Shape, b: Shape) -> float:
    shared = min(a.end, b.end) - max(a.start, b.start)
    return max(0, shared) / max(1, min(a.end - a.start, b.end - b.start))


def group(candidates: list[Shape]) -> list[Group]:
    """Join the most similar pairs first, one shape per chart in a group, every pair similar enough."""
    pairs = []
    for a, b in combinations(candidates, 2):
        if a.chart != b.chart and a.parents == b.parents:
            e = compare(a, b)
            if e is not None and 1 - e.max() >= needed(a):
                pairs.append((1 - e.max(), a, b, e))
    pairs.sort(key=lambda p: -p[0])
    errors = {(id(a), id(b)): e for _, a, b, e in pairs}

    def pair_errors(x, y):
        return errors.get((id(x), id(y)), errors.get((id(y), id(x))))

    owner: dict[int, Group] = {}
    groups: list[Group] = []
    for _, a, b, e in pairs:
        ga, gb = owner.get(id(a)), owner.get(id(b))
        if ga is None and gb is None:
            g = Group({a.chart: a, b.chart: b}, [e])
            groups.append(g)
            owner[id(a)] = owner[id(b)] = g
            continue
        g, new = (ga, b) if gb is None else (gb, a) if ga is None else (None, None)
        if g is None or new.chart in g.members:
            continue
        found = [pair_errors(new, m) for m in g.members.values()]
        if all(f is not None for f in found):
            g.members[new.chart] = new
            g.scores.extend(found)
            owner[id(new)] = g
    return groups


def choose(groups: list[Group]) -> list[Group]:
    """Children times charts first, so a richer shape on two charts beats a plain one on every chart; then the
    closer match. Drawn shapes of a series never overlap."""
    def weight(g):
        # Children every member shares with the first, times charts.
        first, *rest = g.members.values()
        shared = min((sum(len(child_pairs(first, s, x, y)) for x, y in zip(first.legs, s.legs)) for s in rest),
                     default=0)
        # Among moves, how far past chance they agree counts as much as how many there are.
        return len(g.members) * shared * (g.similarity - 0.5 if first.outline is not None else 1)

    groups = sorted(groups, key=lambda g: (-weight(g), -g.similarity))
    taken: list[Shape] = []
    out = []
    for g in groups:
        if any(_overlap(s, t) > OVERLAP for s in g.members.values() for t in taken if t.chart == s.chart):
            continue
        out.append(g)
        taken.extend(g.members.values())
        if len(out) == MAX_GROUPS:
            break
    return out


# The request


def _finite(values):
    return np.array([np.nan if x is None else x for x in values], dtype=float)


def _series(chart: MatchChart) -> dict[str, tuple[np.ndarray, int]]:
    """Each series over the bars on screen, as (values, index of the first value). Warm-up gaps are dropped."""
    times = np.array(chart.times)
    first = int(np.searchsorted(times, chart.start)) if chart.start is not None else 0
    last = int(np.searchsorted(times, chart.end, side="right")) - 1 if chart.end is not None else len(times) - 1
    out = {}

    def keep(kind, values):
        v = np.asarray(values, dtype=float)[first:last + 1]
        ok = np.flatnonzero(np.isfinite(v))
        if len(ok) < MIN_BARS:
            return
        a = int(ok[0])
        if np.all(np.isfinite(v[a:])):
            out[kind] = (v[a:], first + a)

    close = np.array(chart.close, dtype=float)
    if np.all(close > 0):
        keep("price", np.log(close))
    if len(chart.macd) == len(times):
        keep("macd", _finite(chart.macd))
    if len(chart.adx) == len(times):
        keep("adx", _finite(chart.adx))
    if len(chart.plus_di) == len(times) == len(chart.minus_di):
        keep("di", _finite(chart.plus_di) - _finite(chart.minus_di))
    return out


def _extent(chart: MatchChart, kind: str, start: int, end: int) -> tuple[float, float]:
    if kind == "price":
        return min(chart.low[start:end + 1]), max(chart.high[start:end + 1])
    if kind == "di":
        v = np.concatenate([_finite(chart.plus_di[start:end + 1]), _finite(chart.minus_di[start:end + 1])])
    else:
        v = _finite(getattr(chart, kind)[start:end + 1])
    v = v[np.isfinite(v)]
    return float(v.min()), float(v.max())


def _short(name: str, kind: str) -> str:
    """A move's box can be narrow: an arrow, and the double or divergent turn it ends in, if any."""
    if kind not in OUTLINES:
        return name
    way, _, turn = name.partition(" to ")
    return f"{ARROWS['rise' if way == 'rise' else 'fall']} {turn}".strip()


def match(charts: list[MatchChart]) -> MatchResponse:
    by_id = {c.id: c for c in charts}
    candidates: dict[str, list[Shape]] = {}
    for chart in charts:
        series = _series(chart)
        n = len(chart.times)
        full = {}
        for k, (v, off) in series.items():
            full[k] = np.full(n, np.nan)
            full[k][off:off + len(v)] = v
        for kind, (values, offset) in series.items():
            # Divergence: the MACD is read against price, price against the MACD.
            partner = {"macd": "price", "price": "macd"}.get(kind)
            other = full[partner][offset:offset + len(values)] if partner in full else None
            candidates.setdefault(kind, []).extend(shapes(chart.id, kind, values, offset, other))
    boxes = {c.id: ChartBoxes() for c in charts}
    out = []
    for kind in ("price", "macd", "adx", "di"):
        for g in choose(group(candidates.get(kind, []))):
            letter = chr(ord("A") + len(out))
            color = COLORS[len(out) % len(COLORS)]
            first = next(iter(g.members.values()))
            parts = [p.label for p in first.legs]
            names = [c.name for p in first.legs for c in p.kids]
            arrows = "".join(ARROWS[x] for x in parts)
            members = []
            for chart_id, s in g.members.items():
                chart = by_id[chart_id]
                pane = getattr(boxes[chart_id], PANES[kind])
                low, high = _extent(chart, kind, s.start, s.end)
                pane.append(MatchBox(start=chart.times[s.start], end=chart.times[s.end], low=low, high=high,
                                     label=f"{letter} {KIND_NAMES[kind]} {arrows}", color=color))
                # The children inside the parent. A child paired with the first member's takes its number, so
                # the same number on two charts is the same child.
                number, offset_ = {}, 0
                for x, y in zip(first.legs, s.legs):
                    for i, j in (child_pairs(first, s, x, y) if s is not first else
                                 [(k, k) for k in range(len(y.kids))]):
                        number[(id(y), j)] = offset_ + i + 1
                    offset_ += len(x.kids)
                for p in s.legs:
                    for j, c in enumerate(p.kids):
                        lo, hi = _extent(chart, kind, c.start, c.end)
                        k = number.get((id(p), j))
                        pane.append(MatchBox(start=chart.times[c.start], end=chart.times[c.end], low=lo, high=hi,
                                             label=f"{letter}{k} {_short(c.name, kind)}" if k else f"{c.name} · unmatched",
                                             color=color if k else "#9e9e9e", dashed=True))
                members.append(MatchMember(chart=chart_id, start=chart.times[s.start], end=chart.times[s.end],
                                           children=[len(p.kids) for p in s.legs],
                                           child_names=[c.name for p in s.legs for c in p.kids]))
            errors = g.errors
            names_ = tests(kind)
            closest, weakest = names_[int(errors.argmin())], names_[int(errors.argmax())]
            on = [by_id[c].label for c in g.members]
            missing = [c.label for c in charts if c.id not in g.members]
            parent = " → ".join(parts)
            # The first member's children that every other member pairs.
            kept = set(range(1, len(names) + 1))
            for s in list(g.members.values())[1:]:
                paired, offset_ = set(), 0
                for x, y in zip(first.legs, s.legs):
                    paired |= {offset_ + i + 1 for i, _ in child_pairs(first, s, x, y)}
                    offset_ += len(x.kids)
                kept &= paired
            numbered = ", ".join(f"{letter}{i} {x}" for i, x in enumerate(names, 1) if i in kept)
            text = (f"{KIND_NAMES[kind]} {parent} on {', '.join(on)}"
                    + (f", not on {', '.join(missing)}" if missing else "")
                    + (f". Moves matched turn on turn: {numbered}." if kind in OUTLINES else
                       f". Children matched first, in order: {numbered or 'none on every chart'}"
                       f" ({len(kept)} of {len(names)} on {on[0]}). Then the parent.")
                    + f" {round(100 * g.similarity)}% alike: closest on {closest}, weakest on {weakest}.")
            out.append(MatchGroup(letter=letter, color=color, kind=kind, legs=parts, similarity=g.similarity,
                                  members=members, missing=missing, closest=closest, weakest=weakest,
                                  explanation=text))
    return MatchResponse(groups=out, charts=boxes)
