"""Tests for the Graythwaite comparison script (task w2-2), validation/cumbria/comparison/compare.py.

The statistics helpers and the loaders are checked offline against hand-built inputs. The last
test re-predicts a sample of pulses and compares them with the committed per-pulse results; it
needs the Environment Agency lidar in the shared data folder and skips without it.
"""

from __future__ import annotations

import csv
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from uavrt_sim.models import scenario as scn

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "validation" / "cumbria" / "comparison"


def _load_compare():
    spec = importlib.util.spec_from_file_location("cumbria_compare", HERE / "compare.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses look the module up while the class is built
    spec.loader.exec_module(mod)
    return mod


C = _load_compare()


def test_fit_offset_is_the_median_of_differences_and_skips_non_finite():
    measured = np.array([-100.0, -101.0, -102.0, -103.0, -50.0])
    predicted = np.array([-60.0, -60.0, -60.0, -60.0, -np.inf])
    assert C.fit_offset_db(measured, predicted) == pytest.approx(-41.5)


def test_spread_on_known_values():
    r = np.arange(1.0, 12.0)  # 1..11
    s = C.spread(np.r_[r, np.nan])
    assert s["n"] == 11
    assert s["median_db"] == 6.0
    assert s["mad_db"] == 3.0  # |r - 6| = 0,1,1,2,2,3,3,4,4,5,5
    assert s["p10_db"] == pytest.approx(2.0)
    assert s["p90_db"] == pytest.approx(10.0)
    assert s["p10_p90_db"] == pytest.approx(8.0)
    assert s["rms_db"] == pytest.approx(math.sqrt(np.mean(r * r)))


def test_median_standard_error_matches_the_normal_formula():
    # A large sample laid out on normal quantiles: MAD * 1.4826 recovers sigma, so the standard
    # error should be sqrt(pi/2) * sigma / sqrt(n) (Kendall and Stuart, section 10.10).
    from statistics import NormalDist

    n, sigma = 20001, 3.0
    q = np.array([NormalDist().inv_cdf((i + 0.5) / n) for i in range(n)]) * sigma
    assert C.median_standard_error_db(q) == pytest.approx(math.sqrt(math.pi / 2) * sigma / math.sqrt(n), rel=1e-3)
    assert math.isnan(C.median_standard_error_db(np.array([1.0])))


def test_angle_bins_recover_an_angle_dependent_offset():
    dep = np.array([5.0, 6, 7, 25, 26, 27, 70, 71, 72])
    true_offset = np.where(dep < 10, -30.0, np.where(dep < 30, -40.0, -20.0))
    predicted = -80.0 - dep  # any shape; the offset is what the bins must find
    bins = C.angle_bin_offsets(dep, predicted + true_offset, predicted)
    by_lo = {b["bin_lo_deg"]: b for b in bins}
    assert by_lo[0.0]["offset_db"] == pytest.approx(-30.0)
    assert by_lo[20.0]["offset_db"] == pytest.approx(-40.0)
    assert by_lo[60.0]["offset_db"] == pytest.approx(-20.0)
    assert by_lo[10.0]["n"] == 0 and math.isnan(by_lo[10.0]["offset_db"])


def test_drone_height_follows_contract_gap_3():
    class FlatDem:
        def elevation_amsl_m(self, lat, lon):
            return 100.0

    pulses = C.load_pulses()
    flights = C.load_flights()
    amsl, ground = C.drone_amsl_m(FlatDem(), flights, pulses)
    assert set(ground) == set(flights) and all(g == 100.0 for g in ground.values())
    np.testing.assert_allclose(amsl, 100.0 + C.GPS_ANTENNA_ON_LANDED_DRONE_M + pulses.above_takeoff_m)


def test_pulses_load_with_signal_density_as_snr_plus_noise():
    pulses = C.load_pulses()
    # The three survey flights only: the range flights added by task w2-4 are left out by default.
    assert len(pulses) == 3247
    assert set(pulses.flight_id) == {f"cumbria-2025-11-21-{h}ft" for h in (200, 300, 400)}
    with open(REPO / "validation" / "cumbria" / "pulses.csv", newline="") as f:
        first = next(csv.DictReader(f))
    assert pulses.measured_dbm_per_hz[0] == pytest.approx(float(first["snr_db"]) + float(first["noise_dbm_per_hz"]))


def test_scenario_tags_match_the_dataset():
    sc = scn.load_scenario(C.SCENARIO_PATH)
    with open(REPO / "validation" / "cumbria" / "tags.yaml") as f:
        tags = {t["name"]: t for t in yaml.safe_load(f)["tags"]}
    assert [t.id for t in sc.tags] == ["A", "B"]
    for t in sc.tags:
        ref = tags[t.id]
        assert t.position.lat_deg == ref["position"]["lat_deg"]
        assert t.position.lon_deg == ref["position"]["lon_deg"]
        assert t.frequency_hz == ref["nominal_frequency_hz"]
        assert t.height_agl_m == 0.05 and t.polarization == "horizontal" and t.eirp_dbm == 0.0
    assert sc.receiver.antenna.pattern == "half_wave_dipole" and sc.receiver.antenna.mount == "hanging"
    assert sc.receiver.cable_loss_db == 0.0
    assert sc.site.name == "cumbria-graythwaite"


def test_each_variant_changes_one_thing():
    base = scn.load_scenario(C.SCENARIO_PATH)
    vs = {name: sc for name, _, sc in C.variants(base)}
    assert vs["baseline"] is base
    assert scn.elevation_order(vs["glo30_only"]) == ("glo30",)
    assert all(t.polarization == "vertical" for t in vs["vertical_pol"].tags)
    assert all(t.height_agl_m == 0.3 for t in vs["tag_0.3m"].tags)
    assert all(t.height_agl_m == 1.0 for t in vs["tag_1m"].tags)
    assert vs["medium_dry_ground"].site.ground_type == "medium_dry_ground"
    assert vs["isotropic_rx"].receiver.antenna.pattern == "isotropic"
    for name, sc in vs.items():
        if name == "baseline":
            continue
        changed = [f for f in ("site", "tags", "receiver", "propagation") if getattr(sc, f) != getattr(base, f)]
        assert len(changed) == 1, (name, changed)


def _lidar_available() -> bool:
    folder = scn.data_dir() / "cumbria-graythwaite" / "ea_lidar_dtm_1m"
    return any(folder.glob("*.tif"))


def test_all_kinds_keep_every_flight():
    every = C.load_pulses(kinds=None)
    surveys = C.load_pulses()
    assert len(every) >= len(surveys)
    flights = C.load_flights()
    assert set(every.flight_id) <= set(flights)


@pytest.mark.skipif(not _lidar_available(), reason="needs the Graythwaite lidar in the shared data folder")
def test_current_predictions_reproduce_the_report():
    """pulses_baseline.csv records task w2-2's run with the level ground plane (pull request #18)
    and is kept as that record. The current link model (#19 onward) is checked against the
    validation report's saved predictions instead, matched pulse by pulse."""
    import gzip

    from uavrt_sim.models import link

    pulses = C.load_pulses()
    flights = C.load_flights()
    sc = scn.load_scenario(C.SCENARIO_PATH)
    lk = link.Link(sc)
    amsl, _ = C.drone_amsl_m(lk.dem, flights, pulses)
    which = np.zeros(len(pulses), bool)
    which[::97] = True
    pred = C.predict(lk, {t.id: t for t in sc.tags}, pulses, amsl, which=which)
    with gzip.open(REPO / "validation" / "cumbria" / "report" / "predictions.csv.gz", "rt", newline="") as f:
        saved = {(r["flight_id"], r["utc_unix_s"], r["tag"]): float(r["full_forest__power_dbm"]) for r in csv.DictReader(f)}
    idx = np.flatnonzero(which)
    committed = np.array([saved[(pulses.flight_id[i], f"{pulses.utc_unix_s[i]:.3f}", pulses.tag[i])] for i in idx])
    # The file holds four decimals.
    np.testing.assert_allclose(pred["received_power_dbm"], committed, atol=1e-3)
