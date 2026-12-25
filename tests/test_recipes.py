#!/usr/bin/env python3
"""Every ```python recipe in a published Markdown file must run, and print
exactly the ```text block that follows it, when there is one.

The recipes read the index from the published S3 prefix and the GeoTIFFs from
Google's bucket. With OBT_QUERY_LOCAL=1 the index prefix is rewritten to the
staging tree (data_dir), as in tests/test_queries.py. In CI (CI_LIGHT=1) the
test skips unless OBT_QUERY_REMOTE=1. Needs duckdb, rasterio and pyproj.

Run: python3 tests/test_recipes.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from common import S3_BASE  # noqa: E402
from publish import load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
DATA = (ROOT / config["data_dir"]).resolve()


def recipes(text):
    """(code, expected output or None) for each python fence; the expected
    output is the next fence when that fence is ```text."""
    fences, lang, body = [], None, []
    for line in text.splitlines():
        if lang is None and line.startswith("```") and len(line) > 3:
            lang, body = line[3:].strip(), []
        elif lang is not None and line.strip() == "```":
            fences.append((lang, "\n".join(body) + "\n"))
            lang = None
        elif lang is not None:
            body.append(line)
    for i, (lang, code) in enumerate(fences):
        if lang == "python":
            nxt = fences[i + 1] if i + 1 < len(fences) else None
            yield code, (nxt[1] if nxt and nxt[0] == "text" else None)


remote = os.environ.get("OBT_QUERY_REMOTE") == "1"
local = os.environ.get("OBT_QUERY_LOCAL") == "1"
if os.environ.get("CI_LIGHT") == "1" and not remote:
    print("skip: CI_LIGHT is set and OBT_QUERY_REMOTE is not; no data to query")
    raise SystemExit(0)

errors = []
ran = 0
for doc in sorted(BASE.rglob("*.md")):
    for code, expected in recipes(doc.read_text()):
        if local:
            code = code.replace(S3_BASE, DATA.as_posix())
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write(code)
        env = {k: v for k, v in os.environ.items() if k != "AWS_PROFILE"}
        p = subprocess.run([sys.executable, "-I", f.name], capture_output=True, text=True, env=env)
        os.unlink(f.name)
        ran += 1
        where = doc.relative_to(ROOT)
        if p.returncode != 0:
            errors.append(f"{where}: recipe failed:\n{p.stderr[-2000:]}")
        elif expected is not None and p.stdout.strip() != expected.strip():
            errors.append(f"{where}: recipe printed\n{p.stdout}\nbut the page says\n{expected}")

if errors:
    print("\n\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {ran} python recipe(s) ran and matched their printed output")
