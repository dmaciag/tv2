import unittest
from datetime import UTC, datetime

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (registers the tables)
from app.arithmetic.expression import parse
from app.database import StateBase
from app.models.shoe_ticker import INITIAL_TICKERS, ShoeTicker
from app.patterns.ratios import DEFAULT_TIMEFRAMES, TIMEFRAMES, merge_timeframe, merge_weeks, ratio_bars, ratios
from app.repositories.pattern_repository import PatternRepository
from app.repositories.saved_shoe_repository import SavedShoeRepository
from app.repositories.shoe_ticker_repository import ShoeTickerRepository
from app.schemas.symbol import Candle, CandleSeries
from app.schemas.shoe_scan import SavedShoeRow
from app.services.pattern_service import PatternService
from app.services.shoe_scan_service import NoShoes, ShoeScanService, _daily_prices
from app.services.symbol_service import NoMarketDataError


def series(ticker: str, seed: int, bars: int = 400, at: int = 0) -> CandleSeries:
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.02, bars)))
    candles = [
        Candle(time=i * 86400, open=c, high=c * 1.01, low=c * 0.99, close=c, adj_close=c, volume=1)
        for i, c in enumerate(close)
    ]
    fetched = datetime.fromtimestamp(at, UTC)
    return CandleSeries(ticker=ticker, interval="1d", source="cache", fetched_at=fetched, candles=candles)


class FakeSymbols:
    """Counts how often each ticker is asked for. GONE has no data."""

    def __init__(self):
        self.calls: list[tuple[str, bool]] = []
        self.fetched_at = 0

    def get_candles(self, ticker, interval, force=False):
        self.calls.append((ticker, force))
        if ticker == "GONE":
            raise NoMarketDataError(ticker)
        return series(ticker, seed=sum(map(ord, ticker)), at=self.fetched_at)


