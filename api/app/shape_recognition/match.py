"""How alike each ratio's range is to each library shape: the timing selection logic of GLOBAL_RULES.md.

First the time range, fixed before any matching. Historical: from the first bar to the bottom before the boom (the
low with the biggest rise after it), and a few bars of the turn up. Not historical: the whole chart.

Then the timeframe. Each example of a shape is kept at two timeframes: a denoised one and a granular one. A ratio
is compared at its timeframes whose range has about as many bars as the example's, and the best of them is its
match at that level.

The range and the example, each squeezed to the same number of points, are compared whole, by correlation, on log
price (the line of best fit) and on MACD of log price; and by how rough each is from bar to bar. Child shapes are
cut where the example's are, the cuts moved until each piece is most like the example's, and reported with the
names of their swings (app/shapes/names.py). Runs in worker processes.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.arithmetic.bars import FIELDS, formula_bars
from app.arithmetic.expression import parse
from app.indicators.base import ema
from app.patterns.ratios import DailyPrices
from app.shape_recognition.library import Rules
from app.shapes.bars import timeframe_bars
from app.shapes.names import macd_shape, price_shape

# Hours, days and weeks the page offers. Hours are cut from 1H bars (4H has its own), the rest from daily ones.
TIMEFRAMES = (
    "1h", "2h", "3h", "4h",
    "1d", "2d", "3d", "4d", "5d", "6d", "7d",
    "1wk", "2wk", "3wk", "4wk", "5wk",
)  # fmt: skip
POINTS = 48  # the whole shape is squeezed to this many points
CHILD_POINTS = 24  # and each child to this many
SHORTEST = 30  # bars in a range, after the warm-up
WARM_UP = 34  # bars before MACD and its signal mean anything
BELOW_ZERO = 0.9  # a shape with its MACD below zero: at least this share of the range's MACD is
ORIGIN_SLACK = 5 * 86_400  # intraday bars that start this much after the daily ones do not reach the series' start
FEWEST_IN_CHILD = 5  # bars


def source(timeframe: str) -> str:
    """The bars a timeframe is made from."""
    return "4h" if timeframe == "4h" else "1h" if timeframe.endswith("h") else "1d"


def cut(bars: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """Bars of a source put on a timeframe, merged as the Charts page merges them."""
    if not timeframe.endswith("h"):
        return timeframe_bars(bars, timeframe)
    size = 1 if timeframe == "4h" else int(timeframe[:-1])
    if size == 1 or bars.empty:
        return bars[["open", "high", "low", "close"]]
    # As the page does: the bars of each day (UTC) in groups of `size`, the first group starting with its first bar.
    day = bars.index.to_numpy() // 86_400
    new_day = np.diff(day, prepend=day[0] - 1) != 0
    slot = np.arange(len(day)) - np.maximum.accumulate(np.where(new_day, np.arange(len(day)), 0))
    group = np.cumsum(new_day | (slot % size == 0))
    first = np.flatnonzero(np.diff(group, prepend=0))
    last = np.append(first[1:], len(bars)) - 1
    return pd.DataFrame(
        {
            "open": bars["open"].to_numpy()[first],
            "high": np.maximum.reduceat(bars["high"].to_numpy(), first),
            "low": np.minimum.reduceat(bars["low"].to_numpy(), first),
            "close": bars["close"].to_numpy()[last],
        },
        index=bars.index[first],
    )


def ratio_bars(prices: DailyPrices, ratio: str, unit: int) -> pd.DataFrame:
    """A ratio's bars; `prices.days` are times in units of `unit` seconds."""
    node = parse(ratio)
    tickers = node.tickers()
    shared = np.logical_and.reduce([prices.present[t] for t in tickers])
    bars, usable = formula_bars(node, lambda f: {t: prices.fields[f][t][shared] for t in tickers})
    return pd.DataFrame({f: bars[f][usable] for f in FIELDS}, index=prices.days[shared][usable] * unit)


@dataclass(frozen=True)
class Level:
    """One panel of an example: the whole of it and its children, squeezed, with their names."""

    whole: np.ndarray
    children: tuple[np.ndarray, ...]
    splits: tuple[float, ...]  # where each child after the first begins, as a share of the range
    code: str  # swings of the whole, such as "UDU"
    child_codes: tuple[str, ...]


@dataclass(frozen=True)
class Reference:
    """One example of a shape, on one timeframe."""

    price: Level
    macd: Level
    timeframe: str
    level: str  # "denoised" or "granular"
    bars: int  # in its range, after the warm-up
    rough: float


@dataclass(frozen=True)
class Target:
    shape: str
    name: str
    macd_below_zero: bool
    child_names: dict[str, tuple[str, ...]]
    examples: tuple[Reference, ...]
    rules: Rules = Rules()


