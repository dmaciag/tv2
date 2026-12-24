"""Saved historical patterns: one per pair and timeframe, whatever order the tickers were typed in."""

import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import StateBase
from app.models.saved_pattern import SavedPattern
from app.repositories.saved_pattern_repository import DuplicatePatternError, SavedPatternRepository


class SavedPatternTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        StateBase.metadata.create_all(engine, tables=[SavedPattern.__table__])
        self.repo = SavedPatternRepository(sessionmaker(bind=engine)())

    def sides(self):
        return [(p.numerators, p.denominators, p.timeframe) for p in self.repo.all()]

    def test_starts_with_the_annotated_pattern(self):
        self.assertEqual(self.sides(), [("SNDK", "RKLB", "8H")])

    def test_same_pair_and_timeframe_is_refused_in_any_order_or_case(self):
        self.repo.add(["TSLA", "NVDA"], ["rklb"], "1W")
        with self.assertRaises(DuplicatePatternError):
            self.repo.add(["nvda", "TSLA"], ["RKLB"], "1W")
        self.repo.add(["NVDA", "TSLA"], ["RKLB"], "2W")  # another timeframe is another pattern
        self.assertEqual(self.sides()[1:], [("NVDA*TSLA", "RKLB", "1W"), ("NVDA*TSLA", "RKLB", "2W")])

    def test_retime_cannot_land_on_a_saved_timeframe(self):
        first = self.repo.add(["TSLA"], ["NVDA"], "1W")
        second = self.repo.add(["TSLA"], ["NVDA"], "2W")
        with self.assertRaises(DuplicatePatternError):
            self.repo.retime(second, "1W")
        self.assertEqual(self.repo.retime(second, "4W").timeframe, "4W")
        self.assertEqual(self.repo.get(first.id).timeframe, "1W")

    def test_delete(self):
        pattern = self.repo.add(["TSLA"], ["NVDA"], "3D")
        self.repo.delete(pattern)
        self.assertIsNone(self.repo.get(pattern.id))


if __name__ == "__main__":
    unittest.main()
