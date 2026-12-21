# Test high side then low

Rules read from the example charts in this folder. Lines and boxes on them are hand-drawn; `3-clean.png`
shows the same charts with nothing drawn on them.

Examples: XRPUSD/(TTD^0.33·TSLA^0.33·AAOI^0.34) 1D, and TTD/(TSLA^0.5·NVDA^0.5) 3W.

## How it is matched

`shape.json` holds the two example stretches and where their child shapes meet. A ratio matches at two levels,
on price and on MACD: the whole shape, and its child shapes (price: high side → low side; MACD: first mountain →
second mountain). Each level is also named from its swings, and the names are compared with the example's.

## Whole shape (parent)

A top that is held on a "high side", a long, gentle fall of lower highs, and then a steep fall to the
low. The shape ends at that low.

## Price

1. **Top**: the shape starts at the top, usually right after a quick climb into it.
2. **High side**: a long, shallow fall from the top, bars drifting lower in a tight band, with lower
   highs. It takes most of the shape's width, roughly the first half to two thirds.
3. **Low side**: the fall steepens sharply into the low. It is much steeper than the high side and
   falls much further, in far less time.
4. **End**: the shape ends at the low, often a long wick or a double bottom. A turn up after it is
   not part of the shape.

On a log axis the steep fall is at least about as deep as the whole high side.

## MACD (child shapes)

- **The whole setup is below the zero line.** MACD and its signal line stay under zero from start to
  end.
- **First mountain**: from a low, MACD climbs sharply to the highest peak of the shape. This happens as
  price makes its top.
- **High side**: MACD drifts down and sideways from that peak with small bumps, matching price's
  gentle fall.
- **Second mountain**: a rise to a second peak that is lower than the first (a lower high).
- **Low**: MACD falls from the second peak to the shape's lowest trough, lower than the low before the
  second mountain (a lower low), as price makes its steep fall.
- MACD then turns up, crossing above its signal line, as price makes its low.

In short, on MACD: higher peak, then a lower peak, then the lowest low, all below zero.

## ADX / DI

- −DI is above +DI through the steep fall.
- ADX is low through the high side and rises during the steep fall (clearest on the 3W example).
