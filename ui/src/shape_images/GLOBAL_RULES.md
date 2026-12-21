# Global rules: timing selection logic

These hold for every shape. Their numbers are in `global_rules.json`; a shape can override any of them in its own
`shape.json` under `"rules"`, using the same keys.

Matching happens in three steps: first the **time range** of each chart is fixed, then the **timeframes** to compare
at, and only then is anything compared. The range and the example are compared whole, never by sliding a window over
the chart.

## 1. Time range: which bars are looked at

Fixed before any matching, the same way on every timeframe.

**Historical** (the box ticked): the start of the chart, up to the bottom before the boom.

- It starts at the **first bar** of the ratio, after the 34 bars MACD needs to settle. A ratio starts when its
  youngest ticker does.
- It ends at the **bottom before the boom**: of all the lows from bar `first_bottom` (64) on, the one with the biggest
  rise after it (the highest later high divided by that low). Then a few bars of the turn up are kept:
  `turn_share` (5%) of the bars before the bottom, at least `min_turn` (3), and never into the boom.
- The **boom** is the first close after the bottom above every high before it. The boom and everything after it are
  ignored.
- A chart with no boom yet is left out: a decline still going on today is not history.

Example: TSLA/CHGG runs from Nov 2013 to just after its May 2019 low, on every timeframe. The 2016 double from a
smaller low does not count, because the 2019 low has the far bigger rise after it.

**Not historical** (the box unticked): the **whole chart**, from the first bar (after MACD's warm-up) to today. Every
part weighs the same. A big rise on the left or a small drop at the end is only a small part of the picture, not the
pattern.

**Anchoring.** To look at an old chart's early moves, divide it by a basket that includes a ticker that only started
shortly before the moves, e.g. XRP/(TTD^0.5·AAOI^0.5): TTD, listed in Sept 2016, makes the ratio begin there.

## 2. Timeframe: denoised and granular

Each shape example is kept at two timeframes:

- **denoised**: its higher timeframe, the one in its `timeframe`, about a hundred bars (TSLA/CHGG: 3W, 101 bars)
- **granular**: a lower one, if `granular` names it (TSLA/CHGG: 1W, 304 bars)

A ratio is compared to an example only at timeframes whose range has about as many bars as the example's: within
`bar_factor` (1.6×) either way. The best of those is the ratio's match at that level. So each ratio gets up to two
rows per shape: one denoised, one granular. Too-coarse timeframes, where fewer than 30 bars are left after the
warm-up, are skipped.

## 3. Likeness

On log price, so every part of the chart weighs the same whatever the price was then:

- **Price**: correlation of the two ranges, each squeezed to 48 points. This is the line of best fit.
- **MACD**: the same, on MACD(12, 26) of log price. This is what tells the timeframes apart: a timeframe too low
  for the shape is noise on MACD.
- **Rough**: bar-to-bar noise against the range's height (times the square root of its bars), the smaller divided
  by the larger. A shape and a calmer copy of it are alike, but not the same.

**Similarity = price × MACD × rough^`rough_power` (0.6).**

Calibration: TSLA/CHGG (historical) against TTD/HOOD (today) is about **70% on 3W** (price 0.96, MACD 0.94, the
right side calmer) and only about 60% on the granular 1W, so it is a denoised match and not a granular one.
Unrelated ratios score at most about 50%.

Child shapes and the names of the swings are reported, but are not part of the similarity.

## Self-check

Each example must find itself: the time range picked on its own chart, at its own timeframe, must cover at least
half its bars. The page shows this under each shape, from `GET /api/shape-recognition/self-check`.
