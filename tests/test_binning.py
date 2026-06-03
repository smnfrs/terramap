"""
Spatial-binning aggregation tests (the Python layer most likely to regress).

Exercises ``SquareBin`` (dependency-free) directly, ``HexBin`` guarded by
h3 availability, and a ``PointLayer(bin=...)`` round-trip asserting the
``_bin_dict()`` geometry the JS runtime consumes.
"""
from __future__ import annotations

from terramap import HexBin, PointLayer, SquareBin

from _runner import have, main, skip


def _cell_by_lon(rows, lon, key):
    """The single cell row whose centroid lon ≈ ``lon``; return its ``key``."""
    matches = [r for r in rows if abs(r["lon"] - lon) < 1e-9]
    assert len(matches) == 1, f"expected one cell at lon={lon}, got {len(matches)}"
    return matches[0][key]


# ── SquareBin ─────────────────────────────────────────────────────────


def test_squarebin_count_static():
    # Two points share cell (0,0) → centroid (0.5, 0.5); one in (1,1).
    data = [
        {"lon": 0.2, "lat": 0.2},
        {"lon": 0.7, "lat": 0.7},
        {"lon": 1.5, "lat": 1.5},
    ]
    rows, timestamps = SquareBin(size=1.0).apply(data)
    assert timestamps is None
    assert len(rows) == 2
    # Centroid columns present on every cell.
    assert all("lon" in r and "lat" in r for r in rows)
    assert _cell_by_lon(rows, 0.5, "count") == 2
    assert _cell_by_lon(rows, 1.5, "count") == 1


def test_squarebin_sum_and_mean():
    data = [
        {"lon": 0.2, "lat": 0.2, "v": 10.0},
        {"lon": 0.7, "lat": 0.7, "v": 20.0},
    ]
    sum_rows, _ = SquareBin(size=1.0, agg="sum", value="v").apply(data)
    assert len(sum_rows) == 1
    assert sum_rows[0]["sum"] == 30.0

    mean_rows, _ = SquareBin(size=1.0, agg="mean", value="v").apply(data)
    assert mean_rows[0]["mean"] == 15.0


def test_squarebin_custom_out_column():
    data = [{"lon": 0.2, "lat": 0.2, "v": 4.0}]
    rows, _ = SquareBin(size=1.0, agg="sum", value="v", out="total").apply(data)
    assert "total" in rows[0]
    assert rows[0]["total"] == 4.0


def test_squarebin_timeline_series():
    # One cell, three points across two steps: step 2020 ->1, 2021 ->2.
    data = [
        {"lon": 0.2, "lat": 0.2, "t": "2020"},
        {"lon": 0.3, "lat": 0.3, "t": "2021"},
        {"lon": 0.4, "lat": 0.4, "t": "2021"},
    ]
    rows, timestamps = SquareBin(size=1.0, time="t").apply(data)
    assert timestamps == ["2020", "2021"]
    assert len(rows) == 1
    assert rows[0]["count"] == [1, 2]


def test_squarebin_timeline_cumulative():
    data = [
        {"lon": 0.2, "lat": 0.2, "t": "2020"},
        {"lon": 0.3, "lat": 0.3, "t": "2021"},
        {"lon": 0.4, "lat": 0.4, "t": "2021"},
    ]
    rows, timestamps = SquareBin(size=1.0, time="t", cumulative=True).apply(data)
    assert timestamps == ["2020", "2021"]
    assert rows[0]["count"] == [1, 3]


def test_squarebin_rejects_bad_agg():
    raised = False
    try:
        SquareBin(size=1.0, agg="median")
    except ValueError:
        raised = True
    assert raised, "agg='median' should raise"


def test_squarebin_sum_requires_value():
    raised = False
    try:
        SquareBin(size=1.0, agg="sum")
    except ValueError:
        raised = True
    assert raised, "agg='sum' without value= should raise"


# ── HexBin (needs h3) ───────────────────────────────────────────────────


def test_hexbin_count_static():
    if not have("h3"):
        skip("h3 not installed")
    # Points clustered tightly so they land in one res-6 hex.
    data = [
        {"lon": 13.40, "lat": 52.52},
        {"lon": 13.401, "lat": 52.521},
        {"lon": 13.399, "lat": 52.519},
    ]
    rows, timestamps = HexBin(resolution=6).apply(data)
    assert timestamps is None
    assert len(rows) == 1
    assert rows[0]["count"] == 3
    # Centroid lands near the input cluster.
    assert abs(rows[0]["lon"] - 13.40) < 0.1
    assert abs(rows[0]["lat"] - 52.52) < 0.1


def test_hexbin_cell_size_deg_positive():
    if not have("h3"):
        skip("h3 not installed")
    w, h = HexBin(resolution=6)._cell_size_deg()
    assert w > 0 and h > 0


# ── PointLayer(bin=...) round-trip ──────────────────────────────────────


def test_pointlayer_squarebin_roundtrip():
    data = [
        {"lon": 0.2, "lat": 0.2},
        {"lon": 0.7, "lat": 0.7},
        {"lon": 1.5, "lat": 1.5},
    ]
    layer = PointLayer(data, bin=SquareBin(size=1.0))
    d = layer.to_dict()

    bin_dict = d["bin"]
    assert bin_dict is not None
    assert bin_dict["grid"] == "square"
    assert bin_dict["cell_w_deg"] == 1.0
    assert bin_dict["cell_h_deg"] == 1.0
    assert bin_dict["autosize"] is True

    # Default shape auto-selected to the cell's natural shape (Square -> box).
    assert d["style"]["kind"] == "box"
    # Rows are aggregated cells, not raw points.
    assert len(d["rows"]) == 2
    # Timestamps exposed on the layer for Map(timestamps=...).
    assert layer.bin_timestamps is None


def test_pointlayer_hexbin_roundtrip():
    if not have("h3"):
        skip("h3 not installed")
    data = [
        {"lon": 13.40, "lat": 52.52},
        {"lon": 13.401, "lat": 52.521},
    ]
    layer = PointLayer(data, bin=HexBin(resolution=6))
    d = layer.to_dict()
    assert d["bin"]["grid"] == "hex"
    assert d["bin"]["autosize"] is True
    assert d["style"]["kind"] == "hexagon"


def test_pointlayer_bin_timeline_exposed():
    data = [
        {"lon": 0.2, "lat": 0.2, "t": "2020"},
        {"lon": 0.3, "lat": 0.3, "t": "2021"},
    ]
    layer = PointLayer(data, bin=SquareBin(size=1.0, time="t"),
                       time_value="count")
    assert layer.bin_timestamps == ["2020", "2021"]


if __name__ == "__main__":
    main(globals())
