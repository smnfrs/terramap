"""
Bake your own region — terrain-only demo.

Three steps to render any geographic bounds as a TerraMap:

  1. ``bake_region(bounds=...)`` — fetches elevation + coastlines,
                                   writes heightmap.png and texture.png.
  2. ``Map.from_bake(bake)``     — builds a Map from those PNGs.
  3. ``m.to_html(...)``          — render to a self-contained HTML file.

To bake a different region, change the ``bounds`` tuple. The cache means
the heavy ETOPO1 download (~1 GB) only happens once per machine.

Requires the [prepare] extra (rasterio, geopandas, Pillow, requests):

    pip install -e ".[prepare]"
    python examples/custom_japan/custom_japan.py
"""
from pathlib import Path

from terramap import Map, bake_region


_OUT_DIR = Path(__file__).parent / "output"


def main():
    _OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Bounds: (lon_min, lat_min, lon_max, lat_max). Japan, Kyushu → Hokkaido.
    # First call downloads ETOPO1 (~1 GB) and Natural Earth coastlines into
    # ~/.terramap/cache/ ; subsequent calls reuse the cache.
    bake = bake_region(
        bounds=(128.0, 30.0, 146.0, 46.0),
        resolution=(2048, 2048),    # heightmap + texture pixel dimensions
        height_curve=1.4,           # >1 compresses lowlands; tune per region
        height_scale=1.5,           # world-unit height of the tallest peak
    )

    m = Map.from_bake(bake, title="Japan", style="strategy-dark")

    out = _OUT_DIR / "custom_japan.html"
    m.to_html(out)
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
