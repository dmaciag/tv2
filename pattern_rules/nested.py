"""Find turn_up patterns of every size on a screenshot, and which ones sit inside a bigger one."""

from dataclasses import dataclass, field, replace
from datetime import date, timedelta

import numpy as np

import trace_images
from reversal import Match, Rules, crosses, grade, is_match, measure

SIZES = (20, 30, 45, 65, 100, 160, 260)  # how many bars back to look for the top
SMALLER = 0.65  # a pattern ending at the same cross must be this much shorter to count as a separate one
PEAK = 4  # a top is the highest of this many bars on each side


@dataclass
class Found:
    match: Match
    fate: str  # what price did afterwards
    children: list["Found"] = field(default_factory=list)


class Chart:
    """A screenshot as one value per bar."""

    def __init__(self, name: str, spec: dict):
        start, end = spec["view"]
        traced, self.pixels = trace_images.trace(name, {**spec, "start": start, "end": end})
        self.spec = spec
        self.xs = np.arange(start, end + 0.5, spec["bar"])
        at = self.xs - start
        self.y = {k: np.interp(at, np.arange(len(v)), trace_images.fill(v)) for k, v in traced.items()}
        self.ready = max(int(np.flatnonzero(~np.isnan(traced[k]))[0] / spec["bar"]) for k in ("signal", "adx", "plus_di") if not np.isnan(traced[k]).all())
        # bars where the blue line is off the top of its panel, so its real height is not known
        blank = np.isnan(traced["macd"])
        self.hidden = np.array([blank[max(0, int(a) - 3) : int(a) + 4].all() for a in at])
        per = spec["adx_per_10"] / 10
        height = spec["price"][1] - spec["price"][0]
        self.lines = [
            np.exp(-self.y["price"] / height),  # the axis is a log one, so pixels are logs already
            spec["macd_zero"] - self.y["macd"],
            spec["macd_zero"] - self.y["signal"],
            *((spec["adx_zero"] - self.y[k]) / per for k in ("adx", "plus_di", "minus_di")),
        ]

    def day(self, bar: int) -> date:
        x0, d0, x1, d1 = self.spec["ticks"]
        a, b = date.fromisoformat(d0), date.fromisoformat(d1)
        return a + timedelta(days=round((self.xs[bar] - x0) / (x1 - x0) * (b - a).days))


def fate(price: np.ndarray, m: Match) -> str:
    after = np.log(price[m.cross + 1 :])
    below = np.flatnonzero(after < np.log(price[m.low]) - 0.005)  # half a percent of the panel: 2 to 4 pixels
    if len(below):
        return f"failed: new low {below[0] + 1} bars later"
    if len(after) < 5:
        return "too recent to tell"
    return "held: no new low on this chart"


def search(chart: Chart, rules: Rules = Rules()) -> tuple[list[Found], list[tuple[int, str]]]:
    """The outermost patterns with the smaller ones inside them, and the green crosses that were turned down."""
    price = chart.lines[0]
    best: dict[tuple[int, int], Match] = {}
    refused = []
    for x in crosses(chart.lines[4], chart.lines[5], rules.confirm):
        if x < chart.ready:
            continue
        tries = [measure(*chart.lines, x, replace(rules, lookback=size)) for size in SIZES]
        real = [m for m in tries if m and price[m.top] >= price[max(0, m.top - PEAK) : m.top + PEAK + 1].max()]
        good = [m for m in real if is_match(m, rules)]
        before = len(best)
        kept = None
        for m in sorted(good, key=lambda m: m.top):
            if kept is None or x - m.top <= SMALLER * (x - kept):
                best.setdefault((m.top, m.low), m)  # the first cross after a low is the signal
                kept = m.top
        if good and len(best) == before:
            refused.append((x, "fits too, but that low already gave a signal"))
        if not good:
            refused.append((x, why(chart, x, real, rules)))
    matches = sorted(best.values(), key=lambda m: (m.top - m.cross, m.cross))
    roots: list[Found] = []
    for m in matches:
        level = roots
        while True:
            parent = next((f for f in level if f.match.top <= m.top and m.cross <= f.match.cross), None)
            if parent is None:
                break
            level = parent.children
        level.append(Found(m, fate(price, m)))
    return roots, refused


def why(chart: Chart, x: int, tries: list[Match], rules: Rules) -> str:
    if chart.lines[1][x] <= chart.lines[2][x]:
        return "MACD still below its signal"
    if not tries:
        return "no fall long enough before it, or MACD not below zero"
    m = max(tries, key=lambda m: m.score)
    low = min((m.price, "price"), (m.macd, "MACD"), (m.adx_di, "ADX/DI"))
    return f"{low[1]} shape only {low[0]:.0f}, needs {rules.min_panel:.0f}"
