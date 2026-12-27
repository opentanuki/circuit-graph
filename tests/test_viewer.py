"""Pages built from the database checkout, in both output modes, and the errors for an unusable checkout."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from helpers import DATABASE, ROOT, needs_database
import circuit_graph
import drawing
import viewer


@needs_database
class Pages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)
        self.catalogue = viewer.Catalogue(DATABASE)

    def test_every_circuit_parses_with_the_database_checker(self):
        self.assertTrue(self.catalogue.entries)
        for entry in self.catalogue.entries:
            self.assertEqual(len(entry["program"].source), len(entry["file"].read_text(encoding="utf-8").splitlines()))

    def test_fragments_and_manifest(self):
        manifest = circuit_graph.build(DATABASE, [], self.out, fragments=True, link_root="../../",
                                       asset_root="../../assets/")
        self.assertEqual(json.loads((self.out / "manifest.json").read_text())["circuits"], manifest)
        self.assertEqual({p.name for p in (self.out / "assets").iterdir()}, {"circuit.css", "circuit.js"})
        for item, entry in zip(manifest, self.catalogue.entries):
            body = (self.out / item["fragment"]).read_text()
            program = entry["program"]
            # one anchor for every line of the file, and the file published beside the page
            self.assertEqual(body.count('class="code-line"'), len(program.source))
            self.assertTrue((self.out / item["slug"] / item["file"]).is_file())
            self.assertIn('<a href="../../maps/', body)
            self.assertIn('<script src="../../assets/circuit.js"></script>', body)
            self.assertIn(f'href="{viewer.DATABASE_REPOSITORY}/blob/', body)
            self.assertIn(f"{item['lines']} lines · {item['counts']['products']} products", body)
            # a circuit above the limit is summarized by bands, which need no key
            full = len(program.lines) <= drawing.FULL_GRAPH_LIMIT
            self.assertEqual('class="cg-key"' in body, full)
            self.assertIn(viewer.DIRECTION[full], body)
            self.assertNotIn("<style>", body)

    def test_standalone_page(self):
        slug = self.catalogue.entries[0]["record"]["slug"]
        code = circuit_graph.main([str(DATABASE), slug, "--output", str(self.out)])
        self.assertEqual(code, 0)
        page = (self.out / slug / "index.html").read_text()
        self.assertIn('<link rel="stylesheet" href="../assets/palette.css">', page)
        self.assertIn('<script src="../assets/circuit.js"></script>', page)
        # without a link root the breadcrumbs are plain text
        self.assertNotIn('href="../../maps/', page)
        self.assertTrue((self.out / "assets" / "palette.css").is_file())

    def test_program_pane_links_constants(self):
        program = self.catalogue.checker.parse("input x y\nconstant half = 1/2\noutput z\nq = x / y\nz = q - half\n")
        self.assertEqual(viewer.line_targets(program, True), {2: "n-half", 4: "n4", 5: "n5"})
        block = viewer.code_block(program, True)
        self.assertIn('<span class="kw">constant</span> <a href="#n-half">half</a> = 1/2', block)
        self.assertIn('<a class="ln" href="#n-half" title="Show in the drawing">2</a>', block)

    def test_tex_is_left_for_the_site(self):
        self.assertEqual(viewer.tex("pairs $x_r - y$ & more"), 'pairs <span class="cg-tex">x_r - y</span> &amp; more')

    def test_lean_link_follows_formalizations(self):
        # Real circuits can acquire independent proofs through the verification index.
        entry = {"record": {"id": "test-circuit", "algorithm": "test-algorithm"}}
        self.assertIsNone(self.catalogue.lean_link(entry))
        entry["record"] = dict(entry["record"], evidence=[{"role": "formalization", "citation": {
            "reference": "P000500", "revision": "abc", "path": "results/C/Main.lean"}}])
        link = self.catalogue.lean_link(entry)
        self.assertTrue(link.endswith("/blob/abc/results/C/Main.lean"), link)
        # a file cited without a revision gets no link until its commit is recorded
        del entry["record"]["evidence"][0]["citation"]["revision"]
        self.assertIsNone(self.catalogue.lean_link(entry))


class Errors(unittest.TestCase):
    def run_tool(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "circuit_graph.py"), *args], capture_output=True, text=True)

    def test_unusable_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            run = self.run_tool(folder, "--all", "--output", str(Path(folder) / "out"))
            self.assertEqual(run.returncode, 1)
            self.assertIn("is not a database checkout", run.stderr)
            (Path(folder) / "circuits").mkdir()
            run = self.run_tool(folder, "--all", "--output", str(Path(folder) / "out"))
            self.assertIn("no tools/circuits.py, the parser of the circuit-text format", run.stderr)

    @needs_database
    def test_unknown_circuit_and_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            run = self.run_tool(str(DATABASE), "C999999", "--output", folder)
            self.assertIn("no circuit has the slug or identifier C999999", run.stderr)
            run = self.run_tool(str(DATABASE), "--output", folder)
            self.assertEqual(run.returncode, 2)
            self.assertIn("name circuits or give --all", run.stderr)


if __name__ == "__main__":
    unittest.main()
