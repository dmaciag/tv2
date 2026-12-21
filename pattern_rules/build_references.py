"""Write every labeled screenshot for the Shapes page: its yellow box to references.json, to compare with, and its lines
and boxes to reference_charts.json, to draw. Both go to api/app/shapes/.

Run it with the API's Python after changing images.json:  ../api/venv/bin/python build_references.py
"""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from label_images import flatten, pieces
from nested import Chart, search
from shapes import shape  # puts the API on the path  # noqa: F401

from app.arithmetic.expression import parse
from app.patterns.ratios import ratio_bars, ratios
from app.services.shoe_scan_service import _daily_prices
from app.shapes import finder
from app.shapes.bars import SHAPE_TIMEFRAMES, chart, timeframe_bars
from app.shapes.examples import FILE as CHARTS
from app.shapes.finder import Piece
from app.shapes.likeness import FILE, PANELS, References, box
from app.schemas.symbol import CandleSeries

HERE = Path(__file__).parent
PRICES = HERE.parent / "api" / "json_data"
# Screenshots without a readable MACD: their box is taken from the real prices instead. (formula, timeframe)
FROM_PRICES = {"ttd_to_rklb_app_1w.png": ("TTD/(RKLB^0.5*APP^0.5)", "1wk")}
TICKERS = ("TTD", "APP", "RKLB", "NVDA", "PLTR", "TEAM", "CHGG", "AAPL", "TSLA", "XRP-USD")


def prices(tickers):
    folder = {t: json.loads((PRICES / t / "1d.json").read_text()) for t in tickers}
    return _daily_prices({t: CandleSeries(ticker=t, interval="1d", source="cache", fetched_at=d["fetched_at"], candles=d["candles"]) for t, d in folder.items()})


def title(name: str) -> tuple[str, str]:
    """xrp_to_ttd_aaoi_10_90_2d.png is XRP/TTD·AAOI (10/90), 2D."""
    above, below = name[:-4].split("_to_")
    *below, timeframe = below.split("_")
    weights = [w for w in below if w.isdigit()]
    words = "·".join(w.upper() for w in below if not w.isdigit())
    return f"{above.upper().replace('_', '·')}/{words}" + (f" ({'/'.join(weights)})" if weights else ""), timeframe.upper()


def from_prices(name: str, spec: dict):
    formula, timeframe = FROM_PRICES[name]
    bars = timeframe_bars(ratio_bars(prices(parse(formula).tickers()), formula), timeframe)
    c = chart(bars)
    x0, d0, x1, d1 = spec["ticks"]
    a, b = (date.fromisoformat(d).toordinal() for d in (d0, d1))
    def at(x):
        day = date.fromordinal(round(a + (x - x0) / (x1 - x0) * (b - a)))
        return int(np.abs(bars.index.to_numpy() - datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()).argmin())
    whole = next(leg for leg in spec["legs"] if leg.get("solid"))["price"]
    climb = next(leg for leg in spec["legs"] if leg["name"] == "climb")["price"]
    times = bars.index.to_numpy()
    return c.lines, at(climb[0]), at(climb[1]), at(whole[1]), times, marked(spec, at), c.ready


def times(c: Chart) -> np.ndarray:
    """When each bar was, in Unix seconds, from the two dates read off the picture."""
    x0, d0, x1, d1 = c.spec["ticks"]
    a, b = (datetime.fromisoformat(d).replace(tzinfo=UTC).timestamp() for d in (d0, d1))
    return (a + (c.xs - x0) / (x1 - x0) * (b - a)).round().astype(int)


def marked(spec: dict, at) -> list[Piece]:
    """The children marked by hand, under the names the app gives its own."""
    out = []
    for leg in spec.get("legs", []):
        name = leg.get("name", "").strip()
        if name[:1] in "MA" and name[1:].isdigit():
            panel = "macd" if name[0] == "M" else "adx"
            out.append(Piece(panel, name, *map(at, leg[panel])))
        elif "adx" in leg and "price" not in leg and "macd" not in leg:
            out.append(Piece("adx", name, *map(at, leg["adx"])))
        elif "price" in leg and not leg.get("solid") and name != "climb":
            out.append(Piece("price", leg["words"], *map(at, leg["price"])))
    return out


