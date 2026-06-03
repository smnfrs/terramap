"""
Regenerate the README screenshots in ``docs/images/``.

Builds a small throwaway scene per layer type, renders each to a temporary
self-contained HTML, and captures it headless with Playwright (SwiftShader
WebGL — no GPU needed). These scenes are documentation props, not shipped
demos, so they live here under ``scripts/`` rather than ``examples/``.

Usage (from the repo root)::

    pip install -e ".[prepare,hexbin]" playwright
    python -m playwright install chromium
    python scripts/capture_screenshots.py             # all shots
    python scripts/capture_screenshots.py label binning  # just those

The hero shot reuses the rendered ``world_carbon`` example if its HTML is
present (run ``examples/world_carbon/world_carbon.py`` first); otherwise it
is skipped with a note.
"""
from __future__ import annotations

import random
import sys
import tempfile
from pathlib import Path

from terramap import (
    ChoroplethLayer, Cylinder, Dot, HexBin, LabelLayer, Map,
    PointLayer, Scale,
)

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "images"
WORLD_CARBON_HTML = ROOT / "examples" / "world_carbon" / "output" / "world_carbon.html"

NE_ADMIN1 = Path.home() / ".terramap" / "cache" / "ne_10m_admin_1_polygons.zip"


# ── shared demo data ────────────────────────────────────────────────────

# European capitals: (name, lat, lon, metro population in millions).
CAPITALS = [
    ("London", 51.5074, -0.1278, 9.5), ("Paris", 48.8566, 2.3522, 11.0),
    ("Berlin", 52.5200, 13.4050, 3.7), ("Madrid", 40.4168, -3.7038, 6.7),
    ("Rome", 41.9028, 12.4964, 4.3), ("Vienna", 48.2082, 16.3738, 1.9),
    ("Warsaw", 52.2297, 21.0122, 1.8), ("Amsterdam", 52.3676, 4.9041, 1.6),
    ("Brussels", 50.8503, 4.3517, 1.8), ("Prague", 50.0755, 14.4378, 1.3),
    ("Budapest", 47.4979, 19.0402, 1.8), ("Copenhagen", 55.6761, 12.5683, 1.3),
    ("Stockholm", 59.3293, 18.0686, 1.6), ("Dublin", 53.3498, -6.2603, 1.2),
    ("Lisbon", 38.7223, -9.1393, 2.8), ("Athens", 37.9838, 23.7275, 3.1),
    ("Munich", 48.1351, 11.5820, 1.5), ("Hamburg", 53.5511, 9.9937, 1.8),
    ("Milan", 45.4642, 9.1900, 3.1), ("Bucharest", 44.4268, 26.1025, 1.8),
]

# German state seed points (name, lat, lon, pop millions) for the scatter
# and choropleth scenes.
GERMAN_STATES = [
    ("Nordrhein-Westfalen", 51.43, 7.66, 17.9), ("Bayern", 48.79, 11.50, 13.1),
    ("Baden-Württemberg", 48.66, 9.35, 11.1), ("Niedersachsen", 52.64, 9.85, 8.0),
    ("Hessen", 50.65, 9.16, 6.3), ("Rheinland-Pfalz", 49.91, 7.45, 4.1),
    ("Sachsen", 51.10, 13.20, 4.0), ("Berlin", 52.52, 13.40, 3.7),
    ("Schleswig-Holstein", 54.22, 9.70, 2.9), ("Brandenburg", 52.43, 13.00, 2.5),
    ("Sachsen-Anhalt", 51.95, 11.69, 2.2), ("Thüringen", 50.90, 11.03, 2.1),
    ("Hamburg", 53.55, 9.99, 1.9), ("Mecklenburg-Vorpommern", 53.61, 12.43, 1.6),
    ("Saarland", 49.38, 6.96, 1.0), ("Bremen", 53.08, 8.80, 0.68),
]


def _scatter_over_germany():
    """Deterministic point cloud clustered around the state capitals — dense
    enough to fill the hex bins."""
    rng = random.Random(42)
    pts = []
    for _name, lat, lon, pop in GERMAN_STATES:
        n = int(12 + pop * 6)            # busier states get more points
        for _ in range(n):
            pts.append({
                "lat": lat + rng.gauss(0, 0.35),
                "lon": lon + rng.gauss(0, 0.42),
                "weight": pop,        # heavier where the state is more populous
            })
    return pts


# ── scene builders (each returns a configured Map) ──────────────────────

