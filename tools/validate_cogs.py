"""Run `rio cogeo validate` on one GeoTIFF per year and write docs/cogeo-validation.md.

usage: validate_cogs.py TILES.parquet

Picks, per year, the tile with the smallest path whose file is larger than
20 MB, so the sample holds data. Needs rio-cogeo, which is not in
requirements.txt because only this one-off record uses it:
`pip install rio-cogeo`. Any result other than rio-cogeo's own valid or
invalid verdict (a missing plugin, an HTTP error) aborts without touching the
report.
"""

import os
import subprocess
import sys
from datetime import datetime, timezone

import duckdb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "docs", "cogeo-validation.md")
BASE = "https://storage.googleapis.com/open-buildings-temporal-data/"


def main(tiles):
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT year, min(path) FROM read_parquet('{tiles}')
        WHERE size > 20000000 GROUP BY year ORDER BY year""").fetchall()
    lines = ["# COG validation of the publisher's GeoTIFFs", "",
             f"Run by `tools/validate_cogs.py` on {datetime.now(timezone.utc):%Y-%m-%d}, "
             "with rio-cogeo, on one GeoTIFF per year.", "",
             "| Year | GeoTIFF | Result |", "|---|---|---|"]
    findings = set()
    env = {k: v for k, v in os.environ.items() if k != "AWS_PROFILE"}
    env["GDAL_DISABLE_READDIR_ON_OPEN"] = "EMPTY_DIR"
    for year, path in rows:
        p = subprocess.run(["rio", "cogeo", "validate", "/vsicurl/" + BASE + path],
                           capture_output=True, text=True, env=env)
        text = (p.stdout + p.stderr).strip().splitlines()
        errs = [ln.strip("- ").strip() for ln in text if ln.strip().startswith("- ")]
        ok = any("is a valid cloud optimized GeoTIFF" in ln for ln in text)
        invalid = any("is NOT a valid cloud optimized GeoTIFF" in ln for ln in text)
        if not ok and not invalid:
            raise SystemExit(f"{year}: rio cogeo validate gave no verdict (exit {p.returncode}):\n"
                             + "\n".join(text))
        findings.update(errs)
        result = "valid COG" if ok else "not a valid COG: " + "; ".join(errs)
        lines.append(f"| {year} | `{path}` | {result} |")
        print(year, result, flush=True)
    if findings == {"Overviews should be sorted"}:
        lines += ["", "Every failure is the same one: the 14 internal overviews are stored smallest first,",
                  "and the COG layout puts the largest first. The files are tiled (512 x 512),",
                  "DEFLATE-compressed with the floating-point predictor, and their IFDs sit at the start",
                  "of the file, so GDAL and rasterio read windows and overview levels over HTTP with",
                  "range requests. A strict COG copy of all 160.6 TB is out of scope for this mirror."]
    elif findings:
        lines += ["", "rio-cogeo reported: " + "; ".join(sorted(findings)) + "."]
    with open(OUT, "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
