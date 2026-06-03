# TerraMap

**Strategy-game-style 3D data visualisation on topographical maps.**

TerraMap turns a table of coordinates into an interactive 3D map you can
orbit, zoom and scrub through time. You write a few lines of Python;
it emits a single self-contained HTML file that runs anywhere, with no server
and no internet at view time.

![A 3D globe with red columns rising from each country, taller where cumulative CO₂ emissions are larger](docs/images/hero.png)

## What it is

The mental model is one sentence: **Python is a build tool that emits a config
object; the browser is the renderer.** Nothing in the Python package draws
anything. You describe *what* to show — points, regions, labels,
a timeline — and TerraMap serialises that description into a single JSON blob,
then wraps it in a vendored [Three.js](https://threejs.org) runtime and an HTML
shell. All the geometry, colour, terrain and animation happen client-side, in
the browser, at view time.

That design has a few consequences worth knowing up front:

- **The core install has zero runtime dependencies.** Building a map is pure
  Python + a bundled JavaScript runtime. Heavier inputs — H3 hexagon binning,
  baking your own terrain — pull in optional extras only when you use them.
- **Output is portable.** `to_html()` writes one file with Three.js, your data
  and the terrain all inlined — email it, drop it on a USB stick, open it
  offline. `build()` writes a small static folder instead, for deploying to
  any static host.
- **Real terrain is fetched, not bundled.** The first time you render a region,
  TerraMap downloads a pre-baked elevation + coastline tile (a few MB) from a
  GitHub Release and caches it under `~/.terramap/`. After that it's offline.

It's good for: showing a quantity that varies across places (emissions per
country, capacity per plant, sightings per region), watching that quantity
change over time, and doing it in a way that looks like a map you'd want to
explore rather than a chart you'd skim.

## Install

Install it straight from GitHub:

```bash
pip install "git+https://github.com/smnfrs/terramap.git"
```

Optional extras pull in heavier dependencies only when you need them:

```bash
# H3 hexagon binning (HexBin)
pip install "terramap[hexbin] @ git+https://github.com/smnfrs/terramap.git"

# Bake your own terrain from raw elevation + coastline data
pip install "terramap[prepare] @ git+https://github.com/smnfrs/terramap.git"
```

Layers accept a pandas DataFrame anywhere they accept a list of rows — if you
already have pandas in your environment it just works; plain dicts need nothing.

For development, clone and install editable:

```bash
git clone https://github.com/smnfrs/terramap.git
cd terramap
pip install -e ".[hexbin,prepare]"
```

## Quickstart

Let's build the map at the top of this page from scratch: cumulative CO₂
emissions per country, 1850 → today, where each country's column grows as its
emissions accumulate. This is the real [`world_carbon`](examples/world_carbon/)
example, trimmed to the essentials.

**1. Get the data into rows with `lon`/`lat`.** TerraMap is agnostic about
where data comes from — it wants a list of dicts (or a DataFrame) where each
row has a longitude and latitude. The example loads Our World in Data's mirror
of the Global Carbon Budget and joins it to Natural Earth country label points:

```python
import pandas as pd
from terramap import Map, PointLayer, Box, Stack
from carbon import load_emissions_owid     # example-local data loaders
from centroids import load_centroids

emissions = load_emissions_owid()          # long DataFrame: country, year, cumulative_emissions…
centroids = load_centroids()               # {country_name: (lon, lat)}
```

**2. Shape it into one row per country with a time series.** Because this map
animates, each country gets parallel arrays — one value per year — rather than
a single number. `time_height[i]` is the cumulative emissions in year `i`:

```python
rows = [
    {
        "lon": lon, "lat": lat, "country": name,
        "time_height": [...],          # cumulative GtCO₂, one entry per year
        "time_per_capita": [...],      # per-capita figure, one entry per year
    },
    ...
]
timestamps = ["1850", "1851", ..., "2024"]   # the timeline steps
```

**3. Describe the map.** `Map` sets the geographic frame, visual style, and —
because we have a time series — the list of timestamps the timeline scrubs
through:

