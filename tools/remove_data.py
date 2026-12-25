#!/usr/bin/env python3
"""Delete the partitions a sync rebuild no longer has, and their generated metadata.

usage: remove_data.py LIST [--confirm]

LIST holds one key per line, relative to write_prefix, as tools/sync.py
writes it to WORK/removed.txt. Only two kinds of key are accepted, so nothing
else can be deleted by mistake: an index partition
(`<collection>/index/s2_cell=<token>/items.parquet`) and a generated file of
a face subtree (`<collection>/face-<n>/...`: its catalog, README, AGENTS or a
partition item). Dry run by default. Run it after publish.py, when no
published document points at these files any more.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from publish import aws_session, load_config, s3_client, split_s3_uri  # noqa: E402

KEY = re.compile(
    r"^open-buildings-temporal-20\d\d/("
    r"index/s2_cell=[0-9a-f]{1,16}/items\.parquet"
    r"|face-\d/(catalog\.json|README\.md|AGENTS\.md|s2-[0-9a-f]{1,16}/s2-[0-9a-f]{1,16}\.json)"
    r")$")


def read_list(path: Path) -> list[str]:
    keys = [ln.strip() for ln in path.read_text().splitlines() if ln.strip()]
    bad = [k for k in keys if not KEY.match(k)]
    if bad:
        sys.exit("refusing keys that are not partitions or face metadata: " + ", ".join(bad))
    return keys


def main(argv: list[str] | None = None, client=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("list", type=Path)
    ap.add_argument("--confirm", action="store_true", help="actually delete")
    a = ap.parse_args(argv)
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
    client = client or s3_client(aws_session(config), config)
    for k in full:
        client.delete_object(Bucket=bucket, Key=k)
    print(f"deleted {len(full)} object(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
