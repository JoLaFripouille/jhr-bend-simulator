import unittest

from croquage import apply_croquage
from croquage_orders import variants
from formed_profile import BlankDesign


def design(base=(150, 100), edges=None):
    return BlankDesign(base, edges or [[], [], [], []], 2., "Autre matière", 12)


def arc(d, side, n, turn=180, radius=20):
    return design(*apply_croquage(d, side, 0, radius, turn, 30, 30, count=n))


class OrderTests(unittest.TestCase):
    def test_non_u(self):
        d = arc(design(edges=[[(25, 90)], [], [], []]), 2, 8, 90)
        self.assertEqual(list(variants(d)), [(d.bend_order(), {(2, i) for i in range(8)})])

    def test_odd_u_both_directions_and_alternation(self):
        d = arc(design(), 1, 9)
        orders = list(variants(d))
        self.assertEqual(orders[0][0], d.bend_order())
        self.assertEqual(orders[0][1], {(1, i) for i in range(5, 9)})
        self.assertEqual(orders[1][1], {(1, i) for i in range(4, 9)})
        self.assertEqual(orders[2][0], [(1,i) for i in (8,7,6,5,4,0,1,2,3)])
        self.assertEqual(orders[4][0], [(1,i) for i in (8,7,6,0,1,2,5,3,4)])
        self.assertEqual(orders[4][1], {(1, i) for i in range(4, 9)})
        self.assertEqual(orders[5][0], [(1,i) for i in (0,1,2,8,7,6,3,5,4)])

    def test_returns_and_other_arcs_keep_their_positions(self):
        d = design(edges=[[(80,90),(80,-90),(25,90)], [], [], []])
        d = design(*apply_croquage(d,0,1,60,-180,20,20,count=93))
        d = arc(d, 1, 9, 90)
        default = d.bend_order()
        orders = list(variants(d))
        self.assertEqual(len(orders), 24)
        self.assertEqual(len(set(tuple(order) for order, _ in orders)), 24)
        for order, flips in orders:
            self.assertEqual(order[:11], default[:11])
            self.assertEqual(flips.intersection(default[:11]), {(1, i) for i in range(9)})
            self.assertCountEqual(order, default)
            lo, hi = 1, 93
            for key in order[11:]:
                if key in flips:
                    self.assertEqual(key, (0, hi))
                    hi -= 1
                else:
                    self.assertEqual(key, (0, lo))
                    lo += 1
        self.assertEqual(d.bend_order(), default)

    def test_even_and_small_u(self):
        d = arc(arc(design(), 3, 10), 1, 3, -180)
        for order, flips in variants(d):
            self.assertCountEqual(order, d.bend_order())
            self.assertEqual(len(flips), 6 + int((1,1) in flips))
            self.assertIn((3,9), flips)
            self.assertNotIn((3,0), flips)
