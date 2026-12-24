"""Regression tests for the request sent by Recognize with Use preset patterns."""

import csv
import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.ratio_match_router import get_service, router
from app.services.pattern_recognition_service import PatternRecognitionService

REQUEST = {
    "historical": [],
    "presets": [{"numerators": ["SNDK"], "denominators": ["RKLB"], "timeframe": "8H"}],
    "numerators": ["TTD"],
    "denominators": ["DUOL", "GTLB"],
    "target_timeframes": ["1W"],
}
BASE = "/api/ratio-match"
DATA = Path(__file__).resolve().parents[2] / "pattern_rules/ratio_examples/ratio-rules-v2/weekly.csv"


def seconds(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=UTC).timestamp())


def recorded_service():
    raw = {}
    with DATA.open() as stream:
        for item in csv.DictReader(stream):
            date = seconds(item.pop("date"))
            for ticker, price in item.items():
                raw.setdefault(ticker, []).append(SimpleNamespace(time=date, close=float(price)))
    service = PatternRecognitionService(None, workers=1)
    # Only the target tickers are available. A call for either reference ticker fails.
    service._prices = lambda name: (SimpleNamespace(candles=raw[name]), None)
    return service


class PresetTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.service = recorded_service()
        app.dependency_overrides[get_service] = lambda: self.service
        self.client = TestClient(app)
        clock = patch(
            "app.services.pattern_recognition_service.session_match.last_week", return_value=seconds("2026-12-14")
        )
        clock.start()
        self.addCleanup(clock.stop)
        self.addCleanup(self.client.close)

    def scan(self, payload):
        response = self.client.post(BASE + "/run", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        steps = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(steps[-1]["done"], steps[-1]["total"])
        return [row for step in steps for row in step["rows"]], [err for step in steps for err in step["errors"]]

    def test_screenshot_request_and_pair(self):
        rows, _ = self.scan(REQUEST)
        (hit,) = [r for r in rows if len(r["target_denominators"]) == 2]
        self.assertTrue(hit["preset"])
        self.assertAlmostEqual(hit["similarity_pct"], 100 * (1 - hit["mean_error"]))
        self.assertEqual(round(hit["similarity_pct"], 1), 88.0)
        self.assertEqual(hit["reference"], "SNDK/RKLB")
        self.assertEqual(hit["target"], "TTD/(DUOL^0.5*GTLB^0.5)")
        self.assertEqual((hit["target_tf"], hit["reference_tf"]), (1, 8))
        payload = {
            k: hit[k]
            for k in (
                "target_numerator",
                "target_denominators",
                "reference_numerator",
                "reference_denominators",
                "target_tf",
                "reference_tf",
                "mode",
                "preset",
            )
        }
        response = self.client.post(BASE + "/pair", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        c = response.json()
        for side, tf, date in (("historical", "8H", "2025-07-11"), ("current", "1W", "2026-07-27")):
            panel = c[side]
            self.assertEqual(panel["timeframe"], tf)
            self.assertEqual(panel["times"][panel["rejection"]], seconds(date))
        self.assertEqual(c["current"]["times"][-1], seconds("2026-12-14"))
        self.assertEqual(c["current"]["times"][0], hit["target_start"])
        self.assertEqual(c["historical"]["times"][0], seconds("2025-02-24"))

    def test_all_four_sizes_and_excluding_one_week(self):
        other = ["2W", "3W", "4W"]
        rows, reasons = self.scan({**REQUEST, "target_timeframes": other + ["1W"]})
        self.assertEqual([r["target_tf"] for r in rows if len(r["target_denominators"]) == 2], [1])
        for tf in other:
            self.assertTrue(any("GTLB^" in e["name"] and e["name"].endswith(tf) for e in reasons))
        rows, _ = self.scan({**REQUEST, "target_timeframes": other})
        self.assertFalse(any(r["target_tf"] == 1 for r in rows))

    def test_empty_or_unknown_source_is_rejected(self):
        for presets in ([], [{"numerators": ["RKLB"], "denominators": ["RKLB"], "timeframe": "8H"}, {"numerators": ["A B"], "denominators": ["RKLB"], "timeframe": "8H"}]):
            response = self.client.post(BASE + "/run", json={**REQUEST, "presets": presets})
            self.assertEqual(response.status_code, 422)

    def test_missing_last_close_returns_explanation(self):
        self.service._prices("DUOL")[0].candles.pop()
        rows, reasons = self.scan(REQUEST)
        self.assertFalse(any("DUOL" in r["target_denominators"] for r in rows))
        self.assertTrue(any("Missing the latest" in r["message"] for r in reasons))
