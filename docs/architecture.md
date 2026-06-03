# TerraMap architecture

A developer's guide to how this repo works — the data flow from a Python
`Map(...)` call to pixels in a browser, the terrain pipeline behind it,
and the JavaScript runtime that does the rendering. Read this alongside
the code; file references are given as `path:line`.

If you just want to *use* TerraMap, read the [README](../README.md). This
document is for people changing it.

---

## 1. The one-sentence mental model

**Python is a build tool that emits a config object; the browser is the
renderer.** Nothing in `src/terramap/*.py` draws anything. It collects your
data and options into a single JSON blob (`CONFIG`), then concatenates a
hand-written Three.js runtime (`src/terramap/js/*.js`) and an HTML shell
around it. All geometry, colour, terrain, interaction, and animation
happen client-side, at view time, from that `CONFIG`.

```
Python                                   Browser (Three.js)
──────                                   ──────────────────
Map(region=...)                          CONFIG  ─┐
  .add_layer(PointLayer(...))    ──────▶  REGION   ├─ globals set by the
  .to_html("out.html")                    STYLE    │  config loader
                                          LAYERS  ─┘
   builds CONFIG (a dict)                    │
   + inlines js/*.js + base.html            ▼
                                          main.js IIFE → scene, terrain,
                                          layers, timeline, UI
```

The contract between the two halves is the `CONFIG` object (see §4). If
you understand that object, you understand the seam.

---

## 2. Repository layout

The package splits cleanly into a **Python authoring side** and a
**JavaScript runtime side**, joined by `template.py`.

- `src/terramap/` — the Python package (zero runtime dependencies).
  - `core.py` — the `Map` class: the user-facing entry point and the
    orchestrator that assembles `CONFIG`.
  - `layers.py`, `shapes.py`, `magnitude.py`, `binning.py` — the authoring
    vocabulary. Each object's job is to validate inputs and serialise to a
    plain dict via `to_dict()`. `binning.py` is non-visual: a `Bin`
    aggregates raw points into grid cells that `PointLayer(bin=...)`
    consumes.
  - `regions.py`, `styles.py` — preset dictionaries (geographic frames,
    visual themes).
  - `template.py` — assembles `CONFIG` + JS + HTML into the final output
    (inline HTML or a dist folder).
  - `bake.py` — the terrain *producer*: turns real geodata into
    heightmap/texture PNGs. Needs the `[prepare]` extra.
  - `cache.py` + `__main__.py` + `data/terrain_manifest.json` — the
    terrain *consumer*: lazy-fetches pre-baked PNGs from a GitHub Release.
  - `js/` — the unbundled Three.js runtime (see §6). `js/vendor/` holds
    the pinned Three.js + GLTFLoader.
  - `html/base.html` — the HTML shell with `{{PLACEHOLDER}}` slots.
- `examples/` — runnable demos, each self-contained with its own data
  loaders and `requirements.txt` (see §9).
- `scripts/` — maintainer tooling (`bake_all.py` builds + hashes the
  release zips).

