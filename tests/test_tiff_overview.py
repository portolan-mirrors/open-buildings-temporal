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
print("OK: block decode and IFD parse")
