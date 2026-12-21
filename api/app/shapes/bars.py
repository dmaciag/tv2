"""The bars and lines of a ratio on each timeframe of the Shapes page."""

from typing import Literal, get_args

import numpy as np
import pandas as pd

from app.indicators.adx import ADX
from app.indicators.macd import MACD
from app.patterns.ratios import SECONDS_PER_DAY, merge_weeks
from app.shapes.finder import Chart

ShapeTimeframe = Literal["1d", "2d", "3d", "1wk", "2wk"]
SHAPE_TIMEFRAMES: tuple[ShapeTimeframe, ...] = get_args(ShapeTimeframe)
# The scan looks at the five above. A chart that has been opened can be put on any of these.
ChartTimeframe = Literal[
    "1d", "2d", "3d", "4d", "5d", "6d", "7d", "8d", "9d", "10d", "1wk", "2wk", "3wk", "4wk"
]  # fmt: skip
LABELS: dict[str, str] = {t: t.upper().removesuffix("K") for t in get_args(ChartTimeframe)}  # 1wk is 1W
MIN_BARS = 60  # MACD and its signal take 34 bars to start, and a pattern needs some after that


def _grouped(bars: pd.DataFrame, group: np.ndarray) -> pd.DataFrame:
    first = np.flatnonzero(np.diff(group, prepend=group[0] - 1))
    last = np.append(first[1:], len(bars)) - 1
    return pd.DataFrame(
        {
            "open": bars["open"].to_numpy()[first],
            "high": np.maximum.reduceat(bars["high"].to_numpy(), first),
            "low": np.minimum.reduceat(bars["low"].to_numpy(), first),
            "close": bars["close"].to_numpy()[last],
        },
        index=bars.index[first],
    )


def timeframe_bars(daily: pd.DataFrame, timeframe: ChartTimeframe) -> pd.DataFrame:
    """Daily bars merged as the Charts page merges them: days from the first bar, weeks by the calendar."""
    weekly = timeframe.endswith("wk")
    size = int(timeframe.removesuffix("wk").removesuffix("d"))
    bars = merge_weeks(daily) if weekly else daily[["open", "high", "low", "close"]]
    if bars.empty or size == 1:
        return bars
    if weekly:
        return _grouped(bars, (bars.index.to_numpy() // SECONDS_PER_DAY + 3) // (7 * size))
    return _grouped(bars, np.arange(len(bars)) // size)


def chart(bars: pd.DataFrame) -> Chart | None:
    """The lines of these bars, or None if there are too few."""
    if len(bars) < MIN_BARS:
        return None
    macd = MACD().lines(bars)
    di = ADX().lines(bars)
    lines = [bars["close"], macd["macd"][1], macd["signal"][1], *(di[k][1] for k in ("adx", "plus_di", "minus_di"))]
    values = [line.to_numpy(dtype=float) for line in lines]
    known = np.logical_and.reduce([np.isfinite(v) for v in values])
    if not known.any():
        return None
    ready = int(known.argmax())
    # An average, once started, only stops on a broken bar; then nothing after it can be trusted.
    return Chart(values, ready) if known[ready:].all() else None
