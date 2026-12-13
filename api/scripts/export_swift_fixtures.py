"""Write golden test data for the Swift port (mobile/TV2Core) from the Python implementation.

Run from api/:  .venv/Scripts/python.exe scripts/export_swift_fixtures.py
Reads only cached bars (no network) and writes only under mobile/TV2Core/Tests.
The TypeScript transforms have their own script: scripts/export_swift_fixtures.mjs
"""

import json
import sys
from pathlib import Path

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))

from app.repositories.candle_cache_repository import CandleCacheRepository  # noqa: E402
from app.schemas.symbol import CandleSeries  # noqa: E402
from app.services.arithmetic_service import ArithmeticService  # noqa: E402
from app.services.explode_service import ExplodeService  # noqa: E402
from app.services.fractal_service import FractalService, NoFractalError  # noqa: E402
from app.services.indicator_service import IndicatorService  # noqa: E402
from app.tickers import resolve_ticker  # noqa: E402
from app.arithmetic.expression import normalize, parse  # noqa: E402

OUT = API.parent / "mobile" / "TV2Core" / "Tests" / "TV2CoreTests" / "Fixtures"
cache = CandleCacheRepository()
indicators = IndicatorService()


def bars(ticker, interval, last=None):
    loaded = cache.load(resolve_ticker(ticker), interval)
    if loaded is None:
        raise SystemExit(f"No cached {interval} bars for {ticker}")
    candles = loaded[0]
    return candles[-last:] if last else candles


def dump(candles):
    return [c.model_dump() for c in candles]


def write(name, data):
    (OUT / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    print(name, (OUT / f"{name}.json").stat().st_size)


class CachedSymbols:
    """SymbolService stand-in that only reads the cache, trimmed so fixtures stay small."""

    def __init__(self, since):
        self.since = since
        self.used = {}

    def get_candles(self, ticker, interval, force=False):
        candles = [c for c in bars(ticker, interval) if c.time >= self.since]
        self.used.setdefault(interval, {})[resolve_ticker(ticker)] = dump(candles)
        return CandleSeries(
            ticker=ticker, interval=interval, source="cache",
            fetched_at="2026-01-01T00:00:00Z", candles=candles,
        )


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    for name, ticker, interval, last in [
        ("msft_1wk", "MSFT", "1wk", 600),
        ("ttd_1wk", "TTD", "1wk", None),
        ("btc_1d", "BTC-USD", "1d", 700),
        ("ttd_1h", "TTD", "1h", 600),
    ]:
        candles = bars(ticker, interval, last)
        result = indicators.calculate(candles, ["adx", "macd"])
        write(f"indicators_{name}", {"candles": dump(candles), "indicators": [r.model_dump() for r in result]})

    since = 1_672_531_200  # 2023-01-01
    for name, formula, interval in [
        ("ttd_team_1wk", "TTD/TEAM", "1wk"),
        ("basket_1d", "TTD/(AAPL^0.5*TEAM^0.25*MSFT^0.25)", "1d"),
        ("inverse_1mo", "2/TTD*TEAM^-0.5", "1mo"),
        ("ttd_team_4h", "TTD/TEAM", "4h"),
    ]:
        # A shorter span for the intraday formula keeps its fixture small.
        symbols = CachedSymbols(1_764_547_200 if interval == "4h" else since)
        service = ArithmeticService(symbols, cache=None)
        node = parse(normalize(formula))
        try:
            candles, _ = service._compute(node, interval, False)
        except SystemExit as e:
            print("skipped", name, e)
            continue
        result = indicators.calculate(candles, ["adx", "macd"])
        write(
            f"formula_{name}",
            {
                "formula": formula,
                "interval": interval,
                "series": symbols.used,
                "candles": dump(candles),
                "indicators": [r.model_dump() for r in result],
            },
        )

    fractal = FractalService()
    for name, ticker, interval, last in [
        ("msft_1wk", "MSFT", "1wk", 260),
        ("btc_1d", "BTC-USD", "1d", 500),
        ("ttd_1d", "TTD", "1d", 400),
        ("nvda_1wk", "NVDA", "1wk", 200),
        ("short", "TTD", "1wk", 20),
    ]:
        candles = bars(ticker, interval, last)
        try:
            match, error = fractal.find(candles).model_dump(), None
        except NoFractalError as e:
            match, error = None, str(e)
        write(f"fractal_{name}", {"candles": dump(candles), "match": match, "error": error})

    explode = ExplodeService(None, None, indicators)
    for name, symbol, interval, last, visible, variation in [
        ("stock_1wk", "MSFT", "1wk", 80, 12, "realistic"),
        ("stock_1d", "TTD", "1d", 120, 20, "strong"),
        ("stock_4h", "TTD", "4h", 150, 20, "realistic"),
        ("crypto_1d", "BTC-USD", "1d", 90, 10, "maximum"),
        ("stock_3mo", "TTD", "3mo", None, 8, "realistic"),
    ]:
        candles = bars(symbol, interval, last)
        shown = candles[-visible:]
        result = explode.explode_candles(
            symbol, interval, candles, shown[0].time, shown[-1].time, ["adx", "macd"], variation=variation
        )
        write(
            f"explode_{name}",
            {
                "symbol": symbol,
                "interval": interval,
                "from": shown[0].time,
                "to": shown[-1].time,
                "variation": variation,
                "candles": dump(candles),
                "scenarios": [s.model_dump() for s in result.scenarios],
            },
        )


if __name__ == "__main__":
    main()
