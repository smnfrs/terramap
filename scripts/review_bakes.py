"""
One-off: bake each canonical region and render a bare terrain HTML so a
human can eyeball the preset tuning (height_curve / height_scale, camera
framing, border legibility). Skips the zip/sha/upload plumbing in
``bake_all.py`` — that's release packaging.

Outputs:
  examples/output/review/<region>.html

Re-run a single region with adjusted knobs by editing HEIGHT_KNOBS below
and passing ``--region <name>``.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Dict, Tuple

from terramap import Map, bake_region
from terramap.regions import get_region


HEIGHT_KNOBS: Dict[str, Dict[str, float]] = {
    "europe":  {"height_curve": 1.5, "height_scale": 1.0},
    "germany": {"height_curve": 1.0, "height_scale": 0.7},
    "uk":      {"height_curve": 1.0, "height_scale": 0.3},
    "usa":     {"height_curve": 1.5, "height_scale": 1.0},
    "world":   {"height_curve": 2.0, "height_scale": 0.5},
}

LONG_AXIS_PX: Dict[str, int] = {
    "europe": 4096, "germany": 4096, "uk": 4096, "usa": 4096,
    "world": 4096,
}

# admin-1 (states/provinces/Länder) on for federal-state regions where the
# subnational layer adds legibility.
SUBNATIONAL: Dict[str, bool] = {
    "europe": False, "germany": True, "uk": False, "usa": True, "world": False,
}

# Pixel width of national border lines. 2 works for country-sized maps
# (~250–600 m/px); world is ~11 km/px so a 2-px line reads as ~22 km thick.
BORDER_WIDTHS: Dict[str, int] = {
    "europe": 2, "germany": 2, "uk": 2, "usa": 2, "world": 1,
}

# Max Natural Earth scalerank for lakes (0=largest, 9=all 1355).
# Higher values clutter the world map; lower values miss country detail.
LAKE_RANK_MAX: Dict[str, int] = {
    "europe":  5, "germany": 7, "uk":      7, "usa":     5, "world":   2,
}

# Pixel width of the darker line traced inside each land polygon. 0 = none.
# At world scale (11 km/px) Norwegian fjords are 1–2 px wide and a 1-px
# outline on both sides fills the whole fjord region with the outline colour.
COAST_OUTLINE_WIDTHS: Dict[str, int] = {
    "europe":  1, "germany": 1, "uk":      1, "usa":     1, "world":   0,
}

# Render-time knobs (no re-bake needed to iterate). water_depth = y position
# of the water plane; ocean_pedestal_depth = y of ocean-mask mesh cells (must
# be > water_depth so water shows through). Backward-compat defaults of
# -0.15/-0.10 work for height_scale ~1.0; low-relief regions need shallower.
RENDER_KNOBS: Dict[str, Dict[str, float]] = {
    "europe":  {"water_depth": -0.15, "ocean_pedestal_depth": -0.10},
    "germany": {"water_depth": -0.02, "ocean_pedestal_depth": -0.015},
    "uk":      {"water_depth": -0.02, "ocean_pedestal_depth": -0.015},
    "usa":     {"water_depth": -0.15, "ocean_pedestal_depth": -0.10},
    "world":   {"water_depth": -0.10, "ocean_pedestal_depth": -0.07},
}


def _resolution_for(region: str, long_axis: int) -> Tuple[int, int]:
    reg = get_region(region)
    aspect = (reg["lon_max"] - reg["lon_min"]) / (reg["lat_max"] - reg["lat_min"])
    if aspect >= 1:
        w = long_axis
        h = max(64, int(round(long_axis / aspect)))
    else:
        h = long_axis
        w = max(64, int(round(long_axis * aspect)))
    return (w + (w & 1)), (h + (h & 1))


def bake_and_render(region: str, out_root: Path) -> None:
    knobs = HEIGHT_KNOBS[region]
    long_axis = LONG_AXIS_PX[region]
    resolution = _resolution_for(region, long_axis)
    bake_dir = out_root / "bakes" / region
    bake_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.monotonic()
    bake = bake_region(
        region=region,
        resolution=resolution,
        borders=True,
        subnational=SUBNATIONAL[region],
        border_width=BORDER_WIDTHS[region],
        max_lake_rank=LAKE_RANK_MAX[region],
        coast_outline_width=COAST_OUTLINE_WIDTHS[region],
        output_dir=str(bake_dir),
        height_scale=knobs["height_scale"],
        height_curve=knobs["height_curve"],
    )
    bake_dt = time.monotonic() - t0

    reg = get_region(region)
    render = RENDER_KNOBS[region]
    subtitle = (
        f"curve={knobs['height_curve']}, "
        f"scale={knobs['height_scale']}, "
        f"water={render['water_depth']}, "
        f"pedestal={render['ocean_pedestal_depth']}, "
        f"res={resolution[0]}x{resolution[1]}"
    )
    m = Map.from_bake(
        bake,
        style="strategy-dark",
        title=reg["name"],
        subtitle=subtitle,
        water_depth=render["water_depth"],
        ocean_pedestal_depth=render["ocean_pedestal_depth"],
    )
    html_path = out_root / f"{region}.html"
    m.to_html(str(html_path))
    size_kb = html_path.stat().st_size // 1024
    print(
        f"  [{region}] baked in {bake_dt:.1f}s -> {html_path} ({size_kb} KB)",
        flush=True,
    )


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--region", choices=list(HEIGHT_KNOBS), action="append",
        help="Bake only this region (repeatable). Default: all five.",
    )
    p.add_argument(
        "--out", type=Path, default=Path("examples/output/review"),
        help="Output dir (default: examples/output/review).",
    )
    args = p.parse_args(argv)

    regions = args.region or list(HEIGHT_KNOBS)
    args.out.mkdir(parents=True, exist_ok=True)

    print(f"Baking {len(regions)} region(s) -> {args.out}\n", flush=True)
    for region in regions:
        bake_and_render(region, args.out)
    print("\nDone.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