def boxes(lines, climb: int, top: int, end: int, hand: list[Piece], ready: int) -> list[Piece]:
    """The yellow box of each panel and its children: the hand marks, and the app's own where a panel has none."""
    low = top + int(lines[0][top : end + 1].argmin())
    auto = finder.pieces(finder.Chart(lines, 0), finder.Match(top, low, end, end, 0, 0, 0, 0, {}))
    out = []
    for panel in PANELS:
        own = [p for p in auto if p.panel == panel and p.name != "1"]
        children = [p for p in hand if p.panel == panel]
        if panel == "price":
            if children and max(p.end for p in children) < low - 3 and "second drop" not in [p.name for p in children]:
                children.append(Piece(panel, "second drop", max(p.end for p in children), low))  # on some only the start was marked
            # The climb and the first drop were marked apart on most, but they are one shape: the first mountain.
            children = [
                Piece(panel, finder.MOUNTAIN, climb, p.end) if p.name in ("first drop", finder.MOUNTAIN) and climb < top else p
                for p in children or own
            ]
        elif ready:  # MACD and ADX take some bars to start, and nothing can be marked before that
            children = [Piece(p.panel, p.name, max(p.start, ready), p.end) for p in children if p.end > ready + 2]
        # A mark can begin before the top; the yellow box then begins there too.
        children = sorted(children or own, key=lambda p: p.start)
        first = climb if panel == "price" else min([top, *(p.start for p in children)])
        out += [Piece(panel, "1", first, end), *children]
    return out


def yellow(name: str, spec: dict):
    """The lines, the bars where the climb, the fall and the box's end are, when each bar was, and the boxes drawn by hand."""
    if name in FROM_PRICES:
        return from_prices(name, spec)
    c = Chart(name, spec)
    roots, _ = search(c)
    rows = flatten(roots, len(spec.get("legs", [])))
    if "keep" in spec:
        rows = [(spec["keep"][k][0], depth, f) for k, depth, f in rows if k in spec["keep"]]
    found = {(panel, box): (a, b) for panel, box, a, b in pieces(c, rows)}
    climb, end = found["price", "1"]
    top = found["macd", "1"][0]
    if climb >= top and climb > 0:  # none was marked by hand, so look for one as the app does
        low = top + int(c.lines[0][top : end + 1].argmin())
        climb = finder.climb_start(c.lines[0], finder.Match(top, low, end, end, 0, 0, 0, 0, {}))
    at = lambda x: int(np.abs(c.xs - x).argmin())
    return c.lines, climb, top, end, times(c), marked(spec, at), c.ready


def random_boxes(count: int = 1500):
    """Stretches of real charts picked blindly, as long as the patterns are."""
    rng = np.random.default_rng(7)
    daily = prices(TICKERS)
    names = list(ratios(list(TICKERS)))
    out = []
    while len(out) < count:
        bars = timeframe_bars(ratio_bars(daily, names[rng.integers(len(names))]), SHAPE_TIMEFRAMES[rng.integers(5)])
        c = chart(bars)
        if c is None:
            continue
        for _ in range(5):
            length = int(rng.integers(20, 200))
            if len(bars) - c.ready <= length + 1:
                continue
            top = int(rng.integers(c.ready, len(bars) - length - 1))
            if c.lines[1][top : top + length].min() < 0:
                out.append(box(c.lines, top, top + length))
    return out


def main() -> None:
    items, charts = [], {}
    for name, spec in json.loads((HERE / "images.json").read_text()).items():
        if spec.get("made_up"):
            continue
        lines, climb, top, end, when, hand, ready = yellow(name, spec)
        drawn = boxes(lines, climb, top, end, hand, min(ready, top))
        b = box(lines, top, end, drawn)
        words, timeframe = title(name)
        items.append({
            "image": name, "title": words, "timeframe": timeframe, "bars": b.bars,
            "price": b.price.round(4).tolist(),
            "macd": b.macd.round(4).tolist(), "adx": b.adx.round(4).tolist(),
            "swings": b.swings, "first_drop": None if b.first_drop is None else round(b.first_drop, 3),
            "traits": b.traits,
            "shapes": b.shapes,
        })  # fmt: skip
        a, z = 0, len(when)
        charts[name] = {
            "start": int(when[climb]),
            "top": int(when[top]), "end": int(when[end]),
            "times": when[a:z].tolist(),
            # A screenshot's price has no scale that could be read, so each starts at 100.
            "lines": [
                [None if i and bar < min(ready, top) else float(f"{v:.5g}") for bar, v in enumerate(100 * line / lines[0][a] if i == 0 else line) if a <= bar < z]
                for i, line in enumerate(lines)
            ],
            "pieces": [[p.panel, p.name, p.start - a, min(p.end, z - 1) - a] for p in drawn],
        }
        print(words, timeframe, "climb" if climb < top else "no climb", end - top, "bars")
    known = References({"references": items, "unrelated": [1, 1, 1]})
    unrelated = np.median(np.concatenate([known.distances(b) for b in random_boxes()]), axis=0)
    FILE.write_text(json.dumps({"unrelated": unrelated.round(5).tolist(), "references": items}))
    CHARTS.write_text(json.dumps(charts))
    print("unrelated", dict(zip(PANELS, unrelated.round(3))))


if __name__ == "__main__":
    main()
