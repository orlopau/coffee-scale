"""Tests for export_board.py. Run: /usr/bin/python3 -m unittest tools/test_export_board.py -v (from models/v2)"""
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PCB = os.path.join(ROOT, "schematics", "v2", "scale-v2.kicad_pcb")
EXPORTER = os.path.join(HERE, "export_board.py")


class ExportBoardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = os.path.join(cls.tmp.name, "board.json")
        r = subprocess.run([sys.executable, EXPORTER, PCB, out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr)
        with open(out) as f:
            cls.data = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_outline_width(self):
        xs = [p[0] for p in self.data["outline"]]
        self.assertAlmostEqual(max(xs) - min(xs), 99.9, delta=0.05)

    def test_four_holes(self):
        holes = self.data["holes"]
        self.assertEqual({h["ref"] for h in holes}, {"H1", "H2", "H3", "H4"})
        self.assertEqual(len(holes), 4)
        for h in holes:
            self.assertAlmostEqual(h["d"], 3.2, delta=0.05)

    def test_j2_position(self):
        j2 = next(f for f in self.data["footprints"] if f["ref"] == "J2")
        self.assertAlmostEqual(j2["x"], 114.25, delta=0.01)
        self.assertAlmostEqual(j2["z"], 99.5, delta=0.01)
        self.assertEqual(j2["side"], "top")

    def test_every_footprint_has_poly(self):
        import pcbnew
        n = len(list(pcbnew.LoadBoard(PCB).GetFootprints()))
        fps = self.data["footprints"]
        self.assertEqual(len(fps), n)
        for f in fps:
            self.assertGreaterEqual(len(f["poly"]), 3, f["ref"])
            self.assertIn(f["poly_src"], ("courtyard", "courtyard_hull", "pads"))
        # If any footprint lacks a courtyard it must come out as "pads"
        import export_board
        b = pcbnew.LoadBoard(PCB)
        missing = {fp.GetReference() for fp in b.GetFootprints()
                   if export_board.courtyard_poly(fp) is None}
        self.assertEqual({f["ref"] for f in fps if f["poly_src"] == "pads"}, missing)

    def _span(self, ref):
        f = next(f for f in self.data["footprints"] if f["ref"] == ref)
        xs = [p[0] for p in f["poly"]]
        return f, min(xs), max(xs)

    def test_multi_outline_courtyard_hull(self):
        f, lo, hi = self._span("J3")
        self.assertEqual(f["poly_src"], "courtyard_hull")
        self.assertAlmostEqual(lo, 53.9, delta=0.3)
        self.assertAlmostEqual(hi, 67.3, delta=0.3)
        f, lo, hi = self._span("J5")
        self.assertEqual(f["poly_src"], "courtyard_hull")
        self.assertGreaterEqual(hi, 44.7)

    def test_pads_fallback_helper(self):
        import export_board
        import pcbnew
        fp = pcbnew.FOOTPRINT(pcbnew.LoadBoard(PCB))
        pad = pcbnew.PAD(fp)
        pad.SetShape(pcbnew.PAD_SHAPE_RECT)
        pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(2), pcbnew.FromMM(1)))
        pad.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(10), pcbnew.FromMM(20)))
        fp.Add(pad)
        poly = export_board.pads_poly(fp)
        xs = [p[0] for p in poly]
        zs = [p[1] for p in poly]
        self.assertAlmostEqual(max(xs) - min(xs), 2.5, delta=0.01)
        self.assertAlmostEqual(max(zs) - min(zs), 1.5, delta=0.01)

    def test_pad_centres(self):
        fps = {f["ref"]: f for f in self.data["footprints"]}
        j3 = fps["J3"]["pads"]
        self.assertEqual(len(j3), 4)
        xs = sorted(p[0] for p in j3)
        for a, b in zip(xs, xs[1:]):
            self.assertAlmostEqual(b - a, 3.6, delta=0.01)
        self.assertEqual(len(fps["J5"]["pads"]), 2)
        self.assertEqual(len(fps["J4"]["pads"]), 4)

    def test_pad_info_parallel_to_pads(self):
        for f in self.data["footprints"]:
            self.assertEqual(len(f["pad_info"]), len(f["pads"]), f["ref"])

    def test_pad_thru_hole_and_drill(self):
        fps = {f["ref"]: f for f in self.data["footprints"]}
        for ref, n, drill in (("J3", 4, 0.6), ("J4", 4, 1.0), ("J5", 2, 1.15), ("J6", 2, 1.15)):
            info = fps[ref]["pad_info"]
            self.assertEqual(sum(i["thru_hole"] for i in info), n, ref)
            for i in info:
                self.assertAlmostEqual(i["drill"], drill, delta=0.01)
        sw3 = fps["SW3"]["pad_info"]
        self.assertEqual(sum(i["thru_hole"] for i in sw3), 7)   # 5 pins + 2 MP tabs
        j2 = fps["J2"]["pad_info"]
        self.assertEqual(sum(i["thru_hole"] for i in j2), 4)    # 4 shell legs; the 2 pegs are NPTH
        self.assertTrue(any(not i["thru_hole"] and i["drill"] > 0 for i in j2))
        # mounting holes are not plated
        self.assertFalse(any(i["thru_hole"] for i in fps["H1"]["pad_info"]))
        self.assertAlmostEqual(fps["H1"]["pad_info"][0]["drill"], 3.2, delta=0.01)

    def test_smd_pad_has_no_drill(self):
        smd = [f for f in self.data["footprints"] if f["ref"].startswith("R")]
        self.assertTrue(smd)
        for f in smd:
            for i in f["pad_info"]:
                self.assertEqual((i["thru_hole"], i["drill"]), (False, 0))
                self.assertGreater(i["size"], 0)

    def test_arc_followed(self):
        tx, tz = 105.5 + 11 * math.cos(math.pi / 4), 105 + 11 * math.sin(math.pi / 4)
        d = min(math.hypot(x - tx, z - tz) for x, z in self.data["outline"])
        self.assertLessEqual(d, 0.05)


if __name__ == "__main__":
    unittest.main()
