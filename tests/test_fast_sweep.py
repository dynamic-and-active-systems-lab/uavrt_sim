"""The batch runner (uavrt_sim/fast/sweep.py), on the synthetic flat site."""

import csv
import json
from pathlib import Path

import pytest
import yaml

pytest.importorskip("rasterio")

from uavrt_sim.fast import synthetic  # noqa: E402
from uavrt_sim.fast.__main__ import main  # noqa: E402
from uavrt_sim.fast.sweep import Sweep, SweepError, parse_path, run_sweep, set_path, values_of, verify  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "fast"
L0, O0 = synthetic.LAT0, synthetic.LON0


def test_paths_and_values():
    assert parse_path("tags[0].eirp_dbm") == ["tags", 0, "eirp_dbm"]
    assert parse_path("tags[B].pulse.level_jitter_db") == ["tags", ("id", "B"), "pulse", "level_jitter_db"]
    doc = {"tags": [{"id": "A", "eirp_dbm": 1}, {"id": "B", "eirp_dbm": 2}], "fading": {"k_factor_db": 0}}
    set_path(doc, "tags[B].eirp_dbm", -40)
    set_path(doc, "tags[0].eirp_dbm", -30)
    set_path(doc, "fading.k_factor_db", 2)
    set_path(doc, "receiver.report_loss_fraction", 0.1)
    assert doc["tags"][1]["eirp_dbm"] == -40 and doc["tags"][0]["eirp_dbm"] == -30
    assert doc["fading"]["k_factor_db"] == 2 and doc["receiver"] == {"report_loss_fraction": 0.1}
    with pytest.raises(SweepError):
        set_path(doc, "tags[C].eirp_dbm", 0)
    with pytest.raises(SweepError):
        set_path(doc, "tags[5].eirp_dbm", 0)
    assert values_of({"from": 2.9, "to": 4.4, "count": 4}, "x") == [2.9, 3.4, 3.9, 4.4]
    assert values_of([1, 2], "x") == [1, 2]
    with pytest.raises(SweepError):
        values_of({"from": 1}, "x")


@pytest.fixture(scope="module")
def sweep_file(tmp_path_factory):
    d = tmp_path_factory.mktemp("sweep")
    synthetic.make_scenario(d, fading={"enabled": True, "k_factor_db": 0, "shadowing_sigma_db": 3.6,
                                       "shadowing_corr_distance_m": 80})
    sw = {
        "name": "tiny",
        "scenario": "scenario.yaml",
        "set": {"receiver.report_loss_fraction": 0.01},
        "algorithm": {"class": str(EXAMPLES / "lawnmower.py") + ":Lawnmower",
                      "settings": {"south_deg": L0 - 0.0015, "north_deg": L0 + 0.0015, "west_deg": O0 - 0.003,
                                   "east_deg": O0 + 0.003, "spacing_m": 150.0}},
        "flight": {"duration_s": 600, "step_s": 2.0},
        "vary": {"fading.shadowing_sigma_db": [2.9, 4.4], "algorithm.settings.above_takeoff_m": [61, 122]},
        "seeds": [0, 5],
        "processes": 2,
    }
    p = d / "sweep.yaml"
    p.write_text(yaml.safe_dump(sw, sort_keys=False))
    return p


@pytest.fixture(scope="module")
def swept(sweep_file, tmp_path_factory):
    out = tmp_path_factory.mktemp("swept") / "out"
    run_sweep(sweep_file, out, log=lambda *a: None)
    return out


def index(out):
    with open(out / "index.csv") as f:
        return list(csv.DictReader(f))


