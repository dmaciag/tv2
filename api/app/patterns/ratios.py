"""Every ratio of a ticker to a small basket of others, and a search for shoes in many of them at once.

The search runs in worker processes, so this module only imports what they need.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from itertools import combinations
from typing import Literal, get_args

import numpy as np
import pandas as pd

from app.arithmetic.bars import FIELDS, formula_bars
from app.arithmetic.expression import parse
from app.indicators.adx import ADX
from app.patterns.config import PatternConfig
from app.patterns.engine import ShoeDetector

LINES = ["adx", "plus_di", "minus_di"]
SECONDS_PER_DAY = 86_400

# Bars of 1, 2 or 3 days, or of 1, 2 or 3 weeks, merged from daily ones as the chart does.
Timeframe = Literal["1d", "2d", "3d", "1wk", "2wk", "3wk"]
TIMEFRAMES: tuple[Timeframe, ...] = get_args(Timeframe)  # the only ones searched for shoes
DEFAULT_TIMEFRAMES: tuple[Timeframe, ...] = ("1d", "1wk")

Direction = Literal["forward", "reverse"]  # a reverse shoe is a forward one flipped across the vertical axis
DIRECTIONS: tuple[Direction, ...] = get_args(Direction)

Search = tuple[Timeframe, Direction]  # one look at a ratio

# Tickers in a basket, and the power each is raised to so that the basket as a whole weighs about 1.
POWERS = {1: "", 2: "^0.5", 3: "^0.33"}


def ratios(tickers: list[str], largest: int = max(POWERS)) -> Iterator[str]:
    """Every ticker over every basket of one to `largest` of the others, smallest baskets first."""
    for size in range(1, largest + 1):
        for top in tickers:
            for bottom in combinations([t for t in tickers if t != top], size):
                basket = "*".join(t + POWERS[size] for t in bottom)
                yield f"{top}/{basket}" if size == 1 else f"{top}/({basket})"


def composite_ratios(numerators: list[str], denominators: list[str], largest: int) -> Iterator[str]:
    """One numerator, itself a basket if several tickers, over every basket of the denominators it is not made of."""
    size = len(numerators)
    top = "*".join(t + POWERS[size] for t in numerators)
    top = top if size == 1 else f"({top})"
    others = [t for t in denominators if t not in numerators]
    for size in range(1, largest + 1):
        for bottom in combinations(others, size):
            basket = "*".join(t + POWERS[size] for t in bottom)
            yield f"{top}/{basket}" if size == 1 else f"{top}/({basket})"


def shoe_lines(bars: pd.DataFrame) -> pd.DataFrame:
    """ADX, +DI and -DI of these bars, from the first bar that has all three."""
    return pd.DataFrame({key: line for key, (_, line) in ADX().lines(bars).items()})[LINES].dropna()


@dataclass
class DailyPrices:
    """Daily bars of several tickers on one shared list of days."""

    days: np.ndarray
    present: dict[str, np.ndarray]  # ticker: whether it traded on each day
    fields: dict[str, dict[str, np.ndarray]]  # field: ticker: values


@dataclass
class RatioShoe:
    """The shoes of one ratio on one timeframe, described by the most recent."""

    ratio: str
    timeframe: Timeframe
    direction: Direction
    count: int
    start: int
    end: int
    status: str
    score: float


@dataclass
class RatioResult:
    ratio: str
    shoes: list[RatioShoe]
    without: list[Search]  # searched without finding a shoe
    no_data: bool = False


def merge_weeks(bars: pd.DataFrame) -> pd.DataFrame:
    """Daily bars as weekly ones dated on their Monday: the page's mergeWeeks()."""
    if bars.empty:
        return bars
    day = bars.index.to_numpy() // SECONDS_PER_DAY
    monday = day - (day + 3) % 7
    first = np.flatnonzero(np.diff(monday, prepend=monday[0] - 1))
    last = np.append(first[1:], len(bars)) - 1
    return pd.DataFrame(
        {
            "open": bars["open"].to_numpy()[first],
            "high": np.maximum.reduceat(bars["high"].to_numpy(), first),
            "low": np.minimum.reduceat(bars["low"].to_numpy(), first),
            "close": bars["close"].to_numpy()[last],
        },
        index=monday[first] * SECONDS_PER_DAY,
    )


def merge_timeframe(daily: pd.DataFrame, timeframe: Timeframe) -> pd.DataFrame:
    """Daily bars as bars of this timeframe: the page's mergeCandles(), each dated on its first bar."""
    if timeframe == "1d" or daily.empty:
        return daily
    size = int(timeframe[0])
    if timeframe.endswith("wk"):
        weekly = merge_weeks(daily)
        if size == 1:
            return weekly
        day = weekly.index.to_numpy() // SECONDS_PER_DAY
        keys = (day + 3) // (7 * size)
        bars = weekly
    else:
        keys = np.arange(len(daily)) // size
        bars = daily
    first = np.flatnonzero(np.diff(keys, prepend=keys[0] - 1))
    last = np.append(first[1:], len(bars)) - 1
    return pd.DataFrame(
        {
            "open": bars["open"].to_numpy()[first],
            "high": np.maximum.reduceat(bars["high"].to_numpy(), first),
            "low": np.minimum.reduceat(bars["low"].to_numpy(), first),
            "close": bars["close"].to_numpy()[last],
        },
        index=bars.index.to_numpy()[first],
    )


def ratio_bars(prices: DailyPrices, ratio: str) -> pd.DataFrame:
    node = parse(ratio)
    tickers = node.tickers()
    shared = np.logical_and.reduce([prices.present[t] for t in tickers])
    bars, usable = formula_bars(node, lambda field: {t: prices.fields[field][t][shared] for t in tickers})
    index = prices.days[shared][usable] * SECONDS_PER_DAY
    return pd.DataFrame({f: bars[f][usable] for f in FIELDS}, index=index)


# Set once in each worker process, rather than sent with every batch.
_prices: DailyPrices
_detector: ShoeDetector


def start_worker(prices: DailyPrices, config: PatternConfig, references: list[np.ndarray]) -> None:
    global _prices, _detector
    _prices, _detector = prices, ShoeDetector(config, references)


def search_batch(batch: list[tuple[str, list[Search]]]) -> list[RatioResult]:
    return [search(_prices, _detector, ratio, searches) for ratio, searches in batch]


def search(prices: DailyPrices, detector: ShoeDetector, ratio: str, searches: list[Search]) -> RatioResult:
    daily = ratio_bars(prices, ratio)
    result = RatioResult(ratio=ratio, shoes=[], without=[], no_data=daily.empty)
    if daily.empty:
        return result
    tables: dict[Timeframe, pd.DataFrame] = {}
    for timeframe, direction in searches:
        if timeframe not in tables:
            tables[timeframe] = shoe_lines(merge_timeframe(daily, timeframe))
        lines = tables[timeframe]
        found = detector.scan(*(lines[key].to_numpy() for key in LINES), direction=direction)
        if not found:
            result.without.append((timeframe, direction))
            continue
        latest = max(found, key=lambda d: d.end)
        result.shoes.append(
            RatioShoe(
                ratio=ratio,
                timeframe=timeframe,
                direction=direction,
                count=len(found),
                start=int(lines.index[latest.start]),
                end=int(lines.index[latest.end]),
                status=latest.status,
                score=latest.overall,
            )
        )
    return result
