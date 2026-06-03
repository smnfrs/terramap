"""
Global Carbon Budget — annual territorial CO₂ emissions per country.

Two entry points:

- ``load_emissions_owid()`` — auto-fetches Our World in Data's mirror of
  the Global Carbon Budget (CSV, CC BY 4.0). Recommended for running the
  example out of the box.
- ``load_emissions()`` — reads the official GCB Excel workbook. The GCB
  workbook URL changes year-to-year, so this path does not auto-fetch:
  download the latest workbook from https://globalcarbonbudget.org and
  place it at ``~/.terramap/cache/gcb/Global_Carbon_Budget_<year>.xlsx``.

Both return the same long DataFrame schema. The OWID path is faster, lighter,
and uses already-cumulated columns; the workbook path is useful if you want
the canonical citation chain (Friedlingstein et al.) instead of OWID's
re-publishing of the same numbers.

Licence (data): Friedlingstein et al., CC BY 4.0. OWID's compilation is also
CC BY 4.0. Cite the corresponding year's GCB paper in any derivative work —
see ``examples/README.md``.
"""
from __future__ import annotations
import urllib.request
from pathlib import Path
from typing import Optional


_CACHE_DIR = Path.home() / ".terramap" / "cache" / "gcb"

_OWID_URL = "https://raw.githubusercontent.com/owid/co2-data/master/owid-co2-data.csv"
_OWID_CACHE = _CACHE_DIR / "owid-co2-data.csv"

# MtC → MtCO₂ conversion: ratio of molar masses (44 / 12).
_C_TO_CO2 = 3.664


def load_emissions_owid(
    *,
    refresh: bool = False,
    drop_aggregates: bool = True,
):
    """
    Return the long emissions DataFrame using Our World in Data's CO₂ mirror.

    Parameters
    ----------
    refresh : bool
        Force a re-download even if the CSV is already cached.
    drop_aggregates : bool
        Drop rows for regional/world aggregates (``"World"``, ``"Africa"``,
        ``"European Union (27)"``, …) so only individual countries remain.
        Identified by missing ``iso_code`` or codes starting with ``OWID_``.

    Returns
    -------
    pandas.DataFrame
        Columns: ``country`` (str), ``year`` (int), ``emissions_mtco2``
        (float, annual), ``cumulative_emissions_gtco2`` (float),
        ``population`` (float, may be NaN for some country/year combos).

        OWID's ``co2`` column is already in MtCO₂; ``cumulative_co2`` is
        already cumulative — both are converted directly without GCB's
        MtC→MtCO₂ multiplication.
    """
    import pandas as pd

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if refresh or not _OWID_CACHE.exists():
        urllib.request.urlretrieve(_OWID_URL, _OWID_CACHE)

    df = pd.read_csv(
        _OWID_CACHE,
        usecols=["country", "year", "iso_code", "co2", "cumulative_co2", "population"],
    )
    if drop_aggregates:
        df = df[df["iso_code"].notna() & ~df["iso_code"].str.startswith("OWID_", na=False)]
    df = df.dropna(subset=["co2", "cumulative_co2"])
    df = df.rename(columns={"co2": "emissions_mtco2"})
    df["cumulative_emissions_gtco2"] = df["cumulative_co2"] / 1000.0
    df["year"] = df["year"].astype(int)
    df["country"] = df["country"].astype(str).str.strip()
    df = df.sort_values(["country", "year"]).reset_index(drop=True)
    return df[[
        "country", "year", "emissions_mtco2",
        "cumulative_emissions_gtco2", "population",
    ]]


def load_emissions(
    workbook_path: Optional[str] = None,
    sheet_name: str = "Territorial Emissions",
    skiprows: int = 11,
):
    """
    Return a long DataFrame of territorial emissions per (country, year).

    Parameters
    ----------
    workbook_path : str, optional
        Path to a Global Carbon Budget Excel workbook. If omitted, looks
        for the newest ``Global_Carbon_Budget*.xlsx`` under
        ``~/.terramap/cache/gcb/``.
    sheet_name : str
        Sheet inside the workbook containing the country × year matrix.
        GCB workbooks have been stable on ``"Territorial Emissions"``
        through the 2020–2024 releases; pass a different name if a future
        release reshapes the workbook.
    skiprows : int
        Rows of preamble above the header. ``11`` works for 2020+ releases.

    Returns
    -------
    pandas.DataFrame
        Columns: ``country`` (str), ``year`` (int), ``emissions_mtco2``
        (float), ``cumulative_emissions_gtco2`` (float).
    """
    import pandas as pd

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if workbook_path is None:
        candidates = sorted(_CACHE_DIR.glob("Global_Carbon_Budget*.xlsx"))
        if not candidates:
            raise FileNotFoundError(
                f"No Global Carbon Budget workbook found at {_CACHE_DIR}/.\n"
                "Download the latest annual release from "
                "https://globalcarbonbudget.org and save it as e.g.:\n"
                f"  {_CACHE_DIR}/Global_Carbon_Budget_2024.xlsx\n"
                "Licence: CC BY 4.0 (Friedlingstein et al., updated annually)."
            )
        workbook_path = str(candidates[-1])

    df = pd.read_excel(workbook_path, sheet_name=sheet_name, skiprows=skiprows)
    df.columns = [str(c).strip() for c in df.columns]
    df = df.rename(columns={df.columns[0]: "year"})

    long = df.melt(id_vars="year", var_name="country", value_name="emissions_mtc")
    long["emissions_mtc"] = pd.to_numeric(long["emissions_mtc"], errors="coerce")
    long = long.dropna(subset=["emissions_mtc"])
    long["emissions_mtco2"] = long["emissions_mtc"] * _C_TO_CO2
    long["year"] = pd.to_numeric(long["year"], errors="coerce").astype("Int64")
    long = long.dropna(subset=["year"])
    long["country"] = long["country"].astype(str).str.strip()
    long = long.sort_values(["country", "year"]).reset_index(drop=True)

    long["cumulative_emissions_gtco2"] = (
        long.groupby("country")["emissions_mtco2"].cumsum() / 1000.0
    )
    return long[
        ["country", "year", "emissions_mtco2", "cumulative_emissions_gtco2"]
    ]
