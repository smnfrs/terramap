"""
Lazy fetch of pre-baked terrain assets from GitHub Releases.

Pre-baked terrain ships as zips attached to a `terrain-vN` Release on the
GitHub repository. The first ``Map(region=...)`` call resolves the region
and quality through ``terrain_manifest.json`` (packaged with the wheel),
downloads the zip on cache miss, verifies its sha256, and extracts to
``~/.terramap/cache/terrain/<region>-<quality>/``. Subsequent runs use the
cache and never touch the network.

No ``requests`` dependency — uses stdlib ``urllib``.

Cache root override: ``TERRAMAP_CACHE_DIR=...``.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional


_MANIFEST_PATH = Path(__file__).parent / "data" / "terrain_manifest.json"


def _cache_root() -> Path:
    env = os.environ.get("TERRAMAP_CACHE_DIR")
    return Path(env).expanduser() if env else Path.home() / ".terramap" / "cache"


# Public for introspection. Recomputed on access so test/env overrides
# applied after import still take effect.
CACHE_DIR = _cache_root()


class NetworkRequiredError(RuntimeError):
    """Raised when terrain isn't cached and the network is unavailable."""


class CachePaths:
    """Resolved paths for a (region, quality) pair."""
    __slots__ = ("region", "quality", "dir", "heightmap", "texture", "height_scale")

    def __init__(self, region: str, quality: str, directory: Optional[Path],
                 heightmap: Optional[Path], texture: Optional[Path],
                 height_scale: float):
        self.region = region
        self.quality = quality
        self.dir = directory
        self.heightmap = heightmap
        self.texture = texture
        self.height_scale = height_scale

    def __repr__(self) -> str:
        return (
            f"CachePaths(region={self.region!r}, quality={self.quality!r}, "
            f"dir={self.dir})"
        )


def _load_manifest() -> dict:
    if not _MANIFEST_PATH.exists():
        return {"schema_version": 1, "entries": {}}
    with open(_MANIFEST_PATH) as f:
        return json.load(f)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify(directory: Path, expected: dict) -> bool:
    """All ``expected[filename] = sha256`` entries must exist and match. ``None`` sha skips verification."""
    for name, want in expected.items():
        p = directory / name
        if not p.exists():
            return False
        if want and _sha256(p) != want:
            return False
    return True


def _download(url: str, dest: Path, label: str = "") -> None:
    """Stream-download with a one-line stderr progress indicator. Raises urllib errors on failure."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    label = label or url.rsplit("/", 1)[-1]
    print(f"  Fetching {label} ...", file=sys.stderr, flush=True)
    with urllib.request.urlopen(url, timeout=60) as resp:
        total = int(resp.headers.get("content-length", 0))
        downloaded = 0
        last_pct = -1
        with open(dest, "wb") as f:
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                downloaded += len(chunk)
                if total:
                    pct = downloaded * 100 // total
                    if pct != last_pct and pct % 5 == 0:
                        sys.stderr.write(f"\r    {pct:3d}%")
                        sys.stderr.flush()
                        last_pct = pct
        if total:
            sys.stderr.write("\r        \r")
            sys.stderr.flush()


def _extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Flat-extract zip into ``dest_dir``, ignoring any leading directory entries."""
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            if member.is_dir():
                continue
            name = Path(member.filename).name
            if not name:
                continue
            with zf.open(member) as src, open(dest_dir / name, "wb") as dst:
                shutil.copyfileobj(src, dst)