A deliberate rule governs what goes where: **only general-purpose
data-fetch code belongs in `src/terramap/` (that's `bake.py`).** Anything
that exists to feed one specific demo lives next to that demo under
`examples/<name>/`. See AGENTS.md "Package vs example surface."

---

## 3. End-to-end data flow

Tracing one `to_html()` call top to bottom:

1. **`Map(region="europe", ...)`** (`core.py:45`) resolves the region
   dict (`regions.py`) and style dict (`styles.py`), and stores per-region
   defaults (water depth, ocean pedestal) that explicit kwargs can
   override.
2. **`m.add_layer(PointLayer(...))`** (`core.py:157`) appends a layer
   object. The layer's constructor (`layers.py`) does the heavy lifting
   *now*, at authoring time: it validates the colour/shape/magnitude
   combination, builds default colour and shape maps, and **materialises
   the data into a list of plain row dicts** via `_resolve_data`
   (`layers.py:28`). This is where a pandas DataFrame or a list-of-dicts
   becomes the canonical row shape the JS expects.
3. **`m.to_html(path)`** (`core.py:219`) calls `_render()`:
   - `_ensure_terrain()` (`core.py:188`) lazily fetches baked terrain on
     first render and inlines the heightmap/texture as base64 data URLs
     into `self._assets`.
   - Each layer is serialised with `layer.to_dict()`.
   - `_validate_time_series()` (`core.py:286`) checks every per-row time
     array against the timeline length and raises early on a mismatch.
   - `render_html()` (`template.py:64`) packs everything into the `CONFIG`
     dict and stamps it into the HTML shell.
4. **`render_html` / `build_dist`** (`template.py`) glue the pieces:
   `CONFIG` becomes an inline `<script>` (or a fetched `config.json`),
   followed by the JS runtime, inside `base.html`.
5. **In the browser**, the config loader sets the globals `CONFIG`,
   `REGION`, `STYLE`, `LAYERS`, then `main.js` runs and builds the scene.

Key insight: **all per-row data transformation happens in Python at
authoring time; the JS receives ready-to-render rows.** The JS does
geometry, colour interpolation, and layout, but never reshapes your
input table.

---

## 4. The `CONFIG` contract

This is the interface. It is assembled in `template.py:64` (inline) and
`template.py:146` (dist), and consumed throughout `js/`.

```jsonc
{
  "region":  { "name": "Europe", "lon_min": -11, "lon_max": 32,
               "lat_min": 35, "lat_max": 71,
               "terrain_w": 48, "terrain_d": 40,
               "camera_distance": 40, "camera_phi": 0.28, ... },
  "style":   { "background": "#1a2a3a", "terrain_colors": {...}, ... },
  "layers":  [ { "type": "points", "rows": [...], "style": {...},
                 "magnitude": {...}, "color_map": {...}, ... }, ... ],
  "title":   "…", "subtitle": "…",
  "timestamps":     ["2024-01", "2024-02", ...],   // [] if no timeline
  "timeline_start": "end",                          // index | "end" | null
  "assets":  { "heightmap": "data:image/png;base64,…",  // or a URL in dist
               "texture":   "data:image/png;base64,…",
               "height_scale": 1.0,
               "water_depth": -0.15,
               "ocean_pedestal_depth": -0.10 }
}
```

The config loader (`template.py:18`, `template.py:29`) lifts three fields
to their own globals for convenience: `REGION = CONFIG.region`,
`STYLE = CONFIG.style`, `LAYERS = CONFIG.layers`. Everything else is read
off `CONFIG` directly.

### The canonical-key convention

Per-row dicts mix two naming styles, and the distinction matters when you
touch `layers.py` or `js/layers.js`:

- **camelCase canonical keys** — `timeVisible`, `timeValue`, `timeColor`,
  `timeAppearsAt`, `timeFadesAt`. The Python layer maps *your* source
  column into these fixed names (`layers.py:309`), so the JS can read
  them without knowing your column names.
- **user-named keys** — the static `value` column and any `color_by` /
  `time_color_by` / `tooltip_*` columns are stored under *your* column
  name, and the layer dict carries that name in a `*_field` entry (e.g.
  `value_field`, `color_by_field`). The JS looks the column up by that
  name (`js/layers.js:474`, `js/layers.js:364`).

So: fixed semantics → fixed key; arbitrary user column → stored by name +
a `_field` pointer. Keep this split when adding a feature.

---

## 5. The terrain pipeline

Terrain has two completely separate halves: a **producer** that runs
rarely (maintainers, or users baking custom regions) and a **consumer**
that runs on every `Map(region=...)`.

### Producer — `bake.py` (the `[prepare]` extra)

`bake_region()` (`bake.py:254`) takes either a preset `region=` or a
custom `bounds=` box and writes two PNGs:

- **heightmap.png** — 8-bit greyscale elevation from NOAA ETOPO1. The
  elevation is normalised to [0,1], then a **power curve** is applied
  (`np.power(norm, height_curve)`, `bake.py:364`) *before* quantising.
  `height_curve > 1` compresses lowlands so flat regions stay flat.
  Crucially, **the curve is baked into the PNG**, so the JS samples it
  linearly — no curve logic client-side.
- **texture.png** — an RGBA map drawn from Natural Earth vectors
  (`_render_coastlines`, `bake.py:129`): land polygons filled, coastlines
  outlined, optional national + subnational borders, and **lakes punched
  to alpha 0** so the water plane shows through. Sea is left at alpha 0
  for the same reason — see the `alphaTest` gotcha in §8.

`bake_all.py` (`scripts/bake_all.py`) drives `bake_region` over every
canonical (region × quality) pair with per-region tuning knobs
(`HEIGHT_KNOBS`, `SUBNATIONAL`, `BORDER_WIDTHS`, …), zips the output, and
prints a manifest fragment. Those knobs are *per-region by design* — the
codebase prefers a tuned constant per region over a universal formula.

### Consumer — `cache.py` + the manifest

On the first `Map(region=...)` render, `_ensure_terrain()` →
`fetch_terrain()` (`cache.py:133`):

1. Reads `data/terrain_manifest.json` (packaged in the wheel) for the
   `<region>-<quality>` entry: a Release asset URL + sha256s + the
   `height_scale`.
2. On cache hit (`~/.terramap/cache/terrain/<region>-<quality>/`, verified
   by sha256) it returns immediately and never touches the network.
3. On miss it stream-downloads the zip (stdlib `urllib`, no `requests`
   dependency in core), checks the zip sha, flat-extracts, re-verifies the
   PNG shas, and atomically renames the staging dir into place.

Two important fallbacks:

- `terrain="procedural"` skips the fetch entirely; the JS builds a noise
  mesh instead (§6).
- A **missing manifest entry** (the pre-release state — the shipped
  manifest still has `REPLACE_WITH_OWNER` URLs) prints a warning and falls
  back to procedural, so a fresh clone still renders something
  (`cache.py:178`).

The package version and the terrain `terrain-vN` tag are independent: you
can refresh terrain without cutting a package release.

---

## 6. The JavaScript runtime

Hand-written, dependency-light (just Three.js), and **deliberately
unbundled**. `template.py:10` lists the files; they are concatenated in
order, each in its own `<script>` tag, sharing a single global scope. No
modules, no build step.

### Load order and globals

```
vendor/three.min.js → vendor/GLTFLoader.js → helpers.js → terrain.js →
scene.js → layers.js → timeline.js → ui.js → main.js
```

Because there's no module system, files communicate through globals:
`CONFIG/REGION/STYLE/LAYERS` (from the loader), the shared math helpers in
`helpers.js`, and the central **`TM` registry** in `layers.js:5`.

`main.js` (`js/main.js:3`) is the entry IIFE. Its order is load-bearing:
init the timeline UI first (so the scrubber survives a downstream WebGL
failure), `await loadHeightmap()`, then `buildScene → buildTerrain →
buildGrid → renderAllLayers → initControls → setupUI`, then a
`requestAnimationFrame` loop that drives water bob, glow pulse, keyboard
pan, the timeline clock, and GLTF mixers.

### Coordinate system

One function defines the whole world-space mapping —
`geoToLocal(lon, lat)` (`js/terrain.js:38`):

```
nx = (lon - lon_min) / (lon_max - lon_min)   // 0..1 west→east
ny = (lat - lat_min) / (lat_max - lat_min)   // 0..1 south→north
x  =  (nx - 0.5) * terrain_w                  // +lon → +X
z  = -(ny - 0.5) * terrain_d                  // +lat → −Z  (north is −Z)
```

**North is −Z.** Remember this whenever you place geometry or rotate a
flat label (`js/layers.js:1036`). Heightmap sampling flips Y back
(`fy = (1 - ny) * (h - 1)`, `js/terrain.js:57`) because image row 0 is the
north edge.

`getTerrainY(wx, wz)` (`js/terrain.js:104`) is the inverse-ish lookup
every layer uses to sit geometry on the ground: it samples the heightmap
(bilinear) or the procedural function and clamps to ≥ 0.

### Terrain mesh

`buildTerrain` (`js/terrain.js:144`) builds a `PlaneGeometry` (default
600×500 segments), sets each vertex's Y from `computeHeight`, and colours
it one of two ways:

- **Baked texture present** → a `MeshStandardMaterial` with the texture
  and `alphaTest: 0.85` (the sea/coast gotcha, §8). Vertex colours are
  computed but unused.
- **No texture** (procedural) → vertex colours by elevation band.

Procedural fallback lives in the same file: per-continent land masks
(`europeMask`, `genericMask`) plus fBm noise (`helpers.js:26`) shape a
plausible-but-fake continent when no heightmap is available.

### The `TM` registry and instancing

`TM` (`js/layers.js:5`) is the runtime's shared state. The important
buckets:

- `instanceGroups` — every `THREE.InstancedMesh` plus a parallel `items[]`
  array of per-instance metadata (base position, time arrays, category,
  …). This is what the timeline and category filters mutate.
- `clickables` — raycast targets for tooltips (`ui.js`).
- `timed` / `timedVis` — non-instanced meshes (choropleth fills, labels)
  whose colour/visibility changes per timestep.
- `categoryFilters`, `currentStep`, `hideFadedMarkers`, `mixers`.

**Everything that can be is instanced.** `renderPoints` (`js/layers.js:425`)
groups rows by shape *kind*, builds each shape's geometry once via a
`SHAPE_BUILDERS` entry (`js/layers.js:313`), and emits one `InstancedMesh`
per shape "part" (composites like `Flag` have multiple parts — pole +
cloth). Thousands of markers cost a handful of draw calls.

The per-frame `updateInstances()` (`js/layers.js:61`) is the hot path: for
the current timeline step and active filters, it recomputes each
instance's matrix (visibility = scale-to-zero via `_zero`) and colour, and
flips `instanceMatrix.needsUpdate` only when something actually changed.
Hidden instances cost no draw time, which is why toggling thousands of
objects per timeline step is cheap.

### Layer renderers

`renderAllLayers` (`js/layers.js:1047`) dispatches by `layer.type`:

- **points** → `renderPoints`, which forks into:
  - `renderSingleGroup` — one instance per row (`Scale` magnitude or no
    magnitude). Scale maps a value to a target world-height and divides by
    the shape's natural height to get `scaleY`.
  - `renderStackGroup` — a ziggurat of N unit cubes per row (`Stack`
    magnitude); N = `round(value / value_per_unit)`, laid out in a
    `footprint_x × footprint_y` grid per layer.
  - `renderModelGroup` — instanced GLB/GLTF via `GLTFLoader`.
- **choropleth** → `renderChoropleth` — triangulates each GeoJSON polygon
  with `THREE.ShapeGeometry`, then re-targets every vertex onto the
  terrain surface (`js/layers.js:970`), shaded by `value`/`time_value`.
- **labels** → `renderLabels` — canvas-textured planes, billboard or
  laid flat on the map.

### Timeline and UI

`timeline.js` owns the scrubber and the play clock; on each step it sets
`TM.currentStep` and calls `updateInstances()` + `updateTimed()`.
`ui.js` builds the legend/filter panel from the layer configs and wires
pointer-move **raycasting** against `TM.clickables` for tooltips. Both are
driven entirely by `STYLE` for theming.

---

## 7. Output modes

`template.py` produces two shapes from the same `CONFIG`:

- **`to_html()` / inline** (`render_html`) — one self-contained file.
  `CONFIG` is an inline `<script>`; every JS file and every asset
  (heightmap, texture, GLB models) is embedded as text / base64. Opens
  with no server, no network. This is what `show()` and the Jupyter
  `_repr_html_` use.
- **`build()` / dist** (`build_dist`, `template.py:81`) — a deployable
  folder: `index.html`, a concatenated `terramap.js`, `data/config.json`
  (fetched at load), and `assets/` with the PNGs and any **externalised
  GLB models** (the inline base64 is written back out to `assets/*.glb`,
  `template.py:123`). For static hosting.

---

## 8. Design decisions and gotchas

Things that will bite you if you don't know them:

- **Sea is alpha 0 + `alphaTest: 0.85`** (`js/terrain.js:189`). The baked
  texture leaves ocean transparent so the separate water plane shows
  through. The high alphaTest is deliberate: bilinear filtering blends
  land (α 255) and sea (α 0) across the coast, and a low threshold would
  render those half-transparent fragments as a ~1-texel land halo.
- **Ocean pedestal vs water plane.** The terrain mesh dips to
  `ocean_pedestal_depth` (≈ −0.10) over sea; the water plane floats just
  below at `water_depth` (≈ −0.15). Both are per-region knobs
  (`regions.py`) overridable per `Map`. Get them backwards and the water
  vanishes under the pedestal.
- **Ocean threshold is pre-scale** (`_OCEAN_THRESHOLD = 0.005`,
  `js/terrain.js:77`). It compares the raw [0,1] heightmap sample, *not*
  the scaled height, so low-relief regions (UK, Germany) with a small
  `height_scale` don't get clipped into a mesa.
- **Instancing groups by shape *kind*, not exact shape**
  (`js/layers.js:450`). Two different `Cylinder` sizes in one
  `shape_map` collapse to the first one's parameters. Documented tradeoff;
  fine for the common case, surprising if you hit it.
- **Time-series length is validated in Python** (`core.py:286`), before
  the browser ever sees the data. A per-row `time*` array whose length ≠
  `len(timestamps)` raises at `to_html()` time with the offending row.
- **No build step, shared global scope.** A `const` collision between two
  JS files is a real risk. Keep additions namespaced under `TM` or
  clearly unique.

---

## 9. Making common changes

- **Add a shape.** Add a frozen dataclass in `shapes.py` (set `kind`,
  `supports`, and `to_dict()`), export it in `__init__.py`, and add a
  matching builder in `SHAPE_BUILDERS` (`js/layers.js:313`) that returns
  geometry "parts". Mirror the `supports` set with what the builder can
  actually scale.
- **Add a region.** Add an entry to `REGIONS` (`regions.py`) with bounds,
  `terrain_w/d`, camera params, and water knobs. To ship real terrain for
  it, add it to `bake_all.py`'s knob tables, re-bake, upload to a Release,
  and paste the manifest fragment. Until then it falls back to procedural.
- **Add a style.** Add an entry to `STYLES` (`styles.py`); it flows
  straight through `CONFIG.style` to the JS, which reads every field by
  name. No JS change needed for colour/light tweaks.
- **Add a layer type.** New `_BaseLayer` subclass in `layers.py` with a
  `to_dict()` carrying a unique `type`; a renderer in `js/layers.js`; a
  `case` in `renderAllLayers` (`js/layers.js:1047`); and legend handling in
  `ui.js` if it needs one.
- **Add a bin grid.** Subclass `Bin` in `binning.py` (implement `_cell_of`
  / `_centroid` / `_cell_size_deg` / `default_shape`, set the `grid` class
  attr), export it, and pick a cell `Shape`. `apply()` and the timeline
  wiring are inherited; rendering reuses the point path. Auto-fill sizing
  lives in `renderPoints` (`js/layers.js`): the bin reports the cell size
  in degrees and the region's linear projection converts it to world units
  — so resolution drives cell size, the region only supplies scale.
- **Verify it.** There is no test suite. The loop is: edit → run an
  example → open the HTML in a browser. Always do this before claiming a
  change works.

To regenerate and publish the pre-baked terrain assets, follow the
workflow in the `scripts/bake_all.py` module docstring — it's the
authoritative step-by-step.
