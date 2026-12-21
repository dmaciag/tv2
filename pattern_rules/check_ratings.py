"""What price did after past patterns of each rating. Writes api/app/shapes/record.json, shown on the Shapes page.

For every pair and 1-over-2 ratio of the tickers below, on every timeframe, each confirmed pattern is rated on the bar it
was known, with nothing later, and price is looked at AFTER bars on. "Usual" is how often price was higher that many bars
on from any bar of the same charts. Ratios share tickers, so the counts are far from independent.

Run it with the API's Python (about a minute):  ../api/venv/bin/python check_ratings.py
"""

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np

from build_references import prices

from app.patterns.ratios import ratio_bars, ratios
from app.shapes import finder
from app.shapes.bars import SHAPE_TIMEFRAMES, chart, timeframe_bars
from app.shapes.likeness import box, references
from app.shapes.names import yellow_box_fits
from app.shapes.rating import FILE, WORDS, rate, word
from app.shapes.reversal import crosses

TICKERS = ["GTLB", "TEAM", "TTD", "NVDA", "RKLB", "PLTR", "APP", "HOOD", "TSLA", "AAPL", "ORCL", "META", "AMZN", "NFLX", "MSFT"]
AFTER = 26


def start() -> None:
    global daily
    daily = prices(TICKERS)


def check(ratio: str) -> list[tuple]:
    out, known = [], references()
    for timeframe in SHAPE_TIMEFRAMES:
        c = chart(timeframe_bars(ratio_bars(daily, ratio), timeframe))
        if c is None:
            continue
        close, *_, green, red = c.lines
        later = close[c.ready + AFTER :] > close[c.ready : -AFTER]
        for x in crosses(green, red, finder.RULES.confirm):
            seen = x + finder.RULES.confirm
            if x <= c.ready or seen + AFTER >= len(close):
                continue
            m = finder.widest(c, x)
            if m:
                climb = finder.climb_start(close, m)
                _, likeness, _ = known.closest(box(c.lines, m.top, x, finder.pieces(c, m)))
                fits = sum(yellow_box_fits(c, (climb, x), (m.top, x), (m.top, x)).values())
                held = close[seen : seen + AFTER + 1].min() > close[m.low]
                out.append((rate(m.score, likeness, fits, "confirmed"), close[seen + AFTER] > close[seen], later.mean(), held))
    return out


def main() -> None:
    with ProcessPoolExecutor(initializer=start) as pool:
        rows = [r for found in pool.map(check, ratios(TICKERS, 2), chunksize=8) for r in found]
    words = np.array([word(r[0]) for r in rows])
    values = np.array([r[1:] for r in rows], float)
    table = []
    for _, name in WORDS:
        part = values[words == name]
        if len(part):
            up, usual, held = (round(100 * v) for v in part.mean(axis=0))
            table.append({"word": name, "count": len(part), "up": up, "usual": usual, "held": held})
            print(table[-1])
    FILE.write_text(json.dumps({"after": AFTER, "checked": date.today().isoformat(), "ratings": table}))


if __name__ == "__main__":
    main()