```python
m = Map(
    region="world",
    style="strategy-dark",
    title="Cumulative CO₂ Emissions",
    timestamps=timestamps,
    timeline_start="end",          # open on the final frame, scrub back for history
)
```

**4. Add a layer.** A `PointLayer` is the workhorse. Here every row is drawn as
a stack of boxes (`Box` + `Stack`) whose height encodes emissions, tinted along
a red scale by per-capita burden. The `time_*` arguments bind those per-year
arrays to the timeline so the stacks grow as you scrub:

```python
m.add_layer(PointLayer(
    rows, lon="lon", lat="lat",
    style=Box(width=0.5),
    magnitude=Stack(value_per_unit=2.0, footprint=3),
    label="country",
    time_value="time_height",              # height per year
    time_color_by="time_per_capita",       # colour per year
    color_scale="reds",
    legend_label="tCO₂ per person",
    unit=" GtCO₂",
))
```

**5. Render.**

```python
m.to_html("world_carbon.html")    # one self-contained file
# m.build("dist/")                # …or a deployable static folder
# m.show()                        # …or open it in your browser now
```

That's the whole arc: rows in, an HTML map out. Run the full example with
`python examples/world_carbon/world_carbon.py` (after
`pip install -r examples/world_carbon/requirements.txt`).

## Layer types

Every layer takes the same kind of input — rows with coordinates — and encodes
a column visually in a different way. You can stack several layers on one map.

### PointLayer — one mark per place

![3D map of Europe with a coloured cylinder rising from each capital city, sized by population](docs/images/pointlayer.png)

The workhorse. Pick a `style` (`Dot`, `Cylinder`, `Box`, `Hexagon`, `Pin`,
`Lollipop`, `Flag`, `Model`, …) and pair it with a `Magnitude` to turn a number
into size — `Scale` grows the mark smoothly, `Stack` builds it from a countable
pile of units. Encoding is multi-channel by default: `value` drives size,
`color_by` drives a colour gradient and `shape_by` drives shape, all at once.

```python
PointLayer(data, value="pop", style=Cylinder(), magnitude=Scale(base=0.6, max=4.0),
           color_by="pop", color_scale="viridis", label="name")
```

### ChoroplethLayer — shade regions by value

![3D map of Germany with each federal state shaded from pale to deep red by population](docs/images/choropleth.png)

Drape a GeoJSON (or a GeoDataFrame) over the terrain and colour each region by
a value joined from your data. Good for administrative units — states,
counties, districts — where the *area* is the thing, not a point within it.

```python
ChoroplethLayer(data, geojson, region_id="state", id_field="name",
                value="pop", color_scale="reds")
```

### LabelLayer — text on the map

![3D map of Germany with major city names laid flat on the terrain](docs/images/label.png)

Place text at coordinates — city names, region titles, callouts. Pass
`flat=True` to lay labels on the terrain (readable from above) or leave them
upright as billboards. Often paired with a `PointLayer` of `Dot`s.

```python
LabelLayer(data, text="name", font_size=30, flat=True)
```

## Spatial binning

![3D map of Germany covered in hexagonal columns, taller and brighter where more points fall](docs/images/binning.png)

When you have *raw* points — thousands of individual events — and want to see
the pattern rather than the dots, pass a `bin=` to a `PointLayer`. TerraMap
aggregates the points into grid cells (count / sum / mean per cell) and renders
one mark per cell, auto-sized to fill it. `HexBin` uses H3 hexagons
(`pip install "terramap[hexbin]"`); `SquareBin` is a dependency-free degree
grid.

```python
from terramap import Map, PointLayer, HexBin, Scale

layer = PointLayer(
    points, bin=HexBin(resolution=4),
    value="count", magnitude=Scale(base=0.3, max=4.0),
    color_by="count", color_scale="inferno",
)
m = Map(region="germany")
m.add_layer(layer)
```

With `time=`/`cumulative=` on the bin, each cell carries a per-step series and
the whole grid animates over the timeline for free — `layer.bin_timestamps`
gives you the steps to hand to `Map(timestamps=...)`.

## Regions and terrain

Five presets ship with pre-baked terrain:

