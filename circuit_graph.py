#!/usr/bin/env python3
"""Build circuit graph pages from the circuit records of an Open TANUKI database checkout.

A page shows the drawing of a circuit beside its program, with panning, zooming, and linked selection when its script
runs, and native scrolling and anchors when it does not. By default each page is a complete document. With
--fragments the tool writes the body and head of each page and a manifest instead, for a site that wraps them in its
own frame, as the catalogue site does.
"""

import argparse
import json
from pathlib import Path
import shutil
import sys

import viewer

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"


def build(database, keys, output, fragments=False, link_root=None, asset_root=None):
    """Write the pages of the named circuits, or of every circuit when keys is empty, and return the manifest."""
    catalogue = viewer.Catalogue(database)
    entries = catalogue.select(keys) if keys else catalogue.entries
    asset_root = asset_root if asset_root is not None else "../assets/"
    (output / "assets").mkdir(parents=True, exist_ok=True)
    for name in ("circuit.css", "circuit.js") + (() if fragments else ("palette.css",)):
        shutil.copyfile(ASSETS / name, output / "assets" / name)
    manifest = []
    for entry in entries:
        record = entry["record"]
        folder = output / record["slug"]
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(entry["file"], folder / record["file"])
        body, rules = viewer.fragment(catalogue, entry, link_root, asset_root)
        item = {"id": record["id"], "slug": record["slug"], "name": record["name"], "map": entry["map"]["id"],
                "file": record["file"], "summary": record.get("summary", ""), "lines": len(entry["program"].lines),
                "counts": entry["counts"]}
        if fragments:
            (folder / "fragment.html").write_text(body, encoding="utf-8")
            (folder / "head.html").write_text(f"<style>\n{rules}\n</style>\n" if rules else "", encoding="utf-8")
            item.update(fragment=f"{record['slug']}/fragment.html", head=f"{record['slug']}/head.html")
        else:
            (folder / "index.html").write_text(viewer.standalone(body, rules, record["name"], asset_root), encoding="utf-8")
        manifest.append(item)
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
    args = parser.parse_args(argv)
    if bool(args.circuits) == args.all:
        parser.error("name circuits or give --all, but not both")
    try:
        manifest = build(args.database, args.circuits, args.output, args.fragments, args.link_root, args.asset_root)
    except viewer.DatabaseError as error:
        print(f"circuit_graph: {error}", file=sys.stderr)
        return 1
    print(f"Built {len(manifest)} circuit graph{'s' if len(manifest) != 1 else ''} in {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
