# Open TANUKI Circuit Graph Tool

This repository holds the circuit graph tool of Open TANUKI, an open database
for algebraic complexity theory and arithmetic algorithms. A circuit of the
[Open TANUKI database](https://github.com/opentanuki/database) is a fixed
sequence of arithmetic operations that computes a map, and the tool draws it as
a page that shows the graph of the circuit beside its program.

For the full picture of Open TANUKI, see the [main
repository](https://github.com/opentanuki/opentanuki), the
[database](https://github.com/opentanuki/database), and the
[API](https://github.com/opentanuki/api).

## Overview

A page offers panning, zooming, and linked selection between the drawing and the
program when its script runs, and native scrolling and anchors when it does not.
The tool needs Python 3.11 or newer with PyYAML and a checkout of the database,
whose `tools/circuits.py` parses the circuit files. The first command below
builds the page of one circuit, named by its slug or identifier, and the second
builds every circuit, while `--fragments` writes the body and head of each page
with a manifest instead, for a site that adds its own frame. The tests read the
database beside this repository, and the test of the script needs Node.

```sh
python3 circuit_graph.py ../database C000001 --output build
python3 circuit_graph.py ../database --all --output build
python3 -m unittest discover -s tests
```

## Repository layout

- `circuit_graph.py` is the command-line entry point, `viewer.py` reads circuits
  from a database checkout and writes their pages, and `drawing.py` draws each
  circuit at build time, with the script and the stylesheets in `assets/`.
- `tests/` holds the test suite.

## Licensing

Open TANUKI uses two licenses.

- **[Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE-CONTENT)** covers original prose, artwork, and mathematical content, including the guides and the generated graphs, to the extent protected by copyright or database rights.
- **[MIT](LICENSE)** covers the technical implementation, including the source code, the stylesheet and script, the tests, and configuration.

In files that combine both, the prose, artwork, and mathematical content remain under CC BY 4.0 and the code remains under MIT. For example, the explanatory comments in a source file use CC BY 4.0, while its code uses MIT.

When reusing CC BY 4.0 material, credit Open TANUKI and the identified creators, retain supplied notices, link to the [source](https://opentanuki.com/) and [license](https://creativecommons.org/licenses/by/4.0/), and indicate any changes. Third-party materials retain their own licenses and attribution requirements.
