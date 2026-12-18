"""One fast-simulator run and its folder (uavrt_sim/fast/run.py, logs.py), on a synthetic flat site."""

import csv
import importlib.util
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("rasterio")

from uavrt_sim.fast import logs, synthetic  # noqa: E402
from uavrt_sim.fast.__main__ import main  # noqa: E402
from uavrt_sim.fast.run import rerun, run  # noqa: E402

FADING = {"enabled": True, "k_factor_db": 0, "shadowing_sigma_db": 3.6, "shadowing_corr_distance_m": 80}

# INTERFACES section 7, "Truth log", then the fast simulator's five (report_lost added by task w5-2
# for section 13's lost reports), written out here so the test checks the code against the contract
# rather than against itself.
CONTRACT_COLUMNS = [
    "tag_id", "pulse_index", "emit_wall_unix_s", "emit_px4_boot_s", "emit_stream_s",
    "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "roll_deg", "pitch_deg", "yaw_deg", "pose_age_s",
    "tag_carrier_hz", "tuned_frequency_hz", "stream_offset_hz", "slant_range_m", "elevation_at_drone_deg",
    "near_loss_db", "far_loss_db", "blend_weight", "rx_gain_direct_dbi", "polarization_loss_db",
    "tag_cover_loss_db", "cable_loss_db", "shadowing_db", "fading_db", "received_power_dbm", "noise_dbm_per_hz",
    "level_jitter_db", "p_over_n0_db_hz", "reported", "reported_snr_db", "report_lost",
]


@pytest.fixture(scope="module")
def first_run(tmp_path_factory):
    d = tmp_path_factory.mktemp("fast")
    sc = synthetic.make_scenario(d / "in", fading=FADING)
    poses = synthetic.straight_line(d / "in", duration_s=240.0, max_gap_s=5.0, drop=(100.0, 112.0))
    return run(sc, poses, d / "run1")


def truth(path):
    with open(path) as f:
        lines = [x for x in f if not x.startswith("#")]
    return list(csv.DictReader(lines))


def strip_created(text):
    return "\n".join(x for x in text.splitlines() if "created_utc" not in x)


def test_folder_regenerates_byte_for_byte(first_run, tmp_path):
    """rerun from the folder alone writes the same files, byte for byte, apart from the lines
    holding created_utc (in truth.csv and run.json)."""
    a = first_run.out_dir
    b = rerun(a, tmp_path / "run2").out_dir
    names = sorted(p.name for p in a.iterdir())
    assert names == sorted(p.name for p in b.iterdir())
    assert {"scenario.yaml", "site.yaml", "poses.csv", "run.json", "truth.csv"} <= set(names)
    assert any(n.startswith("Pulse-") for n in names)
    for n in names:
        ta, tb = (a / n).read_text(), (b / n).read_text()
        if n in ("truth.csv", "run.json"):
            assert strip_created(ta) == strip_created(tb), n
            assert ta != "" and "created_utc" in ta
        else:
            assert ta == tb, n


def test_command_line(first_run, tmp_path, capsys):
    out = tmp_path / "cli"
    assert main([str(first_run.out_dir / "scenario.yaml"), str(first_run.out_dir / "poses.csv"), "--out", str(out)]) == 0
    assert "pulses sent" in capsys.readouterr().out
    assert (out / "truth.csv").read_text().splitlines()[9:] == (first_run.out_dir / "truth.csv").read_text().splitlines()[9:]


def test_truth_log_columns_and_comments(first_run):
    lines = (first_run.out_dir / "truth.csv").read_text().splitlines()
    comments = [x for x in lines if x.startswith("#")]
    assert [x.split(":")[0] for x in comments[:5]] == ["# tool", "# scenario", "# seed", "# code_version", "# created_utc"]
    assert comments[0] == "# tool: fast"
    rows = truth(first_run.out_dir / "truth.csv")
    assert list(rows[0].keys()) == CONTRACT_COLUMNS
    for r in rows:
        assert r["emit_px4_boot_s"] == "" and r["emit_stream_s"] == "" and r["pose_age_s"] == "0.0"
        assert (r["reported_snr_db"] == "") == (r["reported"] == "0" and r["report_lost"] == "0")
        assert not (r["reported"] == "1" and r["report_lost"] == "1")
    meta = json.loads((first_run.out_dir / "run.json").read_text())
    c = meta["counts"]["all"]
    assert c["simulated"] == len(rows)
    assert c["out_of_pose_table"] == c["pulses_sent"] - c["simulated"] > 0  # the 12 s hole
    assert meta["tag_id_map"] == {"A": 1, "B": 2}
    assert meta["tool"] == "fast" and meta["rf_prop_version"]


