"""Find the reversal a chart is showing now, and the pieces inside it: the yellow box and its children."""

from dataclasses import dataclass, replace

import numpy as np

from app.shapes.names import smooth
from app.shapes.reversal import Match, Rules, crosses, is_match, measure

SIZES = (20, 30, 45, 65, 100, 160, 260)  # how many bars back to look for the top
PEAK = 4  # a top is the highest of this many bars on each side
RECENT = 15  # a pattern whose last bar is further back than this is history, not a possible reversal
CLOSING = 0.6  # red and green must have closed this much of their widest gap for a cross to count as coming
NEW_LOW = 0.01  # of the fall; a close this far under the low ends the pattern
CLIMB = 0.2  # of the fall; a smaller rise before the top is not a climb
# A pullback before the climb ends it, going back, if price fell at least this much of the rise to the top, and of the fall
# after it: what came before is another mountain, not part of this one.
PULLBACK = (0.5, 0.2)
SAME_TOP = 0.08  # of the fall; tops this close to each other are one flat top. The fall starts at the last of them
FLAT = 0.15  # of the fall; with a deeper dip between them they are two mountains, not one flat top
REACH = 1.25  # the climb is looked for this many lengths of the fall before the flat top
FIRST_DROP = 0.6  # of the fall; the first mountain ends before this much of it, if the fall pauses there at all
PAUSE = 0.12  # of the fall; a smaller rise or hold does not split it
TURN = 0.13  # of the MACD box; a smaller wiggle is not a low
RED_TURN = 0.1  # the same for the red line
NEAR = 0.3  # of the box; how far the red low may be from the MACD low it goes with
FINAL = 0.6  # of the box; a last MACD low after this is the final turn up, and stays inside the last piece
LEG = 0.12  # of the MACD box; the smallest numbered leg
STRAIGHT = 0.85  # R squared; a leg that one line fits worse than this is cut where it bends
SHORT_PIECE = 0.08  # of the box's bars

RULES = Rules()


@dataclass
class Chart:
    """One value per bar for each line."""

    lines: list[np.ndarray]  # close, macd, signal, adx, +di, -di
    ready: int  # the first bar that has them all


@dataclass
class Found:
    match: Match
    status: str  # "confirmed": green crossed and stayed above red. "forming": it has yet to
    closed: float  # how much of the widest red to green gap has closed, 1 once crossed


@dataclass
class Piece:
    panel: str
    name: str
    start: int
    end: int


@dataclass
class Leg:
    """A line of best fit through every bar between two turns of MACD."""

    piece: str
    number: int
    start: int
    end: int
    from_value: float
    to_value: float
    fit: float  # R squared


def widest(chart: Chart, x: int, rules: Rules = RULES) -> Match | None:
    """The biggest pattern ending at bar x."""
    price = chart.lines[0]
    best = None
    for size in SIZES:
        first = max(chart.ready, x - size)
        m = measure(*chart.lines, x, replace(rules, lookback=x - first))
        if m is None or (best and m.top >= best.top) or not is_match(m, rules):
            continue
        if price[m.top] >= price[max(0, m.top - PEAK) : m.top + PEAK + 1].max():
            best = m
        if first == chart.ready:
            break
    return last_peak(chart, best, rules) if best else None


def last_peak(chart: Chart, m: Match, rules: Rules = RULES) -> Match:
    """The same pattern from the last peak of a flat top, where the big drop starts, and not from its highest one."""
    line = np.log(chart.lines[0])
    fall = line[m.top] - line[m.low]
    least = line[m.top] - SAME_TOP * fall
    for t in range(m.low - PEAK, m.top, -1):
        if line[t] >= least and line[t] >= line[t - PEAK : t + PEAK + 1].max():
            if line[m.top : t].min() < line[m.top] - FLAT * fall:
                continue
            later = measure(*chart.lines, m.cross, replace(rules, lookback=m.cross - t))
            return later if later and later.top == t and is_match(later, rules) else m
    return m


def has_new_low(price: np.ndarray, m: Match, until: int) -> bool:
    fall = np.log(price[m.top] / price[m.low])
    after = price[m.cross + 1 : until + 1]
    return bool(len(after) and np.log(after.min() / price[m.low]) < -NEW_LOW * fall)


def forming(chart: Chart, x: int, rules: Rules = RULES) -> Found | None:
    """A pattern that has everything at bar x but the green cross, which looks close."""
    adx, green, red = chart.lines[3:6]
    m = widest(chart, x, rules)
    if m is None:
        return None
    gap = red[m.top : x + 1] - green[m.top : x + 1]
    closed = 1 - (red[x] - green[x]) / gap.max()
    return Found(m, "forming", float(min(closed, 1))) if closed >= CLOSING else None


