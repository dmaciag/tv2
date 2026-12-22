"""Bear or bull: the dominant direction of a ratio, and whether a historical ratio reversed it.

Sections 2 and 3 of pattern_rules/ratio_examples/TSLA_CHGG_3W_TTD_NVDA_5W/TSLA_CHGG_3W_TTD_NVDA_5W.txt.
"""

from dataclasses import dataclass

import numpy as np

from app.services.ratio_math_service import Fit, ols

BEAR, BULL = -1, 1
NAMES = {BEAR: "BEAR", BULL: "BULL"}

# Section 2 cutoffs: modeling choices, not fitted.
MIN_DURATION = 0.25  # the dominant leg spans at least this share of the history
MIN_SLOPE = 0.51  # |beta| of the leg
MIN_R2 = 0.50
MAX_RECOVERY = 0.30  # of the leg's log range, won back by the last week

# Section 3 cutoffs
MIN_SIDE = 60  # weeks before and after the turn
REVERSAL = np.log(10)  # a large opposite move: tenfold by the last week


@dataclass(frozen=True)
class Direction:
    q: int  # BEAR, BULL, or 0 when inconclusive
    high: int  # H, the first global maximum
    low: int  # L, the first global minimum
    fit: Fit | None  # of the dominant leg, from min(H, L) to max(H, L)
    duration: float
    recovery: float
    reason: str

    @property
    def name(self) -> str:
        return NAMES.get(self.q, "INCONCLUSIVE")


def direction(r: np.ndarray) -> Direction:
    """The dominant leg runs between the global high and low. BEAR when the low comes later, BULL when the high does,
    if the leg is long, steep, straight and not mostly won back."""
    n = len(r)
    high, low = int(np.argmax(r)), int(np.argmin(r))
    if n < 2 or r[high] == r[low]:
        return Direction(0, high, low, None, 0, 0, "a constant path has no trend")
    a, b = min(high, low), max(high, low)
    q = BULL if low < high else BEAR
    fit = ols(np.log(r[a : b + 1]))
    duration = (b - a) / n
    recovery = float(abs(np.log(r[-1] / r[b])) / np.log(r.max() / r.min()))
    reason = (
        f"the leg is {duration:.0%} of the history, under {MIN_DURATION:.0%}" if duration < MIN_DURATION
        else "the leg is too short to fit" if fit is None
        else "the leg's slope goes the other way" if q * fit.beta <= 0
        else f"the leg's slope {abs(fit.beta):.2f} is under {MIN_SLOPE}" if abs(fit.beta) < MIN_SLOPE
        else f"the leg's R² {fit.r2:.2f} is under {MIN_R2}" if fit.r2 < MIN_R2
        else f"{recovery:.0%} of the leg is won back, not under {MAX_RECOVERY:.0%}" if recovery >= MAX_RECOVERY
        else ""
    )  # fmt: skip
    return Direction(0 if reason else q, high, low, fit, duration, recovery, reason or NAMES[q])


@dataclass(frozen=True)
class Turn:
    """A historical ratio that formed the target's direction and then reversed it hard."""

    pivot: int  # i: the low for a bearish target, the high for a bullish one
    pre: Direction  # of R[0 : i+1]
    post: Fit  # of R[i : N]
    multiple: float  # R[N-1] / R[i]


def turn(r: np.ndarray, q: int) -> tuple[Turn | None, str]:
    """Section 3: the pivot splits the history; before it the target's direction, after it a big opposite move.

    Later prices only qualify the reference: none of them enter the similarity.
    """
    n = len(r)
    if n < 2 * MIN_SIDE:
        return None, f"only {n} weeks"
    i = int(np.argmin(r)) if q == BEAR else int(np.argmax(r))
    if i < MIN_SIDE or n - i < MIN_SIDE:
        return None, f"its {'low' if q == BEAR else 'high'} is {i} weeks in, with {n - i - 1} after it"
    pre = direction(r[: i + 1])
    if pre.q != q:
        return None, f"before the turn: {pre.reason}"
    post = ols(np.log(r[i:]))
    move = -q * np.log(r[-1] / r[i])
    if post is None or q * post.beta >= 0:
        return None, "after the turn it does not go the other way"
    if post.r2 < MIN_R2:
        return None, f"after the turn R² {post.r2:.2f} is under {MIN_R2}"
    if move < REVERSAL:
        return None, f"the move after the turn is {np.exp(move):.1f}×, under 10×"
    return Turn(i, pre, post, float(r[-1] / r[i])), ""
