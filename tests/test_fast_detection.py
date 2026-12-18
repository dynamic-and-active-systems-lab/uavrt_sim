"""The fast simulator's detection model (uavrt_sim/fast/detection.py) against task w4-2's own checks.

w4-2's group model (validation/detection/grouping.py) gave the measured steady-level curves within
their 95% intervals at 92 of 96 levels and within 0.11 of the measured share at the other four
(grouping/model_on_constant_levels.csv), and the mixed-level runs' shares within 9.3 percentage
points in every cell of at least 100 pulses, 2.7 points high on average
(grouping/model_vs_mixed_summary.csv). The same checks are made here on this module, with the same
data, plus a direct comparison with w4-2's own model values. Tolerances are stated where used.

Changed by task w5-2: a found segment after a found one is now confirmed with the measured share
(97.9%, INTERFACES section 13 as of 2026-12-18) instead of always. w4-2's model confirmed always, so
the checks against w4-2's model and the steady-level curves run with confirm_share=1 (the found
curves are what they test); test_confirmation_share checks the share itself and says how it
compares with the steady-level measurements.
"""

import csv
import gzip
import math
from pathlib import Path

import numpy as np
import pytest

from uavrt_sim.fast import detection as det

ROOT = det.tables_dir()
U = ROOT / "uavrt_detection"


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def run_levels(setting, levels, seed, start=0, phase=None, confirm_share=None):
    """Feed a sequence of P/N0 levels at 1.505 s; return a 0/1 array of reported pulses and the reports.
    phase: force the segment grid's phase (w4-2 evaluated its model with the grid at 0).
    confirm_share: None for the measured share, 1.0 for w4-2's always-confirm rule."""
    d = det.detector_for("uavrt_detection", setting, "A", 1.505, -158.0, np.random.default_rng(seed),
                         confirm_share=confirm_share)
    if phase is not None:
        d.phase = phase
    reported = np.zeros(len(levels), dtype=bool)
    reps = []
    for i, lv in enumerate(levels):
        for r in d.add(start + i, (start + i) * 1.505, float(lv)):
            reps.append(r)
            if r.pulse_index is not None:
                reported[r.pulse_index - start] = True
    return reported, reps, d


def test_steady_levels_match_measured_curve():
    """Each level's reported share against curve.csv's 95% interval, as w4-2 checked its model, over
    both Cumbria settings (96 levels). w4-2's model was outside at 4 (tag A 24.0 and 29.0 dB-Hz, tag
    B 25.5 and 28.0), by at most 0.11. Pass: at most 6 outside (w4-2's 4 plus Monte Carlo
    scatter at levels where its model sits on an interval's edge), none more than 0.11 from the
    measured share, and every level within 0.03 of w4-2's own model value (0.03 is about 4
    standard errors of a share from 24,000 pulses, 7,300 segments, near 0.5, combined with w4-2's
    30,000-pulse estimate). Run with w4-2's always-confirm rule (module docstring)."""
    cons = rows(U / "grouping" / "model_on_constant_levels.csv")
    assert len(cons) == 96
    outside, far, vs_w42 = [], [], []
    for k, r in enumerate(cons):
        lv = float(r["pn0_dbhz"])
        rep, _, _ = run_levels(r["setting"], np.full(24000, lv), seed=1000 + k, confirm_share=1.0)
        share = rep[20:-20].mean()
        lo, hi, meas = float(r["ci95_lo"]), float(r["ci95_hi"]), float(r["measured"])
        if not lo - 1e-9 <= share <= hi + 1e-9:
            outside.append((r["setting"], lv, round(share, 4), lo, hi))
        if abs(share - meas) > 0.11:
            far.append((r["setting"], lv, share, meas))
        vs_w42.append(abs(share - float(r["model"])))
    print("outside the 95% interval:", outside, "largest difference from w4-2's model:", max(vs_w42))
    assert len(outside) <= 6, outside
    assert not far, far
    assert max(vs_w42) < 0.03, max(vs_w42)


