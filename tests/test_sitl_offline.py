"""The SITL injector's offline mode (task w3-1): poses from a file, packets to a file.

A synthetic flat site (a GeoTIFF at 100 m) keeps these tests offline and fast; the drone stays
within 200 m of the tag, where the link uses the two-ray model alone. Tolerances are stated
where they are checked.
"""

import csv
import json
import math
from pathlib import Path

import numpy as np
import pytest
import yaml

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin  # noqa: E402
from scipy import signal  # noqa: E402

from uavrt_sim.models import geometry  # noqa: E402
from uavrt_sim.models.scenario import load_scenario  # noqa: E402
from uavrt_sim.models.types import GeoPoint  # noqa: E402
from uavrt_sim.sitl import hfplus, injector  # noqa: E402

LAT0, LON0 = 54.43, -2.96
FS = hfplus.SAMPLE_RATE_HZ

# docs/INTERFACES.md section 7, "Truth log", in order. Written out here, not imported, so the test
# checks the code against the contract rather than against itself.
CONTRACT_COLUMNS = [
    "tag_id", "pulse_index", "emit_wall_unix_s", "emit_px4_boot_s", "emit_stream_s",
    "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "roll_deg", "pitch_deg", "yaw_deg", "pose_age_s",
    "tag_carrier_hz", "tuned_frequency_hz", "stream_offset_hz", "slant_range_m", "elevation_at_drone_deg",
    "near_loss_db", "far_loss_db", "blend_weight", "rx_gain_direct_dbi", "polarization_loss_db",
    "tag_cover_loss_db", "cable_loss_db", "shadowing_db", "fading_db", "received_power_dbm", "noise_dbm_per_hz",
]


def make_site(tmp: Path) -> Path:
    d = 1.0 / 3600.0
    n = 400
    west, north = LON0 - n * d / 2, LAT0 + n * d / 2
    tif = tmp / "flat.tif"
    with rasterio.open(tif, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32", crs="EPSG:4326",
                       transform=from_origin(west, north, d, d)) as dst:
        dst.write(np.full((n, n), 100.0, dtype="float32"), 1)
    site = {
        "name": "flat-sitl-test",
        "reference": {"lat_deg": LAT0, "lon_deg": LON0},
        "bounds": {"south_deg": LAT0 - 0.04, "north_deg": LAT0 + 0.04, "west_deg": LON0 - 0.04, "east_deg": LON0 + 0.04},
        "elevation_sources": [{"name": "flat", "type": "file", "path": str(tif), "vertical_datum": "egm2008",
                               "surface": "bare_earth"}],
        "default_elevation": ["flat"],
        "ground_type": "medium_dry_ground",
    }
    p = tmp / "site.yaml"
    p.write_text(yaml.safe_dump(site))
    return p


def make_scenario(tmp: Path, seed=7, noise=-163.5, tuned=None, offset_hz=500.0, tags=None, **tag_overrides) -> Path:
    site = make_site(tmp)
    tag = {"id": "t1", "lat_deg": LAT0, "lon_deg": LON0, "height_agl_m": 0.5, "frequency_hz": 150.1e6,
           "eirp_dbm": -20, "pulse": {"width_s": 0.020, "rise_s": 0.002, "frequency_offset_hz": offset_hz},
           "timing": {"interval_s": 1.0, "interval_error_s": 0.002,
                      "jitter": {"type": "uniform", "low_s": 0.0, "high_s": 0.05}}}
    tag.update(tag_overrides)
    tag = {k: v for k, v in tag.items() if v is not None}
    rx = {"type": "hf_plus", "noise_floor_dbm_per_hz": noise, "cable_loss_db": 1.0,
          "antenna": {"pattern": "isotropic", "mount": "hanging", "height_below_drone_m": 0.0}}
    if tuned is not None:
        rx["tuned_frequency_hz"] = tuned
    sc = {"name": "sitl-test", "seed": seed, "site": str(site), "tags": tags if tags is not None else [tag],
          "receiver": rx}
    p = tmp / f"scenario-{seed}.yaml"
    p.write_text(yaml.safe_dump(sc))
    return p


