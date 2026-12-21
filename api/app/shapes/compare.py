"""A chart put on another timeframe: find its pattern again there."""

from dataclasses import dataclass, replace

import numpy as np

from app.shapes.finder import RULES, Chart, pieces, widest
from app.shapes.likeness import Box, box, overall, references
from app.shapes.reversal import Match, crosses, measure

OVERLAP = 0.5  # a pattern is the same one if they share at least this much of their time
FEWEST = 12  # bars from top to end; with fewer there are no shapes to draw


@dataclass
class Placed:
    match: Match
    scored: bool  # whether the rules could score it at all
    note: str = ""


def exact(c: Chart, top: int, end: int) -> Placed | None:
    """The pattern with its top and end on these bars."""
    if not c.ready <= top < end < len(c.lines[0]):
        return None
    m = measure(*c.lines, end, replace(RULES, lookback=end - top))
    return Placed(m, True) if m and m.top == top else None


def same_time(c: Chart, times: np.ndarray, top: int, end: int) -> Placed | None:
    """The pattern over the same stretch of time. If the rules find none there, the stretch itself, from its top."""
    first, last = (int(np.searchsorted(times, t, side="right")) - 1 for t in (top, end))
    if first < 0 or last - first < FEWEST:
        return None
    best, shared = None, OVERLAP
    reach = max(2, round(0.1 * (last - first)))
    for x in range(max(c.ready + 1, last - reach), min(len(times), last + reach + 1)):
        green_leads = c.lines[4][x] > c.lines[5][x]
        if not (x == last or (green_leads and c.lines[4][x - 1] <= c.lines[5][x - 1])):
            continue
        m = widest(c, x)
        if m:
            overlap = (min(last, x) - max(first, m.top)) / (max(last, x) - min(first, m.top))
            if overlap > shared:
                best, shared = m, overlap
    if best:
        return Placed(best, True)

    near = max(1, round(0.08 * (last - first)))
    a = max(c.ready, first - near)
    if first + near <= a:
        return None
    t = a + int(c.lines[0][a : first + near + 1].argmax())
    low = t + int(c.lines[0][t : last + 1].argmin())
    if last - t < FEWEST or low - t < FEWEST // 2:
        return None
    m = measure(*c.lines, last, replace(RULES, lookback=last - t))
    if m and m.top == t:
        return Placed(m, True, "Under the rules' minimum on this timeframe")
    return Placed(Match(t, low, last, last, 0, 0, 0, 0, {}), False, f"No match on this timeframe: {_why(c, t, low, last)}")


def most_alike(c: Chart, other: Box) -> Placed | None:
    """Of every pattern on the chart, the one most like another chart's."""
    found = {}
    for x in crosses(c.lines[4], c.lines[5], RULES.confirm):
        m = widest(c, x) if x > c.ready else None
        if m:
            found.setdefault((m.top, m.low), m)
    if not found:
        return None
    matches = list(found.values())
    boxes = [box(c.lines, m.top, m.cross, pieces(c, m)) for m in matches]
    alike = overall(references().likeness(other, boxes), other, boxes)
    return Placed(matches[int(alike.argmax())], True)


def _why(c: Chart, t: int, low: int, x: int) -> str:
    _, macd, signal, _, green, red = c.lines
    if low - t < RULES.min_fall:
        return f"the fall is {low - t} bars, needs {RULES.min_fall}"
    if macd[t : x + 1].min() >= 0:
        return "MACD never goes below 0"
    if macd[x] <= signal[x]:
        return "MACD is under its signal"
    if not (red > green)[t : x + 1].any():
        return "-DI never leads +DI"
    return "MACD is already too far above 0"


def is_confirmed(c: Chart, x: int) -> bool:
    """Whether green is above red at bar x and has stayed there for long enough, before or after it."""
    up = c.lines[4] > c.lines[5]
    stay = RULES.confirm + 1
    return bool(up[x] and (up[max(0, x - stay + 1) : x + 1].all() or (x + stay <= len(up) and up[x : x + stay].all())))