class RatiosTest(unittest.TestCase):
    def test_one_ticker_over_baskets_of_one_to_three(self):
        found = list(ratios(["TTD", "APP", "RKLB", "TEAM", "PLTR"]))
        self.assertEqual(len(found), len(set(found)))
        self.assertEqual(len(found), 5 * (4 + 6 + 4))
        for wanted in (
            "TTD/APP",
            "APP/TTD",
            "TTD/(APP^0.5*RKLB^0.5)",
            "TTD/(APP^0.33*RKLB^0.33*PLTR^0.33)",
        ):
            self.assertIn(wanted, found)
        for ratio in found:
            above, below = ratio.split("/")
            self.assertNotIn("*", above)
            self.assertFalse(parse(above).tickers() & parse(below).tickers())

    def test_merges_days_into_calendar_weeks(self):
        # Day 0 is a Thursday, so weeks begin on days -3, 4 and 11. Day 4, a Monday, is missing.
        price = np.arange(10.0, 16.0)
        days = np.array([0, 1, 5, 6, 11, 12])
        bars = pd.DataFrame(
            {"open": price, "high": price + 2, "low": price - 2, "close": price + 1}, index=days * 86400
        )
        merged = merge_weeks(bars)
        self.assertEqual(list(merged.index // 86400), [-3, 4, 11])
        self.assertEqual(list(merged.iloc[1]), [12, 15, 10, 14])

    def test_a_basket_is_calculated_on_shared_days_only(self):
        a, b, c = series("A", 1, 50), series("B", 2, 40), series("C", 3, 45)
        bars = ratio_bars(_daily_prices({"A": a, "B": b, "C": c}), "A/(B^0.5*C^0.5)")
        self.assertEqual(len(bars), 40)
        expected = a.candles[7].close / (b.candles[7].close ** 0.5 * c.candles[7].close ** 0.5)
        self.assertAlmostEqual(bars["close"].iloc[7], expected)


class ShoeScanTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool)
        StateBase.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(self.db.close)
        self.symbols = FakeSymbols()
        self.no_shoes = NoShoes()
        self.service = ShoeScanService(
            ShoeTickerRepository(self.db), self.symbols, PatternService(PatternRepository(self.db)), self.no_shoes, 2
        )

    def use(self, *tickers: str):
        self.db.execute(delete(ShoeTicker))
        self.db.add_all(ShoeTicker(ticker=t, position=i) for i, t in enumerate(tickers))
        self.db.commit()

    def test_starts_with_the_initial_tickers(self):
        self.assertEqual(self.service.tickers(), INITIAL_TICKERS)

    def test_rows_are_shoes_and_the_rest_are_remembered(self):
        self.use("AAA", "BBB", "CCC")
        steps = list(self.service.run())
        # 3 tickers make 6 ratios of one over one, and 3 of one over two.
        everything = 9 * len(DEFAULT_TIMEFRAMES) * 2  # both directions
        self.assertEqual((steps[0].done, steps[-1].done, steps[-1].total), (0, 3 + everything, 3 + everything))
        self.assertEqual([s.done for s in steps], sorted(s.done for s in steps))
        rows = [r for s in steps for r in s.rows]
        without = self.no_shoes.no_shoe_map_timeframe
        self.assertEqual(len(rows) + len(without), everything)
        self.assertEqual(steps[-1].no_shoe_count, len(without))
        self.assertTrue(all(r.has_shoe for r in rows))
        self.assertFalse({f"{r.ratio}|{r.timeframe}|{r.direction}" for r in rows} & without)

        again = list(self.service.run())
        self.assertEqual([r for s in again for r in s.rows], rows)
        self.assertEqual(again[-1].done, again[-1].total)

    def test_other_timeframes_merge_daily_bars(self):
        days = np.arange(20_000, 20_030)  # 30 consecutive days from a Monday-aligned start or not
        daily = pd.DataFrame(
            {"open": np.arange(30.0), "high": np.arange(30.0) + 1, "low": np.arange(30.0) - 1, "close": np.arange(30.0) + 0.5},
            index=days * 86_400,
        )
        two = merge_timeframe(daily, "2d")
        self.assertEqual(len(two), 15)
        self.assertEqual((two["open"].iloc[0], two["close"].iloc[0], two["high"].iloc[0]), (0.0, 1.5, 2.0))
        self.assertEqual(len(merge_timeframe(daily, "3d")), 10)
        weekly = merge_timeframe(daily, "1wk")
        self.assertTrue(len(merge_timeframe(daily, "3wk")) <= len(merge_timeframe(daily, "2wk")) < len(weekly))
        self.assertTrue(len(merge_timeframe(daily, "3wk")) < len(weekly))

    def test_one_direction_halves_the_work(self):
        self.use("AAA", "BBB", "CCC")
        steps = list(self.service.run(directions=["forward"]))
        self.assertEqual(steps[-1].total, 3 + 9 * len(DEFAULT_TIMEFRAMES))
        self.assertTrue(all(row.direction == "forward" for step in steps for row in step.rows))

    def test_saved_results_are_kept_once_each_until_removed(self):
        saved = SavedShoeRepository(self.db)
        row = {
            "ratio": "A/B", "timeframe": "1d", "shoe_count": 1, "latest_start": 1, "latest_end": 2,
            "latest_status": "completed", "latest_score": 80,
        }  # fmt: skip
        saved.save([row, row | {"timeframe": "1wk"}])
        saved.save([row | {"latest_score": 90}])
        rows = [SavedShoeRow.model_validate(s) for s in saved.all()]
        self.assertEqual({r.timeframe: r.latest_score for r in rows}, {"1d": 90, "1wk": 80})
        saved.remove([r.id for r in rows if r.timeframe == "1d"])
        self.assertEqual([s.timeframe for s in saved.all()], ["1wk"])

    def test_each_ticker_is_read_once(self):
        self.use("AAA", "BBB", "CCC", "GONE")
        steps = list(self.service.run())
        self.assertEqual(self.symbols.calls, [(t, False) for t in ("AAA", "BBB", "CCC", "GONE")])
        self.assertEqual([e.name for s in steps for e in s.errors], ["GONE"])
        self.assertEqual(steps[-1].done, steps[-1].total)

    def test_new_prices_or_settings_forget_the_ratios_without_shoes(self):
        remembered = self.no_shoes.no_shoe_map_timeframe
        self.no_shoes.start("settings", {"A": 1})
        remembered.add("A/B|1d")
        self.no_shoes.start("settings", {"A": 1, "B": 1})
        self.assertEqual(len(remembered), 1)
        self.no_shoes.start("settings", {"A": 1, "B": 2})
        self.assertEqual(len(remembered), 0)
        remembered.add("A/B|1d")
        self.no_shoes.start("other settings", {"A": 1, "B": 2})
        self.assertEqual(len(remembered), 0)


if __name__ == "__main__":
    unittest.main()
