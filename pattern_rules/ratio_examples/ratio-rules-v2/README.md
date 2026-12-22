# Ratio rules 2.0

Start with 00-general.txt. For the small turn highlighted in red, use modules 10, 11 and 12 in order. Module 07 explains ranking. The example chart shows the original selection. The detector uses no ticker or date filters for its events.

## Replay

Use Python 3 with numpy, scipy and pandas. From this folder run:

    python detect.py example.csv
    python test_detector.py

The first command regenerates attempts.csv, coverage.csv and distances.csv in the working directory. The second checks the example against the two annotated swing 5 dates and tests scaled inputs, missing coverage and signal-line exclusion. Expected dates occur only in the test.

## Inputs

For another comparison supply CSV columns series, bar_label, macd and signal. Each series must contain one fixed chronological window with unique bar labels and MACD and signal already computed using module 06. The example file also includes an appendix named Weekly full history, excluded from scanning. The script implements the five-swing MACD detector and local comparison only. The remaining text modules govern data preparation, price fits, parent decisions and drawing.

## Interpretation

The weekly target uses TTD divided by the geometric mean of GTLB and DUOL. The SNDK/RKLB 8H series uses one regular session per bar. For swing 5 the 8H local distance is 0.1004 versus 0.3005 on 4H. The historical endpoint is provisional. The 8H swing 1 has insufficient signal coverage. Local distances cannot overturn the broader price and momentum tests. No settings have been validated on independent examples.
