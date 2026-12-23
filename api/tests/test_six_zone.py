import unittest
from pathlib import Path

import numpy as np

from app.services import hierarchical_shape_service as zones
from app.services.ratio_math_service import WEEK


class SixZoneTest(unittest.TestCase):
    def setUp(self):
        p, q = np.genfromtxt(Path(__file__).with_name('four_phase.csv'), delimiter=',', skip_header=1).T
        history = dict(enumerate(np.repeat(np.r_[p, np.geomspace(p[-1]*1.02, p[-1]*20, 80)], 3)))
        self.daily = {'A': history, 'B': dict.fromkeys(history, 1)}
        self.refs = list(zones.references(self.daily, 'A', ('B',)))
        w = {i*WEEK: value for i, value in enumerate(np.repeat(q[np.isfinite(q)], 4))}
        self.weekly = {'X': w, 'Y': dict.fromkeys(w, 1), 'Z': dict.fromkeys(w, 1)}
        self.end = max(w)

    def test_scan_and_reopen(self):
        hits = list(zones.candidates(self.weekly, 'X', ('Y','Z'), self.refs, self.end, [4]))
        self.assertEqual({hit[0].reference_tf for hit in hits}, {2,3})
        for row, current, history in hits:
            self.assertAlmostEqual(row.similarity_pct, np.mean(row.zone_scores))
            self.assertEqual(len(row.zone_scores), 6)
            np.testing.assert_allclose(zones.compare(current,history), zones.compare(history,current))
            np.testing.assert_allclose(zones.compare(history,history), 0)
            chart = zones.chart(row,current,history)
            self.assertEqual(chart.current.times[-1], self.end)
            self.assertEqual(chart.historical.timeframe, f'{row.reference_tf}D')
            self.assertEqual(len(chart.current.swings), 7)
            self.assertEqual(len(chart.current.children), 4)
            chart.model_dump_json()
        self.assertFalse(list(zones.candidates(self.weekly,'X',('Y','Z'),self.refs,self.end+WEEK)))

    def test_scaled_closes(self):
        self.assertTrue(self.refs)
        side = self.refs[0][2]
        scaled = zones.describe(side.dates, 7*side.price)
        np.testing.assert_allclose(zones.compare(side,scaled), 0, atol=1e-9)

    def test_order_and_extreme_negative_excursion(self):
        y = np.array([0.,1,2,3,2,1,0])
        up = zones.leg(y,y,np.ones(2),0)
        down = zones.leg(-y,y,np.ones(2),0)
        self.assertGreater(zones.ordered_error(up,down), .5)
        side = self.refs[0][2]
        other = self.refs[-1][2]
        i,j = side.bounds[4:6]
        side.m[i:j+1] = 1
        i,j = other.bounds[4:6]
        other.m[i:j+1] = 1
        other.m[(i+j)//2] = -3
        self.assertTrue(zones.incompatible(side, other))
