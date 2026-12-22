import unittest

import numpy as np

from app.services.market_direction_service import BEAR, BULL, direction, turn
from app.services.pattern_recognition_service import compare, events, measure
from app.services.ratio_math_service import aggregate, ema, grid, macd, peaks, ratio_series, weekly_closes
from app.services.time_selection_service import current, historical

WEEK = 7 * 86_400
MONDAY = 1_700_438_400  # 2023-11-20


def _bear(n: int = 300, seed: int = 0) -> np.ndarray:
    """A rise, a top, then a long decline with a bounce part way: the target's shape."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 1, n)
    path = np.where(t < 0.3, 2 * t, 0.6 - 3 * (t - 0.3)) + 0.25 * np.exp(-(((t - 0.55) / 0.04) ** 2))
    return np.exp(path + rng.normal(0, 0.01, n))


class MathTest(unittest.TestCase):
    def test_ema_is_seeded_with_the_mean_of_its_first_values(self):
        out = ema(np.array([1.0, 2, 3, 4, 5]), 3)
        self.assertTrue(np.isnan(out[:2]).all())
        self.assertAlmostEqual(out[2], 2.0)
        self.assertAlmostEqual(out[3], 0.5 * 4 + 0.5 * 2)

    def test_macd_and_signal_start_at_25_and_33(self):
        m, s = macd(np.linspace(1, 2, 60))
        self.assertEqual(int(np.flatnonzero(np.isfinite(m))[0]), 25)
        self.assertEqual(int(np.flatnonzero(np.isfinite(s))[0]), 33)

    def test_peaks_need_lower_neighbours_and_take_the_middle_of_a_flat_top(self):
        self.assertEqual(peaks(np.array([0, 1, 0, 2, 2, 2, 0, 3])).tolist(), [1, 4])

    def test_aggregation_drops_the_incomplete_group(self):
        values, labels = np.arange(10.0), np.arange(10)
        p, lab = aggregate(values, labels, 3, end_aligned=False)
        self.assertEqual((p.tolist(), lab.tolist()), ([2, 5, 8], [0, 3, 6]))
        p, lab = aggregate(values, labels, 3, end_aligned=True)
        self.assertEqual((p.tolist(), lab.tolist()), ([3, 6, 9], [1, 4, 7]))

    def test_grid_keeps_the_ends(self):
        g = grid(np.array([0.0, 1, 4]))
        self.assertEqual(len(g), 201)
        self.assertEqual((g[0], g[100], g[200]), (0, 1, 4))

    def test_weeks_are_keyed_by_monday_and_an_unfinished_week_is_left_out(self):
        days = MONDAY + np.array([0, 1, 4, 7, 8]) * 86_400
        weekly = weekly_closes(days, np.array([1.0, 2, 3, 4, 5]), now=MONDAY + WEEK + 2 * 86_400)
        self.assertEqual(weekly, {MONDAY: 3.0})

    def test_a_missing_week_is_never_compressed(self):
        weeks = {MONDAY + k * WEEK: 1.0 for k in (0, 1, 3, 4, 5)}
        got, r = ratio_series({"A": weeks, "B": weeks}, "A", ("B",))
        self.assertEqual(got.tolist(), [MONDAY + k * WEEK for k in (3, 4, 5)])


class DirectionTest(unittest.TestCase):
    def test_a_long_decline_is_bear_and_its_mirror_bull(self):
        r = _bear()
        self.assertEqual(direction(r).q, BEAR)
        self.assertEqual(direction(1 / r).q, BULL)

    def test_a_reference_must_reverse_tenfold(self):
        r = _bear()
        rise = r[-1] * np.exp(np.linspace(0, np.log(30), 120))
        t, _ = turn(np.concatenate([r, rise[1:]]), BEAR)
        self.assertIsNotNone(t)
        self.assertEqual(t.pivot, int(np.argmin(r)))
        small = r[-1] * np.exp(np.linspace(0, np.log(3), 120))
        t, reason = turn(np.concatenate([r, small[1:]]), BEAR)
        self.assertIsNone(t)
        self.assertIn("under 10", reason)


class RecognitionTest(unittest.TestCase):
    def test_events_come_in_order(self):
        p = _bear(400)
        m, s = macd(p)
        e, reason = events(p, m, s)
        self.assertIsNotNone(e, reason)
        self.assertTrue(e.p < e.i < e.j < e.m < e.l)

    def test_a_ratio_is_closest_to_itself(self):
        r = _bear(400)
        weeks = MONDAY + np.arange(len(r)) * WEEK
        rise = r[-1] * np.exp(np.linspace(0, np.log(30), 120))[1:]
        full = np.concatenate([r, rise])
        t, _ = turn(full, BEAR)
        ref = measure(historical("R", MONDAY + np.arange(len(full)) * WEEK, full, BEAR, t), False)
        pre = full[: t.pivot + 1]  # the reference keeps only its history through the turn
        same = compare(measure(current("T", weeks[: len(pre)], pre, BEAR), False), ref)
        a, b = same.best()
        self.assertEqual(a, b)
        self.assertLess(same.mean[a, b], 1e-9)


if __name__ == "__main__":
    unittest.main()
