import json
import unittest

from croquage import apply_croquage, groups, group_at, remap_features
from formed_profile import BlankDesign


def design(base=(150, 100), edges=None, trims=None):
    return BlankDesign(base, edges or [[], [], [], []], 2., "Autre matière", 12, trims=trims)


class CroquageTests(unittest.TestCase):
    def test_round_trip_and_resize(self):
        for side in range(4):
            for sign in (-1, 1):
                with self.subTest(side=side, sign=sign):
                    base, edges = apply_croquage(design(), side, 0, 60, sign*180, 20, 20)
                    d = design(*json.loads(json.dumps([base, edges])))
                    arc, = groups(d)
                    self.assertAlmostEqual(arc.pitch, 2., delta=.02)
                    self.assertAlmostEqual(arc.turn, sign*180)
                    self.assertAlmostEqual(arc.outer_radius, 60)
                    self.assertEqual(arc.angles[0]*2, arc.angles[1])
                    self.assertEqual(arc.angles[0], arc.angles[-1])
                    self.assertAlmostEqual(sum(arc.pitches), d.flat[side//2]-40-d.profiles[side].bends[0].allowance)
                    i = arc.count//2
                    self.assertEqual(group_at(d, side, i), arc)
                    larger = design(*apply_croquage(d, side, i, 125, sign*180, arc.before, arc.after))
                    resized, = groups(larger)
                    self.assertGreater(resized.count, 128)
                    self.assertAlmostEqual(resized.before, 20)
                    self.assertAlmostEqual(resized.after, 20)
                    self.assertAlmostEqual(resized.outer_radius, 125)
                    section = larger.branch(side)
                    self.assertAlmostEqual((sign*section[:,:,1]).max()+1, 250)
                    self.assertAlmostEqual(section[:,:,0].max()+20, 145, delta=.01)

    def test_convert_with_returns_and_features(self):
        d = design(edges=[[(80,90), (80,-90), (25,90)], [], [], []], trims={"0/2/0": 3.})
        base, edges = apply_croquage(d, 0, 1, 60, -180, 20, 20, count=93)
        cuts = [["circle", 0, 5, 1, 0, 1], ["rect", 0, 5, 2, 6, 0, 2]]
        changed, projections, trims = remap_features(d, 0, 1, base, edges, cuts, {(0, 2, "x")})
        self.assertEqual([c[-1] for c in changed], [93, 94])
        self.assertEqual(projections, {(0, 94, "x")})
        self.assertEqual(trims, {"0/94/0": 3.})
        self.assertEqual(cuts[0][-1], 1)
        p = design(base, edges, trims)
        order = p.bend_order()
        self.assertEqual([i for s, i in order], [94, 0, *range(93, 47, -1), *range(1, 48)])
        self.assertEqual(groups(p)[0].count, 93)
        self.assertEqual(d.edges[0][1], (80, -90))
        converted = design(*apply_croquage(p, 0, 1, 60, -90, 20, 20))
        self.assertAlmostEqual(groups(converted)[0].turn, -90)
        self.assertEqual(converted.edges[0][-1], (25, 90))

    def test_ordinary_bends_and_invalid_inputs(self):
        d = design(edges=[[(10,15), (20,30), (10,15)], [], [], []])
        self.assertEqual(groups(d), [])
        self.assertEqual(d.bend_order(), [(0,2), (0,1), (0,0)])
        for args in [(3,90,10,10), (10,0,10,10), (10,90,0,10), (10,90,10,10,.001)]:
            with self.assertRaises(ValueError):
                apply_croquage(d, 0, 1, *args)
