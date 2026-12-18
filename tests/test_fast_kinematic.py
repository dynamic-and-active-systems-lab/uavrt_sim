"""The kinematic drone (uavrt_sim/fast/kinematic.py), on ground given as a function, so no site is
needed. Tolerances are stated where used; most are exact or set by the pose table's rounding
(1e-7 degrees, 1 cm, 0.01 degree) and the 0.02 s tick."""

import math

import numpy as np
import pytest

from rf_prop import geometry
from rf_prop.types import GeoPoint
from uavrt_sim.fast import kinematic as kin
from uavrt_sim.fast.drone import ReplayDrone, read_pose_table, write_pose_table

LAT0, LON0, GROUND = 54.43, -2.96, 100.0


def flat(lat, lon):
    return np.full(np.shape(lat), GROUND)


def drone(ground=flat, **kw):
    kw.setdefault("start_above_takeoff_m", 30.0)
    return kin.KinematicDrone(LAT0, LON0, GROUND + 0.3, ground, **kw)


def point(east_m, north_m):
    lat, lon, _ = geometry.enu_to_geodetic(east_m, north_m, 0.0, GeoPoint(LAT0, LON0, 0.0))
    return float(lat), float(lon)


def fly(d, cmd, seconds):
    """Command, then fly; returns the drone's state after every row."""
    d.command(cmd)
    out = []
    for _ in range(int(round(seconds * d.pose_rate_hz))):
        d.advance_rows(1)
        out.append((d.state(), d.ve, d.vn, d.vh, d.ae, d.an, d.ah))
    return out


def test_defaults_are_px4_v1_14_3():
    """The defaults, written out from PX4 v1.14.3's mc_pos_control_params.c (commit 1dacb4c, read
    by task w5-2), and the simulator's own two."""
    L = kin.Limits()
    assert (L.cruise_speed_m_per_s, L.max_speed_m_per_s, L.max_accel_m_per_s2) == (5.0, 12.0, 3.0)  # MPC_XY_CRUISE, MPC_XY_VEL_MAX, MPC_ACC_HOR
    assert (L.climb_rate_m_per_s, L.descent_rate_m_per_s) == (3.0, 1.5)  # MPC_Z_V_AUTO_UP, MPC_Z_V_AUTO_DN
    assert (L.up_accel_m_per_s2, L.down_accel_m_per_s2) == (4.0, 3.0)  # MPC_ACC_UP_MAX, MPC_ACC_DOWN_MAX
    assert L.yaw_rate_deg_per_s == 45.0  # MPC_YAWRAUTO_MAX
    assert (L.min_agl_m, L.terrain_lookahead_s) == (10.0, 5.0)
    assert kin.Limits.from_dict({"max_accel_m_per_s2": 2}).max_accel_m_per_s2 == 2.0
    with pytest.raises(ValueError):
        kin.Limits.from_dict({"top_speed": 3})
    with pytest.raises(ValueError):
        kin.Limits(max_speed_m_per_s=0)


def test_goto_leg_speed_acceleration_and_time():
    """A 500 m leg east at 5 m/s: speed never above 5 m/s, acceleration never above 3 m/s^2 (both
    to 1e-9), it stops on the point, and it takes d/v + v/a = 101.67 s (a trapezoid: speeding up and
    braking at 3 m/s^2), within 0.2 s (10 ticks)."""
    d = drone()
    lat, lon = point(500.0, 0.0)
    rows = fly(d, kin.GoTo(lat, lon, 30.0), 120.0)
    sp = np.array([math.hypot(r[1], r[2]) for r in rows])
    acc = np.array([math.hypot(r[4], r[5]) for r in rows])
    assert sp.max() <= 5.0 + 1e-9 and sp.max() > 4.99
    assert acc.max() <= 3.0 + 1e-9
    arrive = next(r[0].t_s for r in rows if r[0].at_target)
    assert abs(arrive - (500 / 5 + 5 / 3)) < 0.2
    s = rows[-1][0]
    e, n, _ = geometry.geodetic_to_enu(s.lat_deg, s.lon_deg, 0.0, GeoPoint(LAT0, LON0, 0.0))
    assert abs(float(e) - 500.0) < 0.02 and abs(float(n)) < 0.02  # the table's 1e-7 degrees
    assert s.above_takeoff_m == pytest.approx(30.0, abs=0.005) and s.agl_m == pytest.approx(30.3, abs=0.005)


