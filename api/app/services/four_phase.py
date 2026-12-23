"""Bear formation with two comparable momentum troughs and a lower price low."""

from dataclasses import dataclass

import numpy as np

from app.schemas.ratio_match import PairChart, PairSide, RatioMatchRow
from app.services.market_direction_service import BEAR, direction, turn
from app.services.ratio_math_service import corr, grid, macd, peaks, ratio_name, ratio_series

MIN_SCORE = 0.75
DAYS = 3


@dataclass
class Shape:
    dates: np.ndarray
    price: np.ndarray
    m: np.ndarray
    signal: np.ndarray
    boundaries: list[int]
    second: int
    low: int
    moves: np.ndarray
    momentum: np.ndarray
    levels: np.ndarray
    timing: np.ndarray


def describe(dates, p):
    if len(p) < 60 or not np.all(np.isfinite(p) & (p > 0)):
        return None
    h, low = int(p.argmax()), int(p.argmin())
    if not 25 <= h < low < len(p) or low < 0.8 * (len(p) - 1) or p[h] < 1.5 * p[0]:
        return None
    m, signal = macd(p)
    k = h + int(m[h:low].argmin())
    peak = np.nanmax(m[:k+1])
    if k-h < 3 or low-k < 6 or peak <= 0 or m[k] >= 0:
        return None
    # Last substantial recovery high before the renewed loss of momentum.
    u = k + int(m[k:low].argmax())
    depth = -m[k]
    if m[u]-m[k] < 0.35*depth or u == k:
        return None
    highs = peaks(m)
    eligible = highs[(highs >= u) & (highs <= low-3) & (m[highs] >= m[u]-0.1*(m[u]-m[k]))]
    if not len(eligible):
        return None
    j = int(eligible[-1])
    d = j + int(m[j:low+1].argmin())
    if j-k < 3 or d <= j or d >= low or not 0.65 <= -m[d]/depth <= 1:
        return None
    if m[u]-m[d] < 0.25*depth or p[low] > 0.5*p[k] or p[d] >= p[k]:
        return None
    bounce = p[k:j+1].max()
    # The consolidation can drift, but cannot fully retrace the first decline.
    if bounce < 1.1*p[k] or bounce >= p[h] or not 0.5 <= p[j]/p[k] <= 1.5:
        return None
    moves = np.log([p[h]/p[0], p[h]/p[k], bounce/p[k], bounce/p[low]])
    if moves[3] <= max(moves[0], moves[1]) or moves[2] >= moves[1]:
        return None
    momentum = np.array([depth/peak, (m[u]-m[k])/depth, -m[d]/depth, (m[u]-m[d])/depth])
    levels = np.array([1-p[k]/p[h], 1-p[low]/bounce, 1-p[low]/p[k], -m[d]/depth])
    bounds = [0, h, k, j, low]
    return Shape(dates, p, m, signal, bounds, d, low, moves, momentum, levels, np.diff(bounds)/low)


def errors(a, b):
    def relative(x, y):
        return float(np.mean(np.abs(x-y)/np.maximum(x, y)))

    return (relative(a.moves, b.moves), relative(a.momentum, b.momentum),
            relative(a.levels, b.levels), float(np.abs(a.timing-b.timing).sum()/2))


def reference(daily, top, bottom):
    legs = [daily.get(t, {}) for t in (top, *bottom)]
    if not all(legs):
        return None
    start = max(min(d) for d in legs)
    dates = sorted(t for t in set.union(*(set(d) for d in legs)) if t >= start)
    if any(t not in leg for leg in legs for t in dates):
        return None
    dates = np.asarray(dates[DAYS-1::DAYS])
    values = np.array([[leg[t] for t in dates] for leg in legs])
    ratio = values[0] / np.prod(values[1:], axis=0)**(1/len(bottom))
    pivot, _ = turn(ratio, BEAR)
    if pivot is None:
        return None
    stop = pivot.pivot+1
    shape = describe(dates[:stop], ratio[:stop])
    return (top, bottom, shape, pivot.multiple) if shape else None


def candidates(weekly, top, bottom, refs, required_end, sizes=range(1, 9), *, min_score=MIN_SCORE):
    if not refs:
        return
    dates, p = ratio_series(weekly, top, bottom)
    if not len(p) or dates[-1] != required_end or direction(p).q != BEAR:
        return
    for size in sizes:
        first = len(p) % size + size - 1
        a = describe(dates[first::size], p[first::size])
        if a is None:
            continue
        for name, basket, b, multiple in refs:
            if name == top and set(basket) == set(bottom):
                continue
            price, momentum, level, timing = errors(a, b)
            error = (price + momentum + level + timing)/4
            if error > 1-min_score:
                continue
            # Full-path correlations are diagnostics only.
            row = RatioMatchRow(
                mode="four_phase", direction="BEAR", mirrored=False, target=ratio_name(top, bottom),
                target_numerator=top, target_denominators=list(bottom), target_weeks=len(p), target_tf=size,
                reference=ratio_name(name, basket), reference_numerator=name, reference_denominators=list(basket),
                reference_weeks=int((b.dates[-1]-b.dates[0])//604800)+1, reference_tf=DAYS,
                mean_error=error, price_error=price, macd_error=momentum, level_error=level, timing_error=timing,
                price_r=corr(grid(np.log(a.price)), grid(np.log(b.price))), macd_r=corr(grid(a.m[25:]), grid(b.m[25:])),
                price_pass=False, strict_match=False, complete_pairs=0, end_target_tf=None, end_reference_tf=None,
                end_mean_error=None, winner_changes=False, pivot=int(b.dates[-1]), reversal=multiple,
                target_lead=a.low-a.second, reference_lead=b.low-b.second,
            )
            yield row, a, b


def chart(row, a, b):
    def side(shape, name, weeks):
        return PairSide(
            name=name, weeks=weeks, timeframe=f"{weeks}W" if weeks else f"{DAYS}D", mirrored=False,
            times=shape.dates.tolist(), closes=shape.price.tolist(), measured=shape.price.tolist(),
            macd=[v if np.isfinite(v) else None for v in shape.m],
            signal=[v if np.isfinite(v) else None for v in shape.signal],
            swings=shape.boundaries, price_pivots=[shape.boundaries[2], shape.second], events=None, reason="",
        )
    return PairChart(direction=row.direction, current=side(a, row.target, row.target_tf),
                     historical=side(b, row.reference, 0), pivot=row.pivot)
