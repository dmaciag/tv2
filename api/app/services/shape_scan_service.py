import os
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import comb
from multiprocessing import get_context

import numpy as np
import pandas as pd

from app.arithmetic.expression import ExpressionError, parse
from app.patterns.ratios import ratio_bars, ratios
from app.schemas.indicator import IndicatorLine, IndicatorPoint, IndicatorResult
from app.schemas.shape_scan import (
    ShapeBox,
    ShapeComparison,
    ShapeLeg,
    ShapeOutline,
    ShapePanel,
    ShapeRow,
    ShapeScanError,
    ShapeScanProgress,
    ShapeSide,
)
from app.schemas.symbol import Candle, CandleSeries
from app.services.shoe_scan_service import _daily_prices
from app.services.symbol_service import InvalidTickerError, NoMarketDataError, SymbolService
from app.shapes.bars import LABELS, MIN_BARS, SHAPE_TIMEFRAMES, ChartTimeframe, ShapeTimeframe, chart, timeframe_bars
from app.shapes.compare import Placed, exact, is_confirmed, most_alike, same_time
from app.shapes.examples import FORMULAS, began, example, span
from app.shapes.finder import Chart, Piece, climb_start, macd_legs, pieces
from app.shapes.likeness import PANELS, SIMILAR, Box, box, overall, reasons, references
from app.shapes.names import shape, yellow_box_fits
from app.shapes.rating import rate, word
from app.shapes.scan import MAX_BASKET, search_batch, start_worker
from app.tickers import resolve_ticker

BATCH = 8  # ratios given to a worker at a time
WORKERS = max(1, (os.cpu_count() or 2) - 1)
WEEK = 7 * 24 * 3600
OLD = timedelta(hours=20)  # prices downloaded longer ago are downloaded again: a reversal is about now


def ratio_count(tickers: int) -> int:
    return tickers * sum(comb(tickers - 1, size) for size in range(1, MAX_BASKET + 1)) if tickers else 0


def clean(tickers: list[str]) -> list[str]:
    """Upper case, crypto shorthands spelled out, and each one once."""
    return list(dict.fromkeys(resolve_ticker(t) for t in tickers if t.strip()))


def _is_usable(ticker: str) -> bool:
    """Whether it is one ticker, and not a formula or junk."""
    try:
        return parse(ticker).tickers() == {ticker}
    except ExpressionError:
        return False


