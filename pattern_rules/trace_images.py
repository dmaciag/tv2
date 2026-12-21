"""Trace the price, MACD and ADX/DI lines out of the screenshots in images/.

Each line is found by its colour. images.json says, for each screenshot, where the three panels are and which stretch
is the pattern: from the top before the fall (start), past the low, to the turn up (end), all in pixels.

Run it with the API's Python, on a Mac:  ../api/venv/bin/python trace_images.py [folder for check pictures]
"""

import json
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
POINTS = 101
SHAPES = {"price_action": "fall_and_turn", "macd": "bowl", "adx_di": "hump_and_cross"}
PAINT = {"price": (255, 0, 255), "macd": (255, 255, 0), "signal": (0, 255, 255),
         "adx": (255, 0, 255), "plus_di": (255, 255, 0), "minus_di": (0, 255, 255)}


def read_image(path: Path) -> np.ndarray:
    with tempfile.TemporaryDirectory() as folder:
        bmp = Path(folder) / "image.bmp"
        subprocess.run(["sips", "-s", "format", "bmp", str(path), "--out", str(bmp)], check=True, capture_output=True)
        raw = bmp.read_bytes()
    offset, = struct.unpack_from("<I", raw, 10)
    width, height, _, bits = struct.unpack_from("<iihH", raw, 18)
    stride = (width * bits // 8 + 3) // 4 * 4
    rows = np.frombuffer(raw, np.uint8, stride * abs(height), offset).reshape(abs(height), stride)
    pixels = rows[:, : width * bits // 8].reshape(abs(height), width, bits // 8)[:, :, 2::-1]
    return (pixels[::-1] if height > 0 else pixels).astype(int)


def write_png(path: Path, pixels: np.ndarray) -> None:
    height, width, _ = pixels.shape
    raw = b"".join(b"\0" + row.tobytes() for row in pixels.astype(np.uint8))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def masks(p: np.ndarray) -> dict[str, np.ndarray]:
    r, g, b = p[..., 0], p[..., 1], p[..., 2]
    red = (r > 150) & (r - g > 70) & (r - b > 70) & (abs(g - b) < 45)
    green = (g > 95) & (g - r > 35) & (g >= b)
    return {
        "price": red | green,
        "macd": (b > 150) & (b - r > 80) & (b - g > 60),
        "signal": (r > 150) & (r - b > 90) & (g - b > 35),
        "adx": (p.min(axis=-1) > 165) & (p.max(axis=-1) - p.min(axis=-1) < 30),
        "plus_di": green,
        "minus_di": red,
    }


def follow(mask: np.ndarray, whole: bool) -> np.ndarray:
    """The height of the line in each column. For candles (whole) that is the middle of all of them in the column."""
    found = np.full(mask.shape[1], np.nan)
    last = None
    for x in range(mask.shape[1]):
        ys = np.flatnonzero(mask[:, x])
        if not len(ys):
            continue
        if whole:
            found[x] = (ys[0] + ys[-1]) / 2
            continue
        runs = np.split(ys, np.flatnonzero(np.diff(ys) > 1) + 1)
        mids = [(run[0] + run[-1]) / 2 for run in runs]
        run = max(range(len(runs)), key=lambda i: len(runs[i])) if last is None else min(
            range(len(runs)), key=lambda i: abs(mids[i] - last))
        found[x] = last = mids[run]
    return found


def trace(name: str, spec: dict) -> tuple[dict[str, np.ndarray], np.ndarray]:
    pixels = read_image(HERE / "images" / name)
    layers = masks(pixels)
    for x0, y0, x1, y1 in spec.get("ignore", []):
        for layer in layers.values():
            layer[y0:y1, x0:x1] = False
    start, end = spec["start"], spec["end"]
    lines = {}
    for panel, keys in (("price", ["price"]), ("macd", ["macd", "signal"]), ("adx", ["adx", "plus_di", "minus_di"])):
        top, bottom = spec[panel]
        for key in keys:
            lines[key] = follow(layers[key][top:bottom, start : end + 1], key == "price") + top
    return lines, pixels


def fill(y: np.ndarray) -> np.ndarray:
    known = np.flatnonzero(~np.isnan(y))
    if not len(known):  # the screenshot has no such line (a cut-out with no price panel)
        return np.zeros(len(y))
    return np.interp(np.arange(len(y)), known, y[known])


def shapes(lines: dict[str, np.ndarray], spec: dict) -> dict[str, dict[str, list[float]]]:
    """Every line on the same 101 steps. Price runs 0 (lowest) to 1 (highest); MACD is in units of its deepest low,
    with zero kept at zero; ADX and DI are in units of the highest ADX while the trend is down."""
    at = np.linspace(0, spec["end"] - spec["start"], POINTS)
    y = {k: np.interp(at, np.arange(len(v)), fill(v)) for k, v in lines.items()}
    price = (y["price"].max() - y["price"]) / np.ptp(y["price"])
    deep = y["macd"].max() - spec["macd_zero"]
    floor, per = spec["adx_zero"], spec["adx_per_10"] / 10
    rounded = lambda v: [round(float(n), 3) for n in v]
    return {
        "price_action": {"price": rounded(price)},
        "macd": {k: rounded((spec["macd_zero"] - y[k]) / deep) for k in ("macd", "signal")},
        "adx_di": {k: rounded((floor - y[k]) / per) for k in ("adx", "plus_di", "minus_di")},
    }


def main() -> None:
    specs = json.loads((HERE / "images.json").read_text())
    specs.pop("ttd_to_rklb_app_1w.png", None)  # the shoe: a different pattern, filed by add_pattern.py
    specs = {name: spec for name, spec in specs.items() if not spec.get("hand") and not spec.get("made_up")}  # no cross yet, or not real bars
    check = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    out = {}
    for name, spec in specs.items():
        lines, pixels = trace(name, spec)
        out[name] = shapes(lines, spec)
        print(name, {k: f"{np.isnan(v).mean():.0%} blank" for k, v in lines.items()})
        if check:
            canvas = pixels // 3
            for key, v in lines.items():
                for x, y in enumerate(fill(v)):
                    canvas[max(int(y) - 1, 0) : int(y) + 2, x + spec["start"]] = PAINT[key]
            write_png(check / name, canvas)
    for folder, label in SHAPES.items():
        examples = [{"image": f"images/{name}", "lines": found[folder]} for name, found in out.items()]
        path = HERE / folder / f"{label}.json"
        path.write_text(json.dumps({"label": label, "source": "pixels", "examples": examples}) + "\n")


if __name__ == "__main__":
    main()
