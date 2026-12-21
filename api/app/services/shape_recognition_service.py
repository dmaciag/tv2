import os
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

import numpy as np
import pandas as pd

from app.arithmetic.bars import FIELDS
from app.arithmetic.expression import parse
from app.patterns.ratios import DailyPrices, composite_ratios
from app.schemas.shape_recognition import RecognitionError, RecognitionProgress, RecognitionRow, SelfCheck
from app.schemas.symbol import CandleSeries
from app.services.shape_scan_service import ShapeScanService, clean
from app.services.shoe_scan_service import _daily_prices
from app.services.symbol_service import InvalidTickerError, NoMarketDataError, SymbolService
from app.shape_recognition.library import PANELS, ShapeDefinition, shapes
from app.shape_recognition.match import (
    TIMEFRAMES,
    WARM_UP,
    Target,
    cut,
    ratio_bars,
    reference,
    search_batch,
    source,
    span,
    start_worker,
)

MAX_BASKET = 2  # tickers below the line
BATCH = 8  # ratios given to a worker at a time
WORKERS = max(1, (os.cpu_count() or 2) - 1)
SELF_OVERLAP = 0.5  # an example finds itself if the match covers at least this share of its bars


def _timed_prices(series: dict[str, CandleSeries]) -> DailyPrices:
    """Intraday bars of several tickers on one shared list of times, in seconds."""
    by_time = {t: {c.time: c for c in s.candles} for t, s in series.items()}
    times = np.array(sorted(set().union(*by_time.values())))
    return DailyPrices(
        days=times,
        present={t: np.array([x in bars for x in times.tolist()]) for t, bars in by_time.items()},
        fields={
            f: {
                t: np.array([getattr(bars[x], f) if x in bars else np.nan for x in times.tolist()], dtype=float)
                for t, bars in by_time.items()
            }
            for f in FIELDS
        },
    )


def _ratios(numerators: list[str], denominators: list[str], historical: bool) -> list[str]:
    """Historical: every numerator over every basket of the denominators. Else the numerators as one composite."""
    if not historical:
        return list(composite_ratios(numerators, denominators, MAX_BASKET))
    return list(dict.fromkeys(r for n in numerators for r in composite_ratios([n], denominators, MAX_BASKET)))


def _bar_at(days: np.ndarray, date: str) -> int:
    return int(np.searchsorted(days, pd.Timestamp(date).timestamp(), side="right")) - 1


