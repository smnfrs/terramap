"""
Bake heightmap and terrain texture PNGs from real geodata.

Dependencies: rasterio, geopandas, Pillow, numpy, requests
Install: pip install rasterio geopandas Pillow numpy requests

Data sources (all free, auto-downloaded):
  - ETOPO1 global elevation: NOAA (public domain)
  - Natural Earth coastlines/borders: naturalearthdata.com (public domain)
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional, Tuple

from .regions import get_region

_CACHE_DIR = Path.home() / ".terramap" / "cache"
_ETOPO_URL = (
    "https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO1/data/bedrock/"
    "grid_registered/netcdf/ETOPO1_Bed_g_gmt4.grd.gz"
)
# 10m land polygons agree geometrically with the 10m admin-0 and admin-1
# datasets. The 50m equivalent is more generalised and visibly diverges
# from subnational borders along complex coasts (Wadden Sea, Baltic).
_NE_COASTLINE_URL = (
    "https://naciscdn.org/naturalearth/10m/physical/"
    "ne_10m_land.zip"
)
# 10m admin-0 boundary lines align geometrically with the 10m admin-1
# polygons used for subnational lines. The 50m equivalent is more
# generalised and visibly disagrees with admin-1 along shared edges.
_NE_BORDERS_URL = (
    "https://naciscdn.org/naturalearth/10m/cultural/"
    "ne_10m_admin_0_boundary_lines_land.zip"
)
# 10m admin-1 polygons cover every country (16 German Länder, 51 US states,
# UK counties, …). The 50m _lines_ dataset is a Russia/USA/China/India/Brazil-
# only subset, no use for European federal-state regions.
_NE_SUBNATIONAL_URL = (
    "https://naciscdn.org/naturalearth/10m/cultural/"
    "ne_10m_admin_1_states_provinces.zip"
)
# Inland water — Natural Earth land polygons include lakes as land,
# so the Caspian, Great Lakes, Baikal, etc. read as green without this.
_NE_LAKES_URL = (
    "https://naciscdn.org/naturalearth/10m/physical/"
    "ne_10m_lakes.zip"
)


def _ensure_cache():
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _download(url: str, dest: Path):
    """Download a file with progress indicator."""
    import requests
    print(f"Downloading {url.split('/')[-1]}...")
    resp = requests.get(url, stream=True, timeout=60)
    resp.raise_for_status()
    total = int(resp.headers.get("content-length", 0))
    downloaded = 0
    last_pct = -1
    with open(dest, "wb") as f:
        for chunk in resp.iter_content(chunk_size=1 << 16):
            f.write(chunk)
            downloaded += len(chunk)
            if total:
                pct = downloaded * 100 // total
                if pct != last_pct and pct % 5 == 0:
                    print(f"\r  {pct}%", end="", flush=True)
                    last_pct = pct
    print()


def _get_elevation_data(label: str, bounds: Tuple[float, float, float, float],
                         resolution: Tuple[int, int]) -> "numpy.ndarray":
    """
    Get elevation data for a (lon_min, lon_max, lat_min, lat_max) box.

    Tries ETOPO1 first. Falls back to procedural if rasterio / the cached
    ETOPO grid is unavailable.
    """
    import numpy as np

    lon_min, lon_max, lat_min, lat_max = bounds
    _ensure_cache()

    try:
        import rasterio  # noqa: F401

        etopo_cache = _CACHE_DIR / "ETOPO1_Bed_g_gmt4.grd.gz"
        if not etopo_cache.exists():
            _download(_ETOPO_URL, etopo_cache)

        # /vsigzip/ lets GDAL read the gzipped NetCDF directly without a 933 MB temp file.
        import rasterio
        with rasterio.open(f"/vsigzip/{etopo_cache}") as src:
            window = rasterio.windows.from_bounds(
                lon_min, lat_min, lon_max, lat_max, src.transform
            )
            data = src.read(1, window=window)
            from PIL import Image
            img = Image.fromarray(data.astype(np.float32))
            img = img.resize(resolution, Image.BILINEAR)
            return np.array(img)
    except Exception as e:
        print(f"  ETOPO load failed ({e}), generating procedural terrain...")

    w, h = resolution
    elev = np.zeros((h, w), dtype=np.float32)
    for iy in range(h):
        for ix in range(w):
            nx = ix / (w - 1)
            ny = 1 - iy / (h - 1)
            val = 0
            amp, freq = 0.5, 6.0
            for _ in range(5):
                val += amp * np.sin(nx * freq + 3.7) * np.cos(ny * freq + 1.2)
                amp *= 0.5
                freq *= 2.1
            elev[iy, ix] = max(0, val * 2000)
    return elev


def _render_coastlines(bounds, resolution, borders=True, subnational=False,
                       lakes=True, max_lake_rank=7, border_width=2,
                       coast_outline_width=1):
    """Render coastlines, lakes (alpha-0 cut-outs over the land fill),
    optional national borders, and optional subnational admin-1 lines as a
    colour texture (PIL RGBA)."""
    from PIL import Image, ImageDraw

    lon_min, lon_max, lat_min, lat_max = bounds
    w, h = resolution
    _ensure_cache()

    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def geo_to_px(lon, lat):
        x = int((lon - lon_min) / (lon_max - lon_min) * (w - 1))
        y = int((1 - (lat - lat_min) / (lat_max - lat_min)) * (h - 1))
        return (x, y)

    try:
        import geopandas as gpd
        from shapely.geometry import box

        coast_cache = _CACHE_DIR / "ne_10m_land.zip"
        if not coast_cache.exists():
            _download(_NE_COASTLINE_URL, coast_cache)

        land = gpd.read_file(f"zip://{coast_cache}")
        clip_box = box(lon_min, lat_min, lon_max, lat_max)
        land_clipped = land.clip(clip_box)

        for _, row in land_clipped.iterrows():
            geom = row.geometry
            if geom is None:
                continue
            polys = [geom] if geom.geom_type == 'Polygon' else list(geom.geoms)
            for poly in polys:
                if poly.geom_type != 'Polygon':
                    continue
                coords = [geo_to_px(x, y) for x, y in poly.exterior.coords]
                if len(coords) >= 3:
                    draw.polygon(coords, fill=(100, 120, 80, 255))
                    if coast_outline_width > 0:
                        draw.line(coords + [coords[0]],
                                  fill=(60, 80, 50, 255),
                                  width=coast_outline_width)
                # Interior rings = land-enclosed water (the Caspian Sea is the
                # only one in the NE 10m dataset). Cut these out to alpha 0.
                for ring in poly.interiors:
                    hole = [geo_to_px(x, y) for x, y in ring.coords]
                    if len(hole) >= 3:
                        draw.polygon(hole, fill=(0, 0, 0, 0))

        if lakes:
            # Punch transparent holes for inland water bodies so the water
            # plane shows through. Filter by scalerank — NE's 1355 lakes at
            # 10m include many small ones unsuitable for world-scale maps.
            lake_cache = _CACHE_DIR / "ne_10m_lakes.zip"
            if not lake_cache.exists():
                _download(_NE_LAKES_URL, lake_cache)
            lake_gdf = gpd.read_file(f"zip://{lake_cache}")
            if "scalerank" in lake_gdf.columns:
                lake_gdf = lake_gdf[lake_gdf["scalerank"] <= max_lake_rank]
            lake_clipped = lake_gdf.clip(clip_box)
            for _, row in lake_clipped.iterrows():
                geom = row.geometry
                if geom is None:
                    continue
                polys = [geom] if geom.geom_type == 'Polygon' else list(geom.geoms)
                for poly in polys:
                    if poly.geom_type != 'Polygon':
                        continue
                    coords = [geo_to_px(x, y) for x, y in poly.exterior.coords]
                    if len(coords) >= 3:
                        draw.polygon(coords, fill=(0, 0, 0, 0))

        if subnational:
            # Render polygon exteriors as lines. Drawn before national so the
            # national layer wins where they coincide.
            subnat_cache = _CACHE_DIR / "ne_10m_admin_1_polygons.zip"
            if not subnat_cache.exists():
                _download(_NE_SUBNATIONAL_URL, subnat_cache)
            subnat_gdf = gpd.read_file(f"zip://{subnat_cache}")
            subnat_clipped = subnat_gdf.clip(clip_box)
            for _, row in subnat_clipped.iterrows():
                geom = row.geometry
                if geom is None:
                    continue
                polys = [geom] if geom.geom_type == 'Polygon' else list(geom.geoms)
                for poly in polys:
                    if poly.geom_type != 'Polygon':
                        continue
                    coords = [geo_to_px(x, y) for x, y in poly.exterior.coords]
                    if len(coords) >= 2:
                        draw.line(coords, fill=(70, 60, 50, 220), width=1)

        if borders:
            border_cache = _CACHE_DIR / "ne_10m_borders.zip"
            if not border_cache.exists():
                _download(_NE_BORDERS_URL, border_cache)
            border_gdf = gpd.read_file(f"zip://{border_cache}")
            border_clipped = border_gdf.clip(clip_box)
            for _, row in border_clipped.iterrows():
                geom = row.geometry
                if geom is None:
                    continue
                lines = [geom] if geom.geom_type == 'LineString' else list(geom.geoms)
                for line in lines:
                    if hasattr(line, 'coords'):
                        coords = [geo_to_px(x, y) for x, y in line.coords]
                        if len(coords) >= 2:
                            draw.line(coords, fill=(40, 35, 30, 255), width=border_width)

        print(f"  Rendered coastlines at {w}x{h}")
    except Exception as e:
        print(f"  Coastline rendering failed ({e}), returning blank texture")

    return img


def _bounds_hash(bounds: Tuple[float, float, float, float]) -> str:
    return hashlib.sha256(repr(tuple(bounds)).encode()).hexdigest()[:8]


def bake_region(
    region: Optional[str] = None,
    bounds: Optional[Tuple[float, float, float, float]] = None,
    *,
    resolution: Tuple[int, int] = (2048, 1024),
    borders: bool = True,
    subnational: bool = False,
    lakes: bool = True,
    max_lake_rank: int = 7,
    border_width: int = 2,
    coast_outline_width: int = 1,
    output_dir: Optional[str] = None,
    height_scale: float = 1.0,
    height_curve: float = 1.5,
) -> dict:
    """
    Bake a heightmap and terrain texture for either a preset region or a
    custom geographic bounding box. Exactly one of ``region`` or ``bounds``
    must be given.

    Parameters
    ----------
    region : str, optional
        Preset region key (e.g. ``"europe"``); bounds come from ``regions.py``.
    bounds : (lon_min, lat_min, lon_max, lat_max), optional
        Geographic bounding box, in degrees.
    resolution : (width, height)
        Output pixel dimensions for both the heightmap and the texture.
    borders : bool
        Whether to render country borders on the texture.
    subnational : bool
        Whether to render admin-1 (states/provinces/Länder) lines underneath
        the national borders. Off by default; useful for federal-state regions
        like USA, Germany, Canada, Brazil.
    lakes : bool
        Whether to punch transparent holes for inland water bodies (Caspian,
        Great Lakes, Baikal, Victoria, …). On by default. Natural Earth's
        land polygon dataset treats lakes as land, so without this they
        render as green.
    max_lake_rank : int
        Maximum Natural Earth scalerank for lakes to render (0 = largest
        only, 9 = all 1355 lakes). Lower this at world scale to avoid
        clutter; 7 works for country-sized maps, 2–3 for world.
    border_width : int
        Pixel width of national border lines. Default 2; lower to 1 at
        world scale where 2 px reads as ~22 km thick.
    coast_outline_width : int
        Pixel width of the darker outline traced around each land polygon.
        Default 1; set to 0 at world scale where fine features like fjords
        are only a pixel or two wide and the doubled-up outline darkens
        whole inlet regions.
    output_dir : str, optional
        Output directory. Defaults to
        ``~/.terramap/cache/baked/<region>/`` for preset bakes, or
        ``~/.terramap/cache/custom/<sha8(bounds)>/`` for custom bounds.
    height_scale : float
        World-unit height of the tallest peak.
    height_curve : float
        Power applied to normalised elevation before quantising to 8-bit.
        ``>1`` compresses lowlands, ``<1`` exaggerates them.

    Returns
    -------
    dict
        ``{"heightmap": Path, "texture": Path, "height_scale": float,
        "bounds": tuple, "name": str, "region": str (optional)}``.

        Pass directly to :py:meth:`terramap.Map.from_bake`.
    """
    if (region is None) == (bounds is None):
        raise ValueError("Pass exactly one of `region` or `bounds`.")

    if region is not None:
        reg = get_region(region)
        lon_min, lon_max = reg["lon_min"], reg["lon_max"]
        lat_min, lat_max = reg["lat_min"], reg["lat_max"]
        display_name = reg.get("name", region)
        default_subdir = Path("baked") / region
        out_bounds = (lon_min, lat_min, lon_max, lat_max)
    else:
        lon_min, lat_min, lon_max, lat_max = bounds
        if not (lon_min < lon_max and lat_min < lat_max):
            raise ValueError(
                "bounds must be (lon_min, lat_min, lon_max, lat_max) with min < max"
            )
        display_name = "Custom"
        default_subdir = Path("custom") / _bounds_hash(bounds)
        out_bounds = (lon_min, lat_min, lon_max, lat_max)

    rast_bounds = (lon_min, lon_max, lat_min, lat_max)  # internal lon/lon/lat/lat ordering

    if output_dir is None:
        out = _CACHE_DIR / default_subdir
    else:
        out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    label = region or f"bounds={out_bounds}"
    print(f"Baking {label} at {resolution[0]}x{resolution[1]}...")

    elev = _get_elevation_data(display_name, rast_bounds, resolution)

    # Power curve compresses lowlands toward 0 while preserving peaks at full scale.
    # height_curve = 1.5 keeps the North European Plain visibly flat without
    # losing Bavarian gradient. Stored already-curved in the PNG so JS sampling
    # remains linear.
    import numpy as np
    elev_clipped = np.clip(elev, 0, None)
    emax = elev_clipped.max() or 1
    norm = elev_clipped / emax
    heightmap_8bit = (np.power(norm, height_curve) * 255).astype(np.uint8)

    from PIL import Image
    hm_img = Image.fromarray(heightmap_8bit, mode="L")
    hm_path = out / "heightmap.png"
    hm_img.save(str(hm_path))
    print(f"  Saved heightmap: {hm_path}")

    tex_img = _render_coastlines(
        rast_bounds, resolution, borders=borders, subnational=subnational,
        lakes=lakes, max_lake_rank=max_lake_rank, border_width=border_width,
        coast_outline_width=coast_outline_width,
    )
    tex_path = out / "texture.png"
    tex_img.save(str(tex_path))
    print(f"  Saved texture: {tex_path}")

    result = {
        "heightmap": hm_path,
        "texture": tex_path,
        "height_scale": height_scale,
        "bounds": out_bounds,
        "name": display_name,
    }
    if region is not None:
        result["region"] = region
    return result
