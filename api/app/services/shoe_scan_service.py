import os
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np

from app.arithmetic.bars import FIELDS
from app.patterns.ratios import (
    SECONDS_PER_DAY,
    TIMEFRAMES,
    DailyPrices,
    RatioResult,
    RatioShoe,
    Timeframe,
    ratios,
    search_batch,
    start_worker,
)
from app.repositories.shoe_ticker_repository import ShoeTickerRepository
from app.schemas.shoe_scan import ShoeRow, ShoeScanError, ShoeScanProgress
from app.schemas.symbol import CandleSeries
from app.services.pattern_service import PatternService
from app.services.symbol_service import InvalidTickerError, NoMarketDataError, SymbolService

BATCH = 8  # ratios given to a worker at a time
WORKERS = max(1, (os.cpu_count() or 2) - 1)


class NoShoes:
    """Ratios already searched without finding a shoe, so the next run can pass over them.

    Kept while the server runs, and forgotten when the prices or the detection settings change.
    """

    def __init__(self):
        self.no_shoe_map_timeframe: set[str] = set()
        self._settings: object = None
        self._fetched: dict[str, object] = {}

    @staticmethod
    def key(ratio: str, timeframe: Timeframe) -> str:
        return f"{ratio}|{timeframe}"

    def start(self, settings: object, fetched: dict[str, object]) -> None:
        """Forget everything if it was found with other settings or other prices. New tickers change nothing."""
        repriced = any(self._fetched.get(ticker, at) != at for ticker, at in fetched.items())
        if settings != self._settings or repriced:
            self.no_shoe_map_timeframe.clear()
            self._fetched = {}
        self._settings = settings
        self._fetched |= fetched


no_shoes = NoShoes()


class ShoeScanService:
    """Looks for shoes in every ratio of the saved tickers, on each timeframe."""

    def __init__(
        self,
        tickers: ShoeTickerRepository,
        symbols: SymbolService,
        patterns: PatternService,
        no_shoes: NoShoes = no_shoes,
        workers: int = WORKERS,
    ):
        self.ticker_repository = tickers
        self.symbols = symbols
        self.patterns = patterns
        self.no_shoes = no_shoes
        self.workers = workers

    def tickers(self) -> list[str]:
        return self.ticker_repository.tickers()

    def run(self, force: bool = False) -> Iterator[ShoeScanProgress]:
        """The ratios that have a shoe as they are found, with how much of the work is done.

        Each ticker's prices are read once: from the cache, or from yfinance if it has none or with `force`.
        """
        tickers = self.tickers()
        done, hidden = 0, 0
        total = len(tickers) + sum(1 for _ in ratios(tickers)) * len(TIMEFRAMES)
        yield ShoeScanProgress(done=done, total=total, no_shoe_count=hidden)

        series: dict[str, CandleSeries] = {}
        for ticker in tickers:
            errors = []
            try:
                series[ticker] = self.symbols.get_candles(ticker, "1d", force=force)
            except (InvalidTickerError, NoMarketDataError):
                errors.append(ShoeScanError(name=ticker, message="No market data, so its ratios were left out"))
            done += 1
            yield ShoeScanProgress(done=done, total=total, no_shoe_count=hidden, errors=errors)

        config, references = self.patterns.get_config(), self.patterns.references()
        self.no_shoes.start(
            (config.model_dump_json(), [r.tobytes() for r in references]),
            {ticker: s.fetched_at for ticker, s in series.items()},
        )
        known = self.no_shoes.no_shoe_map_timeframe
        work: list[tuple[str, list[Timeframe]]] = []
        count = 0
        for ratio in ratios(list(series)):
            count += 1
            timeframes = [t for t in TIMEFRAMES if self.no_shoes.key(ratio, t) not in known]
            hidden += len(TIMEFRAMES) - len(timeframes)
            if timeframes:
                work.append((ratio, timeframes))
        done += hidden
        total = len(tickers) + count * len(TIMEFRAMES)
        yield ShoeScanProgress(done=done, total=total, no_shoe_count=hidden)
        if not work:
            return

        batches = [work[i : i + BATCH] for i in range(0, len(work), BATCH)]
        pool = ProcessPoolExecutor(
            min(self.workers, len(batches)),
            mp_context=get_context("spawn"),
            initializer=start_worker,
            initargs=(_daily_prices(series), config, references),
        )
        try:
            for batch, results in zip(batches, pool.map(search_batch, batches)):
                rows, errors = [], []
                for result in results:
                    rows += [_row(shoe) for shoe in result.shoes]
                    errors += self._note(result)
                    hidden += len(result.without)
                done += sum(len(timeframes) for _, timeframes in batch)
                yield ShoeScanProgress(done=done, total=total, no_shoe_count=hidden, rows=rows, errors=errors)
        finally:
            # Also reached when the page stops listening part way.
            pool.shutdown(wait=False, cancel_futures=True)

    def _note(self, result: RatioResult) -> list[ShoeScanError]:
        if result.no_data:
            return [ShoeScanError(name=result.ratio, message="Its tickers have no days in common")]
        self.no_shoes.no_shoe_map_timeframe.update(self.no_shoes.key(result.ratio, t) for t in result.without)
        return []


def _row(shoe: RatioShoe) -> ShoeRow:
    return ShoeRow(
        ratio=shoe.ratio,
        timeframe=shoe.timeframe,
        has_shoe=True,
        shoe_count=shoe.count,
        latest_start=shoe.start,
        latest_end=shoe.end,
        latest_status=shoe.status,
        latest_score=shoe.score,
    )


def _daily_prices(series: dict[str, CandleSeries]) -> DailyPrices:
    by_day = {t: {round(c.time / SECONDS_PER_DAY): c for c in s.candles} for t, s in series.items()}
    days = np.array(sorted(set().union(*by_day.values())))
    return DailyPrices(
        days=days,
        present={t: np.array([d in bars for d in days.tolist()]) for t, bars in by_day.items()},
        fields={
            field: {
                t: np.array([getattr(bars[d], field) if d in bars else np.nan for d in days.tolist()], dtype=float)
                for t, bars in by_day.items()
            }
            for field in FIELDS
        },
    )
