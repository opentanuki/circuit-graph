"""Algebraic constants and scalings by them: their nodes, their entries beside the program, and their pages."""

from pathlib import Path
import re
import shutil
import tempfile
import unittest

from helpers import DATABASE, checker, needs_database
import circuit_graph
import drawing
import viewer

# a root of a polynomial in the constant alone, used as a term
PRIMITIVE = """input x y
constant r = root(2*r^2 - 1, 0.70710678118654752)
output u
s = x + y
u = s - r
"""
# constants defined by polynomials in an earlier one, one of them with a leading coefficient other than 1
DEPENDENT = """input x
constant c1 = root(8*c1^4 - 8*c1^2 + 1, 0.92387953251128676)
constant c3 = root(c3 - 4*c1^3 + 3*c1, 0.38268343236508977)
constant k = root(2*k - c1 - 1, 0.96193976625564338)
output y
y = x + c3
"""
# a scaling and a negated scaling by the same constant
SCALING = """input x y
constant r = root(2*r^2 - 1, 0.70710678118654752)
output u v
s = x + y
d = x - y
u = r * s
v = -r * d
"""


@needs_database
class Drawing(unittest.TestCase):
    def setUp(self):
        self.circuits = checker()

    def drawn(self, text):
        program = self.circuits.parse(text)
        analysis = self.circuits.analyze(program)
        nodes, edges, *_ = drawing.layout(program, analysis, self.circuits)
        svg, rules = drawing.svg(program, analysis, self.circuits, "Test")
        return program, {n.key: n for n in nodes.values() if n.kind not in ("output", "dummy")}, edges, svg, rules

    def test_primitive_constant(self):
        program, by_key, edges, svg, rules = self.drawn(PRIMITIVE)
        r = by_key["r"]
        self.assertEqual((r.kind, r.label, r.line), ("constant", "r", 2))
        self.assertIn("<title>constant r = root(2*r^2 - 1, 0.70710678118654752)</title>", svg)
        # used as a term, the constant enters its combination and sits just above it
        self.assertIn(["n-r", by_key["u"].id], [e[:2] for e in edges])
        self.assertEqual(r.layer, by_key["u"].layer - 1)
        self.assertIn("body:not(.cg-live):has(#n-r:target,#L2:target) #cg-const-r", rules)
        self.assertNotRegex(svg, r"#[0-9a-fA-F]{6}")

    def test_dependent_constants(self):
        program, by_key, edges, svg, rules = self.drawn(DEPENDENT)
        self.assertEqual([by_key[k].label for k in ("c1", "c3", "k")], ["c1", "c3", "k"])
        self.assertEqual({by_key[k].kind for k in ("c1", "c3", "k")}, {"constant"})
        # a constant defined from another is still a source, without an edge from the constants it is defined by
        self.assertEqual([e[:2] for e in edges if e[0].startswith("n-c") or e[0] == "n-k"],
                         [["n-c3", by_key["y"].id]])
        self.assertEqual((by_key["c1"].layer, by_key["k"].layer), (0, 0))
        self.assertIn("<title>constant c3 = root(c3 - 4*c1^3 + 3*c1, 0.38268343236508977)</title>", svg)

    def test_wide_names_widen_the_pill(self):
        program = self.circuits.parse("input x\nconstant half_sqrt2 = root(2*half_sqrt2^2 - 1, 0.7071)\n"
                                      "output y\nhalf_sqrt2_x = half_sqrt2 * x\ny = half_sqrt2_x + x\n")
        nodes, _ = drawing.build(program, self.circuits)
        self.assertGreater(nodes["n-half_sqrt2"].width, drawing.SIZES["constant"][0])
        self.assertGreater(nodes["n4"].width, drawing.SIZES["scale"][0])

    def test_scaling(self):
        program, by_key, edges, svg, rules = self.drawn(SCALING)
        self.assertEqual([line.kind for line in program.lines[2:]], ["scaling", "scaling"])
        u, v = by_key["u"], by_key["v"]
        self.assertEqual((u.kind, u.label, v.kind, v.label), ("scale", "×r", "scale", "×r"))
        # only the scaled value enters, with the sign of a negated scaling on its edge
        incoming = {e[1]: (e[0], e[2]) for e in edges if e[1] in (u.id, v.id)}
        self.assertEqual(incoming, {u.id: (by_key["s"].id, 1), v.id: (by_key["d"].id, -1)})
        self.assertFalse([e for e in edges if e[0] == "n-r"])
        self.assertEqual(by_key["r"].layer, 0)
        self.assertEqual(svg.count('class="cg-node cg-scale"'), 2)
        self.assertEqual(svg.count('class="cg-sign"'), 2)
        # selecting the constant highlights the edges into its scalings
        self.assertEqual(len(re.findall(r'class="cg-edge [^"]*\be-n-r\b', svg)), 2)
        self.assertIn("body:not(.cg-live):has(#n-r:target,#L2:target) .e-n-r", rules)
        summary = drawing.summary_svg(program, self.circuits.analyze(program), self.circuits, "Test")
        self.assertIn("2 multiplications by a constant<", summary)
        self.assertIn("1 constant<", summary)


