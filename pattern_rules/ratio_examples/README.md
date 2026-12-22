# Ratio examples: the historical ratio match

See [ratio-rules-v2](ratio-rules-v2/README.md) for the additional five-swing match on 8H sessions against a 1W target. The weekly grid described below remains available.

The Recognize page compares current ratios with historical ones. The rules are the numbered specification in
[TSLA_CHGG_3W_TTD_NVDA_5W.txt](TSLA_CHGG_3W_TTD_NVDA_5W/TSLA_CHGG_3W_TTD_NVDA_5W.txt). The API implements them
exactly and reproduces its worked numbers: TTD/NVDA 5W against TSLA/CHGG 3W gives E = 0.094488, and the forward
winner is 4W/2W at 0.091066.

## On the page

- **Historical (left)**: pick two or more tickers. Each one over one or two of the others is a reference, in both
  orientations, if it formed a direction and then reversed it (section 3).
- **Current (right)**: each numerator over one or two of the denominators is a target, over its full history.
- **The grid**: one row per current ratio and historical ratio, at the pair of bar sizes with the lowest mean
  error E, for the three closest historical ratios of each current one. Double-click a row, or press Open, to see
  the historical chart on the left and the current one on the right. Each shows log price above MACD, the three
  windows and the six events.

## In the API

| Service (`api/app/services/`) | Spec sections | What it does |
| --- | --- | --- |
| `ratio_math_service.py` | 1, 2, 4, 5, 6 | Weekly closes keyed by Monday, ratios of baskets, line fits, aggregation, seeded EMA and MACD, peaks, the 201-point grid, RMSE and correlation |
| `market_direction_service.py` | 2, 3 | Bear or bull: the dominant leg test, and the turn a reference must reverse |
| `time_selection_service.py` | 3, 4 | The current side keeps its full history. The historical side is frozen at its turn. Both are grouped into 1 to 8 week bars, forward and end aligned |
| `pattern_recognition_service.py` | 5, 7, 8 | The events p, i, j, m, c, l; the price, MACD, level and timing errors; the 8 × 8 ranking; the price gate and the strict decision; the run |

Routes: `GET /api/ratio-match/options`, `POST /api/ratio-match/run` (streamed), `POST /api/ratio-match/pair`.
Tests: `api/tests/test_ratio_match.py`.

E is a distance, not a percentage: lower is closer. A strict MATCH needs price error ≤ 0.12, price r ≥ 0.90 and
complete MACD sequences with crossovers on both sides, at the same pair of bar sizes.
