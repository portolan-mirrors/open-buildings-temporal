#!/usr/bin/env python3
"""Every relative link and asset href resolves to a file that exists.

This catches the most common hand-edit mistake: adding a child link before the
directory it points at exists. Dependency-free and offline, so it runs in
milliseconds on a clean checkout.

Every local href must name a file the publisher uploads inside the published
tree. A data file (by suffix) that is not in git is looked up at the same
relative path under data_dir (or OBT_DATA_DIR, which the sync points at its
rebuilt files). CI clones the metadata and not the bytes, so CI_LIGHT=1
exempts a data href whose staged copy is absent, after the containment check
and nothing else; a staged copy that is present is still checked. Every
structural link still resolves. Leave CI_LIGHT unset locally, where the bytes
are on disk, and the gate checks every href.

Run: python3 tests/test_links.py
"""
from __future__ import annotations

import json
import os
import posixpath
from urllib.parse import urlsplit
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import is_publishable, load_config  # noqa: E402
from upload_data import is_data_publishable  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
# Data files are staged here, at the same relative paths they publish to.
_data = os.environ.get("OBT_DATA_DIR") or config.get("data_dir")
# Not resolved: a symlinked staging root must stay visible to the check.
DATA = Path(os.path.abspath(ROOT / _data)) if _data else None

errors: list[str] = []
skipped = 0

CI_LIGHT = os.environ.get("CI_LIGHT") == "1"


