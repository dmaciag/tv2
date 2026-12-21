"""Search many ratios for a reversal they are showing now. Runs in worker processes."""

from dataclasses import dataclass

import pandas as pd

from app.patterns.ratios import DailyPrices, ratio_bars
from app.shapes.bars import SHAPE_TIMEFRAMES, ShapeTimeframe, chart, timeframe_bars
from app.shapes.finder import Chart, Found, climb_start, current, pieces
from app.shapes.likeness import SIMILAR, References, box, reasons, references
from app.shapes.names import shape, yellow_box_fits
from app.shapes.rating import rate, word

MAX_BASKET = 2  # tickers below the line. Three would make about 20 times as many ratios of 60 tickers
# The biggest pattern and its climb take under 600 bars; the rest is for the averages to settle, so that leaving out the
# bars before them changes nothing.
ENOUGH = 1000


@dataclass
class ShapeResult:
    """The reversal one ratio shows on one timeframe. Times are Unix seconds."""

    ratio: str
    timeframe: ShapeTimeframe
    status: str
    rating: float
    word: str
    score: float  # how well it keeps the rules, and the same by panel
    price_score: float
    macd_score: float
    adx_score: float
    likeness: float  # to the closest screenshot, and the same by panel
    price_likeness: float
    macd_likeness: float
    adx_likeness: float
    price_why: str  # what sets each panel apart from the screenshot's
    macd_why: str
    adx_why: str
    similar: bool  # whether the closest screenshot is alike at all, and not just the least unlike
    like_title: str
    like_timeframe: str
    like_image: str
    price_shape: str
    macd_shape: str
    adx_shape: str
    start: int
    top: int
    low: int
    end: int
    bars: int  # top to end
    bars_ago: int
    change_since: float  # price now against price at the end, as a share


@dataclass
class RatioShapes:
    ratio: str
    found: list[ShapeResult]
    searched: int
    no_data: bool = False


def describe(ratio: str, timeframe: ShapeTimeframe, bars: pd.DataFrame, c: Chart, f: Found, known: References) -> ShapeResult:
    m = f.match
    climb = climb_start(c.lines[0], m)
    mine = box(c.lines, m.top, m.cross, pieces(c, m))
    best, likeness, by_panel = known.closest(mine)
    like, why = known.items[best], reasons(mine, known.boxes[best])
    fits = yellow_box_fits(c, (climb, m.cross), (m.top, m.cross), (m.top, m.cross))
    rating = rate(m.score, likeness, sum(fits.values()), f.status)
    at = bars.index
    return ShapeResult(
        ratio=ratio,
        timeframe=timeframe,
        status=f.status,
        rating=round(rating, 1),
        word=word(rating),
        score=round(m.score, 1),
        price_score=round(m.price, 1),
        macd_score=round(m.macd, 1),
        adx_score=round(m.adx_di, 1),
        likeness=round(likeness, 1),
        similar=likeness >= SIMILAR,
        price_likeness=round(by_panel["price"], 1),
        macd_likeness=round(by_panel["macd"], 1),
        adx_likeness=round(by_panel["adx"], 1),
        price_why=why["price"],
        macd_why=why["macd"],
        adx_why=why["adx"],
        like_title=like["title"],
        like_timeframe=like["timeframe"],
        like_image=like["image"],
        price_shape=shape("price", c, climb, m.cross)[0],
        macd_shape=shape("macd", c, m.top, m.cross)[0],
        adx_shape=shape("adx", c, m.top, m.cross)[0],
        start=int(at[climb]),
        top=int(at[m.top]),
        low=int(at[m.low]),
        end=int(at[m.cross]),
        bars=m.cross - m.top,
        bars_ago=len(bars) - 1 - m.cross,
        change_since=round(float(c.lines[0][-1] / c.lines[0][m.cross] - 1), 4),
    )


def search(prices: DailyPrices, ratio: str, known: References) -> RatioShapes:
    daily = ratio_bars(prices, ratio)
    result = RatioShapes(ratio, [], 0, no_data=daily.empty)
    for timeframe in () if daily.empty else SHAPE_TIMEFRAMES:
        bars = timeframe_bars(daily, timeframe).iloc[-ENOUGH:]
        c = chart(bars)
        result.searched += 1
        found = c and current(c)
        if found:
            result.found.append(describe(ratio, timeframe, bars, c, found, known))
    return result


# Set once in each worker process, rather than sent with every batch.
_prices: DailyPrices


def start_worker(prices: DailyPrices) -> None:
    global _prices
    _prices = prices
    references()


def search_batch(batch: list[str]) -> list[RatioShapes]:
    return [search(_prices, ratio, references()) for ratio in batch]
