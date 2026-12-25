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

## Two ways to compare

- **Price and MACD: moves.** Raw bars are noisy, so the outline decides and small wiggles never have to agree.
- **ADX and +DI − −DI: children first, then the parent.** These lines are smooth, so every turn inside counts.

# Price and MACD: moves

1. **Turns.** The Recognize splitter finds the turns that end a move, at five sizes: counter-moves of 10%, 14%, 20%,
   28% and 40% of the series' range on screen. A shape that is hidden at one size is seen at another.
2. **Runs.** Every run of 2 to 7 moves (rise, drop, rise, …) covering at least 15% of the bars is a candidate.
3. **Comparison.** Two runs with the same moves in the same order are laid over each other, turn on turn, each
   scaled to its own range and length:
   - **turn heights**: 2.5 × the RMS difference
   - **turn times**: 2 × the largest difference, so an even hill never matches a quick pop and a long slide
   - **outline**: 3 × the RMS difference of the paths, 16 points per move
4. **Similarity** = 1 − the largest of the three. Two moves need 80%, three 75%, four or more 70%: the fewer the
   moves, the more often they agree by chance.
5. **Names.** A move that ends level (8% of the range) with the last turn of its kind ends in a **double top** or
   **double bottom**. One that ends higher or lower while the other series (price for the MACD, the MACD for price)
   goes the opposite way, each by 5% of its range, ends in a **divergent top** or **divergent low**. Names are shown;
   they do not decide a match.

# ADX and +DI − −DI: children first

A parent never matches on its own outline. Its children are matched first, child for child; only a parent whose
children match is compared as a whole.

## 1. Parents: legs

The Recognize splitter (`hierarchical_shape_service.children`) cuts the series at counter-moves of 18% of its range
on screen. Each leg is a **rise**, a **fall**, or **flat** when its net move is under 10% of the range; neighbours
with one label merge. A parent is a run of 2 to 4 legs covering at least 15% of the bars on screen.

## 2. Children

Inside each leg its turns are found by its own range: a peak or trough with a prominence of 15% of it. The leg's own
ends count as turns too. The turns are composed into children, left to right, tiling the leg:

| Child | Turns |
|---|---|
| **double top** | two tops within 8% of the leg's range of each other, with the dip between: one child |
| **double bottom** | two lows within 8%, with the bounce between: one child |
| **rise** | a trough to the next peak |
| **drop** | a peak to the next trough |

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

Then the parents: the legs' sizes, durations, paths and smoothness. **Similarity = 1 − the largest of all errors**,
children and parent tests together. Pairs under 60% are dropped.

# All series

## 5. Groups

The closest pairs join first. A group holds at most one shape per chart, and a shape joins only if it passes
against every member. Groups are ranked by charts × children (or moves) that every member pairs, for price and MACD also × how far the similarity is above 50%, then by similarity. A group is
drawn only if none of its shapes overlaps a better group's shape on the same chart and series by more than 30%. At
most 3 groups per series.

## 6. What is drawn

- The parent: a solid box in the group's color, labelled with its letter, series and legs, for example
  `A Price ↑↓`.
- Its moves or children: dashed boxes inside it, numbered by the first member, for example `A2 ↓` or
  `A4 ↑ double top`. A child paired on
  another chart gets the same number there, so `A2` on two charts is the same child. A child left unpaired is grey,
  `drop · unmatched`.
- The strip: the series, the parent, the charts with it and without it, the children matched on every member in
  order, how many of the first member's children that is, the similarity, the closest test and the deciding one.

## Limits

- Matching needs at least two open charts. With one, the strip says so.
- The thresholds (18% leg split, 15% child turn, 8% level, 5% divergence, 15% span, the similarities) are starting values, not tuned against judged examples. Tune them in `chart_matching_service.py`, and add the case to the tests.
- A chart with edited or exploded bars is matched as shown.
- Unrelated charts do sometimes share an outline. A match says two shapes look alike, not that they are related.
