"""Read one internal overview level of every tile, one .npy per manifest.

usage: read_overviews.py TILES.parquet OUT_DIR [--level 4] [--years 2016,2017]
                         [--concurrency 64] [--reverse]

Writes OUT_DIR/<manifest>.<fingerprint>.npy with shape (n_tiles, 3, w, w)
float32, rows in the order of tiles.parquet within that manifest, where the
fingerprint covers the level and the ordered tile paths and generations
(tiff_overview.overview_fingerprint). The array is complete once written
(atomic rename) and names its inputs, so no marker can point at the wrong
pixels. A rerun skips a manifest only when the array for the fingerprint of
the tiles it would read now exists, so a changed manifest or a different
--level is always read again; arrays for other fingerprints are deleted. Every request
names the listed generation, so a GeoTIFF replaced after the listing fails
the read instead of entering the cache under the old generation. Two range GETs per tile: the level's block
table (24 bytes at a fixed position, see tools/tiff_overview.py), then its
three blocks. A tile whose block table looks wrong is re-read with a full
header parse. Downloads are anonymous and free to the reader.
"""

import argparse
import asyncio
import re
import os
import struct
import sys

import aiohttp
import numpy as np
import pyarrow.parquet as pq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tiff_overview import LEVEL_WIDTHS, decode_block, overview_fingerprint, read_ifds  # noqa: E402

BASE = "https://storage.googleapis.com/open-buildings-temporal-data/"
# Byte offsets of each overview level's TileOffsets array in the v1 layout.
FIXED_OFFSETS_AT = {4: 61352, 5: 61376}


async def get(session, url, a, b, tries=6):
    for i in range(tries):
        try:
            async with session.get(url, headers={"Range": f"bytes={a}-{b}"}) as r:
                if r.status in (200, 206):
                    return await r.read()
                if r.status in (429, 500, 502, 503, 504):
                    raise aiohttp.ClientError(f"HTTP {r.status}")
                raise RuntimeError(f"{url}: HTTP {r.status}")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            if i == tries - 1:
                raise
            await asyncio.sleep(0.5 * 2 ** i)


async def read_tile(session, path, level, generation):
    # Pinned to the listed generation: a replaced object answers 404 and the
    # manifest is not marked done, so its cache never mixes generations.
    url = f"{BASE}{path}?generation={generation}"
    w = LEVEL_WIDTHS[level]
    at = FIXED_OFFSETS_AT[level]
    table = await get(session, url, at, at + 23)
    offs = struct.unpack_from("<3I", table, 0)
    cnts = struct.unpack_from("<3I", table, 12)
    try:
        if not all(0 < c < 4_000_000 for c in cnts):
            raise ValueError("implausible block sizes")
        lo, hi = min(offs), max(o + c for o, c in zip(offs, cnts))
        blob = await get(session, url, lo, hi - 1)
        return np.stack([decode_block(blob[o - lo:o - lo + c], w) for o, c in zip(offs, cnts)])
    except (ValueError, Exception) as e:  # fall back to a full header parse
        head = await get(session, url, 0, 65535)
        ifd = read_ifds(head)[level]
        if ifd["width"] != w:
            raise RuntimeError(f"{path}: level {level} is {ifd['width']} px, not {w}") from e
        offs = struct.unpack_from("<3I", head, ifd["offsets_at"])
        cnts = struct.unpack_from("<3I", head, ifd["counts_at"])
        out = []
        for o, c in zip(offs, cnts):
            out.append(decode_block(await get(session, url, o, o + c - 1), w))
        return np.stack(out)


def prune(out, manifest, keep):
    """Delete this manifest's cached arrays of other inputs, and its old-format pair.

    Lists the literal directory and matches exact names only: <manifest>.<64 hex>.npy,
    and the earlier <manifest>.npy and <manifest>.done. Nothing else is touched.
    """
    pattern = re.compile(rf"^{re.escape(manifest)}\.[0-9a-f]{{64}}\.npy$")
    legacy = {f"{manifest}.npy", f"{manifest}.done"}
    for name in os.listdir(out):
        path = os.path.join(out, name)
        if path != keep and (pattern.match(name) or name in legacy):
            os.remove(path)


def array_path(out, manifest, fp):
    """Where the array for these exact inputs lives (shared with make_overview.py)."""
    return os.path.join(out, f"{manifest}.{fp}.npy")


async def run_manifest(session, sem, paths, generations, level):
    async def one(p, g):
        async with sem:
            return await read_tile(session, p, level, g)
    return await asyncio.gather(*(one(p, g) for p, g in zip(paths, generations)))


async def main_async(args, session=None):
    t = pq.read_table(args.tiles, columns=["path", "manifest", "year", "generation"]).to_pandas()
    if args.years:
        t = t[t.year.isin([int(y) for y in args.years.split(",")])]
    if args.manifests:
        t = t[t.manifest.isin(args.manifests.split(","))]
    os.makedirs(args.out, exist_ok=True)
    sem = asyncio.Semaphore(args.concurrency)
    groups = list(t.groupby("manifest", sort=True))
    if args.reverse:  # a second worker can start from the other end
        groups.reverse()
    if session is None:
        timeout = aiohttp.ClientTimeout(total=120)
        conn = aiohttp.TCPConnector(limit=args.concurrency, ttl_dns_cache=300)
        async with aiohttp.ClientSession(timeout=timeout, connector=conn) as session:
            await run_groups(args, session, sem, groups)
    else:  # a test's stand-in
        await run_groups(args, session, sem, groups)


async def run_groups(args, session, sem, groups):
    for i, (man, g) in enumerate(groups):
        fp = overview_fingerprint(g.path, g.generation, args.level)
        dest = array_path(args.out, man, fp)
        if os.path.exists(dest):
            prune(args.out, man, dest)  # also finishes a cleanup an interruption cut short
            continue
        arrs = await run_manifest(session, sem, list(g.path), list(g.generation), args.level)
        if not os.path.exists(dest):  # else the other worker finished it meanwhile
            tmp = os.path.join(args.out, f"{man}.{os.getpid()}.tmp.npy")
            np.save(tmp, np.stack(arrs))
            os.replace(tmp, dest)
            print(f"[{i + 1}/{len(groups)}] {man} {len(arrs)} tiles", flush=True)
        prune(args.out, man, dest)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tiles")
    ap.add_argument("out")
    ap.add_argument("--level", type=int, default=4)
    ap.add_argument("--years", default="")
    ap.add_argument("--manifests", default="")
    ap.add_argument("--concurrency", type=int, default=64)
    ap.add_argument("--reverse", action="store_true", help="work from the last manifest backwards")
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