def current(chart: Chart, last: int | None = None, rules: Rules = RULES) -> Found | None:
    """The newest reversal at bar `last` that is still standing. It never looks at later bars."""
    price, _, _, _, green, red = chart.lines
    last = len(price) - 1 if last is None else last
    first = max(chart.ready + 1, last - RECENT)
    if last <= chart.ready + rules.min_fall:
        return None
    if not (green > red)[last - rules.confirm : last + 1].all():
        found = forming(chart, last, rules)
        if found:
            return found
    for x in reversed(crosses(green[first - 1 : last + 1], red[first - 1 : last + 1], rules.confirm)):
        m = widest(chart, first - 1 + x, rules)
        if m and not has_new_low(price, m, last):
            return Found(m, "confirmed", 1.0)
    return None


def climb_start(price: np.ndarray, m: Match) -> int:
    """Where the last rise into the top began: the low after the last big pullback, however high price had been before.

    It looks back no further than REACH times the length of the fall, counted from where the flat top began.
    """
    line = np.log(price[: m.top + 1])
    top = line[m.top]
    fall = top - np.log(price[m.low])
    start = m.top
    reach = round(REACH * (m.cross - m.top))
    until = m.top - reach
    for i in range(m.top - 1, -1, -1):
        if i < until or line[i] - top > SAME_TOP * fall:
            break
        if line[i] >= top - SAME_TOP * fall:
            until = i - reach
        if line[i] < line[start]:
            start = i
        rise = top - line[start]
        if rise >= CLIMB * fall and line[i] - line[start] >= max(PULLBACK[0] * rise, PULLBACK[1] * fall):
            break
    return start if top - line[start] >= CLIMB * fall and m.top - start > 1 else m.top


def turns(line: np.ndarray, threshold: float) -> list[int]:
    """Bars where the line turns by at least `threshold`, tops and bottoms in turn, without its two ends."""
    out, high, low, way = [], 0, 0, 0
    for i in range(1, len(line)):
        high, low = (i if line[i] > line[high] else high), (i if line[i] < line[low] else low)
        if way >= 0 and line[high] - line[i] >= threshold:
            if way or high:
                out.append(high)
            way, low = -1, i
        elif way <= 0 and line[i] - line[low] >= threshold:
            if way or low:
                out.append(low)
            way, high = 1, i
    return out


def bottoms(line: np.ndarray, threshold: float) -> list[int]:
    points = turns(line, threshold)
    return [p for p in points if line[p] <= line[max(0, p - 1) : p + 2].min() + 1e-12 and _is_bottom(line, p, points)]


def _is_bottom(line: np.ndarray, p: int, points: list[int]) -> bool:
    i = points.index(p)
    other = line[points[i + 1]] if i + 1 < len(points) else line[points[i - 1]] if i else line[0]
    return line[p] < other


MOUNTAIN = "first big mountain"


def price_pieces(price: np.ndarray, m: Match, climb: int) -> list[Piece]:
    """The first mountain, the rise, hold or slower drop that interrupts the fall the most, and the second drop.

    The mountain is one shape: the climb to the top and the first drop from it.
    """
    fall = np.log(price[m.top : m.low + 1])
    n = len(fall) - 1
    height = fall[0] - fall[-1]
    # Height above the straight line from top to low: the pause is where this gains the most.
    over = fall - np.linspace(fall[0], fall[-1], n + 1)
    edge = max(2, round(SHORT_PIECE * n))
    inner = over[edge : n - edge + 1]
    if len(inner) > 2:
        gains = inner - np.minimum.accumulate(inner)
        early = np.where(fall[0] - fall[edge : n - edge + 1] <= FIRST_DROP * height, inner, np.inf)
        early_gains = inner - np.minimum.accumulate(early)
        if early_gains.max() >= PAUSE * height:
            inner, gains = early, early_gains
        j = edge + int(gains.argmax())
        i = edge + int(inner[: j - edge + 1].argmin())
        if j > i + 1 and over[j] - over[i] >= PAUSE * height:
            rise = fall[j] - fall[i]
            # A slower stretch can still lose ground; then it is neither a rise nor a hold.
            name = "rise" if rise >= PAUSE * height else "hold" if rise > -PAUSE * height else "slower drop"
            return [
                Piece("price", MOUNTAIN if climb < m.top else "first drop", climb, m.top + i),
                Piece("price", name, m.top + i, m.top + j),
                Piece("price", "second drop", m.top + j, m.low),
            ]
    return [Piece("price", "mountain" if climb < m.top else "drop", climb, m.low)]


