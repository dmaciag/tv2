"""Which weeks each side of a comparison keeps, and how they are grouped into bars.

Sections 1, 3 and 4 of pattern_rules/ratio_examples/TSLA_CHGG_3W_TTD_NVDA_5W/TSLA_CHGG_3W_TTD_NVDA_5W.txt.

- The current (target) side keeps its full history, through the last complete week.
- The historical (reference) side keeps its history through the turn only. Later weeks qualify it as a reversal,
  but never enter the similarity, the MACD warm-up or an unfinished bar.
- Each side is then grouped independently into 1 to 8 week bars, forward from its first week or back from its last.
"""

from dataclasses import dataclass

import numpy as np

from app.services.market_direction_service import BULL, Turn
from app.services.ratio_math_service import aggregate

WEEKS = tuple(range(1, 9))  # bar sizes searched on each side: the 8 × 8 grid
ALIGNMENTS = (False, True)  # forward, then end aligned


@dataclass(frozen=True)
class Side:
    """The weekly closes one side is measured on."""

    name: str
    labels: np.ndarray  # Monday of each week, Unix seconds
    closes: np.ndarray  # the actual ratio
    q: int  # the target's direction
    mirrored: bool  # a bullish comparison is measured on 1/R, so the event detector always sees a decline

    @property
    def measured(self) -> np.ndarray:
        return 1 / self.closes if self.mirrored else self.closes


def current(name: str, weeks: np.ndarray, r: np.ndarray, q: int) -> Side:
    """The target: all of it."""
    return Side(name, weeks, r, q, q == BULL)


def historical(name: str, weeks: np.ndarray, r: np.ndarray, q: int, t: Turn) -> Side:
    """The reference: frozen at its turn, the pivot week included."""
    return Side(name, weeks[: t.pivot + 1], r[: t.pivot + 1], q, q == BULL)


def bars(side: Side, h: int, end_aligned: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(labels, closes measured, actual closes) on h-week bars."""
    measured, labels = aggregate(side.measured, side.labels, h, end_aligned)
    actual, _ = aggregate(side.closes, side.labels, h, end_aligned)
    return labels, measured, actual