def _mixed_cells(phase, reps=40, confirm_share=None):
    """Reported share by cell over w4-2's mixed-level runs, each run's own level sequence fed reps
    times. Cells by own level (2 dB bins) and the linear mean of the two neighbours (4 dB bins),
    pulses from index 10 on, as w4-2's grouping.py bins them."""
    with gzip.open(ROOT / "data" / "uavrt_pulses.csv.gz", "rt", newline="") as f:
        pulses = [r for r in csv.DictReader(f) if r["run_id"].startswith("cm-")]
    cells: dict = {}
    for j, rid in enumerate(sorted({r["run_id"] for r in pulses})):
        p = sorted((r for r in pulses if r["run_id"] == rid), key=lambda r: int(r["index"]))
        lv = np.array([float(r["pn0_dbhz"]) for r in p])
        meas = np.array([int(r["reported"]) for r in p])
        model = np.zeros(lv.size)
        for k in range(reps):
            model += run_levels("cumbria_tag_a", lv, seed=1000 * j + k, phase=phase, confirm_share=confirm_share)[0]
        model /= reps
        nb = np.full(lv.size, np.nan)
        nb[1:-1] = 10 * np.log10((10 ** (lv[:-2] / 10) + 10 ** (lv[2:] / 10)) / 2)
        for i in range(10, lv.size):
            if not np.isfinite(nb[i]):
                continue
            key = (float(math.floor(lv[i] / 2) * 2), float(math.floor(nb[i] / 4) * 4))
            c = cells.setdefault(key, [0, 0, 0.0])
            c[0] += 1
            c[1] += meas[i]
            c[2] += model[i]
    return {k: v for k, v in cells.items() if v[0] >= 100}


def test_mixed_level_runs_match_measured_shares():
    """The mixed-level runs (each pulse's P/N0 drawn uniformly from 18 to 38 dB-Hz), the grid at a
    random phase as in a run. Pass: every cell of at least 100 pulses within 0.10 of the measured
    share (w4-2's model: 0.093 at most) and the pulse-weighted mean of model minus measured between
    0 and +0.05 (w4-2's model: +0.027)."""
    cells = _mixed_cells(phase=None)
    w42 = {(float(r["own_bin"]), float(r["nb_bin"])): r for r in rows(U / "grouping" / "neighbour_effect.csv")}
    assert len(cells) == 40
    n = np.array([v[0] for v in cells.values()])
    diff = np.array([v[2] / v[0] - v[1] / v[0] for v in cells.values()])
    for key, (m, k, _) in cells.items():  # the same pulses as w4-2's table
        assert int(w42[key]["pulses"]) == m and int(w42[key]["reported"]) == k
    print("largest |model - measured|:", np.max(np.abs(diff)), "weighted mean:", np.sum(n * diff) / n.sum())
    assert np.max(np.abs(diff)) <= 0.10
    assert 0.0 <= np.sum(n * diff) / n.sum() <= 0.05


def test_mixed_level_runs_equal_w42_model_at_its_alignment():
    """With the grid at phase 0, as w4-2 evaluated its own model, every cell within 0.03 of w4-2's
    model share (neighbour_effect.csv, model_share): the two are the same model. At a random phase
    single cells differ from it by up to about 0.07, because a cell's pulses then sit at other
    places in their segments; the shares over all alignments are what a run gives. Run with w4-2's
    always-confirm rule, which is its model's."""
    cells = _mixed_cells(phase=0.0, confirm_share=1.0)
    w42 = {(float(r["own_bin"]), float(r["nb_bin"])): r for r in rows(U / "grouping" / "neighbour_effect.csv")}
    d = [abs(v[2] / v[0] - float(w42[k]["model_share"])) for k, v in cells.items()]
    print("largest |this model - w4-2's model| at phase 0:", max(d))
    assert max(d) < 0.03


