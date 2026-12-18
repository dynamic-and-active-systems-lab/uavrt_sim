"""The reports lost on the radio link (uavrt_sim/fast/chain.py, step 6; INTERFACES section 13 as of
2026-12-18), on the synthetic flat site. The measured confirmation share is tested in
test_fast_detection.py (test_confirmation_share)."""

import math
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("rasterio")

from uavrt_sim.fast import chain as fchain  # noqa: E402
from uavrt_sim.fast import synthetic  # noqa: E402
from uavrt_sim.fast.drone import ReplayDrone  # noqa: E402
from uavrt_sim.fast.run import run, simulate  # noqa: E402
from uavrt_sim.models.scenario import load_scenario  # noqa: E402


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    d = tmp_path_factory.mktemp("loss")
    sc = load_scenario(synthetic.make_scenario(d, eirp_dbm=(-10.0, -10.0)))
    drone = ReplayDrone(synthetic.straight_line(d, duration_s=2000.0, speed_m_s=0.5))
    from rf_prop import link
    return sc, drone, link.Link(sc), d


def with_loss(sc, f):
    return replace(sc, receiver=replace(sc.receiver, report_loss_fraction=f))


def test_loss_marks_reports_and_records(setup):
    """At a loss of 0.2, from about 2,600 strong-signal reports: the lost share is 0.2 within 4
    binomial standard errors (0.031); each lost report's pulse has report_lost and not reported; the
    detector's decisions are those of the run without loss (only the link differs)."""
    sc, drone, lk, _ = setup
    a = simulate(sc, drone, link=lk)
    b = simulate(with_loss(sc, 0.2), drone, link=lk)
    sent = [r for r in b.reports if r.logged]
    lost = [r for r in sent if r.lost]
    f = len(lost) / len(sent)
    assert len(sent) > 2000 and abs(f - 0.2) < 4 * math.sqrt(0.2 * 0.8 / len(sent))
    rec = {(r.tag_id, r.index): r for r in b.records}
    for r in lost:
        assert rec[(r.tag_id, r.pulse_index)].report_lost and not rec[(r.tag_id, r.pulse_index)].reported
    assert [(r.tag_id, r.index, r.reported or r.report_lost) for r in b.records] == \
        [(r.tag_id, r.index, r.reported) for r in a.records]
    c = b.counts["all"]
    assert c["detected"] == c["reported"] + c["report_lost"] == a.counts["all"]["reported"]
    assert c["pulse_log_records"] == len(sent) - len(lost)
    assert len(b.logged_reports()) == c["pulse_log_records"]


def test_no_loss_draws_nothing(setup):
    """At 0 (the default) nothing is drawn and no report is lost: the run is w5-1's."""
    sc, drone, lk, _ = setup
    a = simulate(sc, drone, link=lk)
    assert not any(r.lost for r in a.reports) and a.counts["all"]["report_lost"] == 0


def test_loss_streams_are_per_tag(setup):
    """Adding a third tag leaves tags A and B's lost reports as they were (stream report_link/<id>)."""
    sc, drone, lk, d = setup
    t3 = replace(sc.tags[0], id="C", frequency_hz=sc.tags[0].frequency_hz + 50e3)
    sc3 = replace(sc, transmitters=tuple(sc.tags) + (t3,))
    from rf_prop import link
    a = simulate(with_loss(sc, 0.2), drone, link=lk)
    b = simulate(with_loss(sc3, 0.2), drone, link=link.Link(sc3))

    def lost(s, tid):
        return [(r.pulse_index, r.t_s) for r in s.reports if r.tag_id == tid and r.lost]

    for tid in ("A", "B"):
        assert lost(a, tid) == lost(b, tid) and lost(a, tid)


def test_lost_reports_in_the_truth_log(setup, tmp_path):
    sc, drone, lk, d = setup
    p = tmp_path / "lossy.yaml"
    p.write_text((d / "scenario.yaml").read_text().replace("cable_loss_db: 0.0", "cable_loss_db: 0.0\n  report_loss_fraction: 0.1"))
    import shutil
    shutil.copyfile(d / "site.yaml", tmp_path / "site.yaml")
    res = run(p, d / "poses.csv", tmp_path / "run", link=lk)
    import csv
    with open(res.out_dir / "truth.csv") as f:
        rows = list(csv.DictReader(x for x in f if not x.startswith("#")))
    n_lost = sum(r["report_lost"] == "1" for r in rows)
    assert n_lost == res.simulation.counts["all"]["report_lost"] > 0
    assert all(r["reported_snr_db"] != "" for r in rows if r["report_lost"] == "1")


def test_pulse_detector_fold_loss(tmp_path):
    """pulse_detector sends one report per fold; when it is lost, the fold's pulses are lost with
    it (none of them reported, all report_lost)."""
    d = tmp_path
    sc = load_scenario(synthetic.make_scenario(d, eirp_dbm=(-10.0, -10.0), level_jitter_db=0.0,
                                               detector={"model": "pulse_detector", "setting": "cumbria_tag"},
                                               tags=None))
    sc = replace(sc, transmitters=tuple(replace(t, detector_setting=None) for t in sc.tags))
    drone = ReplayDrone(synthetic.straight_line(d, duration_s=1500.0, speed_m_s=0.5))
    s = simulate(with_loss(sc, 0.3), drone)
    folds = [r for r in s.reports if r.logged and not r.false]
    lost = {(r.tag_id, r.group_seq) for r in folds if r.lost}
    assert lost and len(lost) < len(folds)
    for r in s.reports:
        if not r.logged and r.pulse_index is not None:
            rec = next(x for x in s.records if x.tag_id == r.tag_id and x.index == r.pulse_index)
            assert rec.report_lost == ((r.tag_id, r.group_seq) in lost)
            assert rec.reported == (not rec.report_lost)


def test_loss_fraction_checked(setup):
    sc, _, lk, _ = setup
    with pytest.raises(ValueError):
        fchain.FastChain(with_loss(sc, 1.5), link=lk)
    assert np.isclose(fchain.FastChain(with_loss(sc, 0.3), link=lk).report_loss_fraction, 0.3)
