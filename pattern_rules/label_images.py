"""Draw the patterns and the reasoning behind them on every screenshot, into images_labeled/.

Run it with the API's Python, on a Mac with Chrome:  ../api/venv/bin/python label_images.py
"""

import base64
import json
import subprocess
import tempfile
from html import escape
from pathlib import Path

import numpy as np

from shapes import shape
from nested import Chart, Found, search

HERE = Path(__file__).parent
OUT = HERE / "images_labeled"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
COLOURS = ["#ffd83d", "#ff5fd2", "#3de8f0", "#b794ff", "#c8ff4a", "#ffb3a0", "#9ad0ff", "#f4f4f4"]
SIDE = 620
WIDTH = 1300
SHOE = "ttd_to_rklb_app_1w.png"


class Drawing:
    def __init__(self, scale: float, width: float, height: float):
        self.s, self.w, self.h = scale, width, height
        self.shapes: list[str] = []
        self.labels: list[str] = []
        self.taken: list[tuple[float, float, float, float]] = []

    def box(self, x0, y0, x1, y1, colour, width=2.0, dash="", fill=0.05):
        s = self.s
        self.shapes.append(
            f'<rect x="{x0*s:.1f}" y="{y0*s:.1f}" width="{(x1-x0)*s:.1f}" height="{(y1-y0)*s:.1f}" rx="4" fill="{colour}" '
            f'fill-opacity="{fill}" stroke="{colour}" stroke-width="{width}" stroke-dasharray="{dash}"/>')

    def line(self, x0, y0, x1, y1, colour, width=2.0, dash="", arrow=False):
        s = self.s
        end = f' marker-end="url(#a{colour[1:]})"' if arrow else ""
        self.shapes.append(f'<line x1="{x0*s:.1f}" y1="{y0*s:.1f}" x2="{x1*s:.1f}" y2="{y1*s:.1f}" stroke="{colour}" '
                           f'stroke-width="{width}" stroke-dasharray="{dash}"{end}/>')

    def dot(self, x, y, colour, r=5.0, ring=False):
        look = f'fill="none" stroke="{colour}" stroke-width="3"' if ring else f'fill="{colour}" stroke="#000" stroke-width="1.5"'
        self.shapes.append(f'<circle cx="{x*self.s:.1f}" cy="{y*self.s:.1f}" r="{r}" {look}/>')

    def text(self, x, y, words, colour, size=15, solid=False):
        """A label as near to (x, y) as it fits without covering another one."""
        w, h = len(words) * size * 0.53 + 10, size + 7
        x, y = x * self.s, y * self.s
        spots = [(dx, dy) for r in range(0, 14) for dy in (-(r * 13) - h - 8, r * 13 + 8) for dx in (8, -w / 2, -w - 8)]
        for dx, dy in spots:
            a, b = min(max(x + dx, 2), self.w - w - 2), min(max(y + dy, 2), self.h - h - 2)
            if all(a + w < p or p + q < a or b + h < t or t + u < b for p, t, q, u in self.taken):
                break
        self.taken.append((a, b, w, h))
        if abs(b - y) > 40:
            self.labels.append(f'<line x1="{x:.0f}" y1="{y:.0f}" x2="{min(max(x, a), a + w):.0f}" '
                               f'y2="{b + h if b < y else b:.0f}" stroke="{colour}" stroke-opacity=".6"/>')
        back, ink = (colour, "#000") if solid else ("#0b0d14", colour)
        self.labels.append(
            f'<rect x="{a:.1f}" y="{b:.1f}" width="{w:.1f}" height="{h}" rx="4" fill="{back}" fill-opacity=".9" stroke="{colour}" stroke-opacity=".7"/>'
            f'<text x="{a+5:.1f}" y="{b+size+1:.1f}" font-size="{size}" font-weight="600" fill="{ink}">{escape(words)}</text>')


