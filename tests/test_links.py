#!/usr/bin/env python3
"""Every relative link and asset href resolves to a file that exists.

This catches the most common hand-edit mistake: adding a child link before the
directory it points at exists. Dependency-free and offline, so it runs in
milliseconds on a clean checkout.

CI clones the metadata and not the bytes, because .gitignore keeps data out of
git. Locally, a data href that is not under catalog/ is looked up at the same
relative path under data_dir, where the build stages it. Set CI_LIGHT=1 in CI. It exempts asset hrefs with a data suffix, and
nothing else. Every structural link still resolves. Leave CI_LIGHT unset
locally, where the bytes are on disk, and the gate checks every href.

Run: python3 tests/test_links.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import is_publishable, load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
# Data files are staged here, at the same relative paths they publish to.
DATA = (ROOT / config["data_dir"]).resolve() if config.get("data_dir") else None

errors: list[str] = []
skipped = 0

CI_LIGHT = os.environ.get("CI_LIGHT") == "1"
# The exemption reads the suffix and nothing else. A directory rule or a path
# prefix rule widens on its own as the catalog grows. This tuple does not.
DATA_SUFFIXES = (
    ".parquet", ".pmtiles", ".tif", ".tiff", ".copc.laz", ".laz", ".gpkg",
    ".zarr", ".geojsonl", ".shp", ".zip",
)


def is_remote(href: str) -> bool:
    return "://" in href or href.startswith(("#", "mailto:"))


def is_unpublished_data(href: str) -> bool:
    """True when href points at a file kept out of git on purpose."""
    return CI_LIGHT and href.lower().endswith(DATA_SUFFIXES)


def stac_documents() -> list[Path]:
    """Every STAC object under the published directory."""
    out = []
    for path in sorted(BASE.rglob("*.json")):
        if any(part.startswith(".") for part in path.relative_to(BASE).parts):
            continue
        if path.name.endswith(".style.json") or "styles" in path.parts:
            continue
        try:
            doc = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f"{path.relative_to(ROOT)}: invalid JSON ({exc})")
            continue
        if isinstance(doc, dict) and doc.get("type") in {
            "Catalog", "Collection", "Feature"
        }:
            out.append(path)
    return out


def resolve(path: Path, href: str, staged_ok: bool) -> str | None:
    """None when href names a published file; otherwise the reason it does not.

    The target must sit inside the published tree and be a file the publisher
    uploads (no dotfiles). A data file that is not in git may instead be
    staged at the same relative path under data_dir.
    """
    base = BASE.resolve()
    target = (path.parent / href).resolve()
    if target != base and base not in target.parents:
        return "points outside the published tree"
    rel = target.relative_to(base)
    if not is_publishable(rel):
        return "points at a file the publisher skips"
    if target.is_file():
        return None
    if staged_ok and DATA is not None and href.lower().endswith(DATA_SUFFIXES):
        if (DATA / rel).is_file():
            return None
        return "is neither in the tree nor staged in data_dir"
    return "is not a file in the tree"


documents = stac_documents()
checked = 0

for path in documents:
    doc = json.loads(path.read_text())
    rel_path = path.relative_to(ROOT)

    for link in doc.get("links", []):
        href = link.get("href", "")
        if not href or is_remote(href):
            continue
        # A rel:pmtiles link points at the same archive as the PMTiles asset,
        # which lives in object storage, so it takes the same exemption. No
        # other link does: structural links must resolve.
        if (link.get("rel") == "pmtiles" and CI_LIGHT
                and href.lower().endswith(".pmtiles")):
            skipped += 1
            continue
        checked += 1
        why = resolve(path, href, staged_ok=link.get("rel") == "pmtiles")
        if why:
            errors.append(f"{rel_path}: rel:{link.get('rel')} -> {href} {why}")

    for key, asset in (doc.get("assets") or {}).items():
        href = asset.get("href", "")
        if not href or is_remote(href):
            continue
        if is_unpublished_data(href):
            skipped += 1
            continue
        checked += 1
        why = resolve(path, href, staged_ok=True)
        if why:
            errors.append(f"{rel_path}: asset {key} -> {href} {why}")

if skipped:
    print(
        f"note   {skipped} data href(s) not checked: CI_LIGHT is set and the "
        "bytes live in\n       object storage, not git. Run without CI_LIGHT "
        "locally to check them."
    )

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)

print(f"OK: {checked} relative href(s) across {len(documents)} object(s)")
