"""Contrôle du stock et des transferts sur la géométrie synthétique."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from atelier import load, needs_for
from handling import Transfer
from lvd import DATA
from m01 import M01
from planning import choose,open_line


class PlanningTest(unittest.TestCase):
    def setUp(self):
        with TemporaryDirectory() as folder:
            self.data=load(Path(folder)/"atelier.json")
        self.part=M01()
        self.profiles={ref:row for row in DATA["profiles"] for ref,name in row["refs"].items()
                       if ref.startswith("TP") and name.endswith("10W")}

    def plan(self):
        return choose(self.part,self.data,self.profiles,"Aluminium 5083 H111",6)

    def test_open_line(self):
        self.assertEqual(open_line(2000,self.data)[0],(510,)*4)
        self.data["machines"][0]["length"]=2000
        self.assertEqual(sum(open_line(2000,self.data)[0]),2000)
        self.assertFalse(open_line(2001,self.data)[0])

    def test_fixed_line(self):
        plan=self.plan()
        self.assertEqual(plan.opening,16)
        self.assertEqual(sum(bool(t) for t in plan.turns),3)
        self.assertLess(plan.order.index(0),plan.order.index(1))
        def pose(i,a):
            p=self.part.press(plan.order[:i],plan.order[i],a,plan.opening)[0]
            p[:,:2]*=-1
            x,group=plan.stations[int(i<2)]
            p[:,0]+=x+sum(group)/2
            return p
        for i,angle in enumerate(plan.turns):
            a,b=pose(i,90),pose(i+1,0)
            move=Transfer(a,b,angle)
            np.testing.assert_allclose(move.at(0),a,atol=.001)
            np.testing.assert_allclose(move.at(1),b,atol=.001)

    def test_reservations_and_capacity(self):
        rows=self.data["stocks"]["Table 1"]
        for key,q in needs_for("TP00099","TP00007",self.plan().stations).items():
            rows.append([*key,q,0])
        self.assertEqual(self.plan().punch,"TP00007")
        rows[0][-1]=1
        with self.assertRaises(ValueError):
            self.plan()
        rows.clear()
        self.data["machines"][0]["length"]=2600
        with self.assertRaises(ValueError):
            self.plan()
