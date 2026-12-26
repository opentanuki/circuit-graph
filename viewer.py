"""Read circuits from a database checkout and write their viewer pages: a heading, then the drawing and the program
side by side, with the key in a corner of the drawing and links to the program's sources below.

The circuit-text format belongs to the database, so every program is parsed by the checker in the checkout's
tools/circuits.py, which also supplies the counts shown in the toolbar and the bands of the drawing. A program with
algebraic constants lists them under its text, each with its polynomial, or its definition in earlier constants, and
its decimal approximation. The formulas are left as TeX for a page that typesets them, as the catalogue site does.
"""

from collections import Counter
from html import escape
import importlib.util
import re
import subprocess

import yaml

import drawing

# the repository whose files the Source links open
DATABASE_REPOSITORY = "https://github.com/opentanuki/database"
DIRECTION = {True: "Inputs at the top → outputs at the bottom", False: "First band at the top → outputs at the bottom"}


class DatabaseError(Exception):
    """The database checkout lacks a record, a file, or the circuit checker that the tool needs."""


def read_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_checker(database):
    """The circuit checker of the database checkout, loaded from its path so that there is one parser."""
    path = database / "tools" / "circuits.py"
    if not path.is_file():
        raise DatabaseError(f"{database} has no tools/circuits.py, the parser of the circuit-text format")
    spec = importlib.util.spec_from_file_location("database_circuits", path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as error:
        raise DatabaseError(f"{path} could not be loaded: {error}") from error
    for name in ("parse", "analyze", "stage_of", "CircuitError"):
        if not hasattr(module, name):
            raise DatabaseError(f"{path} does not provide {name}, so it is not a circuit-text checker")
    return module


def records(database, kind):
    """Records of one type, stored as id.yml or slug.yml, or as kind.yml in a directory, with their paths."""
    directory = database / f"{kind}s"
    if not directory.is_dir():
        return []
    paths = sorted(directory.glob("*.yml")) + sorted(directory.rglob(f"*/{kind}.yml"))
    return [(read_yaml(path), path) for path in paths]


def find(database, kind, key):
    """One record by identifier, read without parsing the others."""
    directory = database / f"{kind}s"
    for path in [directory / f"{key}.yml", *sorted(directory.glob(f"*/{kind}.yml"))]:
        if path.is_file() and re.search(rf"^id: {re.escape(key)}\s*$", path.read_text(encoding="utf-8"), re.M):
            return read_yaml(path)
    raise DatabaseError(f"{database} has no {kind} record {key}")


class Catalogue:
    """The circuits of a database checkout with their parsed programs, and lookups of the records they name."""

    def __init__(self, database):
        self.database = database.resolve()
        if not (self.database / "circuits").is_dir():
            raise DatabaseError(f"{database} is not a database checkout with a circuits directory")
        self.checker = load_checker(self.database)
        self.cache = {}
        self.entries = []
        for record, path in records(self.database, "circuit"):
            file = path.parent / record["file"]
            try:
                program = self.checker.parse(file.read_text(encoding="utf-8"))
            except (OSError, self.checker.CircuitError) as error:
                raise DatabaseError(f"{file}: {error}") from error
            analysis = self.checker.analyze(program)
            algorithm = self.record("algorithm", record["algorithm"])
            mapping = self.record("map", algorithm["map"])
            self.entries.append({
                "record": record, "path": path, "file": file, "program": program, "analysis": analysis,
                "algorithm": algorithm, "map": mapping,
                "counts": {"products": analysis.products, "additions": analysis.additions_and_subtractions,
                           "scalings": analysis.scalar_multiplications, "depth": analysis.depth,
                           "divisions": getattr(analysis, "divisions", 0), "fused": getattr(analysis, "fused", 0)},
            })

    def record(self, kind, key):
        if (kind, key) not in self.cache:
            self.cache[(kind, key)] = find(self.database, kind, key)
        return self.cache[(kind, key)]

    def select(self, keys):
        """The circuits named by slug or identifier, in the order given."""
        out = []
        for key in keys:
            entry = next((e for e in self.entries if key in (e["record"]["id"], e["record"]["slug"])), None)
            if entry is None:
                raise DatabaseError(f"no circuit has the slug or identifier {key}")
            out.append(entry)
        return out

    def owner(self, mapping):
        """The object whose operation a map is, or the object of its first input."""
        key = mapping["definition"].get("object") or next(
            (s.get("object") for s in mapping["inputs"] if s.get("object")), None)
        try:
            return self.record("object", key) if key else None
        except DatabaseError:
            return None

    def git(self, *args):
        """The output of a read-only git command in the database checkout, or None when it fails."""
        try:
            run = subprocess.run(["git", "-C", str(self.database), *args], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        return run.stdout.strip() if run.returncode == 0 else None

    def source_link(self, entry):
        """The program file in the database repository, at the last commit that changed it when the checkout holds
        that version, and on the main branch otherwise."""
        path = entry["file"].relative_to(self.database).as_posix()
        revision = self.git("log", "-1", "--format=%H", "--", path)
        clean = revision and self.git("diff", "--quiet", "HEAD", "--", path) is not None
        return f"{DATABASE_REPOSITORY}/blob/{revision if clean else 'main'}/{path}"

    def located(self, citation):
        """A link to a file in a cited repository at the cited revision, or None for a file cited without one,
        since the site links files only at a recorded commit."""
        if citation.get("url"):
            return citation["url"]
        try:
            reference = self.record("reference", citation.get("reference", ""))
        except DatabaseError:
            return None
        repo = reference.get("repository", {}).get("url") or reference.get("url")
        if not repo:
            return None
        if citation.get("path"):
            return f"{repo}/blob/{citation['revision']}/{citation['path']}" if citation.get("revision") else None
        return repo

    def lean_link(self, entry):
        """A Lean proof of the circuit: a formalization or proof-assistant verification that the circuit record cites
        or that names the circuit as a target, or else one cited by a result that names the circuit's algorithm."""
        record = entry["record"]
        if "verifications" not in self.cache:
            self.cache["verifications"] = {v["id"]: v for v, _ in records(self.database, "verification")}
        verifications = self.cache["verifications"]

        def from_verification(check, key):
            if check.get("method") != "proof-assistant":
                return None
            for target in check.get("targets") or [check.get("target", {})]:
                if key in target.values():
                    return self.located({**check.get("source", {}), **{k: target[k] for k in ("path",) if k in target}})
            return self.located(check.get("source", {}))

        def from_evidence(items, key):
            for item in items:
                if item["role"] == "formalization" and "citation" in item:
                    link = self.located(item["citation"])
                    if link:
                        return link
                if "verification" in item and item["verification"] in verifications:
                    link = from_verification(verifications[item["verification"]], key)
                    if link:
                        return link
            return None

        link = from_evidence(record.get("evidence", []), record["id"])
        if link:
            return link
        for check in verifications.values():
            if any(t.get("circuit") == record["id"] for t in check.get("targets") or [check.get("target", {})]):
                link = from_verification(check, record["id"])
                if link:
                    return link
        # only results whose text names the algorithm are parsed
        for path in sorted((self.database / "results").glob("*.yml")):
            if record["algorithm"] not in path.read_text(encoding="utf-8"):
                continue
            result = read_yaml(path)
            named = set(result.get("algorithms", []))
            value = result.get("value")
            for point in value.get("points", []) if isinstance(value, dict) else []:
                named.update(point.get("algorithms", []))
            if record["algorithm"] in named:
                link = from_evidence(result.get("evidence", []), result["id"])
                if link:
                    return link
        return None


def tex(text):
    """Text with each $...$ formula kept as TeX in a span, which a page that typesets formulas can replace."""
    return "".join(f'<span class="cg-tex">{escape(part[1:-1])}</span>' if len(part) > 1 and part[0] == part[-1] == "$"
                   else escape(part) for part in re.split(r"(\$[^$]+\$)", text))


def tex_name(name):
    """A name of the program in TeX: a letter followed by digits as the letter with a subscript, a single letter as
    itself, and any other name as italic text."""
    match = re.fullmatch(r"([A-Za-z])([0-9]+)", name)
    if match:
        letter, digits = match.groups()
        return f"{letter}_{digits}" if len(digits) == 1 else f"{letter}_{{{digits}}}"
    return name if len(name) == 1 else r"\mathit{" + name.replace("_", r"\_") + "}"


def polynomial_tex(poly, names):
    """A polynomial in TeX, with its terms by decreasing degree. The polynomial maps each monomial, a tuple of indices
    into names with one entry for each factor, to its rational coefficient."""
    def number(c):
        return str(c.numerator) if c.denominator == 1 else rf"\tfrac{{{c.numerator}}}{{{c.denominator}}}"

    def power(k, e):
        return tex_name(names[k]) + ("" if e == 1 else f"^{e}" if e < 10 else f"^{{{e}}}")

    terms = sorted(poly.items(), key=lambda t: (-len(t[0]), [-t[0].count(k) for k in range(len(names))]))
    out = ""
    for monomial, c in terms:
        factors = " ".join(power(k, e) for k, e in sorted(Counter(monomial).items()))
        body = number(abs(c)) if not factors else factors if abs(c) == 1 else number(abs(c)) + factors
        out += ("-" if c < 0 else "") + body if not out else (" - " if c < 0 else " + ") + body
    return out or "0"


def constant_formula(program, name, checker):
    """An algebraic constant's polynomial in TeX, read from its line as the checker reads it, as the root of that
    polynomial, or as the constant's definition in earlier constants when the polynomial involves them."""
    names = list(program.algebraic)
    names = names[:names.index(name) + 1]
    local = checker.polynomial(program.algebraic[name].text, names)
    me = len(names) - 1
    if all(i == me for monomial in local for i in monomial):
        return f"root of ${polynomial_tex(local, names)}$"
    # the polynomial is a*c + q with q in earlier constants, which defines c as -q/a
    lead = local[(me,)]
    value = {monomial: -c / lead for monomial, c in local.items() if monomial != (me,)}
    return rf"${tex_name(name)} \coloneqq {polynomial_tex(value, names)}$"


def constants_list(program, checker, full):
    """The algebraic constants of a program, each linked to its node, or to its line when the drawing is a summary,
    with its formula and its approximation, or nothing for a program without them."""
    algebraic = getattr(program, "algebraic", {})
    if not algebraic:
        return ""
    items = []
    for name, constant in algebraic.items():
        href = f"#n-{name}" if full else f"#L{program.constant_lines[name]}"
        items.append(f'<div class="cg-constant" id="{drawing.constant_entry(name)}"><dt><a href="{href}">'
                     f'{escape(name)}</a></dt><dd>{tex(constant_formula(program, name, checker))}</dd>'
                     f'<dd class="cg-approx">≈ {escape(constant.approximation)}</dd></div>')
    return ('<section class="cg-constants" id="cg-constants" aria-label="Algebraic constants">'
            '<div class="cg-program-head"><span>Algebraic constants</span></div>'
            f'<dl>{"".join(items)}</dl></section>')


def line_targets(program, full):
    """The drawing node that each program line links to, or None for a line without one."""
    targets = {}
    if not full:
        return targets
    alias = {name: f"n-{name}" for names in program.inputs for name in names}
    for name, number in getattr(program, "constant_lines", {}).items():
        alias[name] = targets[number] = f"n-{name}"
    for line in program.lines:
        alias[line.name] = alias[line.terms[0][1]] if line.is_copy else f"n{line.number}"
        targets[line.number] = alias[line.name]
    outputs = {name: f"n-out{j}" for j, name in reversed(list(enumerate(program.outputs)))}
    for line in program.lines:
        if line.is_copy and line.name in outputs:
            targets[line.number] = outputs[line.name]
    return targets


def code_block(program, full):
    """The program file verbatim, with an anchor on every line and links to and from the drawing."""
    targets = line_targets(program, full)
    out = []
    for number, raw in enumerate(program.source, 1):
        text = raw.rstrip()
        if text.startswith("#") or not text.strip():
            body = f'<span class="cm">{escape(text)}</span>' if text else ""
        elif full and (number in program.input_lines or number == program.output_line):
            words = text.split()
            names = []
            for k, word in enumerate(words[1:]):
                target = f"n-{word}" if number in program.input_lines else f"n-out{k}"
                names.append(f'<a href="#{target}">{escape(word)}</a>')
            body = f'<span class="kw">{escape(words[0])}</span> ' + " ".join(names)
        elif full and number in getattr(program, "constant_lines", {}).values():
            # constant name = value, verbatim, with the name linked to its node
            space, name, rest = re.fullmatch(r"constant([ \t]+)([A-Za-z][A-Za-z0-9_]*)(.*)", text).groups()
            body = (f'<span class="kw">constant</span>{space}<a href="#n-{escape(name)}">{escape(name)}</a>'
                    f'{escape(rest)}')
        else:
            body = escape(text)
        target = targets.get(number)
        gutter = (f'<a class="ln" href="#{target}" title="Show in the drawing">{number}</a>' if target
                  else f'<a class="ln" href="#L{number}">{number}</a>')
        out.append(f'<span class="code-line" id="L{number}">{gutter}{body}</span>')
    # each line is an inline block on a line of its own, so that copied text keeps its line breaks
    return "\n".join(out)


def crumbs(catalogue, entry, link_root):
    """The path from the catalogue to the circuit, linked in the catalogue's URL scheme when link_root is given."""
    mapping, owner = entry["map"], catalogue.owner(entry["map"])

    def item(label, href):
        return f'<a href="{link_root}{href}">{escape(label)}</a>' if link_root is not None else escape(label)

    parts = [item("Catalogue", "index.html")]
    if owner:
        parts.append(item(owner["name"], f'objects/{owner["slug"]}/'))
    parts.append(item(mapping["name"], f'maps/{mapping["slug"]}/'))
    return " › ".join(parts) + f' › {escape(entry["record"]["name"])}'


def fragment(catalogue, entry, link_root=None, asset_root="../assets/"):
    """The body of a circuit page and the style rules for its head: the heading, then the viewer with the drawing
    and the program, the key, and the links below it."""
    record, program = entry["record"], entry["program"]
    full = len(program.lines) <= drawing.FULL_GRAPH_LIMIT
    title = f"Drawing of the circuit {record['name']}"
    if full:
        svg, rules = drawing.svg(program, entry["analysis"], catalogue.checker, title)
    else:
        svg, rules = drawing.summary_svg(program, entry["analysis"], catalogue.checker, title), ""
    file = record["file"]
    summary = f'<p class="cg-summary">{tex(record["summary"])}</p>' if record.get("summary") else ""
    size = f"{len(program.lines)} lines · {entry['counts']['products']} products"
    lean = catalogue.lean_link(entry)
    links = ([f'<a href="{escape(lean)}">Lean proof ↗</a>'] if lean else []) + [
        f'<a href="{escape(catalogue.source_link(entry))}">Source ↗</a>',
        f'<a href="{escape(file)}" download>{escape(file)} ↓</a>']
    key = drawing.key(*drawing.build(program, catalogue.checker)) if full else ""
    body = f"""<div class="cg-page">
<div class="cg-heading"><div><nav class="crumbs" aria-label="Breadcrumb">{crumbs(catalogue, entry, link_root)}</nav>
<h1>{escape(record["name"])}</h1>{summary}</div>
<p class="cg-direction">{DIRECTION[full]}</p></div>
<section class="cg-viewer" id="drawing" aria-label="Drawing and program">
<div class="cg-toolbar"><span class="cg-toolbar-count">{escape(record["id"])} · {size}</span>
<span class="cg-toolbar-help js-only">Drag to pan · scroll or pinch to zoom · select a node or a line</span>
<span class="cg-toolbar-help nojs-only">Scroll the drawing to move around · select a node or a line</span>
<div class="cg-zoom js-only" role="group" aria-label="Drawing view"><button type="button" id="cg-zoom-out" title="Zoom out" aria-label="Zoom out">−</button><button type="button" id="cg-zoom-in" title="Zoom in" aria-label="Zoom in">+</button><button type="button" id="cg-fit">Fit</button></div></div>
<div class="cg-workspace"><div class="cg-stage"><div class="cg-viewport" id="cg-viewport">{svg}</div>{key}</div>
<aside class="cg-program" id="program" aria-label="Program"><div class="cg-program-head"><span>Program</span></div>
<div class="cg-code" tabindex="0"><pre><code>{code_block(program, full)}</code></pre></div>
{constants_list(program, catalogue.checker, full)}</aside></div>
<div class="cg-bottom">{"".join(links)}</div>
</section>
</div>
<script src="{asset_root}circuit.js"></script>"""
    return body, rules


def standalone(body, rules, name, asset_root="../assets/"):
    """A complete page around a fragment, with the palette that the stylesheet's variables need."""
    style = f"<style>\n{rules}\n</style>\n" if rules else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(name)} | Open TANUKI circuit graph</title>
<link rel="stylesheet" href="{asset_root}palette.css">
<link rel="stylesheet" href="{asset_root}circuit.css">
{style}</head>
<body>
<main id="main" class="cg-standalone">
{body}
</main>
</body>
</html>
"""
