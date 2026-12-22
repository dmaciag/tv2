"""Offline regression for the Recognize scan and pair chart."""

import csv
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.services import session_match
from app.services.pattern_recognition_service import PatternRecognitionService

DATA = Path(__file__).resolve().parents[2] / "pattern_rules/ratio_examples/ratio-rules-v2"


def stamp(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


def candles():
    data = {}
    for name in ("weekly", "sessions"):
        with (DATA / f"{name}.csv").open() as f:
            for row in csv.DictReader(f):
                t = stamp(row.pop("date"))
                for ticker, close in row.items():
                    data.setdefault(ticker, []).append(SimpleNamespace(time=t, close=float(close)))
    return data


@patch("app.services.pattern_recognition_service.time.time", return_value=stamp("2026-12-22"))
class SessionTests(unittest.TestCase):
    def setUp(self):
        self.data = candles()
        self.service = PatternRecognitionService(None, workers=1)
        self.service._prices = lambda ticker: (SimpleNamespace(candles=self.data[ticker]), None)

    def test_live_scan_path_and_chart(self, clock):
        steps = list(self.service.run(["RKLB", "SNDK"], ["TTD"], ["DUOL", "GTLB"]))
        hits = [r for s in steps for r in s.rows if r.mode == "five_swing" and len(r.target_denominators) == 2]
        self.assertEqual(len(hits), 1)
        row = hits[0]
        self.assertEqual((row.reference, row.reference_tf, row.target_tf), ("SNDK/RKLB", 8, 1))
        self.assertFalse(row.strict_match)
        self.assertAlmostEqual(row.rejection_error, 0.06260321, places=6)
        chart = self.service.pair(("TTD", ("DUOL", "GTLB")), ("SNDK", ("RKLB",)), 1, 8, mode=row.mode)
        self.assertEqual(chart.current.times[-1], stamp("2026-12-14"))
        self.assertEqual(chart.current.times[0], row.target_start)
        self.assertEqual(chart.historical.times[-1], stamp("2025-07-17"))
        self.assertEqual(chart.historical.times[chart.historical.rejection], stamp("2025-07-11"))
        for side in (chart.current, chart.historical):
            self.assertEqual(len(side.swings), 6)
            self.assertLess(side.swings[4], side.rejection)
            self.assertLess(side.rejection, side.swings[5])
        self.assertIn("five_swing", "".join(s.model_dump_json() for s in steps))
        chart.model_dump_json()

    def test_missing_end_never_falls_back(self, clock):
        self.data["GTLB"].pop()
        with self.assertRaisesRegex(ValueError, "No current"):
            self.service.pair(("TTD", ("GTLB", "DUOL")), ("SNDK", ("RKLB",)), 1, 8, mode="five_swing")

    def test_no_symbol_shortcut_or_unqualified_reversal(self, clock):
        weekly, days, _ = self.service._load(list(self.data), clock.return_value)
        ref = session_match.reference({"X": days["SNDK"], "Y": days["RKLB"]}, "X", ("Y",))
        other = dict(A=weekly["TTD"], B=weekly["GTLB"], C=weekly["DUOL"])
        self.assertTrue(list(session_match.candidates(other, "A", ("B", "C"), [ref], stamp("2026-12-14"))))
        for d in days.values():
            for t in list(d):
                if t > stamp("2025-07-17"):
                    del d[t]
        self.assertIsNone(session_match.reference(days, "SNDK", ("RKLB",)))

    def test_missing_session_and_flat_signal_are_rejected(self, clock):
        _, days, _ = self.service._load(list(self.data), clock.return_value)
        ref = session_match.reference(days, "SNDK", ("RKLB",))
        shape = ref.shape
        self.assertIsNone(session_match.rejection(shape.m, shape.m + 1, *shape.swings[4:]))
        del days["SNDK"][stamp("2025-07-11")]
        self.assertIsNone(session_match.reference(days, "SNDK", ("RKLB",)))

    def test_snapshot_is_independent_of_incomplete_week(self, clock):
        self.data["TTD"].append(SimpleNamespace(time=stamp("2026-12-21"), close=1000))
        chart = self.service.pair(("TTD", ("GTLB", "DUOL")), ("SNDK", ("RKLB",)), 1, 8, mode="five_swing")
        self.assertEqual(chart.current.times[-1], stamp("2026-12-14"))
        self.assertEqual(chart.current.times[chart.current.rejection], stamp("2026-07-27"))
