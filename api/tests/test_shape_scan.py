import json
import unittest
from datetime import UTC, datetime
from pathlib import Path

from unittest.mock import patch

import numpy as np
import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (registers the tables)
from app.database import StateBase
from app.indicators.base import ema
from app.repositories.shape_run_repository import ShapeRunRepository
from app.schemas.symbol import Candle, CandleSeries
from app.services.shape_scan_service import ShapeScanService, clean, ratio_count
from app.services.symbol_service import NoMarketDataError
from app.patterns.ratios import ratios
from app.shapes import finder
from app.shapes.bars import SHAPE_TIMEFRAMES, chart, timeframe_bars
from app.shapes.examples import FORMULAS
from app.shapes.likeness import STEPS, Box, box, path_gap, references, same_boxes, same_children, same_detail, same_shape
from app.shapes.rating import rate, word

DAY = 86400


def closes(*legs: tuple[float, int]) -> np.ndarray:
    """A price that moves by each (total log change, bars) in turn, with a small wave on it."""
    steps = np.concatenate([np.full(n, change / n) for change, n in legs])
    return 100 * np.exp(np.cumsum(steps) + 0.004 * np.sin(np.arange(len(steps))))


def frame(close: np.ndarray) -> pd.DataFrame:
    opened = np.concatenate([close[:1], close[:-1]])
    high, low = np.maximum(opened, close) * 1.005, np.minimum(opened, close) * 0.995
    return pd.DataFrame({"open": opened, "high": high, "low": low, "close": close}, index=np.arange(len(close)) * DAY)


# flat, a climb, two drops with a rise between them, and the start of a turn up
REVERSAL = closes((0, 80), (0.5, 50), (-0.5, 30), (0.2, 15), (-0.6, 40), (0.14, 16))


class FakeSymbols:
    """UP is flat, so that DIP/UP is the reversal. OLD was downloaded long ago, and GONE has no data."""

    def __init__(self):
        self.calls: list[tuple[str, bool]] = []

    def get_candles(self, ticker, interval, force=False):
        self.calls.append((ticker, force))
        if ticker == "GONE":
            raise NoMarketDataError(ticker)
        bars = frame(REVERSAL if ticker == "DIP" else np.full(len(REVERSAL), 10.0))
        at = datetime.fromtimestamp(0, UTC) if ticker == "OLD" and not force else datetime.now(UTC)
        candles = [
            Candle(time=int(t), open=r.open, high=r.high, low=r.low, close=r.close, adj_close=r.close, volume=1)
            for t, r in zip(bars.index, bars.itertuples())
        ]
        return CandleSeries(ticker=ticker, interval="1d", source="cache", fetched_at=at, candles=candles)


class FinderTest(unittest.TestCase):
    def setUp(self):
        self.chart = chart(frame(REVERSAL))

    def test_finds_the_reversal_and_its_pieces(self):
        found = finder.current(self.chart)
        self.assertIsNotNone(found)
        self.assertAlmostEqual(found.match.top, 129, delta=3)
        self.assertAlmostEqual(found.match.low, 214, delta=3)
        boxes = finder.pieces(self.chart, found.match)
        price = [p for p in boxes if p.panel == "price"]
        self.assertEqual([p.name for p in price], ["1", "first big mountain", "rise", "second drop"])
        self.assertEqual(price[1].start, price[0].start)
        self.assertAlmostEqual(price[1].end, 159, delta=3)
        self.assertAlmostEqual(price[2].end, 174, delta=3)
        for panel in ("macd", "adx"):
            whole, *parts = [p for p in boxes if p.panel == panel]
            self.assertEqual((parts[0].start, parts[-1].end), (whole.start, whole.end))
            self.assertTrue(all(a.end == b.start for a, b in zip(parts, parts[1:])))

    def test_the_climb_is_only_the_last_rise_into_the_top(self):
        twice = np.concatenate([closes((0, 40), (0.5, 40), (-0.4, 20)), REVERSAL[80:] / REVERSAL[80] * 100 * np.exp(0.1)])
        c = chart(frame(twice))
        m = finder.current(c).match
        self.assertAlmostEqual(m.top, 149, delta=3)
        self.assertAlmostEqual(finder.climb_start(c.lines[0], m), 100, delta=3)

    def test_never_looks_at_later_bars(self):
        last = len(REVERSAL) - 1
        longer = chart(frame(np.concatenate([REVERSAL, REVERSAL[-1] * np.linspace(1, 0.5, 30)])))
        self.assertEqual(finder.current(longer, last).match, finder.current(self.chart).match)

    def test_a_new_low_ends_the_pattern(self):
        fallen = chart(frame(np.concatenate([REVERSAL, REVERSAL[-1] * np.linspace(0.97, 0.5, 8)])))
        found = finder.current(fallen)
        self.assertTrue(found is None or found.status == "forming")

    def test_a_steady_climb_is_not_a_reversal(self):
        self.assertIsNone(finder.current(chart(frame(closes((1.0, 200))))))


