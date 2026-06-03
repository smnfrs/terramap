"""
Bake every canonical (region, quality) pair, zip the outputs, compute
sha256s, and print a JSON fragment to paste into
``terramap/data/terrain_manifest.json``.

Workflow:
  1. ``pip install -e .[prepare]``
  2. ``python scripts/bake_all.py``                  # bake all 10 pairs
     ``python scripts/bake_all.py --region europe``  # subset
     ``python scripts/bake_all.py --high-only``      # one quality
  3. Create a GitHub Release tagged ``terrain-v1`` on the public repo.
     Upload all ten zips from ``dist/terrain/`` as Release assets.
  4. Paste the printed JSON into ``terramap/data/terrain_manifest.json``,
     replacing ``REPLACE_WITH_OWNER`` in the URL pattern with the repo owner.
  5. Commit the manifest and cut ``v0.3.0``.

The script is intentionally CLI-only — no API surface — so it can be
freely modified per-release without affecting the package.

Heavy: each region bakes from ETOPO1 (~1 GB cached after first run) and
Natural Earth coastlines (~5 MB). Full sweep takes ~15–30 minutes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, Tuple

from terramap import bake_region
from terramap.regions import REGIONS, get_region


# Per-region bake-time tuning. Settled during the 2026-05 review session
# (see plan-v0.3-implementation-notes.md §"Terrain rendering review").
HEIGHT_KNOBS: Dict[str, Dict[str, float]] = {
    "europe":  {"height_curve": 1.5, "height_scale": 1.0},
    "world":   {"height_curve": 2.0, "height_scale": 0.5},
    "germany": {"height_curve": 1.0, "height_scale": 0.7},
    "uk":      {"height_curve": 1.0, "height_scale": 0.3},
    "usa":     {"height_curve": 1.5, "height_scale": 1.0},
}

# Texture-rendering knobs (also bake-time — baked into the texture PNG).
SUBNATIONAL: Dict[str, bool] = {
    "europe": False, "germany": True, "uk": False, "usa": True, "world": False,
}
BORDER_WIDTHS: Dict[str, int] = {
    "europe": 2, "germany": 2, "uk": 2, "usa": 2, "world": 1,
}
LAKE_RANK_MAX: Dict[str, int] = {
    "europe": 5, "germany": 7, "uk": 7, "usa": 5, "world": 2,
}
COAST_OUTLINE_WIDTHS: Dict[str, int] = {
    "europe": 1, "germany": 1, "uk": 1, "usa": 1, "world": 0,
}

CANONICAL_REGIONS = list(HEIGHT_KNOBS.keys())


def _resolution_for(region: str, quality: str) -> Tuple[int, int]:
    """Aspect-preserving resolution: long axis 4096 (high) or 1024 (low)."""
    reg = get_region(region)
    long_axis = 4096 if quality == "high" else 1024
    lon_span = reg["lon_max"] - reg["lon_min"]
    lat_span = reg["lat_max"] - reg["lat_min"]
    aspect = lon_span / lat_span  # by-degree, matches the rest of the codebase
    if aspect >= 1:
        w = long_axis
        h = max(64, int(round(long_axis / aspect)))
    else:
        h = long_axis
        w = max(64, int(round(long_axis * aspect)))
    # Round to even pixels.
    return (w + (w & 1)), (h + (h & 1))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _zip_outputs(staging_dir: Path, zip_path: Path,
                 height_scale: float, height_curve: float,
                 bounds, region: str) -> None:
    """Write heightmap.png + texture.png + bake_manifest.json into a zip."""
    inline_manifest = {
        "region": region,
        "bounds": list(bounds),
        "height_scale": height_scale,
        "height_curve": height_curve,
    }
    (staging_dir / "bake_manifest.json").write_text(
        json.dumps(inline_manifest, indent=2), encoding="utf-8"
    )
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in ("heightmap.png", "texture.png", "bake_manifest.json"):
            zf.write(staging_dir / name, arcname=name)


def bake_one(region: str, quality: str, *, dist_root: Path,
             owner_repo_placeholder: str = "REPLACE_WITH_OWNER/terramap") -> dict:
    knobs = HEIGHT_KNOBS[region]
    resolution = _resolution_for(region, quality)
    out_dir = dist_root / f"{region}-{quality}"
    out_dir.mkdir(parents=True, exist_ok=True)

    bake = bake_region(
        region=region,
        resolution=resolution,
        borders=True,
        subnational=SUBNATIONAL[region],
        border_width=BORDER_WIDTHS[region],
        max_lake_rank=LAKE_RANK_MAX[region],
        coast_outline_width=COAST_OUTLINE_WIDTHS[region],
        output_dir=str(out_dir),
        height_scale=knobs["height_scale"],
        height_curve=knobs["height_curve"],
    )

    zip_path = dist_root / f"{region}-{quality}.zip"
    _zip_outputs(
        staging_dir=out_dir,
        zip_path=zip_path,
        height_scale=knobs["height_scale"],
        height_curve=knobs["height_curve"],
        bounds=bake["bounds"],
        region=region,
    )

    size = zip_path.stat().st_size
    sha = _sha256(zip_path)
    hm_sha = _sha256(out_dir / "heightmap.png")
    tx_sha = _sha256(out_dir / "texture.png")

    print(
        f"  → {zip_path.relative_to(dist_root.parent)}  "
        f"({size//1024} KB, sha256={sha[:16]}…)"
    )

    return {
        f"{region}-{quality}": {
            "url": (
                f"https://github.com/{owner_repo_placeholder}/"
                f"releases/download/terrain-v1/{region}-{quality}.zip"
            ),
            "sha256": sha,
            "heightmap_sha256": hm_sha,
            "texture_sha256": tx_sha,
            "height_scale": knobs["height_scale"],
            "size_bytes": size,
        }
    }


def run(regions: Iterable[str], qualities: Iterable[str], dist_root: Path,
        owner_repo: str) -> None:
    manifest_fragment: Dict[str, dict] = {}
    for region in regions:
        for quality in qualities:
            print(f"\n=== {region} / {quality} ===")
            entry = bake_one(region, quality,
                             dist_root=dist_root,
                             owner_repo_placeholder=owner_repo)
            manifest_fragment.update(entry)

    print("\n" + "=" * 60)
    print("Paste into terramap/data/terrain_manifest.json (entries: {...}):\n")
    print(json.dumps(manifest_fragment, indent=2))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--region", choices=CANONICAL_REGIONS, action="append",
                   help="Bake only this region (repeatable). Default: all five.")
    p.add_argument("--high-only", action="store_true", help="Skip low-quality bakes.")
    p.add_argument("--low-only", action="store_true", help="Skip high-quality bakes.")
    p.add_argument("--dist", type=Path, default=Path("dist/terrain"),
                   help="Output directory (default: dist/terrain).")
    p.add_argument("--owner-repo", default="REPLACE_WITH_OWNER/terramap",
                   help="GitHub owner/repo for the manifest URL pattern.")
    args = p.parse_args(argv)

    regions = args.region or CANONICAL_REGIONS
    if args.high_only and args.low_only:
        print("Pick one of --high-only / --low-only.", file=sys.stderr)
        return 2
    qualities = (
        ["high"] if args.high_only
        else ["low"] if args.low_only
        else ["high", "low"]
    )

    args.dist.mkdir(parents=True, exist_ok=True)
    run(regions, qualities, args.dist, args.owner_repo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
