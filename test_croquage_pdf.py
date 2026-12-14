import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from croquage import apply_croquage, groups
from croquage_orders import variants
from formed_profile import BlankDesign
import sheet_pdf


class CroquagePDFTests(unittest.TestCase):
    @staticmethod
    def profile(side=1, turn=180):
        blank = BlankDesign([150, 150], [[], [], [], []], 2, "Autre", 12)
        base, edges = apply_croquage(blank, side, 0, 60, turn, 20, 20)
        corner = -90 if turn > 0 else 90
        edges[side ^ 1].append((25, corner))
        edges[side].append((25, corner))
        return BlankDesign(base, edges, 2, "Autre", 12)

    def test_rounding_does_not_accumulate(self):
        for side, turn in [(1, 180), (2, -90)]:
            d = self.profile(side, turn)
            arc, = groups(d)
            measures = sheet_pdf._pass_measures(d)
            self.assertEqual(len(measures), arc.count)
            self.assertEqual(measures[side, arc.end][0], 0)
            self.assertEqual(sum(round(a*1000) for p, a in measures.values()), abs(turn)*1000)
            lengths = [0.]
            previous = arc.end
            for _, i in measures:
                if abs(previous-i)>1:
                    lengths.append(0.)
                elif previous!=i:
                    lengths[-1] += arc.pitches[min(previous,i)-arc.start]
                previous = i
            self.assertEqual(sum(round((p or 0)*1000) for p, a in measures.values()),
                             sum(round(distance*1000) for distance in lengths))

    def test_simulation_snapshot_and_reverse_feed(self):
        d = self.profile()
        orders = variants(d)
        next(orders)
        order, flipped = next(orders)
        feeds = {i for i,(a,b) in enumerate(zip(order,order[1:]))
                 if a[0]==b[0] and abs(a[1]-b[1])==1 and (a in flipped)==(b in flipped)}
        signature = (d.base.tolist(), d.t, d.material, d.v, d.edges, d.trims, [], {})
        editor = SimpleNamespace(design=d, sim_order=(signature,order), sim_feeds=feeds,
                                 cuts=[], corners={})
        sequence = sheet_pdf.plan_sequence(editor)
        self.assertEqual(sequence, (order,feeds))
        arc, = groups(d)
        measures = sheet_pdf._pass_measures(d, *sequence)
        self.assertEqual(list(measures), order[2:])
        self.assertEqual(measures[order[2]][0], 0)
        self.assertIsNone(measures[order[48]][0])
        self.assertEqual(measures[order[49]][0], round(arc.pitches[-1],3))
        editor.cuts.append(["circle",0,0,10])
        self.assertIsNone(sheet_pdf.plan_sequence(editor))

    def test_reposition_even_for_two_adjacent_passes(self):
        d = self.profile()
        order = d.bend_order()
        measures = sheet_pdf._pass_measures(d, order, set(range(d.n))-{4})
        self.assertIsNone(measures[order[5]][0])

    def test_u_dimensions_and_grouped_callout(self):
        d = self.profile()
        with TemporaryDirectory() as folder, patch.object(sheet_pdf, "label", wraps=sheet_pdf.label) as draw:
            path = Path(folder)/"u.pdf"
            sheet_pdf.export_pdf(path, d, [], {}, "U", layers=True)
            texts = [args[3] for args, kwargs in draw.call_args_list]
        self.assertIn("3–95", texts)
        self.assertIn("Pas (mm)", texts)
        self.assertIn("0,978°", texts)
        self.assertTrue(any("Ø ext. 120 · Ø int. 116 · Droits 20 / 20" in s for s in texts))
        for value in ("116", "120", "166"):
            self.assertIn(value, texts)
        self.assertEqual(texts.count("80"), 2)

    def test_no_sequence_for_plain_bends(self):
        d = BlankDesign([150, 150], [[], [(20, 90), (25, -90)], [], []], 2, "Autre", 12)
        self.assertEqual(sheet_pdf._pass_measures(d), {})
        self.assertEqual(sheet_pdf._section_arcs(d, 0), ([], [], {}, set()))
