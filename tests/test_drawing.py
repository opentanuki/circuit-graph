"""Layout and SVG of circuit drawings, from programs parsed by the database's checker."""

import math
import re
import unittest
import xml.etree.ElementTree as ET

from helpers import needs_database, checker
import drawing

KARATSUBA = """input a0 a1
input b0 b1
output c0 c1
p = a0 * b0
q = a1 * b1
sa = a0 + a1
sb = b0 + b1
r = sa * sb
c0 = p - q
c1 = r - p - q
"""
SQUARE = """input a b
output s t
aa = a * a
ab = a * b
t2 = 2*ab
s = aa - t2
t = -ab
"""
# a reciprocal, a quotient, a fused multiply-add, and a constant
EXTENDED = """input x y
constant one = 1
output f g
n = x + y
i = 1 / n
q = x / n
p = y * i
f = fma(p, y, q)
g = f - one/2
"""


@needs_database
class Layout(unittest.TestCase):
    def setUp(self):
        self.circuits = checker()

    def laid_out(self, text):
        program = self.circuits.parse(text)
        analysis = self.circuits.analyze(program)
        return program, analysis, drawing.layout(program, analysis, self.circuits)

    def test_bilinear_bands(self):
        program, analysis, (nodes, edges, chains, width, height, row) = self.laid_out(KARATSUBA)
        self.assertTrue(analysis.bilinear)
        products = [n for n in nodes.values() if n.kind == "product"]
        # all products share one row below the linear forms, and the outputs are at the bottom
        self.assertEqual({n.layer for n in products}, {row})
        self.assertGreater(min(n.layer for n in nodes.values() if n.kind == "output"), row)
        # the first input is on the left of the second
        inputs = {n.key: n for n in nodes.values() if n.kind == "input"}
        self.assertLess(max(inputs[k].x for k in ("a0", "a1")), min(inputs[k].x for k in ("b0", "b1")))
        sa = next(n for n in nodes.values() if n.key == "sa")
        sb = next(n for n in nodes.values() if n.key == "sb")
        self.assertLess(sa.x, sb.x)

    def test_long_edges_pass_through_every_layer(self):
        program, analysis, (nodes, edges, chains, width, height, row) = self.laid_out(KARATSUBA)
        for chain in chains:
            layers = [nodes[n].layer for n in chain]
            self.assertEqual(layers, list(range(layers[0], layers[0] + len(layers))))
        # nodes in one layer never overlap
        for layer in {n.layer for n in nodes.values()}:
            row_nodes = sorted((n for n in nodes.values() if n.layer == layer), key=lambda n: n.x)
            for a, b in zip(row_nodes, row_nodes[1:]):
                self.assertGreaterEqual(b.x - a.x, (a.width + b.width) / 2)

    def test_general_layout(self):
        program, analysis, (nodes, edges, chains, width, height, row) = self.laid_out(SQUARE)
        self.assertFalse(analysis.bilinear)
        self.assertIsNone(row)
        kinds = {n.key: n.kind for n in nodes.values() if n.key and n.kind != "output"}
        self.assertEqual((kinds["aa"], kinds["t2"], kinds["s"], kinds["t"]), ("product", "scale", "add", "add"))

    def test_svg_links_nodes_to_lines(self):
        program = self.circuits.parse(KARATSUBA)
        svg, rules = drawing.svg(program, self.circuits.analyze(program), self.circuits, "Karatsuba")
        self.assertIn('<a class="cg-node cg-product" id="n8" href="#L8"><title>r = sa * sb</title>', svg)
        self.assertIn('id="n-out1" href="#L10"', svg)
        # c0 = p - q and c1 = r - p - q subtract three terms, each marked where its edge enters
        self.assertEqual(svg.count('class="cg-sign"'), 3)
        self.assertIn("body:not(.cg-live):has(#n8:target,#L8:target) #n8 .cg-shape", rules)
        self.assertIn("body:not(.cg-live):has(#n8:target,#L8:target) .e-n8", rules)
        self.assertNotRegex(svg, r"#[0-9a-fA-F]{6}")

    def test_subtractions_centered_on_serialized_wire(self):
        for text in (KARATSUBA, SQUARE, EXTENDED, "input a b c d e\noutput f\nf = a - b - 2*c - d - e\n"):
            program, analysis, (_, edges, _, _, _, _) = self.laid_out(text)
            root = ET.fromstring(drawing.svg(program, analysis, self.circuits, "Signed")[0])
            signs = root.findall('.//*[@class="cg-negative"]')
            negative = [i for i, edge in enumerate(edges) if edge[2] < 0]
            self.assertEqual(len(signs), len(negative))
            for i, marker in zip(negative, signs):
                wire = root[1][i]
                self.assertEqual(marker[0].get("class").split()[1:], wire.get("class").split()[1:])
                x, y = map(float, marker.get("transform")[10:-1].split())
                # Independently evaluate the cubic commands in the actual emitted path.
                coords = list(map(float, re.findall(r"-?\d+[.]\d+", wire.get("d"))))
                def distance(j, t):
                    s = 1 - t
                    weights = (s**3, 3*s*s*t, 3*s*t*t, t**3)
                    point = [sum(w * coords[j + k + 2*m] for m, w in enumerate(weights)) for k in (0, 1)]
                    return math.dist((x, y), point)
                self.assertLess(min(distance(j, k/20) for j in range(0, len(coords)-2, 6)
                                    for k in range(1, 20)), 0.0001)

    def test_band_summary_above_the_limit(self):
        lines = ["input x", "input y", "output z", "p0 = x * y"]
        lines += [f"p{i} = p{i - 1} + x" for i in range(1, drawing.FULL_GRAPH_LIMIT + 2)]
        lines.append(f"z = p{drawing.FULL_GRAPH_LIMIT + 1}")
        program = self.circuits.parse("\n".join(lines) + "\n")
        self.assertGreater(len(program.lines), drawing.FULL_GRAPH_LIMIT)
        summary = drawing.summary_svg(program, self.circuits.analyze(program), self.circuits, "Chain")
        self.assertIn("Inputs", summary)
        self.assertIn("Outputs", summary)
        self.assertNotIn("<a ", summary)

    def test_key(self):
        key = drawing.key()
        for kind in ("input", "add", "product", "scale", "output"):
            self.assertIn(f"cg-swatch cg-{kind}", key)
        self.assertEqual(len(re.findall("<li>", key)), 6)

    def test_divisions_fused_gates_and_constants(self):
        program, analysis, (nodes, edges, chains, width, height, row) = self.laid_out(EXTENDED)
        kinds = {n.key: n.kind for n in nodes.values() if n.kind not in ("output", "dummy")}
        self.assertEqual((kinds["n"], kinds["i"], kinds["q"], kinds["f"], kinds["one"]),
                         ("add", "divide", "divide", "fma", "constant"))
        by_key = {n.key: n for n in nodes.values() if n.kind != "output"}
        self.assertEqual((by_key["i"].label, by_key["q"].label, by_key["f"].label, by_key["one"].label),
                         ("1/x", "÷", "×+", "1"))
        # the constant is a source just above its first use rather than in the top row
        self.assertEqual(by_key["one"].layer, by_key["g"].layer - 1)
        self.assertGreater(by_key["one"].layer, 0)
        roles = {(e[0], e[1]): e[3] for e in edges}
        self.assertEqual(roles[("n-x", by_key["q"].id)], None)
        self.assertEqual(roles[(by_key["n"].id, by_key["q"].id)], "divisor")
        self.assertEqual(roles[(by_key["q"].id, by_key["f"].id)], "addend")
        # the divisor and the addend enter their nodes last, on the right
        entries = drawing.entry_points(nodes, chains, edges)
        for target, special in (("q", "divisor"), ("f", "addend")):
            incoming = [k for k, e in enumerate(edges) if e[1] == by_key[target].id]
            last = max(incoming, key=lambda k: entries[k][0])
            self.assertEqual(edges[last][3], special)

    def test_svg_of_the_new_kinds(self):
        program = self.circuits.parse(EXTENDED)
        svg, rules = drawing.svg(program, self.circuits.analyze(program), self.circuits, "Extended")
        for kind in ("divide", "fma", "constant"):
            self.assertIn(f'class="cg-node cg-{kind}"', svg)
        # a hexagon has six corners and an octagon eight
        shapes = dict(re.findall(r'class="cg-node cg-(divide|fma)"[^>]*>.*?<polygon class="cg-shape" points="([^"]*)"',
                                 svg))
        self.assertEqual((len(shapes["divide"].split()), len(shapes["fma"].split())), (6, 8))
        self.assertIn('<title>constant one = 1</title>', svg)
        self.assertEqual(svg.count("cg-edge cg-divisor"), 2)
        self.assertEqual(svg.count("cg-edge cg-addend"), 1)
        self.assertIn("body:not(.cg-live):has(#n-one:target,#L2:target) #n-one .cg-shape", rules)
        self.assertNotRegex(svg, r"#[0-9a-fA-F]{6}")
        key = drawing.key(*drawing.build(program, self.circuits))
        for kind in ("constant", "fma", "divide"):
            self.assertIn(f"cg-swatch cg-{kind}", key)
        self.assertIn("Divisor", key)
        self.assertIn("Added term", key)

    def test_summary_of_the_new_kinds(self):
        program = self.circuits.parse(EXTENDED)
        summary = drawing.summary_svg(program, self.circuits.analyze(program), self.circuits, "Extended")
        self.assertIn("2 divisions<", summary)
        self.assertIn("1 fused multiply-add<", summary)
        self.assertIn("1 constant<", summary)
        bands = re.findall(r'class="cg-band-label"[^>]*>([^<]*)<', summary)
        self.assertEqual(bands, ["Inputs", "Step 1", "Step 2", "Step 3", "Step 4", "Step 5", "Outputs"])


if __name__ == "__main__":
    unittest.main()
