#!/usr/bin/env python3
"""Delete index partitions that a sync rebuild no longer has.

usage: remove_data.py LIST [--confirm]

LIST holds one data key per line, relative to write_prefix, as tools/sync.py
writes it to WORK/removed.txt. Only keys of the form
`open-buildings-temporal-<year>/index/s2_cell=<token>/items.parquet` are
accepted, so nothing else can be deleted by mistake. Dry run by default. Run it
after publish.py, when no published document points at these files any more.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from publish import aws_session, load_config, s3_client, split_s3_uri  # noqa: E402

KEY = re.compile(r"^open-buildings-temporal-20\d\d/index/s2_cell=[0-9a-f]{1,16}/items\.parquet$")


def read_list(path: Path) -> list[str]:
    keys = [ln.strip() for ln in path.read_text().splitlines() if ln.strip()]
    bad = [k for k in keys if not KEY.match(k)]
    if bad:
        sys.exit("refusing keys that are not index partitions: " + ", ".join(bad))
    return keys


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("list", type=Path)
    ap.add_argument("--confirm", action="store_true", help="actually delete")
    a = ap.parse_args()
    keys = read_list(a.list)
    if not keys:
        print("nothing to remove")
        return 0
    config = load_config()
    bucket, prefix = split_s3_uri(config["write_prefix"])
    full = [f"{prefix}/{k}" if prefix else k for k in keys]
    for k in full:
        print(("delete  " if a.confirm else "would delete  ") + f"s3://{bucket}/{k}")
    if not a.confirm:
        print("dry run. re-run with --confirm to delete.")
        return 0
    client = s3_client(aws_session(config), config)
    for k in full:
        client.delete_object(Bucket=bucket, Key=k)
    print(f"deleted {len(full)} object(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