def test_sweep_folder_and_index(sweep_file, swept):
    """Eight trials (2 x 2 x 2 seeds) in order, the last parameter varying fastest, then the seeds;
    every trial done; the index carries its parameters, seed, counts and the algorithm's summary,
    and each trial's scenario has them."""
    rows = index(swept)
    assert [r["trial"] for r in rows] == [f"t{i:05d}" for i in range(8)]
    assert [(r["fading.shadowing_sigma_db"], r["algorithm.settings.above_takeoff_m"], r["seed"]) for r in rows[:4]] == \
        [("2.9", "61", "0"), ("2.9", "61", "5"), ("2.9", "122", "0"), ("2.9", "122", "5")]
    assert all(r["status"] == "done" for r in rows)
    assert (swept / "sweep.yaml").read_text() == sweep_file.read_text()
    for r in rows:
        t = swept / "trials" / r["trial"]
        sc = yaml.safe_load((t / "scenario.yaml").read_text())
        meta = json.loads((t / "run.json").read_text())
        assert sc["seed"] == int(r["seed"]) and sc["fading"]["shadowing_sigma_db"] == float(r["fading.shadowing_sigma_db"])
        assert sc["receiver"]["report_loss_fraction"] == 0.01 and sc["site"] == "site.yaml"
        assert meta["algorithm"]["settings"]["above_takeoff_m"] == int(r["algorithm.settings.above_takeoff_m"])
        assert int(r["A_reported"]) == meta["counts"]["A"]["reported"] == meta["algorithm"]["summary"]["reports"]["A"]
        assert float(r["A_estimate_error_m"]) < 200.0
    # Same seed, other parameters: the same tag timing (common random numbers).
    t0 = [x for x in (swept / "trials/t00000/truth.csv").read_text().splitlines() if not x.startswith("#")][1:4]
    t2 = [x for x in (swept / "trials/t00002/truth.csv").read_text().splitlines() if not x.startswith("#")][1:4]
    assert [x.split(",")[2] for x in t0] == [x.split(",")[2] for x in t2]


def test_rerunning_skips_finished_trials(sweep_file, swept):
    lines = []
    run_sweep(sweep_file, swept, log=lines.append)
    assert "8 already done, 0 to run" in lines[0]


def test_trials_reproduce_from_their_folders(swept, capsys):
    """Three trials picked at random rerun from their folders alone, every file the same (a fresh
    Link each, where the sweep's workers reused theirs); also from the command line."""
    assert verify([swept], random_n=3, seed=2)
    assert main(["verify", str(swept / "trials" / "t00007")]) == 0
    assert "all the same" in capsys.readouterr().out


def test_another_sweep_file_into_the_same_folder_is_refused(sweep_file, swept, tmp_path):
    other = tmp_path / "other.yaml"
    other.write_text(sweep_file.read_text().replace("seeds: [0, 5]", "seeds: [1]").replace("- 0\n- 5", "- 1"))
    with pytest.raises(SweepError):
        run_sweep(other, swept, log=lambda *a: None)


def test_failed_trials_are_recorded_and_the_sweep_goes_on(sweep_file, tmp_path):
    """A value the scenario refuses fails its trial, not the sweep; a pose table can stand in for an
    algorithm; one process runs the trials in this process."""
    d = sweep_file.parent
    poses = synthetic.straight_line(tmp_path, duration_s=120.0)
    sw = {"name": "poses", "scenario": str(d / "scenario.yaml"), "poses": str(poses),
          "vary": {"fading.shadowing_sigma_db": [3.0, "lots"]}, "seeds": 1}
    p = tmp_path / "s.yaml"
    p.write_text(yaml.safe_dump(sw))
    out = run_sweep(p, tmp_path / "out", processes=1, log=lambda *a: None)
    rows = index(out)
    assert [r["status"] for r in rows] == ["done", "failed"]
    info = json.loads((out / "trials" / "t00001" / "trial.json").read_text())
    assert "lots" in info["error"] or "shadowing" in info["error"]
    assert verify([out / "trials" / "t00000"], log=lambda *a: None)


def test_sweep_file_errors(tmp_path):
    p = tmp_path / "bad.yaml"
    for doc, msg in (({"name": "x", "seeds": 1}, "scenario"),
                     ({"name": "x", "scenario": "s.yaml", "seeds": 1}, "algorithm or poses"),
                     ({"name": "x", "scenario": "s.yaml", "seeds": 1, "poses": "p.csv", "vary": {"algorithm.settings.h": [1]}},
                      "no algorithm"),
                     ({"name": "x", "scenario": "s.yaml", "seeds": 1, "poses": "p.csv", "colour": 1}, "unknown")):
        p.write_text(yaml.safe_dump(doc))
        with pytest.raises(SweepError, match=msg):
            Sweep(p)