def make_track(tmp: Path, seconds=6.0) -> Path:
    """The drone 60 m above the ground, flying east from 150 m west of the tag to 50 m west."""
    p = tmp / "track.csv"
    with open(p, "w") as f:
        f.write("stream_s,lat_deg,lon_deg,amsl_m,roll_deg,pitch_deg,yaw_deg,px4_boot_s\n")
        for i in range(int(seconds * 20) + 1):
            t = i / 20
            lat, lon, _ = geometry.enu_to_geodetic(-150 + 100 * t / seconds, 0.0, 0.0, GeoPoint(LAT0, LON0, 0.0))
            f.write(f"{t:.3f},{float(lat):.9f},{float(lon):.9f},160.0,1.0,-2.0,90.0,{50 + t:.3f}\n")
    return p


def run(tmp: Path, scenario: Path, name: str, seconds=6.0):
    out = tmp / name
    iq = tmp / f"{name}.bin"
    injector.run_offline(load_scenario(scenario), make_track(tmp, seconds), iq, out, start_wall_s=1.8e9)
    return out, iq


def samples(iq: Path) -> np.ndarray:
    return np.concatenate([hfplus.decode_samples(p) for p in hfplus.read_packets(iq)])


def truth(out: Path) -> tuple[list[str], list[dict], list[str]]:
    lines = (out / "truth.csv").read_text().splitlines()
    comments = [l for l in lines if l.startswith("#")]
    body = [l for l in lines if not l.startswith("#")]
    return body[0].split(","), list(csv.DictReader(body)), comments


def test_same_seed_same_bytes_other_seed_other_bytes(tmp_path):
    sc = make_scenario(tmp_path, seed=7)
    _, a = run(tmp_path, sc, "a")
    _, b = run(tmp_path, sc, "b")
    _, c = run(tmp_path, make_scenario(tmp_path, seed=8), "c")
    assert a.read_bytes() == b.read_bytes()
    assert a.read_bytes() != c.read_bytes()
    # Packets: sequence rising by one, timestamps from the sample count.
    h = [hfplus.decode_header(p) for p in hfplus.read_packets(a)]
    assert [x["sequence"] for x in h] == list(range(len(h)))
    assert all(x["timestamp_us"] == round(i * 4096 * 1e6 / FS) for i, x in enumerate(h))


def test_truth_columns_comments_and_events(tmp_path):
    out, _ = run(tmp_path, make_scenario(tmp_path), "run")
    header, rows, comments = truth(out)
    assert header == CONTRACT_COLUMNS
    keys = [c[2:].split(":", 1)[0] for c in comments]
    assert keys[:5] == ["tool", "scenario", "seed", "code_version", "created_utc"]
    assert "# tool: sitl" in comments and "# seed: 7" in comments
    assert any("iq_scale" in c and "24.1" in c for c in comments)
    assert len(rows) in (5, 6)  # 1.002 s interval, 6 s of stream, random phase
    ev = [json.loads(l) for l in (out / "detection_events.jsonl").read_text().splitlines()]
    assert ev == [{"wall_unix_s": 1.8e9, "event": "start", "source": "scenario", "tuned_frequency_hz": 150.1e6,
                   "uploaded_tags": []}]
    assert (out / "scenario-7.yaml").exists() and (out / "site-" f"{tmp_path.name}-site.yaml").exists()
    r = rows[0]
    assert r["tag_id"] == "t1" and r["pulse_index"] == "0"
    assert float(r["emit_wall_unix_s"]) == pytest.approx(1.8e9 + float(r["emit_stream_s"]), abs=1e-6)
    assert float(r["stream_offset_hz"]) == 500.0 and float(r["tag_carrier_hz"]) == 150.1e6 + 500
    assert float(r["shadowing_db"]) == 0 and float(r["fading_db"]) == 0
    # The pose in effect is the last one at or before the pulse (20 poses a second).
    assert 0 <= float(r["pose_age_s"]) < 0.05 + 1e-9
    assert float(r["emit_px4_boot_s"]) == pytest.approx(50 + float(r["emit_stream_s"]), abs=1e-6)


