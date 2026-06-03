"""
Cheap public-surface guard.

Catches export/typo breakage before it ships: every name in
``terramap.__all__`` must resolve, and the headline classes must be the
expected types.
"""
from __future__ import annotations

import terramap

from _runner import main


def test_all_names_resolve():
    missing = [name for name in terramap.__all__ if not hasattr(terramap, name)]
    assert not missing, f"names in __all__ not importable: {missing}"


def test_binning_surface_present():
    # The binning feature is part of the public package surface.
    for name in ("Bin", "HexBin", "SquareBin", "Hexagon", "Square"):
        assert name in terramap.__all__, f"{name} missing from __all__"
        assert hasattr(terramap, name)


def test_headline_classes_are_classes():
    for name in ("Map", "PointLayer", "ChoroplethLayer",
                 "LabelLayer", "HexBin", "SquareBin"):
        assert isinstance(getattr(terramap, name), type)


def test_version_string():
    assert isinstance(terramap.__version__, str)
    assert terramap.__version__


if __name__ == "__main__":
    main(globals())
