"""The names of shapes. They live in the app, so that the Shapes page and these screenshots share one set of rules."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from app.shapes.names import (  # noqa: E402, F401
    SHORTEST, adx_shape, macd_shape, price_shape, shape, smooth, straight, swings, yellow_box_fits,
)