class LinesTest(unittest.TestCase):
    def test_average_is_the_recursive_one(self):
        v = np.random.default_rng(0).normal(size=60)
        v[:3] = np.nan
        out = ema(pd.Series(v), 5).to_numpy()
        expected = v[3:8].mean()
        self.assertTrue(np.isnan(out[:7]).all())
        for i in range(8, 60):
            expected = v[i] / 3 + expected * 2 / 3
            self.assertAlmostEqual(out[i], expected)

    def test_merges_days_and_fortnights(self):
        bars = frame(np.arange(1.0, 101.0))
        self.assertEqual([len(timeframe_bars(bars, t)) for t in SHAPE_TIMEFRAMES], [100, 50, 34, 15, 8])
        three = timeframe_bars(bars, "3d")
        self.assertEqual((three["close"].iloc[0], three.index[1]), (3, 3 * DAY))


class LikenessTest(unittest.TestCase):
    def test_a_screenshot_is_most_like_itself(self):
        known = references()
        self.assertEqual(len(known.items), 22)
        for item in known.items:
            i = known.items.index(item)
            found, overall, _ = known.closest(known.boxes[i])
            self.assertEqual((found, round(overall)), (i, 100))

    def test_only_the_shape_from_the_top_on_counts(self):
        c = chart(frame(REVERSAL))
        m = finder.current(c).match
        close, macd, signal, adx, green, red = c.lines
        other = [np.concatenate([close[:20], close]) ** 2, *(np.concatenate([v[:20], v]) * 0.5 for v in (macd, signal, adx, green, red))]
        a, b = box(c.lines, m.top, m.cross), box(other, m.top + 20, m.cross + 20)
        for panel in ("price", "macd", "adx"):
            np.testing.assert_allclose(getattr(a, panel), getattr(b, panel), atol=1e-9)

    def test_sandisk_over_rocket_lab_is_the_closest_to_its_twin(self):
        """TTD/GTLB on 3D, which the user matched with it by eye: alike from the top on, after a far longer climb."""
        known = references()
        item = next(r for r in known.items if r["image"] == "sndk_to_rklb_4h.png")
        twin = json.loads((Path(__file__).parent / "ttd_gtlb_3d.json").read_text())
        c = finder.Chart([np.array(v) for v in twin], 0)
        low, end = int(c.lines[0].argmin()), len(twin[0]) - 1
        mine = box(c.lines, 0, end, finder.pieces(c, finder.Match(0, low, end, end, 0, 0, 0, 0, {})))
        # The child boxes, which must be in proportion and of the same shapes, lower every score, so only the order is
        # held to.
        found, _, _ = known.closest(mine)
        self.assertEqual(known.items[found], item)

    def test_flat_top_is_one_mountain(self):
        def top_of(dip):
            """A climb, a top that goes on for 60 bars with a dip in it, and a long fall."""
            flat = 100 * np.exp(-dip * np.abs(np.sin(np.linspace(0, np.pi, 61))))
            price = np.concatenate([np.linspace(50, 100, 60), flat, 99 * np.exp(-np.linspace(0, 2, 100)), np.linspace(14, 18, 12)])
            c = finder.Chart([price, *[np.zeros(len(price))] * 5], 0)
            low = int(price.argmin())
            with patch.object(finder, "measure", lambda *a: finder.Match(a[6] - a[7].lookback, low, a[6], a[6], 0, 0, 0, 0, {})), \
                 patch.object(finder, "is_match", lambda *a: True):
                return finder.last_peak(c, finder.Match(60, low, len(price) - 1, len(price) - 1, 0, 0, 0, 0, {})).top

        self.assertGreater(top_of(0.05), 115)
        self.assertLess(top_of(0.8), 70)

    def test_child_boxes_must_be_laid_out_alike(self):
        """Each child box is a rectangle in its yellow box; sizes, order and where they sit must agree on both charts.

        The user's TTD/AMZN 3D against TSLA/NVDA 6H: a short first drop against a wide mountain, and an M2 up high
        against one down low, are no likeness whatever the lines do.
        """

        def kids(*rects):
            return Box(np.zeros(1), np.zeros(1), np.zeros((2, 1)), traits={"macd boxes": [v for r in rects for v in r]})

        m1_high_m2_low = kids((0, 0.3, 0, 0.5), (0.3, 1, 0.5, 1))
        self.assertAlmostEqual(same_children(m1_high_m2_low, kids((0, 0.3, 0, 0.5), (0.3, 1, 0.5, 1)))["macd"][0], 1)
        self.assertGreater(same_children(m1_high_m2_low, kids((0, 0.33, 0, 0.45), (0.33, 1, 0.55, 1)))["macd"][0], 0.6)
        # The same two sizes, the other way up: M1 low and M2 high.
        self.assertLess(same_children(m1_high_m2_low, kids((0, 0.3, 0.5, 1), (0.3, 1, 0, 0.5)))["macd"][0], 0.1)
        # Red twice blue on one, half on the other.
        self.assertLess(same_children(m1_high_m2_low, kids((0, 0.7, 0, 0.5), (0.7, 1, 0.5, 1)))["macd"][0], 0.1)
        # Two neighbors that together fill what one box does on the other chart, at a cost.
        joined = same_children(kids((0, 0.5, 0, 1), (0.5, 1, 0.2, 0.9)), kids((0, 1, 0, 1)))["macd"][0]
        self.assertGreater(joined, 0.4)
        self.assertLessEqual(joined, 0.5)

    def test_lines_inside_children_must_run_alike(self):
        """The user's M1 cliffs: one from the top left down to the middle, the other already falling and hugging the
        floor. The same name, and nothing alike. A cliff that only drops a little later is still the same cliff."""
        down = np.linspace(0, 1, STEPS)  # 0 is the yellow box's top, 1 its bottom
        self.assertGreater(path_gap(np.linspace(0, 0.5, STEPS), np.linspace(0.25, 1, STEPS)), 0.15)
        self.assertGreater(path_gap(down, np.linspace(0, 0.5, STEPS)), 0.15)  # stops halfway, against to the floor
        self.assertLess(path_gap(down, np.linspace(0.02, 0.97, STEPS)), 0.05)
        late = np.concatenate([np.zeros(3), np.linspace(0, 1, STEPS - 3)])
        self.assertLess(path_gap(down, late), 0.05)
        # A rising hill and a falling hill are told apart by name too.
        self.assertEqual(same_shape("macd", "UD+", "UD-"), 0.5)

    def test_child_boxes_must_be_the_same_shape(self):
        """The user's examples: an M2 ramp is no M2 twin hills, and A2 pulses are no A2 double valley."""
        self.assertEqual(same_shape("macd", "U", "UDUD"), 0)
        self.assertEqual(same_shape("adx", "UDUDUD", "DUDU"), 0)
        self.assertEqual(same_shape("macd", "UD", "UD"), 1)
        self.assertEqual(same_shape("adx", "UDUDUD", "DUDUDUD"), 1)  # pulses are pulses
        self.assertEqual(same_shape("macd", "UD", "UDU"), 0.5)  # a hill and a hill + hook
        self.assertEqual(same_shape("adx", "", "D"), 0.5)  # a flat and a fade that only just made it

    def test_more_detail_is_less_alike(self):
        self.assertEqual(same_detail(100, 110), 1)
        self.assertLess(same_detail(100, 300), same_detail(100, 200))

    def test_price_boxes_count_by_shape(self):
        self.assertEqual(same_boxes(("UD", "UDU", "D"), ("UD", "UDU", "D")), 1)
        self.assertEqual(same_boxes(("UD", "UDU", "D"), ("UD", "D")), 2 / 3)
        self.assertAlmostEqual(same_boxes(("UD", "UDU", "D"), ("UD", "U", "D")), (1 + 1 / 3 + 1) / 3)

    def test_rating(self):
        self.assertEqual(rate(100, 100, 3, "confirmed"), 100)
        self.assertEqual(rate(100, 100, 3, "forming"), 90)
        self.assertEqual([word(v) for v in (84.6, 84.4, 55, 0)], ["Strong", "Good", "Fair", "Weak"])


