# Pattern rules

A pattern is a possible market reversal seen in three panels at once: price, MACD, and ADX with DI. Each panel has its
own named shape. When all three shapes of a pattern appear together, that is a match of interest and it gets a score.

| Where | What is in it |
| --- | --- |
| `images/` | Screenshots of the overall pattern, with all three panels |
| `images_labeled/` | The same screenshots with the patterns, nested ones included, drawn on them and explained |
| `price_action/` | Price shapes, one file per label |
| `macd/` | MACD shapes, one file per label |
| `adx_di/` | ADX and DI shapes, one file per label, such as `shoe` |
| `patterns.json` | Which three shapes make up each pattern, and its examples |
| `SHAPES.md`, `shapes.py` | How any box on a chart gets a shape name, such as mountain, W bottom or valley |

A shape file holds the real numbers for the dates in the screenshot, taken from the app, not read off the picture.

## Adding a screenshot

The screenshot should show the ratio or ticker, the timeframe and the dates, and where the reversal is.
With the API running:

```
python3 add_pattern.py reversal_1 shot.png "TTD/(RKLB^0.5*APP^0.5)" 1wk 2024-04-29 2026-12-07 --price price_1 --macd macd_1 --adx shoe
```

Use a label again to add another example of the same shape.

## Screenshots that need care

- **Two charts side by side** become one image per chart, named `<a>_to_<b>_<timeframe>.png`.
- **The same stretch on two timeframes** is split at matching turns on both (dates within a few days), so the pieces can be compared.
- **Made-up bars** (exploded from a higher timeframe) get `"made_up": true` in `images.json`. They are drawn and named,
  but left out of the traced shape files and the app's references.

## The turn_up pattern

| Panel | Label | Shape |
| --- | --- | --- |
| Price | `fall_and_turn` | A long steady fall, a low, then the start of a turn up |
| MACD | `bowl` | Deep below zero, then climbing back with MACD above its signal |
| ADX and DI | `hump_and_cross` | ADX humps while -DI is above +DI, then +DI crosses above -DI |

`trace_images.py` reads the lines out of the screenshots by colour (panel positions are in `images.json`) and writes the
three shape files. `reversal.py` is the formula measured from them, with every threshold in `Rules`.

`label_images.py` draws the patterns on the screenshots. `nested.py` looks for tops at several distances before each
cross, so a smaller pattern is found inside a bigger one. "Held" and "failed" there use the bars after the cross.

## How good it is (December 17, 2026)

It finds 9 of the 10 screenshots; XRP misses the price minimum by one point (49, needs 50). It is **not** yet a reversal
signal. Over all 210 pairs of the 15 scan tickers it matched about a third of all +DI crosses, and after a match the
price was higher 26 bars later 50% of the time on 1W (1,044 matches) and 48% on 1D (6,139), no better than other crosses.

## In the app

The Shapes page runs these rules on every 1-over-1 and 1-over-2 ratio of the stocks picked there, on 1D, 2D, 3D, 1W and 2W.
The rules live in `api/app/shapes/`; `reversal.py` and `shapes.py` here only pass them on, so there is one set.

| File in `api/app/shapes/` | What it does |
| --- | --- |
| `finder.py` | Finds the pattern a chart shows now, and cuts it into the first mountain (climb and first drop in one), the hold, the second drop, MACD and ADX pieces and numbered legs |
| `likeness.py` | How much it looks like each labeled screenshot from the top on: MACD and ADX/DI count 40% each, price 20%. Half of price is whether its boxes have the same swings. 40% of each panel is its traits (climb width and height, fall depth and length, where each child box sits, MACD steepness and double bottoms, ADX and -DI in A1, +DI at the end), and each panel is multiplied by how well its child boxes agree in length and height: they must be in proportion on both charts, and each MACD and ADX child must be the same shape as its partner (a ramp is no twin hills; one swing apart counts half). It is lower when one chart has many more bars from the climb to the end than the other. `reasons` words the hover, most telling first |
| `compare.py` | Finds the pattern again when an opened chart is put on another timeframe |
| `examples.py` | The screenshots' ratios (`FORMULAS`), to draw them from real prices on other timeframes |
| `rating.py` | The bottom rating: 40% the rules, 40% the likeness, 20% the right shapes, and a tenth off while still forming |
| `stocks.py` | The stock buttons. Give one an `unavailable` reason to grey it out |

After adding or re-marking a screenshot, put its ratio in `FORMULAS` (`examples.py`), then run `build_references.py`, then `check_ratings.py`, with the API's Python.
The second writes how past patterns of each rating turned out. So far a high rating has **not** meant that price goes up
more often: it says how much a chart looks like the labeled ones, no more.
