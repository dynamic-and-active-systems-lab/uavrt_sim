"""The fast simulator's chain per pulse (uavrt_sim/fast/chain.py), on a synthetic flat site so the
tests need no downloaded data. Tolerances are stated where used."""

import math
from dataclasses import replace

import numpy as np
import pytest
import yaml

pytest.importorskip("rasterio")

from rf_prop import link as rf_link  # noqa: E402
from rf_prop.types import Attitude, GeoPoint  # noqa: E402
from uavrt_sim.fast import chain as fchain  # noqa: E402
from uavrt_sim.fast import synthetic  # noqa: E402
from uavrt_sim.fast.drone import ReplayDrone  # noqa: E402
from uavrt_sim.models.scenario import load_scenario  # noqa: E402

FADING = {"enabled": True, "k_factor_db": 0, "shadowing_sigma_db": 3.6, "shadowing_corr_distance_m": 80}


def setup(tmp_path, **kw):
    sc = load_scenario(synthetic.make_scenario(tmp_path, fading=FADING, **kw))
    drone = ReplayDrone(synthetic.straight_line(tmp_path, duration_s=200.0, speed_m_s=6.0))
    return sc, drone


def test_link_equals_faded_power_every_pulse(tmp_path):
    """The chain's link (batched median, then rf_prop's FadingField) against Link.faded_power called
    pulse by pulse: received power, shadowing, fading and every truth-log component within 1e-6 dB
    (rf_prop's batch tolerance, its contract section 14). The pass runs from 600 m south to 600 m
    north of the reference point, so P.1812 is in the blend beyond 250 m."""
    sc, drone = setup(tmp_path)
    ch = fchain.FastChain(sc)
    recs, _ = ch.step(drone.end_s, drone)
    lk = rf_link.Link(sc)
    tags = {t.id: t for t in sc.tags}
    assert any(r.link["blend_weight"] > 0 for r in recs)
    n = 0
    for r in recs:
        res = lk.faded_power(tags[r.tag_id], GeoPoint(r.lat_deg, r.lon_deg, r.amsl_m),
                             Attitude(r.roll_deg, r.pitch_deg, r.yaw_deg))
        assert r.received_power_dbm == pytest.approx(res.faded_power_dbm, abs=1e-6)
        assert r.median_power_dbm == pytest.approx(res.received_power_dbm, abs=1e-6)
        assert r.shadowing_db == pytest.approx(res.shadowing_db, abs=1e-9)
        assert r.fading_db == pytest.approx(res.fading_db, abs=1e-9)
        for c in fchain.LINK_COLUMNS:
            want = getattr(res, {"elevation_at_drone_deg": "elevation_at_rx_deg", "tag_cover_loss_db": "tx_cover_loss_db"}.get(c, c))
            if isinstance(want, float) and math.isnan(want):
                assert math.isnan(r.link[c])
            else:
                assert r.link[c] == pytest.approx(want, abs=1e-6)
        n += 1
    assert n == len(recs) > 200


def test_pn0_and_jitter(tmp_path):
    """P/N0 = received power + jitter - noise floor, exactly; the jitter's standard deviation is
    level_jitter_db (1.4 dB) within 0.15 dB over about 260 pulses (sampling spread about 0.06 dB),
    and 0 with level_jitter_db 0."""
    sc, drone = setup(tmp_path)
    recs, _ = fchain.FastChain(sc).step(drone.end_s, drone)
    j = np.array([r.level_jitter_db for r in recs])
    assert abs(np.std(j) - 1.4) < 0.15
    for r in recs:
        assert r.p_over_n0_db_hz == r.received_power_dbm + r.level_jitter_db - sc.receiver.noise_floor_dbm_per_hz
    sc0, drone0 = setup(tmp_path / "nojit", level_jitter_db=0.0)
    recs0, _ = fchain.FastChain(sc0).step(drone0.end_s, drone0)
    assert all(r.level_jitter_db == 0.0 for r in recs0)


def test_adding_a_tag_changes_no_other_tags_draws(tmp_path):
    """Per-tag streams (INTERFACES section 8, gap 9): a third tag added at the end leaves tags A and
    B's pulse times, jitter, fading, P/N0, reported flags and reported SNRs exactly as they were."""
    sc, drone = setup(tmp_path)
    extra = replace(sc.tags[0], id="C", position=replace(sc.tags[0].position, lat_deg=sc.tags[0].position.lat_deg + 0.001),
                    detector_setting="cumbria_tag_b")
    sc3 = replace(sc, transmitters=sc.tags + (extra,))
    a, _ = fchain.FastChain(sc).step(drone.end_s, drone)
    b, _ = fchain.FastChain(sc3).step(drone.end_s, drone)
    key = lambda r: (r.t_s, r.level_jitter_db, r.shadowing_db, r.fading_db, r.p_over_n0_db_hz, r.reported,  # noqa: E731
                     r.reported_snr_db if r.reported else None)
    for tid in ("A", "B"):
        ka = [key(r) for r in a if r.tag_id == tid]
        kb = [key(r) for r in b if r.tag_id == tid]
        assert ka == kb
    assert any(r.tag_id == "C" for r in b)


