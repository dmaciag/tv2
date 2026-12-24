"""Five-swing bear formation. A regular US session is one session-reset 8H bar."""

import csv
from datetime import UTC, datetime
from pathlib import Path
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

from app.schemas.ratio_match import PairChart, PairSide, RatioMatchRow
from app.services.market_direction_service import BEAR, direction, turn
from app.services.ratio_math_service import corr, grid, macd, ratio_name, ratio_series, rmse

MIN_BARS = 60
MAX_PRICE = 0.16
MIN_CORR = 0.84
MAX_MACD = 0.25
MAX_REJECTION = 0.18


def pivots(values):
    """Module 10. Smooth only to identify neighborhoods, then take actual extrema."""
    valid = np.flatnonzero(np.isfinite(values))
    if len(valid) < 6 or len(valid) != len(values) - valid[0]:
        return None
    y = values[valid]
    z = gaussian_filter1d(y, max(1, len(y) * 0.01), mode="nearest")
    prominence = 0.06 * np.ptp(z)
    lows = find_peaks(-z, prominence=prominence)[0]
    if not len(lows):
        return None
    highs = find_peaks(z, prominence=prominence)[0]
    turns = sorted(i for i in [*lows, *highs] if i >= lows[0])
    if len(turns) not in (4, 5):
        return None
    q = [int(np.argmax(y[: lows[0]])), *turns]
    if len(q) == 5:
        q.append(len(y) - 1)
    out = [q[0]]
    for j in range(1, 6):
        left = (q[j - 1] + q[j]) // 2 + 1
        right = (q[j] + q[j + 1]) // 2 + 1 if j < 5 else len(y)
        out.append(left + int(np.argmax((-1) ** j * y[left:right])))
    if list(np.sign(np.diff(y[out]))) != [-1, 1, -1, 1, -1]:
        return None
    return valid[out]


def rejection(m, s, a, b):
    """Modules 11–12. Select by timing, without looking at subsequent prices."""
    gap = m - s
    scale = np.ptp(m[a : b + 1])
    candidates = []
    for t in range(a + 1, b):
        u = (t - a) / (b - a)
        if not (0.35 <= u <= 0.85 and gap[t - 1] < gap[t] < 0 and gap[t + 1] < gap[t] and m[t + 1] < m[t]):
            continue
        h = t - 1
        while h > a and gap[h - 1] < gap[h]:
            h -= 1
        if h > a and not np.isfinite(gap[h - 1]):
            continue
        closure = (gap[t] - gap[h]) / abs(gap[h])
        if closure < 0.15:
            continue
        run = m[h : t + 1]
        lift = np.max(run - np.minimum.accumulate(run)) / scale
        bend = ((m[t] - m[h]) / (t - h) - (m[t + 1] - m[t])) * (b - a) / scale
        reopen = (gap[t] - gap[t + 1]) / abs(gap[h])
        if lift < 0.01 and bend >= 0.50 and reopen >= 0.10:
            vector = np.array([u, closure, lift, bend / (1 + abs(bend)), reopen / (1 + reopen)])
            candidates.append((t, vector))
    return min(candidates, key=lambda item: abs(item[1][0] - 0.70), default=None)


@dataclass
class Shape:
    dates: np.ndarray
    price: np.ndarray
    m: np.ndarray
    signal: np.ndarray
    peaks: np.ndarray
    swings: np.ndarray
    attempt: int
    vector: np.ndarray
    aligned: np.ndarray
    levels: np.ndarray
    durations: np.ndarray


def describe(dates, price, m, signal):
    if direction(price).q != BEAR:
        return None
    p = pivots(np.log(price))
    if p is None or not (
        price[p[0]] > max(price[p[2]], price[p[4]]) and price[p[5]] < min(price[p[1]], price[p[3]])
    ):
        return None
    if not m[p[5]] > m[p[1]]:
        return None
    q = pivots(m)
    if q is None:
        return None
    event = rejection(m, signal, q[4], q[5])
    if event is None:
        return None
    segment = m[q[0] : q[5] + 1]
    z = (segment - segment.min()) / np.ptp(segment)
    positions = np.interp(np.linspace(0, 5, 201), np.arange(6), q - q[0])
    return Shape(
        dates,
        price,
        m,
        signal,
        p,
        q,
        *event,
        np.interp(positions, np.arange(len(z)), z),
        z[q - q[0]],
        np.diff(q) / (q[5] - q[0]),
    )


@dataclass
class SessionReference:
    top: str
    bottom: tuple[str, ...]
    shape: Shape
    multiple: float | None
    name: str | None = None  # a saved pattern's own name, when it is not one ticker over a basket
    timeframe: str = "8H"
    tf: int = 8


def reference(daily, top, bottom):
    """Use completed session closes. Never resample short histories into weekly candles."""
    legs = [daily.get(t, {}) for t in (top, *bottom)]
    if not all(legs):
        return None
    start = max(min(d) for d in legs)
    dates = sorted(set.union(*(set(d) for d in legs)))
    dates = [t for t in dates if t >= start]
    if len(dates) < 2 * MIN_BARS or any(t not in d for d in legs for t in dates):
        return None
    values = np.array([[d[t] for t in dates] for d in legs])
    r = values[0] / np.prod(values[1:], axis=0) ** (1 / len(bottom))
    pivot, _ = turn(r, BEAR)
    if pivot is None:
        return None
    stop = pivot.pivot + 1
    shape = describe(np.array(dates[:stop]), r[:stop], *macd(r[:stop]))
    return SessionReference(top, bottom, shape, pivot.multiple) if shape else None


