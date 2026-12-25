#!/usr/bin/env python3
"""The sync's decisions, offline, on a small fixture probe.

What is due, what is redrawn, which files enter the upload set, which
partitions are deleted, that the probe's listing follows every page, and
that an unchanged bucket publishes nothing.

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
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import remove_data  # noqa: E402
import sync  # noqa: E402
import upstream  # noqa: E402


def m(md5, gen="1"):
    return {"md5Hash": md5, "generation": gen, "size": 100, "updated": "2024-10-31T09:00:00Z"}


# A controlled probe, independent of what Google's bucket holds today.
STATE = {
    "top_level": ["v1/"],
    "v1_folders": ["v1/geotiffs/", "v1/manifests/"],
    "manifests": {
        "11_EPSG_32631_2016_06_30": m("a"),
        "11_EPSG_32631_2019_06_30": m("b"),
        "19_EPSG_32737_2019_06_30": m("c"),
        "95_EPSG_32723_2023_06_30": m("d"),
    },
}
fails = []


def check(name, cond):
    if not cond:
        fails.append(name)


# Unchanged: nothing due, no notice.
due, notices, changes = sync.diff(STATE, copy.deepcopy(STATE))
check("unchanged bucket is not due", due == [] and notices == [] and changes == {})

# A changed manifest makes its year due, and only that year.
new = copy.deepcopy(STATE)
new["manifests"]["11_EPSG_32631_2019_06_30"]["md5Hash"] = "z"
due, notices, changes = sync.diff(STATE, new)
check("changed manifest makes its year due",
      due == [2019] and changes == {"11_EPSG_32631_2019_06_30": "changed"})

# A new generation with the same bytes is still a change.
new = copy.deepcopy(STATE)
new["manifests"]["95_EPSG_32723_2023_06_30"]["generation"] = "2"
check("a new generation is a change", sync.diff(STATE, new)[0] == [2023])

# A manifest that only moved in `updated` is not a change.
new = copy.deepcopy(STATE)
new["manifests"]["11_EPSG_32631_2019_06_30"]["updated"] = "2030-01-01T00:00:00Z"
check("an updated time alone is not a change", sync.diff(STATE, new)[0] == [])

# Added and removed manifests make their years due.
new = copy.deepcopy(STATE)
new["manifests"]["01_EPSG_32723_2021_06_30"] = m("e")
del new["manifests"]["11_EPSG_32631_2016_06_30"]
due, _, changes = sync.diff(STATE, new)
check("added and removed manifests", changes == {"01_EPSG_32723_2021_06_30": "added",
                                                 "11_EPSG_32631_2016_06_30": "removed"})
check("added and removed years are due", due == [2016, 2021])

# A new release is a notice, never a due year.
new = copy.deepcopy(STATE)
new["top_level"] = ["v1/", "v2/"]
due, notices, _ = sync.diff(STATE, new)
check("new top-level folder is a notice", due == [] and any("v2/" in n for n in notices))
new = copy.deepcopy(STATE)
new["v1_folders"].append("v1/geotiffs-fixed/")
check("new v1 folder is a notice", any("geotiffs-fixed" in n for n in sync.diff(STATE, new)[1]))

# A manifest for a year the catalog lacks is a notice too.
new = copy.deepcopy(STATE)
new["manifests"]["01_EPSG_32723_2024_06_30"] = m("f")
due, notices, _ = sync.diff(STATE, new)
check("unknown year is a notice", due == [] and any("2024" in n for n in notices))

# Redraw: 2016 is every year's base; 2023 is 2016's.
check("redraw 2019", sync.years_to_redraw([2019]) == [2019])
check("redraw 2016", sync.years_to_redraw([2016]) == list(range(2016, 2024)))
check("redraw 2023", sync.years_to_redraw([2023]) == [2016, 2023])
check("mosaic for 2019", sync.years_to_mosaic([2019]) == [2016, 2019])
check("mosaic for 2016", sync.years_to_mosaic([2016]) == [2016, 2023])

# The upload set: due years' partitions, redrawn years' COGs, every
# partition-item table, and nothing else; each a hard link to the original.
with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "publish"
    files = [
        "open-buildings-temporal-2016/items.parquet",
        "open-buildings-temporal-2016/overview.tif",
        "open-buildings-temporal-2016/change.tif",
        "open-buildings-temporal-2016/index/s2_cell=11/items.parquet",
        "open-buildings-temporal-2019/items.parquet",
        "open-buildings-temporal-2019/overview.tif",
        "open-buildings-temporal-2019/change.tif",
        "open-buildings-temporal-2019/index/s2_cell=11/items.parquet",
        "open-buildings-temporal-2019/index/s2_cell=19/items.parquet",
        "open-buildings-temporal-2019/stray.tmp",
        "open-buildings-temporal-2020/items.parquet",
        "open-buildings-temporal-2020/overview.tif",
        "open-buildings-temporal-2020/index/s2_cell=11/items.parquet",
    ]
    for f in files:
        (data / f).parent.mkdir(parents=True, exist_ok=True)
        (data / f).write_text(f)
    changed = Path(tmp) / "changed"
    got = sync.collect_changed(str(data), str(changed), due=[2019], redraw=[2019])
    want = sorted([
        "open-buildings-temporal-2016/items.parquet",
        "open-buildings-temporal-2019/items.parquet",
        "open-buildings-temporal-2019/overview.tif",
        "open-buildings-temporal-2019/change.tif",
        "open-buildings-temporal-2019/index/s2_cell=11/items.parquet",
        "open-buildings-temporal-2019/index/s2_cell=19/items.parquet",
        "open-buildings-temporal-2020/items.parquet",
    ])
    check(f"upload set for 2019: {got}", got == want)
    check("upload set is hard links", all(
        os.path.samefile(changed / r, data / r) and not (changed / r).is_symlink() for r in want))
    got = sync.collect_changed(str(data), str(changed), due=[2016], redraw=[2016, 2019, 2020])
    check("a 2016 rebuild redraws the later years' COGs",
          "open-buildings-temporal-2020/overview.tif" in got
          and "open-buildings-temporal-2019/index/s2_cell=11/items.parquet" not in got)

# Partitions a due year lost are deleted; other years' are kept.
before = {"2019/11": {}, "2019/67": {}, "2020/67": {}}
after = {"2019/11": {}, "2020/67": {}}
gone = sync.removed_partitions(before, after, due=[2019])
check("removed partition listed", gone == ["open-buildings-temporal-2019/index/s2_cell=67/items.parquet"])
check("untouched years are never listed", sync.removed_partitions(before, {}, due=[2016]) == [])
with tempfile.TemporaryDirectory() as tmp:
    good = Path(tmp) / "ok.txt"
    good.write_text("\n".join(gone) + "\n")
    check("remover reads its list", remove_data.read_list(good) == gone)
    bad = Path(tmp) / "bad.txt"
    bad.write_text("open-buildings-temporal-2019/collection.json\n")
    try:
        remove_data.read_list(bad)
        check("remover refuses a non-partition key", False)
    except SystemExit:
        pass

# The listing follows every page and keeps the prefix and delimiter.
pages = {
    None: {"prefixes": ["v1/a/"], "items": [{"name": "v1/x.json"}], "nextPageToken": "t1"},
    "t1": {"items": [{"name": "v1/y.json"}], "nextPageToken": "t2"},
    "t2": {"prefixes": ["v1/b/"]},
}
seen = []


def fake_get_json(url):
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    seen.append(q)
    return pages[q.get("pageToken")]


real_get = upstream.get_json
upstream.get_json = fake_get_json
try:
    got = list(upstream.list_objects("v1/", "/"))
finally:
    upstream.get_json = real_get
check("listing yields every page once", got == [
    ("prefix", "v1/a/"), ("object", {"name": "v1/x.json"}), ("object", {"name": "v1/y.json"}),
    ("prefix", "v1/b/")])
check("listing keeps prefix and delimiter on every page",
      all(q["prefix"] == "v1/" and q["delimiter"] == "/" for q in seen) and len(seen) == 3)

# End to end with the probe stubbed: an unchanged bucket outputs changed=false
# and leaves the recorded probe alone.
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "out"
    state_path = Path(tmp) / "upstream.json"
    state_path.write_text(json.dumps(STATE))
    os.environ["GITHUB_OUTPUT"] = str(out)
    real = upstream.probe
    upstream.probe = lambda: copy.deepcopy(STATE)
    sys.argv = ["sync.py", "--work", tmp, "--state", str(state_path)]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sync.main()
    finally:
        upstream.probe = real
        del os.environ["GITHUB_OUTPUT"]
    text = out.read_text()
    check("unchanged run outputs changed=false", "changed=false" in text and "notice_key=\n" in text)
    check("unchanged run keeps the recorded probe", json.loads(state_path.read_text()) == STATE)

if fails:
    print("\n".join(f"error  {f}" for f in fails))
    raise SystemExit(1)
print("OK: sync decisions")
