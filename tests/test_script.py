"""The viewer script, run by Node against a minimal mock DOM in smoke.cjs."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

HERE = Path(__file__).resolve().parent


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class Script(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        run = subprocess.run(["node", str(HERE / "smoke.cjs")], capture_output=True, text=True, check=True)
        cls.out = json.loads(run.stdout)

    def test_live_mode_and_first_view(self):
        self.assertTrue(self.out["live"])
        # the page opened at #L30, so the view is centered on the node of line 30 at the starting scale
        x, y, w, h = self.out["start"]
        self.assertAlmostEqual(x + w / 2, 111)
        self.assertAlmostEqual(y + h / 2, 511)
        self.assertAlmostEqual(800 / w, 1.3)

    def test_selection_marks_node_edges_and_line(self):
        self.assertEqual(self.out["selected"], [True, True, True])
        self.assertEqual(self.out["paneScroll"], 600)
        self.assertEqual(self.out["hash"], "#L30")

    def test_zoom_and_pan(self):
        self.assertLess(self.out["wheel"][2], self.out["start"][2])
        self.assertEqual(self.out["drag"][2:], self.out["wheel"][2:])
        self.assertNotEqual(self.out["drag"][:2], self.out["wheel"][:2])
        self.assertLess(self.out["zoomIn"][2], self.out["lineClick"][2])
        # fit shows the whole 600 by 1200 drawing
        x, y, w, h = self.out["fit"]
        self.assertTrue(x <= 0 and y <= 0 and x + w >= 600 and y + h >= 1200)

    def test_constant_entry_selects_node_line_and_scalings(self):
        # the constant, its entry, its line, and the edge into its scaling are marked, and the earlier node is not
        self.assertEqual(self.out["constant"], [True, True, True, True, False])
        self.assertEqual(self.out["constantLink"], [False, "#L2"])

    def test_drag_suppresses_the_click(self):
        prevented, selected = self.out["clickAfterDrag"]
        self.assertTrue(prevented)
        self.assertFalse(selected)


if __name__ == "__main__":
    unittest.main()
