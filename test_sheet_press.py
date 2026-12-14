import unittest

import numpy as np

from croquage import apply_croquage
from formed_profile import BlankDesign
from sheet_press import Reposition, SheetPress


class TestSheetPress(unittest.TestCase):
    def test_reordered_u_shares_mesh_and_keeps_each_pose_rigid(self):
        args = (2,'Acier S235JRG2',12)
        blank = BlankDesign([150,150],[[],[],[],[]],*args)
        base,edges = apply_croquage(blank,1,0,22,-180,20,20,count=8)
        d = BlankDesign(base,edges,*args)
        original = SheetPress(d,[],{})
        ids = np.asarray(original.seq.groups[1]).reshape(-1,2,2)
        for indices,feeds in [([0,1,2,3,7,6,5,4],{0,1,2,4,5,6}),([7,0,6,1,5,2,4,3],set())]:
            order = [(1,i) for i in indices]
            flips = {(1,i) for i in range(4,8)}
            part = original.reordered(order,flips)
            direct = SheetPress(d,[],{},order=order,reversed_passes=flips)
            self.assertIsNot(part.seq,original.seq)
            self.assertIs(part.seq.base,original.seq.base)
            self.assertIs(part.tri,original.tri)
            self.assertEqual(part.feeds,feeds)
            previous = None
            for n,key in enumerate(order):
                for angle in (0,abs(edges[1][key[1]][1])):
                    points,tip = part.press(order[:n],key,angle,12)
                    np.testing.assert_allclose(points,direct.press(order[:n],key,angle,12)[0])
                    arc = points[ids[33*key[1]+15]]
                    np.testing.assert_allclose(arc[:,:,1],0,atol=1e-8)
                    self.assertAlmostEqual(arc[:,:,2].max(),tip)
                    self.assertEqual(points[ids[33*key[1]+16],1].mean()<0,key in flips)
                    if not angle and previous is not None:
                        move = Reposition(previous,points,feed=n-1 in feeds)
                        np.testing.assert_allclose(move.at(1),points,atol=1e-8)
                previous = points
            order.clear()
            flips.clear()
            self.assertEqual(len(part.order),8)
            self.assertEqual(len(part.reversed_passes),4)
            self.assertEqual(original.order,d.bend_order())
        with self.assertRaises(ValueError):
            original.reordered(original.order[:-1]+original.order[:1],set())
        with self.assertRaises(ValueError):
            original.reordered(original.order,{(2,1)})
        self.assertEqual(original.reordered(original.order,set()).reversed_passes,set())

    def test_active_arc_and_turnaround(self):
        for side,turn,count in [(1,180,9),(2,-180,8),(3,90,7),(0,-90,6)]:
            with self.subTest(side=side,turn=turn):
                args = (2,'Acier S235JRG2',12)
                blank = BlankDesign([150,150],[[],[],[],[]],*args)
                base,edges = apply_croquage(blank,side,0,22,turn,20,20,count=count)
                press = SheetPress(BlankDesign(base,edges,*args),[],{})
                ids = np.asarray(press.seq.groups[side]).reshape(-1,2,2)
                previous = None
                for n,key in enumerate(press.order):
                    i = key[1]
                    target = abs(edges[side][i][1])
                    for angle in (0,target/2,target):
                        points,tip = press.press(press.order[:n],key,angle,12)
                        arc = points[ids[33*i+15]]
                        np.testing.assert_allclose(arc[:,:,1],0,atol=1e-8)
                        self.assertAlmostEqual(arc[:,:,2].max(),tip)
                        # Avant la rotation de 180° de la vue, Y négatif est devant.
                        toward_tip = points[ids[33*i+16],1].mean()
                        first_half = abs(turn)<180 or n<count//2
                        self.assertEqual(toward_tip<0,first_half)
                        if angle==0 and previous is not None:
                            move = Reposition(previous,points)
                            np.testing.assert_allclose(move.at(1),points,atol=1e-8)
                    previous = points