class ShapeScanTest(unittest.TestCase):
    def setUp(self):
        self.symbols = FakeSymbols()
        self.service = ShapeScanService(self.symbols, workers=2)

    def test_one_over_one_or_two(self):
        found = list(ratios(list("ABCDE"), 2))
        self.assertEqual(len(found), ratio_count(5))
        self.assertNotIn("0.33", " ".join(found))
        self.assertIn("A/(B^0.5*C^0.5)", found)
        self.assertEqual([ratio_count(n) for n in (0, 1, 2)], [0, 0, 2])

    def test_tickers_are_tidied(self):
        self.assertEqual(clean([" btc", "BTC-USD", "ttd", ""]), ["BTC-USD", "TTD"])

    def test_run_chart_and_errors(self):
        steps = list(self.service.run(["DIP", "UP", "OLD", "GONE", "A/B"]))
        self.assertEqual(steps[-1].done, steps[-1].total)
        self.assertEqual({e.name for s in steps for e in s.errors}, {"GONE", "A/B"})
        self.assertIn(("OLD", True), self.symbols.calls)
        self.assertNotIn(("UP", True), self.symbols.calls)
        rows = {(r.ratio, r.timeframe): r for s in steps for r in s.rows}
        row = rows["DIP/UP", "1d"]

        both = self.compare(row, "1d")
        drawn = both.left
        yellow = {b.panel: b for b in drawn.boxes if b.name == "1"}
        self.assertEqual({p: b.end for p, b in yellow.items()}, dict.fromkeys(("price", "macd", "adx"), row.end))
        self.assertEqual(
            (yellow["price"].shape, yellow["macd"].shape, yellow["adx"].shape),
            (row.price_shape, row.macd_shape, row.adx_shape),
        )
        self.assertEqual((yellow["price"].start, yellow["macd"].start), (row.start, row.top))
        self.assertTrue(drawn.legs)
        # The window shows the numbers of the grid until a timeframe is changed.
        self.assertEqual((both.rating, both.word, both.status, drawn.score), (row.rating, row.word, row.status, row.score))
        self.assertAlmostEqual(both.likeness, row.likeness, delta=0.2)
        self.assertEqual([p.why for p in both.panels], [row.price_why, row.macd_why, row.adx_why])

        other = self.compare(row, "2d")
        self.assertEqual((other.left.timeframe, other.right.labeled), ("2D", True))
        whole = next(b for b in other.left.boxes if b.name == "1")
        self.assertAlmostEqual(whole.end, row.end, delta=4 * DAY)
        self.assertIsNotNone(other.likeness)
        short = self.compare(row, "4wk")
        self.assertEqual((short.left.candles, short.likeness), ([], None))
        self.assertIn("needs 60", short.left.note)

    def compare(self, row, left, right=None):
        return self.service.compare(row.ratio, row.timeframe, row.top, row.end, row.like_image, left, right)

    def test_screenshots_on_other_timeframes(self):
        self.assertEqual(set(FORMULAS), {r["image"] for r in references().items})
        row = next(r for s in self.service.run(["DIP", "UP"]) for r in s.rows if r.timeframe == "1d")
        both = self.compare(row, "1d", "3d")
        self.assertFalse(both.right.labeled)
        self.assertEqual(both.right.timeframe, "3D")

    def test_every_screenshot_can_be_drawn(self):
        row = next(r for s in self.service.run(["DIP", "UP"]) for r in s.rows if r.timeframe == "1d")
        for item in references().items:
            drawn = self.service.compare(row.ratio, "1d", row.top, row.end, item["image"], "1d", None).right
            times = [c.time for c in drawn.candles]
            self.assertEqual(times, sorted(set(times)))
            self.assertEqual([b.panel for b in drawn.boxes if b.name == "1"], ["price", "macd", "adx"])
            self.assertGreaterEqual(len(drawn.boxes), 6)
            self.assertTrue(all(np.isfinite([b.low, b.high]).all() for b in drawn.boxes), item["image"])
            self.assertTrue(all(b.start < b.end for b in drawn.boxes), item["image"])

    def test_low_ratings_are_counted_not_sent(self):
        everything = sum(len(s.rows) for s in self.service.run(["DIP", "UP"]))
        last = list(self.service.run(["DIP", "UP"], min_rating=100))[-1]
        self.assertEqual(last.low_count + len(last.rows), everything)

    def test_saved_runs(self):
        engine = create_engine("sqlite://", poolclass=StaticPool)
        StateBase.metadata.create_all(engine)
        db = sessionmaker(bind=engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(db.close)
        runs = ShapeRunRepository(db)
        rows = [{"ratio": "A/B", "rating": 80.0}, {"ratio": "B/A", "rating": 90.0}]
        kept = runs.save("", ["A", "B"], 10, rows)
        self.assertEqual((kept.found, kept.best, kept.tickers, runs.rows(kept)), (2, 90, ["A", "B"], rows))
        runs.remove(kept.id)
        self.assertEqual(runs.all(), [])


if __name__ == "__main__":
    unittest.main()
