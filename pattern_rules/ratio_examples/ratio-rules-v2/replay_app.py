"""Run from the checkout using the API environment. No network required."""

from pathlib import Path
import sys

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "api"))
from app.services.session_match import candidates, reference, chart


def load(file):
    frame = pd.read_csv(HERE / file, index_col=0, parse_dates=True)
    frame.index = [int(t.timestamp()) for t in frame.index]
    return frame.to_dict()


if __name__ == "__main__":
    weekly = load("weekly.csv")
    historical = reference(load("sessions.csv"), "SNDK", ("RKLB",))
    if historical is None:
        raise RuntimeError("Reference failed the reversal or shape screen")
    hits = list(candidates(weekly, "TTD", ("GTLB", "DUOL"), [historical], max(weekly["TTD"])))
    if len(hits) != 1:
        raise RuntimeError("Expected one five-swing match")
    row, current, history = hits[0]
    pair = chart(*hits[0])
    rows = []
    for side, shape in [(pair.historical, history), (pair.current, current)]:

        def date(i):
            return pd.to_datetime(side.times[i], unit="s").date()

        rows.append(
            dict(
                ratio=side.name,
                timeframe=side.timeframe,
                start=date(0),
                end=date(-1),
                attempt=date(side.rejection),
                confirmed=date(side.rejection + 1),
                elapsed=shape.vector[0],
                gap_closed=shape.vector[1],
                aligned_macd_error=row.macd_error,
                price_rmse=row.price_error,
                price_r=row.price_r,
                rejection_error=row.rejection_error,
                formation="FIVE_SWING_MATCH",
                strict_weekly_match=row.strict_match,
            )
        )
    pd.DataFrame(rows).to_csv(HERE / "app-results.csv", index=False)
