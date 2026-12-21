"""The labeled screenshots as charts that can be drawn, read by pattern_rules/build_references.py."""

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from app.shapes.finder import Chart, Piece

FILE = Path(__file__).parent / "reference_charts.json"

# The ratios in the screenshots, to draw them on other timeframes from real prices.
FORMULAS = {
    "app_to_chgg_1w.png": "APP/CHGG",
    "app_to_chgg_2d.png": "APP/CHGG",
    "app_to_mrna_2d.png": "APP/MRNA",
    "app_to_xyz_2d.png": "APP/XYZ",
    "doge_to_xrp_2d.png": "DOGE-USD/XRP-USD",
    "ftm_to_usd_2d.png": "WFTM-USD",
    "matic_to_btc_3d.png": "MATIC-USD/BTC-USD",
    "nvda_to_chgg_3d.png": "NVDA/CHGG",
    "nvda_to_fvrr_1w.png": "NVDA/FVRR",
    "nvda_to_tsla_1w.png": "NVDA/TSLA",
    "rklb_sndk_to_ttd_2h.png": "(RKLB^0.5*SNDK^0.5)/TTD",
    "sndk_to_rklb_4h.png": "SNDK/RKLB",
    "tsla_to_chgg_1w.png": "TSLA/CHGG",
    "tsla_to_chgg_2w.png": "TSLA/CHGG",
    "tsla_to_nvda_6h.png": "TSLA/NVDA",
    "ttd_to_rklb_app_1w.png": "TTD/(RKLB^0.5*APP^0.5)",
    "xrp_to_aaoi_ttd_1d.png": "XRP-USD/(AAOI^0.5*TTD^0.5)",
    "xrp_to_eth_1d.png": "XRP-USD/ETH-USD",
    "xrp_to_eth_2d.png": "XRP-USD/ETH-USD",
    "xrp_to_ttd_2d.png": "XRP-USD/TTD",
    "xrp_to_ttd_aaoi_10_90_2d.png": "XRP-USD/(TTD^0.1*AAOI^0.9)",
    "xrp_to_ttd_aaoi_50_50_2d.png": "XRP-USD/(TTD^0.5*AAOI^0.5)",
}


@lru_cache
def _all() -> dict:
    return json.loads(FILE.read_text())


def example(image: str) -> tuple[pd.DataFrame, Chart, list[Piece]]:
    """Its bars, lines and boxes. Only closes could be read, so a bar runs from the close before it to its own."""
    data = _all()[image]
    lines = [np.array(line, float) for line in data["lines"]]
    close = lines[0]
    opened = np.concatenate([close[:1], close[:-1]])
    bars = pd.DataFrame(
        {"open": opened, "high": np.maximum(opened, close), "low": np.minimum(opened, close), "close": close},
        index=data["times"],
    )
    return bars, Chart(lines, 0), [Piece(*p) for p in data["pieces"]]


def span(image: str) -> tuple[int, int]:
    """When its top and its end were, Unix seconds."""
    data = _all()[image]
    return data["top"], data["end"]


def began(image: str) -> int:
    """When its climb began, Unix seconds."""
    return _all()[image]["start"]