class ShapeScanService:
    """Looks for a possible reversal in every ratio of a list of tickers, on each timeframe."""

    def __init__(self, symbols: SymbolService, workers: int = WORKERS):
        self.symbols = symbols
        self.workers = workers

    def run(self, tickers: list[str], min_rating: float = 0) -> Iterator[ShapeScanProgress]:
        """The reversals rated at least `min_rating` as they are found, with how much of the work is done."""
        tickers = clean(tickers)
        done, low = 0, 0
        total = len(tickers) + ratio_count(len(tickers)) * len(SHAPE_TIMEFRAMES)
        yield ShapeScanProgress(done=done, total=total)

        series: dict[str, CandleSeries] = {}
        for ticker in tickers:
            found, error = self._prices(ticker)
            if found:
                series[ticker] = found
            done += 1
            yield ShapeScanProgress(
                done=done, total=total, errors=[ShapeScanError(name=ticker, message=error)] if error else []
            )

        names = list(ratios(list(series), MAX_BASKET))
        total = len(tickers) + len(names) * len(SHAPE_TIMEFRAMES)
        yield ShapeScanProgress(done=done, total=total)
        if not names:
            return

        batches = [names[i : i + BATCH] for i in range(0, len(names), BATCH)]
        pool = ProcessPoolExecutor(
            min(self.workers, len(batches)),
            mp_context=get_context("spawn"),
            initializer=start_worker,
            initargs=(_daily_prices(series),),
        )
        try:
            for batch, results in zip(batches, pool.map(search_batch, batches)):
                done += len(batch) * len(SHAPE_TIMEFRAMES)
                found = [f for r in results for f in r.found]
                rows = [ShapeRow.model_validate(f) for f in found if f.rating >= min_rating]
                low += len(found) - len(rows)
                yield ShapeScanProgress(
                    done=done,
                    total=total,
                    low_count=low,
                    rows=rows,
                    errors=[
                        ShapeScanError(name=r.ratio, message="Its tickers have no days in common")
                        for r in results
                        if r.no_data
                    ],
                )
        finally:
            # Also reached when the page stops listening part way.
            pool.shutdown(wait=False, cancel_futures=True)

    def _prices(self, ticker: str) -> tuple[CandleSeries | None, str | None]:
        """Daily prices no older than a day where Yahoo can be reached, and what went wrong if not."""
        if not _is_usable(ticker):
            return None, "Not a ticker that can be used in a ratio"
        try:
            found = self.symbols.get_candles(ticker, "1d")
        except (InvalidTickerError, NoMarketDataError):
            return None, "No market data, so its ratios were left out"
        fetched = found.fetched_at if found.fetched_at.tzinfo else found.fetched_at.replace(tzinfo=UTC)
        if datetime.now(UTC) - fetched < OLD:
            return found, None
        try:
            return self.symbols.get_candles(ticker, "1d", force=True), None
        except Exception:  # whatever the download failed on, the older prices still do
            return found, f"Could not get newer prices, so those of {fetched:%b %-d} were used"

    def compare(
        self,
        ratio: str,
        scanned: ShapeTimeframe,
        top: int,
        end: int,
        image: str,
        left: ChartTimeframe,
        right: ChartTimeframe | None,
    ) -> ShapeComparison:
        """A pattern of a run beside its screenshot. Either can be put on another timeframe, and all is worked out again.

        `scanned`, `top` and `end` say where the run found it; `right` is None for the screenshot itself.
        """
        known = references()
        item = next(i for i, r in enumerate(known.items) if r["image"] == image)
        title, own = known.items[item]["title"], known.items[item]["timeframe"]

        bars, mine_chart = self._lines(ratio, left)
        times = bars.index.to_numpy()
        placed = None
        if mine_chart:
            if left == scanned:
                placed = exact(mine_chart, *(int(i) for i in np.searchsorted(times, [top, end])))
            placed = placed or same_time(mine_chart, times, top, self._last_moment(ratio, scanned, end))
        mine, mine_box = _side(ratio, LABELS[left], bars, mine_chart, placed)

        if right is None:
            bars, c, drawn = example(image)
            their_box = known.boxes[item]
            theirs = _drawn(title, own, bars, c, drawn, their_box)
            theirs.labeled, theirs.bars = True, their_box.bars
        else:
            theirs, their_box = self._example_on(title, image, right, mine_box)

        alike, total, why = None, 0.0, dict.fromkeys(PANELS, "")
        if mine_box and their_box:
            alike, why = known.likeness(mine_box, [their_box])[0], reasons(mine_box, their_box)
            total = float(overall(alike[None], mine_box, [their_box])[0])
        m = placed.match if placed and placed.scored else None
        status = rating = None
        if m:
            status = "confirmed" if is_confirmed(mine_chart, m.cross) else "forming"
        if m and alike is not None:
            climb = climb_start(mine_chart.lines[0], m)
            fits = yellow_box_fits(mine_chart, (climb, m.cross), (m.top, m.cross), (m.top, m.cross))
            rating = rate(m.score, total, sum(fits.values()), status)
        scores = {"price": m.price, "macd": m.macd, "adx": m.adx_di} if m else {}
        return ShapeComparison(
            left=mine,
            right=theirs,
            status=status,
            rating=None if rating is None else round(rating, 1),
            word=None if rating is None else word(rating),
            likeness=None if alike is None else round(total, 1),
            similar=alike is not None and total >= SIMILAR,
            same_detail=self._same_detail(ratio, mine.start, mine.end, theirs.bars),
            panels=[
                ShapePanel(
                    panel=p,
                    score=round(scores[p], 1) if m else None,
                    likeness=None if alike is None else round(float(alike[i]), 1),
                    why=why[p],
                )
                for i, p in enumerate(PANELS)
            ],
        )

    def _same_detail(self, ratio: str, top: int | None, end: int | None, bars: int | None) -> ChartTimeframe | None:
        """The timeframe that draws the stretch with about as many bars as the other chart has."""
        if not (top and end and bars):
            return None
        daily, _ = self._lines(ratio, "1d")
        days = int(((daily.index >= top) & (daily.index <= end)).sum())
        a_week = days / max((end - top) / WEEK, 1)
        far = {t: abs(np.log(days / bars / (int(t[:-2]) * a_week if t.endswith("wk") else int(t[:-1])))) for t in LABELS}
        return min(far, key=far.get)

    def _last_moment(self, ratio: str, timeframe: ChartTimeframe, start: int) -> int:
        """When the bar that starts then is over: on a shorter timeframe the pattern goes on to there."""
        bars, _ = self._lines(ratio, timeframe)
        after = bars.index[bars.index > start]
        return int(after[0]) - 1 if len(after) else int(pd.Timestamp.now().timestamp())

    def _lines(self, ratio: str, timeframe: ChartTimeframe) -> tuple[pd.DataFrame, Chart | None]:
        prices = _daily_prices({t: self.symbols.get_candles(t, "1d") for t in parse(ratio).tickers()})
        bars = timeframe_bars(ratio_bars(prices, ratio), timeframe)
        return bars, chart(bars)

    def _example_on(
        self, title: str, image: str, timeframe: ChartTimeframe, like: Box | None
    ) -> tuple[ShapeSide, Box | None]:
        """A screenshot's ratio on another timeframe, from real prices."""
        if image not in FORMULAS:
            return ShapeSide(title=title, timeframe=LABELS[timeframe], note="Add its ratio to FORMULAS in examples.py"), None
        try:
            bars, c = self._lines(FORMULAS[image], timeframe)
        except NoMarketDataError:
            return ShapeSide(title=title, timeframe=LABELS[timeframe], note="Yahoo has no prices for it"), None
        placed = c and same_time(c, bars.index.to_numpy(), *span(image))
        if c and not placed and like:
            placed = most_alike(c, like)
            if placed:
                placed.note = "Too few bars at your labeled dates, so this is its most similar pattern on this timeframe"
        # The climb is taken from where it was marked by hand, if the pattern is the one that was marked.
        start = None
        if placed and not placed.note.startswith("Too few"):
            start = int(np.searchsorted(bars.index.to_numpy(), began(image), side="right")) - 1
        return _side(title, LABELS[timeframe], bars, c, placed, start)


