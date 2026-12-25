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
   tools/upstream.json, the thumbnails and the catalog, and run the gates.
5. Hard-link every rebuilt data file into WORK/changed, the only data the
   workflow uploads (GitHub output `changed_dir`).

GitHub outputs: changed = false | probe | true, changed_dir, notice.
"""

import argparse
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
from common import BUCKET_HTTPS, YEARS, collection_id  # noqa: E402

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
    for key in ("top_level", "v1_folders"):
        added = sorted(set(new[key]) - set(old[key]))
        gone = sorted(set(old[key]) - set(new[key]))
        if added:
            notices.append(f"new folder(s) in the bucket: {', '.join(added)}. A new release? Review it by hand.")
        if gone:
            notices.append(f"folder(s) gone from the bucket: {', '.join(gone)}.")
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


def rebuild(due, state, work):
    """Rebuild the due years in WORK. Returns the changed-file directory."""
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
    ov = os.path.join(work, "ov13")
    for y in mosaic:
        run(PY, os.path.join(HERE, "read_overviews.py"), tiles, ov, "--years", str(y), "--concurrency", "96")
        run(PY, os.path.join(HERE, "make_overview.py"), "float", tiles, ov, str(y), build)
    for y in redraw:
        run(PY, os.path.join(HERE, "make_overview.py"), "visual", build, str(y), data)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run(PY, os.path.join(HERE, "update_stats.py"), build, data, "--years", years_arg,
        "--overview-years", ",".join(str(y) for y in redraw), "--updated", now)
    # The thumbnail keeps its previous image when the render fails.
    run(PY, os.path.join(HERE, "render_thumbnail.py"), data, "--years", ",".join(str(y) for y in redraw))
    upstream.write(state)
    run(PY, os.path.join(HERE, "make_catalog.py"), "--data-dir", data)
    # The hard-linked upload set: rebuilt partitions, redrawn COGs, and every
    # year's partition-item table (make_catalog rewrites them; unchanged ones
    # are byte-identical, so re-uploading them is harmless and small).
    changed = os.path.join(work, "changed")
    shutil.rmtree(changed, ignore_errors=True)
    for root, _, files in os.walk(data):
        for name in files:
            src = os.path.join(root, name)
            rel = os.path.relpath(src, data)
            coll = rel.split(os.sep)[0]
            year = int(coll.rsplit("-", 1)[1])
            wanted = (name == "items.parquet" and os.sep + "index" + os.sep not in os.sep + rel) or \
                (year in due and rel.startswith(os.path.join(coll, "index") + os.sep)) or \
                (year in redraw and name in ("overview.tif", "change.tif"))
            if wanted:
                dst = os.path.join(changed, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.link(src, dst)
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-years", default="")
    ap.add_argument("--work", default=os.path.join(ROOT, "work"))
    ap.add_argument("--state", default=upstream.UPSTREAM, help="the recorded probe to compare with")
    a = ap.parse_args()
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
    output("notice", " ".join(notices).replace("\n", " "))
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
    changed = rebuild(due, new, a.work)
    run(PY, os.path.join(ROOT, "tests", "run_all.py"), env={**os.environ, "CI_LIGHT": "1"})
    output("changed", "true")
    output("changed_dir", changed)


if __name__ == "__main__":
    main()
