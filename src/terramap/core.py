"""
Core Map class — the primary user-facing API for TerraMap.
"""
from __future__ import annotations
import base64
import os
import tempfile
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .cache import CachePaths, fetch_terrain
from .layers import _BaseLayer
from .regions import get_region
from .styles import get_style
from .template import build_dist, render_html


class Map:
    """
    A 3D topographical map visualisation.

    Parameters
    ----------
    region : str
        Preset region key. Built-ins: ``"europe"``, ``"world"``, ``"germany"``,
        ``"uk"``, ``"usa"``, plus the legacy ``"north-america"`` and ``"asia"``.
    style : str
        Visual style. One of ``"strategy-dark"``, ``"parchment"``, ``"satellite"``.
    title, subtitle : str
        Overlay text.
    terrain : str
        Pre-baked terrain quality. ``"high"`` (default, ~3–8 MB on first run),
        ``"low"`` (~300 KB–1 MB), or ``"procedural"`` (no fetch, JS fallback).
        First call with ``"high"`` or ``"low"`` downloads from the GitHub
        Release into ``~/.terramap/cache/`` and is offline thereafter.
    timestamps : list[str], optional
        Ordered timestamp labels for time-series playback.
    width, height : str
        CSS dimensions for standalone HTML (default ``"100vw"``/``"100vh"``).

    For ad-hoc bakes of arbitrary regions, use :py:meth:`Map.from_bake`.
    """

    def __init__(
        self,
        region: str = "europe",
        style: str = "strategy-dark",
        title: str = "TerraMap",
        subtitle: str = "",
        terrain: str = "high",
        timestamps: Optional[Sequence[str]] = None,
        timeline_start: Optional[Any] = None,
        width: str = "100vw",
        height: str = "100vh",
        water_depth: Optional[float] = None,
        ocean_pedestal_depth: Optional[float] = None,
    ):
        if terrain not in ("high", "low", "procedural"):
            raise ValueError(
                f"terrain must be 'high', 'low', or 'procedural'; got {terrain!r}"
            )
        self._region_name = region
        self._region = dict(get_region(region))
        self._style = get_style(style)
        self._title = title
        self._subtitle = subtitle
        self._terrain_quality = terrain
        self._timestamps = list(timestamps) if timestamps else []
        self._timeline_start = timeline_start
        self._width = width
        self._height = height
        # Per-region defaults from regions.py; explicit kwargs override.
        self._water_depth = (
            water_depth if water_depth is not None
            else self._region.get("water_depth", -0.15)
        )
        self._ocean_pedestal_depth = (
            ocean_pedestal_depth if ocean_pedestal_depth is not None
            else self._region.get("ocean_pedestal_depth", -0.10)
        )
        self._layers: List[_BaseLayer] = []
        self._assets: Dict[str, Any] = {}
        self._terrain_resolved = False

    # ── classmethod constructor ──────────────────────────────────────────

    @classmethod
    def from_bake(
        cls,
        bake: dict,
        *,
        style: str = "strategy-dark",
        title: str = "TerraMap",
        subtitle: str = "",
        timestamps: Optional[Sequence[str]] = None,
        timeline_start: Optional[Any] = None,
        width: str = "100vw",
        height: str = "100vh",
        water_depth: Optional[float] = None,
        ocean_pedestal_depth: Optional[float] = None,
    ) -> "Map":
        """
        Build a Map from a :func:`terramap.bake_region` result.

        For preset bakes (``bake_region(region="europe", ...)``), the preset's
        camera and terrain dimensions are reused. For custom bounds
        (``bake_region(bounds=(...))``), a region dict is synthesised from
        the bake's ``bounds`` field — aspect-preserving sizing, generic
        camera position.
        """
        m = cls.__new__(cls)
        m._style = get_style(style)
        m._title = title
        m._subtitle = subtitle
        m._timestamps = list(timestamps) if timestamps else []
        m._timeline_start = timeline_start
        m._width = width
        m._height = height
        m._layers = []
        m._assets = {}
        m._terrain_quality = "baked"
        m._terrain_resolved = True

        if bake.get("region"):
            m._region_name = bake["region"]
            m._region = dict(get_region(bake["region"]))
        elif "bounds" in bake:
            m._region_name = bake.get("name", "custom")
            m._region = _synthesise_region(bake["bounds"], bake.get("name", "Custom"))
        else:
            raise ValueError(
                "bake dict must contain either 'region' or 'bounds'. "
                "Older bake_region() outputs predate the bounds field — "
                "re-bake with the current terramap version."
            )

        # Per-region defaults from regions.py; explicit kwargs override.
        m._water_depth = (
            water_depth if water_depth is not None
            else m._region.get("water_depth", -0.15)
        )
        m._ocean_pedestal_depth = (
            ocean_pedestal_depth if ocean_pedestal_depth is not None
            else m._region.get("ocean_pedestal_depth", -0.10)
        )

        m._apply_terrain_assets(
            bake["heightmap"],
            bake.get("texture"),
            bake.get("height_scale", 1.0),
        )
        return m

    # ── layer / asset wiring ─────────────────────────────────────────────

    def add_layer(self, layer: _BaseLayer) -> "Map":
        """Add a visualisation layer. Returns self for chaining."""
        self._layers.append(layer)
        return self

    def remove_layers(self, layer_type: Optional[str] = None) -> "Map":
        """Remove layers, optionally filtered by ``layer_type``."""
        if layer_type is None:
            self._layers.clear()
        else:
            self._layers = [l for l in self._layers if l.layer_type != layer_type]
        return self

    def _apply_terrain_assets(self, heightmap_path, texture_path,
                              height_scale: float) -> None:
        """Inline heightmap + texture from filesystem paths into ``_assets``."""
        if heightmap_path is None:
            return
        hp = Path(heightmap_path)
        if not hp.exists():
            raise FileNotFoundError(f"Heightmap not found: {hp}")
        self._assets["heightmap"] = _file_to_data_url(hp, "image/png")
        self._assets["height_scale"] = float(height_scale)
        self._assets["_heightmap_path"] = str(hp)

        if texture_path is not None:
            tp = Path(texture_path)
            if tp.exists():
                self._assets["texture"] = _file_to_data_url(tp, "image/png")
                self._assets["_texture_path"] = str(tp)

    def _ensure_terrain(self) -> None:
        """Lazy-fetch baked terrain on first render."""
        if self._terrain_resolved:
            return
        paths: CachePaths = fetch_terrain(
            self._region_name, quality=self._terrain_quality
        )
        if paths.heightmap is not None and paths.heightmap.exists():
            self._apply_terrain_assets(paths.heightmap, paths.texture,
                                       paths.height_scale)
        self._terrain_resolved = True

    # ── rendering ────────────────────────────────────────────────────────

    def _render(self) -> str:
        self._ensure_terrain()
        layer_dicts = [l.to_dict() for l in self._layers]
        _validate_time_series(layer_dicts, len(self._timestamps))
        public_assets = {k: v for k, v in self._assets.items() if not k.startswith("_")}
        public_assets["water_depth"] = float(self._water_depth)
        public_assets["ocean_pedestal_depth"] = float(self._ocean_pedestal_depth)
        return render_html(
            region=self._region, style=self._style,
            layers=layer_dicts,
            title=self._title, subtitle=self._subtitle,
            width=self._width, height=self._height,
            timestamps=self._timestamps,
            timeline_start=self._timeline_start,
            assets=public_assets,
        )

    def to_html(self, path: str) -> Path:
        """Write to a single self-contained HTML file."""
        p = Path(path).resolve()
        p.write_text(self._render(), encoding="utf-8")
        return p

    def build(self, output_dir: str) -> Path:
        """
        Build a deployable folder with separate JS/asset files.

        Suitable for hosting on any static file server.
        """
        self._ensure_terrain()

        dist_assets: Dict[str, Any] = {}
        for k, v in self._assets.items():
            if k.startswith("_") and k.endswith("_path"):
                real_key = k[1:].replace("_path", "")
                dist_assets[real_key] = v
            elif not k.startswith("_") and k not in dist_assets:
                dist_assets[k] = v
        dist_assets["water_depth"] = float(self._water_depth)
        dist_assets["ocean_pedestal_depth"] = float(self._ocean_pedestal_depth)

        layer_dicts = [l.to_dict() for l in self._layers]
        _validate_time_series(layer_dicts, len(self._timestamps))
        return build_dist(
            region=self._region, style=self._style,
            layers=layer_dicts,
            title=self._title, subtitle=self._subtitle,
            timestamps=self._timestamps,
            timeline_start=self._timeline_start,
            assets=dist_assets,
            output_dir=Path(output_dir),
        )

    def show(self) -> None:
        """Open in the default web browser."""
        fd, path = tempfile.mkstemp(suffix=".html", prefix="terramap_")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(self._render())
            webbrowser.open(f"file://{path}")
        except Exception:
            os.unlink(path)
            raise

    def _repr_html_(self) -> str:
        """Jupyter integration."""
        html = self._render()
        escaped = html.replace("&", "&amp;").replace('"', "&quot;")
        return (
            f'<iframe srcdoc="{escaped}" style="width:100%;height:600px;'
            f'border:none;" sandbox="allow-scripts"></iframe>'
        )


