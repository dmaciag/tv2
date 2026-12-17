from collections.abc import Callable

import numpy as np

from app.arithmetic.expression import Node

FIELDS = ("open", "high", "low", "close", "adj_close")


def formula_bars(node: Node, column: Callable[[str], dict[str, np.ndarray]]) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """The formula's own bars, and which of them are usable.

    `column` gives one field ("open", "high", ...) of every ticker, on the same days.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        bars = {field: node.value_of(column(field)) for field in FIELDS}
    prices = [bars["high"], bars["low"], bars["open"], bars["close"]]
    bars["high"] = np.fmax.reduce(prices)
    bars["low"] = np.fmin.reduce(prices)
    usable = np.logical_and.reduce([np.isfinite(bars[field]) for field in FIELDS])
    return bars, usable
