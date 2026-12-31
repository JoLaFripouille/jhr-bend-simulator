import unittest
from step_stations import layout, at_beam_ends


class StationTests(unittest.TestCase):
    def test_partial_obstruction_keeps_smaller_contact_at_opposite_ends(self):
        plan=layout([260,120,120],[(-500,500),(-63,57.8),(-57.8,63)],3050,[],"P","V",
                    [[],[(-66,-64,300),(59,60,.01)],[(-60,-59,.01),(64,66,300)]])
        self.assertEqual(len(plan.stations),1)
        self.assertEqual(plan.centers,[0,-70,70])

    def test_manual_positions_and_tool_reassignment(self):
        from manual_lines import place,remove_line
        from step_stations import Layout
        plan=Layout([(-250,(100,)),(50,(120,40))],[0.,0.,0.],[0,0,1],True,
                    [("P1",78,"V1",12),("P2",78,"V2",24)])
        for i,s in enumerate((-1,1,0)):place(plan,i,plan.indices[i],40,s)
        self.assertEqual(plan.centers,[-230,-170,130])
        remove_line(plan,0,1,[40]*3)
        self.assertEqual(plan.centers,[70,190,130])
        self.assertEqual(plan.indices,[0,0,0])
        self.assertEqual(plan.tools,[("P2",78,"V2",24)])

    def test_opposite_overhangs_share_end_station(self):
        plan=layout([260,89,89],[(-500,500),(-46,46),(-46,46)],3050,[],"P","V")
        reverse=at_beam_ends(plan,[(-3050,3050),(-120,3050),(-3050,120)],3050)
        self.assertEqual(reverse,{2})
        self.assertEqual(plan.indices,[1,0,0])
        self.assertEqual(plan.stations[0][0],-1500)
        self.assertAlmostEqual(plan.centers[1],plan.centers[2])

    def test_share_ends_before_shorter_station(self):
        plan=layout([260,37,37,89], [(-500,500),(-300,25),(-25,300),(-46,46)],
                    3050,[],"P","V")
        self.assertEqual(len(plan.stations),2)
        self.assertEqual(plan.indices,[0,0,0,1])
        left,segments=plan.stations[0]
        self.assertAlmostEqual(plan.centers[1]+18.5,left+sum(segments))
        self.assertAlmostEqual(plan.centers[2]-18.5,left)
        self.assertLessEqual(sum(plan.stations[1][1]),92)
        self.assertTrue(plan.theoretical)

    def test_stock_no_double_booking(self):
        rows=[(kind,code,n,1,0) for kind,code in (("Poinçon","P"),("Matrice","V"))
              for n in (100,50,40)]
        plan=layout([150,42,51],[(-300,300),(-21,21),(-26,26)],500,rows,"P","V")
        self.assertEqual([sum(s) for _,s in plan.stations],[150,40])
        self.assertEqual(plan.indices,[0,1,0])
        self.assertFalse(plan.theoretical)
