"""The three-way reversal as a formula: one score for price, one for MACD, one for ADX and DI, and one for all three.

It looks at every bar where +DI (green) crosses above -DI (red) and stays there for `confirm` bars, and asks whether
the three panels up to that bar have the shapes measured in the screenshots. It never looks at later bars.

T = highest close of the last `lookback` bars, B = lowest close since T, X = the cross. Heights are logs of price.

  price   steady   = |correlation of price with time, T to B|             a long steady fall
          turn     = (price at X - price at B) / (price at T - price at B)  turned up, but only just
  macd    lift     = 1 + MACD at X / |deepest MACD since T|               0 = at its deepest, 1 = back at zero
          and MACD is above its signal at X
  adx_di  top      = highest ADX while red is above green, T to X         the hump
          rise     = top - lowest ADX before it, since T
          lead     = red - green at that top

Each becomes 0 to 100 between a bad and a good value, a panel is the average of its parts, and the score is the average
of the three panels. It is a match when every panel and the score reach their minimum.
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Rules:
    lookback: int = 260
    min_fall: int = 12  # bars from T to B
    confirm: int = 2
    steady: tuple[float, float] = (0.5, 0.9)  # bad, good
    turn: tuple[float, float] = (0.45, 0.25)
    lift: tuple[float, float] = (0.1, 0.5)
    max_lift: float = 1.15
    top: tuple[float, float] = (18, 35)
    rise: tuple[float, float] = (6, 20)
    lead: tuple[float, float] = (4, 15)
    min_panel: float = 50
    min_score: float = 70


@dataclass(frozen=True)
class Match:
    top: int
    low: int
    cross: int
    seen: int  # the bar on which it is known
    price: float
    macd: float
    adx_di: float
    score: float
    parts: dict[str, float]


def grade(value: float, limits: tuple[float, float]) -> float:
    bad, good = limits
    return float(np.clip((value - bad) / (good - bad), 0, 1) * 100)


def measure(close, macd, signal, adx, plus_di, minus_di, x: int, rules: Rules = Rules()) -> Match | None:
    """Scores for a cross at bar x, or None if there is no fall before it or MACD is on the wrong side."""
    first = max(0, x - rules.lookback)
    price = np.log(close[first : x + 1])
    t = int(price.argmax())
    b = t + int(price[t:].argmin())
    last = x - first
    if b - t < rules.min_fall:
        return None
    deepest = macd[first + t : x + 1].min()
    if deepest >= 0 or macd[x] <= signal[x]:
        return None
    lift = 1 + macd[x] / -deepest
    if lift > rules.max_lift:
        return None
    white, red, green = (line[first + t : x + 1] for line in (adx, minus_di, plus_di))
    down = np.where(red > green, white, -np.inf)
    h = int(down.argmax())
    if not np.isfinite(down[h]):
        return None
    parts = {
        "steady": abs(float(np.corrcoef(np.arange(b - t + 1), price[t : b + 1])[0, 1])),
        "turn": float((price[last] - price[b]) / (price[t] - price[b])),
        "lift": float(lift),
        "top": float(white[h]),
        "rise": float(white[h] - white[: h + 1].min()),
        "lead": float(red[h] - green[h]),
    }
    marks = {k: grade(v, getattr(rules, k)) for k, v in parts.items()}
    panels = [
        (marks["steady"] + marks["turn"]) / 2,
        marks["lift"],
        (marks["top"] + marks["rise"] + marks["lead"]) / 3,
    ]
    return Match(first + t, first + b, x, x + rules.confirm, *panels, score=sum(panels) / 3, parts=parts)


def crosses(plus_di, minus_di, confirm: int) -> list[int]:
    up = plus_di > minus_di
    return [x for x in range(1, len(up) - confirm) if not up[x - 1] and up[x : x + confirm + 1].all()]


def is_match(m: Match, rules: Rules = Rules()) -> bool:
    return min(m.price, m.macd, m.adx_di) >= rules.min_panel and m.score >= rules.min_score


def find(close, macd, signal, adx, plus_di, minus_di, rules: Rules = Rules()) -> list[Match]:
    lines = [np.asarray(v, float) for v in (close, macd, signal, adx, plus_di, minus_di)]
    found = (measure(*lines, x, rules) for x in crosses(lines[4], lines[5], rules.confirm))
    return [m for m in found if m and is_match(m, rules)]
