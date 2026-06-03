"""
Spatial binning for ``PointLayer``.

A ``Bin`` aggregates raw points into a spatial grid — "how many points
fall in each cell, and (optionally) how does that change over time?". It
renders nothing itself; it's an encoder object passed to
``PointLayer(bin=...)``, analogous to ``magnitude=`` and ``style=``. The
layer applies the aggregation to its own rows at construction and the
existing instanced-point / timeline machinery renders the result.

Two grids ship:

* ``HexBin`` — H3 hexagons. Needs the ``h3`` package
  (``pip install terramap[hexbin]``).
* ``SquareBin`` — a degree-aligned square grid. Dependency-free; tiles
  exactly.

Resolution / cell size lives on the ``Bin`` (per layer, per dataset) — not
on the region — because different datasets on the same map may want
different resolutions. The bin reports a cell's *geographic* size in
degrees; the JS runtime converts that to world units at render time using
the region's (linear) projection, so a cell auto-sized to fill is correct
at any resolution on any region.
"""

from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Any, ClassVar, Dict, List, Optional, Tuple

from .shapes import Hexagon, Shape, Square


@dataclass
class Bin:
    """
    Base spatial-aggregation grid consumed by ``PointLayer(bin=...)``.

    Parameters
    ----------
    agg : str
        ``"count"`` (default), ``"sum"``, or ``"mean"``.
    value : str, optional
        Raw column to ``sum``/``mean``. Required unless ``agg="count"``.
    out : str, optional
        Output column holding the aggregate. Defaults to ``agg``
        (``"count"`` / ``"sum"`` / ``"mean"``) — reference it from
        ``value=`` / ``color_by=`` / ``time_value=`` / ``time_color_by=``.
    time : str, optional
        Per-point column whose distinct values are timeline steps. When
        set, each cell's ``out`` is a per-step list instead of a scalar.
    timestamps : list, optional
        Explicit step order. Defaults to the sorted-unique ``time`` values.
    cumulative : bool
        Accumulate across steps (running total / running mean). Default
        ``False``.
    """

    agg: str = "count"
    value: Optional[str] = None
    out: Optional[str] = None
    time: Optional[str] = None
    timestamps: Optional[List[Any]] = None
    cumulative: bool = False

    grid: ClassVar[str] = ""

    def __post_init__(self) -> None:
        if self.agg not in ("count", "sum", "mean"):
            raise ValueError(
                f"agg must be 'count', 'sum', or 'mean'; got {self.agg!r}"
            )
        if self.agg in ("sum", "mean") and self.value is None:
            raise ValueError(f"agg={self.agg!r} requires value=")
        if self.out is None:
            self.out = self.agg

    # ── subclass hooks ────────────────────────────────────────────────

    def _cell_of(self, lon: float, lat: float) -> Any:
        raise NotImplementedError

    def _centroid(self, cell_id: Any) -> Tuple[float, float]:
        raise NotImplementedError

    def _cell_size_deg(self) -> Tuple[float, float]:
        """Representative cell (lon-span, lat-span) in degrees."""
        raise NotImplementedError

    def default_shape(self) -> Shape:
        raise NotImplementedError

    # ── aggregation ───────────────────────────────────────────────────

    def _reduce(self, n: float, s: float) -> float:
        if self.agg == "count":
            return n
        if self.agg == "sum":
            return round(s, 4)
        return round(s / n, 4) if n else 0.0  # mean

    def _series(self, n_arr: List[float], s_arr: List[float]) -> List[float]:
        out: List[float] = []
        cum_n = 0.0
        cum_s = 0.0
        for n, s in zip(n_arr, s_arr):
            cum_n += n
            cum_s += s
            if self.cumulative:
                out.append(self._reduce(cum_n, cum_s))
            else:
                out.append(self._reduce(n, s))
        return out

    def apply(
        self, data: Any, lon: str = "lon", lat: str = "lat",
    ) -> Tuple[List[Dict[str, Any]], Optional[List[str]]]:
        """
        Aggregate raw points into one row per cell.

        Returns ``(cell_rows, timestamps)``. Each cell row carries the
        centroid ``lon``/``lat`` plus the ``out`` column (a scalar, or a
        per-step list when ``time`` is set). ``timestamps`` is the aligned
        step order (``None`` for a static grid) — pass it to
        ``Map(timestamps=...)``.
        """
        from .layers import _resolve_data

        fields: Dict[str, Optional[str]] = {}
        if self.value is not None:
            fields["_bin_value"] = self.value
        if self.time is not None:
            fields["_bin_time"] = self.time
        rows = _resolve_data(data, lon, lat, fields)

        if self.time is None:
            cells: Dict[Any, List[float]] = {}  # cell -> [n, s]
            for r in rows:
                cid = self._cell_of(r["lon"], r["lat"])
                agg = cells.setdefault(cid, [0.0, 0.0])
                agg[0] += 1
                if self.value is not None and r.get("_bin_value") is not None:
                    agg[1] += float(r["_bin_value"])
            out_rows = []
            for cid, (n, s) in cells.items():
                clon, clat = self._centroid(cid)
                out_rows.append({"lon": clon, "lat": clat,
                                 self.out: self._reduce(n, s)})
            return out_rows, None

        # Time-bucketed: one per-step list per cell.
        if self.timestamps is not None:
            steps = list(self.timestamps)
        else:
            steps = sorted({r["_bin_time"] for r in rows
                            if r.get("_bin_time") is not None})
        step_index = {s: i for i, s in enumerate(steps)}
        n_steps = len(steps)

        cells_t: Dict[Any, Dict[str, List[float]]] = {}
        for r in rows:
            t = r.get("_bin_time")
            si = step_index.get(t)
            if si is None:
                continue
            cid = self._cell_of(r["lon"], r["lat"])
            agg = cells_t.setdefault(
                cid, {"n": [0.0] * n_steps, "s": [0.0] * n_steps})
            agg["n"][si] += 1
            if self.value is not None and r.get("_bin_value") is not None:
                agg["s"][si] += float(r["_bin_value"])

        out_rows = []
        for cid, agg in cells_t.items():
            clon, clat = self._centroid(cid)
            out_rows.append({"lon": clon, "lat": clat,
                             self.out: self._series(agg["n"], agg["s"])})
        return out_rows, [str(s) for s in steps]