@dataclass
class Found:
    ratio: str
    timeframe: str
    level: str  # "denoised" or "granular"
    shape: str
    shape_name: str
    shape_timeframe: str  # the example's
    similarity: float  # price × MACD × rough likeness
    price: float  # the whole range
    macd: float
    rough: float  # how alike the two are in bar-to-bar noise
    child_price: float  # its children
    child_macd: float
    price_name: str
    macd_name: str
    price_children: str  # names of the children, joined by " → "
    macd_children: str
    names_alike: int  # of the names, how many have the example's swings
    names_total: int
    macd_names_match: bool  # whether the MACD's whole shape and every child have the example's swings
    start: int  # Unix seconds
    end: int
    price_splits: list[int]  # when each child after the first begins
    macd_splits: list[int]
    bars: int
    bars_ago: int
    span: str  # "history": to the bottom before the boom; "whole": the whole chart
    bottom: int | None  # history: the bottom before the boom
    boom: int | None  # and the boom


@dataclass
class RatioMatches:
    ratio: str
    found: list[Found]
    no_data: bool = False


def _standard(rows: np.ndarray) -> np.ndarray:
    """Each row with its mean taken off and divided by its spread. Flat rows become zeros."""
    rows = rows - rows.mean(axis=-1, keepdims=True)
    spread = np.sqrt((rows**2).sum(axis=-1, keepdims=True))
    return np.divide(rows, spread, out=np.zeros_like(rows), where=spread > 0)


def _squeeze(line: np.ndarray, starts: np.ndarray, length: int, points: int = POINTS) -> np.ndarray:
    """The stretches of `length` bars from each start, each as `points` points on straight lines between bars."""
    at = starts[:, None] + np.linspace(0, length - 1, points)[None, :]
    low = np.floor(at).astype(int)
    high = np.minimum(low + 1, len(line) - 1)
    part = at - low
    return line[low] * (1 - part) + line[high] * part


def _piece(line: np.ndarray, a: int, b: int, points: int) -> np.ndarray:
    return _standard(_squeeze(line, np.array([a]), b - a + 1, points))[0]


