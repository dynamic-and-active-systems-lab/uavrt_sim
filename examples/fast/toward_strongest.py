"""A simple adaptive search for the fast simulator: an example of the algorithm interface
(uavrt_sim/fast/sim.py), not a search method.

It flies one leg out from take-off on a heading, listening. Then it flies to where the drone was
when it heard the strongest report of the tag it is after, circles that point once, and ends over
the strongest point heard by then (the circle may have found a stronger one). If it heard nothing
on the leg, it ends there. Its estimate of the tag's position is the drone's position at the
strongest report.

Settings: tag_id (None: any tag), above_takeoff_m, speed_m_per_s, heading_deg and distance_m (the
outward leg), circle_radius_m, circle_points (waypoints per lap).
"""

from __future__ import annotations

import math

from rf_prop import geometry
from rf_prop.types import GeoPoint

from uavrt_sim.fast.kinematic import End, GoTo


class TowardStrongest:
    name = "toward_strongest"
    version = "1"

    def __init__(self, tag_id=None, above_takeoff_m=61.0, speed_m_per_s=5.0, heading_deg=90.0, distance_m=600.0,
                 circle_radius_m=50.0, circle_points=12):
        self.settings = {"tag_id": tag_id, "above_takeoff_m": above_takeoff_m, "speed_m_per_s": speed_m_per_s,
                         "heading_deg": heading_deg, "distance_m": distance_m, "circle_radius_m": circle_radius_m,
                         "circle_points": circle_points}
        self.phase = "start"
        self.best = None
        self.goal = None
        self.circle = []
        self.reports = 0

    def _offset(self, lat, lon, east_m, north_m):
        a, b, _ = geometry.enu_to_geodetic(east_m, north_m, 0.0, GeoPoint(lat, lon, 0.0))
        return float(a), float(b)

    def _goto(self, lat, lon):
        s = self.settings
        return GoTo(lat, lon, s["above_takeoff_m"], speed_m_per_s=s["speed_m_per_s"])

    def step(self, update):
        s = self.settings
        for r in update.reports:
            if s["tag_id"] is not None and r.tag_id != s["tag_id"]:
                continue
            self.reports += 1
            if self.best is None or r.snr_db > self.best.snr_db:
                self.best = r
        st = update.state
        if self.phase == "start":
            h = math.radians(s["heading_deg"])
            self.phase = "out"
            self.goal = self._offset(st.lat_deg, st.lon_deg, s["distance_m"] * math.sin(h), s["distance_m"] * math.cos(h))
            return self._goto(*self.goal)
        if not st.at_target:
            return None
        if self.phase == "out":
            if self.best is None:
                return End()  # heard nothing on the leg
            self.phase = "approach"
            return self._goto(self.best.lat_deg, self.best.lon_deg)
        if self.phase == "approach":
            c = (self.best.lat_deg, self.best.lon_deg)
            n, r = int(s["circle_points"]), float(s["circle_radius_m"])
            self.circle = [self._offset(c[0], c[1], r * math.sin(2 * math.pi * k / n), r * math.cos(2 * math.pi * k / n))
                           for k in range(n + 1)]
            self.phase = "circle"
            return self._goto(*self.circle.pop(0))
        if self.phase == "circle":
            if self.circle:
                return self._goto(*self.circle.pop(0))
            self.phase = "last"
            return self._goto(self.best.lat_deg, self.best.lon_deg)
        return End()

    def summary(self) -> dict:
        out = {"reports": self.reports, "phase": self.phase}
        if self.best is not None:
            out["estimates"] = {self.best.tag_id: {"lat_deg": self.best.lat_deg, "lon_deg": self.best.lon_deg,
                                                   "snr_db": self.best.snr_db}}
        return out
