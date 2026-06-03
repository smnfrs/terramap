"""Visual style presets for TerraMap."""
from __future__ import annotations
from typing import Any, Dict

STYLES: Dict[str, Dict[str, Any]] = {
    "strategy-dark": {
        "name": "Strategy Dark",
        "background": "#1a2a3a", "fog_color": "#1a2a3a", "fog_density": 0.012,
        "water_color": "#1f4773", "water_opacity": 0.75,
        "ambient_color": "#4466aa", "ambient_intensity": 0.4,
        "sun_color": "#ffeedd", "sun_intensity": 1.6, "sun_position": [20, 30, 15],
        "fill_color": "#88aacc", "fill_intensity": 0.3,
        "terrain_colors": {
            "lowland": [0.35, 0.42, 0.28], "hills": [0.45, 0.38, 0.22],
            "mountain": [0.55, 0.48, 0.42], "peak": [0.65, 0.63, 0.60],
            "water": [0.12, 0.22, 0.35],
        },
        "terrain_roughness": 0.85, "grid_opacity": 0.06,
        "ui_text_color": "#c8d8e8",
        "ui_bg": "rgba(10,18,28,0.85)", "ui_border": "rgba(100,140,180,0.2)",
    },
    "parchment": {
        "name": "Parchment",
        "background": "#f5ead0", "fog_color": "#f5ead0", "fog_density": 0.008,
        "water_color": "#7ca8c4", "water_opacity": 0.85,
        "ambient_color": "#fff8e8", "ambient_intensity": 0.5,
        "sun_color": "#fff0d0", "sun_intensity": 1.2, "sun_position": [25, 35, 10],
        "fill_color": "#ccbb99", "fill_intensity": 0.4,
        "terrain_colors": {
            "lowland": [0.72, 0.68, 0.52], "hills": [0.62, 0.56, 0.42],
            "mountain": [0.55, 0.50, 0.42], "peak": [0.80, 0.76, 0.70],
            "water": [0.48, 0.62, 0.72],
        },
        "terrain_roughness": 0.9, "grid_opacity": 0.1,
        "ui_text_color": "#3a2e1e",
        "ui_bg": "rgba(245,234,208,0.9)", "ui_border": "rgba(120,100,70,0.3)",
    },
    "satellite": {
        "name": "Satellite",
        "background": "#0a0e14", "fog_color": "#0a0e14", "fog_density": 0.015,
        "water_color": "#0a1828", "water_opacity": 0.95,
        "ambient_color": "#334466", "ambient_intensity": 0.3,
        "sun_color": "#ffffff", "sun_intensity": 1.8, "sun_position": [15, 40, 20],
        "fill_color": "#445566", "fill_intensity": 0.2,
        "terrain_colors": {
            "lowland": [0.22, 0.32, 0.18], "hills": [0.30, 0.28, 0.18],
            "mountain": [0.40, 0.38, 0.32], "peak": [0.75, 0.73, 0.72],
            "water": [0.04, 0.10, 0.18],
        },
        "terrain_roughness": 0.75, "grid_opacity": 0.04,
        "ui_text_color": "#a0b0c0",
        "ui_bg": "rgba(5,10,18,0.9)", "ui_border": "rgba(60,80,120,0.3)",
    },
}

def get_style(name: str) -> Dict[str, Any]:
    if name not in STYLES:
        raise ValueError(f"Unknown style '{name}'. Available: {', '.join(STYLES.keys())}")
    return STYLES[name]
