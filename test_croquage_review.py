from types import SimpleNamespace
import json,unittest
from pathlib import Path
from jhr_bend import Trial
from croquage_review import choose,turns
from sheet_press import SheetPress
from sheet_pdf import plan_sequence
from croquage_review import remember
from sheet_collision import ToolCheck
from tool_angles import die_section
from test_croquage import design,apply_croquage
class Check:
    station_center=Trial.station_center
    pose=Trial.pose
    locate=Trial.locate
    bend_phase=Trial.bend_phase
    die_shape=Trial.die_shape
    def __init__(self,d):
        self.opening=12
        self.die_angle=78
        self.stations=[(-75,[150])]
        self.segments=[((-75,75),)]
        self.horns=SimpleNamespace(isChecked=lambda:False)
        self.spring=SimpleNamespace(value=lambda:0)
        self.profile=next(p for p in json.loads(Path(__file__).with_name('LVD.json').read_bytes())['profiles'] if 'TP00009' in p['refs'])
        self.part=SheetPress(d,[],{})
        self.order=self.part.order
        self.targets=self.part.targets
        self.moves=Trial.sheet_transfers(self)
        self.bend_lengths=[150]*d.n
        self.high_stops=set()
        self.slider=SimpleNamespace(set_lines=lambda _:None)

class TestReview(unittest.TestCase):
    def trial(self,before):
        return Check(design(*apply_croquage(design(),1,0,12,180,before,10,count=7)))

    def test_reverse_after_collision(self):
        t=self.trial(55)
        initial=ToolCheck(t)
        initial.scan(t)
        self.assertTrue(initial.hits or initial.folds.events)
        c=choose(t)
        self.assertEqual(c.attempts,2)
        self.assertFalse(c.hits or c.folds.events)
        self.assertEqual(t.order[0],(1,0))
        self.assertEqual(t.order[-1],(1,3))
        self.assertEqual(turns(t.part),[2])
        self.assertEqual(t.part.seq.order,t.order)
        editor=SimpleNamespace(design=t.part.design,cuts=[],corners={})
        remember(editor,t.part)
        self.assertEqual(plan_sequence(editor)[0],t.order)
        editor.cuts.append(["circle",0,0,1])
        self.assertIsNone(plan_sequence(editor))

    def test_stop_after_clear_first_cycle(self):
        t=self.trial(10)
        c=choose(t)
        self.assertEqual(c.attempts,1)
        self.assertFalse(c.hits or c.folds.events)
        self.assertEqual(t.order,t.part.design.bend_order())

    def test_asymmetric_u_automatic_and_manual(self):
        from croquage_review import automatic
        from formed_profile import BlankDesign
        from tool_angles import DIES_BY_ANGLE
        d=BlankDesign([150,24],[[],[],[[24.5,90]],[[103.5,90]]],1.5,"Autre matière",12)
        t=Check(d)
        t.spring.value=lambda:2
        t.full_cycle=True
        t.profiles={ref:row for row in json.loads(Path(__file__).with_name("LVD.json").read_bytes())["profiles"]
                    for ref in row["refs"] if ref.startswith("TP")}
        t.punch_ref="TP00001"
        t.die_ref=DIES_BY_ANGLE[78][12]
        c=automatic(t,None,([],3050))
        self.assertFalse(c.hits or c.folds.events)
        self.assertEqual(t.order,[(2,0),(3,0)])
        self.assertEqual(c.mount[0],"TP00005")
        self.assertEqual(t.punch_flips,set(t.order))
        pose=t.pose(1,90)
        self.assertFalse(c.check(*pose,1))
        c.flips.remove(t.order[1])
        self.assertIn("poinçon",c.check(*pose,1))
        self.assertIn(t.order[0],c.flips)
        c.flips.add(t.order[1])
        self.assertFalse(c.check(*pose,1))

    def test_mid_turn_contact(self):
        t=self.trial(10)
        c=ToolCheck(t)
        blocker=t.moves[2].at(.5)
        from manifold3d import Manifold
        c.punch=Manifold.cube((2,2,2),center=True).translate(blocker[0]-[0,0,151])
        c.check_turn(t,2)
        self.assertIn("poinçon",c.hits[2][1])
        self.assertEqual(c.hits[2][0],545)