def _file_to_data_url(path: Path, mime: str) -> str:
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


# Canonical per-row keys that hold a list-per-timestep. PointLayer and
# LabelLayer normalise their time inputs into these names via _resolve_data.
_CANONICAL_TIME_KEYS = ("timeVisible", "timeValue", "timeColor")


def _validate_time_series(layer_dicts: List[Dict[str, Any]], n_timestamps: int) -> None:
    """
    Enforce that every per-row time-series list matches the timeline length.

    Covers the canonical ``time*`` keys plus the layer-specific columns whose
    names live in the layer dict (``time_color_by_field`` for PointLayer,
    ``time_value_field`` for ChoroplethLayer). Skipped when there are no
    timestamps configured.
    """
    if n_timestamps == 0:
        return
    for layer in layer_dicts:
        ltype = layer.get("type", "?")
        rows = layer.get("rows", [])
        # Layer-specific dynamic keys (column name the user supplied).
        dynamic_keys: List[str] = []
        tcb = layer.get("time_color_by_field")
        if tcb:
            dynamic_keys.append(tcb)
        tvf = layer.get("time_value_field")
        if tvf:
            dynamic_keys.append(tvf)
        keys_to_check = list(_CANONICAL_TIME_KEYS) + dynamic_keys
        for ri, row in enumerate(rows):
            for k in keys_to_check:
                v = row.get(k)
                if isinstance(v, list) and len(v) != n_timestamps:
                    raise ValueError(
                        f"{ltype} layer row {ri}: {k!r} has length {len(v)}, "
                        f"expected {n_timestamps} (one per timestamp)"
                    )


def _synthesise_region(bounds, name: str) -> Dict[str, Any]:
    """
    Build a region dict for a custom (bounds=...) bake.

    Sizes the terrain so the long axis is ~40 world units, preserving the
    by-degree aspect ratio (matching the convention used by the preset
    regions). Camera defaults are generic but workable.
    """
    lon_min, lat_min, lon_max, lat_max = bounds
    if not (lon_min < lon_max and lat_min < lat_max):
        raise ValueError(
            "bounds must be (lon_min, lat_min, lon_max, lat_max) with min < max"
        )
    aspect = (lon_max - lon_min) / (lat_max - lat_min)
    if aspect >= 1:
        terrain_w = 40.0
        terrain_d = 40.0 / aspect
    else:
        terrain_d = 40.0
        terrain_w = 40.0 * aspect
    return {
        "name": name,
        "lon_min": lon_min, "lon_max": lon_max,
        "lat_min": lat_min, "lat_max": lat_max,
        "terrain_w": terrain_w, "terrain_d": terrain_d,
        "camera_distance": max(terrain_w, terrain_d) * 0.85,
        "camera_phi": 0.28, "camera_theta": 0.1,
    }
