"""Run from api/ with: python -m unittest"""

import unittest

import numpy as np
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (registers the tables)
from app.database import StateBase
from app.patterns import PatternConfig, ShoeDetector, dtw
from app.repositories.pattern_repository import PatternRepository
from app.schemas.pattern import PatternExampleCreate, PatternExampleRead, PatternScanRequest
from app.schemas.symbol import Candle
from app.services.pattern_service import ExampleNotFoundError, PatternService

BARS = 80


def shoe(bars: int = BARS) -> np.ndarray:
    """The reference pattern as ADX, +DI, -DI, with quiet bars before it."""
    lines = dtw.resample(dtw.reference_lines(), bars).T * 60 + 14
    return np.concatenate([np.repeat(lines[:, :1], 10, axis=1), lines], axis=1)


def with_adx(lines: np.ndarray, adx: np.ndarray) -> np.ndarray:
    return np.stack([adx, lines[1], lines[2]])


def over_red(adx: np.ndarray) -> np.ndarray:
    """This ADX with -DI 10 points below it and +DI far below both."""
    return np.stack([adx, np.full(len(adx), 8.0), np.maximum(adx - 10, 12)])


def drawn(*points: tuple[float, float], smooth: int = 5) -> np.ndarray:
    """A line through (bar, height) points, from 14 to a top at 44 for an ADX of 74, with its corners rounded over `smooth` bars."""
    at, values = zip(*points)
    line = 14 + 2 * (np.interp(np.arange(BARS + 10), at, values) - 14)
    return np.convolve(np.pad(line, smooth // 2, mode="edge"), np.ones(smooth) / smooth, mode="valid")


class DetectorTest(unittest.TestCase):
    def scan(self, lines, config=None):
        return ShoeDetector(config).scan(*lines)

    def test_finds_the_reference_at_different_widths(self):
        for bars in (40, 80, 110):
            with self.subTest(bars=bars):
                found = self.scan(shoe(bars))
                self.assertEqual([d.status for d in found], ["completed"])

    def test_rejects_a_mountain(self):
        t = np.linspace(0, 1, BARS + 10)
        for width in (0.08, 0.15, 0.25):
            adx = 14 + 60 * np.exp(-(((t - 0.45) / width) ** 2))
            self.assertEqual(self.scan(with_adx(shoe(), adx)), [])

    def test_the_plateau_is_about_twice_the_top(self):
        (found,) = self.scan(shoe())
        self.assertAlmostEqual(found.features["plateau_to_top"], 2, delta=0.5)
        events = [found.start, found.top_start, found.peak, found.top_end, found.plateau_start, found.plateau_end, found.end]
        self.assertEqual(events, sorted(events))

    def test_the_top_is_above_65_and_the_plateau_averages_above_45(self):
        def at(top, plateau):
            points = (0, 14), (10, 14), (20, top - 2), (25, top), (30, top - 2), (38, plateau), (65, plateau), (80, 18), (89, 15)
            flat, height = zip(*points)
            adx = np.convolve(np.pad(np.interp(np.arange(90), flat, height), 2, mode="edge"), np.ones(5) / 5, "valid")
            return len(self.scan(over_red(adx)))

        self.assertEqual([at(76, 58), at(62, 58), at(76, 48), at(76, 41)], [1, 0, 1, 0])

    def test_plateau_bars_may_dip_below_45(self):
        points = (0, 14), (10, 14), (20, 74), (25, 76), (30, 74), (38, 43), (50, 46), (65, 49), (80, 18), (89, 15)
        adx = np.convolve(np.pad(np.interp(np.arange(90), *zip(*points)), 2, mode="edge"), np.ones(5) / 5, "valid")
        (found,) = self.scan(over_red(adx))
        self.assertLess(adx[found.plateau_start : found.plateau_end + 1].min(), 45)
        self.assertGreater(found.features["plateau_adx"], 45)

    def test_rejects_a_slow_climb(self):
        self.assertEqual(self.scan(with_adx(shoe(), drawn((0, 14), (45, 44), (55, 44), (62, 36), (82, 36), (90, 18)))), [])

    def test_rejects_a_spike(self):
        spike = with_adx(shoe(), drawn((0, 14), (10, 14), (25, 44), (33, 34), (60, 34), (75, 34), (90, 18), smooth=1))
        self.assertEqual(self.scan(spike), [])

    def test_rejects_a_wide_top_that_comes_to_a_point(self):
        adx = drawn((0, 14), (10, 14), (22, 44), (25, 41), (40, 33), (60, 32), (76, 16), (89, 14), smooth=1)
        self.assertEqual(self.scan(over_red(adx)), [])
        config = PatternConfig()
        config.minimums.top = config.minimums.overall = 0  # so it is the point that rules it out
        self.assertEqual(len(self.scan(over_red(adx), config)), 1)

    def test_white_must_be_above_red_but_not_far_above(self):
        adx, plus_di, _ = shoe()

        def found(gap):
            return len(self.scan(np.stack([adx, np.minimum(plus_di, 15), np.maximum(adx - gap, 10)])))

        self.assertEqual([found(gap) for gap in (-5, 1, 10, 23)], [0, 0, 1, 0])

    def test_staying_up_for_long_makes_up_for_red_close_below(self):
        def hold(bars):
            lines = shoe(bars)
            lines[2] = lines[0] - 5
            config = PatternConfig()
            config.minimums.hold = 0
            (found,) = self.scan(lines, config)
            return found.scores["hold"]

        self.assertLess(hold(50), 58)
        self.assertGreater(hold(100), 58)

    def test_rejects_a_plateau_that_is_part_of_one_long_slide(self):
        def found(end_of_plateau):
            adx = drawn((0, 14), (10, 14), (20, 43), (25, 44), (30, 43), (38, 37), (62, end_of_plateau), (82, 18), (89, 14))
            return len(self.scan(with_adx(shoe(), adx)))

        self.assertEqual([found(35), found(30)], [1, 0])

    def test_rejects_a_top_without_a_plateau(self):
        self.assertEqual(self.scan(with_adx(shoe(), drawn((0, 14), (10, 14), (20, 44), (35, 44), (50, 18), (90, 14)))), [])

    def test_minus_di_may_be_jagged(self):
        lines = shoe()
        lines[2] += np.random.default_rng(2).normal(0, 4, lines.shape[1])
        self.assertEqual(len(self.scan(lines)), 1)

    def test_rejects_plus_di_close_to_minus_di(self):
        adx, _, minus_di = shoe()
        self.assertEqual(self.scan(np.stack([adx, minus_di * 0.85, minus_di])), [])

    def test_rejects_noise_on_the_right_shape(self):
        lines = shoe()
        noise = np.random.default_rng(1).normal(0, 5, lines.shape[1])
        self.assertEqual(self.scan(with_adx(lines, lines[0] + noise)), [])

    def test_rejects_swapped_directional_lines(self):
        adx, plus_di, minus_di = shoe()
        self.assertEqual(self.scan(np.stack([adx, minus_di, plus_di])), [])

    def test_several_patterns_in_one_chart(self):
        self.assertEqual(len(self.scan(np.concatenate([shoe(), shoe(), shoe()], axis=1))), 3)

    def test_unfinished_pattern_is_developing(self):
        found = self.scan(shoe()[:, : 10 + int(BARS * 0.75)])
        self.assertEqual([d.status for d in found], ["developing"])
        self.assertIsNone(found[0].late_crossover)

    def test_detection_dates_need_no_later_bars(self):
        lines = np.concatenate([shoe(), shoe()], axis=1)
        for d in self.scan(lines):
            self.assertLessEqual(d.detected_at, d.completed_at)
            cut = self.scan(lines[:, : d.detected_at + 1])
            self.assertTrue(any(c.peak == d.peak for c in cut))
            cut = self.scan(lines[:, : d.completed_at + 1])
            self.assertTrue(any(c.peak == d.peak and c.status == "completed" for c in cut))
            early = self.scan(lines[:, : d.detected_at])
            self.assertFalse(any(c.peak == d.peak for c in early))

    def test_length_alone_does_not_make_a_pattern_rough(self):
        config = PatternConfig()
        config.climb.min_speed, config.climb.good_speed = 0, 0.5  # 240 bars climb too slowly to be sharp
        turning = []
        for bars in (60, 240):
            lines = shoe(bars)
            ripple = 0.5 * np.sin(np.arange(lines.shape[1]) * 0.9)
            (found,) = self.scan(with_adx(lines, lines[0] + ripple), config)
            turning.append(found.features["curvature"])
        self.assertLess(turning[1], turning[0] * 1.5)

    def test_adx_may_rise_again_into_the_plateau(self):
        adx = drawn((0, 14), (10, 14), (20, 43), (30, 43), (38, 32), (45, 40), (65, 40), (80, 18), (89, 15))
        (found,) = self.scan(with_adx(shoe(), adx))
        self.assertIsNotNone(found.secondary)

    def test_a_long_drifting_base_is_not_part_of_the_ascent(self):
        lines = shoe()
        drift = np.repeat(lines[:, :1], 60, axis=1)
        drift[0] = np.concatenate([np.linspace(20, 8, 10), np.linspace(8, 15, 30), np.linspace(15, 14, 20)])
        self.assertEqual(len(self.scan(np.concatenate([drift, lines], axis=1))), 1)

    def test_settings_change_the_result(self):
        config = PatternConfig()
        config.minimums.overall = 99.9
        self.assertEqual(self.scan(shoe(), config), [])


class ServiceTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool)
        StateBase.metadata.create_all(engine)
        db = sessionmaker(bind=engine)()
        self.addCleanup(engine.dispose)
        self.addCleanup(db.close)
        self.service = PatternService(PatternRepository(db))

    def candles(self) -> list[Candle]:
        # Seeded random walk: long enough to hold a few patterns once the settings are loosened.
        close = 100 * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.02, 1500)))
        bars = []
        for i, c in enumerate(close):
            o = close[i - 1] if i else c
            high, low = max(o, c) * 1.005, min(o, c) * 0.995
            bars.append(Candle(time=i * 86400, open=o, high=high, low=low, close=c, adj_close=c, volume=1))
        return bars

    def scan(self):
        return self.service.scan("TEST", "1d", self.candles()).patterns

    def loosen(self):
        config = self.service.get_config()
        for key in type(config.minimums).model_fields:
            setattr(config.minimums, key, 0)
        config.directional.min_rise = 0
        config.directional.max_lag = 9
        config.directional.min_lead = 0
        config.directional.max_separation = 1
        config.plateau.min_length = 0.5
        config.top.min_adx = config.plateau.min_adx = 0
        config.plateau.band = 0.5
        self.service.set_config(config)
        self.assertEqual(self.service.get_config(), config)

    def test_accept_reject_and_forget(self):
        self.loosen()
        first = self.scan()[0]
        for label in ("accepted", "rejected"):
            self.service.add_example(PatternExampleCreate(label=label, pattern=first))
        examples = [PatternExampleRead.model_validate(e) for e in self.service.list_examples()]
        self.assertEqual([e.label for e in examples], ["rejected"])
        self.assertEqual(self.scan()[0].label, "rejected")
        self.service.delete_example(examples[0].id)
        with self.assertRaises(ExampleNotFoundError):
            self.service.delete_example(examples[0].id)

    def test_unknown_stored_settings_are_ignored(self):
        self.service.repository.set_overrides({"minimums": {"overall": 40, "gone": 1}, "gone": {"x": 1}})
        self.assertEqual(self.service.get_config().minimums.overall, 40)

    def test_bad_settings_are_refused(self):
        for bad in ({"minimums": {"overall": 500}}, {"nope": {}}):
            with self.assertRaises(ValidationError):
                PatternConfig.model_validate(bad)

    def test_only_days_and_weeks_of_one_to_three(self):
        for timeframe, allowed in (("1d", True), ("3wk", True), ("4d", False), ("1h", False)):
            with self.subTest(timeframe=timeframe):
                body = {"symbol": "TEST", "timeframe": timeframe, "candles": self.candles()[:1]}
                if allowed:
                    PatternScanRequest.model_validate(body)
                else:
                    with self.assertRaises(ValidationError):
                        PatternScanRequest.model_validate(body)

    def test_too_few_bars_is_an_empty_result(self):
        self.assertEqual(self.service.scan("TEST", "1d", self.candles()[:5]).patterns, [])


if __name__ == "__main__":
    unittest.main()
