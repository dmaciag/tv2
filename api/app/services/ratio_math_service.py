"""The individual math of the historical ratio match: pure functions, no data access.

Each function follows a numbered section of
pattern_rules/ratio_examples/TSLA_CHGG_3W_TTD_NVDA_5W/TSLA_CHGG_3W_TTD_NVDA_5W.txt (the spec).
Indices are zero-based, logarithms natural, and a bar index is the unit of time.
"""

from dataclasses import dataclass

import numpy as np

SECONDS_PER_DAY = 86_400
WEEK = 7 * SECONDS_PER_DAY
GRID = 201  # positions every path is interpolated to (section 6)
POWERS = {1: "", 2: "^0.5", 3: "^0.33"}


# Section 1: inputs


def weekly_closes(times: np.ndarray, closes: np.ndarray, now: float) -> dict[int, float]:
    """Daily closes as weekly ones, keyed by the Monday (Unix seconds) the week starts on.

    The last close of each week is its close. A week that has not ended by `now` is left out, and so is any
    close that is not positive and finite.
    """
    day = times // SECONDS_PER_DAY
    monday = (day - (day + 3) % 7) * SECONDS_PER_DAY
    out: dict[int, float] = {}
    for m, c in zip(monday.tolist(), closes.tolist()):
        if np.isfinite(c) and c > 0:
            out[m] = c  # days are in order, so the last one of the week wins
    return {m: c for m, c in out.items() if m + WEEK <= now}


def ratio_name(numerator: str, denominators: tuple[str, ...]) -> str:
    basket = "*".join(t + POWERS[len(denominators)] for t in denominators)
    return f"{numerator}/{basket}" if len(denominators) == 1 else f"{numerator}/({basket})"


def ratio_series(
    weekly: dict[str, dict[int, float]], numerator: str, denominators: tuple[str, ...]
) -> tuple[np.ndarray, np.ndarray]:
    """R[t] = X[t] / (Y1[t]·Y2[t])^(1/k) on the weeks every ticker has, as (Mondays, R).

    A missing interior week is never compressed: if the common weeks have a gap, only the last contiguous run is
    kept, so every bar is one week.
    """
    tickers = (numerator, *denominators)
    if any(t not in weekly for t in tickers):
        return np.array([], dtype=np.int64), np.array([])
    common = sorted(set.intersection(*(set(weekly[t]) for t in tickers)))
    if not common:
        return np.array([], dtype=np.int64), np.array([])
    weeks = np.array(common, dtype=np.int64)
    gaps = np.flatnonzero(np.diff(weeks) != WEEK)
    if len(gaps):
        weeks = weeks[gaps[-1] + 1 :]
    top = np.array([weekly[numerator][w] for w in weeks.tolist()])
    bottom = np.prod([np.array([weekly[t][w] for w in weeks.tolist()]) for t in denominators], axis=0)
    return weeks, top / bottom ** (1 / len(denominators))


# Section 2: the line fitted to a leg


@dataclass(frozen=True)
class Fit:
    beta: float  # slope in log ratio per unit of normalized time
    alpha: float
    r2: float


def ols(z: np.ndarray) -> Fit | None:
    """Least squares line through z (log values) against x[i] = i/(n-1). None for fewer than 2 points or a flat path."""
    n = len(z)
    if n < 2:
        return None
    x = np.arange(n) / (n - 1)
    xbar, zbar = x.mean(), z.mean()
    sxx = ((x - xbar) ** 2).sum()
    beta = float(((x - xbar) * (z - zbar)).sum() / sxx)
    alpha = float(zbar - beta * xbar)
    tss = float(((z - zbar) ** 2).sum())
    if tss == 0:
        return None
    rss = float(((z - (alpha + beta * x)) ** 2).sum())
    return Fit(beta, alpha, 1 - rss / tss)


# Section 4: aggregation


def aggregate(values: np.ndarray, labels: np.ndarray, h: int, end_aligned: bool) -> tuple[np.ndarray, np.ndarray]:
    """h-week bars: P[j] = R[end_j], labelled by the week the bar starts. Incomplete groups are left out.

    Forward alignment starts at the first week; end alignment drops the first N mod h weeks instead, so the last
    week is always kept.
    """
    n = len(values) // h
    offset = len(values) % h if end_aligned else 0
    starts = offset + np.arange(n) * h
    return values[starts + h - 1], labels[starts]


# Section 5: the indicator


def ema(values: np.ndarray, n: int) -> np.ndarray:
    """EMA_n seeded with the mean of its first n finite values, missing before. Leading missing values are skipped."""
    out = np.full(len(values), np.nan)
    finite = np.flatnonzero(np.isfinite(values))
    if len(finite) < n:
        return out
    first = finite[0]
    seed = first + n - 1
    out[seed] = values[first : seed + 1].mean()
    a = 2 / (n + 1)
    for t in range(seed + 1, len(values)):
        out[t] = a * values[t] + (1 - a) * out[t - 1]
    return out


def macd(prices: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """MACD = EMA_12 - EMA_26 of the actual closes, and its signal EMA_9. The first MACD is at 25, the signal at 33."""
    m = ema(prices, 12) - ema(prices, 26)
    return m, ema(m, 9)


def peaks(values: np.ndarray) -> np.ndarray:
    """Local maxima, as scipy.signal.find_peaks finds them with no conditions.

    A peak has a lower neighbour on both sides; a flat top counts once, at its midpoint (rounded down).
    Missing values never belong to a peak.
    """
    found = []
    n = len(values)
    i = 1
    while i < n - 1:
        if np.isfinite(values[i]) and np.isfinite(values[i - 1]) and values[i - 1] < values[i]:
            ahead = i + 1
            while ahead < n - 1 and values[ahead] == values[i]:
                ahead += 1
            if ahead < n and np.isfinite(values[ahead]) and values[ahead] < values[i]:
                found.append((i + ahead - 1) // 2)
                i = ahead
                continue
        i += 1
    return np.array(found, dtype=int)


# Section 6: comparing paths of different lengths


def grid(v: np.ndarray, points: int = GRID) -> np.ndarray:
    """The whole path interpolated once onto `points` positions, keeping the relative positions of its events."""
    n = len(v)
    u = np.arange(points) * (n - 1) / (points - 1)
    a = np.floor(u).astype(int)
    b = np.minimum(a + 1, n - 1)
    f = u - a
    return (1 - f) * v[a] + f * v[b]


def rmse(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Over the last axis, so stacks of vectors compare at once."""
    return np.sqrt(((x - y) ** 2).mean(axis=-1))


def corr(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Pearson correlation over the last axis. NaN where either side is constant."""
    xc = x - x.mean(axis=-1, keepdims=True)
    yc = y - y.mean(axis=-1, keepdims=True)
    den = np.sqrt((xc**2).sum(axis=-1) * (yc**2).sum(axis=-1))
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, (xc * yc).sum(axis=-1) / den, np.nan)
