"""Geographic region definitions."""
from __future__ import annotations
from typing import Any, Dict

REGIONS: Dict[str, Dict[str, Any]] = {
    "europe": {
        # EU-focused frame: cuts Russia, Turkey, Caucasus, Cyprus, Iceland,
        # and most of North Africa for a cleaner political shape.
        "name": "Europe", "lon_min": -11, "lon_max": 32, "lat_min": 35, "lat_max": 71,
        "terrain_w": 48, "terrain_d": 40,
        "camera_distance": 40, "camera_phi": 0.28, "camera_theta": 0.1,
        "water_depth": -0.15, "ocean_pedestal_depth": -0.10,
    },
    "world": {
        "name": "World", "lon_min": -180, "lon_max": 180, "lat_min": -60, "lat_max": 80,
        "terrain_w": 100, "terrain_d": 50,
        "camera_distance": 60, "camera_phi": 0.3, "camera_theta": 0.0,
        "water_depth": -0.10, "ocean_pedestal_depth": -0.07,
    },
    "germany": {
        "name": "Germany", "lon_min": 5.5, "lon_max": 15.5, "lat_min": 47, "lat_max": 55,
        "terrain_w": 25, "terrain_d": 20,
        "camera_distance": 26, "camera_phi": 0.32, "camera_theta": 0.1,
        "water_depth": -0.02, "ocean_pedestal_depth": -0.015,
    },
    "uk": {
        "name": "United Kingdom",
        "lon_min": -8.5, "lon_max": 2.0, "lat_min": 49.5, "lat_max": 61,
        "terrain_w": 22, "terrain_d": 26,
        "camera_distance": 28, "camera_phi": 0.32, "camera_theta": 0.05,
        "water_depth": -0.02, "ocean_pedestal_depth": -0.015,
    },
    "usa": {
        # Continental US only (CONUS). Alaska and Hawaii out of scope.
        "name": "United States",
        "lon_min": -125, "lon_max": -67, "lat_min": 24, "lat_max": 50,
        "terrain_w": 70, "terrain_d": 32,
        "camera_distance": 60, "camera_phi": 0.3, "camera_theta": 0.05,
        "water_depth": -0.15, "ocean_pedestal_depth": -0.10,
    },
    "north-america": {
        "name": "North America", "lon_min": -170, "lon_max": -50, "lat_min": 15, "lat_max": 75,
        "terrain_w": 70, "terrain_d": 45,
        "camera_distance": 50, "camera_phi": 0.28, "camera_theta": 0.1,
    },
    "asia": {
        "name": "Asia", "lon_min": 25, "lon_max": 150, "lat_min": -10, "lat_max": 60,
        "terrain_w": 80, "terrain_d": 50,
        "camera_distance": 55, "camera_phi": 0.28, "camera_theta": 0.0,
    },
}

def get_region(name: str) -> Dict[str, Any]:
    if name not in REGIONS:
        raise ValueError(f"Unknown region '{name}'. Available: {', '.join(REGIONS.keys())}")
    return REGIONS[name]
