#!/usr/bin/env python3
"""tools/tiff_overview.py decodes a DEFLATE + floating-point-predictor block
and parses a classic TIFF header, checked on a block encoded here.

Run: python3 tests/test_tiff_overview.py
"""
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from tiff_overview import BLOCK, decode_block, read_ifds  # noqa: E402


def encode_block(values):
    """TIFF predictor 3 on a BLOCK x BLOCK float32 array, then DEFLATE."""
    be = values.astype(">f4").view(np.uint8).reshape(BLOCK, BLOCK, 4)
    planes = be.transpose(0, 2, 1).reshape(BLOCK, 4 * BLOCK)  # byte planes, most significant first
    diff = np.diff(planes, axis=1, prepend=0).astype(np.uint8)
    return zlib.compress(diff.tobytes())


rng = np.random.default_rng(7)
block = np.full((BLOCK, BLOCK), -99.0, dtype=np.float32)
block[:13, :13] = rng.random((13, 13), dtype=np.float32) * 100
got = decode_block(encode_block(block), 13)
assert got.shape == (13, 13) and np.array_equal(got, block[:13, :13]), "decode mismatch"

# A two-IFD header: full resolution, then one overview.
def ifd(width, offsets_at, counts_at):
    tags = [(256, 4, 1, width), (259, 3, 1, 8), (284, 3, 1, 2), (317, 3, 1, 3), (322, 3, 1, 512),
            (324, 4, 3, offsets_at), (325, 4, 3, counts_at)]
    return tags

head = bytearray(4096)
head[:8] = b"II*\x00" + struct.pack("<I", 8)
for k, (at, width, nxt) in enumerate(((8, 25000, 200), (200, 13, 0))):
    tags = ifd(width, 1000 + k * 100, 1050 + k * 100)
    struct.pack_into("<H", head, at, len(tags))
    for i, (tag, typ, cnt, val) in enumerate(tags):
        struct.pack_into("<HHII", head, at + 2 + i * 12, tag, typ, cnt, val)
    struct.pack_into("<I", head, at + 2 + len(tags) * 12, nxt)
ifds = read_ifds(bytes(head))
assert [i["width"] for i in ifds] == [25000, 13], ifds
assert ifds[1]["offsets_at"] == 1100 and ifds[1]["predictor"] == 3 and ifds[1]["planar"] == 2

# check_layout: a matching sample passes; a changed width or offset fails.
import io  # noqa: E402
import tempfile  # noqa: E402
import urllib.request  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

import tiff_overview  # noqa: E402
from read_overviews import FIXED_OFFSETS_AT  # noqa: E402


def fake_ifds(widths, offsets):
    return [{"width": w, "offsets_at": offsets.get(i, 0)} for i, w in enumerate(widths)]


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


with tempfile.TemporaryDirectory() as tmp:
    tiles = f"{tmp}/t.parquet"
    pq.write_table(pa.table({"path": ["v1/geotiffs/a/tile_1.tif", "v1/geotiffs/b/tile_2.tif"]}), tiles)
    real_open, real_ifds = urllib.request.urlopen, tiff_overview.read_ifds
    urllib.request.urlopen = lambda req, timeout=None: Resp(b"")
    try:
        cases = [
            (tuple(tiff_overview.LEVEL_WIDTHS), dict(FIXED_OFFSETS_AT), True),
            ((25000, 2, 4, 7, 14) + tuple(tiff_overview.LEVEL_WIDTHS[5:]), dict(FIXED_OFFSETS_AT), False),
            (tuple(tiff_overview.LEVEL_WIDTHS), {**FIXED_OFFSETS_AT, 4: 61360}, False),
        ]
        for widths, offsets, ok in cases:
            tiff_overview.read_ifds = lambda head, w=widths, o=offsets: fake_ifds(w, o)
            try:
                with redirect_stdout(io.StringIO()):
                    tiff_overview.check_layout(tiles, 2)
                passed = True
            except SystemExit:
                passed = False
            assert passed == ok, (widths[:5], offsets, passed)
    finally:
        urllib.request.urlopen, tiff_overview.read_ifds = real_open, real_ifds

print("OK: block decode, IFD parse and layout check")