def is_remote(href: str) -> bool:
    """True for an absolute URL or a fragment-only reference, judged on the parsed href."""
    parts = urlsplit(href)
    return bool(parts.scheme or parts.netloc) or href.startswith("#")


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

    The href is joined lexically to the document's key in the published
    namespace, so it may not climb above the root even to re-enter a
    directory of the same name. The target must then be a regular file the
    publisher uploads (no dotfiles, no symlinks). A data file that is not in
    git may instead be staged at the same relative path under data_dir, as a
    regular file the data uploader accepts. Under CI_LIGHT a staged path that
    does not exist at all is skipped; anything else there is an error.
    """
    url_path = href_path(href)
    last = url_path.rsplit("/", 1)[-1]
    if not url_path or url_path.endswith("/") or last in (".", ".."):
        return "names a directory, not a file"
    doc_key = path.relative_to(BASE).as_posix()
    key = posixpath.normpath(posixpath.join(posixpath.dirname(doc_key), url_path))
    if key == ".." or key.startswith("../") or posixpath.isabs(key):
        return "points outside the published tree"
    rel = Path(key)
    if key in (".", "") or not rel.parts:
        return "names a directory, not a file"
    if not is_publishable(rel):
        return "points at a file the publisher skips"
    why = walk(BASE, rel)
    if why is None:
        return None
    if why != "absent" or not staged_ok or not is_data_publishable(rel):
        return "is not a file in the tree" if why == "absent" else why
    if DATA is None:
        return "skip" if CI_LIGHT else "is not in the tree, and no data_dir is configured"
    why = walk(DATA, rel, root_too=True)
    if why is None:
        return None
    if why != "absent":
        return f"is staged wrongly: {why}"
    if CI_LIGHT:
        return "skip"  # contained and uploadable; the bytes are not here
    return "is neither in the tree nor staged in data_dir"


def href_path(href: str) -> str:
    """The path of a relative href, without query or fragment."""
    return urlsplit(href).path


def walk(root: Path, rel: Path, root_too: bool = False) -> str | None:
    """None when root/rel is a regular file reached without symlinks.

    "absent" when some component does not exist; otherwise what is wrong (a
    symlink, or a file where a directory must be, or a directory at the end).
    """
    p = root
    steps = [p] if root_too else []
    for part in rel.parts:
        p = p / part
        steps.append(p)
    for i, step in enumerate(steps):
        last = i == len(steps) - 1
        if step.is_symlink():
            return f"{step} is a symlink, which the publishers refuse"
        if not step.exists():
            return "absent"
        if not last and not step.is_dir():
            return f"{step} is not a directory"
        if last and not step.is_file():
            return f"{step} is not a regular file"
    return None


def selftest() -> None:
    """resolve() on a fixture tree: each rule the docstring states."""
    import tempfile
    global BASE, DATA, CI_LIGHT
    saved = BASE, DATA, CI_LIGHT
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        BASE, DATA = t / "catalog", t / "staging"
        for f in ("catalog/c/collection.json", "catalog/README.md", "catalog/.hidden/x.json",
                  "staging/c/items.parquet", "staging/c/archive.zip", "outside/x.tif"):
            (t / f).parent.mkdir(parents=True, exist_ok=True)
            (t / f).write_text("x")
        (t / "staging/c/link.tif").symlink_to(t / "outside/x.tif")
        (t / "staging/c/dir.tif").mkdir()
        (t / "outside/styles").mkdir()
        (t / "outside/styles/s.json").write_text("{}")
        (t / "catalog/c/styles").symlink_to(t / "outside/styles")
        (t / "staging/flat").write_text("a file where a directory must be")
        doc = BASE / "c/collection.json"
        cases = [
            (False, "../README.md", None),
            (False, "../../catalog/README.md", "outside"),
            (False, "../.hidden/x.json", "skips"),
            (True, "./items.parquet", None),
            (True, "./archive.zip", "not a file in the tree"),
            (True, "./link.tif", "symlink"),
            (True, "./dir.tif", "not a regular file"),
            (True, "./missing.tif", "neither"),
            (False, "./missing.tif", "not a file in the tree"),
            (False, "./styles/s.json", "symlink"),
            (False, "../README.md/", "directory"),
            (True, "./items.parquet/", "directory"),
            (True, "./items.parquet#frag", None),
            (True, "../flat/items.parquet", "not a directory"),
            (False, "..", "directory"),
            (False, ".", "directory"),
            (False, "../README.md/.", "directory"),
            (False, "./missing.json?source=https://example.org", "not a file in the tree"),
        ]
        for light in (False, True):
            CI_LIGHT = light
            for staged_ok, href, want in cases:
                if light and href == "./missing.tif" and staged_ok:
                    want = "skip"
                got = resolve(doc, href, staged_ok)
                if (got is None) != (want is None) or (want and want not in (got or "")):
                    errors.append(f"selftest (CI_LIGHT={light}): {href} gave {got!r}, wanted {want!r}")
    BASE, DATA, CI_LIGHT = saved
    for href, want in (("https://example.org/x.json", True), ("#frag", True), ("mailto:a@b.org", True),
                       ("./missing.json?source=https://example.org", False), ("./a.json#b", False),
                       ("#", True), ("?source=https://example.org#frag", False)):
        if is_remote(href) != want:
            errors.append(f"selftest: is_remote({href!r}) is not {want}")


selftest()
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
        # so it may be staged like data. No other link may: structural links
        # must resolve inside the tree.
        why = resolve(path, href, staged_ok=link.get("rel") == "pmtiles"
                      and href_path(href).lower().endswith(".pmtiles"))
        if why == "skip":
            skipped += 1
            continue
        checked += 1
        if why:
            errors.append(f"{rel_path}: rel:{link.get('rel')} -> {href} {why}")

    for key, asset in (doc.get("assets") or {}).items():
        href = asset.get("href", "")
        if not href or is_remote(href):
            continue
        why = resolve(path, href, staged_ok=True)
        if why == "skip":
            skipped += 1
            continue
        checked += 1
        if why:
            errors.append(f"{rel_path}: asset {key} -> {href} {why}")

if skipped:
    print(
        f"note   {skipped} data href(s) not checked: CI_LIGHT is set and the "
        "bytes are not\n       staged here. Run without CI_LIGHT where they are."
    )

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)

print(f"OK: {checked} relative href(s) across {len(documents)} object(s)")