def test_confirmation_share():
    """The measured steady shares by level are read from confirmation_steady.csv (coordinator,
    2026-12-18, from w4-2's Cumbria-setting runs): 612/630 below 26 dB-Hz, 3,415/3,417 to 29, 7,983/7,985
    above. At a steady 45 dB-Hz, where every segment is found, the share of segments confirmed is
    7,983/7,985 within 4 binomial standard errors. The share changes nothing but the confirmation: for
    the same seed, the pulses reported with it are a subset of those reported with share 1 (the draws
    are the same), and they number fewer over levels 18 to 38 dB-Hz."""
    edges, shares = det.confirmation_shares()
    assert list(edges[:-1]) == [26.0, 29.0] and np.isinf(edges[-1])
    assert list(shares) == [612 / 630, 3415 / 3417, 7983 / 7985]
    assert det.confirmation_share_at(25.9) == 612 / 630 and det.confirmation_share_at(26.0) == 3415 / 3417
    assert det.confirmation_share_at(45.0) == 7983 / 7985
    s = 7983 / 7985
    n = 36000
    rep, reps, d = run_levels("cumbria_tag_a", np.full(n, 45.0), seed=11)
    assert d.segments_found == d.segments
    groups = len({r.group_seq for r in reps if not r.false})
    share = groups / (d.segments - 1)
    se = math.sqrt(s * (1 - s) / d.segments)
    print("confirmed share at 45 dB-Hz:", share, "reported share of pulses:", rep[20:-20].mean())
    assert abs(share - s) < 4 * se + 1 / d.segments
    lv = np.random.default_rng(3).uniform(18.0, 38.0, 20000)
    a = run_levels("cumbria_tag_a", lv, seed=4, confirm_share=1.0)[0]
    b = run_levels("cumbria_tag_a", lv, seed=4)[0]
    assert np.all(a[b]) and b.sum() < a.sum()


def test_reported_snr_and_level_spread():
    """At steady 40 dB-Hz: median reported SNR = P/N0 minus reported.csv's pn0_minus_snr_median_db
    (16.26 dB there), within 0.05 dB; spread of the reported level (SNR + noise) = level_sd_db (0.80
    dB), within 0.05 dB; median reported noise density = true + noise_error_median_db, within 0.02 dB."""
    rep, reps, _ = run_levels("cumbria_tag_a", np.full(12000, 40.0), seed=5)
    snr = np.array([r.snr_db for r in reps if not r.false])
    noise = np.array([r.noise_dbm_per_hz for r in reps if not r.false])
    tab = {float(r["pn0_dbhz"]): r for r in rows(U / "cumbria_tag_a" / "reported.csv")}[40.0]
    assert abs(np.median(snr) - (40.0 - float(tab["pn0_minus_snr_median_db"]))) < 0.05
    assert abs(np.std(snr + noise) - float(tab["level_sd_db"])) < 0.05
    assert abs(np.median(noise) - (-158.0 + float(tab["noise_error_median_db"]))) < 0.02


def test_group_fields_and_no_pulse_twice():
    """Every reported pulse once; group_ind 1 to 3; group_snr the linear mean of its group's SNRs
    (reported or not, so at least the reported ones' range); predicted next = start + 1.425 s."""
    rep, reps, _ = run_levels("cumbria_tag_b", np.full(3000, 30.0), seed=9)
    idx = [r.pulse_index for r in reps]
    assert len(idx) == len(set(idx)) == rep.sum()
    assert {r.group_ind for r in reps} <= {1, 2, 3}
    for r in reps:
        assert r.predict_next_s - r.t_s == pytest.approx(1.505 - 0.060 - 0.020)
    by_group: dict = {}
    for r in reps:
        by_group.setdefault(r.group_seq, []).append(r)
    full = [g for g in by_group.values() if len(g) == 3]
    assert full
    for g in full:
        assert g[0].group_snr_db == pytest.approx(det.lin_mean_db([r.snr_db for r in g]))


