"""The replay drone's pose table (uavrt_sim/fast/drone.py)."""

import numpy as np
import pytest

from uavrt_sim.fast.drone import PoseTable, ReplayDrone, parse_utc, read_pose_table, write_pose_table, yaw_close


def table(t, yaw, gap=None):
    t = np.asarray(t, float)
    c = {"start_utc": "2025-11-21T11:09:03.250Z", "source": "test"}
    if gap is not None:
        c["max_gap_s"] = gap
    n = len(t)
    return PoseTable(c, t, 54.0 + 1e-4 * t, -2.9 + 2e-4 * t, 100 + t, np.zeros(n), np.linspace(0, 4, n), np.asarray(yaw, float))


def test_write_read_round_trip(tmp_path):
    p = tmp_path / "poses.csv"
    write_pose_table(p, table([0, 1, 2.5], [10, 20, 30]))
    tab = read_pose_table(p)
    assert tab.comments["source"] == "test"
    assert tab.start_utc_unix_s == pytest.approx(parse_utc("2025-11-21T11:09:03.250Z"))
    assert list(tab.time_s) == [0, 1, 2.5]
    assert tab.lat_deg[2] == pytest.approx(54.00025, abs=1e-9)


def test_linear_interpolation_and_yaw_on_the_circle():
    """Midway between rows every value is the mean; yaw from 170 to -170 passes through 180, not 0."""
    d = ReplayDrone(table([0, 2], [170, -170]))
    p = d.poses_at(np.array([1.0]))
    assert p["lat_deg"][0] == pytest.approx(54.0001)
    assert p["amsl_m"][0] == pytest.approx(101.0)
    assert yaw_close(p["yaw_deg"][0], 180.0) < 1e-9
    g, a = d.pose_at(0.5)
    assert yaw_close(a.yaw_deg, 175.0) < 1e-9 and g.amsl_m == pytest.approx(100.5)


def test_outside_and_gaps():
    """No pose before the first row, after the last, or inside a gap longer than max_gap_s; rows at
    a gap's ends still have their poses. Without max_gap_s every gap is interpolated."""
    d = ReplayDrone(table([0, 1, 2, 10, 11], [0] * 5, gap=3.0))
    cov = d.covered(np.array([-0.1, 0.0, 1.5, 2.0, 5.0, 10.0, 11.0, 11.1]))
    assert list(cov) == [False, True, True, True, False, True, True, False]
    with pytest.raises(ValueError):
        d.pose_at(5.0)
    assert ReplayDrone(table([0, 1, 2, 10, 11], [0] * 5)).covered(np.array([5.0]))[0]


def test_bad_tables_are_refused(tmp_path):
    p = tmp_path / "p.csv"
    p.write_text("# source: x\ntime_s,drone_lat_deg,drone_lon_deg,drone_amsl_m,roll_deg,pitch_deg,yaw_deg\n0,1,2,3,0,0,0\n")
    with pytest.raises(ValueError, match="start_utc"):
        read_pose_table(p)
    p.write_text("# start_utc: 2025-11-21T00:00:00Z\n# source: x\ntime_s,drone_lat_deg\n0,1\n")
    with pytest.raises(ValueError, match="lacks column"):
        read_pose_table(p)
    p.write_text("# start_utc: 2025-11-21T00:00:00Z\n# source: x\n"
                 "time_s,drone_lat_deg,drone_lon_deg,drone_amsl_m,roll_deg,pitch_deg,yaw_deg\n1,1,2,3,0,0,0\n0,1,2,3,0,0,0\n")
    with pytest.raises(ValueError, match="increase"):
        read_pose_table(p)