def test_same_seed_same_run_other_seed_differs(tmp_path):
    sc, drone = setup(tmp_path)
    a, ra = fchain.FastChain(sc).step(drone.end_s, drone)
    b, rb = fchain.FastChain(sc).step(drone.end_s, drone)
    assert [(r.t_s, r.p_over_n0_db_hz, r.reported) for r in a] == [(r.t_s, r.p_over_n0_db_hz, r.reported) for r in b]
    c, _ = fchain.FastChain(replace(sc, seed=sc.seed + 1)).step(drone.end_s, drone)
    assert [r.p_over_n0_db_hz for r in a] != [r.p_over_n0_db_hz for r in c]


def test_stepping_equals_one_step(tmp_path):
    """Stepping the chain forward 10 s at a time (as a steered drone will) gives the same pulses,
    reported flags and reports as one step over the whole table, and the same levels within 1e-9 dB:
    rf_prop's batched call rounds the last digits differently for arrays of other lengths (about
    1e-12 dB here)."""
    sc, drone = setup(tmp_path)
    a, ra = fchain.FastChain(sc).step(drone.end_s, drone)
    ch = fchain.FastChain(sc)
    b, rb = [], []
    for t in np.arange(10.0, drone.end_s + 10.0, 10.0):
        x, y = ch.step(min(t, drone.end_s), drone)
        b += x
        rb += y
    a = sorted(a, key=lambda r: (r.tag_id, r.index))
    b = sorted(b, key=lambda r: (r.tag_id, r.index))
    assert [(r.tag_id, r.index, r.t_s, r.reported) for r in a] == [(r.tag_id, r.index, r.t_s, r.reported) for r in b]
    assert np.max(np.abs(np.array([r.p_over_n0_db_hz for r in a]) - [r.p_over_n0_db_hz for r in b])) < 1e-9
    ra = sorted(ra, key=lambda r: (r.tag_id, r.t_s, r.group_ind))
    rb = sorted(rb, key=lambda r: (r.tag_id, r.t_s, r.group_ind))
    assert [(r.tag_id, r.t_s, r.pulse_index, r.group_seq, r.group_ind) for r in ra] == \
        [(r.tag_id, r.t_s, r.pulse_index, r.group_seq, r.group_ind) for r in rb]
    assert np.max(np.abs(np.array([r.snr_db for r in ra]) - [r.snr_db for r in rb])) < 1e-9


def test_pulses_outside_the_pose_table(tmp_path):
    """A table starting at 30 s and with a 40 s hole (max_gap_s 5): pulses there are not simulated,
    are counted, carry no link, and are never reported."""
    sc = load_scenario(synthetic.make_scenario(tmp_path, fading=FADING))
    p = synthetic.straight_line(tmp_path, duration_s=200.0, max_gap_s=5.0, drop=(80.0, 120.0))
    tab = ReplayDrone(p).table
    keep = tab.time_s >= 30.0
    for k in ("time_s", "lat_deg", "lon_deg", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg"):
        setattr(tab, k, getattr(tab, k)[keep])
    drone = ReplayDrone(tab)
    recs, _ = fchain.FastChain(sc).step(drone.end_s, drone)
    out = [r for r in recs if not r.covered]
    assert all(r.t_s < 30.0 or 79.0 < r.t_s < 121.0 for r in out)
    assert sum(r.t_s < 30.0 for r in out) >= 2 * 19 and sum(30 < r.t_s for r in out) >= 2 * 25
    assert all(not r.reported and math.isnan(r.received_power_dbm) for r in out)
    assert all(r.covered for r in recs if 30.0 <= r.t_s <= 79.0 or 121.0 <= r.t_s <= drone.end_s)


def test_scenario_without_detector_or_pulses_is_refused(tmp_path):
    p = synthetic.make_scenario(tmp_path)
    d = yaml.safe_load(p.read_text())
    del d["receiver"]["detector"]
    p.write_text(yaml.safe_dump(d))
    with pytest.raises(ValueError, match="receiver.detector"):
        fchain.FastChain(load_scenario(p))
