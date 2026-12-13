import unittest
import numpy as np
from stretch import shifted, shifted_many, planes, coplanar_faces, face_mask
from formed_profile import BlankDesign
from sheet_cut import cut_mesh


class StretchTest(unittest.TestCase):
    def setUp(self):
        edges=[[(40,90),(15,-90)] for _ in range(4)]
        edges[2]=[(40,-90),(12,90)]
        self.d=BlankDesign([400,100],edges,1.5,"Acier S235JRG2",12)

    def wings(self,d):
        p,_,groups=d.mesh(gap=1)
        return [p[g]+d.shift_center() for g in groups]

    def test_wall_chain(self):
        before=self.wings(self.d)
        for shift in (-5,10):
            d=shifted(self.d,(2,0,"wall"),shift)
            after=self.wings(d)
            for i in (0,1,3):
                np.testing.assert_allclose(before[i],after[i],atol=1.e-8)
            np.testing.assert_allclose(before[2]+[0,-shift,0],after[2],atol=1.e-8)
            self.assertEqual(self.d.edges,d.edges)
            for progress in (0,1):
                cut_mesh(d,[],progress=progress,relief="round")

    def test_end(self):
        before=self.wings(self.d)
        d=shifted(self.d,(3,1,"end1"),5)
        after=self.wings(d)
        np.testing.assert_allclose(before[3][:132],after[3][:132])
        np.testing.assert_allclose(before[3][-2:]+[5,0,0],after[3][-2:])
        for i in (0,1,2):
            np.testing.assert_allclose(before[i],after[i])

    def test_group_offsets(self):
        keys={k for k,*_ in planes(self.d) if k[2]=="wall"}
        self.assertEqual(len(keys),8)
        for value in (4,-3):
            moved=shifted_many(self.d,keys,value)
            np.testing.assert_allclose(moved.base,self.d.base+2*value)
            for edge in moved.edges:
                self.assertAlmostEqual(edge[0][0],40+value)
            np.testing.assert_allclose(self.d.base,[400,100])

    def test_coplanar_selection(self):
        points,faces=mesh=cut_mesh(self.d,[])
        def seed(side):
            for key,a,b,n,_ in planes(self.d):
                if key==(side,1,"wall"):
                    return points[faces][face_mask(points[faces],a,b,n)][0]
        def selection(*sides):
            return {key for key,*_ in coplanar_faces(self.d,mesh,[seed(i) for i in sides])}
        self.assertEqual(selection(),set())
        self.assertEqual(selection(0),{(i,1,"wall") for i in (0,1,3)})
        self.assertEqual(selection(0,2),{(i,1,"wall") for i in range(4)})
