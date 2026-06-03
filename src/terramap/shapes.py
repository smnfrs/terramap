"""
Shape classes for ``PointLayer``.

A ``Shape`` describes the geometry rendered at each row's (lon, lat). Pair
it with a ``Magnitude`` (``Scale`` or ``Stack``) on ``PointLayer`` to
encode a numeric column as size; without a magnitude the shape draws at
its declared dimensions.

Each subclass declares the magnitude modes it supports via the class-level
``supports`` set. ``PointLayer`` validates ``magnitude.kind in
shape.supports`` at construction.

Three families:

* **Primitives** (``Cylinder``, ``Box``, ``Cone``, ``Octahedron``,
  ``Tetrahedron``, ``Hexagon``) — single mesh, take a ``height`` you can
  set to zero for a flat stamp. ``Hexagon`` is the natural cell shape for
  ``PointLayer(bin=HexBin(...))``.
* **Flat aliases** (``Dot``, ``Square``, ``Triangle``, ``Diamond``) — the
  primitives with ``height=0`` baked in, for use as default markers and
  ``shape_by`` cycle entries.
* **Composites** (``Pin``, ``DropPin``, ``Flag``, ``Lollipop``,
  ``Model``) — multi-mesh shapes. ``Model`` loads any GLB file: the
  user-extension path when none of the built-ins fit.
"""

from __future__ import annotations
import base64
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, FrozenSet, Optional


_ALL_MODES = frozenset({"scale", "stack", "none"})
_SCALE_OR_NONE = frozenset({"scale", "none"})
_NONE_ONLY = frozenset({"none"})


@dataclass(frozen=True)
class Shape:
    """Base class. Subclasses set ``kind`` (renderer key) and ``supports``."""
    kind: str = ""
    supports: FrozenSet[str] = field(default_factory=frozenset)

    def to_dict(self) -> Dict[str, Any]:
        raise NotImplementedError


# ── Primitives ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Cylinder(Shape):
    radius: float = 0.3
    height: float = 1.0
    kind: str = "cylinder"
    supports: FrozenSet[str] = _ALL_MODES

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "cylinder", "radius": self.radius, "height": self.height}


@dataclass(frozen=True)
class Box(Shape):
    width: float = 1.0
    depth: Optional[float] = None  # defaults to width
    height: Optional[float] = None  # defaults to width
    kind: str = "box"
    supports: FrozenSet[str] = _ALL_MODES

    def to_dict(self) -> Dict[str, Any]:
        d = self.depth if self.depth is not None else self.width
        h = self.height if self.height is not None else self.width
        return {"kind": "box", "width": self.width, "depth": d, "height": h}


@dataclass(frozen=True)
class Cone(Shape):
    radius: float = 0.5
    height: float = 1.0
    kind: str = "cone"
    supports: FrozenSet[str] = _ALL_MODES

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "cone", "radius": self.radius, "height": self.height}


@dataclass(frozen=True)
class Octahedron(Shape):
    size: float = 0.5
    height: float = 1.0
    kind: str = "octahedron"
    supports: FrozenSet[str] = _ALL_MODES

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "octahedron", "size": self.size, "height": self.height}


@dataclass(frozen=True)
class Tetrahedron(Shape):
    size: float = 0.5
    height: float = 1.0
    kind: str = "tetrahedron"
    supports: FrozenSet[str] = _ALL_MODES

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "tetrahedron", "size": self.size, "height": self.height}


@dataclass(frozen=True)
class Hexagon(Shape):
    """
    Hexagonal prism (hex column). ``radius`` is centre→vertex in world
    units. The natural shape for ``PointLayer(bin=HexBin(...))``, where it
    is auto-sized to fill each H3 cell; usable standalone too.
    """
    radius: float = 0.4
    height: float = 1.0
    kind: str = "hexagon"
    supports: FrozenSet[str] = _ALL_MODES

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "hexagon", "radius": self.radius, "height": self.height}


# ── Flat aliases ──────────────────────────────────────────────────────
# Same JS renderer keys as the primitives, with ``height: 0`` so the
# geometry collapses to a flat stamp on the terrain. Used as the default
# shape cycle for ``shape_by``.


@dataclass(frozen=True)
class Dot(Shape):
    radius: float = 0.3
    kind: str = "cylinder"
    supports: FrozenSet[str] = _NONE_ONLY

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "cylinder", "radius": self.radius, "height": 0.0, "flat": True}


@dataclass(frozen=True)
class Square(Shape):
    size: float = 0.3
    kind: str = "box"
    supports: FrozenSet[str] = _NONE_ONLY

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "box", "width": self.size, "depth": self.size,
                "height": 0.0, "flat": True}


@dataclass(frozen=True)
class Triangle(Shape):
    size: float = 0.3
    kind: str = "tetrahedron"
    supports: FrozenSet[str] = _NONE_ONLY

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "tetrahedron", "size": self.size, "height": 0.0, "flat": True}


@dataclass(frozen=True)
class Diamond(Shape):
    size: float = 0.3
    kind: str = "box"
    supports: FrozenSet[str] = _NONE_ONLY

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "box", "width": self.size, "depth": self.size,
                "height": 0.0, "flat": True, "rotate_y_deg": 45.0}


# ── Composites ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Pin(Shape):
    body_radius: float = 0.3
    tail_length: float = 0.6
    kind: str = "pin"
    supports: FrozenSet[str] = _SCALE_OR_NONE

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "pin", "body_radius": self.body_radius,
                "tail_length": self.tail_length}


@dataclass(frozen=True)
class DropPin(Shape):
    """Map-pin teardrop. ``radius`` is the head, ``height`` the total stem+head."""
    radius: float = 0.3
    height: float = 0.6
    kind: str = "droppin"
    supports: FrozenSet[str] = _SCALE_OR_NONE

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "droppin", "radius": self.radius, "height": self.height}


@dataclass(frozen=True)
class Flag(Shape):
    pole_height: float = 2.0
    flag_width: float = 0.8
    flag_height: float = 0.5
    kind: str = "flag"
    supports: FrozenSet[str] = _SCALE_OR_NONE

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "flag", "pole_height": self.pole_height,
                "flag_width": self.flag_width, "flag_height": self.flag_height}


@dataclass(frozen=True)
class Lollipop(Shape):
    stem_height: float = 0.5
    stem_radius: float = 0.018
    head_radius: float = 0.3
    kind: str = "lollipop"
    supports: FrozenSet[str] = _SCALE_OR_NONE

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "lollipop", "stem_height": self.stem_height,
                "stem_radius": self.stem_radius, "head_radius": self.head_radius}


@dataclass(frozen=True)
class Model(Shape):
    """
    Arbitrary GLB/GLTF model. Per-instance colour kwargs on the layer
    (``color``, ``color_by``, ``category``) are ignored — the model
    keeps its own materials.
    """
    path: Optional[str] = None
    bytes_: Optional[bytes] = None
    rotation_y: float = 0.0
    kind: str = "model"
    supports: FrozenSet[str] = _SCALE_OR_NONE

    def to_dict(self) -> Dict[str, Any]:
        if self.path is not None:
            raw = Path(self.path).read_bytes()
        elif self.bytes_ is not None:
            raw = self.bytes_
        else:
            raise ValueError("Model requires either path= or bytes_=")
        return {
            "kind": "model",
            "model_b64": base64.b64encode(raw).decode("ascii"),
            "rotation_y": self.rotation_y,
        }