def test_climb_and_descent_rates():
    """Up 60 m and down again: vertical speed between -1.5 and +3 m/s, vertical acceleration
    between -3 and +4 m/s^2 (to 1e-9), and it ends at the height commanded (to the table's 1 cm)."""
    d = drone()
    rows = fly(d, kin.GoTo(LAT0, LON0, 90.0), 40.0) + fly(d, kin.GoTo(LAT0, LON0, 30.0), 60.0)
    vh = np.array([r[3] for r in rows])
    ah = np.array([r[6] for r in rows])
    assert vh.max() <= 3.0 + 1e-9 and vh.min() >= -1.5 - 1e-9
    assert vh.max() > 2.99 and vh.min() < -1.49
    assert ah.max() <= 4.0 + 1e-9 and ah.min() >= -3.0 - 1e-9
    assert rows[-1][0].above_takeoff_m == pytest.approx(30.0, abs=0.01)


def test_tilt_from_acceleration():
    """Speeding up east at 3 m/s^2, heading east: pitch = -atan(3 / 9.80665) = -17.01 degrees, roll 0
    (to the table's 0.01 degree). Speeding up north while heading east (yaw held at 90 by command):
    a = 3 m/s^2 to the left, roll = -atan(3 / 9.80665)."""
    d = drone(start_yaw_deg=90.0)
    lat, lon = point(500.0, 0.0)
    s = fly(d, kin.GoTo(lat, lon, 30.0, yaw_deg=90.0), 1.0)[-1][0]
    want = math.degrees(math.atan(3.0 / kin.G_M_PER_S2))
    assert s.pitch_deg == pytest.approx(-want, abs=0.006) and s.roll_deg == pytest.approx(0.0, abs=0.006)
    d = drone(start_yaw_deg=90.0)
    lat, lon = point(0.0, 500.0)
    s = fly(d, kin.GoTo(lat, lon, 30.0, yaw_deg=90.0), 1.0)[-1][0]
    assert s.roll_deg == pytest.approx(-want, abs=0.006) and s.pitch_deg == pytest.approx(0.0, abs=0.006)


def test_heading_follows_velocity_at_the_yaw_rate():
    """From heading north, a leg to the south-east: the heading turns at no more than 45 deg/s
    (0.01 degree for rounding) and settles at 135 degrees."""
    d = drone(start_yaw_deg=0.0)
    lat, lon = point(300.0, -300.0)
    rows = fly(d, kin.GoTo(lat, lon, 30.0), 30.0)
    yaw = np.array([r[0].yaw_deg for r in rows])
    step = np.abs((np.diff(yaw) + 180) % 360 - 180)
    assert step.max() <= 45.0 * 0.1 + 0.01
    assert yaw[-1] == pytest.approx(135.0, abs=0.01)


def test_hold_brakes_to_its_stopping_point():
    """At 5 m/s east, Hold: it stops v^2 / 2a = 4.17 m on (within 0.1 m: braking starts at the
    tick after the command) and stays there."""
    d = drone()
    lat, lon = point(1000.0, 0.0)
    fly(d, kin.GoTo(lat, lon, 30.0), 20.0)
    e0 = d.e
    rows = fly(d, kin.Hold(), 10.0)
    assert d.e - e0 == pytest.approx(25 / 6, abs=0.1)
    assert rows[-1][0].at_target and math.hypot(d.ve, d.vn) == 0.0
    e1 = d.e
    fly(d, kin.Hold(), 5.0)
    assert abs(d.e - e1) < 0.1