def test_pulse_times_against_scenario(tmp_path):
    # Worked out from the contract alone (docs/INTERFACES.md sections 7 and 8): a phase uniform
    # in [0, interval + error) from stream tag_phase, then pulse k at phase + k (interval + error)
    # plus a jitter uniform in [low, high] from stream tag_timing, drawn in order.
    out, _ = run(tmp_path, make_scenario(tmp_path, seed=11), "run", seconds=12)
    _, rows, _ = truth(out)
    from uavrt_sim.models import rng
    true_interval = 1.0 + 0.002
    phase = rng.stream(11, "tag_phase").random(1)[0] * true_interval
    jitter = rng.stream(11, "tag_timing")
    t = np.array([float(r["emit_stream_s"]) for r in rows])
    expect = np.array([phase + k * true_interval + jitter.uniform(0.0, 0.05) for k in range(len(t))])
    assert len(t) >= 11
    assert np.allclose(t, expect, atol=1e-9)
    assert [int(r["pulse_index"]) for r in rows] == list(range(len(t)))


def test_pulses_in_the_iq_match_the_truth_log(tmp_path):
    # Noise far below the signal, so the pulse's own shape and power can be measured.
    out, iq = run(tmp_path, make_scenario(tmp_path, noise=-230.0), "quiet")
    x = samples(iq)
    _, rows, _ = truth(out)
    for r in rows[:3]:
        s0 = float(r["emit_stream_s"]) * FS
        p_iq2 = 10 ** ((float(r["received_power_dbm"]) + hfplus.IQ2_DB_ABOVE_DBM) / 10)
        seg = x[int(s0) - 100:int(s0 + 0.020 * FS) + 100]
        a = np.abs(seg)
        # Width at half amplitude: width - rise (each raised-cosine edge crosses 0.5 at rise/2),
        # 18 ms, to within 2 samples.
        above = np.flatnonzero(a > 0.5 * math.sqrt(p_iq2))
        assert (above[-1] - above[0] + 1) / FS == pytest.approx(0.018, abs=2 / FS)
        # Flat-top power equals the truth log's received power on the HF+ scale, to 0.01 dB
        # (float32 samples).
        flat = x[int(s0 + 0.003 * FS):int(s0 + 0.017 * FS)]
        assert 10 * np.log10(np.mean(np.abs(flat) ** 2)) == pytest.approx(10 * np.log10(p_iq2), abs=0.01)
        # The offset: the peak of a zero-padded Fourier transform of the flat top, within half a
        # bin (768000 / 2^21 = 0.37 Hz).
        nfft = 1 << 21
        f = np.fft.fftfreq(nfft, 1 / FS)
        assert f[np.argmax(np.abs(np.fft.fft(flat, nfft)))] == pytest.approx(500.0, abs=FS / nfft)


def test_noise_density_in_the_iq(tmp_path):
    out, iq = run(tmp_path, make_scenario(tmp_path, noise=-163.5), "noisy")
    x = samples(iq).astype(np.complex128)
    _, rows, _ = truth(out)
    # Between pulses only: the first 0.3 s before the first pulse can hold none if it starts later,
    # so take the stretch from 30 ms after one pulse to the next one's start.
    s0 = int((float(rows[0]["emit_stream_s"]) + 0.03) * FS)
    s1 = int(float(rows[1]["emit_stream_s"]) * FS)
    f, pxx = signal.welch(x[s0:s1], fs=FS, nperseg=4096, return_onesided=False)
    # Welch over about 0.9 s in segments of 4096, averaged over all bins: 0.1 dB is many standard
    # errors.
    assert 10 * np.log10(np.mean(pxx)) == pytest.approx(-163.5 + hfplus.IQ2_DB_ABOVE_DBM, abs=0.1)
    assert all(float(r["noise_dbm_per_hz"]) == -163.5 for r in rows)


