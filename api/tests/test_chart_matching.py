"""Matching on the Superchart: price and MACD by their moves, ADX and DI children first."""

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
# Two tops at one level between two lows.
DOUBLE_TOP = path(0, -1, 1, 0.65, 1, -1, 0.3)


class ComposeTest(unittest.TestCase):
    def test_double_top_is_one_child(self):
        y = path(-1, 1, 0.65, 1, -1)
        self.assertEqual([c.name for c in cm.compose(y, 0, len(y) - 1, cm.turns(y, 0.1))],
                         ["rise", "double top", "drop"])

    def test_children_tile_their_parent(self):
        for part in cm.legs(PRICE) + cm.legs(DOUBLE_TOP):
            self.assertEqual(part.kids[0].start, part.start)
            self.assertEqual(part.kids[-1].end, part.end)
            for a, b in zip(part.kids, part.kids[1:]):
                self.assertEqual(a.end, b.start)

    def test_leg_children(self):
        self.assertEqual([(p.label, p.names) for p in cm.legs(PRICE)],
                         [("rise", ("rise", "drop", "rise")), ("fall", ("drop", "rise", "drop"))])


class MovesTest(unittest.TestCase):
    def run_of(self, y, n, kind="price", other=None):
        """The run of n moves over the whole series."""
        return next(s for s in cm.shapes("x", kind, np.asarray(y, dtype=float), 0, other)
                    if len(s.legs) == n and s.start == 0 and s.end == len(y) - 1)

    def test_turns_are_named(self):
        names = [p.kids[0].name for p in self.run_of(DOUBLE_TOP, 6, "macd").legs]
        self.assertEqual(names, ["drop", "rise", "drop", "rise to double top", "drop", "rise"])
        # The MACD makes a higher low while price makes a lower low.
        macd, price = path(0.5, -1, 1, -0.6, 0.5), path(0.5, -1, 1, -1.4, 0.5)
        self.assertEqual(self.run_of(macd, 4, "macd", price).legs[2].kids[0].name, "drop to divergent low")
        self.assertEqual(self.run_of(macd, 4, "macd", macd).legs[2].kids[0].name, "drop")

    def test_noise_and_length_do_not_hide_a_shape(self):
        rng = np.random.default_rng(0)
        long = path(0, -1.0, -0.4, -0.9, 0.2, -1.5, bars=60)
        long = long + 0.02 * rng.normal(size=len(long))
        g = next(g for g in cm.match([chart("1", long), chart("2", path(0, -1.0, -0.4, -0.9, 0.2, -1.5))]).groups
                 if g.kind == "price")
        self.assertEqual(g.legs, ["fall", "rise", "fall", "rise", "fall"])
        self.assertGreater(g.similarity, 0.85)

    def test_same_moves_other_proportions_fail(self):
        # An even hill is not a quick pop and a long slide.
        hill = self.run_of(np.r_[np.linspace(0, 1, 50), np.linspace(1, 0, 50)[1:]], 2)
        pop = self.run_of(np.r_[np.linspace(0, 1, 20), np.linspace(1, 0, 80)[1:]], 2)
        self.assertLess(1 - cm.compare(hill, pop).max(), cm.needed(hill))

    def test_every_move_is_boxed_and_numbered(self):
        result = cm.match([chart("1", PRICE), chart("2", OTHER), chart("3", PRICE * 1.5, scale=40)])
        g = next(g for g in result.groups if g.kind == "price")
        self.assertEqual({m.chart for m in g.members}, {"1", "3"})
        self.assertEqual(g.missing, ["Open 2"])
        for c in ("1", "3"):
            mine = [b for b in result.charts[c].price if b.label.startswith(g.letter)]
            parent, = [b for b in mine if not b.dashed]
            kids = [b for b in mine if b.dashed]
            self.assertEqual([b.label for b in kids],
                             [f"{g.letter}{x}" for x in ("1 ↑", "2 ↓", "3 ↑", "4 ↓ double bottom", "5 ↑", "6 ↓")])
            self.assertEqual((kids[0].start, kids[-1].end), (parent.start, parent.end))

    def test_macd_matches_by_moves(self):
        result = cm.match([chart("1", PRICE, macd=DOUBLE_TOP), chart("2", OTHER, macd=-DOUBLE_TOP),
                           chart("3", PRICE, macd=DOUBLE_TOP * 3)])
        g = next(g for g in result.groups if g.kind == "macd")
        self.assertEqual({m.chart for m in g.members}, {"1", "3"})
        self.assertIn("double top", g.explanation)


class MatchTest(unittest.TestCase):
    def test_children_first_then_parent(self):
        a, = [s for s in cm.shapes("a", "adx", PRICE) if len(s.legs) == 2]
        b, = [s for s in cm.shapes("b", "adx", PRICE * 2) if len(s.legs) == 2]
        self.assertLess(cm.compare(a, b).max(), 0.05)
        # Same parent legs, rise then fall, but none of the children pair: the parents are never compared.
        plain, = [s for s in cm.shapes("c", "adx", path(0, 1.0, -0.6, bars=80)) if len(s.legs) == 2]
        self.assertEqual(plain.parents, a.parents)
        e = cm.compare(a, plain)
        self.assertTrue(e is None or 1 - e.max() < cm.MIN_SIMILARITY)

    def test_choppy_copy_fails(self):
        smooth, = [s for s in cm.shapes("a", "adx", PRICE) if len(s.legs) == 2]
        noisy = PRICE + 0.03 * np.sin(np.arange(len(PRICE)) * 1.7)
        rough = [s for s in cm.shapes("b", "adx", noisy) if s.parents == smooth.parents]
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
