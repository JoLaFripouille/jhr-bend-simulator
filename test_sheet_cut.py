import math
import unittest
import numpy as np

from manifold3d import Error, Manifold, Mesh64

from formed_profile import BlankDesign
from sheet_cut import cut_mesh, cut_targets


class SheetCutTests(unittest.TestCase):
    def solid(self, design, cuts):
        body = Manifold(Mesh64(*cut_mesh(design, cuts)))
        self.assertEqual(body.status(), Error.NoError)
        self.assertGreater(body.volume(), 0)
        return body

    def test_editor_contact_lines(self):
        from sheet_contacts import contact_lines
        for height,expected in [(25,False),(40,True),(25,False)]:
            edges=[[(40,90),(70,90)],[(height,90),(60,90)],[],[]]
            design=BlankDesign([100,400],edges,1.5,"Acier S235JRG2",12)
            marks=contact_lines(*cut_mesh(design,[]))
            self.assertEqual(len(marks)>0,expected)
        # Les triangles contigus du pli et du trou restent neutres.
        self.assertEqual(len(contact_lines(*cut_mesh(design,[("circle",0,0,8)]))),0)
        # Avec R10 le perçage rejoint exactement le chant à X=-10.
        touch=contact_lines(*cut_mesh(design,[("circle",0,0,10)]))
        self.assertTrue(len(touch))
        np.testing.assert_allclose(touch[:,:,0],-10.)

    def test_targeted_cut(self):
        d=BlankDesign([200,100],[[(50,90),(50,90)],[],[],[]],1.5,"Acier S235JRG2",12)
        for cut in (["circle",-75,0,5],["rect",-80,-5,-70,5]):
            self.assertEqual(cut_targets(d,cut),[(-1,-1),(0,1)])
            for target,count in [([],2),([-1,-1],1),([0,1],1)]:
                for progress in (0,.5,1):
                    body=Manifold(Mesh64(*cut_mesh(d,[cut+target],progress=progress)))
                    self.assertEqual(body.status(),Error.NoError)
                    self.assertEqual(body.genus(),count)
                    if progress==1:
                        self.assertEqual(len(body.slice(0).to_polygons()),1 if target==[0,1] else 2)
        outside=BlankDesign([200,100],[[(50,90),(50,-90)],[],[],[]],1.5,"Acier S235JRG2",12)
        self.assertEqual(cut_targets(outside,["circle",-125,0,5]),[(0,1)])
        self.assertEqual(cut_targets(outside,["rect",-155,-3,-144,3]),[(0,1)])
        self.assertEqual(cut_targets(outside,["circle",-160,0,5]),[])
        with self.assertRaises(ValueError):
            cut_mesh(d,[["circle",-75,0,5,0,9]])

    def test_cut_to_vertical_tangent(self):
        d=BlankDesign([200,100],[[(50,90),(50,90)],[],[],[]],1.5,"Acier S235JRG2",12)
        from sheet_playback import Sequence
        cuts=[["circle",-99,0,5,0,0]]
        seq=Sequence(d,cuts,{})
        for progress in (0,.5,1):
            vertices,faces=cut_mesh(d,cuts,progress=progress)
            if progress!=.5:
                np.testing.assert_allclose(seq.frame(progress*len(seq.order)),vertices,atol=1.e-7)
            body=Manifold(Mesh64(vertices,faces))
            self.assertEqual(body.status(),Error.NoError)
            self.assertEqual(body.genus(),1)

    def test_return_and_hole(self):
        edges = [[(30, 90)], [(30, -90)], [(30, 90), (12, 90)], [(30, 90)]]
        design = BlankDesign([400, 160], edges, 3, "Autre matière", 16)
        original = self.solid(design, [])
        hole = ["circle", 0, 0, 10]
        pierced = self.solid(design, [hole])
        self.assertEqual(pierced.genus(), 1)
        self.assertAlmostEqual(original.volume()-pierced.volume(), math.pi*100*3, delta=1)
        notched = self.solid(design, [hole, ["rect", 15, 85, -15, 65]])
        self.assertEqual(notched.genus(), 1)
        # L'entaille enlève également la remontée, au-delà du seul fond.
        self.assertGreater(pierced.volume()-notched.volume(), 30*15*3)

    def test_flat(self):
        design = BlankDesign([400, 160], [[], [], [], []], 3, "Autre matière", 16)
        body = self.solid(design, [["rect", 15, 85, -15, 65]])
        self.assertAlmostEqual(body.volume(), (400*160-30*15)*3)
        with self.assertRaises(ValueError):
            cut_mesh(design, [["circle", 0, 0, 0]])
        with self.assertRaises(ValueError):
            cut_mesh(design, [["rect", -205, -90, 205, 90]])

    def test_free_lip_opposite_flange(self):
        for sign in (-1,1):
            wing=[(40,90*sign),(15,90*sign)]
            d=BlankDesign([400,160],[wing,wing,[(40,-90*sign)],wing],1.5,"Autre matière",12)
            for progress in (0,.5,1):
                points,_,groups=d.mesh(progress,gap=1.)
                ends=points[groups[1]].reshape(-1,2,2,3)[:,:,:,1]
                np.testing.assert_allclose(ends[32:,0,:],ends[32,0,0])
                self.assertLess(ends[-1,1,0],ends[32,1,0]-5)
                body=Manifold(Mesh64(*cut_mesh(d,[],progress=progress)))
                self.assertEqual(body.status(),Error.NoError)

    def test_inside_return_next_to_outward_lip(self):
        for turn in (90,-90):
            inside=[(50,turn),(20,turn)]
            outside=[(50,turn),(20,-turn)]
            d=BlankDesign([400,160],[[],inside,[],outside],1.5,"Acier S235JRG2",12)
            for gap in (.5,1,2):
                for progress in (0,.5,1):
                    p,_,groups=d.mesh(progress,gap=gap)
                    lip=p[groups[1]].reshape(-1,2,2,3)[-2:,1,:,1]
                    np.testing.assert_allclose(lip,80-d.t-gap)
                    solid=Manifold(Mesh64(*cut_mesh(d,[],progress=progress,gap=gap)))
                    self.assertEqual(solid.status(),Error.NoError)
                    self.assertGreater(solid.volume(),0)

    def test_corner_gap(self):
        design = BlankDesign([400,160], [[(30,90)]]*4, 3, "Autre matière", 16)
        for gap in (0., .5, 1., 4.):
            points, _ = cut_mesh(design, [], gap=gap)
            # Les deux sommets intérieurs les plus proches au coin supérieur droit.
            corner = points[(points[:,0]>180)&(points[:,1]>60)&(points[:,2]>28)]
            self.assertEqual(len(corner),4)
            i,j = np.triu_indices(4,1)
            distances = np.linalg.norm(corner[i]-corner[j],axis=1)
            self.assertAlmostEqual(np.min(distances[distances != design.t]),gap)
            np.testing.assert_allclose(np.ptp(points,axis=0),[400,160,30])

    def test_reliefs(self):
        design = BlankDesign([400,160], [[(30,90)]]*4, 3, "Autre matière", 16)
        for progress in (0,.5,1):
            original = Manifold(Mesh64(*cut_mesh(design, [], progress=progress)))
            for relief in ("round", "slot"):
                points, faces = cut_mesh(design, [], progress=progress, relief=relief)
                solid = Manifold(Mesh64(points,faces))
                self.assertEqual(solid.status(), Error.NoError)
                self.assertLess(solid.volume(),original.volume())
                if progress == 0:
                    np.testing.assert_allclose(np.ptp(points,axis=0)[:2], design.flat)
                    xy = points[:,:2]-design.half[:,1]
                    local = xy[(np.linalg.norm(xy,axis=1)<6)&(xy.sum(axis=1)<0)]
                    if relief == "round":
                        self.assertAlmostEqual(np.linalg.norm(local,axis=1).max(),1.5)
                    else:
                        self.assertAlmostEqual(-local.sum(axis=1).min()/math.sqrt(2),5.)
                elif progress == 1:
                    np.testing.assert_allclose(np.ptp(points,axis=0),[400,160,30])

    def test_only_adjacent_edges(self):
        for edges in [[[],[],[],[]], [[(30,90)],[(30,90)],[],[]]]:
            design = BlankDesign([400,160], edges, 3, "Autre matière", 16)
            p,t = cut_mesh(design,[])
            q,u = cut_mesh(design,[],gap=3,relief="slot")
            np.testing.assert_array_equal(p,q)
            np.testing.assert_array_equal(t,u)
        tray = BlankDesign([400,160], [[(30,90)]]*4, 3, "Autre matière", 16)
        for params in (dict(gap=-1), dict(gap=200), dict(progress=1.1),
                       dict(relief="round",size=0),dict(relief="slot",depth=180)):
            with self.assertRaises(ValueError):
                cut_mesh(tray, [], **params)
