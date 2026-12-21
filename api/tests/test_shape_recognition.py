import unittest

import numpy as np
import pandas as pd

from app.shape_recognition.library import Rules
from app.shape_recognition.match import WARM_UP, Target, cut, matches, measure, reference, span


def _bars(close: np.ndarray, start: str = "2020-01-01", freq: str = "D") -> pd.DataFrame:
    index = pd.date_range(start, periods=len(close), freq=freq).as_unit("s").asi8
    return pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99, "close": close}, index=index)


def _shape(n: int) -> np.ndarray:
    """A gentle fall, then a steep one."""
    t = np.linspace(0, 1, n)
    return np.exp(np.where(t < 0.6, -0.3 * t, -0.18 - 2.5 * (t - 0.6)))


class ShapeRecognitionTest(unittest.TestCase):
    def _history(self, seed: int, noise: float = 0.01) -> np.ndarray:
        """A top, a small dip and bounce, the shape's fall to the bottom, then the boom far above the top."""
        rng = np.random.default_rng(seed)
        top = 2.0 * np.exp(np.cumsum(rng.normal(0, noise, 60))) * np.linspace(0.8, 1.2, 60)
        dip = np.concatenate([np.linspace(2.4, 1.6, 20), np.linspace(1.6, 2.4, 20)])  # a 2x bounce, but small
        fall = 2.4 * _shape(80) * np.exp(rng.normal(0, noise, 80))
        boom = fall[-1] * np.exp(np.linspace(0, 3, 60))
        return np.concatenate([top, dip, fall, boom])

    def _target(self, bars, end):
        ref = reference(bars, 0, end, {"price": [], "macd": []}, "1d", "denoised")
        return Target("t", "Test", False, {"price": (), "macd": ()}, (ref,), Rules())

    def test_history_ends_at_the_bottom_before_the_big_boom(self):
        bars = _bars(self._history(1))
        s = span(bars, Rules(), historical=True)
        bottom = 60 + 40 + 79
        self.assertEqual(s.kind, "history")
        self.assertEqual(s.start, WARM_UP)
        self.assertLess(abs(s.bottom - bottom), 3)  # not the small early dip
        self.assertLess(s.end, s.boom)
        self.assertLessEqual(s.end - s.bottom, max(Rules().min_turn, round(Rules().turn_share * s.bottom)))

    def test_no_boom_yet_is_not_history(self):
        close = self._history(1)[:180]  # still falling today
        self.assertIsNone(span(_bars(close), Rules(), historical=True))
        whole = span(_bars(close), Rules(), historical=False)
        self.assertEqual((whole.start, whole.end, whole.kind), (WARM_UP, 179, "whole"))

    def test_finds_itself_and_a_calmer_copy_less(self):
        bars = _bars(self._history(1))
        s = span(bars, Rules(), True)
        target = self._target(bars, s.end)
        itself = matches("x", [measure(bars, "1d", Rules(), True)], [target])
        self.assertGreater(itself[0].similarity, 95)
        calm = _bars(self._history(1, noise=0.002))
        copy = matches("y", [measure(calm, "1d", Rules(), True)], [target])
        self.assertLess(copy[0].similarity, itself[0].similarity)
        self.assertGreater(copy[0].price, 80)

    def test_timeframes_with_too_few_or_many_bars_are_not_compared(self):
        bars = _bars(self._history(1))
        target = self._target(bars, span(bars, Rules(), True).end)
        long = _bars(np.repeat(self._history(1), 3))  # three times the bars
        self.assertEqual(matches("z", [measure(long, "1d", Rules(), True)], [target]), [])

    def test_hours_are_grouped_within_each_day(self):
        hours = pd.DatetimeIndex(
            ["2024-01-02 14:30", "2024-01-02 15:30", "2024-01-02 16:30", "2024-01-03 14:30", "2024-01-03 15:30"]
        )
        bars = pd.DataFrame({k: np.arange(5.0) + 1 for k in ("open", "high", "low", "close")}, index=hours.as_unit("s").asi8)
        merged = cut(bars, "2h")
        self.assertEqual(merged["close"].tolist(), [2.0, 3.0, 5.0])


if __name__ == "__main__":
    unittest.main()