def lines(bars: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Log close, and MACD of it: every part of the chart weighs the same, whatever the price was then."""
    with np.errstate(divide="ignore", invalid="ignore"):
        price = np.log(bars["close"].to_numpy(dtype=float))
    series = pd.Series(price)
    return price, (ema(series, 12) - ema(series, 26)).to_numpy(dtype=float)


def roughness(price: np.ndarray, a: int, z: int) -> float:
    """Bar-to-bar noise against the range's height, made fair between ranges of different numbers of bars."""
    seg = price[a : z + 1]
    return float(np.abs(np.diff(seg)).mean() / max(float(np.ptp(seg)), 1e-9) * np.sqrt(len(seg)))


def _named(panel: str, v: np.ndarray) -> tuple[str, str]:
    return price_shape(v) if panel == "price" else macd_shape(v)


def _bounds(start: int, end: int, cuts: list[int]) -> list[tuple[int, int]]:
    edges = [start, *cuts, end]
    return [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]


def level(panel: str, line: np.ndarray, start: int, end: int, cuts: list[int]) -> Level:
    pieces = _bounds(start, end, cuts)
    return Level(
        whole=_piece(line, start, end, POINTS),
        children=tuple(_piece(line, a, b, CHILD_POINTS) for a, b in pieces),
        splits=tuple((c - start) / (end - start) for c in cuts),
        code=_named(panel, line[start : end + 1])[1],
        child_codes=tuple(_named(panel, line[a : b + 1])[1] for a, b in pieces),
    )


def reference(
    bars: pd.DataFrame, start: int, end: int, cuts: dict[str, list[int]], timeframe: str = "", kind: str = "denoised"
) -> Reference:
    """An example from its bars, from bar `start` (after the warm-up) to bar `end`, its children cut at `cuts`."""
    start = max(start, WARM_UP)
    cuts = {p: [c for c in v if start < c < end] for p, v in cuts.items()}
    price, macd = lines(bars)
    return Reference(
        level("price", price, start, end, cuts["price"]), level("macd", macd, start, end, cuts["macd"]),
        timeframe, kind, end - start + 1, roughness(price, start, end),
    )  # fmt: skip


def _children(line: np.ndarray, start: int, end: int, ref: Level) -> tuple[float, list[int]]:
    """How alike the children are at their best cuts, as a correlation, and those cuts."""
    if not ref.splits:
        return float(np.dot(_piece(line, start, end, POINTS), ref.whole)), []
    length = end - start
    cuts = [start + round(s * length) for s in ref.splits]

    def score(c: list[int]) -> float:
        return float(np.mean([np.dot(_piece(line, a, b, CHILD_POINTS), r) for (a, b), r in zip(_bounds(start, end, c), ref.children)]))

    best = score(cuts)
    step = max(1, length // 30)
    for _ in range(2):  # each cut in turn, moved to its best place between its neighbours
        for i in range(len(cuts)):
            low = (cuts[i - 1] if i else start) + FEWEST_IN_CHILD
            high = (cuts[i + 1] if i + 1 < len(cuts) else end) - FEWEST_IN_CHILD
            for at in range(low, high + 1, step):
                tried = cuts[:i] + [at] + cuts[i + 1 :]
                s = score(tried)
                if s > best:
                    best, cuts = s, tried
    return best, cuts


@dataclass(frozen=True)
class Span:
    """The time range of a chart that is matched, from bar `start` to bar `end`, both in."""

    start: int
    end: int
    kind: str  # "history" or "whole"
    bottom: int | None = None
    boom: int | None = None


def bottom_and_boom(bars: pd.DataFrame, rules: Rules) -> tuple[int, int | None] | None:
    """The bottom before the boom: of the lows from `first_bottom` on, the one with the biggest rise after it
    (the highest later high against it). The boom: the first close after it above every high before it."""
    high, low, close = (bars[f].to_numpy(dtype=float) for f in ("high", "low", "close"))
    if len(bars) <= rules.first_bottom + 1:
        return None
    later = np.maximum.accumulate(high[::-1])[::-1]  # the highest high from each bar on
    with np.errstate(divide="ignore", invalid="ignore"):
        gain = np.append(later[1:], 0) / low
    gain[: rules.first_bottom] = 0
    gain[~np.isfinite(gain)] = 0
    if gain.max() <= 1:
        return None
    bottom = int(gain.argmax())
    up = np.flatnonzero(close[bottom:] > high[:bottom].max())
    return bottom, bottom + int(up[0]) if len(up) else None


def span(bars: pd.DataFrame, rules: Rules, historical: bool) -> Span | None:
    """Deterministic, before any matching. Historical: the first bar to the bottom before the boom and a few bars
    of the turn up; none if there is no boom yet, as a shape still forming is not history. Else the whole chart."""
    if not historical:
        return Span(WARM_UP, len(bars) - 1, "whole") if len(bars) - WARM_UP >= SHORTEST else None
    found = bottom_and_boom(bars, rules)
    if not found or found[1] is None:
        return None
    bottom, boom = found
    end = min(boom - 1, bottom + max(rules.min_turn, round(rules.turn_share * bottom)), len(bars) - 1)
    return Span(WARM_UP, end, "history", bottom, boom) if end - WARM_UP + 1 >= SHORTEST else None


@dataclass
class Measured:
    """One ratio on one timeframe: its range and lines."""

    timeframe: str
    bars: pd.DataFrame
    span: Span
    price: np.ndarray
    macd: np.ndarray
    whole_price: np.ndarray
    whole_macd: np.ndarray
    rough: float
    below_zero: float  # share of the range's MACD below zero


def measure(bars: pd.DataFrame, timeframe: str, rules: Rules, historical: bool) -> Measured | None:
    s = span(bars, rules, historical)
    if s is None:
        return None
    price, macd = lines(bars)
    seg = slice(s.start, s.end + 1)
    if not (np.isfinite(price[seg]).all() and np.isfinite(macd[seg]).all()):
        return None
    return Measured(
        timeframe, bars, s, price, macd, _piece(price, s.start, s.end, POINTS), _piece(macd, s.start, s.end, POINTS),
        roughness(price, s.start, s.end), float((macd[seg] < 0).mean()),
    )  # fmt: skip


def score(m: Measured, ref: Reference, rules: Rules) -> tuple[float, float, float, float]:
    """Similarity, and its parts: price and MACD correlations, and rough likeness."""
    p = float(np.dot(m.whole_price, ref.price.whole))
    mc = float(np.dot(m.whole_macd, ref.macd.whole))
    rough = min(m.rough, ref.rough) / max(m.rough, ref.rough, 1e-9)
    return max(p, 0) * max(mc, 0) * rough**rules.rough_power, p, mc, rough


def found(ratio: str, target: Target, ref: Reference, m: Measured, scored) -> Found:
    total, p, mc, rough = scored
    s, at = m.span, m.bars.index
    cp, price_cuts = _children(m.price, s.start, s.end, ref.price)
    cm, macd_cuts = _children(m.macd, s.start, s.end, ref.macd)
    named = {}
    for panel, line, cuts in (("price", m.price, price_cuts), ("macd", m.macd, macd_cuts)):
        named[panel] = (_named(panel, line[s.start : s.end + 1]), [_named(panel, line[a : b + 1]) for a, b in _bounds(s.start, s.end, cuts)])
    alike = [named[panel][0][1] == getattr(ref, panel).code for panel in ("price", "macd")] + [
        code == want for panel in ("price", "macd")
        for (_, code), want in zip(named[panel][1], getattr(ref, panel).child_codes)
    ]  # fmt: skip
    macd_match = named["macd"][0][1] == ref.macd.code and all(
        code == want for (_, code), want in zip(named["macd"][1], ref.macd.child_codes)
    )
    return Found(
        ratio=ratio, timeframe=m.timeframe, level=ref.level, shape=target.shape, shape_name=target.name,
        shape_timeframe=ref.timeframe, similarity=round(total * 100, 1), price=round(max(p, 0) * 100, 1),
        macd=round(max(mc, 0) * 100, 1), rough=round(rough * 100, 1),
        child_price=round(max(cp, 0) * 100, 1), child_macd=round(max(cm, 0) * 100, 1),
        price_name=named["price"][0][0], macd_name=named["macd"][0][0],
        price_children=" → ".join(n for n, _ in named["price"][1]),
        macd_children=" → ".join(n for n, _ in named["macd"][1]),
        names_alike=sum(alike), names_total=len(alike), macd_names_match=macd_match,
        start=int(at[s.start]), end=int(at[s.end]),
        price_splits=[int(at[c]) for c in price_cuts], macd_splits=[int(at[c]) for c in macd_cuts],
        bars=s.end - s.start + 1, bars_ago=len(m.bars) - 1 - s.end, span=s.kind,
        bottom=None if s.bottom is None else int(at[s.bottom]), boom=None if s.boom is None else int(at[s.boom]),
    )  # fmt: skip


def matches(ratio: str, measured: list[Measured], targets: list[Target]) -> list[Found]:
    """For each shape and level, the ratio's timeframe most like any of its examples, among those whose range has
    about as many bars as that example's."""
    out = []
    for t in targets:
        for kind in ("denoised", "granular"):
            top = None
            for ref in (r for r in t.examples if r.level == kind):
                for m in measured:
                    n = m.span.end - m.span.start + 1
                    if not ref.bars / t.rules.bar_factor <= n <= ref.bars * t.rules.bar_factor:
                        continue
                    if t.macd_below_zero and m.below_zero < BELOW_ZERO:
                        continue
                    scored = score(m, ref, t.rules)
                    if top is None or scored[0] > top[0][0]:
                        top = (scored, ref, m)
            if top:
                out.append(found(ratio, t, top[1], top[2], top[0]))
    return out


def search(
    prices: dict[str, DailyPrices], ratio: str, targets: list[Target], timeframes: list[str], historical: bool = True
) -> RatioMatches:
    result = RatioMatches(ratio, [])
    daily = {}
    tickers = parse(ratio).tickers()
    rules = targets[0].rules if targets else Rules()  # the range rules are global, so the same for every shape
    measured = []
    for timeframe in timeframes:
        s = source(timeframe)
        if s not in prices or not tickers <= prices[s].present.keys():
            continue  # a ticker without these bars
        if s not in daily:
            daily[s] = ratio_bars(prices[s], ratio, 1 if s != "1d" else 86_400)
        bars = cut(daily[s], timeframe)
        if bars.empty:
            continue
        if s != "1d" and historical:
            # Yahoo keeps only two years of hourly bars: unless the ratio began inside them, its start is not there.
            if "1d" not in daily and "1d" in prices and tickers <= prices["1d"].present.keys():
                daily["1d"] = ratio_bars(prices["1d"], ratio, 86_400)
            origin = daily["1d"].index[0] if "1d" in daily and not daily["1d"].empty else None
            if origin is None or bars.index[0] > origin + ORIGIN_SLACK:
                continue
        m = measure(bars, timeframe, rules, historical)
        if m:
            measured.append(m)
    result.found = matches(ratio, measured, targets)
    result.no_data = bool(daily) and all(b.empty for b in daily.values())
    return result


# Set once in each worker process, rather than sent with every batch.
_prices: dict[str, DailyPrices]
_targets: list[Target]
_timeframes: list[str]
_historical: bool


def start_worker(prices: dict[str, DailyPrices], targets: list[Target], timeframes: list[str], historical: bool) -> None:
    global _prices, _targets, _timeframes, _historical
    _prices, _targets, _timeframes, _historical = prices, targets, timeframes, historical


def search_batch(batch: list[str]) -> list[RatioMatches]:
    return [search(_prices, ratio, _targets, _timeframes, _historical) for ratio in batch]
