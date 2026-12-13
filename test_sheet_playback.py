import unittest

import numpy as np

from formed_profile import BlankDesign
from sheet_cut import cut_mesh
from sheet_playback import Sequence


class TestSequence(unittest.TestCase):
    def setUp(self):
        self.design = BlankDesign([400, 160], [[(40, 90)], [(45, -70)],
                                  [(35, 90), (15, 90)], [(53, 90)]],
                                  3, "Aluminium 5083 H111", 16)

    def test_one_fold_at_a_time(self):
        s = Sequence(self.design, [], {})
        np.testing.assert_allclose(s.frame(0), self.design.mesh(0, gap=1)[0], atol=1e-8)
        first = s.frame(1)
        np.testing.assert_allclose(first[s.groups[0]], s.base[s.groups[0]])
        np.testing.assert_allclose(first[s.groups[1]], s.frame(0)[s.groups[1]])
        self.assertEqual(s.order[2:4], [(2, 1), (2, 0)])
        self.assertLess(s.frame(1.5)[s.groups[1], 2].min(), -5)
        np.testing.assert_allclose(s.frame(5), s.base)

    def test_machining_and_reliefs_follow_sheet(self):
        cuts = [["circle", 0, 0, 6], ["rect", -205, -10, -180, 10]]
        options = dict(gap=1., relief="round", size=3., depth=5.)
        s = Sequence(self.design, cuts, options)
        final, faces = cut_mesh(self.design, cuts, **options)
        np.testing.assert_allclose(s.frame(5), final, atol=1e-8)
        np.testing.assert_array_equal(s.faces, faces)
        np.testing.assert_allclose(np.ptp(s.frame(0), axis=0), [*self.design.flat, 3], atol=1e-8)
        # Le perçage au milieu du fond reste fixe pendant les rotations.
        center = np.linalg.norm(final[:, :2], axis=1) < 7
        self.assertTrue(center.any())
        np.testing.assert_allclose(s.frame(3.5)[center], final[center], atol=1e-8)

    def test_corner_interference_only_under_load(self):
        from sheet_contacts import FoldContacts
        d=BlankDesign([400,220], [[(50,90),(20,90)] for _ in range(3)]+[[]],
                      1.5,"Acier S235JRG2",12)
        for gap in (1.,5.):
            seq=Sequence(d,[],{"gap":gap})
            detector=FoldContacts(seq)
            i=len(seq.order)-1
            for turn in (90,92,90):
                points=seq.frame(i,active=seq.order[i],angle=turn)
                self.assertEqual(bool(detector.detect(i,points)),gap==1 and turn==92)

    def test_empty_sheet(self):
        with self.assertRaisesRegex(ValueError, "au moins un pli"):
            Sequence(BlankDesign([400, 160], [[], [], [], []], 3, "Autre matière", 16), [], {})
