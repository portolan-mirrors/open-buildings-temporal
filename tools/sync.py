"""Keep the catalog in step with Google's bucket. Run by .github/workflows/sync.yml.

usage: sync.py [--probe-only] [--dry-run] [--force-years 2016,...] [--work DIR]

1. Probe (a handful of requests, see tools/upstream.py): the bucket's top-level
   folders, the v1/ folders, and every v1 manifest's md5 and generation.
   Compare with tools/upstream.json.
2. A new top-level or v1/ folder is a new release. It is reported as a
   notice (GitHub output `notice`) for a person to review, and never added
   by itself.
3. A year is due when one of its manifests was added, removed or changed, or
   when --force-years names it. Nothing due: stop, publish nothing.
4. For each due year: download its manifests, list the v1 GeoTIFFs, rebuild
   the tile table and every partition of the year, read each GeoTIFF's 13 px
   overview, and rebuild the overview COGs. A year whose change COG compares
   against a rebuilt year is redrawn too. Then refresh tools/stats.json,
   the thumbnails and the catalog, and run the gates on the rebuilt files.
   Only then is the new probe written to tools/upstream.json, so a failed
   run is retried with the same due years.
5. Hard-link every rebuilt data file into WORK/changed, the only data the
   workflow uploads (GitHub output `changed_dir`), and list the partitions a
   due year no longer has in WORK/removed.txt (`removed_list`), which the
   workflow deletes, with the generated metadata that described them, after
   publishing the metadata that drops them.

The overview cache in WORK/ov13 is keyed by each manifest's tile paths and
generations, so a reused work directory never serves stale pixels.

A failed rebuild or gate restores tools/stats.json and leaves
tools/upstream.json alone, so a retry sees the same due years and removals.

GitHub outputs: changed = false | probe | true, changed_dir, removed_list,
notices (a JSON list of {key, text}; the key is a hash of the text).
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import upstream  # noqa: E402
from common import BUCKET_HTTPS, YEARS, collection_id, face_of  # noqa: E402

STATS = os.path.join(HERE, "stats.json")

PY = sys.executable


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    print(f"::{key}={value}" if not path else f"{key}={value}")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")


def year_of(manifest):
    return int(manifest.split("_")[-3])


def diff(old, new):
    """(due years, notices, per-manifest changes) between two probes."""
    notices = []
    # One notice per folder, so each keeps its key when others come and go.
    for key in ("top_level", "v1_folders"):
        for folder in sorted(set(new[key]) - set(old[key])):
            # The wording of the single-folder notices from before the split,
            # so their keys (and any acknowledgement) carry over.
            notices.append(f"new folder(s) in the bucket: {folder}. A new release? Review it by hand.")
        for folder in sorted(set(old[key]) - set(new[key])):
            notices.append(f"folder(s) gone from the bucket: {folder}.")
    changes = {}
    for name in sorted(set(old["manifests"]) | set(new["manifests"])):
        a, b = old["manifests"].get(name), new["manifests"].get(name)
        if a == b:
            continue
        if a is None:
            changes[name] = "added"
        elif b is None:
            changes[name] = "removed"
        elif (a["md5Hash"], a["generation"]) != (b["md5Hash"], b["generation"]):
            changes[name] = "changed"
    years = sorted({year_of(n) for n in changes})
    for y in years:
        if y not in YEARS:
            notices.append(f"manifests for {y}, a year this catalog does not have. Review it by hand.")
    return [y for y in years if y in YEARS], notices, changes


def notice_key(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def run(*args, **kw):
    print("+", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, **kw)


def fetch(url, dest):
    for i in range(6):
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(dest + ".tmp", "wb") as f:
                shutil.copyfileobj(r, f)
            os.replace(dest + ".tmp", dest)
            return
        except Exception:
            if i == 5:
                raise


def years_to_redraw(due):
    """Years whose overview COGs change: each due year, plus the years whose
    change COG compares against a due year (2016 is every year's base, and
    2023 is 2016's)."""
    redraw = set(due)
    if 2016 in due:
        redraw |= set(YEARS)
    if 2023 in due:
        redraw.add(2016)
    return sorted(redraw)


def years_to_mosaic(redraw):
    """Float overviews needed to draw `redraw`: each year and its comparison year."""
    need = set(redraw)
    for y in redraw:
        need.add(2023 if y == 2016 else 2016)
    return sorted(need)


def collect_changed(data, changed, due, redraw):
    """Hard-link the files this run rebuilt from DATA into CHANGED.

    The upload set: every partition of a due year, the overview and change
    COGs of a redrawn year, and every year's partition-item table
    (make_catalog rewrites them; unchanged ones are byte-identical, so
    re-uploading them is harmless and small). Returns the relative paths.
    """
    shutil.rmtree(changed, ignore_errors=True)
    out = []
    for root, _, files in os.walk(data):
        for name in files:
            src = os.path.join(root, name)
            rel = os.path.relpath(src, data)
            parts = rel.split(os.sep)
            if len(parts) < 2:
                continue
            year = int(parts[0].rsplit("-", 1)[1])
            wanted = (parts[1:] == ["items.parquet"]) or \
                (year in due and parts[1] == "index" and name == "items.parquet") or \
                (year in redraw and parts[1:] in (["overview.tif"], ["change.tif"], ["volume.tif"]))
            if wanted:
                dst = os.path.join(changed, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.link(src, dst)
                out.append(rel)
    return sorted(out)


def removed_partitions(before, after, due):
    """Keys of what the published tree loses with the partitions a due year no longer has.

    Derived from the partition statistics alone, so a retry after a failed
    gate lists the same keys: each lost partition's item, the generated files
    of a face left with no partition, then the partition data itself.
    """
    meta, data = [], []
    for key in sorted(set(before) - set(after)):
        year, cell = key.split("/")
        if int(year) not in due:
            continue
        coll = collection_id(int(year))
        face = face_of(cell)
        meta.append(f"{coll}/face-{face}/s2-{cell}/s2-{cell}.json")
        if not any(k.startswith(f"{year}/") and face_of(k.split("/")[1]) == face for k in after):
            for name in ("catalog.json", "README.md", "AGENTS.md"):
                meta.append(f"{coll}/face-{face}/{name}")
        data.append(f"{coll}/index/s2_cell={cell}/items.parquet")
    return sorted(set(meta)) + data


def rebuild(due, state, work):
    """Rebuild the due years in WORK.

    Returns (changed-file directory, removed-keys file). tools/upstream.json
    is not touched: main() promotes the new probe only after the gates pass,
    so a failed run is retried with the same due years.
    """
    data = os.path.join(work, "publish")
    build = os.path.join(work, "build")
    mdir = os.path.join(work, "manifests")
    os.makedirs(mdir, exist_ok=True)
    os.makedirs(build, exist_ok=True)
    redraw = years_to_redraw(due)
    mosaic = years_to_mosaic(redraw)
    read_years = sorted(set(due) | set(mosaic))
    # Manifests and the listing: every year we will read pixels for.
    names = [n for n in state["manifests"] if year_of(n) in read_years]
    with open(os.path.join(work, "manifests.jsonl"), "w") as f:
        for n in names:
            m = state["manifests"][n]
            f.write(json.dumps({"name": f"v1/manifests/{n}.json", **m}) + "\n")
            fetch(f"{BUCKET_HTTPS}v1/manifests/{n}.json", os.path.join(mdir, f"{n}.json"))
    listing = os.path.join(work, "geotiffs.jsonl")
    run(PY, os.path.join(HERE, "upstream.py"), "list", "v1/geotiffs/", listing + ".all")
    keep = tuple(f"_{y}_06_30/" for y in read_years)
    with open(listing + ".all") as src, open(listing, "w") as dst:
        for line in src:
            if any(k in line for k in keep):
                dst.write(line)
    os.remove(listing + ".all")
    tiles = os.path.join(work, "tiles.parquet")
    run(PY, os.path.join(HERE, "tile_table.py"), mdir, os.path.join(work, "manifests.jsonl"), listing, tiles)
    years_arg = ",".join(str(y) for y in due)
    for y in due:
        shutil.rmtree(os.path.join(data, collection_id(y), "index"), ignore_errors=True)
        shutil.rmtree(os.path.join(build, "partitions", collection_id(y)), ignore_errors=True)
    workers = str(max(2, os.cpu_count() or 2))
    run(PY, os.path.join(HERE, "build_index.py"), tiles, data, build, "--years", years_arg, "--workers", workers)
    # The overview cache is keyed by each manifest's tile paths and
    # generations, so a reused work directory never serves stale pixels.
    ov = os.path.join(work, "ov13")
    for y in mosaic:
        run(PY, os.path.join(HERE, "read_overviews.py"), tiles, ov, "--years", str(y), "--concurrency", "96")
        run(PY, os.path.join(HERE, "make_overview.py"), "float", tiles, ov, str(y), build)
    for y in redraw:
        run(PY, os.path.join(HERE, "make_overview.py"), "visual", build, str(y), data)
    before = json.load(open(STATS))["partitions"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run(PY, os.path.join(HERE, "update_stats.py"), build, data, "--years", years_arg,
        "--overview-years", ",".join(str(y) for y in redraw), "--updated", now)
    after = json.load(open(STATS))["partitions"]
    # The thumbnail keeps its previous image when the render fails.
    run(PY, os.path.join(HERE, "render_thumbnail.py"), data, "--years", ",".join(str(y) for y in redraw))
    # A distinct file, never the recorded probe itself; main() promotes it.
    candidate = os.path.join(work, "upstream.candidate.json")
    upstream.write(state, candidate)
    run(PY, os.path.join(HERE, "make_catalog.py"), "--data-dir", data, "--upstream", candidate)
    changed = os.path.join(work, "changed")
    collect_changed(data, changed, due, redraw)
    # Lost partitions: their generated metadata first, then their data.
    removed = os.path.join(work, "removed.txt")
    with open(removed, "w") as f:
        f.writelines(k + "\n" for k in removed_partitions(before, after, due))
    return changed, removed, candidate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-years", default="")
    ap.add_argument("--work", default=os.path.join(ROOT, "work"))
    ap.add_argument("--state", default=upstream.UPSTREAM, help="the recorded probe to compare with")
    a = ap.parse_args()
    a.work = os.path.abspath(a.work)  # the gates read OBT_DATA_DIR from the repository root
    old = json.load(open(a.state))
    new = upstream.probe()
    due, notices, changes = diff(old, new)
    forced = [int(y) for y in a.force_years.split(",") if y.strip()]
    for y in forced:
        if y not in YEARS:
            raise SystemExit(f"--force-years: {y} is not a year of this catalog")
    due = sorted(set(due) | set(forced))
    for n, what in changes.items():
        print(f"manifest {n}: {what}")
    for n in notices:
        print(f"NOTICE: {n}")
    # One key per notice, so each is reported (and acknowledged) on its own.
    output("notices", json.dumps([{"key": notice_key(n), "text": n} for n in notices]))
    print(f"due years: {due or 'none'}; overviews to redraw: {years_to_redraw(due) if due else 'none'}")
    if not due:
        output("changed", "false")
        return
    if a.probe_only:
        output("changed", "probe")
        return
    if a.dry_run:
        output("changed", "false")
        print("dry run: stopping before the rebuild")
        return
    # A failed rebuild or gate restores tools/stats.json, so a retry still
    # sees the partitions the rebuild would remove.
    with open(STATS) as f:
        stats_before = f.read()
    try:
        changed, removed, candidate = rebuild(due, new, a.work)
        # The gates check every rebuilt file in WORK/publish; only the files
        # of untouched years, which are not here, are exempt.
        run(PY, os.path.join(ROOT, "tests", "run_all.py"),
            env={**os.environ, "CI_LIGHT": "1", "OBT_DATA_DIR": os.path.join(a.work, "publish")})
    except BaseException:
        with open(STATS + ".tmp", "w") as f:
            f.write(stats_before)
        os.replace(STATS + ".tmp", STATS)
        raise
    # Promote the probe only now, so a failed rebuild or gate is retried.
    upstream.write(new, a.state)
    output("changed", "true")
    output("changed_dir", changed)
    output("removed_list", removed)


if __name__ == "__main__":
    main()
