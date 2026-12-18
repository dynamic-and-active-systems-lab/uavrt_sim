"""A small synthetic setup for tests and examples: a flat site (a GeoTIFF at 100 m above sea level,
1 arc-second cells), a two-tag scenario using the Cumbria detection settings, and a straight-line
pose table. It needs no downloaded data, so the tests run offline. Nothing here is a model.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

from rf_prop import geometry
from rf_prop.types import GeoPoint

from .drone import PoseTable, format_utc, write_pose_table

LAT0, LON0 = 54.43, -2.96
GROUND_AMSL_M = 100.0


def make_site(folder: Path, half_size_cells: int = 900) -> Path:
    import rasterio
    from rasterio.transform import from_origin

    folder.mkdir(parents=True, exist_ok=True)
    d = 1.0 / 3600.0
    n = 2 * half_size_cells
    west, north = LON0 - n * d / 2, LAT0 + n * d / 2
    tif = folder / "flat.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32", crs="EPSG:4326",
                       transform=from_origin(west, north, d, d)) as dst:
        dst.write(np.full((n, n), GROUND_AMSL_M, dtype="float32"), 1)
    span = 0.8 * half_size_cells * d
    site = {
        "name": "flat-fast-test",
        "reference": {"lat_deg": LAT0, "lon_deg": LON0},
        "bounds": {"south_deg": LAT0 - span / 2, "north_deg": LAT0 + span / 2,
                   "west_deg": LON0 - span / 2, "east_deg": LON0 + span / 2},
        "elevation_sources": [{"name": "flat", "type": "file", "path": str(tif), "vertical_datum": "egm2008",
                               "surface": "bare_earth"}],
        "default_elevation": ["flat"],
        "ground_type": "medium_dry_ground",
    }
    p = folder / "site.yaml"
    p.write_text(yaml.safe_dump(site, sort_keys=False))
    return p


def make_scenario(folder: Path, seed: int = 3, noise_dbm_per_hz: float = -158.0, eirp_dbm=(-25.0, -15.0),
                  fading: dict | None = None, level_jitter_db: float = 1.4, interval_s: float = 1.505,
                  detector: dict | None = None, tags: list | None = None, name: str = "fast-test") -> Path:
    """Two tags 150 m apart near the site's reference point, 30 ms pulses, uavrt_detection's Cumbria
    settings (one per tag), an isotropic antenna 5 m below the drone, an Airspy Mini receiver."""
    site = make_site(folder)
    if tags is None:
        tags = []
        for i, (tid, dn, setting, off) in enumerate((("A", -75.0, "cumbria_tag_a", -1800.0),
                                                     ("B", 75.0, "cumbria_tag_b", -665.0))):
            lat = LAT0 + dn / 111_200.0
            tags.append({"id": tid, "lat_deg": lat, "lon_deg": LON0, "height_agl_m": 0.05,
                         "frequency_hz": 173.705e6 + 169e3 * i, "eirp_dbm": eirp_dbm[i], "polarization": "horizontal",
                         "pulse": {"width_s": 0.030, "frequency_offset_hz": off, "level_jitter_db": level_jitter_db},
                         "timing": {"interval_s": interval_s, "interval_error_s": 0.0009},
                         "detector_setting": setting})
    sc = {"name": name, "seed": seed, "site": "site.yaml", "tags": tags,
          "receiver": {"type": "airspy_mini", "noise_floor_dbm_per_hz": noise_dbm_per_hz, "cable_loss_db": 0.0,
                       "detector": detector or {"model": "uavrt_detection", "setting": "cumbria_tag_a"},
                       "antenna": {"pattern": "isotropic", "mount": "hanging", "height_below_drone_m": 5.0}},
          "takeoff": {"lat_deg": LAT0 - 0.004, "lon_deg": LON0}}
    if fading is not None:
        sc["fading"] = fading
    p = folder / "scenario.yaml"
    p.write_text(yaml.safe_dump(sc, sort_keys=False))
    assert site.parent == p.parent
    return p


def straight_line(folder: Path, duration_s: float = 240.0, step_s: float = 1.0, height_agl_m: float = 60.0,
                  speed_m_s: float = 5.0, start_utc_unix_s: float = 1763723343.0, max_gap_s=None,
                  drop: tuple[float, float] | None = None) -> Path:
    """A level pass from 600 m south of the reference point northward, one row per step_s; drop
    leaves out the rows in a time window (to make a gap)."""
    t = np.arange(0.0, duration_s + 1e-9, step_s)
    if drop is not None:
        t = t[(t < drop[0]) | (t > drop[1])]
    north = -600.0 + speed_m_s * t
    lat, lon, _ = geometry.enu_to_geodetic(np.zeros_like(north), north, np.zeros_like(north), GeoPoint(LAT0, LON0, 0.0))
    comments = {"start_utc": format_utc(start_utc_unix_s), "source": "synthetic straight line (uavrt_sim.fast.synthetic)"}
    if max_gap_s is not None:
        comments["max_gap_s"] = max_gap_s
    tab = PoseTable(comments, t, np.asarray(lat), np.asarray(lon), np.full_like(t, GROUND_AMSL_M + height_agl_m),
                    np.zeros_like(t), np.zeros_like(t), np.full_like(t, 0.5))
    p = folder / "poses.csv"
    write_pose_table(p, tab)
    return p
