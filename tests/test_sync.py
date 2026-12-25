#!/usr/bin/env python3
"""The sync's decisions, offline: what is due, what is redrawn, and that an
unchanged bucket publishes nothing.

Run: python3 tests/test_sync.py
"""
import contextlib
import copy
import io
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import sync  # noqa: E402
import upstream  # noqa: E402

state = json.loads((ROOT / "tools" / "upstream.json").read_text())
fails = []


def check(name, cond):
    if not cond:
        fails.append(name)


# Unchanged: nothing due, no notice.
due, notices, changes = sync.diff(state, copy.deepcopy(state))
check("unchanged bucket is not due", due == [] and notices == [] and changes == {})

# A changed manifest makes its year due, and only that year.
new = copy.deepcopy(state)
name = next(n for n in new["manifests"] if n.endswith("_2019_06_30"))
new["manifests"][name]["md5Hash"] = "AAAAAAAAAAAAAAAAAAAAAA=="
due, notices, changes = sync.diff(state, new)
check("changed manifest makes its year due", due == [2019] and changes == {name: "changed"})

# A manifest that only moved in `updated` is not a change.
new = copy.deepcopy(state)
new["manifests"][name]["updated"] = "2030-01-01T00:00:00Z"
check("an updated time alone is not a change", sync.diff(state, new)[0] == [])

# Added and removed manifests.
new = copy.deepcopy(state)
new["manifests"]["01_EPSG_32723_2021_06_30_extra"] = dict(new["manifests"][name])
del new["manifests"][name]
due, _, changes = sync.diff(state, new)
check("added and removed manifests", set(changes.values()) == {"added", "removed"})

# A new release is a notice, never a due year.
new = copy.deepcopy(state)
new["top_level"] = sorted(new["top_level"] + ["v2/"])
due, notices, _ = sync.diff(state, new)
check("new top-level folder is a notice", due == [] and any("v2/" in n for n in notices))

# A manifest for a year the catalog lacks is a notice too.
new = copy.deepcopy(state)
new["manifests"]["01_EPSG_32723_2024_06_30"] = dict(state["manifests"][name])
due, notices, _ = sync.diff(state, new)
check("unknown year is a notice", due == [] and any("2024" in n for n in notices))

# Redraw: 2016 is every year's base; 2023 is 2016's.
check("redraw 2019", sync.years_to_redraw([2019]) == [2019])
check("redraw 2016", sync.years_to_redraw([2016]) == list(range(2016, 2024)))
check("redraw 2023", sync.years_to_redraw([2023]) == [2016, 2023])
check("mosaic for 2019", sync.years_to_mosaic([2019]) == [2016, 2019])
check("mosaic for 2016", sync.years_to_mosaic([2016]) == [2016, 2023])

# End to end with the probe stubbed: an unchanged bucket outputs changed=false.
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "out"
    os.environ["GITHUB_OUTPUT"] = str(out)
    real = upstream.probe
    upstream.probe = lambda: copy.deepcopy(state)
    sys.argv = ["sync.py", "--work", tmp]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sync.main()
    finally:
        upstream.probe = real
        del os.environ["GITHUB_OUTPUT"]
    check("unchanged run outputs changed=false", "changed=false" in out.read_text())

if fails:
    print("\n".join(f"error  {f}" for f in fails))
    raise SystemExit(1)
print("OK: sync decisions")
