"""The three-way reversal formula. It lives in the app, so that the Shapes page and these screenshots share one rule."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from app.shapes.reversal import Match, Rules, crosses, find, grade, is_match, measure  # noqa: E402, F401
