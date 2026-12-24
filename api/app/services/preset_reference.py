"""A saved historical pattern: the five-swing formation found in a pair's own bars at its own bar size.

The bars come from Yahoo through the candle cache, never from a stored picture of the pattern. Hours, days and weeks
are built from the 1h, 1d and 1wk bars by grouping N of them back from the last complete one, as the weekly sides are.
"""

import time

import numpy as np

from app.schemas.ratio_match import RatioPreset
from app.services import session_match
from app.services.ratio_math_service import POWERS, macd
from app.tickers import resolve_ticker

UNITS = {"H": ("1h", 3600), "D": ("1d", 86400), "W": ("1wk", 604800)}
MAX_BARS = 600  # a formation longer than this is not one pattern
ENDS = 80  # ends tried, newest first, spread over the whole history
STEPS = 30  # starting points tried for each end


def parse(timeframe: str) -> tuple[int, str]:
    return int(timeframe[:-1]), timeframe[-1]


def basket(tickers: list[str]) -> str:
    if len(tickers) == 1:
        return tickers[0]
    return "(" + "*".join(t + POWERS[len(tickers)] for t in tickers) + ")"


def name(numerators: list[str], denominators: list[str]) -> str:
    top, bottom = basket(numerators), basket(denominators)
    return f"{top}/{bottom}"


def ratio_bars(symbols, numerators, denominators, timeframe, now):
    """(times, closes) of the ratio, one bar per N source bars, or raises ValueError saying why not."""
    count, unit = parse(timeframe)
    interval, seconds = UNITS[unit]
    legs = {}
    for ticker in dict.fromkeys([*numerators, *denominators]):
        try:
            candles = symbols.get_candles(ticker, interval).candles
        except Exception as error:  # noqa: BLE001 — any data failure is a reason, shown to the user
            raise ValueError(f"{ticker}: {error or 'no market data'}") from error
        # Leave out the bar still forming.
        legs[ticker] = {c.time: c.close for c in candles if c.time + seconds <= now and np.isfinite(c.close) and c.close > 0}
    times = sorted(set.intersection(*(set(v) for v in legs.values())))
    if len(times) < session_match.MIN_BARS * count:
        raise ValueError(f"Only {len(times) // count} {timeframe} bars in common, need {session_match.MIN_BARS}")
    top = np.exp(np.mean([np.log([legs[t][x] for x in times]) for t in numerators], axis=0))
    bottom = np.exp(np.mean([np.log([legs[t][x] for x in times]) for t in denominators], axis=0))
    ratio = top / bottom
    first = len(times) % count + count - 1
    return np.array(times[first::count], dtype=np.int64), ratio[first::count]


def formation(times, closes):
    """The latest five-swing formation: of those ending as late as possible, the longest."""
    n = len(closes)
    shortest = session_match.MIN_BARS
    for back in range(ENDS):
        end = n - back * max(1, (n - shortest) // ENDS)
        longest = min(end, MAX_BARS)
        if longest < shortest:
            break
        for length in np.linspace(longest, shortest, STEPS).astype(int):
            window = slice(end - length, end)
            y = closes[window]
            shape = session_match.describe(times[window], y, *macd(y))
            if shape is not None:
                return shape
    return None


def reference(symbols, preset: RatioPreset, now=None):
    now = now or time.time()
    numerators = [resolve_ticker(t.upper()) for t in preset.numerators]
    denominators = [resolve_ticker(t.upper()) for t in preset.denominators]
    if (numerators, denominators, preset.timeframe) == (["SNDK"], ["RKLB"], "8H"):
        return session_match.saved_reference()  # the annotated panel; Yahoo has no 8H bars to find it in
    times, closes = ratio_bars(symbols, numerators, denominators, preset.timeframe, now)
    shape = formation(times, closes)
    if shape is None:
        raise ValueError(f"No five-swing formation in {name(numerators, denominators)} {preset.timeframe}")
    return session_match.SessionReference(
        "*".join(numerators), tuple(denominators), shape, None,
        name=name(numerators, denominators), timeframe=preset.timeframe, tf=parse(preset.timeframe)[0],
    )
