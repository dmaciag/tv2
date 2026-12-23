"""Six-zone bear formations. Detect once per ratio and resolution, then compare."""
from dataclasses import dataclass

import numpy as np
from scipy.signal import find_peaks

from app.schemas.ratio_match import PairChart, PairSide, RatioMatchRow
from app.services.market_direction_service import BEAR, direction, turn
from app.services.ratio_math_service import WEEK, corr, grid, macd, ratio_name, ratio_series

DAYS = (2, 3)


@dataclass
class Leg:
    momentum: np.ndarray
    price: np.ndarray
    noise: np.ndarray
    moves: np.ndarray
    widths: np.ndarray
    children: list[int]


@dataclass
class Formation:
    dates: np.ndarray
    price: np.ndarray
    m: np.ndarray
    signal: np.ndarray
    bounds: list[int]
    opening: np.ndarray
    ascent: np.ndarray
    first: np.ndarray
    timing: np.ndarray
    hold: float
    final: np.ndarray
    legs: list[Leg]
    pause: int
    trough: int
    days: int


def opening_range(p, high):
    """Longest stable base. A large advance into a later shelf belongs to the ascent."""
    low = int(np.argmin(p[:high]))
    for length in range(high - 2, max(5, int(.18 * high) - 1), -1):
        rows = np.lib.stride_tricks.sliding_window_view(p[:high], length + 1)
        t = np.linspace(-.5, .5, length + 1)
        drift = np.abs(rows @ t / (t @ t))
        eligible = ((drift <= np.log(1.12)) & (np.abs(rows[:, -1] - rows[:, 0]) <= np.log(1.2))
                    & (np.ptp(rows, axis=1) <= np.log(1.85)))
        if not eligible.any():
            continue
        start = int(np.argmin(np.where(eligible, drift, np.inf)))
        if start - low > .25 * high and p[start] - p[low] > .45 * (p[high] - p[low]):
            break
        return start, start + length
    return 0, low


def fit(y):
    t = np.linspace(0, 1, len(y))
    slope, offset = np.polyfit(t, y, 1)
    noise = np.std(y - slope * t - offset)
    drawdown = np.max(np.maximum.accumulate(y) - y)
    efficiency = abs(y[-1] - y[0]) / max(1e-12, np.abs(np.diff(y)).sum())
    return np.array([slope, noise, drawdown, slope / (len(y)-1), efficiency])


def children(y, threshold):
    """Split at the strongest counter-move, repeating on each resulting subpath."""
    cutoff = threshold * np.ptp(y)
    stack = [(0, len(y)-1)]
    ends = [0]
    while stack:
        i, j = stack.pop()
        part = y[i:j+1] if y[j] >= y[i] else -y[i:j+1]
        counter = np.maximum.accumulate(part) - part
        q = int(counter.argmax())
        if j-i < 5 or counter[q] < cutoff or counter[q] == 0:
            ends.append(j)
            continue
        p = int(part[:q+1].argmax())
        points = sorted({i, i+p, i+q, j})
        stack.extend(reversed(list(zip(points, points[1:]))))
    return ends


def leg(m, p, scales, start):
    def path(y):
        t = np.linspace(0, 1, len(y))
        return np.interp(np.linspace(0, 1, 41), t, y-y[0]) / max(np.ptp(y), 1e-12)

    pivots = children(m, .06)
    noise = np.array([fit(m)[1], fit(p)[1]]) / scales
    return Leg(path(m), path(p), noise, np.diff(m[pivots]) / max(np.ptp(m), 1e-12),
               np.diff(pivots) / (len(m)-1), [int(start+i) for i in pivots])


