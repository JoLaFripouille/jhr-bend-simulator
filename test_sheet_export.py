import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import ezdxf
import numpy as np
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

from formed_profile import BlankDesign
from sheet_export import export_dxf, export_step, _mesh


class ExportTests(unittest.TestCase):
    def setUp(self):
        edges = [[(30,90)], [(30,90)], [(30,90),(12,90)], [(30,-90)]]
        self.design = BlankDesign([400,160],edges,3,"Autre matière",16)
        self.args = (self.design, [["circle",0,0,10]], dict(relief="round"))

    def test_dxf(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"Développé.dxf"
            export_dxf(path,*self.args)
            doc = ezdxf.readfile(path)
            self.assertEqual(doc.units, ezdxf.units.MM)
            outlines = doc.modelspace().query('LWPOLYLINE[layer=="DECOUPE"]')
            self.assertEqual(len(outlines),2)
            self.assertTrue(all(loop.closed for loop in outlines))
            points = np.vstack([loop.get_points("xy") for loop in outlines])
            np.testing.assert_allclose(np.ptp(points,axis=0),self.design.flat)
            self.assertEqual(len(doc.modelspace().query('LINE[layer=="PLI_HAUT"]')),4)
            self.assertEqual(len(doc.modelspace().query('LINE[layer=="PLI_BAS"]')),1)

    def test_dxf_superposed_pans(self):
        design=BlankDesign([200,100],[[(50,90),(50,90)],[],[],[]],1.5,"Acier S235JRG2",12)
        with TemporaryDirectory() as folder:
            for target in ([],[-1,-1],[0,1]):
                path=Path(folder)/"Développé.dxf"
                export_dxf(path,design,[["circle",-75,0,5]+target],{})
                doc=ezdxf.readfile(path)
                loops=doc.modelspace().query('LWPOLYLINE[layer=="DECOUPE"]')
                centers=[]
                for loop in loops:
                    xy=np.array(loop.get_points("xy"))
                    if np.ptp(xy[:,0])<11:
                        centers.append((xy[:,0].min()+xy[:,0].max())/2)
                self.assertEqual(len(centers),1 if target else 2)
                self.assertEqual(any(abs(x+75)<.01 for x in centers),target!=[0,1])
                self.assertEqual(any(x < -100 for x in centers),target!=[-1,-1])

    def test_step(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"Pièce.step"
            export_step(path,*self.args)
            reader = STEPControl_Reader()
            self.assertEqual(reader.ReadFile(str(path)), IFSelect_RetDone)
            reader.TransferRoots()
            shape = reader.OneShape()
            self.assertTrue(BRepCheck_Analyzer(shape).IsValid())
            solids = TopExp_Explorer(shape, TopAbs_SOLID)
            self.assertTrue(solids.More())
            solids.Next()
            self.assertFalse(solids.More())
            mass = GProp_GProps()
            BRepGProp.VolumeProperties_s(shape, mass)
            self.assertAlmostEqual(mass.Mass(), _mesh(*self.args,1)[2].volume(),delta=.01)
