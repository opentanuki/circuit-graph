# Open TANUKI Circuit Graphs

This repository holds the tool that builds circuit graphs from the circuit
records of the [Open TANUKI database](https://github.com/opentanuki/database).

## Usage

The tool needs Python 3.11 or newer with PyYAML, and a checkout of the database,
whose `tools/circuits.py` parses the circuit files. The first command builds the
page of one circuit, named by its slug or identifier, and the second builds
every circuit; `--fragments` writes each page's body and head with a manifest
instead, for a site that adds its own frame. The tests read the database beside
this repository, and the script's test needs Node.

```sh
python3 circuit_graph.py ../database C000001 --output build
python3 circuit_graph.py ../database --all --output build
python3 -m unittest discover -s tests
```

## Licensing

Open TANUKI uses two licenses.

- **[Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE-CONTENT)** covers original prose, artwork, and mathematical content, including the guides and the generated graphs, to the extent protected by copyright or database rights.
- **[MIT](LICENSE)** covers the technical implementation, including the source code, the stylesheet and script, the tests, and configuration.

In files that combine both, the prose, artwork, and mathematical content remain under CC BY 4.0 and the code remains under MIT. For example, the explanatory comments in a source file use CC BY 4.0, while its code uses MIT.

When reusing CC BY 4.0 material, credit Open TANUKI and the identified creators, retain supplied notices, link to the [source](https://opentanuki.com/) and [license](https://creativecommons.org/licenses/by/4.0/), and indicate any changes. Third-party materials retain their own licenses and attribution requirements.
