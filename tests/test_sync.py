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
        "open-buildings-temporal-2019/volume.tif",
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
        "open-buildings-temporal-2019/volume.tif",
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

# Partitions a due year lost are deleted with their item, and with their
# face's files when the face is left empty; other years' are kept.
before = {"2019/11": {}, "2019/13": {}, "2019/67": {}, "2020/67": {}}
after = {"2019/11": {}, "2020/67": {}}
gone = sync.removed_partitions(before, after, due=[2019])
check(f"removed partitions listed: {gone}", gone == [
    "open-buildings-temporal-2019/face-0/s2-13/s2-13.json",
    "open-buildings-temporal-2019/face-3/AGENTS.md",
    "open-buildings-temporal-2019/face-3/README.md",
    "open-buildings-temporal-2019/face-3/catalog.json",
    "open-buildings-temporal-2019/face-3/s2-67/s2-67.json",
    "open-buildings-temporal-2019/index/s2_cell=13/items.parquet",
    "open-buildings-temporal-2019/index/s2_cell=67/items.parquet",
])
check("the same keys on a retry", sync.removed_partitions(before, after, due=[2019]) == gone)
check("untouched years are never listed", sync.removed_partitions(before, {}, due=[2016]) == [])
check("face rule", [sync.face_of(c) for c in ("01", "1f", "21", "67", "85", "9b", "b5")]
      == [0, 0, 1, 3, 4, 4, 5])
with tempfile.TemporaryDirectory() as tmp:
    good = Path(tmp) / "ok.txt"
    good.write_text("\n".join(gone) + "\n")
    check("remover accepts every key the sync lists", remove_data.read_list(good) == gone)
    meta = "open-buildings-temporal-2019/face-3/s2-67/s2-67.json"
    for key in ("open-buildings-temporal-2019/collection.json", "open-buildings-temporal-2019/overview.tif",
                "other/index/s2_cell=67/items.parquet", "../x"):
        bad = Path(tmp) / "bad.txt"
        bad.write_text(key + "\n")
        try:
            remove_data.read_list(bad)
            check(f"remover refuses {key}", False)
        except SystemExit:
            pass

    class Recorder:
        def __init__(self):
            self.deleted = []

        def delete_object(self, Bucket, Key):
            self.deleted.append((Bucket, Key))

    rec = Recorder()
    with contextlib.redirect_stdout(io.StringIO()):
        remove_data.main([str(good)], client=rec)
    check("remover dry run deletes nothing", rec.deleted == [])
    with contextlib.redirect_stdout(io.StringIO()):
        remove_data.main([str(good), "--confirm"], client=rec)
    bucket, prefix = remove_data.split_s3_uri(remove_data.load_config()["write_prefix"])
    check("remover deletes exactly the prefixed keys",
          rec.deleted == [(bucket, f"{prefix}/{k}") for k in gone])
    rec = Recorder()
    bad.write_text("open-buildings-temporal-2019/collection.json\n")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            remove_data.main([str(bad), "--confirm"], client=rec)
    except SystemExit:
        pass
    check("remover deletes nothing from an invalid list", rec.deleted == [])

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
    check("unchanged run outputs changed=false", "changed=false" in text and "notices=[]\n" in text)
    check("unchanged run keeps the recorded probe", json.loads(state_path.read_text()) == STATE)


def run_main(tmp, new_state, rebuild, gates_ok=True):
    """sync.main() on a changed probe with rebuild and the gates stubbed."""
    state_path = Path(tmp) / "upstream.json"   # the same layout as --work DIR --state DIR/upstream.json
    state_path.write_text(json.dumps(STATE))
    stats = Path(tmp) / "stats.json"
    stats.write_text('{"partitions": {"2019/67": {}}}')
    out = Path(tmp) / "out"
    out.write_text("")
    saved = upstream.probe, sync.rebuild, sync.run, sync.STATS
    upstream.probe = lambda: copy.deepcopy(new_state)
    sync.rebuild = rebuild
    sync.STATS = str(stats)

    def fake_run(*args, **kw):
        if not gates_ok:
            raise RuntimeError("a gate failed")
    sync.run = fake_run
    os.environ["GITHUB_OUTPUT"] = str(out)
    sys.argv = ["sync.py", "--work", tmp, "--state", str(state_path)]
    err = None
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sync.main()
    except Exception as e:  # noqa: BLE001 - the test inspects it
        err = e
    finally:
        upstream.probe, sync.rebuild, sync.run, sync.STATS = saved
        del os.environ["GITHUB_OUTPUT"]
    return err, json.loads(state_path.read_text()), stats.read_text(), out.read_text()


