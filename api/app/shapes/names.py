"""Name the shape of any stretch of price, MACD or ADX/DI.

A line is reduced to its big swings: D (down) and U (up). The string of swings is the shape, so "UD" is a mountain
whatever its size or timeframe. A swing counts when the line turns back by at least SWING of the box. Price and MACD
boxes are measured against their own height; ADX is measured in ADX points.

The rules were written from the boxes on the screenshots in images/, and are not yet tested on charts outside them.
"""

import numpy as np

SWING = {"price": 0.30, "macd": 0.25, "adx": 12.0}
SHORTEST = 6  # bars; fewer than this is not a shape

NAMES = {
    "price": {"D": "slide", "U": "climb", "UD": "mountain", "DU": "cup", "DUD": "two-step drop",
              "UDU": "mountain + bounce", "UDUD": "twin mountains", "DUDU": "double bottom"},
    "macd": {"D": "cliff", "U": "ramp", "UD": "hill", "DU": "bowl", "DUD": "failed bounce",
             "UDU": "hill + hook", "UDUD": "twin hills", "DUDU": "W bottom"},
    "adx": {"D": "fade", "U": "build", "UD": "hump", "DU": "valley", "DUD": "valley + fade",
            "UDU": "hump + rebuild", "UDUD": "twin humps", "DUDU": "double valley"},
}
MANY = {"price": "stair-step", "macd": "rolling waves", "adx": "pulses"}
TILT = 0.3  # of its range: a hill or a bowl that ends this much lower than it began is a falling one, higher a rising one


def tilt(v: np.ndarray, code: str) -> str:
    """"rising" or "falling" for a shape that goes both ways but ends well above or below where it began, else "".

    A cliff falls and a ramp climbs by name; a hill does not say whether it climbs to a higher low or slides down.
    """
    if "U" not in code or "D" not in code:
        return ""
    change = (v[-1] - v[0]) / max(float(np.ptp(v)), 1e-12)
    return "rising" if change >= TILT else "falling" if change <= -TILT else ""


def smooth(v: np.ndarray) -> np.ndarray:
    wide = max(1, len(v) // 25) | 1
    padded = np.pad(v, wide // 2, mode="edge")
    return np.convolve(padded, np.ones(wide) / wide, mode="valid")


def swings(v: np.ndarray, threshold: float) -> str:
    """The big moves of a line, as a string such as "DUD"."""
    out, high, low, way = "", v[0], v[0], ""
    for x in v[1:]:
        high, low = max(high, x), min(low, x)
        if way != "D" and high - x >= threshold:
            out, way, low = out + "D", "D", x
        elif way != "U" and x - low >= threshold:
            out, way, high = out + "U", "U", x
    return out


def straight(v: np.ndarray) -> float:
    """R squared of one straight line through the whole stretch."""
    t = np.arange(len(v))
    left = v - np.polyval(np.polyfit(t, v, 1), t)
    return float(1 - (left ** 2).sum() / max(((v - v.mean()) ** 2).sum(), 1e-12))


def price_shape(log_price: np.ndarray) -> tuple[str, str]:
    """Name and swing string. Adds how the fall or climb looks: straight, stepped, or ending in a flat base."""
    v = smooth(log_price)
    size = max(float(np.ptp(v)), 1e-12)
    v = (v - v.min()) / size
    code = swings(v, SWING["price"])
    name = NAMES["price"].get(code, MANY["price"] if code else "flat")
    if code.endswith("D"):
        fall = v[int(v.argmax()):]
        if len(fall) >= SHORTEST:
            if np.ptp(fall[-len(fall) // 4:]) < 0.12 * np.ptp(fall):
                name += ", into a base"
            else:
                name += ", straight fall" if straight(fall) >= 0.9 else ", stepped fall"
    elif code == "U":
        third = len(v) // 3
        if v[-1] - v[-third] > 0.55:
            name += ", blow-off"
        elif v[-1] - v[-third] < 0.12:
            name += ", rolling over"
    return name, code


def macd_shape(macd: np.ndarray) -> tuple[str, str]:
    """Name and swing string, and which side of zero the box spends its time on."""
    v = smooth(macd)
    code = swings(v / max(float(np.ptp(v)), 1e-12), SWING["macd"])
    name = NAMES["macd"].get(code, MANY["macd"] if code else "flat")
    name = f"{tilt(v, code)} {name}".strip()
    below = float((v < 0).mean())
    name += ", below zero" if below >= 0.75 else ", above zero" if below <= 0.25 else ", through zero"
    return name, code


def adx_shape(adx: np.ndarray, plus_di: np.ndarray, minus_di: np.ndarray) -> tuple[str, str]:
    """The white line's swings, then who leads: red (sellers) or green (buyers)."""
    v = smooth(adx)
    code = swings(v, SWING["adx"])
    name = NAMES["adx"].get(code, MANY["adx"] if code else "flat")
    name = f"{tilt(v, code)} {name}".strip()
    lead = smooth(minus_di - plus_di)
    edge = max(2, len(lead) // 8)
    first, last, red = lead[:edge].mean(), lead[-edge:].mean(), float((lead > 0).mean())
    if first < 0 < last:
        who = "sellers take over"
    elif last < 0 < first:
        who = "buyers take over"
    else:
        who = "sellers lead" if red >= 0.6 else "buyers lead" if red <= 0.4 else "contested"
    return f"{name}, {who}", code


def shape(panel: str, chart, a: int, b: int) -> tuple[str, str]:
    """The shape of bars a to b (both included) in one panel of a Chart from nested.py."""
    if b - a + 1 < SHORTEST:
        return "too short to name", ""
    part = slice(a, b + 1)
    if panel == "price":
        return price_shape(np.log(chart.lines[0][part]))
    if panel == "macd":
        return macd_shape(chart.lines[1][part])
    return adx_shape(chart.lines[3][part], chart.lines[4][part], chart.lines[5][part])


def yellow_box_fits(chart, price: tuple[int, int], macd: tuple[int, int], adx: tuple[int, int]) -> dict[str, bool]:
    """Does each panel of a yellow box have the shape every marked yellow box so far has had? Spans are bar numbers.

    This says the box looks like the examples. It does not say price will go up.
    """
    return {"price": shape("price", chart, *price)[1] in ("D", "UD"),
            "macd": shape("macd", chart, *macd)[1].startswith("D"),
            "adx": shape("adx", chart, *adx)[0].endswith(("sellers take over", "sellers lead"))}
