"""The staged fall: first drop, sideways, capitulation. Each drop pushes MACD to a low, the second one deeper.

The fall from the top T to the low B is fitted with three joined straight lines, at the two bends that fit best.

  price  first     = share of the whole fall made by the first line
         drift     = share made by the middle line, 0 when it is flat
         rest      = share of the time the middle line lasts
         last      = share made by the third line
         speed     = how much faster the third line falls than the whole fall on average
  macd   first_low = deepest MACD before the middle of the sideways stretch is over, as a share of the deepest of all
         relief    = how far MACD climbs back from there towards zero before the capitulation
         deeper    = lowest MACD of the capitulation over that first low; above 1 is a deeper low
"""

from dataclasses import dataclass

import numpy as np

from reversal import grade

BENDS = 30  # places tried for each bend
RULES = {
    "first": (0.1, 0.25), "drift": (0.45, 0.2), "rest": (0.15, 0.35), "last": (0.15, 0.35), "speed": (1.0, 1.8),
    "relief": (0.05, 0.3), "deeper": (0.7, 1.0),
}
MIN_PART = 50


@dataclass(frozen=True)
class Stages:
    side: int  # bar where the sideways stretch starts
    drop: int  # bar where the capitulation starts
    price: float
    macd: float
    parts: dict[str, float]

    @property
    def staged(self) -> bool:
        return self.price >= MIN_PART and self.macd >= MIN_PART


def fit(price: np.ndarray) -> tuple[int, int, np.ndarray]:
    """The two bends, and the height of the fitted line at the start, the bends and the end."""
    n = len(price)
    t = np.arange(n, dtype=float)
    spots = np.unique(np.linspace(2, n - 3, min(BENDS, n - 4)).round().astype(int))
    a, b = (spots[i] for i in np.triu_indices(len(spots), 2))
    grid = np.stack([np.ones((len(a), n)), np.tile(t, (len(a), 1)), np.maximum(t - a[:, None], 0), np.maximum(t - b[:, None], 0)], 2)
    square = np.einsum("kni,knj->kij", grid, grid)
    weights = np.linalg.solve(square, np.einsum("kni,n->ki", grid, price)[..., None])[..., 0]
    errors = ((np.einsum("kni,ki->kn", grid, weights) - price) ** 2).sum(1)
    k = int(errors.argmin())
    line = grid[k] @ weights[k]
    return int(a[k]), int(b[k]), line[[0, a[k], b[k], n - 1]]


def measure(close: np.ndarray, macd: np.ndarray, top: int, low: int, cross: int) -> Stages | None:
    price = np.log(close[top : low + 1])
    if len(price) < 12:
        return None
    a, b, (h0, h1, h2, h3) = fit(price)
    fall = h0 - h3
    if fall <= 0:
        return None
    n = len(price) - 1
    parts = {
        "first": (h0 - h1) / fall, "drift": abs(h1 - h2) / fall, "rest": (b - a) / n, "last": (h2 - h3) / fall,
        "speed": (h2 - h3) / fall / ((n - b) / n),
    }
    half = top + (a + b) // 2
    one = top + int(macd[top : half + 1].argmin())
    two = top + b + int(macd[top + b : cross + 1].argmin())
    first_low, second_low = macd[one], macd[two]
    between = macd[one : two + 1].max()
    below = first_low < 0
    parts["relief"] = float((between - first_low) / -first_low) if below else 0.0
    parts["deeper"] = float(second_low / first_low) if below else 0.0
    marks = {k: grade(v, RULES[k]) for k, v in parts.items()}
    # every stage has to be there, so a panel is as good as its weakest part
    return Stages(top + a, top + b, min(marks[k] for k in ("first", "drift", "rest", "last", "speed")),
                  min(marks["relief"], marks["deeper"]), {k: round(float(v), 2) for k, v in parts.items()})
