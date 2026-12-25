"""Shared fixtures: the repository on the import path and the database checkout that the tests read."""

import os
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# the database checkout beside this repository, or the one named in CIRCUIT_GRAPH_DATABASE
DATABASE = Path(os.environ.get("CIRCUIT_GRAPH_DATABASE", ROOT.parent / "database")).resolve()


def needs_database(test):
    return unittest.skipUnless((DATABASE / "tools" / "circuits.py").is_file(),
                               f"no database checkout at {DATABASE}")(test)


def checker():
    import viewer
    return viewer.load_checker(DATABASE)
