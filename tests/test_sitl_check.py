"""The check after each SITL run (task w3-1, step 5), on the logs of end-to-end run A.

tests/data/sitl/SOURCE.md says where the files come from. The check must pass on them as
recorded, and fail when the tuning, the decimator's shift or a pulse's time is altered.
"""

import json
import shutil
from pathlib import Path

import pytest

from uavrt_sim.sitl import check

RUN_A = Path(__file__).parent / "data" / "sitl" / "run_a"


def copy_run(tmp_path: Path) -> Path:
    d = tmp_path / "run_a"
    shutil.copytree(RUN_A, d)
    (d / "detector").mkdir()
    shutil.move(d / "detector_2.jsonl", d / "detector" / "detector_2.jsonl")
    return d


def run(d: Path, home=121.19):
    return check.run_check(d, d / "controller_excerpt.log", d / "detector", d / "gcs_pulses.csv", home)


def test_run_a_passes(tmp_path):
    r = run(copy_run(tmp_path))
    assert r["ok"] and r["tuning"]["ok"]
    assert r["tuning"]["controller_starts"] == [{"time_utc": "05:07:05", "radio_center_frequency_hz": 173874000}]
    p = r["pulses"]
    assert p["n_detected"] == p["n_matched"] == 123 and not p["truth_pulses_matched_twice"]
    # The decimator's clock: 1,023 output samples (0.266 s) less a few milliseconds.
    assert 0.24 < p["offset_s"] < 0.27
    assert r["rise_and_fall"]["ok"]
    snr = r["snr"]["measured_minus_true_db"]
    assert snr["n"] == 123 and -3.0 < snr["median"] < 0.0
    assert abs(r["snr"]["noise_measured_minus_true_db"]["median"]) < 0.3
    pos = r["position"]
    assert pos["reports_compared"] == 41
    assert pos["vs_track_at_lookup_time"]["horizontal_m"]["max"] < 3.0


def _edit(path: Path, old: str, new: str):
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def test_a_tuning_mismatch_fails(tmp_path):
    d = copy_run(tmp_path)
    _edit(d / "controller_excerpt.log", "radio_center_frequency_hz:173874000", "radio_center_frequency_hz:173875000")
    r = run(d)
    assert not r["ok"] and not r["tuning"]["ok"]
    assert any("controller tuned to 173875000" in s for s in r["tuning"]["problems"])


def test_a_decimator_shift_or_dons_simulator_fails(tmp_path):
    d = copy_run(tmp_path)
    _edit(d / "controller_excerpt.log", "--shift-khz 0", "--shift-khz 10")
    assert not run(d)["tuning"]["ok"]
    d2 = copy_run(tmp_path / "b")
    with open(d2 / "controller_excerpt.log", "a") as f:
        f.write("[05:07:05|D]  Process start: iq_simulator ' python3 iq_simulator.py ' > x.log  (MonitoredProcess.cpp:81)\n")
    r = run(d2)
    assert not r["tuning"]["ok"] and any("iq_simulator" in s for s in r["tuning"]["problems"])


def test_a_pulse_off_its_time_fails(tmp_path):
    d = copy_run(tmp_path)
    log = d / "detector" / "detector_2.jsonl"
    recs = [json.loads(l) for l in log.read_text().splitlines()]
    folds = next(r for r in recs if r["type"] == "folds" and r["cycle"] == 5)
    folds["fold_windows"][1] += 3  # 3 window steps, 45 ms: beyond the detector's 1.5 steps
    log.write_text("".join(json.dumps(r) + "\n" for r in recs))
    r = run(d)
    assert not r["ok"] and r["pulses"]["n_matched"] == 122


def test_an_unseen_start_fails(tmp_path):
    # If the injector never saw the operator's start, the controller's start is unaccounted for.
    d = copy_run(tmp_path)
    ev = [json.loads(l) for l in (d / "detection_events.jsonl").read_text().splitlines()]
    (d / "detection_events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev if e["source"] == "scenario"))
    assert not run(d)["tuning"]["ok"]


@pytest.mark.parametrize("name", ["truth.csv", "detection_events.jsonl", "detector_2.jsonl", "gcs_pulses.csv",
                                  "controller_excerpt.log"])
def test_fixture_present(name):
    assert (RUN_A / name).stat().st_size > 0