def _too_few(bars: pd.DataFrame, timeframe: str) -> str:
    first = pd.Timestamp(int(bars.index[0]), unit="s")
    return f"No shapes: too few {timeframe} bars at these dates for MACD and ADX (prices start {first:%b %Y})"


def _side(
    title: str, timeframe: str, bars: pd.DataFrame, c: Chart | None, placed: Placed | None, start: int | None = None
) -> tuple[ShapeSide, Box | None]:
    if c is None:
        return ShapeSide(title=title, timeframe=timeframe, note=f"Only {len(bars)} bars on this timeframe, needs {MIN_BARS}"), None
    if placed is None:
        return _drawn(title, timeframe, bars, c, [], None, _too_few(bars, timeframe)), None
    m = placed.match
    boxes = pieces(c, m)
    if start is not None and start < m.top:
        climb = boxes[0].start  # both the yellow box and the first mountain begin there
        boxes = [replace(p, start=max(start, 0)) if p.panel == "price" and p.start == climb else p for p in boxes]
    squeezed = box(c.lines, m.top, m.cross, boxes)
    side = _drawn(title, timeframe, bars, c, boxes, squeezed, placed.note)
    side.top, side.bars = int(bars.index[m.top]), squeezed.bars
    side.score = round(m.score, 1) if placed.scored else None
    return side, squeezed


def _drawn(
    title: str, timeframe: str, bars: pd.DataFrame, c: Chart, boxes: list[Piece], squeezed: Box | None, note: str = ""
) -> ShapeSide:
    at = [int(t) for t in bars.index]

    def line(key: str, label: str, i: int) -> IndicatorLine:
        points = [IndicatorPoint(time=t, value=v) for t, v in zip(at, c.lines[i].tolist()) if np.isfinite(v)]
        return IndicatorLine(key=key, label=label, values=points)

    def drawn_box(p: Piece) -> ShapeBox:
        part = slice(p.start, p.end + 1)
        inside = {
            "price": [bars["low"].to_numpy()[part], bars["high"].to_numpy()[part]],
            "macd": [c.lines[i][part] for i in (1, 2)],
            "adx": [c.lines[i][part] for i in (3, 4, 5)],
        }[p.panel]
        return ShapeBox(
            panel=p.panel, name=p.name, start=at[p.start], end=at[p.end],
            low=np.min(inside), high=np.max(inside), shape=shape(p.panel, c, p.start, p.end)[0],
        )  # fmt: skip

    whole = [p for p in boxes if p.name == "1" and p.panel == "price"]
    children = [p for p in boxes if p.panel == "macd" and p.name != "1"]
    return ShapeSide(
        title=title,
        timeframe=timeframe,
        note=note,
        start=at[whole[0].start] if whole else None,
        end=at[whole[0].end] if whole else None,
        candles=[
            Candle(time=t, open=o, high=h, low=lo, close=close, adj_close=close, volume=0)
            for t, o, h, lo, close in zip(at, bars["open"], bars["high"], bars["low"], bars["close"])
        ],
        indicators=[
            IndicatorResult(id="macd", name="MACD", params={}, lines=[line("macd", "MACD", 1), line("signal", "Signal", 2)]),
            IndicatorResult(
                id="adx", name="ADX / DMI", params={},
                lines=[line("adx", "ADX", 3), line("plus_di", "+DI", 4), line("minus_di", "-DI", 5)],
            ),
        ],
        boxes=[drawn_box(p) for p in boxes],
        legs=[
            ShapeLeg(
                piece=leg.piece, number=leg.number, start=at[leg.start], end=at[leg.end],
                from_value=leg.from_value, to_value=leg.to_value, fit=round(leg.fit, 2),
            )
            for leg in (macd_legs(c.lines[1], children) if children else [])
        ],
        outline=ShapeOutline(
            price=squeezed.price.tolist(), macd=squeezed.macd.tolist(),
            adx=squeezed.adx[0].tolist(), lead=squeezed.adx[1].tolist(),
        ) if squeezed else None,
    )  # fmt: skip
