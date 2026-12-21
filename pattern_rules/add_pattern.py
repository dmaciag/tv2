"""File one three-panel screenshot as a pattern, with the real numbers behind each panel.

The API must be running. Example:

    python3 add_pattern.py reversal_1 screenshot.png "TTD/(RKLB^0.5*APP^0.5)" 1wk 2024-04-29 2026-12-14 \\
        --price price_1 --macd macd_1 --adx shoe

Using a shape label again adds another example of that shape. Using a pattern name again adds another example of
that pattern, whose three labels must be the same.
"""

import argparse
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import urlopen

HERE = Path(__file__).parent
PATTERNS = HERE / "patterns.json"
LINES = {"macd": ["macd", "signal"], "adx_di": ["adx", "plus_di", "minus_di"]}


def seconds(day: str) -> int:
    return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC).timestamp())


def chart(api: str, ratio: str, timeframe: str) -> dict:
    query = {"interval": timeframe, "force": "false"}
    formula = any(c in ratio for c in "/*+^()")
    path = (
        f"/api/arithmetic/chart?{urlencode({**query, 'formula': ratio})}"
        if formula
        else f"/api/symbols/{quote(ratio)}/chart?{urlencode(query)}"
    )
    with urlopen(api + path) as response:
        return json.load(response)


def panels(data: dict, start: int, end: int) -> dict[str, dict]:
    """The bars and lines from start to end, for each of the three folders."""
    candles = [c for c in data["candles"] if start <= c["time"] <= end]
    if len(candles) < 10:
        raise SystemExit(f"Only {len(candles)} bars between those dates")
    times = [c["time"] for c in candles]
    found = {"price_action": {"time": times, **{k: [c[k] for c in candles] for k in ("open", "high", "low", "close")}}}
    lines = {line["key"]: {p["time"]: p["value"] for p in line["values"]} for i in data["indicators"] for line in i["lines"]}
    for folder, keys in LINES.items():
        found[folder] = {"time": times, **{k: [lines[k].get(t) for t in times] for k in keys}}
    return found


def read(path: Path, empty):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else empty


def write(path: Path, value) -> None:
    path.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pattern")
    p.add_argument("image", type=Path)
    p.add_argument("ratio")
    p.add_argument("timeframe", choices=["1h", "4h", "1d", "1wk", "1mo", "3mo"])
    p.add_argument("start", help="First day of the pattern, YYYY-MM-DD")
    p.add_argument("end", help="Last day of the pattern")
    p.add_argument("--price", required=True, help="Label of the price shape")
    p.add_argument("--macd", required=True)
    p.add_argument("--adx", required=True)
    p.add_argument("--api", default="http://localhost:8173")
    a = p.parse_args()

    shapes = {"price_action": a.price, "macd": a.macd, "adx_di": a.adx}
    patterns = read(PATTERNS, [])
    pattern = next((x for x in patterns if x["name"] == a.pattern), None)
    if pattern and pattern["shapes"] != shapes:
        raise SystemExit(f"{a.pattern} is made of {pattern['shapes']}")
    if pattern is None:
        pattern = {"name": a.pattern, "shapes": shapes, "examples": []}
        patterns.append(pattern)

    example = {"ratio": a.ratio, "timeframe": a.timeframe, "start": a.start, "end": a.end}
    if any({k: e.get(k) for k in example} == example for e in pattern["examples"]):
        raise SystemExit("That example is already filed")
    found = panels(chart(a.api, a.ratio, a.timeframe), seconds(a.start), seconds(a.end))

    image = HERE / "images" / f"{a.pattern}_{len(pattern['examples']) + 1}{a.image.suffix}"
    shutil.copyfile(a.image, image)
    pattern["examples"].append({**example, "image": f"images/{image.name}"})
    for folder, label in shapes.items():
        path = HERE / folder / f"{label}.json"
        shape = read(path, {"label": label, "examples": []})
        shape["examples"].append({"pattern": a.pattern, **example, "lines": found[folder]})
        write(path, shape)
    write(PATTERNS, patterns)
    print(f"Filed {image.name} with {len(found['macd']['time'])} bars")


if __name__ == "__main__":
    main()