def test_operator_tuning_changes_the_offset_and_restarts_pulse_index(tmp_path, caplog):
    sc = load_scenario(make_scenario(tmp_path))
    files = injector.RunFiles(tmp_path / "ev", sc, "sitl", {})
    poses = injector.TrackPoses(make_track(tmp_path), 1.8e9)
    from uavrt_sim.models.link import Link
    inj = injector.Injector(sc, Link(sc), files, poses, 1.8e9)
    while inj.pulses_logged < 2:
        inj.make_packet()
    # An operator who uploaded the tag 3 kHz off: the injector warns, and keeps the truth.
    inj.apply_event({"event": "start", "tuned_frequency_hz": 150.1e6 + 3000, "uploaded_tags": [{"id": 2}]},
                    source="mavlink", wall_s=1.8e9 + 2.5)
    assert "outside the decimator" in caplog.text
    while inj.pulses_logged < 3:
        inj.make_packet()
    inj.apply_event({"event": "stop"}, source="mavlink", wall_s=1.8e9 + 4)
    files.close()
    _, rows, _ = truth(tmp_path / "ev")
    assert [r["pulse_index"] for r in rows] == ["0", "1", "0"]
    assert float(rows[2]["stream_offset_hz"]) == 500.0 - 3000
    ev = [json.loads(l) for l in (tmp_path / "ev" / "detection_events.jsonl").read_text().splitlines()]
    assert [(e["event"], e["source"]) for e in ev] == [("start", "scenario"), ("start", "mavlink"), ("stop", "mavlink")]
    assert ev[2]["tuned_frequency_hz"] == 150.1e6 + 3000 and ev[1]["uploaded_tags"] == [{"id": 2}]


# --- refusals (step 4) ------------------------------------------------------------------------------

def _refused(tmp_path, scenario: Path, match: str):
    with pytest.raises(injector.InjectorError, match=match):
        injector.check_scenario(load_scenario(scenario))
    # The command line says so and exits 2, before opening any elevation data.
    from uavrt_sim.sitl.__main__ import main
    assert main(["offline", str(scenario), "--pose-track", str(make_track(tmp_path)), "--iq-out",
                 str(tmp_path / "x.bin"), "--out", str(tmp_path / "x")]) == 2


def test_refuses_more_than_one_tag(tmp_path):
    t = {"lat_deg": LAT0, "lon_deg": LON0, "height_agl_m": 0.5, "frequency_hz": 150.1e6, "eirp_dbm": -20,
         "pulse": {"width_s": 0.02}, "timing": {"interval_s": 1.0}}
    sc = make_scenario(tmp_path, tags=[dict(t, id="a"), dict(t, id="b")])
    _refused(tmp_path, sc, "exactly one tag")


def test_refuses_a_tag_without_pulse_or_timing(tmp_path):
    _refused(tmp_path, make_scenario(tmp_path, pulse=None), "no pulse")
    _refused(tmp_path, make_scenario(tmp_path, timing=None), "no timing")


def test_refuses_a_tag_outside_the_passband(tmp_path):
    _refused(tmp_path, make_scenario(tmp_path, offset_hz=1800.0), "passband")
    _refused(tmp_path, make_scenario(tmp_path, offset_hz=0.0, tuned=150.1e6 - 1750), "passband")
    # 1.7 kHz exactly is allowed.
    injector.check_scenario(load_scenario(make_scenario(tmp_path, offset_hz=-1700.0)))