def test_pulse_log_reads_back_as_the_truth(first_run):
    """The pulse log read positionally (the hub's rules) gives the truth log's times, positions,
    heights (gap 3 inverted, then applied again) and SNRs, to the log's 6 decimals: times within
    1e-6 s, positions within 1e-6 degrees, heights and SNRs within 1e-6 (m, dB). Noise densities
    within 1e-5 dB (7 significant digits). Every reported pulse appears once; nothing else but false
    reports."""
    rows = truth(first_run.out_dir / "truth.csv")
    meta = json.loads((first_run.out_dir / "run.json").read_text())
    base = meta["takeoff"]["ground_amsl_m"] + meta["takeoff"]["gps_antenna_on_landed_drone_m"]
    num = meta["tag_id_map"]
    rep = {(num[r["tag_id"]], round(float(r["emit_wall_unix_s"]), 6)): r for r in rows if r["reported"] == "1"}
    log = logs.read_pulse_log(first_run.pulse_log)
    assert len(log) == meta["counts"]["all"]["pulse_log_records"]
    assert len(log) == len(rep) + meta["counts"]["all"]["false_reports"]
    t = [x["start_time_seconds"] for x in log]
    assert t == sorted(t)
    seen = 0
    for x in log:
        r = rep.get((int(x["tag_id"]), round(x["start_time_seconds"], 6)))
        if r is None:
            continue
        seen += 1
        assert x["start_time_seconds"] == pytest.approx(float(r["emit_wall_unix_s"]), abs=1e-6)
        assert x["latitude"] == pytest.approx(float(r["drone_lat_deg"]), abs=1e-6)
        assert x["longitude"] == pytest.approx(float(r["drone_lon_deg"]), abs=1e-6)
        assert x["altitude_rel"] + base == pytest.approx(float(r["drone_amsl_m"]), abs=1e-6)
        assert x["snr"] == pytest.approx(float(r["reported_snr_db"]), abs=1e-6)
        assert x["roll_deg"] == pytest.approx(float(r["roll_deg"]), abs=1e-6)
        assert x["yaw_deg"] == pytest.approx(float(r["yaw_deg"]), abs=1e-6)
        assert x["frequency_hz"] == round(float(r["tag_carrier_hz"]))
        assert x["detection_status"] == 1 and x["confirmed_status"] == 1
        # The detector's own relation between its columns (validation/cumbria/README.md).
        noise_dbm = 10 * math.log10(x["noise_psd"]) - logs.NOISE_CAL_DB["airspy_mini"]
        window_s = 113 / 3750.0
        psd = x["stft_score"] * (1 / 3750.0) ** 2 / window_s / (1 + 10 ** (x["snr"] / 10))
        assert psd == pytest.approx(x["noise_psd"], rel=2e-3)  # stft_score has 6 decimals
        # The reported noise scatters by 0.2 to 1.8 dB about the truth (reported.csv, noise_sd_db; the
        # most above 55 dB-Hz): within 4 of the largest.
        assert abs(noise_dbm - float(r["noise_dbm_per_hz"])) < 4 * 1.81
    assert seen == len(rep) > 100


def test_every_column_is_a_number_the_hub_accepts(first_run):
    """Every record has 20 fields, all finite numbers, and the header puts "latitude" in column 14,
    as readpulsetable checks. If the hub's reader is on this machine, it reads the log with no
    warning and the same rows."""
    lines = first_run.pulse_log.read_text().splitlines()
    head = [x.strip() for x in lines[0].lstrip("#").split(",")]
    assert head[0] == "7" and head[13] == "latitude" and len(head) == 20
    for x in lines[1:]:
        f = [float(v) for v in x.split(",")]
        assert len(f) == 20 and all(math.isfinite(v) for v in f)
    reader = Path(os.environ.get("UAVRT_POSTFLIGHT_PY", "~/Developer/uavrt/uavrt_postflight/python")).expanduser() / "readpulsetable.py"
    if not reader.is_file():
        pytest.skip("the hub's readpulsetable.py is not on this machine; the positional reading above stands in")
    spec = importlib.util.spec_from_file_location("readpulsetable", reader)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    table, warning = m.read_pulse_table(str(first_run.pulse_log))
    assert warning == ""
    ours = logs.read_pulse_log(first_run.pulse_log)
    assert len(table) == len(ours)
    assert np.allclose(table.start_time_seconds, [x["start_time_seconds"] for x in ours])
    assert np.allclose(table.alt_rel, [x["altitude_rel"] for x in ours])
    assert np.allclose(table.snr, [x["snr"] for x in ours])


def test_false_reports_reach_the_pulse_log(tmp_path):
    """A long run with a tag too weak to hear: the pulse log holds only false reports, at about
    0.12 per hour per tag (here 2 tags for 100 hours: expected 25, accepted 8 to 45). The tags pulse
    every 600 s to keep the run short; the false reports do not depend on the interval."""
    sc = synthetic.make_scenario(tmp_path / "in", eirp_dbm=(-120.0, -120.0), level_jitter_db=0.0, interval_s=600.0)
    poses = synthetic.straight_line(tmp_path / "in", duration_s=360000.0, step_s=3600.0, speed_m_s=0.0)
    res = run(sc, poses, tmp_path / "run")
    log = logs.read_pulse_log(res.pulse_log)
    meta = json.loads((res.out_dir / "run.json").read_text())
    assert meta["counts"]["all"]["reported"] == 0
    assert len(log) == meta["counts"]["all"]["false_reports"]
    assert 8 <= len(log) <= 45
