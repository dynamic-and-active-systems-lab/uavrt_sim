"""The interface a search algorithm calls (uavrt_sim/fast/sim.py) and the two example algorithms
(examples/fast/), on the synthetic flat site (uavrt_sim/fast/synthetic.py)."""

import csv
import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("rasterio")

from uavrt_sim.fast import logs, synthetic  # noqa: E402
from uavrt_sim.fast.__main__ import main  # noqa: E402
from uavrt_sim.fast.kinematic import GoTo, Hold  # noqa: E402
from uavrt_sim.fast.run import compare_folders, rerun  # noqa: E402
from uavrt_sim.fast.sim import GroundReport, Sim, fly, load_algorithm  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "fast"
FADING = {"enabled": True, "k_factor_db": 0, "shadowing_sigma_db": 3.6, "shadowing_corr_distance_m": 80}
L0, O0 = synthetic.LAT0, synthetic.LON0
BOX = dict(south_deg=L0 - 0.002, north_deg=L0 + 0.002, west_deg=O0 - 0.004, east_deg=O0 + 0.004, spacing_m=150.0,
           above_takeoff_m=61.0, speed_m_per_s=6.7)


class Recorder:
    """Wraps an algorithm and keeps every Update it was given."""

    def __init__(self, inner):
        self.inner = inner
        self.updates = []
        self.name, self.version, self.settings = inner.name, inner.version, inner.settings

    def step(self, update):
        self.updates.append(update)
        return self.inner.step(update)

    def summary(self):
        return self.inner.summary()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("sim")
    sc = synthetic.make_scenario(d / "in", fading=FADING)
    text = sc.read_text().replace("cable_loss_db: 0.0", "cable_loss_db: 0.0\n  report_loss_fraction: 0.05")
    lossy = d / "in" / "lossy.yaml"
    lossy.write_text(text)
    return d, sc, lossy


@pytest.fixture(scope="module")
def flown(site):
    d, _, lossy = site
    cls, src = load_algorithm(str(EXAMPLES / "lawnmower.py") + ":Lawnmower")
    alg = Recorder(cls(**BOX))
    res = fly(lossy, alg, d / "flown", duration_s=900.0, step_s=1.0, spec="lawnmower.py:Lawnmower", source=src)
    return res, alg


def test_rerun_from_the_folder_gives_every_file(flown, tmp_path):
    """Replaying the realized pose table from the folder alone gives every file again, byte for byte
    apart from created_utc: scenario, site, poses, command log, run.json (with the algorithm and
    drone blocks), truth log and pulse log."""
    res, _ = flown
    b = rerun(res.out_dir, tmp_path / "again").out_dir
    same = compare_folders(res.out_dir, b)
    assert set(same) == {"scenario.yaml", "site.yaml", "poses.csv", "commands.csv", "run.json", "truth.csv",
                         res.pulse_log.name}
    assert all(same.values()), same


def test_the_algorithm_hears_exactly_the_pulse_log(flown):
    """Every report the algorithm was given is a record of the pulse log (time, tag, SNR, noise and
    pose to the log's 6 decimals) and every record was given once; lost reports were not. Only the
    ground station's fields reach it."""
    res, alg = flown
    got = [r for u in alg.updates for r in u.reports]
    log = logs.read_pulse_log(res.pulse_log)
    meta = json.loads((res.out_dir / "run.json").read_text())
    start = 1767225600.0  # 2026-01-01T00:00:00Z, the default start_utc
    assert len(got) == len(log) == meta["counts"]["all"]["pulse_log_records"] > 300
    assert meta["counts"]["all"]["reports_lost"] > 0  # report_loss_fraction 0.05
    for r, x in zip(sorted(got, key=lambda r: (r.t_s, r.tag_number)), log):
        assert round(start + r.t_s, 6) == pytest.approx(x["start_time_seconds"], abs=1e-6)
        assert r.tag_number == x["tag_id"] and r.frequency_hz == x["frequency_hz"]
        assert r.snr_db == pytest.approx(x["snr"], abs=1e-6)
        assert r.lat_deg == pytest.approx(x["latitude"], abs=1e-6) and r.lon_deg == pytest.approx(x["longitude"], abs=1e-6)
        assert r.above_takeoff_m == pytest.approx(x["altitude_rel"], abs=1e-6)
        assert r.yaw_deg == pytest.approx(x["yaw_deg"], abs=1e-6)
    assert [f.name for f in dataclasses.fields(GroundReport)] == [
        "t_s", "received_s", "tag_id", "tag_number", "frequency_hz", "snr_db", "noise_dbm_per_hz", "lat_deg",
        "lon_deg", "amsl_m", "above_takeoff_m", "roll_deg", "pitch_deg", "yaw_deg"]


