"""Offline ratio closes from APP/CHGG and TTD/sqrt(TSLA*NVDA), December 2026."""

import unittest
from pathlib import Path

import numpy as np

from app.services import four_phase as fp
from app.services.ratio_math_service import WEEK


class FourPhaseTest(unittest.TestCase):
    def setUp(self):
        h, x = np.genfromtxt(Path(__file__).with_name("four_phase.csv"), delimiter=",", skip_header=1).T
        self.x = x[np.isfinite(x)]
        self.h = h
        # Synthetic aliases and repeated intra-bar values test grouping independently of ticker names.
        closes = np.r_[h, np.geomspace(h[-1]*1.02, h[-1]*20, 80)]
        days = dict(enumerate(np.repeat(closes, 3)))
        self.ref = fp.reference({"A": days, "B": dict.fromkeys(days, 1)}, "A", ("B",))
        w = {i*WEEK: p for i, p in enumerate(np.repeat(self.x, 4))}
        self.weekly = {"X": w, "Y": dict.fromkeys(w, 1), "Z": dict.fromkeys(w, 1)}
        self.end = max(w)

    def scan(self, end):
        return list(fp.candidates(self.weekly, "X", ("Y", "Z"), [self.ref], end, [4]))

    def test_scan_chart_and_score(self):
        hit, = self.scan(self.end)
        row, a, b = hit
        self.assertEqual(row.mode, "four_phase")
        self.assertAlmostEqual(row.similarity_pct, 75.8056753, places=5)
        self.assertLess(row.price_r, 0.90)
        self.assertFalse(row.strict_match)
        self.assertEqual(a.boundaries, [0, 36, 68, 105, 129])
        self.assertEqual(b.boundaries, [0, 51, 82, 103, 140])
        chart = fp.chart(*hit)
        self.assertEqual(chart.current.times[-1], self.end)
        self.assertEqual((chart.current.timeframe, chart.historical.timeframe), ("4W", "3D"))
        self.assertEqual(len(chart.historical.times), len(self.h))
        chart.model_dump_json()

    def test_scale_independence(self):
        self.assertIsNotNone(self.ref)
        a = fp.describe(np.arange(len(self.h)), self.h * 37)
        np.testing.assert_allclose(fp.errors(a, self.ref[2]), 0, atol=1e-10)

    def test_missing_latest_and_reversed_or_incomplete_shapes(self):
        self.assertFalse(self.scan(self.end+WEEK))
        for values in (self.x[:100], self.x[::-1], 1/self.x, np.ones(100)):
            self.assertIsNone(fp.describe(np.arange(len(values)), values))

    def test_weak_score_does_not_pass(self):
        self.ref[2].momentum *= 20
        self.assertFalse(self.scan(self.end))
