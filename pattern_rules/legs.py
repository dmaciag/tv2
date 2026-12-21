"""Split a fall into its legs, as many as it has: drop, pause, drop, pause ... and the last drop to the low.

A pause is a stretch in which price makes no clear new low for a good while, or bounces: sideways, bounce, or base when it
ends at the low. What is left between the pauses are the drops.

MACD, red and white react a little late, so a drop is measured on them from its start until the next drop starts.
"""

from dataclasses import dataclass

import numpy as np

# Shares of the whole fall, in price or in time.
NEW_LOW = 0.03  # a new low counts when it is this much lower
LONG = 0.12  # a pause lasts at least this long ...
HIGH, SHORT = 0.1, 0.05  # ... or bounces this high and lasts this long
SMALL = 0.06  # the smallest drop


@dataclass
class Leg:
    kind: str  # drop, sideways, bounce, base
    start: int
    end: int
    share: float  # of the whole fall; below 0 is a rise
    until: int = 0  # for the indicators
    macd_from: float = 0  # in units of the deepest MACD of the fall
    macd_to: float = 0
    macd_bar: int = 0
    clipped: bool = False  # MACD started off the top of the picture
    red: float = 0
    red_bar: int = 0
    white_from: float = 0
    white: float = 0
    white_bar: int = 0
    over: int | None = None  # bar where white goes above red

    @property
    def plunge(self) -> float:
        return self.macd_from - self.macd_to


def pause(price: np.ndarray, start: int, end: int, n: int) -> tuple[int, int] | None:
    """The biggest stretch of start..end in which price makes no clear new low."""
    best, found = 0.0, None
    floor = np.inf
    for a in range(start, end):
        if price[a] >= floor:
            continue
        floor = price[a]
        below = np.flatnonzero(price[a : end + 1] < price[a] - NEW_LOW)
        e = a + int(below[0]) - 1 if len(below) else end
        rise, length = price[a : e + 1].max() - price[a], (e - a) / n
        if (length >= LONG or (rise >= HIGH and length >= SHORT)) and length + rise > best:
            best, found = length + rise, (a, e)
    if found is None:
        return None
    a, e = found
    if e < end or price[a : e + 1].max() - price[a] >= HIGH:
        # it is over when price leaves the upper half for good, or for a flat one its own level
        rise = price[a : e + 1].max() - price[a]
        level = price[a] + (rise / 2 if rise >= HIGH else 0)
        e = a + int(np.flatnonzero(price[a : e + 1] >= level)[-1])
        near = max(a + 1, e - max(2, n // 20))
        e = near + int(price[near : e + 1].argmax())
    return (a, e) if e > a else None


def cut(price: np.ndarray, start: int, end: int, n: int) -> list[tuple[int, int]]:
    """Every pause between start and end, in order."""
    found = pause(price, start, end, n) if end - start >= 3 else None
    if found is None:
        return []
    return cut(price, start, found[0], n) + [found] + cut(price, found[1], end, n)


def outline(price: np.ndarray) -> list[tuple[str, int, int]]:
    n = len(price) - 1
    edges, at = [], 0
    for a, e in cut(price, 0, n, n):
        # a drop too small to matter belongs to the pause beside it
        if edges and price[at] - price[a] < SMALL:
            edges[-1] = (edges[-1][0], e)
        elif price[at] - price[a] < SMALL:
            edges.append((at, e))
        else:
            edges.append((a, e))
        at = e
    if edges and price[edges[-1][1]] - price[n] < SMALL:
        edges[-1] = (edges[-1][0], n)
    legs, at = [], 0
    for a, e in edges:
        if a > at:
            legs.append(("drop", at, a))
        legs.append(("bounce" if price[e] - price[a] >= SMALL else "base" if e == n else "sideways", a, e))
        at = e
    if at < n:
        legs.append(("drop", at, n))
    return legs


def split(lines, hidden, top: int, low: int, end: int) -> list[Leg]:
    close, macd, _, white, _, red = lines
    raw = np.log(close[top : low + 1])
    price = (raw - raw[-1]) / (raw[0] - raw[-1])
    legs = outline(price)
    found = [Leg(k, top + a, top + b, float(price[a] - price[b])) for k, a, b in legs]
    deepest = -macd[top : end + 1].min()
    drops = [leg for leg in found if leg.kind == "drop"]
    for i, leg in enumerate(drops):
        leg.until = drops[i + 1].start if i + 1 < len(drops) else end
    for leg in found:
        if leg.kind != "drop":
            leg.until = leg.end
        span = slice(leg.start, leg.until + 1)
        part = macd[span]
        if leg.kind == "drop":
            leg.macd_bar = leg.start + int(part.argmin())
            before = macd[leg.start : leg.macd_bar + 1]
            leg.macd_from, leg.macd_to = float(before.max() / deepest), float(part.min() / deepest)
            leg.clipped = bool(hidden[leg.start : leg.macd_bar + 1].any())
        else:
            leg.macd_bar = leg.start + int(part.argmax())
            leg.macd_from, leg.macd_to = float(part.min() / deepest), float(part.max() / deepest)
        leg.red_bar = leg.start + int(red[span].argmax())
        leg.red = float(red[leg.red_bar])
        # the hump that this drop makes: the highest white after its lowest point
        base = leg.start + int(white[leg.start : max(leg.end, leg.start + 1) + 1].argmin())
        leg.white_bar = base + int(white[base : leg.until + 1].argmax())
        leg.white_from, leg.white = float(white[base]), float(white[leg.white_bar])
        cross = [x for x in range(base + 1, leg.until + 1) if white[x] > red[x] and white[x - 1] <= red[x - 1]]
        leg.over = cross[0] if cross else None
    return found
