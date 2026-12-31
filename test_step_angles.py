import unittest
from pathlib import Path
import numpy as np
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.gp import gp_Pnt, gp_Vec
from OCP.GC import GC_MakeArcOfCircle
from step_import import subshapes, TopAbs_FACE, TopoDS
from step_drawing import batch_design
from formed_profile import BlankDesign
from sheet_press import SheetPress


class RadiusTests(unittest.TestCase):
    def test_inox316_generic_chart_without_steel_ratio_or_generic_loss(self):
        from bend_rule import estimated_radius
        self.assertEqual(estimated_radius("Inox 304",12,1),2.52)
        self.assertEqual(estimated_radius("Acier S235JRG2",12,1),1.92)
        self.assertEqual(estimated_radius("Inox 316",12,1,1.5),2.3)
        self.assertEqual(estimated_radius("Inox 316",12,1,1.5,60),2.)
        self.assertEqual(estimated_radius("Inox 316",12,3,1.5),3.)
        for v in (12,16):
            self.assertIsNone(estimated_radius("Inox 316",v,1))
            d=BlankDesign([100,80],[[[30,90]],[],[],[]],1.5,"Inox 316",v,
                          step_mesh={"radius":1.5})
            bend=d.profiles[0].bends[0]
            r={12:2.,16:2.6}[v]
            self.assertEqual(bend.inner_radius,r)
            self.assertAlmostEqual(bend.allowance,np.pi/2*(r+.44*1.5))
            self.assertIn("sans abaque",d.note)


def coupon(turn, left=0, reverse_left=False, right_length=35):
    wire=BRepBuilderAPI_MakeWire()
    def path(sign,angle,r):
        a=np.radians(angle)
        def point(u,length=0.):
            height=-r*np.cos(u)+length*np.sin(u)
            if reverse_left and sign<0:
                height=-13-height
            return gp_Pnt(float(sign*(70+r*np.sin(u)+length*np.cos(u))),
                          float(height),0.)
        return [point(0),point(a/2),point(a),point(a,right_length if sign>0 else 35)] if angle else [point(0)]
    def line(a,b):
        wire.Add(BRepBuilderAPI_MakeEdge(a,b).Edge())
    def edge(points,reverse):
        if len(points)==1:return
        a,m,b,c=points
        if reverse:line(c,b)
        arc=GC_MakeArcOfCircle(b,m,a) if reverse else GC_MakeArcOfCircle(a,m,b)
        wire.Add(BRepBuilderAPI_MakeEdge(arc.Value()).Edge())
        if not reverse:line(b,c)
    l,r=path(-1,left,5),path(1,turn,5)
    L,R=path(-1,left,8),path(1,turn,8)
    if reverse_left:l,L=L,l
    edge(l,True)
    line(l[0],r[0])
    edge(r,False)
    line(r[-1],R[-1])
    edge(R,True)
    line(R[0],L[0])
    edge(L,False)
    line(L[-1],l[-1])
    solid=BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(),gp_Vec(0,0,120)).Shape()
    return solid,[TopoDS.Face_s(f) for f in subshapes(solid,TopAbs_FACE)]


class StepAngles(unittest.TestCase):
    def test_graph_largest_face_at_end(self):
        data=batch_design(Path("Z.step"),geometry=coupon(58,103,True,right_length=200))
        raw=data["step_mesh"]
        self.assertEqual([j["parent"] for j in raw["graph"]],[0,1])
        design=BlankDesign(data["base"],data["edges"],3,"À renseigner",24,step_mesh=raw)
        press=SheetPress(design,[],data["corners"])
        self.assertEqual(press.order,[(0,1),(0,0)])
        np.testing.assert_allclose(press.targets,[77,122])
        graph=press.seq.graph
        root=np.array(raw["panels"])==0
        np.testing.assert_allclose(press.points[root],press.seq.frame(2)[root],atol=1e-6)

    def test_graph_opposite_flanks(self):
        from sheet_press import Reposition
        data=batch_design(Path("Z.step"),geometry=coupon(58,103,True))
        raw=data["step_mesh"]
        self.assertEqual([j["parent"] for j in raw["graph"]],[0,0])
        # Le contrôle d'identité impose explicitement le même rayon que le coupon.
        design=BlankDesign(data["base"],data["edges"],3,"À renseigner",24,nose=5,step_mesh=raw)
        press=SheetPress(design,[],data["corners"])
        for order in (press.order,press.order[::-1]):
            part=press.reordered(order,{order[1]})
            graph=part.seq.graph
            np.testing.assert_allclose(part.seq.frame(2),graph.p+graph.shift,atol=1e-6)
            self.assertAlmostEqual(np.ptp(part.points[:,2]),3,places=5)
            self.assertAlmostEqual(max(graph.size),210+np.radians(161)*(5+.44*3),places=5)
            first,_=part.press([],order[0],180-part.targets[0],24)
            second,_=part.press(order[:1],order[1],0,24)
            Reposition(first,second)

    def test_roundtrip(self):
        for angles in [(5,), (36.043642,), (90,), (125,), (170,), (55,90), (42,103)]:
            with self.subTest(angles=angles):
                data=batch_design(Path("angle.step"),geometry=coupon(*angles))
                raw=data["step_mesh"]
                design=BlankDesign(data["base"],data["edges"],3,"À renseigner",5/.16,step_mesh=raw)
                press=SheetPress(design,[],data["corners"])
                np.testing.assert_allclose(sorted(press.targets),sorted(180-a for a in angles))
                self.assertAlmostEqual(np.ptp(press.points[:,2]),3,places=5)
                np.testing.assert_allclose(press.seq.frame(len(angles)),raw["points"],atol=.011)