def describe(dates, price, days=0, parent=None):
    if len(price) < 60 or not np.all(np.isfinite(price) & (price > 0)):
        return None
    h, low = int(price.argmax()), int(price.argmin())
    if h < 25 or low < max(.8*(len(price)-1), h+16):
        return None
    m, signal = macd(price)
    p = np.log(price)
    span = np.ptp(m[h:low+1])
    troughs = find_peaks(-m[h:low+1], prominence=.07*span)[0] + h
    if parent is not None:
        # Project the parent formation to the nearest available close, without post-low bars.
        anchors = [int(np.argmin(abs(dates-t))) for t in parent.dates[parent.bounds]]
        start, rise, h, first_low, rebound_end, rollover, _ = anchors
        if h < 25 or rise <= start or rise >= h or low-rollover < 3:
            return None
        troughs = [first_low]
    for a in troughs:
        if a-h < 8 or m[a] >= 0 or price[a] >= .8*price[h]:
            continue
        # The final rollover may already be below signal. Require two falling bars.
        highs = find_peaks(m[a:low+1])[0] + a
        valid = [j for j in highs if a+4 <= j <= low-3 and m[j] > m[a]
                 and m[j] > m[j+1] > m[j+2] and m[j] > np.max(m[j+1:low+1])
                 and price[low] < .5*price[j] and price[j] >= .65*price[a]
                 and (m[j] >= signal[j] or (price[j] >= price[a] and m[j] >= signal[j]-.02*abs(m[a])))]
        if parent is not None:
            valid = [rollover] if any(abs(j-rollover) <= 1 for j in valid) else []
        if not valid:
            continue
        k = int(valid[-1])
        crest = a + int(np.argmax(m[a:k+1]))
        rebound = price[a:crest+1]
        tops = find_peaks(rebound)[0]
        near = tops[rebound[tops] >= .95*rebound.max()]
        b = int(a + (near[-1] if len(near) else rebound.argmax()))
        if parent is not None:
            b = rebound_end
        if min(b-a, k-b) < 2 or price[b] < 1.1*price[a] or price[b] >= price[h]:
            continue
        if p[b]-p[low] <= p[h]-p[a]:
            continue
        if parent is None:
            start, rise = opening_range(p, h)
        if rise <= start or rise >= h or price[h] < 1.5*price[rise]:
            return None
        bounds = list(map(int, [start, rise, h, a, b, k, low]))
        left, right = h+int(.25*(a-h)), h+int(.8*(a-h))
        pause = left + int(np.argmax(np.diff(m[left:right+1]))) + 1
        first_slope = fit(m[h:pause])[3]
        if first_slope >= 0:
            continue
        y = p[h:a+1]
        first = np.array([np.max(y-np.minimum.accumulate(y))/np.ptp(y),
                          (pause-h)/(a-h), fit(m[pause:a+1])[3]/first_slope, float(m[pause]>0)])
        timing = np.array([(b-a)/(k-a), (np.argmax(np.diff(m[a:b+1]))+.5)/(b-a)])
        hold = np.ptp(m[b:k+1])/np.ptp(m[h:a+1])
        tr = k + int(np.argmin(m[k:low+1]))
        y = p[k:low+1]
        final = np.array([(tr-k)/(low-k), (m[low]-m[tr])/(m[k]-m[tr]),
                          1-price[low]/price[k], np.max(y-np.minimum.accumulate(y))/np.ptp(y)])
        scales = np.array([span, p[h]-p[low]])
        legs = [leg(m[i:j+1], p[i:j+1], scales, i) for i,j in zip(bounds[2:], bounds[3:])]
        return Formation(dates, price, m, signal, bounds, fit(p[start:rise+1]), fit(p[rise:h+1]),
                         first, timing, hold, final, legs, pause, tr, days)
    return None


def relative(a, b):
    return np.minimum(1, np.abs(a-b) / np.maximum(1e-10, np.maximum(np.abs(a), np.abs(b))))


def ordered_error(a, b):
    """Order-preserving edit distance on signed amplitudes and durations."""
    n, q = len(a.moves), len(b.moves)
    costs = np.zeros((n+1, q+1))
    costs[:, 0], costs[0, :] = np.arange(n+1), np.arange(q+1)
    for i, x in enumerate(a.moves):
        for j, y in enumerate(b.moves):
            change = 1 if x*y < 0 else .5*(abs(x-y)+abs(a.widths[i]-b.widths[j]))
            costs[i+1, j+1] = min(costs[i,j]+change, costs[i,j+1]+1, costs[i+1,j]+1)
    return costs[n,q] / max(n,q)


def compare(a, b):
    base = relative(a.opening, b.opening)
    base[0] = min(1, abs(a.opening[0]-b.opening[0])/np.log(1.5))
    costs = [base[:3].mean(), relative(a.ascent, b.ascent)[[0,2,3,4]].mean()]
    first = np.abs(a.first-b.first)
    first[2] = relative(a.first[2], b.first[2])
    timing = np.abs(a.timing-b.timing)
    def widths(side):
        return np.diff(side.bounds[2:]) / (side.bounds[-1]-side.bounds[2])
    durations = np.abs(widths(a)-widths(b))
    for i, (x,y) in enumerate(zip(a.legs, b.legs)):
        noise = relative(x.noise, y.noise)
        core = np.average([min(1, np.mean(abs(x.momentum-y.momentum))),
                           min(1, np.mean(abs(x.price-y.price))), ordered_error(x,y),
                           *noise, durations[i]], weights=[3,2,3,1,.5,1])
        if i == 0:
            costs.append(.5*(core + first.mean()))
        elif i == 1:
            costs.append(.5*(core + timing.mean()))
        elif i == 2:
            costs.append(.5*core + .25*(timing[0]+relative(a.hold,b.hold)))
        else:
            costs.append(.25*core + .75*np.mean(abs(a.final-b.final)))
    return np.clip(costs, 0, 1)


