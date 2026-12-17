"""Multivariate dynamic time warping: all three lines share one alignment."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

REFERENCE_PATH = Path(__file__).with_name("reference_pattern.json")


def resample(lines: np.ndarray, points: int) -> np.ndarray:
    """(channels, bars) to (points, channels)."""
    n = lines.shape[1]
    at = np.linspace(0, n - 1, points)
    return np.stack([np.interp(at, np.arange(n), line) for line in lines], axis=1)


def normalise(lines: np.ndarray, base: float, prominence: float) -> np.ndarray:
    """One baseline and one amplitude for every line, so gaps and crossovers between them survive."""
    return (lines - base) / prominence


@lru_cache(maxsize=1)
def reference_lines() -> np.ndarray:
    data = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    at = np.linspace(0, 1, 200)
    lines = np.stack([np.interp(at, data["t"], data[key]) for key in ("adx", "plus_di", "minus_di")])
    return shape_of(lines)


def shape_of(lines: np.ndarray) -> np.ndarray:
    """Normalise a window (ADX, +DI, -DI) by its own ADX peak and the valley before it."""
    adx = lines[0]
    peak = int(np.argmax(adx))
    base = float(adx[: peak + 1].min())
    return normalise(lines, base, max(float(adx[peak]) - base, 1e-9))


def distance(a: np.ndarray, b: np.ndarray, weights: np.ndarray, warp: float, open_end: bool) -> float:
    """Average weighted distance along the best alignment of two (points, channels) shapes.

    The path may leave the diagonal by at most `warp`, so a lone mountain can't be stretched into a shoe.
    With `open_end`, `a` is unfinished and may match only the first part of `b`.
    """
    n = len(a)
    band = max(1, round(warp * n))
    cost = np.sqrt((((a[:, None] - b[None]) ** 2) * weights).sum(axis=2)).tolist()
    inf = float("inf")
    previous = [(0.0, 0)] + [(inf, 0)] * n
    for i in range(1, n + 1):
        row = [(inf, 0)] * (n + 1)
        for j in range(max(1, i - band), min(n, i + band) + 1):
            total, steps = min(previous[j - 1], previous[j], row[j - 1])
            row[j] = (total + cost[i - 1][j - 1], steps + 1)
        previous = row
    ends = previous[n - band :] if open_end else previous[-1:]
    return min(total / steps for total, steps in ends if steps)