def flatten(roots: list[Found], legs: int = 0) -> list[tuple[str, int, Found]]:
    rows = []

    def walk(items, name, depth):
        for i, f in enumerate(items):
            mine = str(i + 1) if depth == 0 else name + (chr(65 + i + (legs if name == "1" else 0)) if depth == 1 else f".{i + 1}")
            rows.append((mine, depth, f))
            walk(f.children, mine, depth + 1)

    walk(sorted(roots, key=lambda f: (f.match.top - f.match.cross)), "", 0)
    return rows


def month(d) -> str:
    return d.strftime("%b %-d, %Y")


def draw_pattern(d: Drawing, c: Chart, name: str, depth: int, f: Found, colour: str) -> str:
    m, xs, y = f.match, c.xs, c.y
    main = depth == 0
    t, b, x = m.top, m.low, m.cross
    span = slice(t, x + 1)
    macd, (adx, green, red) = c.lines[1], c.lines[3:6]
    inset, width, dash = depth * 3, 3 if main else 2, "" if main else "8 4"
    for panel, keys in (("price", ["price"]), ("macd", ["macd", "signal"]), ("adx", ["adx", "plus_di", "minus_di"])):
        if panel == "price" and name in c.spec.get("no_price", []):
            continue
        # a climb before the top, marked by hand, widens the price box only
        left = int(np.abs(xs - c.spec["lead_in"][0]).argmin()) if main and panel == "price" and "lead_in" in c.spec else t
        ys = np.concatenate([y[k][left : x + 1] for k in keys])
        pad = max(14 - inset, 2)
        d.box(xs[left] - pad / 2, max(ys.min() - pad, c.spec[panel][0] + 1), xs[x] + pad / 2, min(ys.max() + pad, c.spec[panel][1] - 1),
              colour, width, dash, 0.05 if main else 0.07)
        d.text(xs[left] - pad / 2, max(ys.min() - pad, c.spec[panel][0] + 1), name, colour, 17, solid=True)

    if main and "lead_in" in c.spec and c.spec.get("lead_draw", True):
        i0, i1 = (int(np.abs(xs - v).argmin()) for v in c.spec["lead_in"])
        if "lead_words" in c.spec:  # a sharp pump: one straight arrow, rounding would flatten it
            d.line(xs[i0] + 8, y["price"][i0], xs[i1] - 8, y["price"][i1] + 8, "#3de8f0", 3, arrow=True)
            d.text(xs[i0], y["price"][i0] + 14, c.spec["lead_words"], "#3de8f0")
        else:
            wide = 4  # bars on each side, to round the candles off into one curve
            curve = [(xs[i], y["price"][max(i0, i - wide) : min(i1, i + wide) + 1].mean()) for i in range(i0, i1 + 1)]
            for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
                d.line(x0, y0 - 12, x1, y1 - 12, "#3de8f0", 3)
            d.text(*curve[len(curve) // 3], "climb, then tapering off", "#3de8f0")

    if name not in c.spec.get("no_price", []):
        # price: the fall as a straight line, then the turn
        slope, start = np.polyfit(xs[t : b + 1], y["price"][t : b + 1], 1)
        d.line(xs[t], start + slope * xs[t], xs[b], start + slope * xs[b], colour, width, "3 5")
        d.line(xs[b], y["price"][b], xs[x], y["price"][x], colour, width + 1, arrow=True)
        for i in (t, b):
            d.dot(xs[i], y["price"][i], colour)
        if main:
            d.text(xs[t], y["price"][t], f"{name} TOP", colour)
            d.text((xs[t] + xs[b]) / 2, start + slope * (xs[t] + xs[b]) / 2, "long steady fall", colour)
        d.text(xs[b], y["price"][b] + 4, f"{name} LOW", colour, 15 if main else 13)

    # MACD: the bottom of the bowl and the climb out of it
    k = t + int(macd[span].argmin())
    d.dot(xs[k], y["macd"][k], colour)
    if "waves" not in c.spec:
        d.line(xs[k], y["macd"][k], xs[x], y["macd"][x], colour, width, arrow=True)
    d.text(xs[k], y["macd"][k], f"{name} deepest" if main else f"{name} low", colour, 15 if main else 13)
    back = m.parts["lift"]
    if main and "waves" not in c.spec:
        d.text(xs[x], y["macd"][x], f"{back:.0%} of the way back to 0", colour)

    # ADX/DI: the hump, how far red leads green there, and the cross
    h = t + int(np.where(red[span] > green[span], adx[span], -np.inf).argmax())
    d.dot(xs[h], y["adx"][h], colour)
    d.line(xs[h], y["plus_di"][h], xs[h], y["minus_di"][h], colour, width)
    d.text(xs[h], y["adx"][h], f"{name} hump {adx[h]:.0f}", colour, 15 if main else 13)
    if main:
        d.text(xs[h], (y["plus_di"][h] + y["minus_di"][h]) / 2, f"red leads by {red[h] - green[h]:.0f}", colour, 13)
    d.dot(xs[x], (y["plus_di"][x] + y["minus_di"][x]) / 2, colour, 11 - 2 * min(depth, 3), ring=True)

    p, good = m.parts, not f.fate.startswith("failed")
    size = ("Biggest pattern" if main else "Inside it") if depth < 2 else "Smaller still"
    before = ""
    if main and "lead_in" in c.spec and c.spec.get("lead_draw", True):
        a = int(np.abs(xs - c.spec["lead_in"][0]).argmin())
        before = f'<p><i>Before the top</i> price climbs from {month(c.day(a))} {"" if "lead_words" in c.spec else "and tapers off "}(price only, marked by hand, not scored)</p>'
    return f"""<section style="border-color:{colour};margin-left:{depth * 22}px"><h3><b style="background:{colour}">{name}</b>
{size} &middot; score {m.score:.0f}</h3>{before}<p class="d">{month(c.day(t))} top &rarr; {month(c.day(b))} low &rarr; {month(c.day(x))} cross ({x - t} bars)</p>
<p><i>Price {m.price:.0f}</i> fall is {p['steady']:.0%} straight (full marks at 90%); price is {p['turn']:.0%} of the way back up (best under 25%)</p>
<p><i>MACD {m.macd:.0f}</i> {back:.0%} of the way back from its deepest to zero (full marks at 50%), blue above orange</p>
<p><i>ADX/DI {m.adx_di:.0f}</i> white hump reaches {p['top']:.0f} after rising {p['rise']:.0f}, red {p['lead']:.0f} above green there, then green crosses above red</p>
<p class="{'ok' if good else 'no'}">{escape(f.fate[0].upper() + f.fate[1:])}</p></section>"""


def draw_legs(d: Drawing, c: Chart) -> str:
    """The first parts of pattern 1, marked by hand in images.json. They are not scored."""
    notes = ""
    for i, leg in enumerate(c.spec.get("legs", [])):
        name = leg.get("name", f"1{chr(65 + i)}")
        colour = COLOURS[leg.get("colour", [2, 4][i % 2])]
        for panel, keys in (("price", ["price"]), ("macd", ["macd", "signal"]), ("adx", ["adx", "plus_di", "minus_di"])):
            # "lines" is MACD and ADX alike; "macd" or "adx" is that panel alone
            span = leg.get(panel) or (leg.get("lines") if panel != "price" else None)
            if not span:
                continue
            a, b = (int(np.abs(c.xs - x).argmin()) for x in span)
            ys = np.concatenate([c.y[k][a : b + 1] for k in keys])
            top, bottom = max(ys.min() - 8, c.spec[panel][0] + 1), min(ys.max() + 8, c.spec[panel][1] - 1)
            if leg.get("solid"):  # the whole pattern, where the formula found none
                d.box(c.xs[a], max(top - 8, c.spec[panel][0] + 1), c.xs[b], min(bottom + 8, c.spec[panel][1] - 1), colour, 3)
                d.text(c.xs[a], top - 8, name, colour, 17, solid=True)
                continue
            d.box(c.xs[a], top, c.xs[b], bottom, colour, 2, "8 4", 0.09)
            d.text(c.xs[a], bottom, f"{name} {leg['words']}" if panel == "price" else name, colour, 14, solid=True)
        a, b = (int(np.abs(c.xs - x).argmin()) for x in next(leg[k] for k in ("price", "lines", "macd", "adx") if k in leg))
        notes += (f'<section style="border-color:{colour};margin-left:22px"><h3><b style="background:{colour}">{name}</b> {leg["words"]}</h3>'
                  f'<p class="d">{month(c.day(a))} &rarr; {month(c.day(b))}, marked by hand, not scored</p></section>')
    return notes


def draw_waves(d: Drawing, c: Chart) -> str:
    """Numbered lines of best fit along the MACD line, one per leg, each through every bar between two turns.

    The turns are picked by hand in images.json.
    """
    notes = ""
    macd, zero = c.lines[1], c.spec["macd_zero"]
    for wave in c.spec.get("waves", []):
        colour = COLOURS[wave["colour"]]
        turns = [int(np.abs(c.xs - x).argmin()) for x in wave["turns"]]
        deepest = -macd[turns[0] : turns[-1] + 1].min()
        rows = ""
        for n, (a, b) in enumerate(zip(turns, turns[1:]), 1):
            bars, values = np.arange(b - a + 1), macd[a : b + 1]
            slope, start = np.polyfit(bars, values, 1)
            spread = ((values - values.mean()) ** 2).sum()
            r2 = 1 - ((values - start - slope * bars) ** 2).sum() / spread
            x0, x1 = c.xs[a], c.xs[b]
            y0, y1 = zero - start, zero - (start + slope * (b - a))
            d.line(x0, y0, x1, y1, colour, 3, arrow=True)
            d.text((x0 + x1) / 2, (y0 + y1) / 2, str(n), colour, 15, solid=True)
            rows += (f'<p><i>{n}</i> {month(c.day(a))} &rarr; {month(c.day(b))}: '
                     f'slope {100 * slope / deepest:+.1f}, R&sup2; {r2:.2f}</p>')
        notes += (f'<section style="border-color:{colour}"><h3><b style="background:{colour}">{wave["name"]}</b> lines of best fit</h3>{rows}'
                  f'<p class="d">Slope: change per bar, as % of this mountain\'s deepest MACD. R&sup2;: 1 is a perfect fit.</p></section>')
    return notes


def draw_shoulders(d: Drawing, c: Chart) -> str:
    """A head and shoulders on price, marked by hand in images.json. It is not scored."""
    mark, xs, y = c.spec["shoulders"], c.xs, c.y["price"]
    colour, part = COLOURS[5], COLOURS[6]
    at = lambda x: int(np.abs(xs - x).argmin())
    parts = [(words, at(x0), at(x1)) for words, x0, x1 in mark["parts"]]
    first, last = parts[0][1], parts[-1][2]
    top, bottom = y[first : last + 1].min() - 30, y[first : last + 1].max() + 30
    d.box(xs[first] - 7, top, xs[last] + 7, bottom, colour, 3, fill=0.04)
    d.text(xs[first] - 7, top, "head and shoulders", colour, 17, solid=True)
    notes = f'<section style="border-color:{colour}"><h3><b style="background:{colour}">Head and shoulders</b> price only</h3>'
    for i, (words, a, b) in enumerate(parts):
        d.box(xs[a], y[a : b + 1].min() - 8, xs[b], y[a : b + 1].max() + 8, part, 2, "8 4", 0.08)
        d.text((xs[a] + xs[b]) / 2, y[a : b + 1].max() + 8, f"shape {i + 1}: {words}", part, 14)
        notes += f"<p><i>Shape {i + 1}</i> {words}, {month(c.day(a))} &rarr; {month(c.day(b))}</p>"
    a, b = (at(x) for x in mark["neckline"])
    slope = (y[b] - y[a]) / (xs[b] - xs[a])
    d.line(xs[a], y[a], xs[last], y[a] + slope * (xs[last] - xs[a]), colour, 2, "3 5")
    return notes + '<p class="d">Marked by hand, not scored. The dotted line is the neckline.</p></section>'


def draw_shoe(d: Drawing, c: Chart) -> str:
    """The ADX shoe of the TTD example, from the parts of its ADX line."""
    xs, y, adx = c.xs, c.y, c.lines[3]
    colour, part = COLOURS[0], COLOURS[2]
    at = lambda x: int(np.abs(xs - x).argmin())
    peak = at(400) + int(adx[at(400) : at(700)].argmax())
    onset = at(340) + int(adx[at(340) : peak].argmin())
    dip = peak + int(adx[peak : at(700)].argmin())
    heel = at(830)
    end = len(xs) - 1
    for panel, keys in (("price", ["price"]), ("macd", ["macd", "signal"]), ("adx", ["adx", "plus_di", "minus_di"])):
        ys = np.concatenate([y[k][onset:] for k in keys])
        left = onset
        if panel == "price" and "lead_in" in c.spec:  # the mountain before the fall, marked by hand
            left, top = (at(x) for x in c.spec["lead_in"])
            ys = np.concatenate([y["price"][left:]])
            wide = 6
            curve = [(xs[i], y["price"][max(left, i - wide) : min(top, i + wide) + 1].mean() - 14) for i in range(left, top + 1)]
            for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
                d.line(x0, y0, x1, y1, part, 3)
            d.text(*curve[len(curve) // 3], "the climb before the fall", part)
        if panel != "price" and "box_from" in c.spec:  # reach back to where the MACD and ADX pieces start
            left = at(c.spec["box_from"])
            ys = np.concatenate([y[k][left:] for k in keys])
        d.box(xs[left] - 2, max(ys.min() - 14, c.spec[panel][0] + 1), xs[end] + 7, min(ys.max() + 14, c.spec[panel][1] - 1), colour, 3)
        d.text(xs[left] - 2, max(ys.min() - 14, c.spec[panel][0]), "1", colour, 17, solid=True)
    average = float(adx[dip : heel + 1].mean())
    level = c.spec["adx_zero"] - average * c.spec["adx_per_10"] / 10
    for a, b, words in ((onset, peak, "climb"), (peak, dip, "drop"), (dip, heel, f"plateau, average {average:.0f}"), (heel, end, "taper")):
        seg = y["adx"][a : b + 1]
        d.box(xs[a], seg.min() - 4, xs[b], seg.max() + 4, part, 2, "8 4", 0.1)
        d.text((xs[a] + xs[b]) / 2, seg.min() - 4, words, part, 14)
    d.line(xs[dip], level, xs[heel], level, part, 2, "3 5")
    d.dot(xs[peak], y["adx"][peak], colour)
    d.text(xs[peak], y["adx"][peak], f"rounded top {adx[peak]:.0f}", colour)
    low, deep = onset + int(c.lines[0][onset:].argmin()), onset + int(c.lines[1][onset:].argmin())
    slope, start = np.polyfit(xs[onset : low + 1], y["price"][onset : low + 1], 1)
    d.line(xs[onset], start + slope * xs[onset], xs[low], start + slope * xs[low], colour, 3, "3 5")
    d.dot(xs[low], y["price"][low], colour)
    d.text(xs[low], y["price"][low], "LOW, then a flat base", colour)
    d.text(xs[(onset + low) // 2], start + slope * xs[(onset + low) // 2], "long steady fall", colour)
    d.dot(xs[deep], y["macd"][deep], colour)
    if "waves" not in c.spec:
        d.line(xs[deep], y["macd"][deep], xs[end], y["macd"][end], colour, 3, arrow=True)
    d.text(xs[deep], y["macd"][deep], "deepest", colour)
    return f"""<section style="border-color:{colour}"><h3><b style="background:{colour}">1</b> Shoe, not a turn_up</h3>
<p class="d">{month(c.day(onset))} &rarr; {month(c.day(end))}</p>
<p><i>ADX/DI</i> white climbs to {adx[peak]:.0f}, rounds off, drops, then holds a plateau averaging {average:.0f} and tapers off</p>
<p><i>Price</i> a long steady fall, then a flat base</p><p><i>MACD</i> one deep low, then a slow climb back to zero</p>
<p class="no">No turn_up match: near the end green only pokes above red and falls back, so the cross does not hold</p></section>"""


def pieces(c: Chart, rows) -> list[tuple[str, str, int, int]]:
    """Every box on the chart as (panel, box name, first bar, last bar). The yellow box comes first in each panel."""
    spec = c.spec
    at = lambda x: int(np.abs(c.xs - x).argmin())
    legs = spec.get("legs", [])
    solid = next((leg for leg in legs if leg.get("solid")), None)
    found = {key: f for key, _, f in rows}
    out = []
    for panel in ("price", "macd", "adx"):
        span = lambda leg: leg.get(panel) or (leg.get("lines") if panel != "price" else None)
        if solid:
            if span(solid):
                out.append((panel, "1", *map(at, span(solid))))
        elif "1" in found and not spec.get("hand") and "no_shoe" not in spec:
            m = found["1"].match
            first = at(spec["lead_in"][0]) if panel == "price" and "lead_in" in spec else m.top
            out.append((panel, "1", first, m.cross))
        if panel == "price" and "lead_in" in spec:
            out.append((panel, "climb", *map(at, spec["lead_in"])))
        for i, leg in enumerate(legs):
            if not leg.get("solid") and span(leg):
                out.append((panel, leg.get("name", f"1{chr(65 + i)}").strip(), *map(at, span(leg))))
    return out


def draw_shapes(d: Drawing, c: Chart, rows) -> str:
    """Write each box's shape on it, and list them all."""
    lists = {"price": "", "macd": "", "adx": ""}
    keys = {"price": ["price"], "macd": ["macd", "signal"], "adx": ["adx", "plus_di", "minus_di"]}
    for panel, box, a, b in pieces(c, rows):
        words, code = shape(panel, c, a, b)
        ys = np.concatenate([c.y[k][a : b + 1] for k in keys[panel]])
        whole = box == "1"
        # the yellow box's shape goes along its bottom edge, the smaller boxes' along their tops
        y = min(ys.max() + 24, c.spec[panel][1] - 4) if whole else max(ys.min() - 2, c.spec[panel][0] + 30)
        d.text((c.xs[a] + c.xs[b]) / 2 - 20, y, words.split(",")[0].upper() if whole else words.split(",")[0],
               "#ffffff" if whole else "#d5dbe8", 15 if whole else 12)
        lists[panel] += f"<p><i>{box}</i> {words}" + (f" <span class='d'>{code}</span>" if code else "") + "</p>"
    titles = {"price": "Price shapes", "macd": "MACD shapes", "adx": "ADX/DI shapes"}
    return "".join(f"<section style='border-color:#e8ecf5'><h3>{titles[k]}</h3>{v}</section>" for k, v in lists.items() if v)


def label(name: str, spec: dict) -> None:
    c = Chart(name, spec)
    height, width, _ = c.pixels.shape
    scale = WIDTH / width if width < WIDTH else 1
    w, h = width * scale, height * scale
    d = Drawing(scale, w, h)
    roots, refused = search(c)
    rows = flatten(roots, len(spec.get("legs", [])))
    colour_of = {}
    if "keep" in spec:  # images.json picks which of the found patterns to draw, and what to call them
        rows = [(spec["keep"][k][0], depth, f) for k, depth, f in rows if k in spec["keep"]]
        colour_of = {new: COLOURS[i] for new, i in spec["keep"].values()}
    notes = ""
    if name == SHOE and "no_shoe" not in spec:
        notes = draw_shoe(d, c) + draw_legs(d, c)
    for x in sorted({f.match.cross for _, _, f in rows}):
        d.line(c.xs[x], spec["price"][0], c.xs[x], spec["adx"][1], "#e8ecf5", 1.5, "2 5")
    for i, (key, depth, f) in enumerate(rows):
        notes += draw_pattern(d, c, key, (0 if key == "1" else min(depth, 1)) if "keep" in spec else depth, f, colour_of.get(key, COLOURS[i % len(COLOURS)]))
        if key == "1":
            notes += draw_legs(d, c)
    if "no_shoe" in spec:  # a cut-out with gaps in its lines and no price: the formula has nothing to say
        refused = []
        notes += draw_legs(d, c) + '<p class="no">' + spec.get("note", "") + '</p>'
    elif spec.get("hand"):
        notes += draw_legs(d, c) + '<p class="no">No turn_up from the formula: green has not crossed above red and stayed there by the last bar.</p>'
    if "shoulders" in spec:
        notes += draw_shoulders(d, c)
    notes = draw_shapes(d, c, rows) + notes + draw_waves(d, c)
    rejected = ""
    for i, (x, reason) in enumerate(refused):
        px, py = c.xs[x], (c.y["plus_di"][x] + c.y["minus_di"][x]) / 2
        r = 5 / scale
        d.line(px - r, py - r, px + r, py + r, "#b9bfcc", 3)
        d.line(px - r, py + r, px + r, py - r, "#b9bfcc", 3)
        d.text(px, py, f"x{i + 1}", "#b9bfcc", 12)
        rejected += f"<p><b class='x'>x{i + 1}</b> {month(c.day(x))}: {escape(reason)}</p>"
    if rejected:
        rejected = f"<section style='border-color:#8a90a0'><h3>Green crosses not used</h3>{rejected}</section>"
    colours = {*COLOURS, "#e8ecf5"}
    heads = "".join(f'<marker id="a{k[1:]}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto">'
                    f'<path d="M0 0L10 5L0 10z" fill="{k}"/></marker>' for k in colours)
    picture = base64.b64encode((HERE / "images" / name).read_bytes()).decode()
    page = f"""<!doctype html><meta charset="utf-8"><style>
body{{margin:0;background:#0b0d14;color:#dfe3ec;font:15px/1.4 Helvetica,Arial;display:flex;width:{w + SIDE:.0f}px}}
svg{{flex:none;font-family:Helvetica,Arial}} aside{{box-sizing:border-box;width:{SIDE}px;padding:18px}}
h2{{margin:0 0 6px;font-size:21px}} h3{{margin:0 0 4px;font-size:16px}} p{{margin:2px 0}} section{{border-left:5px solid;padding:4px 0 4px 12px;margin:12px 0}}
h3 b{{color:#000;border-radius:4px;padding:1px 7px;margin-right:4px}} i{{font-style:normal;font-weight:700;color:#fff}} .d{{color:#a5adbd}}
.ok{{color:#5fd68a;font-weight:700}} .no{{color:#ff8a80;font-weight:700}} .x{{color:#b9bfcc}}</style>
<svg width="{w:.0f}" height="{h:.0f}"><defs>{heads}</defs><image href="data:image/png;base64,{picture}" width="{w:.0f}" height="{h:.0f}"/>
{''.join(d.shapes)}{''.join(d.labels)}</svg><aside><h2>{escape(name[:-4])}</h2>
<p class="d">Solid box: biggest pattern. Dashed boxes: smaller patterns inside it. Dotted line: the fall. Arrow: the turn. Ring: green crosses above red.
All numbers are read from this picture, and dates are approximate.</p>{notes}{rejected}</aside>"""
    tall = max(h, 200 + 215 * len(rows) + (200 if "shoulders" in spec else 0) + 230 * len(spec.get("waves", [])) + 80 * len(spec.get("legs", [])) + 30 * len(refused) + (260 if name == SHOE else 0) + 620)
    with tempfile.TemporaryDirectory() as folder:
        html = Path(folder) / "page.html"
        html.write_text(page)
        subprocess.run([CHROME, "--headless", "--hide-scrollbars", f"--window-size={w + SIDE:.0f},{tall:.0f}",
                        f"--screenshot={OUT / name}", html.as_uri()], check=True, capture_output=True)
    print(name, [(k, round(f.match.score), f.fate) for k, _, f in rows])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, spec in json.loads((HERE / "images.json").read_text()).items():
        label(name, spec)


if __name__ == "__main__":
    main()
