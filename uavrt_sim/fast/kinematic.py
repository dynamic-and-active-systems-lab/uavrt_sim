"""The kinematic drone: a point mass that follows commands within PX4's limits (INTERFACES section
13, "The drone"; DESIGN.md section 5). Task w5-2.

It flies in the take-off point's local east-north plane, with its height kept as height above
take-off (so a level command holds a constant height above sea level, as PX4 holds altitude; the
plane's own rise from the curved Earth, 3 cm at 600 m, does not enter). Positions in latitude and
longitude come from rf_prop's geometry.enu_to_geodetic with up = 0; heights above sea level follow
INTERFACES gap 3: the elevation model's ground at take-off + the GPS antenna's height on the landed
drone (logs.GPS_ANTENNA_ON_LANDED_DRONE_M) + the height above take-off.

**Commands** (one at a time; a new one replaces the last):

- GoTo(lat_deg, lon_deg, above_takeoff_m or amsl_m, speed_m_per_s, yaw_deg): fly to a point and
  stop there. With no height it keeps the height it has when commanded; with no speed it flies at
  the cruise speed.
- Hold(yaw_deg): brake to a stop at the least distance the acceleration limits allow, and stay.
- Velocity(east_m_per_s, north_m_per_s, up_m_per_s, yaw_deg): fly a velocity until the next command.
- End(): the algorithm is done (sim.py ends the run).

**Motion**, integrated every tick_s (default 0.02 s) with semi-implicit Euler steps. Horizontally,
the wanted velocity points at the target with the speed min(speed limit, sqrt(2 a d)) at distance d,
the speed from which the drone can still stop at the target with acceleration a (constant
deceleration, v^2 = 2 a d); the acceleration toward the wanted velocity is limited to a in size.
Vertically the same, with the climb and descent rates and the upward and downward accelerations
(braking a climb is a downward acceleration and the reverse). Within 1 cm of the target at under
5 cm/s it stops on the target.

**Ground under the drone.** The height above ground never goes below min_agl_m on purpose: the
vertical target is raised to min_agl_m above the highest ground at the drone's position and at its
position 1, 2, ... terrain_lookahead_s seconds ahead at its present velocity, checked every
TERRAIN_CHECK_S (0.5 s) of flight time, with the ground from the site's elevation model (rf_prop's Dem, the one the link uses). On
ground steeper than the climb rate allows it can still dip below; DroneState.agl_m and run.json's
min_agl_m (the lowest at the terrain checks) and below_min_agl_s (the time more than 0.5 m under
min_agl_m, counted at the checks; following a slope it lags by centimeters) say so. On the ground at the start, below min_agl_m, it climbs at once; run.json's min_agl_m counts from
the moment it first reaches min_agl_m.

**Heading** follows the horizontal velocity above 0.5 m/s, else stays as it is, unless the command
gives a yaw; it turns at the yaw-rate limit at most.

**Roll and pitch** from the acceleration the drone made in its last tick: the thrust carries the
drone's weight and makes its acceleration, so it points along (a_forward, a_right, g + a_up) in the
heading frame, and the tilt from vertical is arctan(a_horizontal / (g + a_up)), arctan(a / g) in
level flight (P. Corke, Robotics, Vision and Control, 2nd ed., Springer 2017, section 4.2, the
quadrotor's translational dynamics, with the thrust's vertical part balancing gravity and the
vertical acceleration). As Euler angles in PX4's order (yaw, then pitch, then roll; INTERFACES
section 2), pitch = atan2(-a_forward, g + a_up) (nose down to speed up) and roll =
atan2(a_right, sqrt(a_forward^2 + (g + a_up)^2)). The hanging antenna's own swing is left out
(DESIGN.md phase 5).

**Default limits**: PX4 v1.14.3 (commit 1dacb4c, the firmware of the Cumbria flights,
validation/cumbria/flights.yaml), the defaults in src/modules/mc_pos_control/mc_pos_control_params.c
for missions (auto modes): MPC_XY_CRUISE 5 m/s (speed when a GoTo gives none), MPC_XY_VEL_MAX
12 m/s, MPC_ACC_HOR 3 m/s^2, MPC_Z_V_AUTO_UP 3 m/s, MPC_Z_V_AUTO_DN 1.5 m/s, MPC_ACC_UP_MAX
4 m/s^2, MPC_ACC_DOWN_MAX 3 m/s^2, MPC_YAWRAUTO_MAX 45 deg/s. PX4's jerk limit (MPC_JERK_AUTO) and
its tilt limit (MPC_TILTMAX_AIR 45 deg, far above the 17 deg that 3 m/s^2 needs) are left out.
min_agl_m (10 m) and terrain_lookahead_s (5 s) are this simulator's own, not PX4's. No wind, no
position error: the drone draws no random numbers (stream "drone" stays unused).

**Pose table.** It writes a row every 1/pose_rate_hz seconds (default 10 Hz), each row rounded as a
pose table file holds it (drone.as_written), so the chain, fed these rows during the flight, sees
exactly what a replay of the written table sees.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields

import numpy as np

from rf_prop import geometry
from rf_prop.types import GeoPoint

from .drone import PoseTable, ReplayDrone, as_written, format_utc

# Standard acceleration of gravity, m/s^2 (3rd CGPM, 1901; ISO 80000-3:2019, item 3-9.2).
G_M_PER_S2 = 9.80665
PX4_VERSION = "v1.14.3 (commit 1dacb4cdef2d7145754fc788fa8dc482eed74b40)"
HEADING_FROM_VELOCITY_ABOVE_M_PER_S = 0.5
TERRAIN_CHECK_S = 0.5  # how often the ground ahead is looked up (a fixed schedule, not the algorithm's steps)
BELOW_FLOOR_TOLERANCE_M = 0.5  # below_min_agl_s counts only this far under min_agl_m (tracking lag on slopes)


@dataclass(frozen=True)
class Limits:
    """The drone's limits. Defaults: PX4 v1.14.3's multicopter mission defaults (module docstring)."""

    cruise_speed_m_per_s: float = 5.0  # MPC_XY_CRUISE
    max_speed_m_per_s: float = 12.0  # MPC_XY_VEL_MAX
    max_accel_m_per_s2: float = 3.0  # MPC_ACC_HOR
    climb_rate_m_per_s: float = 3.0  # MPC_Z_V_AUTO_UP
    descent_rate_m_per_s: float = 1.5  # MPC_Z_V_AUTO_DN
    up_accel_m_per_s2: float = 4.0  # MPC_ACC_UP_MAX
    down_accel_m_per_s2: float = 3.0  # MPC_ACC_DOWN_MAX
    yaw_rate_deg_per_s: float = 45.0  # MPC_YAWRAUTO_MAX
    min_agl_m: float = 10.0  # this simulator's own
    terrain_lookahead_s: float = 5.0  # this simulator's own

    def __post_init__(self):
        for f in fields(self):
            v = getattr(self, f.name)
            if not (isinstance(v, (int, float)) and math.isfinite(v) and v >= 0):
                raise ValueError(f"limit {f.name} must be a finite number >= 0, got {v!r}")
        for k in ("max_speed_m_per_s", "max_accel_m_per_s2", "climb_rate_m_per_s", "descent_rate_m_per_s",
                  "up_accel_m_per_s2", "down_accel_m_per_s2", "yaw_rate_deg_per_s"):
            if getattr(self, k) <= 0:
                raise ValueError(f"limit {k} must be > 0")

    @classmethod
    def from_dict(cls, d: dict | None) -> "Limits":
        d = dict(d or {})
        known = {f.name for f in fields(cls)}
        bad = set(d) - known
        if bad:
            raise ValueError(f"unknown drone limit(s) {sorted(bad)}; known: {sorted(known)}")
        return cls(**{k: float(v) for k, v in d.items()})


# --- commands ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GoTo:
    """Fly to a point and stop there. Give at most one of above_takeoff_m and amsl_m (neither: keep
    the present height). speed_m_per_s: horizontal speed (default the cruise speed), at most the
    speed limit. yaw_deg: hold this heading (default: along the velocity)."""

    lat_deg: float
    lon_deg: float
    above_takeoff_m: float | None = None
    amsl_m: float | None = None
    speed_m_per_s: float | None = None
    yaw_deg: float | None = None

    def __post_init__(self):
        if self.above_takeoff_m is not None and self.amsl_m is not None:
            raise ValueError("GoTo: give above_takeoff_m or amsl_m, not both")
        if self.speed_m_per_s is not None and not self.speed_m_per_s > 0:
            raise ValueError("GoTo: speed_m_per_s must be > 0")


@dataclass(frozen=True)
class Hold:
    """Brake to a stop and stay there. yaw_deg: turn to this heading (default: keep it)."""

    yaw_deg: float | None = None


@dataclass(frozen=True)
class Velocity:
    """Fly this velocity (limited by the speed and climb limits) until the next command."""

    east_m_per_s: float
    north_m_per_s: float
    up_m_per_s: float = 0.0
    yaw_deg: float | None = None


@dataclass(frozen=True)
class End:
    """The algorithm is done; the run ends at the present time."""


COMMANDS = (GoTo, Hold, Velocity, End)
COMMAND_LOG_COLUMNS = ("time_s", "command", "lat_deg", "lon_deg", "above_takeoff_m", "amsl_m", "speed_m_per_s",
                       "east_m_per_s", "north_m_per_s", "up_m_per_s", "yaw_deg")


def command_row(t_s: float, cmd) -> dict:
    """One row of the command log (sim.py): the command's name and its fields."""
    row = {"time_s": t_s, "command": type(cmd).__name__}
    row.update(asdict(cmd))
    return row


