"""Assembles JS modules + HTML shell into a single self-contained output, or a dist folder."""
from __future__ import annotations
import base64
import html as _html
import json
from pathlib import Path
from typing import Any, Dict, List

_PKG_DIR = Path(__file__).parent
_JS_FILES = [
    "js/vendor/three.min.js", "js/vendor/GLTFLoader.js",
    "js/helpers.js", "js/terrain.js", "js/scene.js",
    "js/layers.js", "js/timeline.js", "js/ui.js", "js/main.js",
]
_HTML_TEMPLATE = _PKG_DIR / "html" / "base.html"


def _inline_config_loader(config: dict) -> str:
    return (
        "<script>\n"
        f"const CONFIG = {json.dumps(config, default=str)};\n"
        "const REGION = CONFIG.region;\n"
        "const STYLE  = CONFIG.style;\n"
        "const LAYERS = CONFIG.layers;\n"
        "</script>"
    )


def _fetch_config_loader(config_url: str, bundle_url: str) -> str:
    return (
        "<script>\n"
        "let CONFIG, REGION, STYLE, LAYERS;\n"
        f"fetch({json.dumps(config_url)}).then(r => r.json()).then(c => {{\n"
        "  CONFIG = c; REGION = c.region; STYLE = c.style; LAYERS = c.layers;\n"
        "  const s = document.createElement('script');\n"
        f"  s.src = {json.dumps(bundle_url)};\n"
        "  document.body.appendChild(s);\n"
        "});\n"
        "</script>"
    )


def _inline_scripts() -> str:
    parts = []
    for js_file in _JS_FILES:
        js = (_PKG_DIR / js_file).read_text(encoding="utf-8")
        parts.append(f"<script>\n{js}\n</script>")
    return "\n".join(parts)


def _apply_shell(*, title: str, width: str, height: str,
                 config_loader: str, script_load: str) -> str:
    shell = _HTML_TEMPLATE.read_text(encoding="utf-8")
    return (
        shell
        .replace("{{TITLE}}", _html.escape(title))
        .replace("{{WIDTH}}", width)
        .replace("{{HEIGHT}}", height)
        .replace("{{CONFIG_LOADER}}", config_loader)
        .replace("{{SCRIPT_LOAD}}", script_load)
    )


def render_html(*, region, style, layers, title, subtitle,
                width, height, timestamps=None, assets=None,
                timeline_start=None) -> str:
    config = {
        "region": region, "style": style, "layers": layers,
        "title": title, "subtitle": subtitle,
        "timestamps": timestamps or [],
        "timeline_start": timeline_start,
        "assets": assets or {},
    }
    return _apply_shell(
        title=title, width=width, height=height,
        config_loader=_inline_config_loader(config),
        script_load=_inline_scripts(),
    )


def build_dist(*, region, style, layers, title, subtitle,
               timestamps=None, assets=None, output_dir: Path,
               timeline_start=None):
    """
    Build a deployable folder with separate JS/asset files.

    Output structure:
        output_dir/
          index.html
          terramap.js
          assets/        (heightmap.png, texture.png, *.glb)
          data/config.json
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "assets").mkdir(exist_ok=True)
    (output_dir / "data").mkdir(exist_ok=True)

    js_bundle = "\n".join(
        (_PKG_DIR / js_file).read_text(encoding="utf-8") for js_file in _JS_FILES
    )
    (output_dir / "terramap.js").write_text(js_bundle, encoding="utf-8")

    # Copy asset files referenced by filesystem path; pass through data URLs.
    dist_assets: Dict[str, Any] = {}
    for key, value in (assets or {}).items():
        if isinstance(value, str) and value.startswith("data:"):
            dist_assets[key] = value
        elif isinstance(value, (str, Path)) and Path(value).exists():
            src = Path(value)
            (output_dir / "assets" / src.name).write_bytes(src.read_bytes())
            dist_assets[key] = f"assets/{src.name}"
        else:
            dist_assets[key] = value

    # Extract any inlined GLB models (Model shape dicts) to assets/ and
    # rewrite the in-layer dict to reference them by URL instead. Walks
    # ``style`` and every entry in ``shape_map`` since a PointLayer may
    # carry a Model in either slot.
    dist_layers = []
    model_counter = [0]

    def _externalise(shape_dict):
        if not isinstance(shape_dict, dict):
            return shape_dict
        if shape_dict.get("kind") == "model" and "model_b64" in shape_dict:
            model_data = base64.b64decode(shape_dict["model_b64"])
            model_name = f"model_{model_counter[0]}.glb"
            model_counter[0] += 1
            (output_dir / "assets" / model_name).write_bytes(model_data)
            new_dict = {k: v for k, v in shape_dict.items() if k != "model_b64"}
            new_dict["model_url"] = f"assets/{model_name}"
            return new_dict
        return shape_dict

    for layer in layers:
        layer_copy = dict(layer)
        if isinstance(layer_copy.get("style"), dict):
            layer_copy["style"] = _externalise(layer_copy["style"])
        if isinstance(layer_copy.get("shape_map"), dict):
            layer_copy["shape_map"] = {
                k: _externalise(v) for k, v in layer_copy["shape_map"].items()
            }
        dist_layers.append(layer_copy)

    config = {
        "region": region, "style": style, "layers": dist_layers,
        "title": title, "subtitle": subtitle,
        "timestamps": timestamps or [],
        "timeline_start": timeline_start,
        "assets": dist_assets,
    }
    (output_dir / "data" / "config.json").write_text(
        json.dumps(config, default=str, indent=2), encoding="utf-8"
    )

    html_out = _apply_shell(
        title=title, width="100vw", height="100vh",
        config_loader=_fetch_config_loader("data/config.json", "terramap.js"),
        script_load="",
    )
    (output_dir / "index.html").write_text(html_out, encoding="utf-8")
    return output_dir
