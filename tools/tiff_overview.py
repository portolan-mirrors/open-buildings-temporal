"""Read one small internal overview level from an Open Buildings Temporal tile.

Every v1 tile is a 25000 x 25000 3-band float32 GeoTIFF, DEFLATE with the
floating-point predictor, 512 x 512 blocks, planar (band-interleaved), with
14 internal overviews written smallest first. The IFD layout is identical in
every tile, so the byte offsets of a level's block table sit at fixed
positions. Reading a level costs two small range requests: the block table,
then the blocks. Check the layout on a random sample before trusting it on a
new release:

    python3 tools/tiff_overview.py check TILES.parquet [N]

It fetches the first 64 KiB of N random tiles (default 300) and fails unless
every level's width and block-table offsets match LEVEL_WIDTHS and
tools/read_overviews.py's FIXED_OFFSETS_AT.

`overview_fingerprint` names the inputs of one manifest's overview array, so a
cached array is reused only for exactly the tiles it was read from.
"""

import hashlib
import struct
import zlib

import numpy as np

# Overview widths in IFD order (IFD 0 is full resolution, 25000 px).
LEVEL_WIDTHS = (25000, 2, 4, 7, 13, 25, 49, 98, 196, 391, 782, 1563, 3125, 6250, 12500)
BLOCK = 512


def read_ifds(head: bytes):
    """Parse every IFD in a little-endian classic TIFF header.

    Returns a list of dicts: width, the file offsets of the TileOffsets and
    TileByteCounts arrays, their length, and the compression, predictor and
    planar configuration tags.
    """
    if head[:4] != b"II*\x00":
        raise ValueError("not a little-endian classic TIFF")
    off = struct.unpack_from("<I", head, 4)[0]
    out = []
    while off:
        n = struct.unpack_from("<H", head, off)[0]
        tags = {}
        for i in range(n):
            tag, typ, cnt, val = struct.unpack_from("<HHII", head, off + 2 + i * 12)
            tags[tag] = (typ, cnt, val)
        out.append({
            "width": tags[256][2],
            "offsets_at": tags[324][2] if tags[324][1] > 1 else None,
            "counts_at": tags[325][2] if tags[325][1] > 1 else None,
            "n_blocks": tags[324][1],
            "compression": tags[259][2],
            "predictor": tags.get(317, (0, 0, 1))[2],
            "planar": tags.get(284, (0, 0, 1))[2],
            "tile_width": tags[322][2],
        })
        off = struct.unpack_from("<I", head, off + 2 + n * 12)[0]
    return out


def decode_block(raw: bytes, width: int) -> np.ndarray:
    """Decode the top-left width x width pixels of one 512 x 512 float32 block.

    DEFLATE output is row-major, so only the first `width` rows are inflated.
    The floating-point predictor (TIFF predictor 3) stores each row as
    byte-wise differences over its four byte planes, most significant first.
    """
    row_bytes = BLOCK * 4
    need = width * row_bytes
    buf = zlib.decompressobj().decompress(raw, need)
    if len(buf) < need:
        raise ValueError(f"block inflated to {len(buf)} bytes, wanted {need}")
    rows = np.frombuffer(buf, dtype=np.uint8).reshape(width, row_bytes)
    rows = np.cumsum(rows, axis=1, dtype=np.uint8)  # undo horizontal differencing
    planes = rows.reshape(width, 4, BLOCK)  # plane 0 = most significant byte
    be = np.ascontiguousarray(planes.transpose(0, 2, 1))  # (row, col, byte) big-endian
    vals = be.view(">f4").reshape(width, BLOCK)
    return vals[:, :width].astype(np.float32)


def overview_fingerprint(paths, generations, level):
    """sha256 over the level and the ordered (path, generation) pairs."""
    h = hashlib.sha256(f"level={level}\n".encode())
    for p, g in zip(paths, generations):
        h.update(f"{p} {g}\n".encode())
    return h.hexdigest()


def check_layout(tiles, n=300):
    import random
    import urllib.request

    import pyarrow.parquet as pq

    from read_overviews import BASE, FIXED_OFFSETS_AT

    paths = pq.read_table(tiles, columns=["path"]).column("path").to_pylist()
    bad = 0
    for path in random.Random(0).sample(paths, min(n, len(paths))):
        req = urllib.request.Request(BASE + path, headers={"Range": "bytes=0-65535"})
        with urllib.request.urlopen(req, timeout=60) as r:
            ifds = read_ifds(r.read())
        widths = tuple(ifd["width"] for ifd in ifds)
        offsets = {lv: ifds[lv]["offsets_at"] for lv in FIXED_OFFSETS_AT}
        if widths != tuple(LEVEL_WIDTHS) or offsets != FIXED_OFFSETS_AT:
            bad += 1
            print(f"layout differs: {path}: widths {widths}, offsets {offsets}")
    if bad:
        raise SystemExit(f"{bad} of the sampled tiles differ from the fixed layout")
    print(f"OK: {min(n, len(paths))} sampled tiles share the fixed layout")


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3 or sys.argv[1] != "check":
        raise SystemExit("usage: tiff_overview.py check TILES.parquet [N]")
    check_layout(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 300)