def macd_pieces(macd: np.ndarray, m: Match) -> list[Piece]:
    """Bottom to bottom. The last one always runs to the edge of the yellow box, with the final low inside it."""
    part = smooth(macd[m.top : m.cross + 1])
    n = len(part) - 1
    lows = [b for b in bottoms(part, TURN * np.ptp(part)) if SHORT_PIECE * n <= b <= (1 - SHORT_PIECE) * n]
    if lows and lows[-1] > FINAL * n:
        lows.pop()
    cuts = [m.top, *(m.top + b for b in lows), m.cross]
    return [Piece("macd", f"M{i + 1}", a, b) for i, (a, b) in enumerate(zip(cuts, cuts[1:]))]


def adx_pieces(red: np.ndarray, m: Match, macd: list[Piece]) -> list[Piece]:
    """Cut at the lows of the red line (-DI), the one nearest each place MACD is cut."""
    part = smooth(red[m.top : m.cross + 1])
    n = len(part) - 1
    lows = [b for b in bottoms(part, RED_TURN * np.ptp(part)) if SHORT_PIECE * n <= b <= (1 - SHORT_PIECE) * n]
    cuts = [m.top]
    for piece in macd[:-1]:
        near = [b for b in lows if m.top + b > cuts[-1] and abs(m.top + b - piece.end) <= NEAR * n]
        if near:
            cuts.append(m.top + min(near, key=lambda b: abs(m.top + b - piece.end)))
    cuts.append(m.cross)
    return [Piece("adx", f"A{i + 1}", a, b) for i, (a, b) in enumerate(zip(cuts, cuts[1:]))]


def fitted(v: np.ndarray) -> tuple[float, float, float, np.ndarray]:
    """The line of best fit: its first and last value, R squared, and how far each bar is from it."""
    t = np.arange(len(v))
    slope, start = np.polyfit(t, v, 1)
    off = v - start - slope * t
    fit = 1 - (off**2).sum() / max(((v - v.mean()) ** 2).sum(), 1e-300)
    return float(start), float(start + slope * t[-1]), float(fit), off


def straight_parts(v: np.ndarray, a: int, b: int, shortest: int, splits: int = 2) -> list[int]:
    """The bars where a to b has to be cut for one line to fit each part: where it bends the most."""
    *_, fit, off = fitted(v[a : b + 1])
    inner = np.abs(off[shortest : len(off) - shortest])
    if fit >= STRAIGHT or not splits or not len(inner):
        return []
    cut = a + shortest + int(inner.argmax())
    return [
        *straight_parts(v, a, cut, shortest, splits - 1), cut, *straight_parts(v, cut, b, shortest, splits - 1),
    ]  # fmt: skip


def macd_legs(macd: np.ndarray, pieces: list[Piece]) -> list[Leg]:
    out = []
    first, last = pieces[0].start, pieces[-1].end
    size = LEG * np.ptp(macd[first : last + 1])
    shortest = max(3, round(SHORT_PIECE * (last - first)))
    for piece in pieces:
        part = macd[piece.start : piece.end + 1]
        points = [0, *turns(smooth(part), size), len(part) - 1]
        points = [p for i, p in enumerate(points) if i == 0 or p - points[i - 1] >= 2 or p == len(part) - 1]
        points = sorted({*points, *(c for a, b in zip(points, points[1:]) for c in straight_parts(part, a, b, shortest))})
        ends = [(a, b) for a, b in zip(points, points[1:]) if b - a >= 2]
        for i, (a, b) in enumerate(ends):
            start, end, fit, _ = fitted(part[a : b + 1])
            out.append(Leg(piece.name, i + 1, piece.start + a, piece.start + b, start, end, fit))
    return out


def pieces(chart: Chart, m: Match) -> list[Piece]:
    """Every box of the pattern. Each panel's yellow box, named "1", comes before its children."""
    climb = climb_start(chart.lines[0], m)
    macd = macd_pieces(chart.lines[1], m)
    return [
        Piece("price", "1", climb, m.cross), *price_pieces(chart.lines[0], m, climb),
        Piece("macd", "1", m.top, m.cross), *macd,
        Piece("adx", "1", m.top, m.cross), *adx_pieces(chart.lines[5], m, macd),
    ]  # fmt: skip
