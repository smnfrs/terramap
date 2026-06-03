"""
Layer types for TerraMap visualisations.

Four layers share a vocabulary (``value``, ``color_by``, ``vmin``/``vmax``,
``log_scale``, ``time_*``, ``legend_label``):

* ``PointLayer`` — instanced shapes at (lon, lat). Pair a ``Shape`` with a
  ``Magnitude`` to encode a numeric column as size. Supports multi-channel
  encoding: ``value`` drives magnitude, ``color_by`` drives a gradient,
  ``shape_by`` drives shape variety, all at once. Pass ``bin=HexBin(...)``
  / ``SquareBin(...)`` to aggregate raw points into a spatial grid first.
* ``ChoroplethLayer`` — region-fill polygons shaded by a per-region value.
* ``LabelLayer`` — text labels over terrain.

All three can carry per-step time-series columns via ``time_*`` kwargs;
``Map(timestamps=...)`` drives the scrubber.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .binning import Bin
from .magnitude import Magnitude
from .shapes import Dot, Diamond, Shape, Square, Triangle


def _resolve_data(
    data: Any, lon: str, lat: str, fields: Dict[str, Optional[str]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    # pandas DataFrame
    try:
        import pandas as pd
        if isinstance(data, pd.DataFrame):
            for _, row in data.iterrows():
                entry: Dict[str, Any] = {"lon": float(row[lon]), "lat": float(row[lat])}
                for canon, col in fields.items():
                    if col is not None and col in row.index:
                        val = row[col]
                        if hasattr(val, "item"):
                            val = val.item()
                        elif hasattr(val, "tolist"):
                            val = val.tolist()
                        entry[canon] = val
                rows.append(entry)
            return rows
    except ImportError:
        pass

    # list of dicts
    if isinstance(data, (list, tuple)) and len(data) > 0 and isinstance(data[0], dict):
        for d in data:
            entry = {"lon": float(d[lon]), "lat": float(d[lat])}
            for canon, col in fields.items():
                if col is not None and col in d:
                    entry[canon] = d[col]
            rows.append(entry)
        return rows

    raise TypeError(f"data must be a DataFrame or list of dicts, got {type(data).__name__}")


def _resolve_rows(data: Any, fields: Dict[str, Optional[str]]) -> List[Dict[str, Any]]:
    """Pull named columns into per-row dicts, no lon/lat requirement."""
    rows: List[Dict[str, Any]] = []

    try:
        import pandas as pd
        if isinstance(data, pd.DataFrame):
            for _, row in data.iterrows():
                entry: Dict[str, Any] = {}
                for canon, col in fields.items():
                    if col is not None and col in row.index:
                        val = row[col]
                        if hasattr(val, "item"):
                            val = val.item()
                        elif hasattr(val, "tolist"):
                            val = val.tolist()
                        entry[canon] = val
                rows.append(entry)
            return rows
    except ImportError:
        pass

    if isinstance(data, (list, tuple)) and len(data) > 0 and isinstance(data[0], dict):
        for d in data:
            entry = {}
            for canon, col in fields.items():
                if col is not None and col in d:
                    entry[canon] = d[col]
            rows.append(entry)
        return rows

    raise TypeError(f"data must be a DataFrame or list of dicts, got {type(data).__name__}")


DEFAULT_COLOR_MAPS = {
    "RdYlGn_r": ["#1a9850", "#91cf60", "#d9ef8b", "#fee08b", "#fc8d59", "#d73027"],
    "RdYlGn":   ["#d73027", "#fc8d59", "#fee08b", "#d9ef8b", "#91cf60", "#1a9850"],
    "viridis":  ["#440154", "#31688e", "#35b779", "#fde725"],
    "plasma":   ["#0d0887", "#7e03a8", "#cc4778", "#f89540", "#f0f921"],
    "blues":    ["#08306b", "#2171b5", "#6baed6", "#c6dbef"],
    # ColorBrewer convention: light → dark for sequential palettes
    # ("more = darker"). Reverse with the _r variants if needed.
    "reds":     ["#fcbba1", "#fb6a4a", "#cb181d", "#67000d"],
    "reds_r":   ["#67000d", "#cb181d", "#fb6a4a", "#fcbba1"],
}


# Default categorical palette for ``category`` without explicit ``color_map``.
# Matches the JS-side DEFAULT_COLORS so legend swatches and rendered colours
# agree without needing to round-trip through the JS auto-mapper.
_DEFAULT_CATEGORY_COLORS = [
    "#f5c542", "#4ecdc4", "#666666", "#8bc34a", "#ff7043",
    "#ab47bc", "#29b6f6", "#ef5350", "#26a69a", "#ffa726",
]


class _BaseLayer:
    layer_type: str = "base"
    def to_dict(self) -> Dict[str, Any]:
        raise NotImplementedError


def _exactly_one_or_none(*pairs):
    """Return the (name, value) where value is non-None — or None if all None.
    Raise if more than one is set."""
    set_pairs = [(n, v) for n, v in pairs if v is not None]
    if len(set_pairs) > 1:
        names = ", ".join(n for n, _ in set_pairs)
        raise ValueError(f"Pass at most one of: {names}")
    return set_pairs[0] if set_pairs else (None, None)


class PointLayer(_BaseLayer):
    """
    Instanced shapes at geographic coordinates.

    A ``PointLayer`` combines a ``Shape`` (geometry), a ``Magnitude``
    (size encoding), and colour kwargs (uniform, categorical, or
    gradient). Multi-channel encoding is intentional: ``value`` may drive
    magnitude, ``color_by`` may drive a gradient, and ``shape_by`` may
    drive shape variety, all on the same layer.

    Parameters
    ----------
    data : DataFrame or list[dict]
        One row per point. Each row needs ``lon`` and ``lat`` columns
        (configurable via the ``lon``/``lat`` kwargs).
    bin : Bin, optional
        ``HexBin(...)`` / ``SquareBin(...)``. Aggregates the raw points
        into one row per grid cell (optionally per timestep) before the
        rest of the layer is built; ``value`` / ``color_by`` /
        ``time_value`` then reference the bin's output column (``"count"``
        by default). ``style`` defaults to the bin's cell shape, auto-sized
        to fill each cell. Read the aligned step order off
        ``layer.bin_timestamps`` and pass it to ``Map(timestamps=...)``.
    value : str, optional
        Numeric column. Drives ``magnitude``; also feeds colour when
        ``color_by`` is omitted.
    style : Shape, optional
        Default shape for rows without ``shape_by``. Defaults to ``Dot()``.
    magnitude : Magnitude, optional
        ``Scale(...)`` or ``Stack(...)``. ``None`` means render the shape
        at its declared dimensions and use ``value`` only for colour.
    shape_by : str, optional
        Categorical column. Each distinct value picks a shape from
        ``shape_map``.
    shape_map : dict, optional
        ``{category: Shape}``. If omitted with ``shape_by``, the default
        cycle ``[Dot, Square, Triangle, Diamond]`` is used.
    color : str, optional
        Single hex colour applied to every row. Mutually exclusive with
        ``category`` and ``color_by``.
    category : str, optional
        Categorical colour column. Mapped via ``color_map``.
    color_by : str, optional
        Numeric colour column. Mapped through ``color_scale`` /
        ``vmin``/``vmax``.
    color_map : dict, optional
        ``{category: hex}`` for ``category``. Defaults to an auto-cycling
        palette.
    color_scale : str, optional
        Palette name for ``color_by`` (e.g. ``"reds"``). Default
        ``"viridis"``.
    vmin, vmax : float, optional
        Clamps for ``color_by``. Derived from data if omitted.
    log_scale : bool
        Log-transform ``color_by`` before mapping.
    label : str, optional
        Column to render as a flag above each shape (when ``show_flags``).
    tooltip : str or list[str], optional
        Extra columns to surface in the hover tooltip.
    legend_label : str, optional
        Heading for the gradient legend bar.
    unit, prefix : str
        Decoration for tooltip values.
    show_flags : bool
        Render labelled flags above each shape (default True). Set False
        for dense layers.

    Time-series parameters
    ----------------------
    time_value : str, optional
        Per-step values; drives magnitude over the timeline.
    time_visible : str, optional
        Per-step booleans; drives visibility.
    time_appears_at : str, optional
        Integer per row; row is hidden before this step and visible from
        it onward. Compact alternative to ``time_visible``.
    time_fades_at : str, optional
        Integer per row; colour flips to ``faded_color`` at this step.
    faded_color : str, optional
        Hex colour applied from ``time_fades_at`` onwards.
    time_color : str, optional
        Pre-computed per-step hex strings per row.
    time_color_by : str, optional
        Per-step numeric values; mapped through ``color_scale`` /
        ``vmin``/``vmax`` for animated gradients.
    """
    layer_type = "points"

    def __init__(
        self, data, lon: str = "lon", lat: str = "lat", *,
        bin: Optional["Bin"] = None,
        value: Optional[str] = None,
        style: Optional[Shape] = None,
        magnitude: Optional[Magnitude] = None,
        shape_by: Optional[str] = None,
        shape_map: Optional[Dict[Any, Shape]] = None,
        color: Optional[str] = None,
        category: Optional[str] = None,
        color_by: Optional[str] = None,
        color_map: Optional[Dict[Any, str]] = None,
        color_scale: str = "viridis",
        vmin: Optional[float] = None,
        vmax: Optional[float] = None,
        log_scale: bool = False,
        label: Optional[str] = None,
        tooltip: Optional[Union[str, List[str]]] = None,
        legend_label: Optional[str] = None,
        unit: str = "",
        prefix: str = "",
        show_flags: bool = True,
        time_value: Optional[str] = None,
        time_visible: Optional[str] = None,
        time_appears_at: Optional[str] = None,
        time_fades_at: Optional[str] = None,
        faded_color: Optional[str] = None,
        time_color: Optional[str] = None,
        time_color_by: Optional[str] = None,
    ):
        # ── Spatial binning ──────────────────────────────────────────
        # A Bin is a non-visual transform: aggregate raw points into one
        # row per grid cell (optionally per timestep), then run the rest
        # of __init__ on those cell rows. value=/color_by=/time_value=
        # then reference the bin's `out` column like any other column.
        self._bin = bin
        self.bin_timestamps = None
        self._bin_autosize = False
        if bin is not None:
            cell_rows, self.bin_timestamps = bin.apply(data, lon, lat)
            data, lon, lat = cell_rows, "lon", "lat"
            if style is None and shape_by is None:
                style = bin.default_shape()
                self._bin_autosize = True  # JS fills the cell at render time

        # ── Validation ───────────────────────────────────────────────
        _exactly_one_or_none(
            ("color", color), ("category", category), ("color_by", color_by),
        )
        _exactly_one_or_none(
            ("value", value), ("time_value", time_value),
        )
        if style is not None and shape_by is not None:
            raise ValueError("Pass at most one of: style, shape_by")

        style = style if style is not None else Dot()

        if magnitude is not None:
            if value is None and time_value is None:
                raise ValueError(
                    "magnitude requires value= or time_value="
                )
            if magnitude.kind not in style.supports:
                raise ValueError(
                    f"Shape {type(style).__name__} does not support magnitude "
                    f"{type(magnitude).__name__}; accepts: {sorted(style.supports)}"
                )

        # ── Shape map / colour map defaults ─────────────────────────
        if shape_by is not None:
            if shape_map is None:
                # Cycle through the flat aliases — matplotlib-style. The
                # actual cycle is built lazily once we know the categories.
                shape_cycle = [Dot(), Square(), Triangle(), Diamond()]
                categories = self._distinct_values(data, shape_by)
                shape_map = {
                    cat: shape_cycle[i % len(shape_cycle)]
                    for i, cat in enumerate(categories)
                }
            else:
                for k, v in shape_map.items():
                    if not isinstance(v, Shape):
                        raise TypeError(
                            f"shape_map[{k!r}] must be a Shape, got "
                            f"{type(v).__name__}"
                        )
                # Validate every shape in the map against magnitude.
                if magnitude is not None:
                    for k, s in shape_map.items():
                        if magnitude.kind not in s.supports:
                            raise ValueError(
                                f"Shape {type(s).__name__} (shape_map[{k!r}]) "
                                f"does not support magnitude "
                                f"{type(magnitude).__name__}"
                            )

        if category is not None and color_map is None:
            categories = self._distinct_values(data, category)
            color_map = {
                cat: _DEFAULT_CATEGORY_COLORS[i % len(_DEFAULT_CATEGORY_COLORS)]
                for i, cat in enumerate(categories)
            }

        # ── Row materialisation ─────────────────────────────────────
        # Field map: canonical row key → source column name. Keys consumed
        # by JS are in camelCase (timeVisible, timeValue, …); the value
        # column is stored under its source name so layer-wide gradient
        # logic can look it up by name.
        fields: Dict[str, Optional[str]] = {
            "label": label,
            "_shape_key": shape_by,
            "_color_key": category,
            "timeVisible": time_visible,
            "timeValue": time_value,
            "timeAppearsAt": time_appears_at,
            "timeFadesAt": time_fades_at,
            "timeColor": time_color,
        }
        if value is not None:
            fields[value] = value
        if color_by is not None:
            fields[color_by] = color_by
        if time_color_by is not None:
            fields[time_color_by] = time_color_by
        if tooltip:
            for t in ([tooltip] if isinstance(tooltip, str) else tooltip):
                fields[f"tooltip_{t}"] = t

        self._rows = _resolve_data(data, lon, lat, fields)

        # ── Stash for to_dict ───────────────────────────────────────
        self._style = style
        self._magnitude = magnitude
        self._shape_by = shape_by
        self._shape_map = shape_map
        self._static_color = color
        self._category_field = category
        self._color_by_field = color_by
        self._color_map = color_map
        self._color_scale = color_scale
        self._vmin = vmin
        self._vmax = vmax
        self._log_scale = log_scale
        self._value_field = value
        self._time_value_field = time_value
        self._time_color_by_field = time_color_by
        self._faded_color = faded_color
        self._legend_label = legend_label or color_by or category or value or ""
        self._unit = unit
        self._prefix = prefix
        self._show_flags = show_flags

    @staticmethod
    def _distinct_values(data, column: str) -> List[Any]:
        """Stable-ordered list of distinct non-null values in ``column``."""
        seen: List[Any] = []
        seen_set = set()
        try:
            import pandas as pd
            if isinstance(data, pd.DataFrame):
                for v in data[column]:
                    if v is None or (isinstance(v, float) and v != v):
                        continue
                    if v not in seen_set:
                        seen.append(v)
                        seen_set.add(v)
                return seen
        except ImportError:
            pass
        if isinstance(data, (list, tuple)):
            for d in data:
                v = d.get(column) if isinstance(d, dict) else None
                if v is None:
                    continue
                if v not in seen_set:
                    seen.append(v)
                    seen_set.add(v)
        return seen

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.layer_type,
            "rows": self._rows,
            "style": self._style.to_dict(),
            "magnitude": self._magnitude.to_dict() if self._magnitude else None,
            "shape_by_field": self._shape_by,
            "shape_map": (
                {k: s.to_dict() for k, s in self._shape_map.items()}
                if self._shape_map else None
            ),
            "static_color": self._static_color,
            "category_field": self._category_field,
            "color_by_field": self._color_by_field,
            "color_map": self._color_map,
            "color_scale": self._color_scale,
            "color_stops": DEFAULT_COLOR_MAPS.get(
                self._color_scale, DEFAULT_COLOR_MAPS["viridis"]
            ),
            "vmin": self._vmin,
            "vmax": self._vmax,
            "log_scale": self._log_scale,
            "value_field": self._value_field,
            "time_value_field": self._time_value_field,
            "time_color_by_field": self._time_color_by_field,
            "faded_color": self._faded_color,
            "legend_label": self._legend_label,
            "unit": self._unit,
            "prefix": self._prefix,
            "show_flags": self._show_flags,
            "bin": self._bin_dict(),
        }

    def _bin_dict(self) -> Optional[Dict[str, Any]]:
        """Cell geometry the JS runtime needs to size shapes to fill cells."""
        if self._bin is None:
            return None
        w_deg, h_deg = self._bin._cell_size_deg()
        return {
            "grid": self._bin.grid,
            "cell_w_deg": w_deg,
            "cell_h_deg": h_deg,
            "autosize": self._bin_autosize,
        }


class LabelLayer(_BaseLayer):
    """
    Text labels positioned over terrain.

    Parameters
    ----------
    flat : bool
        When ``True``, the label plane is laid flat on the terrain plane
        (rotated -90° on X) so text appears written onto the map. Default
        ``False`` keeps the historical behaviour: vertical billboards that
        float at ``offset_y`` above the terrain.
    time_visible : str, optional
        Per-row column of per-step booleans driving visibility along the
        timeline.
    """
    layer_type = "labels"

    def __init__(self, data, lon="lon", lat="lat",
                 text="text", color="#ffffff",
                 font_size=24, offset_y=2.0, flat=False,
                 time_visible: Optional[str] = None):
        fields = {"text": text, "timeVisible": time_visible}
        self._rows = _resolve_data(data, lon, lat, fields)
        self._color = color
        self._font_size = font_size
        self._offset_y = offset_y
        self._flat = flat

    def to_dict(self):
        return {
            "type": self.layer_type, "rows": self._rows,
            "color": self._color, "font_size": self._font_size,
            "offset_y": self._offset_y,
            "flat": self._flat,
        }


class ChoroplethLayer(_BaseLayer):
    """
    Region-fill polygons over terrain, shaded by a per-region value.

    Either ``value`` (one number per region) or ``time_value`` (one list of
    numbers per region, aligned to ``Map(timestamps=...)``) must be set —
    not both. Numbers are mapped to ``color_scale`` via ``vmin``/``vmax``;
    with ``log_scale=True`` the mapping uses ``log10(v)`` against
    ``log10(vmin)`` / ``log10(vmax)`` and non-positive values fall through
    to ``missing_color``.

    Parameters
    ----------
    data : DataFrame or list[dict]
        One row per region. Each row needs ``region_id`` and either ``value``
        or ``time_value``.
    geojson : dict | str | Path | GeoDataFrame
        Polygon source. A path is read at construction (resolved against CWD).
        A GeoDataFrame is consumed via ``__geo_interface__``.
    region_id : str
        Column in ``data`` holding the region identifier.
    id_field : str
        Property in each GeoJSON feature holding the matching identifier.
        Matching prefers ``feature.properties[id_field]`` and falls back to
        the RFC 7946 top-level ``feature.id``. The property wins because
        geopandas' ``__geo_interface__`` stamps ``feature.id`` with the row
        index, which would otherwise shadow the real key.
    value : str, optional
        Column in ``data`` for the static colour driver.
    time_value : str, optional
        Column in ``data`` whose values are lists of floats — one per
        timestamp.
    color_scale : str
        Key in ``DEFAULT_COLOR_MAPS`` (default ``"reds"``).
    color_stops : list[str], optional
        Explicit ``[hex, hex, ...]`` palette. Overrides ``color_scale``
        when set. Useful for one-off uniform fills (pass the same hex
        twice) where the named palettes don't fit.
    show_legend : bool
        Render the gradient legend strip for this layer (default ``True``).
        Set ``False`` for accent overlays (uniform city tint, etc.) where
        a min/max legend would be noise.
    vmin, vmax : float, optional
        Explicit clamps in data space. If omitted, derived from the union
        of all values (static and time-varying, flattened).
    log_scale : bool
        Log-transform values before mapping (default False).
    opacity : float
        0..1 (default 0.75).
    missing_color : str
        Hex colour for unmatched regions and NaN / non-positive (under log)
        values (default ``"#444444"``).
    elevation_offset : float
        World-Y lift above terrain at each vertex (default 0.05). Per-region
        knob if z-fighting appears on flat terrain.
    legend_label : str, optional
        Text for the gradient legend.
    """
    layer_type = "choropleth"

    def __init__(
        self,
        data,
        geojson,
        region_id: str = "region_id",
        id_field: str = "id",
        value: Optional[str] = None,
        time_value: Optional[str] = None,
        color_scale: str = "reds",
        color_stops: Optional[List[str]] = None,
        vmin: Optional[float] = None,
        vmax: Optional[float] = None,
        log_scale: bool = False,
        opacity: float = 0.75,
        missing_color: str = "#444444",
        elevation_offset: float = 0.05,
        legend_label: Optional[str] = None,
        show_legend: bool = True,
    ):
        if (value is None) == (time_value is None):
            raise ValueError(
                "ChoroplethLayer requires exactly one of `value` or `time_value`"
            )

        if isinstance(geojson, dict):
            self._geojson = geojson
        elif isinstance(geojson, (str, Path)):
            self._geojson = json.loads(Path(geojson).read_text(encoding="utf-8"))
        elif hasattr(geojson, "__geo_interface__"):
            self._geojson = dict(geojson.__geo_interface__)
        else:
            raise TypeError(
                "geojson must be a dict, a path, or have __geo_interface__; "
                f"got {type(geojson).__name__}"
            )

        # Rows carry region_id + either value or time_value (under the
        # column name the user supplied, so JS can look them up by that
        # name without translating between Python kwarg and runtime key).
        fields: Dict[str, Optional[str]] = {region_id: region_id}
        if value is not None:
            fields[value] = value
        if time_value is not None:
            fields[time_value] = time_value
        self._rows = _resolve_rows(data, fields)

        self._region_id_col = region_id
        self._id_field = id_field
        self._value_col = value
        self._time_value_col = time_value
        self._color_scale = color_scale
        self._color_stops_override = color_stops
        self._vmin = vmin
        self._vmax = vmax
        self._log_scale = log_scale
        self._opacity = opacity
        self._missing_color = missing_color
        self._elevation_offset = elevation_offset
        self._legend_label = legend_label or (value or time_value or "")
        self._show_legend = show_legend

    def to_dict(self):
        return {
            "type": self.layer_type,
            "rows": self._rows,
            "geojson": self._geojson,
            "region_id_field": self._region_id_col,
            "geojson_id_field": self._id_field,
            "value_field": self._value_col,
            "time_value_field": self._time_value_col,
            "color_scale": self._color_scale,
            "color_stops": (
                self._color_stops_override
                if self._color_stops_override is not None
                else DEFAULT_COLOR_MAPS.get(
                    self._color_scale, DEFAULT_COLOR_MAPS["reds"]
                )
            ),
            "vmin": self._vmin,
            "vmax": self._vmax,
            "log_scale": self._log_scale,
            "opacity": self._opacity,
            "missing_color": self._missing_color,
            "elevation_offset": self._elevation_offset,
            "legend_label": self._legend_label,
            "show_legend": self._show_legend,
        }