@dataclass(frozen=True)
class DroneState:
    """What the drone reports about itself at time t_s (the newest pose row; velocities unrounded)."""

    t_s: float
    lat_deg: float
    lon_deg: float
    amsl_m: float
    above_takeoff_m: float
    agl_m: float
    east_m_per_s: float
    north_m_per_s: float
    up_m_per_s: float
    roll_deg: float
    pitch_deg: float
    yaw_deg: float
    at_target: bool  # a GoTo's or Hold's point reached: within 1 m (3-D) and under 0.5 m/s


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def _toward(x: float, target: float, rate: float, a_brake: float) -> float:
    """Wanted velocity along one axis toward target: min(rate, sqrt(2 a d)) (module docstring)."""
    d = target - x
    return math.copysign(min(rate, math.sqrt(2.0 * a_brake * abs(d))), d)


class KinematicDrone:
    """The kinematic drone (module docstring). ground_amsl_m(lat_deg, lon_deg) -> array: the site's
    ground (rf_prop's Dem.elevation_amsl_m). base_amsl_m: height above sea level at 0 m above
    take-off (gap 3)."""

    def __init__(self, takeoff_lat_deg: float, takeoff_lon_deg: float, base_amsl_m: float, ground_amsl_m,
                 limits: Limits | None = None, pose_rate_hz: float = 10.0, tick_s: float = 0.02,
                 start_above_takeoff_m: float = 0.0, start_yaw_deg: float = 0.0,
                 start_utc: str = "2026-01-01T00:00:00.000Z"):
        self.limits = limits or Limits()
        self.origin = GeoPoint(float(takeoff_lat_deg), float(takeoff_lon_deg), 0.0)
        self.base_amsl_m = float(base_amsl_m)
        self._ground = ground_amsl_m
        if not pose_rate_hz > 0:
            raise ValueError("pose_rate_hz must be > 0")
        self.pose_rate_hz = float(pose_rate_hz)
        self.row_period_s = 1.0 / self.pose_rate_hz
        n = self.row_period_s / tick_s
        if abs(n - round(n)) > 1e-9 or round(n) < 1:
            raise ValueError(f"tick_s {tick_s} must divide the pose row period {self.row_period_s} s")
        self.ticks_per_row = int(round(n))
        self.tick_s = self.row_period_s / self.ticks_per_row
        self._ticks_per_check = max(1, int(round(TERRAIN_CHECK_S / self.tick_s)))
        self.start_utc = start_utc
        # Linear map from the east-north plane to latitude and longitude near the take-off point, from
        # rf_prop's own conversion; used only to look up the ground ahead (errors of millimeters over
        # kilometers). The pose rows use the exact conversion.
        la, lo, _ = geometry.enu_to_geodetic(np.array([0.0, 100.0, 0.0]), np.array([0.0, 0.0, 100.0]), 0.0, self.origin)
        self._dlat = ((la[1] - la[0]) / 100.0, (la[2] - la[0]) / 100.0)
        self._dlon = ((lo[1] - lo[0]) / 100.0, (lo[2] - lo[0]) / 100.0)
        # State: east, north (m), height above take-off (m), velocities, yaw, last acceleration.
        self.e = self.n = 0.0
        self.h = float(start_above_takeoff_m)
        self.ve = self.vn = self.vh = 0.0
        self.ae = self.an = self.ah = 0.0
        self.yaw = _wrap_deg(float(start_yaw_deg))
        self.k = 0  # rows written
        self.cmd = Hold()
        self._target = (0.0, 0.0, self.h)
        self._speed = self.limits.max_speed_m_per_s
        self._floor_h = -math.inf
        self.min_agl_m = math.inf  # lowest height above ground at the terrain checks (module docstring)
        self._above_floor_once = False
        self.below_min_agl_s = 0.0  # time below min_agl_m at the terrain checks, once it was reached
        self._rows = np.empty((1024, 7))  # the pose rows as written, grown as needed
        self._replay: ReplayDrone | None = None
        self._update_floor()
        self._write_row()

    # --- commands -----------------------------------------------------------------------------

    def command(self, cmd) -> None:
        L = self.limits
        if isinstance(cmd, GoTo):
            e, n = self._to_plane(cmd.lat_deg, cmd.lon_deg)
            if cmd.above_takeoff_m is not None:
                h = float(cmd.above_takeoff_m)
            elif cmd.amsl_m is not None:
                h = float(cmd.amsl_m) - self.base_amsl_m
            else:
                h = self.h
            self._target = (e, n, h)
            self._speed = min(cmd.speed_m_per_s or L.cruise_speed_m_per_s, L.max_speed_m_per_s)
        elif isinstance(cmd, Hold):
            # The stopping point: v |v| / (2 a) ahead on each axis (constant deceleration).
            sp = math.hypot(self.ve, self.vn)
            stop = sp / (2.0 * L.max_accel_m_per_s2)
            a_v = L.down_accel_m_per_s2 if self.vh > 0 else L.up_accel_m_per_s2
            self._target = (self.e + self.ve * stop, self.n + self.vn * stop, self.h + self.vh * abs(self.vh) / (2.0 * a_v))
            self._speed = L.max_speed_m_per_s
        elif isinstance(cmd, Velocity):
            pass
        elif isinstance(cmd, End):
            return
        else:
            raise TypeError(f"not a drone command: {cmd!r}; commands are {[c.__name__ for c in COMMANDS]}")
        self.cmd = cmd

    def _to_plane(self, lat_deg: float, lon_deg: float) -> tuple[float, float]:
        e, n, _ = geometry.geodetic_to_enu(lat_deg, lon_deg, 0.0, self.origin)
        return float(e), float(n)

    # --- motion -------------------------------------------------------------------------------

    def _update_floor(self) -> None:
        L = self.limits
        taus = np.arange(0.0, L.terrain_lookahead_s + 1e-9, 1.0)
        e = self.e + self.ve * taus
        n = self.n + self.vn * taus
        lat = self.origin.lat_deg + self._dlat[0] * e + self._dlat[1] * n
        lon = self.origin.lon_deg + self._dlon[0] * e + self._dlon[1] * n
        try:
            g = np.asarray(self._ground(lat, lon), dtype=float)
        except ValueError as ex:
            raise ValueError(f"the drone at {self.k * self.row_period_s:.1f} s (east {self.e:.0f} m, north "
                             f"{self.n:.0f} m of take-off) or {L.terrain_lookahead_s:g} s ahead of it left the "
                             f"site's elevation data: {ex}") from ex
        self._floor_h = float(np.max(g)) + L.min_agl_m - self.base_amsl_m
        agl = self.base_amsl_m + self.h - float(g[0])
        # The lowest height above ground at these checks, once the drone has first climbed to min_agl_m.
        self._above_floor_once |= agl >= L.min_agl_m - 0.01
        if self._above_floor_once:
            self.min_agl_m = min(self.min_agl_m, agl)
            if agl < L.min_agl_m - BELOW_FLOOR_TOLERANCE_M:
                self.below_min_agl_s += TERRAIN_CHECK_S

    def _tick(self, dt: float) -> None:
        L = self.limits
        cmd = self.cmd
        # Horizontal.
        if isinstance(cmd, Velocity):
            we, wn = float(cmd.east_m_per_s), float(cmd.north_m_per_s)
            s = math.hypot(we, wn)
            if s > L.max_speed_m_per_s:
                we, wn = we * L.max_speed_m_per_s / s, wn * L.max_speed_m_per_s / s
        else:
            de, dn = self._target[0] - self.e, self._target[1] - self.n
            d = math.hypot(de, dn)
            if d < 0.01 and math.hypot(self.ve, self.vn) < 0.05:
                self.e, self.n = self._target[0], self._target[1]
                self.ve = self.vn = 0.0
                we = wn = 0.0
                d = 0.0
            if d > 0.0:
                w = min(self._speed, math.sqrt(2.0 * L.max_accel_m_per_s2 * d))
                we, wn = w * de / d, w * dn / d
            else:
                we = wn = 0.0
        ae, an = (we - self.ve) / dt, (wn - self.vn) / dt
        a = math.hypot(ae, an)
        if a > L.max_accel_m_per_s2:
            ae, an = ae * L.max_accel_m_per_s2 / a, an * L.max_accel_m_per_s2 / a
        # Vertical, with the floor.
        floor_w = _toward(self.h, self._floor_h, L.climb_rate_m_per_s, L.down_accel_m_per_s2) \
            if self.h < self._floor_h else _toward(self.h, self._floor_h, L.descent_rate_m_per_s, L.up_accel_m_per_s2)
        if isinstance(cmd, Velocity):
            wh = min(max(float(cmd.up_m_per_s), -L.descent_rate_m_per_s), L.climb_rate_m_per_s)
            wh = max(wh, floor_w)
        else:
            th = max(self._target[2], self._floor_h)
            if abs(th - self.h) < 0.01 and abs(self.vh) < 0.05:
                self.h, self.vh = th, 0.0
            if th >= self.h:
                wh = _toward(self.h, th, L.climb_rate_m_per_s, L.down_accel_m_per_s2)
            else:
                wh = _toward(self.h, th, L.descent_rate_m_per_s, L.up_accel_m_per_s2)
        ah = min(max((wh - self.vh) / dt, -L.down_accel_m_per_s2), L.up_accel_m_per_s2)
        # Semi-implicit Euler.
        self.ve += ae * dt
        self.vn += an * dt
        self.vh += ah * dt
        self.e += self.ve * dt
        self.n += self.vn * dt
        self.h += self.vh * dt
        self.ae, self.an, self.ah = ae, an, ah
        # Heading.
        want = getattr(cmd, "yaw_deg", None)
        if want is None and math.hypot(self.ve, self.vn) > HEADING_FROM_VELOCITY_ABOVE_M_PER_S:
            want = math.degrees(math.atan2(self.ve, self.vn))
        if want is not None:
            dy = _wrap_deg(float(want) - self.yaw)
            step = L.yaw_rate_deg_per_s * dt
            self.yaw = _wrap_deg(self.yaw + max(-step, min(step, dy)))

    def attitude_deg(self) -> tuple[float, float]:
        """(roll, pitch) from the last tick's acceleration (module docstring)."""
        y = math.radians(self.yaw)
        a_f = self.ae * math.sin(y) + self.an * math.cos(y)
        a_r = self.ae * math.cos(y) - self.an * math.sin(y)
        up = G_M_PER_S2 + self.ah
        return math.degrees(math.atan2(a_r, math.hypot(a_f, up))), math.degrees(math.atan2(-a_f, up))

    def _write_row(self) -> None:
        lat, lon, _ = geometry.enu_to_geodetic(self.e, self.n, 0.0, self.origin)
        roll, pitch = self.attitude_deg()
        t = self.k * self.row_period_s
        if self.k == self._rows.shape[0]:
            self._rows = np.concatenate([self._rows, np.empty_like(self._rows)])
        self._rows[self.k] = as_written((t, float(lat), float(lon), self.base_amsl_m + self.h, roll, pitch, self.yaw))
        self.k += 1
        self._replay = None

    def advance_rows(self, n_rows: int) -> list[float]:
        """Fly n_rows pose rows on; returns their times."""
        out = []
        for _ in range(int(n_rows)):
            for _ in range(self.ticks_per_row):
                self._tick(self.tick_s)
            if (self.k * self.ticks_per_row) % self._ticks_per_check == 0:
                self._update_floor()
            self._write_row()
            out.append(float(self._rows[self.k - 1, 0]))
        return out

    # --- what it reports ----------------------------------------------------------------------

    @property
    def rows(self) -> np.ndarray:
        """The pose rows so far, as written (time_s, lat, lon, amsl, roll, pitch, yaw)."""
        return self._rows[:self.k]

    @property
    def t_s(self) -> float:
        return float(self._rows[self.k - 1, 0])

    def state(self) -> DroneState:
        t, lat, lon, amsl, roll, pitch, yaw = (float(x) for x in self._rows[self.k - 1])
        ground = float(np.asarray(self._ground(np.array([lat]), np.array([lon])), dtype=float)[0])
        if isinstance(self.cmd, Velocity):
            at = False
        else:
            d = math.dist((self.e, self.n, self.h), self._target[:2] + (max(self._target[2], self._floor_h),))
            at = d < 1.0 and math.sqrt(self.ve ** 2 + self.vn ** 2 + self.vh ** 2) < 0.5
        return DroneState(t, lat, lon, amsl, amsl - self.base_amsl_m, amsl - ground, self.ve, self.vn, self.vh,
                          roll, pitch, yaw, at)

    def table(self, source: str | None = None) -> PoseTable:
        a = self.rows
        comments = {"start_utc": self.start_utc,
                    "source": source or f"kinematic drone (uavrt_sim.fast.kinematic), {self.pose_rate_hz:g} rows a second"}
        return PoseTable(comments, *(a[:, i].copy() for i in range(7)))

    def replay(self) -> ReplayDrone:
        """The rows so far as a replay drone, which is what the chain is stepped with."""
        if self._replay is None:
            self._replay = ReplayDrone(self.table())
        return self._replay

    def describe(self) -> dict:
        """For run.json: the limits, rates, start and the lowest height above ground reached."""
        return {"source": "kinematic", "px4_defaults": PX4_VERSION, "limits": asdict(self.limits),
                "pose_rate_hz": self.pose_rate_hz, "tick_s": self.tick_s, "start_utc": self.start_utc,
                "min_agl_m": round(self.min_agl_m, 3) if math.isfinite(self.min_agl_m) else None,
                "below_min_agl_s": self.below_min_agl_s,
                "chain_steps": "each pose-table row"}


def check_start_utc(text: str) -> str:
    """start_utc as the pose table writes it (milliseconds, Z)."""
    from .drone import parse_utc
    return format_utc(parse_utc(text))


__all__ = ["COMMANDS", "COMMAND_LOG_COLUMNS", "DroneState", "End", "G_M_PER_S2", "GoTo", "Hold", "KinematicDrone",
           "Limits", "PX4_VERSION", "Velocity", "check_start_utc", "command_row"]
