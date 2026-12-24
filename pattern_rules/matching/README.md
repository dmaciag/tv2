# Matching (Superchart)

A global button on the Superchart tab, left of **Show saved views**, on by default. While it is on, the open charts
are compared with each other and the shapes they have in common are boxed, one color and letter per shape, on every
chart that has it. A strip under the button bar says, for each shape, which charts have it, which do not, and why the
members are alike.

No shape is named in advance. The rule does not look for a drop, a shoe or a double top. It breaks every series into
the same parts and looks for parts that agree across charts.

Code: `api/app/services/chart_matching_service.py`, endpoint `POST /api/chart-matching`.
Tests: `api/tests/test_chart_matching.py`.

## Series

Each chart contributes up to four series, over the bars on screen only (pan or zoom and it matches again):

| Series | Drawn on |
|---|---|
| Price, natural log of the close | price pane |
| MACD line | MACD pane |
| ADX | ADX pane |
| +DI − −DI | ADX pane |

A series with fewer than 30 finite bars on screen is left out. Indicator warm-up bars are dropped. Series are only
compared with the same series on another chart: price with price, MACD with MACD.

## Order: children first, then the parent

A parent never matches on its own outline. Its children are composed and matched first, child for child; only a
parent whose children match is compared as a whole. Every parent box is drawn with its children boxed inside it.

## 1. Parents

- **Price, ADX, +DI − −DI: legs.** The Recognize splitter (`hierarchical_shape_service.children`) cuts the series at
  counter-moves of 18% of its range on screen. Each leg is a **rise**, a **fall**, or **flat** when its net move is
  under 10% of the range; neighbours with one label merge. A parent is a run of 2 to 4 legs.
- **MACD: mountains.** From one major MACD low (prominence of at least 25% of the MACD's range on screen) to the
  next. The last mountain runs to the right edge. A parent is a run of 1 to 3 mountains.

A parent must cover at least 15% of the bars on screen.

## 2. Children

Inside each leg or mountain, its turns are found by its own range: a peak or trough with a prominence of 15% of
the piece's range. The piece's own ends count as turns too, so a mountain starts at a low and a fall at a top. The
turns are then composed into children, left to right, tiling the piece:

| Child | Turns |
|---|---|
| **double top** | two tops within 8% of the piece's range of each other, with the dip between: one child |
| **double bottom** | two lows within 8%, with the bounce between: one child |
| **divergent low** | two lows where this series and the other one go opposite ways (a higher MACD low while price makes a lower low, or the reverse), each by at least 5% of its own range: one child |
| **divergent top** | the same for two tops |
| **rise** | a trough to the next peak |
| **drop** | a peak to the next trough |

For the MACD the other series is price; for price it is the MACD. ADX and DI children are plain rises, drops,
double tops and double bottoms.

## 3. Matching the children

Two parents are compared only if they come from different charts, the same series, and have the same parent
labels (for example rise → fall). Their children are then paired in order, piece by piece, as Recognize's
`ordered_error` does: a child pairs only with a child of the same name, and only if the pair passes every child
test at 60% or better. The pairing leaves as few children unpaired as it can.

Child tests, each an error from 0 to 1; the worst paired child decides each one:

1. **child sizes**: net move over the parent piece's range
2. **child durations**: share of the piece's bars
3. **child slopes**: least-squares slope over the child's bars
4. **child paths**: the child resampled to 41 points, scaled by its own range; twice the RMSE, at most 1
5. **child smoothness**: path length over range, 1 − smaller/larger
6. **unmatched children**: the share of both parents' children left unpaired

If no child pairs, or the children score under 60%, the parents are not compared.

## 4. Matching the parents

Then the parents: for legs, the legs' sizes, durations, paths and smoothness; for mountains, the mountains' heights,
lengths and the levels of their lows. **Similarity = 1 − the largest of all errors**, children and parent tests
together. Pairs under 60% are dropped.

## 5. Groups

The closest pairs join first. A group holds at most one shape per chart, and a shape joins only if it passes
against every member. Groups are ranked by charts × children that every member pairs, then by similarity. A group is
drawn only if none of its shapes overlaps a better group's shape on the same chart and series by more than 30%. At
most 3 groups per series.

## 6. What is drawn

- The parent: a solid box in the group's color, labelled with its letter, series and legs, for example
  `A Price ↑↓`, or `B MACD ⋀⋀` for two mountains.
- Its children: dashed boxes inside it, numbered by the first member, for example `A2 double top`. A child paired on
  another chart gets the same number there, so `A2` on two charts is the same child. A child left unpaired is grey,
  `drop · unmatched`.
- The strip: the series, the parent, the charts with it and without it, the children matched on every member in
  order, how many of the first member's children that is, the similarity, the closest test and the deciding one.

## Limits

- Matching needs at least two open charts. With one, the strip says so.
- The thresholds (18% leg split, 15% child turn, 25% mountain low, 8% level, 5% divergence, 15% span, 60%
  similarity) are starting values, not tuned against judged examples. Tune them in `chart_matching_service.py`, and add the case to the tests.
- A chart with edited or exploded bars is matched as shown.