def scene_pointlayer():
    data = [{"name": n, "lat": la, "lon": lo, "pop": p} for n, la, lo, p in CAPITALS]
    m = Map(region="europe", style="strategy-dark", terrain="high",
            title="European Capitals", subtitle="Metro population")
    m.add_layer(PointLayer(
        data, value="pop", style=Cylinder(radius=0.32), magnitude=Scale(base=0.6, max=4.0),
        color_by="pop", color_scale="viridis", label="name",
        legend_label="Metro population (m)", unit="m people", show_flags=False,
    ))
    return m


def scene_choropleth():
    import geopandas as gpd
    gdf = gpd.read_file(f"zip://{NE_ADMIN1}")
    gdf = gdf[gdf["admin"] == "Germany"][["name", "geometry"]]
    data = [{"state": n, "pop": p} for n, _la, _lo, p in GERMAN_STATES]
    m = Map(region="germany", style="strategy-dark", terrain="high",
            title="German States", subtitle="Population by Land")
    m.add_layer(ChoroplethLayer(
        data, gdf, region_id="state", id_field="name", value="pop",
        color_scale="reds", legend_label="Population (m)", opacity=0.8,
    ))
    return m


# Major German cities for the label scene (name, lat, lon).
GERMAN_CITIES = [
    ("Berlin", 52.52, 13.40), ("Hamburg", 53.55, 9.99), ("München", 48.14, 11.58),
    ("Köln", 50.94, 6.96), ("Frankfurt", 50.11, 8.68), ("Stuttgart", 48.78, 9.18),
    ("Düsseldorf", 51.23, 6.78), ("Leipzig", 51.34, 12.37), ("Dresden", 51.05, 13.74),
    ("Bremen", 53.08, 8.80), ("Hannover", 52.37, 9.74), ("Nürnberg", 49.45, 11.08),
]


def scene_label():
    data = [{"name": n, "lat": la, "lon": lo} for n, la, lo in GERMAN_CITIES]
    m = Map(region="germany", style="strategy-dark", terrain="high",
            title="German Cities", subtitle="Place labels")
    m.add_layer(PointLayer(data, style=Dot(radius=0.16), color="#ffd24a",
                           show_flags=False))
    # Upright billboards stand above each city — at Germany's low camera
    # angle they read better than flat-on-terrain labels (which foreshorten).
    m.add_layer(LabelLayer(data, text="name", font_size=34, offset_y=1.6,
                           color="#ffffff"))
    return m


def scene_binning():
    m = Map(region="germany", style="strategy-dark", terrain="high",
            title="Spatial Binning", subtitle="HexBin · point counts per cell")
    m.add_layer(PointLayer(
        _scatter_over_germany(), bin=HexBin(resolution=4),
        value="count", magnitude=Scale(base=0.3, max=4.0),
        color_by="count", color_scale="inferno", legend_label="Points per cell",
    ))
    return m


SCENES = {
    "pointlayer": scene_pointlayer,
    "choropleth": scene_choropleth,
    "label": scene_label,
    "binning": scene_binning,
}


# ── capture ─────────────────────────────────────────────────────────────

def _capture(html_path: Path, png_path: Path):
    """Render one self-contained HTML headless and write a 2x PNG."""
    from playwright.sync_api import sync_playwright

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-webgl", "--ignore-gpu-blocklist",
        ])
        page = browser.new_page(viewport={"width": 1280, "height": 800},
                                device_scale_factor=2)
        page.on("console", lambda msg: errors.append(msg.text)
                if msg.type == "error" else None)
        page.goto(html_path.as_uri())
        page.wait_for_timeout(4000)        # let terrain + layers settle
        png_path.parent.mkdir(parents=True, exist_ok=True)
        # Software (SwiftShader) compositing of a 2560x1600 canvas is slow;
        # give the capture room and don't wait for the animation loop to idle.
        page.screenshot(path=str(png_path), timeout=120_000, animations="disabled")
        browser.close()
    note = f"  ({len(errors)} console errors)" if errors else ""
    print(f"  wrote {png_path.relative_to(ROOT)}{note}")


def main(argv):
    wanted = argv or (["hero"] + list(SCENES))
    tmp = Path(tempfile.mkdtemp(prefix="terramap-shots-"))

    for name in wanted:
        if name == "hero":
            if not WORLD_CARBON_HTML.exists():
                print("hero: world_carbon.html not found — run the example first, skipping")
                continue
            print("hero: capturing world_carbon")
            _capture(WORLD_CARBON_HTML, OUT_DIR / "hero.png")
            continue
        if name not in SCENES:
            print(f"unknown scene {name!r} (have: {', '.join(SCENES)})")
            continue
        print(f"{name}: building scene")
        html = tmp / f"{name}.html"
        SCENES[name]().to_html(html)
        _capture(html, OUT_DIR / f"{name}.png")

    print(f"\nDone → {OUT_DIR.relative_to(ROOT)}/")


if __name__ == "__main__":
    main(sys.argv[1:])
