"""One number for how good a bottom looks: how well it keeps the rules, and how much it looks like the screenshots.

It is NOT the chance that price goes up. record.json, written by pattern_rules/check_ratings.py, says how often it did.
"""

import json
from functools import lru_cache
from pathlib import Path

from app.shapes.reversal import grade

RULES, LOOKS, SHAPES = 0.4, 0.4, 0.2  # what each part counts for
ALIKE = (40, 90)  # likeness worth nothing, and worth full marks; two labeled screenshots of one chart reach about 77
FORMING = 0.9  # for a pattern whose green cross has yet to come
WORDS = ((85, "Strong"), (70, "Good"), (55, "Fair"), (0, "Weak"))
FILE = Path(__file__).parent / "record.json"


def rate(score: float, likeness: float, shapes_that_fit: int, status: str) -> float:
    """`shapes_that_fit` of the three yellow boxes have a shape the screenshots have."""
    rating = RULES * score + LOOKS * grade(likeness, ALIKE) + SHAPES * 100 * shapes_that_fit / 3
    return rating * (FORMING if status == "forming" else 1)


def word(rating: float) -> str:
    return next(w for least, w in WORDS if round(rating) >= least)  # as it is shown


@lru_cache
def record() -> dict | None:
    """How past patterns of each rating turned out."""
    return json.loads(FILE.read_text()) if FILE.exists() else None
