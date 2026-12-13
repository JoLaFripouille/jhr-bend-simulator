import unittest
from math import sqrt

import numpy as np

from imported import ImportedSheet, ParallelBend
from mesh_collision import penetrates


class ImportedGeometryTest(unittest.TestCase):
    def test_partial_bend_keeps_previous_flange_and_folds_the_radius(self):
        radius = 4.5
        distance = radius / sqrt(2)
        vertices = np.array([
            (0., -radius, 20.),
            (0., 30., 0.),
            (0., 80. + distance, radius - distance),
            (0., 80. + radius, 20.),
        ])
        bends = (ParallelBend(0, radius, -1, 2.5, 2), ParallelBend(80, radius, 1, 2.5, 2))
        sheet = ImportedSheet("Profil témoin", vertices, np.empty((0, 3)), bends)
        flat = sheet.shape_at((0, 0))
        np.testing.assert_allclose(flat[:, 2], 0, atol=1e-8)
        self.assertGreater(flat[2, 1], 80)
        halfway = sheet.shape_at((90, 45))
        np.testing.assert_array_equal(halfway[:2], vertices[:2])
        self.assertGreater(halfway[3, 2], halfway[2, 2])
        self.assertLess(halfway[3, 2], vertices[3, 2])
        np.testing.assert_array_equal(sheet.shape_at((90, 90)), vertices)

    def test_tool_contact_and_triangle_crossing(self):
        rectangle = ((0., 0.), (2., 0.), (2., 2.), (0., 2.))
        span = (-1., 1.)
        mesh = np.array([[(-4., -1., 0.), (4., -1., 0.), (0., 4., 0.)]])
        self.assertFalse(penetrates(mesh, span, rectangle))
        mesh[:, :, 2] += 1
        # Les sommets sont hors du volume, mais l'intérieur du triangle le traverse.
        self.assertTrue(penetrates(mesh, span, rectangle))


if __name__ == "__main__":
    unittest.main()