class ShapeRecognitionService:
    """Finds, in every ratio of the numerator to the denominators and on each timeframe, the stretch most like a shape."""

    def __init__(self, symbols: SymbolService, workers: int = WORKERS):
        self.symbols = symbols
        self.workers = workers

    def targets(self, library: list[ShapeDefinition]) -> tuple[list[Target], list[RecognitionError]]:
        """Each shape with its examples, and their children, measured from real prices."""
        targets, errors, _ = self._measure(library)
        return targets, errors

    def self_check(self) -> list[SelfCheck]:
        """Each example's own chart, at each of its timeframes: the time range rule should pick its range again."""
        targets, errors, measured = self._measure(shapes())
        by_id = {t.shape: t for t in targets}
        checks = [
            SelfCheck(shape=e.name, ratio="", timeframe="", found=False, overlap=0, similarity=None, message=e.message)
            for e in errors
        ]
        for shape_id, e, timeframe, bars, start, end in measured:
            target = by_id[shape_id]
            start = max(start, WARM_UP)
            s = span(bars, target.rules, e.historical)
            overlap = 0.0 if s is None else max(0, min(s.end, end) - max(s.start, start) + 1) / (end - start + 1)
            ok = overlap >= SELF_OVERLAP
            kind = "history" if e.historical else "whole chart"
            message = (
                f"Not found: no {kind} range on this chart" if s is None
                else f"The {kind} range picked covers only {overlap:.0%} of its bars" if not ok
                else f"Found itself, {overlap:.0%} of its bars"
            )  # fmt: skip
            checks.append(
                SelfCheck(
                    shape=target.name, ratio=e.ratio, timeframe=timeframe, found=ok, overlap=round(overlap, 2),
                    similarity=100.0 if ok else None, message=message,
                )
            )  # fmt: skip
        return checks

    def _measure(self, library: list[ShapeDefinition]):
        """Each example at its denoised timeframe, and its granular one if it has one."""
        targets, errors, measured = [], [], []
        for s in library:
            examples = []
            for e in s.examples:
                for timeframe, kind in ((e.timeframe, "denoised"), (e.granular, "granular")):
                    if not timeframe:
                        continue
                    try:
                        unit = 86_400 if source(timeframe) == "1d" else 1
                        got = {t: self.symbols.get_candles(t, source(timeframe)) for t in parse(e.ratio).tickers()}
                        prices = _daily_prices(got) if unit > 1 else _timed_prices(got)
                        bars = cut(ratio_bars(prices, e.ratio, unit), timeframe)
                        days = bars.index.to_numpy()
                        start, end = _bar_at(days, e.start), _bar_at(days, e.end)
                        if end - max(start, WARM_UP) < 10:
                            raise ValueError("too few bars between its dates, after MACD's warm-up")
                        cuts = {p: [_bar_at(days, d) for d in e.splits.get(p, ())] for p in PANELS}
                        if any(not start < c < end for p in PANELS for c in cuts[p]) or any(
                            len(cuts[p]) != max(len(s.children[p]) - 1, 0) for p in PANELS
                        ):
                            raise ValueError(f"its splits do not fit between {e.start} and {e.end}")
                        examples.append(reference(bars, start, end, cuts, timeframe, kind))
                        measured.append((s.id, e, timeframe, bars, start, end))
                    except Exception as err:  # one bad example leaves the others
                        errors.append(RecognitionError(name=f"{s.name}: {e.ratio} {timeframe}", message=str(err)))
            if examples:
                targets.append(Target(s.id, s.name, s.macd_below_zero, s.children, tuple(examples), s.rules))
        return targets, errors, measured

    def _prices(self, ticker: str, kind: str) -> tuple[CandleSeries | None, str | None]:
        if kind == "1d":
            return ShapeScanService(self.symbols)._prices(ticker)
        try:
            return self.symbols.get_candles(ticker, kind), None
        except (InvalidTickerError, NoMarketDataError):
            return None, f"No {kind.upper()} market data, so its ratios were left out on those timeframes"

    def run(
        self,
        numerators: list[str],
        denominators: list[str],
        timeframes: list[str],
        shape_ids: list[str],
        min_similarity: float = 0,
        historical: bool = False,
    ) -> Iterator[RecognitionProgress]:
        numerators, denominators = clean(numerators), clean(denominators)
        tickers = list(dict.fromkeys([*numerators, *denominators]))
        timeframes = [t for t in TIMEFRAMES if t in timeframes]
        # Daily prices always: they say where a ratio really begins, which hourly ones may not reach.
        kinds = list(dict.fromkeys(["1d", *(source(t) for t in timeframes)]))
        count = len(_ratios(numerators, denominators, historical))
        total = len(tickers) * len(kinds) + 1 + count
        done = 0
        yield RecognitionProgress(done=done, total=total)

        targets, errors = self.targets([s for s in shapes() if s.id in shape_ids])
        done += 1
        yield RecognitionProgress(done=done, total=total, errors=errors)
        if not targets:
            yield RecognitionProgress(
                done=total, total=total, errors=[RecognitionError(name="Shapes", message="No shape has an example to match")]
            )
            return

        series: dict[str, dict[str, CandleSeries]] = {k: {} for k in kinds}
        for kind in kinds:
            for ticker in tickers:
                found, error = self._prices(ticker, kind)
                if found:
                    series[kind][ticker] = found
                done += 1
                label = ticker if kind == "1d" else f"{ticker} {kind.upper()}"
                yield RecognitionProgress(
                    done=done, total=total, errors=[RecognitionError(name=label, message=error)] if error else []
                )

        # A ticker without daily prices is left out of every ratio; one without hourly ones only on those timeframes.
        # A numerator is never made of fewer tickers than asked for: without one of them there are no ratios.
        usable = {t for t in tickers if any(t in series[k] for k in kinds)}
        bottoms = [t for t in denominators if t in usable]
        if historical:  # each numerator stands on its own
            names = _ratios([t for t in numerators if t in usable], bottoms, True)
        else:
            names = _ratios(numerators, bottoms, False) if usable.issuperset(numerators) else []
        total = len(tickers) * len(kinds) + 1 + len(names)
        yield RecognitionProgress(done=done, total=total)
        if not names:
            return
        prices = {k: (_daily_prices if k == "1d" else _timed_prices)(s) for k, s in series.items() if len(s) >= 2}

        below = 0
        batches = [names[i : i + BATCH] for i in range(0, len(names), BATCH)]
        pool = ProcessPoolExecutor(
            min(self.workers, len(batches)),
            mp_context=get_context("spawn"),
            initializer=start_worker,
            initargs=(prices, targets, timeframes, historical),
        )
        try:
            for batch, results in zip(batches, pool.map(search_batch, batches)):
                done += len(batch)
                found = [f for r in results for f in r.found]
                rows = [RecognitionRow.model_validate(f, from_attributes=True) for f in found if f.similarity >= min_similarity]
                below += len(found) - len(rows)
                yield RecognitionProgress(
                    done=done,
                    total=total,
                    below_count=below,
                    rows=rows,
                    errors=[
                        RecognitionError(name=r.ratio, message="Its tickers have no bars in common")
                        for r in results
                        if r.no_data
                    ],
                )
        finally:
            # Also reached when the page stops listening part way.
            pool.shutdown(wait=False, cancel_futures=True)
