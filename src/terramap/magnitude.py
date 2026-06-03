"""
Magnitude encodings for ``PointLayer``.

Each magnitude maps a row's numeric ``value`` to a rendered size:

* ``Scale`` — interpolates the shape's Y-height between ``base`` and
  ``max`` across the row range. Lightweight: one mesh per row, scaled.
* ``Stack`` — accumulates unit cubes; the largest row gets the most. Use
  when the count is the point (cumulative emissions, populations, …).

Pass ``magnitude=None`` (the ``PointLayer`` default) to render at the
shape's declared dimensions and use ``value`` only for colour.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple, Union


@dataclass
class Magnitude:
    """Base class. Subclasses set ``kind`` and serialise via ``to_dict``."""
    kind: str = ""

    def to_dict(self) -> Dict[str, Any]:
        raise NotImplementedError


@dataclass
class Scale(Magnitude):
    """Interpolate Y-height between ``base`` and ``max`` per row."""
    base: float = 0.5
    max: float = 3.0
    kind: str = "scale"

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": "scale", "base": self.base, "max": self.max}


@dataclass
class Stack(Magnitude):
    """
    Cube-counting magnitude. Pass either ``value_per_unit`` (each cube
    represents this much value) or ``max_units`` (the largest row gets
    roughly this many cubes; ``value_per_unit`` is derived as
    ``vmax / max_units``). Setting neither raises.

    ``footprint`` controls the per-layer cube grid: ``3`` → 3×3 ziggurat,
    ``(3, 2)`` → 3 wide × 2 deep. Each layer fills before the next starts.
    """
    value_per_unit: Optional[float] = None
    max_units: Optional[int] = None
    footprint: Union[int, Tuple[int, int]] = 1
    kind: str = "stack"

    def __post_init__(self):
        if self.value_per_unit is None and self.max_units is None:
            raise ValueError(
                "Stack requires either value_per_unit= or max_units="
            )
        fp = self.footprint
        if isinstance(fp, int):
            fx = fy = max(1, fp)
        else:
            fx, fy = fp
            fx = max(1, int(fx))
            fy = max(1, int(fy))
        # Stash normalised footprint on private attributes; ``footprint``
        # itself stays as the user passed it for repr clarity.
        object.__setattr__(self, "_fx", fx)
        object.__setattr__(self, "_fy", fy)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": "stack",
            "value_per_unit": self.value_per_unit,
            "max_units": self.max_units,
            "footprint_x": self._fx,
            "footprint_y": self._fy,
        }