| Region | Coverage |
|---|---|
| `"europe"` | EU-focused: −11° to 32°E, 35° to 71°N |
| `"world"` | Full globe |
| `"germany"` | 5.5° to 15.5°E, 47° to 55°N |
| `"uk"` | −8.5° to 2°E, 49.5° to 61°N |
| `"usa"` | Continental US: −125° to −67°E, 24° to 50°N |

The first `Map(region=...)` call downloads that region's terrain (~1–8 MB) from
the GitHub Release and caches it under `~/.terramap/`; later calls are offline.
Choose the detail level with `terrain=`:

- `"high"` (default) — full-resolution heightmap + coastline texture.
- `"low"` — a ~1 MB variant for quick iteration.
- `"procedural"` — no download; a synthesised stand-in for offline iteration.

```python
import terramap
terramap.prefetch("europe", "germany", quality="high")   # pre-warm the cache
```

```bash
python -m terramap fetch europe germany    # download to cache
python -m terramap cache --info            # list cached regions + sizes
python -m terramap cache --clear           # empty the cache
```

Set `TERRAMAP_CACHE_DIR=...` to move the cache root.

## Time series

Give `Map()` a list of `timestamps` and hand each layer per-row arrays aligned
to it; a play/scrub bar appears at the bottom of the page. Hidden instances
cost nothing to render, so toggling thousands of marks per step is cheap.

```python
m = Map(region="europe", timestamps=["2024-01", "2024-02", "2024-03"])
m.add_layer(PointLayer(
    data, value="capacity_mw", style=Cylinder(), magnitude=Scale(),
    time_visible="status",      # per-step visibility (list of booleans)
    time_value="output_mw",     # per-step size (list of floats)
))
```

## Custom regions

For bounds outside the presets, bake elevation + coastlines directly from
ETOPO1 and Natural Earth (needs the `[prepare]` extra):

```python
from terramap import Map, bake_region

bake = bake_region(
    bounds=(128.0, 30.0, 146.0, 46.0),     # Japan: lon/lat min/max
    resolution=(2048, 2048),
    height_curve=1.4,                        # >1 compresses lowlands
    height_scale=1.5,                        # tallest peak in world units
)
m = Map.from_bake(bake, title="Japan")
m.to_html("japan.html")
```

See [`examples/custom_japan/`](examples/custom_japan/) for the full template.

## Controls (in the browser)

- **Drag** — orbit · **Right-drag / Ctrl+drag** — pan · **Scroll** — zoom
- **WASD / arrow keys** — pan across the map, strategy-game style
- **Hover** — tooltip · **Pinch / two-finger drag** — touch zoom + pan

## Jupyter

```python
m   # renders inline via an iframe
```

## Examples

Two runnable demos live under [`examples/`](examples/), each self-contained
with its own data loaders and `requirements.txt`:

- [`world_carbon/`](examples/world_carbon/) — the cumulative-CO₂ map walked
  through above (Global Carbon Budget via OWID).
- [`custom_japan/`](examples/custom_japan/) — a bake-your-own-terrain template.

See [examples/README.md](examples/README.md) for setup and per-demo data
licences.

## How it fits together

[docs/architecture.md](docs/architecture.md) covers the Python → config-JSON →
Three.js data flow, the terrain pipeline and the JavaScript runtime.
[AGENTS.md](AGENTS.md) summarises conventions for AI coding agents.

## Third-party

[Three.js](https://github.com/mrdoob/three.js) r128 (`three.min.js` +
`GLTFLoader.js`) is vendored under `src/terramap/js/vendor/` with its MIT
licence header intact. The pre-baked terrain in the GitHub Release is derived
from public-domain inputs — [ETOPO1](https://www.ncei.noaa.gov/products/etopo-global-relief-model)
(NOAA) and [Natural Earth](https://www.naturalearthdata.com/) — which carry no
additional licence obligation; the Release notes attribute them as a courtesy.

## Licence

MIT — see [LICENSE](LICENSE). Example *data* sources have their own licences,
listed per-demo in [examples/README.md](examples/README.md).