changed_state = copy.deepcopy(STATE)
changed_state["manifests"]["11_EPSG_32631_2019_06_30"]["md5Hash"] = "z"


def fake_rebuild(due, state, work):
    # Like the real one: rewrite stats, write a distinct candidate.
    Path(sync.STATS).write_text('{"partitions": {}}')
    cand = Path(work) / "upstream.candidate.json"
    upstream.write(state, str(cand))
    return str(Path(work) / "changed"), str(Path(work) / "removed.txt"), str(cand)


# A failed gate restores stats and keeps the recorded probe, so a retry
# sees the same due year and the same removed partition.
with tempfile.TemporaryDirectory() as tmp:
    err, st, stats_text, text = run_main(tmp, changed_state, fake_rebuild, gates_ok=False)
    check("a failed gate is raised", isinstance(err, RuntimeError))
    check("a failed gate keeps the recorded probe", st == STATE)
    check("a failed gate restores stats", stats_text == '{"partitions": {"2019/67": {}}}')
    check("a failed gate outputs no changed=true", "changed=true" not in text)

# Passing gates promote the probe, even with --state inside --work.
with tempfile.TemporaryDirectory() as tmp:
    err, st, stats_text, text = run_main(tmp, changed_state, fake_rebuild)
    check(f"a passing run succeeds: {err!r}", err is None)
    check("a passing run promotes the probe", st == changed_state)
    check("a passing run outputs changed=true and the lists",
          "changed=true" in text and "removed_list=" in text and "changed_dir=" in text)

# Each notice gets its own stable key.
with tempfile.TemporaryDirectory() as tmp:
    both = copy.deepcopy(STATE)
    both["top_level"] = ["v1/", "v2/", "v3/"]
    both["manifests"]["01_EPSG_32723_2024_06_30"] = m("f")
    out = Path(tmp) / "out"
    os.environ["GITHUB_OUTPUT"] = str(out)
    real = upstream.probe
    upstream.probe = lambda: copy.deepcopy(both)
    sys.argv = ["sync.py", "--work", tmp, "--state", str(Path(tmp) / "s.json")]
    (Path(tmp) / "s.json").write_text(json.dumps(STATE))
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sync.main()
    finally:
        upstream.probe = real
        del os.environ["GITHUB_OUTPUT"]
    line = next(ln for ln in out.read_text().splitlines() if ln.startswith("notices="))
    notices = json.loads(line[len("notices="):])
    alone = sync.diff(STATE, {**STATE, "top_level": ["v1/", "v2/"]})[1]
    check("three notices, three keys", len(notices) == 3 and len({n["key"] for n in notices}) == 3)
    check("a notice keeps its key when another appears",
          sync.notice_key(alone[0]) in {n["key"] for n in notices})

# Removed folders: one notice each, keyed stably.
gone_two = sync.diff(STATE, {**STATE, "v1_folders": []})[1]
gone_one = sync.diff(STATE, {**STATE, "v1_folders": ["v1/manifests/"]})[1]
check("two removed folders, two notices", len(gone_two) == 2 and all("gone" in n for n in gone_two))
check("a removal keeps its key when the other is absent",
      [sync.notice_key(n) for n in gone_one][0] in {sync.notice_key(n) for n in gone_two})

if fails:
    print("\n".join(f"error  {f}" for f in fails))
    raise SystemExit(1)
print("OK: sync decisions")
