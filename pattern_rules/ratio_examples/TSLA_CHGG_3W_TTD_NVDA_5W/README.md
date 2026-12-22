# TSLA/CHGG 3W and TTD/NVDA 5W

[Open the reusable prompt, complete formulas and worked example](TSLA_CHGG_3W_TTD_NVDA_5W.txt)

The first decline gives a common scale. TSLA/CHGG recovered 18.1% of that loss during the bounce and TTD/NVDA recovered 20.0%. Both stayed below zero. The second MACD low arrived earlier in the target, which explains much of the timing penalty.

![Three windows and six marked events per ratio](images/macd.png)

## How the search selected the pair

The scan evaluated both historical orientations and 64 timeframe combinations. It kept the full TTD/NVDA history and stopped TSLA/CHGG at its historical reversal. All dates are bar starts.

| Grouping | First by mean error | Second by mean error |
|---|---|---|
| [From the first week](timeframe-scan.csv) | 4W target / 2W reference | 5W target / 3W reference |
| [From the final week](end-aligned.csv) | 5W target / 3W reference | 4W target / 2W reference |

![Orientation, dominant price legs and the two leading forward-aligned candidates](images/search.png)

**Strict result: NO_MATCH.** The selected example illustrates similar momentum with different price paths. No pair cleared both price thresholds. These are retrospective comparisons using weekly data through December 14, 2026. This example is documentation only and does not register a live pattern.
