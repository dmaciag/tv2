import unittest
from unittest.mock import patch

import numpy as np

from app.services.pattern_recognition_service import Events, Measured, compare, widths_match, window_shares, window_scatter, scatter_matches


def measured(*rows):
    timing = np.full((8, 3), np.nan)
    timing[:len(rows)] = rows
    valid = np.isfinite(timing[:, 0])
    paths = np.tile(np.linspace(0, 1, 201), (8, 1))
    return Measured(paths, paths, np.zeros((8, 3)), timing, np.zeros((8, 3)), valid, valid, np.ones(8))


class WindowWidthsTest(unittest.TestCase):
    def test_recorded_two_day_vs_five_week(self):
        historical = measured(np.array([16, 22, 29])/105)
        current = measured(np.array([14, 16, 34])/58)
        np.testing.assert_allclose(window_shares(historical.timing[0]), np.array([16, 13, 76])/105)
        result = compare(current, historical)
        self.assertTrue(result.complete[0, 0])
        self.assertFalse(result.width_pass[0, 0])
        self.assertFalse(result.passes().any())
        self.assertIsNone(result.best())

    def test_only_third_window_fails_even_with_perfect_price(self):
        result = compare(measured([.40, .50, .80]), measured([.43, .50, .86]))
        self.assertFalse(result.passes().any())
        self.assertTrue(np.isnan(result.mean[0, 0]))

    def test_another_size_can_win(self):
        result = compare(measured([.40, .50, .80]), measured([.43, .50, .86], [.40, .69, .80]))
        self.assertEqual(result.best(), (0, 1))
        self.assertTrue(result.passes()[0, 1])

    def test_thresholds_are_inclusive_and_symmetric(self):
        a, b = np.array([.30, .35, .35]), np.array([.40, .30, .30])
        self.assertTrue(widths_match(a, b))
        self.assertTrue(widths_match(b, a))
        self.assertFalse(widths_match(np.array([.65, .15, .20]), np.array([.54, .20, .26])))
        self.assertFalse(widths_match(np.array([.5, .5, 0]), np.array([.5, .5, 0])))
        self.assertFalse(widths_match(a, np.full(3, np.nan)))

    def test_scatter_is_scale_and_offset_invariant(self):
        e = Events(0, 3, 4, 6, 9, 7)
        m = np.array([3., 2., 1., 0., 1., -1., -2., -1., 0., 1.])
        scatter = window_scatter(m, e)
        self.assertGreater(scatter[1], 0)
        np.testing.assert_allclose(scatter[[0, 2]], 0, atol=1e-12)
        np.testing.assert_allclose(window_scatter(20*m+99, e), scatter, atol=1e-12)

    def test_scatter_alone_forces_coarser_left_size(self):
        ref = measured(*([[.2, .3, .6]]*4))
        cur = measured([.2, .3, .6])
        cur.scatter[0] = [.0475, .0428, .0086]
        ref.scatter[:3] = [.0600, .0366, .0762]
        ref.scatter[3] = [.0279, .0134, .0348]
        result = compare(cur, ref)
        self.assertEqual(result.best(), (0, 3))
        self.assertTrue(result.width_pass[0, :4].all())
        self.assertFalse(result.passes()[0, :3].any())
        self.assertTrue(scatter_matches(cur.scatter[0], ref.scatter[3]))
        ref.crossover[3] = False
        self.assertIsNone(compare(cur, ref).best())

    def test_daily_reference_recomputed_from_session_closes(self):
        from app.services.pattern_recognition_service import daily_references, match_target, PatternRecognitionService
        from app.services.ratio_math_service import WEEK
        from test_ratio_match import _bear, MONDAY
        p = _bear(400)
        pre = p[:p.argmin()+1]
        history = np.r_[pre, pre[-1]*np.geomspace(1.1, 30, 100)]
        days = dict(zip(MONDAY + np.arange(len(history))*86400, history))
        daily = {"A": days, "B": dict.fromkeys(days, 1.)}
        w = dict(zip(MONDAY + np.arange(len(pre))*WEEK, pre))
        weekly = {"C": w, "D": dict.fromkeys(w, 1.)}
        refs = list(daily_references(daily, ["A", "B"]))
        result = match_target(weekly, "C", ("D",), refs)
        hit = next(row for row in result.rows if row.strict_match)
        self.assertEqual(hit.mode, "daily")
        self.assertAlmostEqual(hit.similarity_pct, 100.)
        service = PatternRecognitionService(None, 1)
        service._load = lambda *args: (weekly, daily, [])
        chart = service.pair(("C", ("D",)), ("A", ("B",)), hit.target_tf, hit.reference_tf, mode="daily")
        self.assertEqual(chart.historical.timeframe, f"{hit.reference_tf}D")
        self.assertEqual(chart.current.closes, chart.historical.closes)

    def test_incompatible_widths_never_fit_lines(self):
        cur = measured(np.array([14, 16, 34])/58)
        hist = measured(np.array([16, 22, 29])/105)
        for side in (cur, hist):
            side.pending[0] = (np.arange(10), Events(0, 3, 4, 6, 9, 7))
        with patch("app.services.pattern_recognition_service.window_scatter", wraps=window_scatter) as fit:
            rejected = compare(cur, hist)
            self.assertIsNone(rejected.best())
            fit.assert_not_called()
            hist.timing[0] = cur.timing[0]
            self.assertEqual(compare(cur, hist).best(), (0, 0))
            self.assertEqual(fit.call_count, 2)
            compare(cur, hist)
            self.assertEqual(fit.call_count, 2)

    def test_mixed_grid_fits_only_compatible_sizes(self):
        cur = measured([.2, .3, .6])
        hist = measured([.1, .12, .2], [.2, .3, .6])
        for index in range(2):
            hist.pending[index] = (np.arange(10), Events(0, 3, 4, 6, 9, 7))
        self.assertEqual(compare(cur, hist).best(), (0, 1))
        self.assertEqual(list(hist.pending), [0])
