#!/usr/bin/env python3
"""Build circuit graph pages from the circuit records of an Open TANUKI database checkout.

A page shows the drawing of a circuit beside its program, with panning, zooming, and linked selection when its script
runs, and native scrolling and anchors when it does not. By default each page is a complete document. With
--fragments the tool writes the body and head of each page and a manifest instead, for a site that wraps them in its
own frame, as the catalogue site does.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import viewer

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"


def tool_version(catalogue):
    """A digest of the code that draws a page: this tool, its assets, and the database's circuit checker."""
    digest = hashlib.blake2b(digest_size=16)
    for path in [ROOT / "circuit_graph.py", ROOT / "viewer.py", ROOT / "drawing.py", *sorted(ASSETS.glob("*")),
                 catalogue.database / "tools" / "circuits.py"]:
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def fingerprint(version, catalogue, record, path, settings):
    """A digest of everything a circuit's page is drawn from: the code, the settings, the record fields the page shows,
    the program file, and the breadcrumbs and links that the records it names give it. None of it needs the program
    parsed."""
    stub = {"record": record, "file": path.parent / record["file"], **catalogue.names(record)}
    # only these fields of the record reach the page, so an edit elsewhere, such as an added citation, redraws nothing
    shown = {key: record.get(key) for key in ("id", "slug", "name", "summary", "file")} | {"map": stub["map"]["id"]}
    digest = hashlib.blake2b(digest_size=16)
    for part in (version, json.dumps(settings), json.dumps(shown, sort_keys=True), stub["file"].read_bytes(),
                 viewer.crumbs(catalogue, stub, settings[0]), catalogue.lean_link(stub) or "",
                 catalogue.source_link(stub)):
        digest.update((part if isinstance(part, bytes) else part.encode()) + b"\0")
    return digest.hexdigest()


def place(source, target):
    """Put a file at target as a hard link to source when the file system allows it, and as a copy otherwise."""
    target.unlink(missing_ok=True)
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def build(database, keys, output, fragments=False, link_root=None, asset_root=None, cache=None):
    """Write the pages of the named circuits, or of every circuit when keys is empty, and return the manifest.

    With a cache directory, a circuit whose fingerprint is already there is not drawn again: its page files are linked
    from the cache. After a build of every circuit, the cache keeps only the pages of this build."""
    catalogue = viewer.Catalogue(database)
    chosen = catalogue.located_records(keys) if keys else catalogue.circuits
    asset_root = asset_root if asset_root is not None else "../assets/"
    (output / "assets").mkdir(parents=True, exist_ok=True)
    for name in ("circuit.css", "circuit.js") + (() if fragments else ("palette.css",)):
        shutil.copyfile(ASSETS / name, output / "assets" / name)
    used_drawings, drawings = set(), (cache / "drawings" if cache else None)
    if cache:
        drawings.mkdir(parents=True, exist_ok=True)
    version = tool_version(catalogue) if cache else None
    pages = ("fragment.html", "head.html") if fragments else ("index.html",)
    manifest, used = [], set()
    for record, path in chosen:
        folder = output / record["slug"]
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path.parent / record["file"], folder / record["file"])
        if cache:
            key = fingerprint(version, catalogue, record, path, (link_root, asset_root, fragments))
            stored = cache / key
            used.add(key)
            if (stored / "item.json").is_file():
                for name in pages:
                    place(stored / name, folder / name)
                item = json.loads((stored / "item.json").read_text(encoding="utf-8"))
                manifest.append(item | {"fingerprint": key})
                continue
        # the drawing is kept by the program, the name, and the code alone, so a page whose links changed reuses it
        # without parsing the program again
        parts = None
        if cache:
            drawing_key = hashlib.blake2b((version + "\0" + record["name"] + "\0").encode()
                                          + (path.parent / record["file"]).read_bytes(), digest_size=16).hexdigest()
            used_drawings.add(drawing_key)
            stored_drawing = drawings / f"{drawing_key}.json"
            if stored_drawing.is_file():
                parts = json.loads(stored_drawing.read_text(encoding="utf-8"))
        if parts is not None:
            entry = {"record": record, "path": path, "file": path.parent / record["file"], **catalogue.names(record)}
        else:
            entry = catalogue.entry(record, path)
            parts = viewer.drawn(catalogue, entry)
            if cache:
                partial = drawings / f".{drawing_key}.{os.getpid()}"
                partial.write_text(json.dumps(parts, ensure_ascii=False), encoding="utf-8")
                partial.replace(stored_drawing)
        body, rules = viewer.fragment(catalogue, entry, link_root, asset_root, parts)
        item = {"id": record["id"], "slug": record["slug"], "name": record["name"], "map": entry["map"]["id"],
                "file": record["file"], "summary": record.get("summary", ""), "lines": parts["lines"],
                "counts": parts["counts"]}
        if fragments:
            (folder / "fragment.html").write_text(body, encoding="utf-8")
            (folder / "head.html").write_text(f"<style>\n{rules}\n</style>\n" if rules else "", encoding="utf-8")
            item.update(fragment=f"{record['slug']}/fragment.html", head=f"{record['slug']}/head.html")
        else:
            (folder / "index.html").write_text(viewer.standalone(body, rules, record["name"], asset_root), encoding="utf-8")
        if cache:
            # written to a fresh folder and renamed, so an interrupted build never leaves half an entry
            partial = cache / f".{key}.{os.getpid()}"
            shutil.rmtree(partial, ignore_errors=True)
            partial.mkdir(parents=True)
            for name in pages:
                shutil.copyfile(folder / name, partial / name)
            (partial / "item.json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
            shutil.rmtree(stored, ignore_errors=True)
            partial.rename(stored)
            item = item | {"fingerprint": key}
        manifest.append(item)
    if cache and not keys:
        for stale in cache.iterdir():
            if stale.name not in used and stale != drawings:
                shutil.rmtree(stale, ignore_errors=True)
        for stale in drawings.iterdir():
            if stale.stem not in used_drawings:
                stale.unlink(missing_ok=True)
    (output / "manifest.json").write_text(json.dumps({"circuits": manifest}, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("database", type=Path, help="checkout of the database repository")
    parser.add_argument("circuits", nargs="*", help="slugs or identifiers of the circuits to build")
    parser.add_argument("--all", action="store_true", help="build every circuit in the database")
    parser.add_argument("--output", type=Path, required=True, help="directory for the pages, one folder per circuit")
    parser.add_argument("--fragments", action="store_true",
                        help="write each page's body and head and a manifest, for a site that adds its own frame")
    parser.add_argument("--link-root", help="path from a page to the catalogue site, such as ../../, which links the "
                                            "breadcrumbs in the site's URL scheme")
    parser.add_argument("--asset-root", help="path from a page to the stylesheet and script, ../assets/ by default")
    parser.add_argument("--cache", type=Path, help="directory of drawn pages by content fingerprint, so that a build "
                                                   "draws only the circuits whose inputs changed")
    args = parser.parse_args(argv)
    if bool(args.circuits) == args.all:
        parser.error("name circuits or give --all, but not both")
    try:
        manifest = build(args.database, args.circuits, args.output, args.fragments, args.link_root, args.asset_root,
                         args.cache)
    except viewer.DatabaseError as error:
        print(f"circuit_graph: {error}", file=sys.stderr)
        return 1
    print(f"Built {len(manifest)} circuit graph{'s' if len(manifest) != 1 else ''} in {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
