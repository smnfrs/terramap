# Examples

Two demos that exercise the TerraMap surface. Each lives in its own
folder with the entry-point script, any data loaders it needs, and a
``requirements.txt`` listing dependencies beyond plain ``pip install
terramap``.

The folder layout reflects a deliberate split: the ``terramap`` package
itself stays small and only owns general rendering / bake surface;
example-specific data plumbing lives next to the example that uses it.

Output HTMLs land in each example's ``output/`` (gitignored).

## 1. ``world_carbon/`` — preset + time series

Cumulative CO₂ emissions per country, 1850 → present, on the world
map. Each country's marker grows as cumulative emissions accumulate;
scrubbing the timeline plays the curve. Demonstrates the world preset,
joining external tabular data with Natural Earth label points, and a
per-row time series (``PointLayer(time_value=...)``) driving the timeline.

```bash
pip install -e .                                       # from repo root
pip install -r examples/world_carbon/requirements.txt
python examples/world_carbon/world_carbon.py
```

First run fetches a ~14 MB OWID CSV into ``~/.terramap/cache/gcb/`` and
a ~5 MB Natural Earth shapefile into ``~/.terramap/cache/``.

### Data sources

| Source | Use | Licence |
|---|---|---|
| [Our World in Data CO₂ dataset](https://github.com/owid/co2-data) (mirrors the Global Carbon Budget) | Annual + cumulative territorial CO₂ per country | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) — cite Friedlingstein et al. and OWID |
| Natural Earth 50m countries | Country label-point centroids | Public domain |

For the canonical workbook source (no OWID intermediary), download the
GCB Excel workbook from https://globalcarbonbudget.org into
``~/.terramap/cache/gcb/`` and swap ``load_emissions_owid()`` for
``load_emissions()`` in ``world_carbon.py``.

## 2. ``custom_japan/`` — bake your own

Copyable starter for any geographic bounding box. Demonstrates
``bake_region(bounds=...)`` and ``Map.from_bake()``. No data layer —
just terrain — so the file stays short and the lesson stays clear.

```bash
pip install -e ".[prepare]"                            # from repo root
python examples/custom_japan/custom_japan.py
```

First run downloads ETOPO1 (~1 GB) and Natural Earth coastlines (~5 MB)
into ``~/.terramap/cache/``. Change the ``bounds`` tuple to bake
anywhere else.

### Data sources

| Source | Use | Licence |
|---|---|---|
| ETOPO1 (NOAA) | Bedrock elevation | Public domain |
| Natural Earth 10m coastlines + boundary lines | Texture overlay | Public domain |
