import unittest
from dataclasses import replace
from math import atan2, degrees, dist
from pathlib import Path
from tempfile import TemporaryDirectory

from collision import inspect, profile_gap
from geometry import bend
from model import Segment, Setup, Sheet, Tooling


class PrototypeTest(unittest.TestCase):
    def setUp(self):
        self.sheet = Sheet()
        self.tooling = Tooling()
        self.setup = Setup()

    def frame(self, angle):
        return bend(self.sheet, self.tooling, angle)

    def test_round_trip_of_moved_segments(self):
        setup = replace(self.setup, punch_b=Segment(37.5), die_a=Segment(-60))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "setup.json"
            self.setup.save(path)
            setup.save(path)
            self.assertEqual(Setup.load(path), setup)

    def test_invalid_span_and_file_version(self):
        with self.assertRaises(ValueError):
            Segment(10, -2)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "setup.json"
            path.write_text('{"version": 2}', encoding="utf-8")
            with self.assertRaises(ValueError):
                Setup.load(path)

    def test_section_thickness_and_bend_angles(self):
        flat = self.frame(0)
        for angle in (0, 15, 45, 80, 90):
            with self.subTest(angle=angle):
                frame = self.frame(angle)
                for inner, outer in zip(frame.inner, frame.outer):
                    self.assertAlmostEqual(dist(inner, outer), 2)
                last, end = frame.outer[-2:]
                actual = 2 * degrees(atan2(end[1] - last[1], end[0] - last[0]))
                self.assertAlmostEqual(actual, angle)
                middle = [(0.5 * (y1 + y2), 0.5 * (z1 + z2))
                          for (y1, z1), (y2, z2) in zip(frame.inner, frame.outer)]
                length = sum(dist(a, b) for a, b in zip(middle, middle[1:]))
                self.assertAlmostEqual(length, dist(*flat.outer), delta=0.001)
        formed = self.frame(90)
        self.assertAlmostEqual(dist(formed.inner[25], (0, formed.punch_z + 2)), 2)

    def test_punch_follows_sheet_and_descends_in_nominal_setup(self):
        previous = float("inf")
        for angle in range(91):
            frame = self.frame(angle)
            self.assertLess(frame.punch_z, previous)
            self.assertAlmostEqual(frame.punch_z, min(point[1] for point in frame.inner))
            self.assertEqual(inspect(self.sheet, self.tooling, self.setup, frame).kind, "clear")
            previous = frame.punch_z

    def test_profile_separation_contact_and_penetration(self):
        box = ((0, 0), (1, 0), (1, 1), (0, 1))
        for dy, expected in ((2, 1), (1, 0), (0.25, -0.75)):
            shifted = tuple((y + dy, z) for y, z in box)
            self.assertAlmostEqual(profile_gap(box, shifted), expected)

    def test_collision_margin_and_unverified(self):
        normal = self.frame(42)
        for setup, frame, kind in (
            (replace(self.setup, punch_b=Segment(30)), normal, "collision"),
            (replace(self.setup, die_b=Segment(40.5)), normal, "margin"),
            (replace(self.setup, die_a=Segment(-250), die_b=Segment(250)), normal, "unverified"),
            (self.setup, replace(normal, punch_z=normal.punch_z - 1), "collision"),
        ):
            with self.subTest(kind=kind, setup=setup):
                self.assertEqual(inspect(self.sheet, self.tooling, setup, frame).kind, kind)


if __name__ == "__main__":
    unittest.main()
