"""
TerraMap — Strategy-game-style 3D data visualization on topographical maps.

    from terramap import Map, PointLayer, Cylinder, Scale
    m = Map(region="europe", style="strategy-dark")
    m.add_layer(PointLayer(data, value="capacity",
                           style=Cylinder(radius=0.4),
                           magnitude=Scale(base=0.5, max=3.0),
                           category="type"))
    m.show()
"""
from .bake import bake_region
from .binning import Bin, HexBin, SquareBin
from .cache import CACHE_DIR, CachePaths, NetworkRequiredError, prefetch
from .core import Map
from .layers import (
    ChoroplethLayer, LabelLayer, PointLayer,
)
from .magnitude import Magnitude, Scale, Stack
from .shapes import (
    Box, Cone, Cylinder, Diamond, Dot, Flag, Hexagon, Lollipop, Model,
    Octahedron, Pin, DropPin, Shape, Square, Tetrahedron, Triangle,
)

__version__ = "0.3.0"
__all__ = [
    "Map",
    # Layers
    "PointLayer", "LabelLayer", "ChoroplethLayer",
    # Shapes
    "Shape",
    "Cylinder", "Box", "Cone", "Octahedron", "Tetrahedron", "Hexagon",
    "Dot", "Square", "Triangle", "Diamond",
    "Pin", "DropPin", "Flag", "Lollipop", "Model",
    # Magnitudes
    "Magnitude", "Scale", "Stack",
    # Spatial binning
    "Bin", "HexBin", "SquareBin",
    # Terrain bake / cache
    "bake_region",
    "prefetch", "NetworkRequiredError", "CachePaths", "CACHE_DIR",
]
