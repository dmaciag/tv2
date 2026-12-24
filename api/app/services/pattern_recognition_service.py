"""Weekly and daily three-window grids, five-swing and four-phase comparisons.

Daily references use right-aligned bars. All three-window grids require comparable widths and scatter.

Sections 5 to 8 of pattern_rules/ratio_examples/TSLA_CHGG_3W_TTD_NVDA_5W/TSLA_CHGG_3W_TTD_NVDA_5W.txt.

For every current ratio (a numerator over one or two denominators) its dominant direction is found. Every
historical ratio (one picked ticker over one or two of the others) that formed that direction and then reversed it
is a reference. Each pair is compared on the 8 × 8 grid of bar sizes, forward and end aligned, and ranked by the mean
of four errors. A strict match also needs the price gate and complete MACD sequences with crossovers on both sides.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from itertools import combinations
from multiprocessing import get_context
from typing import TYPE_CHECKING

import numpy as np

from app.schemas.ratio_match import PairChart, PairSide, RatioMatchError, RatioMatchProgress, RatioMatchRow, RatioPreset
from app.services.market_direction_service import BEAR, NAMES, direction, turn
from app.services.ratio_math_service import corr, grid, macd, peaks, ratio_name, ratio_series, rmse, weekly_closes
from app.services import four_phase, preset_reference, session_match, hierarchical_shape_service as zones
from app.tickers import resolve_ticker

from app.services.time_selection_service import ALIGNMENTS, WEEKS, Side, bars, current, historical

if TYPE_CHECKING:
    from app.services.symbol_service import SymbolService

MAX_BASKET = 2  # tickers below the line
PEAK_REACH = 0.10  # the MACD peak is within this share of the bars from the price peak
MIN_BOUNCE = 0.05  # of the first-peak-to-deep-low MACD fall
PRICE_RMSE = 0.12  # the price gate
PRICE_R = 0.90
MIN_WIDTH_RATIO = 0.75
MAX_WIDTH_GAP = 0.10
MAX_SCATTER_RATIO = 2.0
SCATTER_TOLERANCE = 0.03
DAILY_SIZES = (1, 2, 3, 4)
KEEP = 3  # best historical matches kept per current ratio
BATCH = 16
WORKERS = max(1, (os.cpu_count() or 2) - 1)


# Section 5: the six events


@dataclass(frozen=True)
class Events:
    p: int  # first MACD peak, near the price peak
    i: int  # first low
    j: int  # bounce
    m: int  # deeper low
    l: int  # price low
    c: int | None  # first bullish crossover after m, by l


def events(prices: np.ndarray, m_line: np.ndarray, signal: np.ndarray) -> tuple[Events | None, str]:
    n = len(prices)
    high, low = int(np.argmax(prices)), int(np.argmin(prices))
    found = peaks(m_line)
    near = found[(m_line[found] > 0) & (found < low) & (np.abs(found - high) <= PEAK_REACH * n)]
    if not len(near):
        return None, "no MACD peak above zero near the price peak"
    p = int(near[np.argmax(m_line[near])])
    m = p + int(np.argmin(m_line[p : low + 1]))
    if not p < m < low:
        return None, "the deeper MACD low is not between the peak and the price low"
    # (i, j) with the biggest rise M[j] - M[i], p < i < j < m. Ties go to the later i, then the later j.
    best, i, j = -np.inf, None, None
    lowest, lowest_at = np.inf, None
    for k in range(p + 1, m):
        if lowest_at is not None and m_line[k] - lowest >= best:
            best, i, j = m_line[k] - lowest, lowest_at, k
        if m_line[k] <= lowest:
            lowest, lowest_at = m_line[k], k
    if i is None:
        return None, "no bounce between the peak and the deeper low"
    if m_line[i] <= m_line[m]:
        return None, "the first low is not above the deeper low"
    if m_line[j] - m_line[i] < MIN_BOUNCE * (m_line[p] - m_line[m]):
        return None, "the bounce is too small"
    gap = m_line - signal
    c = next((t for t in range(m + 1, low + 1) if gap[t - 1] <= 0 < gap[t]), None)
    return Events(p, i, j, m, low, c), ""


# Section 7: the four vectors of one side on one bar size


@dataclass
class Measured:
    """One row per size. Missing sequences use NaN."""

    price: np.ndarray  # (8, 201)
    macd: np.ndarray  # (8, 201)
    level: np.ndarray  # (8, 3)
    timing: np.ndarray  # (8, 3)
    scatter: np.ndarray
    sequence: np.ndarray  # (8,) the events were found
    crossover: np.ndarray  # (8,) and the crossover too
    lead: np.ndarray  # (8,) bars from the MACD low to the price low
    pending: dict[int, tuple[np.ndarray, Events]] = field(default_factory=dict)

    def fit_windows(self, rows: np.ndarray) -> None:
        """Fit once per size, only after a complete counterpart passes all widths."""
        for index in np.flatnonzero(rows):
            if index in self.pending:
                self.scatter[index] = window_scatter(*self.pending.pop(index))


def _vectors(prices: np.ndarray, m_line: np.ndarray, e: Events | None):
    y = np.log(prices)
    span = y.max() - y.min()
    price = grid((y - y.min()) / span) if span > 0 else np.full(201, np.nan)
    if e is None:
        return price, np.full(201, np.nan), np.full(3, np.nan), np.full(3, np.nan)
    M = m_line
    d = M[e.p] - M[e.i]
    level = np.array([(M[e.j] - M[e.i]) / d, (M[e.i] - M[e.m]) / d, M[e.j] / d])
    timing = np.array([e.i - e.p, e.j - e.p, e.m - e.p]) / (e.l - e.p)
    return price, grid(M[e.p : e.l + 1] / (M[e.p] - M[e.m])), level, timing


def window_scatter(m: np.ndarray, e: Events | None) -> np.ndarray:
    """RMS vertical residual around each independent OLS fit, in sequence range units."""
    missing = np.full(3, np.nan)
    if e is None:
        return missing
    scale = np.ptp(m[e.p:e.l+1])
    if not np.isfinite(scale) or scale <= 0:
        return missing
    values = []
    for start, stop in ((e.p, e.i), (e.i, e.m), (e.m, e.l)):
        y = m[start:stop+1]
        if len(y) < 3:
            return missing
        x = np.arange(len(y)) - (len(y)-1)/2
        residual = y - y.mean() - x * (x @ y / (x @ x))
        values.append(np.sqrt(np.mean(residual**2))/scale)
    return np.asarray(values)


def scatter_matches(a, b):
    small, large = np.minimum(a, b), np.maximum(a, b)
    allowance = np.maximum(MAX_SCATTER_RATIO*small, small + SCATTER_TOLERANCE)
    return np.all(np.isfinite(large) & (large <= allowance + 1e-12), axis=-1)


def measure(side: Side, end_aligned: bool, sizes=WEEKS) -> Measured:
    rows = []
    pending = {}
    for index, h in enumerate(sizes):
        _, prices, _ = bars(side, h, end_aligned)
        e = None
        if len(prices) >= 2:
            m_line, signal = macd(prices)
            e, _ = events(prices, m_line, signal)
            if e is not None and e.c is not None:
                pending[index] = (m_line, e)
            rows.append((*_vectors(prices, m_line, e), e))
        else:
            rows.append((np.full(201, np.nan), np.full(201, np.nan), np.full(3, np.nan), np.full(3, np.nan), None))
    return Measured(
        scatter=np.full((len(rows), 3), np.nan), pending=pending,
        price=np.stack([r[0] for r in rows]),
        macd=np.stack([r[1] for r in rows]),
        level=np.stack([r[2] for r in rows]),
        timing=np.stack([r[3] for r in rows]),
        sequence=np.array([r[4] is not None for r in rows]),
        crossover=np.array([r[4] is not None and r[4].c is not None for r in rows]),
        lead=np.array([np.nan if r[4] is None else r[4].l - r[4].m for r in rows]),
    )


# Section 8: the 8 × 8 grid of a pair


def window_shares(timing: np.ndarray) -> np.ndarray:
    """From normalized i,j,m positions return the durations p→i, i→m, m→l.
    j is the bounce inside W2. Dates and bars after the price low do not affect widths.
    """
    i, m = timing[..., 0], timing[..., 2]
    return np.stack((i, m-i, 1-m), axis=-1)


def widths_match(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """All three paired shares must agree in relative and absolute terms."""
    small, large = np.minimum(a, b), np.maximum(a, b)
    # Equality at the thresholds is inclusive despite floating-point subtraction.
    return np.all(
        np.isfinite(large) & (small > 0)
        & (small + 1e-12 >= MIN_WIDTH_RATIO * large)
        & (large - small <= MAX_WIDTH_GAP + 1e-12),
        axis=-1,
    )


@dataclass
class Grid:
    """Rows are the target's bar size, columns the reference's."""

    price: np.ndarray
    macd: np.ndarray
    level: np.ndarray
    timing: np.ndarray
    mean: np.ndarray  # NaN unless both sides have complete sequences with crossovers
    r_price: np.ndarray
    r_macd: np.ndarray
    complete: np.ndarray

    width_pass: np.ndarray
    scatter_pass: np.ndarray

    def best(self, rows: np.ndarray | None = None, cols: np.ndarray | None = None) -> tuple[int, int] | None:
        """Prefer a strict pass, then the lowest error among width-compatible diagnostics.

        rows and cols, if given, say which target and reference bar sizes may win: the current side's picked
        timeframes, and a saved pattern's own.
        """
        allowed = np.ones(self.mean.shape, bool)
        if rows is not None:
            allowed &= rows[:, None]
        if cols is not None:
            allowed &= cols[None, :]
        mean = np.where(allowed, self.mean, np.nan)
        if not np.isfinite(mean).any():
            return None
        passed = self.passes() & allowed
        ranked = np.where(passed, mean, np.nan) if passed.any() else mean
        flat = int(np.nanargmin(ranked))
        return divmod(flat, self.mean.shape[1])

    def passes(self) -> np.ndarray:
        with np.errstate(invalid="ignore"):
            return self.complete & self.width_pass & self.scatter_pass & np.isfinite(self.mean) & (self.price <= PRICE_RMSE) & (self.r_price >= PRICE_R)


def compare(target: Measured, reference: Measured) -> Grid:
    t, r = (lambda a: a[:, None]), (lambda a: a[None, :])
    width_pass = widths_match(t(window_shares(target.timing)), r(window_shares(reference.timing)))
    complete = t(target.crossover) & r(reference.crossover)
    eligible = complete & width_pass
    scatter_pass = np.zeros_like(eligible)
    if eligible.any():
        target.fit_windows(eligible.any(axis=1))
        reference.fit_windows(eligible.any(axis=0))
        a, b = np.nonzero(eligible)
        scatter_pass[a, b] = scatter_matches(target.scatter[a], reference.scatter[b])
    price = rmse(t(target.price), r(reference.price))
    macd_e = rmse(t(target.macd), r(reference.macd))
    level = rmse(t(target.level), r(reference.level))
    timing = rmse(t(target.timing), r(reference.timing))
    mean = np.where(complete & width_pass & scatter_pass, (price + macd_e + level + timing) / 4, np.nan)
    return Grid(
        price, macd_e, level, timing, mean,
        corr(t(target.price), r(reference.price)), corr(t(target.macd), r(reference.macd)), complete, width_pass, scatter_pass,
    )  # fmt: skip


# The run, in worker processes


@dataclass
class Reference:
    name: str
    numerator: str
    denominators: tuple[str, ...]
    q: int
    pivot_week: int
    multiple: float
    weeks: int
    measured: dict[bool, Measured]  # by end_aligned
    daily: bool = False
    columns: tuple[int, ...] | None = None  # a saved pattern's own bar size: the only reference size it may use


@dataclass
class TargetResult:
    name: str
    rows: list = field(default_factory=list)
    skipped: str = ""  # why it had no comparison


def _ratios(numerators: list[str], pool: list[str]) -> list[tuple[str, tuple[str, ...]]]:
    """Each numerator over every basket of one or two of the pool it is not."""
    out = []
    for top in numerators:
        others = [t for t in pool if t != top]
        for size in range(1, MAX_BASKET + 1):
            out += [(top, bottom) for bottom in combinations(others, size)]
    return list(dict.fromkeys(out))


def pair_references(weekly: dict, top: str, bottom: tuple[str, ...], rejected: list[str]) -> list[Reference]:
    """One ratio, in each direction it formed and then reversed."""
    found = []
    weeks, r = ratio_series(weekly, top, bottom)
    name = ratio_name(top, bottom)
    for q in (BEAR, -BEAR):
        t, reason = turn(r, q) if len(r) else (None, "no common weeks")
        if t is None:
            rejected.append(f"{name} as {NAMES[q]}: {reason}")
            continue
        side = historical(name, weeks, r, q, t)
        measured = {a: measure(side, a) for a in ALIGNMENTS}
        found.append(Reference(name, top, bottom, q, int(weeks[t.pivot]), t.multiple, t.pivot + 1, measured))
    return found


def references(weekly: dict, historical_tickers: list[str]) -> tuple[list[Reference], list[str]]:
    """Every orientation of the picked tickers that formed a direction and reversed it, for each direction."""
    found, rejected = [], []
    for top, bottom in _ratios(historical_tickers, historical_tickers):
        found += pair_references(weekly, top, bottom, rejected)
    return found, rejected


def session_ratio(daily, top, bottom):
    legs = [daily.get(t, {}) for t in (top, *bottom)]
    if not all(legs):
        return np.array([]), np.array([])
    first = max(min(d) for d in legs)
    dates = sorted(t for t in set.union(*(set(d) for d in legs)) if t >= first)
    if any(t not in leg for leg in legs for t in dates):
        return np.array([]), np.array([])
    values = np.array([[leg[t] for t in dates] for leg in legs])
    return np.asarray(dates), values[0] / np.prod(values[1:], axis=0)**(1/len(bottom))


def daily_references(daily, tickers):
    """Recompute each size from session closes, including the historical turn."""
    for top, bottom in _ratios(tickers, tickers):
        yield from pair_daily_references(daily, top, bottom)


def pair_daily_references(daily, top, bottom):
    """One ratio's daily references, each size recomputed from session closes."""
    dates, p = session_ratio(daily, top, bottom)
    for q in (BEAR, -BEAR):
        pivot, _ = turn(p, q)
        if pivot is None:
            continue
        name = ratio_name(top, bottom)
        side = historical(name, dates, p, q, pivot)
        measured = measure(side, True, DAILY_SIZES)
        if measured.crossover.any():
            yield Reference(name, top, bottom, q, int(dates[pivot.pivot]), pivot.multiple,
                            int((dates[pivot.pivot]-dates[0])//604800)+1, {True: measured}, daily=True)


def _daily_ratio(daily, numerators, denominators):
    """Session closes of the ratio, as (days, values): a geometric mean on each side."""
    legs = [daily.get(t) for t in (*numerators, *denominators)]
    if not all(legs):
        return None
    days = np.array(sorted(set.intersection(*(set(d) for d in legs))), dtype=np.int64)
    if not len(days):
        return None
    log = lambda names: np.mean([np.log([daily[t][d] for d in days.tolist()]) for t in names], axis=0)  # noqa: E731
    return days, np.exp(log(numerators) - log(denominators))


def candles(side: PairSide, sessions) -> list[list[float]]:
    """[open, high, low, close] of each bar, of the series drawn: 1/R when the side is mirrored.

    Open is the bar before's close. High and low are of the session closes inside the bar, where the bars are longer
    than a session; otherwise a bar is only its body.
    """
    times = np.asarray(side.times, dtype=np.int64)
    closes = np.asarray(side.closes, dtype=float)
    if not len(times):
        return []
    opens = np.r_[closes[0], closes[:-1]]
    highs, lows = np.maximum(opens, closes), np.minimum(opens, closes)
    width = float(np.median(np.diff(times))) if len(times) > 1 else 0.0
    if sessions is not None and width > 1.5 * 86400:
        days, values = sessions
        ends = np.r_[times[1:], times[-1] + int(width)]
        first = np.searchsorted(days, times)
        last = np.searchsorted(days, ends)
        for k, (a, b) in enumerate(zip(first.tolist(), last.tolist())):
            if b > a:
                highs[k] = max(highs[k], values[a:b].max())
                lows[k] = min(lows[k], values[a:b].min())
        if len(days) and first[0] < last[0]:
            opens[0] = values[first[0]]
            highs[0], lows[0] = max(highs[0], opens[0]), min(lows[0], opens[0])
    if side.mirrored:
        opens, highs, lows, closes = 1 / opens, 1 / lows, 1 / highs, 1 / closes
    return np.c_[opens, highs, lows, closes].tolist()


def match_target(weekly: dict, top: str, bottom: tuple[str, ...], refs: list[Reference], sizes=WEEKS) -> TargetResult:
    name = ratio_name(top, bottom)
    result = TargetResult(name)
    weeks, r = ratio_series(weekly, top, bottom)
    if len(r) < 60:
        result.skipped = f"only {len(r)} common weeks"
        return result
    d = direction(r)
    if not d.q:
        result.skipped = f"direction inconclusive: {d.reason}"
        return result
    ours = [x for x in refs if x.q == d.q and x.name != name]
    if not ours:
        result.skipped = f"no historical ratio reversed a {d.name} leg"
        return result
    side = current(name, weeks, r, d.q)
    measured = {a: measure(side, a) for a in ALIGNMENTS}
    rows = np.isin(WEEKS, sizes)
    scored = []
    for ref in ours:
        cols = None if ref.columns is None else np.isin(DAILY_SIZES if ref.daily else WEEKS, ref.columns)
        # Hold the right edge fixed while evaluating all coarser daily references.
        forward = compare(measured[ref.daily], ref.measured[ref.daily])
        best = forward.best(rows, cols)
        if best is None:
            continue
        backward = forward if ref.daily else compare(measured[True], ref.measured[True])
        back = None if ref.daily else backward.best(rows, cols)
        a, b = best
        passes = forward.passes()
        scored.append(
            RatioMatchRow(
                mode="daily" if ref.daily else "weekly",
                target=name, target_numerator=top, target_denominators=list(bottom), target_weeks=len(r),
                reference=ref.name, reference_numerator=ref.numerator, reference_denominators=list(ref.denominators),
                reference_weeks=ref.weeks, direction=d.name, mirrored=d.q != BEAR,
                target_tf=WEEKS[a], reference_tf=DAILY_SIZES[b] if ref.daily else WEEKS[b],
                mean_error=float(forward.mean[a, b]), price_error=float(forward.price[a, b]),
                macd_error=float(forward.macd[a, b]), level_error=float(forward.level[a, b]),
                timing_error=float(forward.timing[a, b]),
                price_r=float(forward.r_price[a, b]), macd_r=float(forward.r_macd[a, b]),
                price_pass=bool(forward.price[a, b] <= PRICE_RMSE and forward.r_price[a, b] >= PRICE_R),
                strict_match=bool(passes[a, b]), complete_pairs=int(forward.complete.sum()),
                end_target_tf=WEEKS[back[0]] if back else None, end_reference_tf=WEEKS[back[1]] if back else None,
                end_mean_error=float(backward.mean[back]) if back else None,
                winner_changes=back is not None and back != best,
                pivot=ref.pivot_week, reversal=ref.multiple,
                reference_timeframe=f"{DAILY_SIZES[b]}D" if ref.daily else f"{WEEKS[b]}W",
                target_lead=float(measured[ref.daily].lead[a]), reference_lead=float(ref.measured[ref.daily].lead[b]),
            )
        )  # fmt: skip
    # Hidden weekly near misses must not consume the three slots ahead of a match.
    scored.sort(key=lambda row: (not row.strict_match, row.mean_error))
    result.rows = scored[:KEEP]
    if not scored:
        result.skipped = "no bar sizes with complete MACD sequences and compatible window widths and scatter"
    return result


_weekly: dict
_refs: list[Reference]


_sessions: list[session_match.SessionReference]
_end: int
_sizes: tuple = WEEKS


def start_worker(weekly, refs, sessions, end, phases, six=(), sizes=WEEKS):
    global _six, _phases, _sizes
    _sizes = tuple(sizes)
    _six = six
    _phases = phases
    global _weekly, _refs, _sessions, _end
    _weekly, _refs, _sessions, _end = weekly, refs, sessions, end


def match_batch(batch: list[tuple[str, tuple[str, ...]]]) -> list[TargetResult]:
    results = []
    for top, bottom in batch:
        result = match_target(_weekly, top, bottom, _refs, _sizes)
        extra = [row for size in _sizes for row, _, _ in session_match.candidates(_weekly, top, bottom, _sessions, _end, size)]
        if extra:
            result.rows.extend(sorted(extra, key=lambda x: x.rejection_error)[:KEEP])
            result.skipped = ""
        for row, _, _ in four_phase.candidates(_weekly, top, bottom, _phases, _end, _sizes, min_score=0):
            result.rows.append(row)
            result.skipped = ""
        for row, _, _ in zones.candidates(_weekly, top, bottom, _six, _end, _sizes):
            result.rows.append(row)
            result.skipped = ""
        results.append(result)
    return results


class PatternRecognitionService:
    def __init__(self, symbols: SymbolService, workers: int = WORKERS):
        self.symbols = symbols
        self.workers = workers

    def _prices(self, ticker):
        from app.services.shape_scan_service import ShapeScanService
        return ShapeScanService(self.symbols)._prices(ticker)

    def _load(self, tickers, now):
        weekly, daily, errors = {}, {}, []
        for t in tickers:
            series, error = self._prices(t)
            if series is None:
                errors.append(RatioMatchError(name=t, message=error or "No market data"))
                continue
            times = np.array([c.time for c in series.candles], dtype=np.int64)
            closes = np.array([c.close for c in series.candles], dtype=float)
            weekly[t] = weekly_closes(times, closes, now)
            # US market closes at or before 21:00 UTC. Omit a partial current session.
            daily[t] = {int(day): float(c) for day, c in zip(times // 86400 * 86400, closes)
                        if day + 21 * 3600 <= now and np.isfinite(c) and c > 0}
        return weekly, daily, errors

    def run(
        self, historical_tickers: list[str], numerators: list[str], denominators: list[str], timeframes=None,
    ) -> Iterator[RatioMatchProgress]:  # fmt: skip
        """timeframes: the current side's bar sizes, such as ["1W", "3W"]; all eight when not given."""
        def clean(items):
            return list(dict.fromkeys(resolve_ticker(t) for t in items if t.strip()))

        now = time.time()
        sizes = sorted({int(tf[:-1]) for tf in timeframes}) if timeframes else list(WEEKS)
        historical_tickers, numerators, denominators = clean(historical_tickers), clean(numerators), clean(denominators)
        tickers = list(dict.fromkeys([*historical_tickers, *numerators, *denominators]))
        targets = _ratios(numerators, denominators)
        total = len(tickers) + 1 + len(targets)
        done = 0
        yield RatioMatchProgress(done=done, total=total)

        weekly: dict[str, dict[int, float]] = {}
        daily = {}
        for t in tickers:
            w, days, errors = self._load([t], now)
            if t in historical_tickers:
                daily.update(days)
            weekly.update(w)
            done += 1
            yield RatioMatchProgress(done=done, total=total, errors=errors)

        available = [t for t in historical_tickers if t in weekly]
        refs, rejected = references(weekly, available)
        refs.extend(daily_references(daily, available))
        sessions = [ref for top, bottom in _ratios(available, available)
                    if (ref := session_match.reference(daily, top, bottom)) is not None]
        done += 1
        notes = [RatioMatchError(name="Weekly history", message=m) for m in rejected]
        phases = [ref for top, bottom in _ratios(available, available)
                  if (ref := four_phase.reference(daily, top, bottom)) is not None]
        six = [ref for top, bottom in _ratios(available, available)
               for ref in zones.references(daily, top, bottom)]
        if not refs and not sessions and not phases and not six:
            notes.append(RatioMatchError(name="Historical", message="No historical ratio formed a direction and reversed it"))
            yield RatioMatchProgress(done=total, total=total, errors=notes, references=0)
            return
        yield RatioMatchProgress(done=done, total=total, errors=notes, references=len(refs)+len(sessions)+len(phases)+len(six))

        targets = [(top, bottom) for top, bottom in targets if top in weekly and all(b in weekly for b in bottom)]
        total = done + len(targets)
        batches = [targets[i : i + BATCH] for i in range(0, len(targets), BATCH)]
        if not batches:
            yield RatioMatchProgress(done=total, total=total)
            return
        pool = ProcessPoolExecutor(
            min(self.workers, len(batches)), mp_context=get_context("spawn"), initializer=start_worker,
            initargs=(weekly, refs, sessions, session_match.last_week(now), phases, six, sizes),
        )
        skipped = 0
        try:
            for results in pool.map(match_batch, batches):
                done += len(results)
                skipped += sum(1 for r in results if not r.rows)
                yield RatioMatchProgress(done=done, total=total, rows=[row for r in results for row in r.rows], skipped=skipped)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def _pattern_references(self, presets, now):
        """Every formation each saved pattern has at its own bar size, as the historical tickers' run finds them.

        Weekly and daily reversals, six-zone, four-phase and five-swing. Two numerators: five-swing only.
        """
        weekly_refs, sessions, phases, six, notes = [], [], [], [], []
        for preset in presets:
            label = f"{preset_reference.name(preset.numerators, preset.denominators)} {preset.timeframe}"
            count, unit = preset_reference.parse(preset.timeframe)
            found = 0
            try:
                sessions.append(preset_reference.reference(self.symbols, preset, now))
                found += 1
            except ValueError as error:
                why = [str(error)]
            else:
                why = []
            if len(preset.numerators) == 1 and unit != "H":
                top = resolve_ticker(preset.numerators[0].upper())
                bottom = tuple(resolve_ticker(t.upper()) for t in preset.denominators)
                weekly, daily, errors = self._load([top, *bottom], now)
                if errors:
                    why += [e.message for e in errors]
                elif unit == "W":
                    for ref in pair_references(weekly, top, bottom, why):
                        ref.columns = (count,)
                        weekly_refs.append(ref)
                        found += 1
                else:
                    if count in DAILY_SIZES:
                        for ref in pair_daily_references(daily, top, bottom):
                            ref.columns = (count,)
                            weekly_refs.append(ref)
                            found += 1
                    for ref in zones.references(daily, top, bottom) or ():
                        if ref[2].days == count:
                            six.append(ref)
                            found += 1
                    if count == four_phase.DAYS and (ref := four_phase.reference(daily, top, bottom)) is not None:
                        phases.append(ref)
                        found += 1
            if not found:
                notes.append(RatioMatchError(name=label, message="; ".join(why) or "No formation at this bar size"))
        return weekly_refs, sessions, phases, six, notes

    def run_preset(self, presets, numerators, denominators, timeframes):
        """Find each saved pattern's formations again in its own bars, then look for them in the current ratios.

        Each pattern is computed once, from Yahoo or the cache, however many current ratios use it.
        """
        # One pattern per pair and timeframe, whatever order its tickers were typed in.
        presets = list({
            (tuple(sorted(p.numerators)), tuple(sorted(p.denominators)), p.timeframe): p for p in reversed(presets)
        }.values())[::-1]
        tops = list(dict.fromkeys(resolve_ticker(t) for t in numerators if t.strip()))
        pool = list(dict.fromkeys(resolve_ticker(t) for t in denominators if t.strip()))
        sizes = sorted({int(tf[:-1]) for tf in timeframes or ["1W"]})
        targets = _ratios(tops, pool)
        now = time.time()
        total = 2 + len(targets)
        yield RatioMatchProgress(done=0, total=total)
        refs, sessions, phases, six, notes = self._pattern_references(presets, now)
        count = len(refs) + len(sessions) + len(phases) + len(six)
        yield RatioMatchProgress(done=1, total=total, references=count, errors=notes)
        weekly, _, errors = self._load(list(dict.fromkeys(tops + pool)), now)
        targets = [(top, bottom) for top, bottom in targets if top in weekly and all(b in weekly for b in bottom)]
        total = 2 + len(targets)
        yield RatioMatchProgress(done=2, total=total, references=count, errors=errors)
        if not count or not targets:
            yield RatioMatchProgress(done=total, total=total)
            return
        start_worker(weekly, refs, sessions, session_match.last_week(now), phases, six, sizes)
        done, skipped = 2, 0
        for batch in (targets[i : i + BATCH] for i in range(0, len(targets), BATCH)):
            results = match_batch(batch)
            done += len(results)
            skipped += sum(1 for r in results if not r.rows)
            diagnostics = [RatioMatchError(name=r.name, message=r.skipped) for r in results if not r.rows and r.skipped]
            yield RatioMatchProgress(
                done=done, total=total, rows=[row for r in results for row in r.rows], skipped=skipped,
                errors=diagnostics if len(targets) <= 20 else [],
            )

    def pair(
        self, target: tuple[str, tuple[str, ...]], reference: tuple[str, tuple[str, ...]],
        target_tf: int, reference_tf: int, end_aligned: bool = False, mode: str = "weekly", preset: bool = False,
        reference_timeframe: str | None = None,
    ) -> PairChart:  # fmt: skip
        """Both sides of one row, for the charts: candles, MACD, signal and events."""
        chart = self._pair(target, reference, target_tf, reference_tf, end_aligned, mode, preset, reference_timeframe)
        now = time.time()
        for side, (top, bottom) in ((chart.current, target), (chart.historical, reference)):
            numerators = top.split("*")
            _, daily, errors = self._load(list(dict.fromkeys([*numerators, *bottom])), now)
            side.candles = candles(side, None if errors else _daily_ratio(daily, numerators, bottom))
        return chart

    def _pair(
        self, target: tuple[str, tuple[str, ...]], reference: tuple[str, tuple[str, ...]],
        target_tf: int, reference_tf: int, end_aligned: bool = False, mode: str = "weekly", preset: bool = False,
        reference_timeframe: str | None = None,
    ) -> PairChart:  # fmt: skip
        now = time.time()
        if preset:
            if mode != "five_swing" or target_tf not in WEEKS or not reference_timeframe:
                raise ValueError("Unsupported preset or timeframe")
            ref = preset_reference.reference(
                self.symbols,
                RatioPreset(
                    numerators=reference[0].split("*"), denominators=list(reference[1]), timeframe=reference_timeframe
                ),
                now,
            )
            weekly, _, errors = self._load([target[0], *target[1]], now)
            if errors:
                raise ValueError("; ".join(e.message for e in errors))
            for hit in session_match.candidates(weekly, *target, [ref], session_match.last_week(now), target_tf):
                return session_match.chart(*hit)
            raise ValueError("No current preset match. Refresh the scan.")
        weekly, daily, errors = self._load(list(dict.fromkeys([target[0], *target[1], reference[0], *reference[1]])), now)
        if errors:
            raise ValueError("; ".join(f"{e.name}: {e.message}" for e in errors))
        if mode == "six_zone":
            refs = [r for r in zones.references(daily, *reference) if r[2].days == reference_tf]
            for hit in zones.candidates(weekly, *target, refs, session_match.last_week(now), [target_tf]):
                return zones.chart(*hit)
            raise ValueError("No current six-zone match. Refresh the scan.")
        if mode == "four_phase":
            if reference_tf != four_phase.DAYS:
                raise ValueError("Four-phase charts require a 3D reference")
            ref = four_phase.reference(daily, *reference)
            if ref:
                for hit in four_phase.candidates(weekly, *target, [ref], session_match.last_week(now), [target_tf], min_score=0):
                    return four_phase.chart(*hit)
            raise ValueError("No current four-phase match. Refresh the scan.")
        if mode == "five_swing":
            if (target_tf, reference_tf) != (1, 8):
                raise ValueError("Five-swing charts require a 1W target and 8H session reference")
            ref = session_match.reference(daily, *reference)
            if ref:
                for hit in session_match.candidates(weekly, *target, [ref], session_match.last_week(now)):
                    return session_match.chart(*hit)
            raise ValueError("No current five-swing match. Refresh the scan.")
        weeks, r = ratio_series(weekly, *target)
        d = direction(r)
        if not d.q:
            raise ValueError(f"{ratio_name(*target)}: direction inconclusive, {d.reason}")
        if mode == "daily":
            if reference_tf not in DAILY_SIZES:
                raise ValueError("Expected a 1D through 4D historical reference")
            ref_weeks, ref_r = session_ratio(daily, *reference)
            end_aligned = True
        else:
            ref_weeks, ref_r = ratio_series(weekly, *reference)
        t, reason = turn(ref_r, d.q)
        if t is None:
            raise ValueError(f"{ratio_name(*reference)}: {reason}")
        sides = (
            (current(ratio_name(*target), weeks, r, d.q), target_tf),
            (historical(ratio_name(*reference), ref_weeks, ref_r, d.q, t), reference_tf),
        )
        out = []
        for side, h in sides:
            labels, prices, actual = bars(side, h, end_aligned)
            m_line, signal = macd(prices)
            e, why = events(prices, m_line, signal)
            out.append(
                PairSide(
                    timeframe=f"{h}D" if mode == "daily" and out else None,
                    name=side.name, weeks=h, mirrored=side.mirrored, times=labels.tolist(), closes=actual.tolist(),
                    measured=prices.tolist(),
                    macd=[None if not np.isfinite(v) else float(v) for v in m_line],
                    signal=[None if not np.isfinite(v) else float(v) for v in signal],
                    events=None if e is None else {k: getattr(e, k) for k in ("p", "i", "j", "m", "c", "l")},
                    reason=why,
                )
            )
        return PairChart(direction=d.name, current=out[0], historical=out[1], pivot=int(ref_weeks[t.pivot]))