@needs_database
class Program(unittest.TestCase):
    def setUp(self):
        self.circuits = checker()

    def test_names_and_polynomials_in_tex(self):
        self.assertEqual([viewer.tex_name(n) for n in ("c1", "c13", "r", "one", "k_2")],
                         ["c_1", "c_{13}", "r", r"\mathit{one}", r"\mathit{k\_2}"])
        poly = self.circuits.polynomial("x^12 - 3/2*x*y + y - 1", ["x", "y"])
        self.assertEqual(viewer.polynomial_tex(poly, ["x", "y"]), r"x^{12} - \tfrac{3}{2}x y + y - 1")

    def test_primitive_constant_entry(self):
        program = self.circuits.parse(PRIMITIVE)
        entries = viewer.constants_list(program, self.circuits, True)
        self.assertIn('<div class="cg-constant" id="cg-const-r"><dt><a href="#n-r">r</a></dt>', entries)
        self.assertIn('root of <span class="cg-tex">2r^2 - 1</span>', entries)
        self.assertIn('<dd class="cg-approx">≈ 0.70710678118654752</dd>', entries)
        # beside a band summary the entry links to the constant's line
        self.assertIn('<a href="#L2">r</a>', viewer.constants_list(program, self.circuits, False))
        self.assertEqual(viewer.constants_list(self.circuits.parse("input x\noutput x\n"), self.circuits, True), "")

    def test_dependent_constant_entries(self):
        program = self.circuits.parse(DEPENDENT)
        entries = viewer.constants_list(program, self.circuits, True)
        self.assertIn('root of <span class="cg-tex">8c_1^4 - 8c_1^2 + 1</span>', entries)
        self.assertIn(r'<span class="cg-tex">c_3 \coloneqq 4c_1^3 - 3c_1</span>', entries)
        self.assertIn(r'<span class="cg-tex">k \coloneqq \tfrac{1}{2}c_1 + \tfrac{1}{2}</span>', entries)
        self.assertEqual(entries.count('class="cg-constant"'), 3)

    def test_constant_lines_link_their_names(self):
        program = self.circuits.parse(DEPENDENT)
        block = viewer.code_block(program, True)
        self.assertIn('<span class="kw">constant</span> <a href="#n-c3">c3</a> = root(c3 - 4*c1^3 + 3*c1, '
                      '0.38268343236508977)', block)
        self.assertEqual(viewer.line_targets(program, True)[3], "n-c3")
        # spaces around the equals sign are optional, and the line is kept as written
        tight = self.circuits.parse("input x\nconstant s=root(s^2-2, 1.4142)\noutput y\ny = s * x\n")
        self.assertIn('<span class="kw">constant</span> <a href="#n-s">s</a>=root(s^2-2, 1.4142)',
                      viewer.code_block(tight, True))

    def test_scaling_lines_link_their_nodes(self):
        program = self.circuits.parse(SCALING)
        self.assertEqual(viewer.line_targets(program, True)[7], "n7")
        self.assertIn('<a class="ln" href="#n7" title="Show in the drawing">7</a>v = -r * d',
                      viewer.code_block(program, True))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@needs_database
class Pages(unittest.TestCase):
    """Pages built from a small checkout that holds the database's checker and one circuit of each kind."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.database = self.root / "database"
        (self.database / "tools").mkdir(parents=True)
        shutil.copyfile(DATABASE / "tools" / "circuits.py", self.database / "tools" / "circuits.py")
        write(self.database / "maps" / "test" / "map.yml",
              "id: M999999\nname: Test map\nslug: test-map\ndefinition: {}\ninputs: []\n")
        write(self.database / "algorithms" / "test" / "algorithm.yml", "id: A999999\nmap: M999999\n")
        for number, (slug, text) in enumerate((("primitive", PRIMITIVE), ("dependent", DEPENDENT),
                                               ("scaling", SCALING)), 1):
            write(self.database / "circuits" / slug / "circuit.yml",
                  f"id: C99999{number}\nname: Test {slug}\nslug: test-{slug}\nfile: {slug}.txt\nalgorithm: A999999\n")
            write(self.database / "circuits" / slug / f"{slug}.txt", text)

    def test_fragments(self):
        out = self.root / "out"
        manifest = circuit_graph.build(self.database, [], out, fragments=True, link_root="../../")
        self.assertEqual([item["slug"] for item in manifest], ["test-dependent", "test-primitive", "test-scaling"])
        scaling = next(item for item in manifest if item["slug"] == "test-scaling")
        self.assertEqual((scaling["counts"]["products"], scaling["counts"]["scalings"]), (0, 2))
        body = (out / scaling["fragment"]).read_text(encoding="utf-8")
        self.assertIn('<a class="cg-node cg-scale" id="n6" href="#L6"><title>u = r * s</title>', body)
        # the list of constants sits in the program pane, after the program
        self.assertRegex(body, r'(?s)<aside class="cg-program".*</code></pre></div>\n<section class="cg-constants" '
                               r'id="cg-constants".*</section></aside>')
        self.assertIn('<script src="../assets/circuit.js"></script>', body)
        dependent = (out / "test-dependent" / "fragment.html").read_text(encoding="utf-8")
        self.assertEqual(dependent.count('class="cg-constant"'), 3)
        head = (out / "test-scaling" / "head.html").read_text(encoding="utf-8")
        self.assertIn("#cg-const-r", head)

    def test_standalone_page(self):
        out = self.root / "out"
        self.assertEqual(circuit_graph.main([str(self.database), "test-primitive", "--output", str(out)]), 0)
        page = (out / "test-primitive" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<a class="cg-node cg-constant" id="n-r" href="#L2">', page)
        self.assertIn('id="cg-const-r"', page)
        self.assertIn('<link rel="stylesheet" href="../assets/circuit.css">', page)


if __name__ == "__main__":
    unittest.main()
