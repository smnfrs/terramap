"""
World: cumulative territorial CO₂ emissions per country, 1850 → present.

Each country's marker grows as cumulative emissions accumulate over time.
Timeline scrubs years 1850–2024. The visual story: UK + Western Europe
dominant early; US overtakes after 1900 and plateaus; China sharp from
2000; India rising through the 2020s.

Required setup (from the repo root):
  - ``pip install -e .``                                  # core terramap
  - ``pip install -r examples/world_carbon/requirements.txt``  # demo data deps

Data source: Our World in Data's CO₂ mirror of the Global Carbon Budget
(auto-fetched on first run, ~14 MB CSV cached at
``~/.terramap/cache/gcb/owid-co2-data.csv``). Both OWID and the underlying
GCB are CC BY 4.0; cite Friedlingstein et al. in any derivative work.

Output:
  - ``examples/world_carbon/output/world_carbon.html`` (self-contained)
  - ``examples/world_carbon/output/world_carbon_dist/`` (deployable folder)
"""
from __future__ import annotations
from pathlib import Path

import pandas as pd

from terramap import Box, Map, PointLayer, Stack
from carbon import load_emissions_owid
from centroids import load_centroids


_OUT_DIR = Path(__file__).parent / "output"


# OWID country names that don't match Natural Earth's NAME_EN. Curated by
# inspecting the drop list — unmapped countries are dropped silently with a
# count, so re-run after editing this if you adjust the demo.
_COUNTRY_ALIASES = {
    # Major emitters / G20
    "United States":            "United States of America",
    "China":                    "People's Republic of China",
    "Russia":                   "Russia",
    "South Korea":              "South Korea",
    "Czechia":                  "Czech Republic",
    # Africa
    "Democratic Republic of Congo": "Democratic Republic of the Congo",
    "Congo":                    "Republic of the Congo",
    "Cote d'Ivoire":            "Ivory Coast",
    "Gambia":                   "The Gambia",
    "Cape Verde":               "Cape Verde",
    # Other
    "Bahamas":                  "The Bahamas",
    "Micronesia (country)":     "Federated States of Micronesia",
    "Timor":                    "East Timor",
}


def _join_centroids(emissions: pd.DataFrame, centroids: dict) -> pd.DataFrame:
    """Attach (lon, lat) from Natural Earth label points to each emissions row."""
    name = emissions["country"].astype(str).str.strip()
    canon = name.replace(_COUNTRY_ALIASES)
    lon = canon.map(lambda n: centroids.get(n, (None, None))[0])
    lat = canon.map(lambda n: centroids.get(n, (None, None))[1])
    matched = emissions.assign(lon=lon, lat=lat, canon=canon).dropna(subset=["lon", "lat"])
    dropped = sorted(set(name) - set(matched["country"]))
    if dropped:
        print(f"  Dropped {len(dropped)} country names with no centroid match:")
        print("    " + ", ".join(dropped[:12]) + (" …" if len(dropped) > 12 else ""))
    return matched


def _shape_for_timeline(matched: pd.DataFrame, year_start: int, year_end: int):
    """
    Pivot to one row per country with parallel time series:
      - ``time_height`` — cumulative emissions per year (GtCO₂)
      - ``time_per_capita`` — cumulative emissions ÷ population for that year
        (tCO₂/person — uses *that year's* population, so the per-capita number
        reflects the per-person burden at the time, not today's spread)
      - ``time_per_capita_label`` — formatted strings for tooltips
    """
    in_range = matched[(matched["year"] >= year_start) & (matched["year"] <= year_end)]
    years = range(year_start, year_end + 1)

    emissions_pivot = in_range.pivot_table(
        index="country", columns="year",
        values="cumulative_emissions_gtco2", aggfunc="last",
    ).reindex(columns=years).ffill(axis=1).fillna(0.0)

    population_pivot = in_range.pivot_table(
        index="country", columns="year",
        values="population", aggfunc="last",
    ).reindex(columns=years).ffill(axis=1).bfill(axis=1)

    coords = matched.groupby("country")[["lon", "lat"]].first()

    rows = []
    for country, em_series in emissions_pivot.iterrows():
        if country not in coords.index:
            continue
        lon, lat = coords.loc[country, "lon"], coords.loc[country, "lat"]
        final = float(em_series.iloc[-1])
        if final <= 0:
            continue
        pop_series = population_pivot.loc[country] if country in population_pivot.index else None

        time_pc, time_pc_label = [], []
        for y, em in zip(years, em_series):
            pop = float(pop_series.get(y, 0.0)) if pop_series is not None else 0.0
            if em > 0 and pop > 0:
                pc = em * 1e9 / pop   # GtCO₂ → tCO₂, / persons
                time_pc.append(round(pc, 1))
                time_pc_label.append(f"{pc:,.0f} tCO₂/person")
            else:
                time_pc.append(0.0)
                time_pc_label.append("n/a")

        rows.append({
            "lon": float(lon), "lat": float(lat),
            "country": country,
            "final_gtco2": final,
            "time_height": [round(float(v), 3) for v in em_series.tolist()],
            "time_per_capita": time_pc,
            "time_per_capita_label": time_pc_label,
            "category": "carbon",
        })
    return pd.DataFrame(rows), [str(y) for y in years]


def main():
    _OUT_DIR.mkdir(parents=True, exist_ok=True)

    emissions = load_emissions_owid()
    centroids = load_centroids()
    matched = _join_centroids(emissions, centroids)

    year_start = 1850
    year_end = int(matched["year"].max())
    rows, timestamps = _shape_for_timeline(matched, year_start, year_end)
    print(
        f"Plotting {len(rows)} countries across {year_end - year_start + 1} years "
        f"({year_start}–{year_end})."
    )

    m = Map(
        region="world",
        style="strategy-dark",
        terrain="high",
        title="Cumulative CO₂ Emissions",
        subtitle=f"Global Carbon Budget · territorial, {year_start}–{year_end}",
        timestamps=timestamps,
        timeline_start="end",          # land on full stacks, scrub back for history
    )
    m.add_layer(PointLayer(
        rows, lon="lon", lat="lat",
        style=Box(width=0.5),
        magnitude=Stack(value_per_unit=2.0, footprint=3),
        label="country",
        time_value="time_height",               # cumulative GtCO₂ per year
        time_color_by="time_per_capita",        # per-year cumulative ÷ pop
        color_scale="reds",                     # light → dark = low → high
        legend_label="tCO₂ per person (year)",
        tooltip=["time_per_capita_label"],
        unit=" GtCO₂", prefix="",
        show_flags=False,
    ))

    out_html = _OUT_DIR / "world_carbon.html"
    m.to_html(out_html)
    print(f"Wrote {out_html} ({out_html.stat().st_size // 1024} KB)")

    out_dir = _OUT_DIR / "world_carbon_dist"
    m.build(out_dir)
    total = sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file())
    print(f"Built {out_dir}/ ({total // 1024} KB)")


if __name__ == "__main__":
    main()
