"""
Country centroid lookup from Natural Earth label points.

Natural Earth's ``ne_50m_admin_0_countries`` shapefile has ``LABEL_X`` /
``LABEL_Y`` columns — cartographically-tuned label positions that read
better than geometric centroids for visualisation (the US label point is
near St. Louis, not central Kansas; Russia is on Moscow, not somewhere in
Siberia).
"""
from __future__ import annotations
import urllib.request
from pathlib import Path
from typing import Dict, Tuple

_CACHE_DIR = Path.home() / ".terramap" / "cache"
_NE_URL = (
    "https://naciscdn.org/naturalearth/50m/cultural/"
    "ne_50m_admin_0_countries.zip"
)


def load_centroids() -> Dict[str, Tuple[float, float]]:
    """
    Return ``{country_name: (lon, lat)}`` keyed on Natural Earth ``NAME_EN``
    (English country name, ISO-3166 aligned).

    Downloads the Natural Earth countries shapefile on first call (~5 MB).
    Requires ``geopandas`` (see ``requirements.txt``).
    """
    import geopandas as gpd

    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = _CACHE_DIR / "ne_50m_admin_0_countries.zip"
    if not cache.exists():
        urllib.request.urlretrieve(_NE_URL, cache)

    df = gpd.read_file(f"zip://{cache}")

    out: Dict[str, Tuple[float, float]] = {}
    for _, row in df.iterrows():
        name = (
            row.get("NAME_EN")
            or row.get("NAME")
            or row.get("ADMIN")
        )
        lon = row.get("LABEL_X")
        lat = row.get("LABEL_Y")
        if name and lon is not None and lat is not None:
            out[name] = (float(lon), float(lat))
    return out
