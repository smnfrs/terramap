"""
End-to-end render smoke test (offline).

Builds a real ``Map`` with a ``PointLayer`` and renders it to a single
self-contained HTML, asserting the output carries the inlined CONFIG block
and the vendored Three.js bundle. ``terrain="procedural"`` keeps it offline
and fast — no Release fetch, no network.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from terramap import Map, PointLayer, Scale, Cylinder

from _runner import main


# Three Berlin-ish points; procedural terrain so nothing is fetched.
POINTS = [
    {"lon": 13.40, "lat": 52.52, "capacity": 5.0, "kind": "wind"},
    {"lon": 11.58, "lat": 48.14, "capacity": 3.0, "kind": "solar"},
    {"lon": 9.99, "lat": 53.55, "capacity": 8.0, "kind": "wind"},
]


def _render() -> str:
    m = Map(region="germany", terrain="procedural", title="Smoke")
    m.add_layer(PointLayer(
        POINTS, value="capacity",
        style=Cylinder(radius=0.3),
        magnitude=Scale(base=0.5, max=3.0),
        category="kind",
    ))
    with tempfile.TemporaryDirectory() as d:
        out = m.to_html(str(Path(d) / "smoke.html"))
        assert isinstance(out, Path)
        assert out.exists()
        return out.read_text(encoding="utf-8")


def test_to_html_returns_self_contained_document():
    html = _render()
    assert html.strip(), "rendered HTML is empty"
    assert "<html" in html.lower()
    assert "</html>" in html.lower()


def test_html_contains_inline_config_block():
    html = _render()
    assert "const CONFIG =" in html, "inline CONFIG loader missing"
    assert "const LAYERS = CONFIG.layers;" in html
    # The layer we added must be serialised into the config.
    assert '"type": "points"' in html
    assert '"capacity"' in html


def test_html_bundles_vendored_threejs():
    html = _render()
    # Stable marker from the vendored three.min.js license header.
    assert "Three.js Authors" in html, "vendored Three.js not inlined"
    # Large because the whole bundle is inlined, not linked.
    assert len(html) > 200_000, f"HTML unexpectedly small ({len(html)} bytes)"


if __name__ == "__main__":
    main(globals())
