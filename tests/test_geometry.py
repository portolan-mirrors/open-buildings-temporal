#!/usr/bin/env python3
"""Every item and collection footprint is consistent with its bbox and extent.

For each item under catalog/: the geometry lies inside the bbox, and every
polygon follows the GeoJSON right-hand rule (counter-clockwise exteriors,
clockwise holes). Each collection's spatial extent contains its items' bboxes.
Offline, no dependencies.

Run: python3 tests/test_geometry.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "catalog"
EPS = 1e-9
errors = []


def area2(ring):
    """Twice the signed area: positive when counter-clockwise."""
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:]))


def polygons(geom):
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    if geom["type"] == "MultiPolygon":
        return geom["coordinates"]
    return []


def points(geom):
    for poly in polygons(geom):
        for ring in poly:
            yield from ring


def inside(inner, outer):
    return (inner[0] >= outer[0] - EPS and inner[1] >= outer[1] - EPS
            and inner[2] <= outer[2] + EPS and inner[3] <= outer[3] + EPS)


items = 0
extents = {}
for path in sorted(BASE.rglob("*.json")):
    if "styles" in path.parts:
        continue
    doc = json.loads(path.read_text())
    where = path.relative_to(ROOT)
    if doc.get("type") == "Collection":
        extents[doc["id"]] = (where, doc["extent"]["spatial"]["bbox"][0])
        continue
    if doc.get("type") != "Feature":
        continue
    items += 1
    geom, bbox = doc["geometry"], doc["bbox"]
    xs, ys = zip(*points(geom))
    if not inside((min(xs), min(ys), max(xs), max(ys)), bbox):
        errors.append(f"{where}: geometry reaches beyond its bbox {bbox}")
    for poly in polygons(geom):
        if area2(poly[0]) <= 0:
            errors.append(f"{where}: an exterior ring is not counter-clockwise")
            break
        if any(area2(hole) >= 0 for hole in poly[1:]):
            errors.append(f"{where}: a hole is not clockwise")
            break
    coll = doc.get("collection")
    if coll:
        extents.setdefault(f"items:{coll}", []).append(bbox)

for key, boxes in list(extents.items()):
    if not key.startswith("items:"):
        continue
    where, extent = extents.get(key[6:], (None, None))
    if extent is None:
        errors.append(f"items name collection {key[6:]}, which is not in the tree")
        continue
    for b in boxes:
        if not inside(b, extent):
            errors.append(f"{where}: extent {extent} does not contain item bbox {b}")
            break

if errors:
    print("\n".join(f"error  {e}" for e in errors[:50]))
    raise SystemExit(1)
print(f"OK: {items} item footprint(s) inside their bbox, right-hand rule, inside the extent")