def fetch_terrain(region: str, quality: str = "high") -> CachePaths:
    """
    Resolve terrain assets for ``(region, quality)``, fetching on cache miss.

    Parameters
    ----------
    region : str
        Region key (e.g. ``"europe"``). Must have a matching entry in the
        packaged ``terrain_manifest.json`` for ``quality != "procedural"``.
    quality : str
        ``"high"``, ``"low"``, or ``"procedural"`` (no fetch).

    Returns
    -------
    CachePaths
        Resolved paths. For ``quality="procedural"`` the heightmap/texture
        fields are ``None`` — the JS runtime falls back to a procedural mesh.

    Raises
    ------
    NetworkRequiredError
        If the assets are not cached and the network fetch failed.
    """
    if quality == "procedural":
        return CachePaths(region, "procedural", None, None, None, 1.0)

    manifest = _load_manifest()
    key = f"{region}-{quality}"
    entry = manifest.get("entries", {}).get(key)

    cache_dir = _cache_root() / "terrain" / key

    expected = {
        "heightmap.png": (entry or {}).get("heightmap_sha256"),
        "texture.png":   (entry or {}).get("texture_sha256"),
    }
    height_scale = (entry or {}).get("height_scale", 1.0)

    if cache_dir.exists() and _verify(cache_dir, expected):
        return CachePaths(
            region, quality, cache_dir,
            cache_dir / "heightmap.png", cache_dir / "texture.png",
            height_scale,
        )

    if not entry:
        # No manifest entry yet — typical during pre-release. Surface a clear
        # message and fall back to procedural so a fresh clone still works.
        print(
            f"  [terramap] no terrain manifest entry for '{region}-{quality}'; "
            f"falling back to procedural. Run a custom bake with "
            f"`terramap.bake_region(region={region!r})` for real "
            f"terrain, or wait for the Release that adds this region.",
            file=sys.stderr,
        )
        return CachePaths(region, "procedural", None, None, None, 1.0)

    url = entry["url"]
    sha256_zip = entry.get("sha256")

    partial = _cache_root() / "terrain" / f".partial-{key}"
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True, exist_ok=True)

    tmp_zip = partial / "asset.zip"
    try:
        _download(url, tmp_zip, label=f"{key} terrain")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        shutil.rmtree(partial, ignore_errors=True)
        raise NetworkRequiredError(
            f"Region '{region}' (quality={quality}) is not cached and the "
            f"download failed: {exc}. Run "
            f"`python -m terramap fetch {region} --quality {quality}` while "
            f"online, or pass terrain='procedural' for an offline fallback."
        ) from None

    if sha256_zip and _sha256(tmp_zip) != sha256_zip:
        shutil.rmtree(partial, ignore_errors=True)
        raise RuntimeError(
            f"Checksum mismatch for {key}.zip; refusing to extract. "
            "The packaged manifest may be out of date relative to the Release."
        )

    _extract_zip(tmp_zip, partial)
    tmp_zip.unlink()

    if not _verify(partial, expected):
        shutil.rmtree(partial, ignore_errors=True)
        raise RuntimeError(
            f"Extracted assets for {key} failed checksum verification."
        )

    if cache_dir.exists():
        shutil.rmtree(cache_dir)
    partial.rename(cache_dir)

    return CachePaths(
        region, quality, cache_dir,
        cache_dir / "heightmap.png", cache_dir / "texture.png",
        height_scale,
    )


def prefetch(*regions: str, quality: str = "high") -> dict:
    """
    Eagerly fetch one or more regions. Returns ``{region: CachePaths}``.

    With no regions: fetches every region defined in the manifest at the
    given quality.
    """
    if not regions:
        regions = tuple(
            key.rsplit("-", 1)[0]
            for key in _load_manifest().get("entries", {})
            if key.endswith(f"-{quality}")
        )
    return {region: fetch_terrain(region, quality=quality) for region in regions}


def cache_info() -> list:
    """List cached (key, size_bytes) for everything under ``terrain/``."""
    terrain_dir = _cache_root() / "terrain"
    if not terrain_dir.exists():
        return []
    rows = []
    for d in sorted(terrain_dir.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
        rows.append((d.name, size))
    return rows


def cache_clear(region: Optional[str] = None) -> int:
    """Clear cached terrain. Returns bytes freed."""
    terrain_dir = _cache_root() / "terrain"
    if not terrain_dir.exists():
        return 0
    freed = 0
    for d in list(terrain_dir.iterdir()):
        if not d.is_dir():
            continue
        if region and not d.name.startswith(f"{region}-"):
            continue
        size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file())
        shutil.rmtree(d)
        freed += size
    return freed
