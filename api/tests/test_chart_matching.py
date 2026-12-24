"""Matching on the Superchart: children composed and matched first, then the parents they belong to."""

import unittest

import numpy as np

from app.schemas.chart_matching import MatchChart
from app.services import chart_matching_service as cm

DAY = 86_400


def path(*points, bars=40):
    """A piecewise straight path through the points, `bars` bars per leg."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        out.extend(np.linspace(a, b, bars + 1)[1:])
    return np.array(out, dtype=float)


def chart(id_, y, macd=None, scale=1.0):
    y = np.asarray(y, dtype=float)
    close = np.exp(y) * scale
    times = [i * DAY for i in range(len(y))]
    macd = list(macd) if macd is not None else list(y - y.mean())
    return MatchChart(id=id_, label=f"Open {id_}", times=times, close=close.tolist(), high=(close * 1.01).tolist(),
                      low=(close * 0.99).tolist(), macd=macd, adx=[], plus_di=[], minus_di=[])


# Price: a rise with one pullback (three children), then a fall with one bounce (three children).
PRICE = path(0, 0.6, 0.35, 1.0, 0.45, 0.7, -0.6)
# One long fall: a single leg, so no price shape of two or more legs.
OTHER = path(0, -1.0, -0.8, -1.6)
# MACD: a mountain from a low to a low with two tops at one level inside, then a last mountain to the edge.
DOUBLE_TOP = path(0, -1, 1, 0.65, 1, -1, 0.3)


class ComposeTest(unittest.TestCase):
    def test_double_top_is_one_child(self):
        first, last = cm.mountains(DOUBLE_TOP)
        self.assertEqual(first.names, ("rise", "double top", "drop"))
        self.assertEqual((first.start, first.end), (40, 200))  # low to low
        self.assertEqual(last.end, len(DOUBLE_TOP) - 1)  # the last mountain runs to the right edge

    def test_divergent_low_is_one_child(self):
        # The MACD makes a higher low while price makes a lower low.
        macd = path(0, -1, 0.0, -0.4, 1.0, -1.2, 0)
        price = path(0, -1, 0.0, -1.4, 1.0, -1.6, 0)
        self.assertEqual(cm.mountains(macd, 0, price)[0].names, ("divergent low", "rise", "drop"))
        # Without the price going the other way it is a plain rise and drop.
        self.assertEqual(cm.mountains(macd, 0, macd)[0].names[0], "rise")

    def test_children_tile_their_parent(self):
        for part in cm.legs(PRICE) + cm.mountains(DOUBLE_TOP):
            self.assertEqual(part.kids[0].start, part.start)
            self.assertEqual(part.kids[-1].end, part.end)
            for a, b in zip(part.kids, part.kids[1:]):
                self.assertEqual(a.end, b.start)

    def test_price_children(self):
        self.assertEqual([(p.label, p.names) for p in cm.legs(PRICE)],
                         [("rise", ("rise", "drop", "rise")), ("fall", ("drop", "rise", "drop"))])


class MatchTest(unittest.TestCase):
    def test_children_first_then_parent(self):
        a, = [s for s in cm.shapes("a", "price", PRICE) if len(s.legs) == 2]
        b, = [s for s in cm.shapes("b", "price", PRICE * 2) if len(s.legs) == 2]
        self.assertLess(cm.compare(a, b).max(), 0.05)
        # Same parent legs, rise then fall, but none of the children pair: the parents are never compared.
        plain, = [s for s in cm.shapes("c", "price", path(0, 1.0, -0.6, bars=80)) if len(s.legs) == 2]
        self.assertEqual(plain.parents, a.parents)
        e = cm.compare(a, plain)
        self.assertTrue(e is None or 1 - e.max() < cm.MIN_SIMILARITY)

    def test_same_shape_on_two_charts_with_numbered_children(self):
        result = cm.match([chart("1", PRICE), chart("2", OTHER), chart("3", PRICE * 1.5, scale=40)])
        g = next(g for g in result.groups if g.kind == "price")
        self.assertEqual({m.chart for m in g.members}, {"1", "3"})
        self.assertEqual(g.missing, ["Open 2"])
        self.assertIn("Children matched first", g.explanation)
        names = ["rise", "drop", "rise", "drop", "rise", "drop"]
        for c in ("1", "3"):
            mine = [b for b in result.charts[c].price if b.label.startswith(g.letter)]
            parent = [b for b in mine if not b.dashed]
            kids = {b.label for b in mine if b.dashed}
            self.assertEqual(len(parent), 1)
            # Every child is boxed inside the parent, with the same number on both charts.
            self.assertEqual(kids, {f"{g.letter}{i} {n}" for i, n in enumerate(names, 1)})
            for b in mine:
                self.assertGreaterEqual(b.start, parent[0].start)
                self.assertLessEqual(b.end, parent[0].end)

    def test_macd_mountains_match_on_children(self):
        result = cm.match([chart("1", PRICE, macd=DOUBLE_TOP), chart("2", OTHER, macd=-DOUBLE_TOP),
                           chart("3", PRICE, macd=DOUBLE_TOP * 3)])
        g = next(g for g in result.groups if g.kind == "macd")
        self.assertEqual({m.chart for m in g.members}, {"1", "3"})
        self.assertIn("double top", g.explanation)

    def test_choppy_copy_fails(self):
        smooth, = [s for s in cm.shapes("a", "price", PRICE) if len(s.legs) == 2]
        noisy = PRICE + 0.03 * np.sin(np.arange(len(PRICE)) * 1.7)
        rough = [s for s in cm.shapes("b", "price", noisy) if s.parents == smooth.parents]
        self.assertTrue(rough)
        for s in rough:
            e = cm.compare(smooth, s)
            self.assertTrue(e is None or 1 - e.max() < cm.MIN_SIMILARITY)

    def test_too_few_bars_and_one_chart(self):
        self.assertEqual(cm.match([chart("1", PRICE[:20]), chart("2", PRICE[:20])]).groups, [])
        self.assertEqual(cm.match([chart("1", PRICE)]).groups, [])

    def test_only_bars_on_screen(self):
        a, b = chart("1", np.r_[OTHER, PRICE]), chart("2", PRICE)
        a.start = a.times[len(OTHER)]
        g = next(g for g in cm.match([a, b]).groups if g.kind == "price")
        self.assertGreaterEqual(next(m for m in g.members if m.chart == "1").start, a.start)


if __name__ == "__main__":
    unittest.main()
