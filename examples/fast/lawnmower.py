"""A lawnmower survey for the fast simulator: an example of the algorithm interface
(uavrt_sim/fast/sim.py), not a search method.

It climbs over the take-off point, flies parallel east-west lines across a box, the first along its
south edge, then returns over the take-off point and ends. That is how the Cumbria surveys of
2025-11-21 were flown: east-west lines about 61 m apart at about 6.7 m/s, at 61, 91 and 122 m above
take-off (validation/cumbria/tracks.csv, read by task w5-2). It ignores the reports while flying; at
the end its summary gives, per tag, the number of reports and the drone's position at the strongest
one, as a crude estimate of where the tag is.

Settings: the box (south_deg, north_deg, west_deg, east_deg), spacing_m, above_takeoff_m,
speed_m_per_s.
"""

from __future__ import annotations

import numpy as np

from rf_prop import geometry
from rf_prop.types import GeoPoint

from uavrt_sim.fast.kinematic import End, GoTo


class Lawnmower:
    name = "lawnmower"
    version = "1"

    def __init__(self, south_deg, north_deg, west_deg, east_deg, spacing_m=61.0, above_takeoff_m=61.0,
                 speed_m_per_s=6.7):
        self.settings = {"south_deg": south_deg, "north_deg": north_deg, "west_deg": west_deg, "east_deg": east_deg,
                         "spacing_m": spacing_m, "above_takeoff_m": above_takeoff_m, "speed_m_per_s": speed_m_per_s}
        self.waypoints = None
        self.i = 0
        self.best = {}  # tag id -> the strongest report so far
        self.count = {}

    def _plan(self, state) -> list:
        s = self.settings
        sw = GeoPoint(s["south_deg"], s["west_deg"], 0.0)
        e_max, n_max, _ = geometry.geodetic_to_enu(s["south_deg"], s["east_deg"], 0.0, sw)
        _, n_top, _ = geometry.geodetic_to_enu(s["north_deg"], s["west_deg"], 0.0, sw)
        e_max, n_top = float(e_max), float(n_top)
        lines = np.arange(0.0, n_top + 1e-6, float(s["spacing_m"]))
        pts = []
        for k, n in enumerate(lines):
            ends = (0.0, e_max) if k % 2 == 0 else (e_max, 0.0)
            pts += [(ends[0], n), (ends[1], n)]
        lat, lon, _ = geometry.enu_to_geodetic([p[0] for p in pts], [p[1] for p in pts], 0.0, sw)
        h, v = s["above_takeoff_m"], s["speed_m_per_s"]
        home = (state.lat_deg, state.lon_deg)
        wps = [GoTo(home[0], home[1], h, speed_m_per_s=v)]
        wps += [GoTo(float(a), float(b), h, speed_m_per_s=v) for a, b in zip(lat, lon)]
        wps.append(GoTo(home[0], home[1], h, speed_m_per_s=v))
        return wps

    def step(self, update):
        for r in update.reports:
            self.count[r.tag_id] = self.count.get(r.tag_id, 0) + 1
            if r.tag_id not in self.best or r.snr_db > self.best[r.tag_id].snr_db:
                self.best[r.tag_id] = r
        if self.waypoints is None:
            self.waypoints = self._plan(update.state)
            return self.waypoints[0]
        if update.state.at_target:
            self.i += 1
            if self.i >= len(self.waypoints):
                return End()
            return self.waypoints[self.i]
        return None

    def summary(self) -> dict:
        return {"reports": dict(sorted(self.count.items())),
                "estimates": {t: {"lat_deg": r.lat_deg, "lon_deg": r.lon_deg, "snr_db": r.snr_db}
                              for t, r in sorted(self.best.items())},
                "waypoints_reached": self.i}
