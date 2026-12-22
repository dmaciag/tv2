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

## Use preset patterns

Select **Use preset patterns** to compare with the saved SNDK/RKLB 8H formation. This mode uses the 100 ratio closes from the original example.csv 8H panel, packaged as api/app/services/sndk_rklb_8h.csv. It needs market data only for the current stocks. The historical ticker picker still runs the separate reversal discovery scan described above.

The following request to POST /api/ratio-match/run returns a stream of JSON lines.

```json
{"historical":[],"presets":[{"numerator":"SNDK","denominators":["RKLB"],"timeframe":"8H"}],"numerators":["TTD"],"denominators":["DUOL","GTLB"],"target_timeframes":["1W","2W","3W","4W"]}
```

The recorded weekly data gives a single 1W basket match with 88.0% similarity. Each selected size is evaluated independently with the same last weekly close. The score is a display transformation of the row's existing error. The original chart, replay_app.py discovery example and saved-preset scan have distinct historical sources and can have different metrics.

Run the additional request tests from api with the API requirements and httpx installed.

    python -m unittest discover -s tests -p 'test_preset_runner.py' -v