def saved_reference():
    """The 100 bars of the annotated 8H panel. No target series or post-turn prices."""
    with Path(__file__).with_name("sndk_rklb_8h.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    dates = np.array([int(datetime.fromisoformat(r["date"]).replace(tzinfo=UTC).timestamp()) for r in rows])
    price = np.array([float(r["ratio_close"]) for r in rows])
    shape = describe(dates, price, *macd(price))
    if shape is None:
        raise ValueError("Invalid 8H reference formation")
    return SessionReference("SNDK", ("RKLB",), shape, None)


def candidates(weekly, top, bottom, refs, required_end, size=1, notes=None):
    def note(reason):
        if notes is not None:
            notes.append(reason)

    if not refs:
        return
    dates, y = ratio_series(weekly, top, bottom)
    if not len(y) or dates[-1] != required_end:
        note("Missing the latest completed week in at least one ticker")
        return
    if len(y) // size < MIN_BARS:
        note(f"Only {len(y)//size} complete bars, need {MIN_BARS}")
        return
    if direction(y).q != BEAR:
        note("Full weekly history is not classified as bear")
        return
    # Sample block closes from the right edge. Discard only the oldest remainder.
    dates, y = dates[size - 1 + len(y) % size :: size], y[size - 1 + len(y) % size :: size]
    m, signal = macd(y)
    # Vectorize the inexpensive full-window price screen before finding turns.
    log = np.log(y)
    starts = np.arange(len(y) - MIN_BARS + 1)
    low = np.minimum.accumulate(log[::-1])[::-1][starts]
    span = np.maximum.accumulate(log[::-1])[::-1][starts] - low
    pos = starts[:, None] + (len(y) - 1 - starts[:, None]) * np.linspace(0, 1, 201)
    paths = np.interp(pos, np.arange(len(y)), log)
    paths = (paths - low[:, None]) / np.where(span > 0, span, 1)[:, None]
    cache = {}
    for ref in refs:
        if top == ref.top and set(bottom) == set(ref.bottom):
            note("Same ratio as reference")
            continue
        h = ref.shape
        log_h = np.log(h.price)
        path = grid((log_h - log_h.min()) / np.ptp(log_h))
        errors, rs = rmse(paths, path), corr(paths, path)
        reason = f"Price screen failed (best RMSE {errors.min():.4f}, need ≤ {MAX_PRICE} and r ≥ {MIN_CORR})"
        passed_price = False
        for i in np.argsort(errors, kind="stable"):
            if errors[i] > MAX_PRICE:
                note(reason)
                break
            if not rs[i] >= MIN_CORR:
                continue
            if not passed_price:
                reason = "No qualifying five swings with divergence and sharp swing 5 rejection"
                passed_price = True
            if i not in cache:
                cache[i] = describe(dates[i:], y[i:], m[i:], signal[i:])
            c = cache[i]
            if c is None:
                continue
            shape_error = rmse(c.aligned, h.aligned)
            distance = rmse(c.vector, h.vector)
            if shape_error > MAX_MACD or distance > MAX_REJECTION:
                reason = f"Aligned MACD error {shape_error:.4f} (max {MAX_MACD}), rejection error {distance:.4f} (max {MAX_REJECTION})"
                continue
            parts = [errors[i], shape_error, rmse(c.levels, h.levels), rmse(c.durations, h.durations)]
            row = RatioMatchRow(
                mode="five_swing",
                rejection_error=distance,
                target_start=int(dates[i]),
                target=ratio_name(top, bottom),
                target_numerator=top,
                target_denominators=list(bottom),
                reference=ref.name or ratio_name(ref.top, ref.bottom),
                reference_numerator=ref.top,
                reference_denominators=list(ref.bottom),
                direction="BEAR",
                mirrored=False,
                target_weeks=len(c.price) * size,
                reference_weeks=int((h.dates[-1] - h.dates[0]) // 604800 + 1),
                target_tf=size,
                preset=ref.multiple is None,
                reference_tf=ref.tf,
                reference_timeframe=ref.timeframe,
                mean_error=np.mean(parts),
                price_error=parts[0],
                macd_error=parts[1],
                level_error=parts[2],
                timing_error=parts[3],
                price_r=rs[i],
                macd_r=corr(c.aligned, h.aligned),
                price_pass=errors[i] <= 0.12 and rs[i] >= 0.90,
                strict_match=False,
                complete_pairs=0,
                end_target_tf=None,
                end_reference_tf=None,
                end_mean_error=None,
                winner_changes=False,
                pivot=int(h.dates[-1]),
                reversal=ref.multiple,
                target_lead=c.price.argmin() - np.nanargmin(c.m),
                reference_lead=h.price.argmin() - np.nanargmin(h.m),
            )
            yield row, c, h
            break
        else:
            note(reason)


def chart(row, current, history):
    def panel(s, name, unit):
        return PairSide(
            name=name,
            weeks=row.target_tf if unit.endswith("W") else 0,
            timeframe=unit,
            mirrored=False,
            times=s.dates.tolist(),
            closes=s.price.tolist(),
            measured=s.price.tolist(),
            macd=[float(x) if np.isfinite(x) else None for x in s.m],
            signal=[float(x) if np.isfinite(x) else None for x in s.signal],
            events=None,
            reason="",
            swings=s.swings.tolist(),
            price_pivots=s.peaks.tolist(),
            rejection=int(s.attempt),
        )

    return PairChart(
        current=panel(current, row.target, f"{row.target_tf}W"),
        historical=panel(history, row.reference, row.reference_timeframe or "8H"),
        pivot=row.pivot,
        direction="BEAR",
    )


def last_week(now):
    """Use the same UTC Monday boundary as weekly_closes."""
    day = int(now // 86400)
    return (day - (day + 3) % 7 - 7) * 86400
