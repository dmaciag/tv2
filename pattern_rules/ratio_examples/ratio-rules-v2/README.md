# Ratio rules 2.1

For the Recognize application start with [mega-prompt.txt](mega-prompt.txt). Run `python replay_app.py` from this folder with the API requirements installed to regenerate [app-results.csv](app-results.csv). See [journal.txt](journal.txt) for how this differs from the original standalone comparison.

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

## Find this comparison in TV2

Install the API requirements, including SciPy. On Recognize select SNDK and RKLB in Historical, TTD under numerators and GTLB and DUOL under denominators. Run the scan and look for **Five-swing match** in Formation. The left bar size is 8H, one regular session. The right is 1W. Open the row to see the five swings and the two rejection markers. The weekly strict result is separate.

## Regression tests

From the repository root run the following commands.

    cd api
    python -m unittest discover -s tests -p 'test*ratio_match.py' -v
    python -m unittest discover -s tests -p 'test_session_match.py' -v

The original 11 tests cover weekly math, direction and event matching. The five additional tests in [test_session_match.py](../../../api/tests/test_session_match.py) check the scan and chart payload, the fixed target endpoint, symbol independence and reversal eligibility, missing sessions and a flat signal gap, and exclusion of an incomplete week. These run on recorded prices without a browser or live Yahoo requests.