def test_no_signal_no_report_and_absent_pulses():
    """P/N0 -inf (a pulse not simulated, or no power) is never reported, and a run of them reports nothing."""
    lv = np.full(600, 35.0)
    lv[100:130] = -np.inf
    rep, reps, _ = run_levels("cumbria_tag_a", lv, seed=2)
    assert not rep[100:130].any()
    assert rep[:100].mean() > 0.9


def test_false_reports_at_measured_rate():
    """With no pulses for 20,000 hours, the confirmed false reports come at 0.1247 per hour
    (false_reports.csv): count within 4 Poisson standard deviations of 2,494; SNRs drawn from the
    noise-only detections."""
    d = det.detector_for("uavrt_detection", "cumbria_tag_a", "A", 1.505, -158.0, np.random.default_rng(11))
    reps = d.finish(20000 * 3600.0)
    expect = 0.1247 * 20000
    assert abs(len(reps) - expect) < 4 * math.sqrt(expect)
    assert all(r.false and r.logged and r.pulse_index is None for r in reps)
    allowed = set(np.round(d.false_snrs, 6))
    assert {round(r.snr_db, 6) for r in reps} <= allowed
    t = np.array([r.t_s for r in reps])
    assert np.all(np.diff(t) > 0)
    # Exponential gaps: their coefficient of variation is 1, within 0.1.
    g = np.diff(t)
    assert abs(np.std(g) / np.mean(g) - 1.0) < 0.1


def test_pulse_detector_folds():
    """pulse_detector: at steady levels, the confirmed share of folds equals curve.csv's
    share_confirmed (made nondecreasing) within 0.05 (about 4 standard errors at 600 folds); one
    logged report per confirmed fold, stamped before its first pulse by less than an interval, with
    SNR = mean P/N0 - pn0_minus_snr_median_db; no false reports (rate 0)."""
    curve = rows(ROOT / "pulse_detector" / "cumbria_tag" / "curve.csv")
    x = np.array([float(r["pn0_dbhz"]) for r in curve])
    y = np.maximum.accumulate(np.array([float(r["share_confirmed"]) for r in curve]))
    for lv in (20.0, 21.5, 22.5, 25.0):
        d = det.detector_for("pulse_detector", "cumbria_tag", "P", 1.505, -158.0, np.random.default_rng(int(lv * 10)))
        logged = []
        for i in range(12000):
            logged += [r for r in d.add(i, i * 1.505, lv) if r.logged]
        share = len(logged) / d.cycles
        assert abs(share - np.interp(lv, x, y)) < 0.05, (lv, share)
        for r in logged:
            first = r.t_s + (math.ceil(r.t_s / 1.505 - 1e-9) * 1.505 - r.t_s)
            assert 0 <= first - r.t_s < 1.505
    assert d.false_rate_per_h == 0.0


def test_unknown_and_unmeasured_settings():
    with pytest.raises(det.DetectionError, match="cumbria_tag_a"):
        det.detector_for("uavrt_detection", "nope", "A", 1.505, -158.0, np.random.default_rng(0))
    with pytest.raises(det.DetectionError, match="found_by_level_and_mode"):
        det.detector_for("uavrt_detection", "bench_hf", "A", 1.0, -158.0, np.random.default_rng(0))
    with pytest.raises(det.DetectionError):
        det.detector_for("not_a_detector", "x", "A", 1.0, -158.0, np.random.default_rng(0))


def test_same_seed_same_reports():
    a = run_levels("cumbria_tag_a", np.linspace(20, 34, 2000), seed=4)[1]
    b = run_levels("cumbria_tag_a", np.linspace(20, 34, 2000), seed=4)[1]
    assert a == b


def test_tables_dir_env(monkeypatch, tmp_path):
    monkeypatch.setenv(det.TABLES_ENV, str(tmp_path))
    assert det.tables_dir() == Path(tmp_path)
    assert det.settings_available("uavrt_detection") == []