@dataclass
class HexBin(Bin):
    """
    H3 hexagonal grid. Higher ``resolution`` → smaller cells (H3 res 0–15;
    ~6–8 suits country-scale sighting maps). Requires the ``h3`` package.
    """

    resolution: int = 6
    grid: ClassVar[str] = "hex"

    def _h3(self):
        try:
            import h3
        except ImportError as exc:  # pragma: no cover - import guard
            raise ImportError(
                "HexBin needs the 'h3' package. Install it with "
                "`pip install terramap[hexbin]` (or `pip install h3`). "
                "SquareBin needs no extra dependency."
            ) from exc
        return h3

    def _cell_of(self, lon: float, lat: float) -> str:
        return self._h3().latlng_to_cell(lat, lon, self.resolution)

    def _centroid(self, cell_id: str) -> Tuple[float, float]:
        lat, lon = self._h3().cell_to_latlng(cell_id)
        return float(lon), float(lat)

    def _cell_size_deg(self) -> Tuple[float, float]:
        # Centre→vertex (≈ H3 edge length), km → degrees of latitude. The JS
        # side scales this by the region projection; an isotropic value is
        # the right input since the hex geometry is rendered circular in XZ.
        edge_km = self._h3().average_hexagon_edge_length(self.resolution, "km")
        edge_deg = edge_km / 111.32
        return edge_deg, edge_deg

    def default_shape(self) -> Shape:
        return Hexagon()


@dataclass
class SquareBin(Bin):
    """
    Degree-aligned square grid. ``size`` is the cell edge in degrees.
    Dependency-free and tiles exactly.
    """

    size: float = 1.0
    grid: ClassVar[str] = "square"

    def _cell_of(self, lon: float, lat: float) -> Tuple[int, int]:
        return (math.floor(lon / self.size), math.floor(lat / self.size))

    def _centroid(self, cell_id: Tuple[int, int]) -> Tuple[float, float]:
        ix, iy = cell_id
        return (ix + 0.5) * self.size, (iy + 0.5) * self.size

    def _cell_size_deg(self) -> Tuple[float, float]:
        return self.size, self.size

    def default_shape(self) -> Shape:
        return Square()