def test_report_delay(flown):
    """A report reaches the algorithm when its segment has been decided: from 0 to 2 pulse intervals
    (3.01 s) after the pulse, plus up to one step (1 s). Printed: the median and the 5 to 95% range."""
    _, alg = flown
    delay = np.array([r.received_s - r.t_s for u in alg.updates for r in u.reports])
    print("report delay, s: median", np.median(delay), "5-95%", np.percentile(delay, [5, 95]))
    assert delay.min() >= 0.0 and delay.max() <= 2 * 1.505 + 1.0 + 1e-9


def test_run_json_and_command_log(flown):
    res, alg = flown
    meta = json.loads((res.out_dir / "run.json").read_text())
    a = meta["algorithm"]
    assert a["name"] == "lawnmower" and a["version"] == "1" and a["spec"] == "lawnmower.py:Lawnmower"
    assert a["settings"] == BOX and len(a["source_sha256"]) == 64
    assert a["summary"]["reports"] == {t: sum(r.tag_id == t for u in alg.updates for r in u.reports) for t in "AB"}
    assert meta["drone"]["source"] == "kinematic" and meta["drone"]["pose_rate_hz"] == 10.0
    with open(res.out_dir / "commands.csv") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["command"] == "Hold" and rows[0]["time_s"] == "0.0"
    assert all(r["command"] == "GoTo" for r in rows[1:]) and len(rows) == 1 + alg.inner.i
    assert rows[1]["above_takeoff_m"] == "61.0" and rows[1]["speed_m_per_s"] == "6.7"
    end = meta["pose_table"]["end_s"]
    assert end < 900.0  # the lawnmower ended itself


def test_stepping_by_hand(site, tmp_path):
    """Sim used directly: steps must be whole pose rows; the state follows the commands; a second
    start or a step after finish is refused."""
    _, sc, _ = site
    sim = Sim(sc, tmp_path / "hand")
    u = sim.start()
    assert u.t_s == 0.0 and u.reports == () and u.state.above_takeoff_m == 0.0
    with pytest.raises(RuntimeError):
        sim.start()
    with pytest.raises(ValueError):
        sim.advance(0.25)
    sim.command(GoTo(L0 - 0.004, O0, 40.0))
    for _ in range(30):
        u = sim.advance(1.0)
    assert u.t_s == 30.0 and u.state.above_takeoff_m == pytest.approx(40.0, abs=0.01) and u.state.at_target
    sim.command(Hold())
    res = sim.finish()
    assert (res.out_dir / "commands.csv").read_text().count("\n") == 4  # header, Hold, GoTo, Hold
    with pytest.raises(RuntimeError):
        sim.advance(1.0)


def test_adaptive_example_and_command_line(site, tmp_path, capsys):
    """The adaptive example flown from the command line: it hears tag A, circles, ends, and its
    estimate (the drone at the strongest report) is within 100 m of the tag on this flat site with
    3.6 dB shadowing (here 15.5 m)."""
    _, sc, _ = site
    out = tmp_path / "ts"
    assert main(["fly", str(sc), str(EXAMPLES / "toward_strongest.py") + ":TowardStrongest", "--settings",
                 "{tag_id: A, heading_deg: 0, distance_m: 800}", "--duration-s", "1500", "--out", str(out)]) == 0
    assert "algorithm summary" in capsys.readouterr().out
    meta = json.loads((out / "run.json").read_text())
    s = meta["algorithm"]["summary"]
    assert s["phase"] == "last" and s["reports"] > 50
    from rf_prop import geometry
    err = float(geometry.ground_distance_m(s["estimates"]["A"]["lat_deg"], s["estimates"]["A"]["lon_deg"],
                                           L0 - 75.0 / 111_200.0, O0))
    assert err < 100.0


def test_algorithm_loading(tmp_path):
    cls, src = load_algorithm("lawnmower.py:Lawnmower", EXAMPLES)
    assert cls.__name__ == "Lawnmower" and src == EXAMPLES / "lawnmower.py"
    cls, src = load_algorithm("uavrt_sim.fast.kinematic:Limits")
    assert cls.__name__ == "Limits"
    with pytest.raises(ValueError):
        load_algorithm("lawnmower.py")
    with pytest.raises(AttributeError):
        load_algorithm("lawnmower.py:Nope", EXAMPLES)
    sys.modules.pop("lawnmower", None)