def test_velocity_command_is_limited():
    """Velocity 20 m/s north, 5 m/s up: flown at 12 m/s and 3 m/s."""
    d = drone()
    rows = fly(d, kin.Velocity(0.0, 20.0, 5.0), 15.0)
    assert rows[-1][2] == pytest.approx(12.0) and rows[-1][3] == pytest.approx(3.0)
    assert not rows[-1][0].at_target


def test_minimum_height_over_rising_ground():
    """Ground rising 1 m per 10 m northward, a leg north at 10 m above take-off and 5 m/s: the floor
    (10 m above the highest ground now and up to 5 s ahead) lifts it, and it never comes within
    min_agl_m - 0.5 m of the ground under it. A 60 m cliff at 300 m is too steep to climb: it dips
    below the floor and below_min_agl_s says for how long."""
    def slope(lat, lon):
        _, n, _ = geometry.geodetic_to_enu(lat, lon, 0.0, GeoPoint(LAT0, LON0, 0.0))
        return GROUND + np.maximum(np.asarray(n, float), 0.0) * 0.1

    d = drone(ground=slope, start_above_takeoff_m=10.0)
    lat, lon = point(0.0, 400.0)
    rows = fly(d, kin.GoTo(lat, lon, 10.0), 100.0)
    agl = np.array([r[0].agl_m for r in rows])
    assert agl.min() >= 10.0 - 0.5 and d.describe()["below_min_agl_s"] == 0.0
    assert rows[-1][0].above_takeoff_m > 45.0  # 40 m of rise + the floor

    def cliff(lat, lon):
        _, n, _ = geometry.geodetic_to_enu(lat, lon, 0.0, GeoPoint(LAT0, LON0, 0.0))
        return GROUND + np.where(np.asarray(n, float) > 300.0, 60.0, 0.0)

    d = drone(ground=cliff, start_above_takeoff_m=10.0)
    fly(d, kin.GoTo(lat, lon, 10.0), 120.0)
    assert d.describe()["below_min_agl_s"] > 0 and d.describe()["min_agl_m"] < 10.0


def test_take_off_from_the_ground_climbs_to_the_floor():
    d = drone(start_above_takeoff_m=0.0)
    rows = fly(d, kin.Hold(), 10.0)
    assert rows[-1][0].agl_m == pytest.approx(10.0, abs=0.01)


def test_pose_rows_are_as_written(tmp_path):
    """The rows the chain is fed equal the written table read back, to the last bit; the table
    replays them."""
    d = drone()
    lat, lon = point(200.0, 100.0)
    fly(d, kin.GoTo(lat, lon, 50.0), 30.0)
    write_pose_table(tmp_path / "p.csv", d.table())
    t = read_pose_table(tmp_path / "p.csv")
    a = d.rows
    for i, k in enumerate(("time_s", "lat_deg", "lon_deg", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg")):
        assert np.array_equal(getattr(t, k), a[:, i]), k
    assert t.time_s[1] == 0.1 and t.comments["start_utc"] == "2026-01-01T00:00:00.000Z"
    r = ReplayDrone(t)
    q = r.poses_at(np.array([12.34]))
    assert np.isfinite(q["lat_deg"][0])


def test_leaving_the_elevation_data():
    def edge(lat, lon):
        _, n, _ = geometry.geodetic_to_enu(lat, lon, 0.0, GeoPoint(LAT0, LON0, 0.0))
        if np.any(np.asarray(n) > 100.0):
            raise ValueError("not covered")
        return np.full(np.shape(lat), GROUND)

    d = drone(ground=edge)
    lat, lon = point(0.0, 500.0)
    with pytest.raises(ValueError, match="left the site's elevation data"):
        fly(d, kin.GoTo(lat, lon, 30.0), 60.0)


def test_bad_commands():
    with pytest.raises(ValueError):
        kin.GoTo(LAT0, LON0, above_takeoff_m=10.0, amsl_m=200.0)
    with pytest.raises(TypeError):
        drone().command("north")
    with pytest.raises(ValueError):
        drone(tick_s=0.03)
