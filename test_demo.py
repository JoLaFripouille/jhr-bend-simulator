"""Tests hors écran, sans fichiers CAO externes."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.GC import GC_MakeArcOfCircle
from OCP.gp import gp_Pnt, gp_Vec
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.IFSelect import IFSelect_RetDone

from m01 import M01
from step_import import read_step


def u_profile():
    """Profil témoin de 2 mm, rayons 4 et 6, longueur 120."""
    wire = BRepBuilderAPI_MakeWire()
    point = gp_Pnt(-6, 25, 0)
    def edge(x, y, mid=None):
        nonlocal point
        end = gp_Pnt(x, y, 0)
        if mid:
            curve = GC_MakeArcOfCircle(point, gp_Pnt(*mid, 0), end).Value()
            line = BRepBuilderAPI_MakeEdge(curve)
        else:
            line = BRepBuilderAPI_MakeEdge(point, end)
        wire.Add(line.Edge())
        point = end
    a, b = 6 / np.sqrt(2), 4 / np.sqrt(2)
    edge(-6, 0)
    edge(0, -6, (-a, -a))
    edge(50, -6)
    edge(56, 0, (50+a, -a))
    edge(56, 25)
    edge(54, 25)
    edge(54, 0)
    edge(50, -4, (50+b, -b))
    edge(0, -4)
    edge(-4, 0, (-b, -b))
    edge(-4, 25)
    edge(-6, 25)
    face = BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, 120)).Shape()


class DemoTest(unittest.TestCase):
    def test_closed_tray_and_flat(self):
        part = M01()
        edges = np.vstack([part.tri[:, [i, (i+1)%3]] for i in range(3)])
        counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)[1]
        self.assertTrue(np.all(counts == 2))
        self.assertAlmostEqual(np.ptp(part.shape([0]*5)[:, 2]), 3)
        np.testing.assert_allclose(part.shape([90]*5), part.points)

    def test_neutral_step(self):
        with TemporaryDirectory() as folder:
            for ext in (".step", ".stp"):
                path = Path(folder) / ("U test" + ext)
                writer = STEPControl_Writer()
                writer.Transfer(u_profile(), STEPControl_AsIs)
                self.assertEqual(writer.Write(str(path)), IFSelect_RetDone)
                sheet = read_step(path)
                self.assertAlmostEqual(sheet.width, 120)
                self.assertEqual(len(sheet.bends), 2)
                for bend in sheet.bends:
                    self.assertAlmostEqual(bend.thickness, 2)
                    self.assertAlmostEqual(bend.inner_radius, 4)
