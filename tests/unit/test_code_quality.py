"""Static checks on mm3k.py."""
import ast
import os
import subprocess
import sys

import pytest

MM3K = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "mm3k.py")


def tree():
    with open(MM3K) as f:
        return ast.parse(f.read())


def test_mm3k_parses():
    tree()


@pytest.mark.xfail(reason="#18: os, Timestamp, hashlib and boto3 are imported but unused")
def test_no_unused_imports():
    t = tree()
    imported = {}
    for node in ast.walk(t):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                imported[a.asname or a.name] = node.lineno
    used = {n.id for n in ast.walk(t) if isinstance(n, ast.Name)}
    unused = sorted(name for name in imported if name not in used)
    assert unused == []


@pytest.mark.xfail(reason="#24: bare except clauses")
def test_no_bare_except():
    bare = [h.lineno for h in ast.walk(tree()) if isinstance(h, ast.ExceptHandler) and h.type is None]
    assert bare == []


def test_help_text():
    out = subprocess.run([sys.executable, MM3K, "--help"], capture_output=True, text=True, check=True).stdout
    flat = " ".join(out.split())
    assert "loadersd" not in flat and "Maxiumum" not in flat
    # each option appears in the usage line first; rsplit takes its entry in the options list
    mm3k_db_help = flat.rsplit("--mm3k-database MM3K_DATABASE", 1)[1].split("--", 1)[0]
    assert "Source URI" not in mm3k_db_help
    # segmenters don't enforce a maximum segment size, so the help mustn't claim one
    chunk_help = flat.rsplit("--chunk-gb-target CHUNK_GB_TARGET", 1)[1].split("--", 1)[0]
    assert "maximum" not in chunk_help.lower()
