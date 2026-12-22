import unittest

from formed_profile import BlankDesign
from tool_angles import common_tools


class CommonToolsTest(unittest.TestCase):
    def profile(self, angle):
        return BlankDesign([400,100],[[],[],[],[(30,-90),(20,angle-180)]],
                           1.5,"Acier S235JRG2",12)

    def test_springback_limits_pair(self):
        for delta, warning in [(0,False),(2,True)]:
            text, issue = common_tools(self.profile(30), [], delta)
            self.assertEqual(issue, warning)
            self.assertIn("TP00089", text)
            self.assertIn("TP00009", text)
            self.assertIn(f"{30-delta}°", text)

    def test_common_pair_and_reserved_stock(self):
        stock = [["Poinçon","TP00009",510,1,0],["Matrice","TP00089",510,1,0]]
        for angle in (45,90):
            text, issue = common_tools(self.profile(angle), stock, 2)
            self.assertFalse(issue)
            self.assertIn("TP00089", text)
        stock[1][-1] = 1
        self.assertTrue(common_tools(self.profile(45),stock,2)[1])
        self.assertIn("TP00091",common_tools(self.profile(90),[],2)[0])

    def test_selected_punch_keeps_v24_and_does_not_change_default(self):
        d = BlankDesign([400,100],[[],[],[],[(30,-90)]],3,"Aluminium",24)
        self.assertEqual(common_tools(d,[],2,references=True), ("TP00001",78,"TP00111"))
        d.preferred_punch = "TP00009"
        self.assertEqual(common_tools(d,[],2,references=True), ("TP00009",78,"TP00111"))
        self.assertIn("J10W",common_tools(d,[],2)[0])
        d.preferred_punch = "inconnu"
        self.assertIsNone(common_tools(d,[],2,references=True))