def references(daily, top, bottom):
    legs = [daily.get(t) for t in (top, *bottom)]
    if not all(legs):
        return
    start = max(min(d) for d in legs)
    dates = sorted(t for t in set.union(*(set(d) for d in legs)) if t >= start)
    if any(t not in d for d in legs for t in dates):
        return
    values = np.asarray([[d[t] for t in dates] for d in legs])
    if not np.all(np.isfinite(values) & (values > 0)):
        return
    price = values[0] / np.prod(values[1:], axis=0)**(1/len(bottom))
    parent = None
    for days in sorted(DAYS, reverse=True):
        series = price[days-1::days]
        pivot, _ = turn(series, BEAR)
        if pivot is None:
            continue
        stop = pivot.pivot+1
        args = np.asarray(dates[days-1::days][:stop]), series[:stop], days
        shape = describe(*args, parent=parent)
        if shape is None and parent is not None:
            shape = describe(*args)
        if shape is not None:
            if days == max(DAYS):
                parent = shape
            yield top, bottom, shape, pivot.multiple


def incompatible(a, b):
    # A major excursion below zero between peaks is not interchangeable with a high shelf.
    def collapse(side):
        i, j = side.bounds[4:6]
        m = side.m[i:j+1]
        r = int(m.argmin())
        return (0 < r < len(m)-1 and m[r] < -.5*np.ptp(m)
                and m[:r].max() > 0 and m[r+1:].max() > 0)
    def above(side):
        i, j = side.bounds[4:6]
        return side.m[i:j+1].min() >= 0
    return (collapse(a) and above(b)) or (collapse(b) and above(a))


def candidates(weekly, top, bottom, refs, required_end, sizes=range(1,9)):
    if not refs:
        return
    dates, prices = ratio_series(weekly, top, bottom)
    if not len(prices) or dates[-1] != required_end or direction(prices).q != BEAR:
        return
    for size in sizes:
        first = len(prices) % size + size - 1
        a = describe(dates[first::size], prices[first::size])
        if a is None:
            continue
        for name, basket, b, multiple in refs:
            if (top == name and set(bottom) == set(basket)) or incompatible(a,b):
                continue
            costs = compare(a,b)
            row = RatioMatchRow(
                mode="six_zone", direction="BEAR", mirrored=False, target=ratio_name(top,bottom),
                target_numerator=top, target_denominators=list(bottom), target_weeks=len(prices), target_tf=size,
                reference=ratio_name(name,basket), reference_numerator=name, reference_denominators=list(basket),
                reference_weeks=int((b.dates[-1]-b.dates[0])//WEEK)+1, reference_tf=b.days,
                mean_error=costs.mean(), zone_scores=(100*(1-costs)).tolist(),
                price_error=np.mean([np.mean(abs(x.price-y.price)) for x,y in zip(a.legs,b.legs)]),
                macd_error=np.mean([np.mean(abs(x.momentum-y.momentum)) for x,y in zip(a.legs,b.legs)]),
                level_error=relative(a.hold,b.hold), timing_error=np.mean(abs(a.timing-b.timing)),
                price_r=corr(grid(np.log(a.price)),grid(np.log(b.price))),
                macd_r=corr(grid(a.m[25:]),grid(b.m[25:])),
                price_pass=False, strict_match=False, complete_pairs=0, end_target_tf=None, end_reference_tf=None,
                end_mean_error=None, winner_changes=False, pivot=int(b.dates[-1]), reversal=multiple,
                target_lead=a.bounds[-1]-a.trough, reference_lead=b.bounds[-1]-b.trough,
            )
            yield row, a, b


def chart(row, a, b):
    def side(shape, name, weeks):
        return PairSide(
            name=name, weeks=weeks, timeframe=f"{weeks}W" if weeks else f"{shape.days}D", mirrored=False,
            times=shape.dates.tolist(), closes=shape.price.tolist(), measured=shape.price.tolist(),
            macd=[v if np.isfinite(v) else None for v in shape.m],
            signal=[v if np.isfinite(v) else None for v in shape.signal],
            swings=shape.bounds, pause=shape.pause, children=[leg.children for leg in shape.legs],
            price_children=[[i+t for t in children(np.log(shape.price[i:j+1]), .15 if n==2 else .2)]
                            for n,(i,j) in enumerate(zip(shape.bounds,shape.bounds[1:]))],
            events=None, reason="",
        )
    return PairChart(direction=row.direction, current=side(a,row.target,row.target_tf),
                     historical=side(b,row.reference,0), pivot=row.pivot)
