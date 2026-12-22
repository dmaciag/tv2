# Shoe

A shoe is a shape in ADX with DI, found by the Shoes page. Its parts, in order:

1. **Climb**: ADX climbs sharply from a valley.
2. **Top**: ADX makes a rounded first top above 65.
3. **Drop**: ADX falls back from the top.
4. **Plateau**: ADX holds about level, about twice as long as the top.
5. **Taper**: ADX falls off the plateau.

**-DI** follows ADX from just underneath. **+DI** stays far below both.

A shoe is recognized by formulas on ADX, +DI and -DI alone; no images are needed. The formulas live in the API, and
this page explains them.

| File | What it does |
| --- | --- |
| `api/app/patterns/engine.py` | `ShoeDetector`: finds and scores shoes in ADX, +DI and -DI |
| `api/app/patterns/config.py` | Every threshold and weight. Edited from the chart, or with `PUT /api/patterns/config` |
| `api/app/patterns/dtw.py`, `reference_pattern.json` | The reference shoe as numbers (ADX, +DI, -DI by bar), compared using dynamic time warping. It counts for 5% of the score |
| `api/app/patterns/ratios.py` | The ratios searched and the bars for each timeframe |
| `api/app/services/shoe_scan_service.py` | The Shoes page run, spread over worker processes |

## How a shoe is found

Heights are measured as a share of the first climb: 0 is the valley ADX rose from, and 1 is the first peak.
Scores run from 0 to 100.

1. **Candidates.** Each local high of ADX is a possible first peak. Its climb may have begun at one of several
   valleys before it. For each peak and valley, every bar after the peak is tried as the end of the shoe.
   A candidate is judged only on the bars up to its end, so it is dated on the first bar it could have been seen.
2. **Limits.**
   - A shoe is 24 to 260 bars long.
   - The climb must gain at least 12 ADX points.
   - A shoe ends where something else begins: a new high above 1.1, a fall well below the valley, or a rebound
     once spent.
3. **Requirements.**
   - **Top:** ADX goes above 65, and the top lasts at least 4 bars above 0.8.
   - **Drop:** ADX falls at least 0.1 from the top before the plateau.
   - **Plateau:** the average ADX on it is above 45. It stays inside a band 0.2 high, at an average height of at
     least 0.45. It is 1.2 to 4.5 lengths of the top, ideally 2.
   - **DI:** -DI is above +DI on most bars from the top to the end of the plateau. +DI is under 0.7 of -DI.
4. **Scores**, each with a minimum:

   | Part | What it judges | Weight | Minimum |
   | --- | --- | --- | --- |
   | Climb | Speed, in ADX points per bar, and how short the climb is | 0.12 | 26 |
   | Top | Roundness: how long the tip above 0.95 lasts | 0.14 | 28 |
   | Hold | How long ADX stays above 45, and how far above -DI | 0.20 | 58 |
   | Plateau | Height, length, slope and noise | 0.20 | 50 |
   | Smoothness | How smooth ADX is: wiggles, bends, reversals | 0.10 | 45 |
   | DI | -DI just under ADX, +DI far below | 0.14 | 55 |
   | Taper | How cleanly ADX falls off the plateau | 0.05 | |
   | Reference | DTW likeness to the reference shoe, and to shoes you accepted | 0.05 | 25 |

   The **overall** score is the weighted average of these. It must be at least **65**.
5. **Status.**
   - **Completed:** ADX has fallen 25% below the plateau's height.
   - **Developing:** it has not fallen that far yet. A developing shoe is only reported when it reaches the last bar.
6. **Overlaps.** If two shoes share more than 35% of their bars, only the stronger one is kept.

## The Shoes page run

Every ticker picked is put over every basket of one to three of the others:
TTD/APP, TTD/(APP^0.5·RKLB^0.5), TTD/(APP^0.33·RKLB^0.33·NVDA^0.33), and so on.
Each ratio is searched on **1D**, and on **1W** made from its daily bars. Its latest shoe on each timeframe is
reported, with its score, status and dates. Ratios already searched without a shoe are passed over on the next run,
until the prices or the settings change.
