"""The simulated uavrt_detection curves against the two places the real system was measured (task w4-2,
items 4 to 6): the bench test of 2026-11-27 and the Cumbria flights of 2025-11-21.

Item 4, the 1.7 dB. w4-1 found 1.70 dB of pulse-to-pulse scatter, per pulse, in the measured level
(reported SNR plus reported noise density) over 133 pairs of consecutive pulses with the drone moved
less than 0.5 m (fit_fading.hover_pairs, hover_noise). Here each hover pulse's P/N0 is taken from its
reported SNR (P/N0 = SNR + the simulated offset at that level), and the detector's own error in the
reported level at that P/N0 is drawn from the simulated pulses at the nearest constant level (the
empirical errors, not a normal fit). The scatter of the pair differences, as w4-1 computes it
(1.4826 MAD / sqrt 2), averaged over HOVER_DRAWS draws, is what the detector alone gives.

Item 5, the bench. threshold_results.csv (hub, testing/2026-11-27-bench-leakage-threshold/, copied
into data/ by --parse) gives each session's P/N0 and confirmed detections "of ~50". The simulated
share at that P/N0 (bench settings, 15 ms pulses) times 50 is compared with the count, with the
binomial 95% range for 50 pulses.

Item 6, the field. Every heard and missed pulse of the Graythwaite flights with a trusted prediction
(fit_fading.detection_groups: the surveys and the range line, both tags, and tag B on the long-range
flight; drone at least 6 m up) gets a true P/N0 for each of N_SEEDS scenario seeds:

    P/N0 = predicted SNR + C - (F + sigma S - centre) + e

predicted SNR as w4-1 defines it (fit_fading.Context.psnr); C the simulated offset between P/N0 and the
reported level at strong signals (reported.csv, level_error_median_db at P/N0 >= 30 dB-Hz, sign
reversed); F and S rf_prop's fast fading (K = 0 dB) and unit shadowing (80 m) at the pulse's own
position (fading_stats.Simulation), sigma 3.6 dB (fading.yaml); centre the median of the simulated
loss over the same heard pulses that set the tag's offset, as w4-1 centres its residuals; e normal
with the part of the hover scatter the detector does not explain (item 4), sqrt(1.70^2 - s_det^2).
The chance each pulse is heard is the constant-level curve of the matching tag setting at that P/N0
(per-pulse), or the group model (grouping.simulate_uavrt) run along each flight's pulse sequence.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FADING = REPO / "validation" / "cumbria" / "fading_fit"
BENCH_SRC = Path.home() / "Developer" / "uavrt" / "testing" / "2026-11-27-bench-leakage-threshold" / "threshold_results.csv"

HOVER_SIGMA_DB = 1.70   # w4-1 report, item 4a (fit_fading.hover_noise, sigma_n_db)
HOVER_DRAWS = 400
HOVER_SEED = 20261219
N_SEEDS = 100
SEEDS = tuple(range(1, N_SEEDS + 1))
NOISE_SEED = 20261220
K_DB, SIGMA_DB, DC_M = 0.0, 3.6, 80.0   # fading.yaml (w4-1)
BENCH_PULSES = 50       # the bench README's "Detected (of ~50)"
DELTA_GRID = np.round(np.arange(-10.0, 20.0001, 0.1), 2)
CAL_MIN_PSNR_DB = 8.0   # the calibration line is fitted on heard pulses above this predicted SNR
BOOT_N = 300
BOOT_BLOCK = 50
BOOT_SEED = 20261221
BIN_DB = 2.0


def write_csv(df, path, digits=4):
    df = df.copy()
    for c in df.columns:
        if df[c].dtype.kind == "f":
            df[c] = df[c].map(lambda v: "" if not np.isfinite(v) else f"{v:.{digits}f}")
    df.to_csv(path, index=False)


def robust_sd(x):
    x = np.asarray(x, float)
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def curve_fn(cv, col="share_reported"):
    x = cv.pn0_dbhz.to_numpy(float)
    y = np.maximum.accumulate(cv[col].to_numpy(float))
    return lambda v: np.interp(v, x, y, left=0.0, right=1.0)


def strong_offset(rp):
    """C: P/N0 minus the reported level, dB, at strong signals (P/N0 >= 30 dB-Hz, where it is flat)."""
    s = rp[rp.pn0_dbhz >= 30]
    return float(-np.median(s.level_error_median_db))


def snr_offset_at(rp):
    """P/N0 minus reported SNR (median) as a function of reported SNR, for mapping a reported SNR back."""
    s = rp.sort_values("snr_median_db")
    return lambda snr: np.interp(snr, s.snr_median_db.to_numpy(float), s.pn0_minus_snr_median_db.to_numpy(float))


# --- item 4 -----------------------------------------------------------------------------------------


def hover(U, res, ctx, ff):
    I, J, _ = ff.hover_pairs(ctx)
    P = ctx.P
    snr = P.measured_dbm_per_hz - P.noise_dbm_per_hz
    rng = np.random.default_rng(HOVER_SEED)
    out = {}
    tag_setting = {"A": ("ca-", "cumbria_tag_a"), "B": ("cb-", "cumbria_tag_b")}
    errs = {}
    pn0 = np.full(P.n, np.nan)
    for tag, (prefix, setting) in tag_setting.items():
        rp = res["reported"][("uavrt_detection", setting)]
        sel = U[U.run_id.str.startswith(prefix) & (U.reported == 1) & (U["index"] >= 10)]
        lev = (sel.snr_db + sel.noise_db - (sel.pn0_dbhz - 98.0)).to_numpy(float)
        errs[tag] = {lv: lev[(sel.pn0_dbhz == lv).to_numpy()] for lv in sorted(set(sel.pn0_dbhz))}
        m = P.tag == tag
        pn0[m] = snr[m] + snr_offset_at(rp)(snr[m])
    levels = {t: np.array(sorted(e)) for t, e in errs.items()}

    def draw(i):
        t = P.tag[i]
        lv = levels[t][np.argmin(np.abs(levels[t] - pn0[i]))]
        e = errs[t][lv]
        return e[rng.integers(0, e.size)]

    sims = []
    for _ in range(HOVER_DRAWS):
        d = np.array([draw(j) - draw(i) for i, j in zip(I, J)])
        sims.append(robust_sd(d) / math.sqrt(2))
    sims = np.array(sims)
    det = float(np.mean(sims))
    rows = [{"quantity": "hover pairs (w4-1)", "value": len(I)},
            {"quantity": "hover pulses' reported SNR, median, dB", "value": float(np.median(np.r_[snr[I], snr[J]]))},
            {"quantity": "hover pulses' P/N0, median, dB-Hz", "value": float(np.median(np.r_[pn0[I], pn0[J]]))},
            {"quantity": "measured scatter per pulse, dB (w4-1)", "value": HOVER_SIGMA_DB},
            {"quantity": "detector's own scatter per pulse over the same pairs, dB (mean of draws)", "value": det},
            {"quantity": "detector's own scatter, 2.5% of draws, dB", "value": float(np.percentile(sims, 2.5))},
            {"quantity": "detector's own scatter, 97.5% of draws, dB", "value": float(np.percentile(sims, 97.5))},
            {"quantity": "remainder not from the detector, dB (sqrt(1.70^2 - det^2))",
             "value": math.sqrt(max(0.0, HOVER_SIGMA_DB ** 2 - det ** 2))}]
    by_level = []
    for t in ("A", "B"):
        for lv in levels[t]:
            e = errs[t][lv]
            by_level.append({"tag_setting": t, "pn0_dbhz": lv, "pulses": e.size, "level_error_median_db": float(np.median(e)),
                             "level_sd_db": float(np.std(e, ddof=1)), "level_robust_sd_db": robust_sd(e)})
    return pd.DataFrame(rows), pd.DataFrame(by_level), {"det_sigma_db": det, "extra_sigma_db": rows[-1]["value"]}


# --- item 5 -----------------------------------------------------------------------------------------


def bench(data, res):
    B = pd.read_csv(data / "bench_threshold_results.csv")
    B = B[B.generator_dBm.astype(str) != "OFF"].copy()
    B["pn0"] = B.pulse_over_N0_dBHz.astype(float)
    rows = []
    from scipy.stats import binom
    for r in B.itertuples():
        setting = "bench_hf" if r.radio == "HF+" else "bench_mini"
        cv = res["curves"][("uavrt_detection", setting)]
        p = float(curve_fn(cv)(r.pn0))
        lo, hi = binom.ppf(0.025, BENCH_PULSES, p), binom.ppf(0.975, BENCH_PULSES, p)
        rows.append({"test": r.test, "radio": r.radio, "generator_dbm": float(r.generator_dBm), "pn0_dbhz": r.pn0,
                     "detected_bench": int(r.detections), "false_bench": int(r.false_detections),
                     "share_bench_of_50": min(int(r.detections), BENCH_PULSES) / BENCH_PULSES,
                     "share_simulated": p, "expected_of_50": p * BENCH_PULSES, "range95_lo": lo, "range95_hi": hi,
                     "inside_range": int(lo <= min(int(r.detections), BENCH_PULSES) <= hi),
                     "bench_det_snr_median_db": float(r.det_snr_median) if str(r.det_snr_median) not in ("", "nan") else np.nan})
    df = pd.DataFrame(rows).sort_values(["radio", "pn0_dbhz"])
    snr = []
    for setting in ("bench_hf", "bench_mini"):
        rp = res["reported"][("uavrt_detection", setting)]
        for lv in (31.0, 31.5, 32.0, 41.7):
            s = rp[np.isclose(rp.pn0_dbhz, lv)]
            if len(s):
                snr.append({"setting": setting, "pn0_dbhz": lv, "pn0_minus_snr_median_db": float(s.pn0_minus_snr_median_db.iloc[0])})
    return df, pd.DataFrame(snr)


# --- item 6 -----------------------------------------------------------------------------------------


def field(U, res, ctx, ff, fst, extra_sigma):
    import grouping
    P = ctx.P
    groups = ff.detection_groups(ctx)
    idx = np.flatnonzero(np.any(np.stack(list(groups.values())), axis=0))
    gname = np.empty(P.n, dtype=object)
    for name, m in groups.items():
        gname[m] = name
    sub = idx
    ps = fst.PulseSet(P.tag[sub], P.flight_id[sub], ctx.east[sub], ctx.north[sub])
    sim = fst.Simulation(ctx.scenario["cumbria"], ps, P.lat_deg[sub], P.lon_deg[sub], P.amsl_m[sub], SEEDS, NOISE_SEED)
    L = sim.fast(K_DB) + SIGMA_DB * sim.shadow(DC_M)            # loss, dB, (seeds, n)
    heard = P.heard[sub].astype(bool)
    fit_heard = (P.heard & P.fitted)[sub]
    key = np.array([f"{k}|{t}" for k, t in zip(P.kind[sub], P.tag[sub])])
    centre = np.zeros_like(L)
    for k in set(key):
        m = key == k
        ref = m & fit_heard
        centre[:, m] = np.median(L[:, ref], axis=1, keepdims=True)
    resid = -(L - centre)
    rng = np.random.default_rng(NOISE_SEED)
    e = extra_sigma * rng.standard_normal(L.shape)
    C = {t: strong_offset(res["reported"][("uavrt_detection", s)]) for t, s in (("A", "cumbria_tag_a"), ("B", "cumbria_tag_b"))}
    curves = {t: curve_fn(res["curves"][("uavrt_detection", s)]) for t, s in (("A", "cumbria_tag_a"), ("B", "cumbria_tag_b"))}
    tag = P.tag[sub]
    psnr = ctx.psnr[sub]
    base = psnr + np.array([C[t] for t in tag])
    true_pn0 = base[None, :] + resid + e                         # (seeds, n)

    def per_pulse(delta):
        p = np.zeros_like(true_pn0)
        for t in ("A", "B"):
            m = tag == t
            p[:, m] = curves[t](true_pn0[:, m] + delta)
        return p.mean(axis=0)

    # Group model along each flight's pulse sequence (time order), each seed once.
    F = res["grouping"]["uavrt"]["F"]
    step = res["grouping"]["uavrt"]["step_pulses"]
    grp = np.zeros(sub.size)
    t_unix = P.utc_unix_s[sub]
    seq_key = np.array([f"{f}|{t}" for f, t in zip(P.flight_id[sub], tag)])
    grng = np.random.default_rng(BOOT_SEED + 7)
    for k in sorted(set(seq_key)):
        m = np.flatnonzero(seq_key == k)
        m = m[np.argsort(t_unix[m], kind="stable")]
        acc = np.zeros(m.size)
        for s in range(true_pn0.shape[0]):
            acc += grouping.simulate_uavrt(true_pn0[s, m], F, step, grng, reps=1)
        grp[m] = acc / true_pn0.shape[0]
    p0 = per_pulse(0.0)
    # One offset, fitted by maximum likelihood on the per-pulse version, and a block bootstrap of it.
    P_by_delta = np.stack([per_pulse(d) for d in DELTA_GRID])
    y = heard.astype(float)

    def ll(Pd, w=None):
        q = np.clip(Pd, 1e-6, 1 - 1e-6)
        v = y * np.log(q) + (1 - y) * np.log(1 - q)
        return (v if w is None else v * w).sum(axis=-1)

    LL = ll(P_by_delta)
    d_hat = float(DELTA_GRID[int(np.argmax(LL))])
    ci_prof = DELTA_GRID[LL >= LL.max() - 1.92]
    blocks = []
    for k in sorted(set(seq_key)):
        m = np.flatnonzero(seq_key == k)
        m = m[np.argsort(t_unix[m], kind="stable")]
        blocks += [m[i:i + BOOT_BLOCK] for i in range(0, m.size, BOOT_BLOCK)]
    brng = np.random.default_rng(BOOT_SEED)
    boot = []
    for _ in range(BOOT_N):
        w = np.zeros(sub.size)
        for b in brng.integers(0, len(blocks), len(blocks)):
            w[blocks[b]] += 1
        boot.append(float(DELTA_GRID[int(np.argmax(ll(P_by_delta, w)))]))
    boot = np.array(boot)
    p_hat = P_by_delta[int(np.argmax(LL))]
    per_tag = {}
    for t in ("A", "B"):
        m = tag == t
        q = np.clip(P_by_delta[:, m], 1e-6, 1 - 1e-6)
        LLt = (y[m] * np.log(q) + (1 - y[m]) * np.log(1 - q)).sum(axis=1)
        per_tag[t] = (float(DELTA_GRID[int(np.argmax(LLt))]), float(DELTA_GRID[LLt >= LLt.max() - 1.92].min()),
                      float(DELTA_GRID[LLt >= LLt.max() - 1.92].max()))
    # Second comparison: the level from each group's own line of measured against predicted level,
    # fitted on its heard pulses above CAL_MIN_PSNR_DB, with that line's residuals resampled.
    meas_rel = (P.measured_dbm_per_hz[sub] - np.array([ctx.noise_med[(f, t)] for f, t in zip(P.flight_id[sub], tag)]))
    cal = np.zeros_like(true_pn0)
    lines = []
    crng = np.random.default_rng(NOISE_SEED + 1)
    gsub_ = gname[sub]
    for g in sorted(set(gsub_)):
        m = gsub_ == g
        k = m & heard & (psnr >= CAL_MIN_PSNR_DB)
        b1, b0 = np.polyfit(psnr[k], meas_rel[k], 1)
        r = meas_rel[k] - (b0 + b1 * psnr[k])
        t0 = tag[m][0]
        cal[:, m] = (b0 + b1 * psnr[m])[None, :] + r[crng.integers(0, r.size, (cal.shape[0], int(m.sum())))] + C[t0]
        lines.append({"group": g, "slope": b1, "intercept_db": b0, "pulses_fitted": int(k.sum()), "residual_sd_db": float(np.std(r, ddof=2))})
    p_cal = np.zeros(sub.size)
    for t in ("A", "B"):
        m = tag == t
        p_cal[m] = curves[t](cal[:, m]).mean(axis=0)
    # Table: by group and pooled, in bins of predicted SNR.
    rows = []
    gsub = gname[sub]
    for g in sorted(set(gsub)) + ["pooled"]:
        m = np.ones(sub.size, bool) if g == "pooled" else gsub == g
        b = np.floor(psnr[m] / BIN_DB) * BIN_DB
        for lo in sorted(set(b)):
            mm = np.flatnonzero(m)[b == lo]
            rows.append({"group": g, "psnr_lo_db": lo, "psnr_hi_db": lo + BIN_DB, "expected": mm.size,
                         "heard": int(heard[mm].sum()), "share_heard": heard[mm].mean(),
                         "per_pulse_model": p0[mm].mean(), "group_model": grp[mm].mean(),
                         "per_pulse_model_offset_fit": p_hat[mm].mean(), "calibrated_model": p_cal[mm].mean()})
    tab = pd.DataFrame(rows)
    totals = []
    for g in sorted(set(gsub)) + ["pooled"]:
        m = np.ones(sub.size, bool) if g == "pooled" else gsub == g
        totals.append({"group": g, "pulses": int(m.sum()), "heard": int(heard[m].sum()), "share_heard": heard[m].mean(),
                       "per_pulse_model": p0[m].mean(), "group_model": grp[m].mean(),
                       "per_pulse_model_offset_fit": p_hat[m].mean(), "calibrated_model": p_cal[m].mean(),
                       "missed": int((~heard[m]).sum()), "missed_per_pulse_model": float((1 - p0[m]).sum()),
                       "missed_calibrated_model": float((1 - p_cal[m]).sum()),
                       "missed_group_model": float((1 - grp[m]).sum())})
    noise = pd.DataFrame([{"flight_id": f, "tag": t, "median_noise_dbm_per_hz": v} for (f, t), v in sorted(ctx.noise_med.items())
                          if f.startswith("cumbria-2025-11-21")])
    fit = {"offset_db": d_hat, "profile_ci95_lo": float(ci_prof.min()), "profile_ci95_hi": float(ci_prof.max()),
           "boot_ci95_lo": float(np.percentile(boot, 2.5)), "boot_ci95_hi": float(np.percentile(boot, 97.5)),
           "C_tag_a_db": C["A"], "C_tag_b_db": C["B"], "extra_sigma_db": extra_sigma,
           "loglik_at_0": float(LL[DELTA_GRID == 0.0][0]), "loglik_at_fit": float(LL.max()), "pulses": int(sub.size),
           **{f"offset_tag_{t.lower()}_db": v[0] for t, v in per_tag.items()},
           **{f"offset_tag_{t.lower()}_ci95_lo": v[1] for t, v in per_tag.items()},
           **{f"offset_tag_{t.lower()}_ci95_hi": v[2] for t, v in per_tag.items()}}
    return tab, pd.DataFrame(totals), noise, fit, pd.DataFrame(lines)


def build(out, U, R, res):
    d = out / "uavrt_detection" / "comparison"
    d.mkdir(parents=True, exist_ok=True)
    data = out / "data" if (out / "data").exists() else HERE / "data"
    sys.path.insert(0, str(FADING))
    import fit_fading as ff
    import fading_stats as fst
    ctx = ff.Context(ff.PREDICTIONS)
    hv, hv_levels, hvd = hover(U, res, ctx, ff)
    write_csv(hv, d / "hover_scatter.csv")
    write_csv(hv_levels, d / "level_error_by_level.csv")
    bt, bsnr = bench(data, res)
    write_csv(bt, d / "bench.csv")
    bsc = bench_scatter(data, res)
    write_csv(bsc, d / "bench_scatter.csv")
    write_csv(bsnr, d / "bench_snr_offset.csv")
    tab, totals, noise, fit, lines = field(U, res, ctx, ff, fst, hvd["extra_sigma_db"])
    write_csv(lines, d / "field_calibration_lines.csv")
    write_csv(tab, d / "field_by_predicted_snr.csv")
    write_csv(totals, d / "field_totals.csv")
    write_csv(noise, d / "field_noise.csv", 3)
    write_csv(pd.DataFrame([fit]), d / "field_offset_fit.csv")
    return {"hover": hv, "hover_levels": hv_levels, "hover_d": hvd, "bench": bt, "bench_scatter": bsc, "bench_snr": bsnr, "field": tab,
            "field_totals": totals, "field_noise": noise, "field_fit": fit, "field_lines": lines}


# --- the field channel's noise across the band (read by curves.py --parse) ---------------------------

FIELD_LOGS = (Path.home() / "Library" / "CloudStorage" / "OneDrive-NorthernArizonaUniversity" / "FLIGHT_TESTING_DATA"
              / "2025-11-21-Cumbria-Day5-Fri" / "DRONE_LOGS")


def channel_noise_profile(path_out):
    """Median noise spectrum across each tag's channel, from the detectors' own IQ recordings of the
    2025-11-21 flights (data_record.<id>.1.bin, the channelizer's output as the detector read it, 3,750
    samples/s): 256-point Hann-windowed spectra, median over time (which leaves out the tags' sparse
    pulses), in dB relative to the median over |f| < 1500 Hz."""
    import glob
    rows = []
    for f in sorted(glob.glob(str(FIELD_LOGS / "Logs-Detectors-*" / "data_record.4[02].1.bin"))):
        x = np.fromfile(f, dtype=np.complex64)
        nf = 256
        m = len(x) // nf
        S = np.fft.fftshift(np.abs(np.fft.fft(x[:m * nf].reshape(m, nf) * np.hanning(nf), axis=1)) ** 2, axes=1)
        med = np.median(S, axis=0)
        fr = np.fft.fftshift(np.fft.fftfreq(nf, 1 / 3750.0))
        ref = np.median(med[np.abs(fr) < 1500])
        for fi, v in zip(fr, 10 * np.log10(med / ref)):
            rows.append({"session": Path(f).parent.name, "detector_id": int(Path(f).name.split(".")[1]),
                         "freq_offset_hz": fi, "noise_rel_db": v})
    write_csv(pd.DataFrame(rows), path_out, 3)


BENCH_DATA = (Path.home() / "Library" / "CloudStorage" / "OneDrive-NorthernArizonaUniversity" / "FLIGHT_TESTING_DATA"
              / "2026-11-27-Bench_Leakage_and_Levels" / "03_DETECTION_THRESHOLD")
BENCH_GEN_HZ = 160172480   # threshold_analysis.py, GEN_HZ
BENCH_WINDOW_S = 85        # threshold_analysis.py: pulses within 85 s of the session start
BENCH_TOL_HZ = 100         # threshold_analysis.py, TOL


def bench_pulses(path_out):
    """The bench's confirmed pulses at the generator's frequency, per session, from the ground station's
    pulse logs (HERELINK_LOGS/Logs/Pulse-*.csv, record type 7: snr in column 6, noise_psd in column 11),
    matched to sessions as threshold_analysis.py does (start time from the session folder's name, 85 s)."""
    import datetime as dt
    import glob
    B = pd.read_csv(Path(path_out).parent / "bench_threshold_results.csv")
    rows = []
    recs = []
    for f in sorted(glob.glob(str(BENCH_DATA / "HERELINK_LOGS" / "Logs" / "Pulse-*.csv"))):
        for line in open(f):
            if line.startswith("#") or not line.strip():
                continue
            r = line.split(",")
            if r[0].strip() == "7":
                recs.append((float(r[3]), int(r[2]), float(r[5]), float(r[10]), int(r[12])))
    recs = np.array(recs)
    for s in B.itertuples():
        t0 = dt.datetime.strptime(s.session, "%Y-%m-%d_%H-%M-%S").replace(tzinfo=dt.timezone.utc).timestamp()
        m = (recs[:, 0] >= t0) & (recs[:, 0] < t0 + BENCH_WINDOW_S) & (np.abs(recs[:, 1] - BENCH_GEN_HZ) <= BENCH_TOL_HZ)
        for t, fq, snr, nz, con in recs[m]:
            rows.append({"session": s.session, "test": s.test, "radio": s.radio, "t_s": t - t0, "snr_db": snr,
                         "noise_psd": nz, "confirmed": int(con)})
    df = pd.DataFrame(rows)
    df.to_csv(path_out, index=False, float_format="%.6g")


def bench_scatter(data, res):
    """Scatter of the reported level (SNR + 10 log10 noise PSD) on the bench, where the generator's power
    was constant, against the simulated detector at the same P/N0 (nearest simulated level)."""
    B = pd.read_csv(data / "bench_threshold_results.csv")
    p = pd.read_csv(data / "bench_pulses.csv")
    rows = []
    for s in B.itertuples():
        g = p[p.session == s.session]
        if len(g) < 20:
            continue
        lev = g.snr_db + 10 * np.log10(g.noise_psd)
        setting = "bench_hf" if s.radio == "HF+" else "bench_mini"
        rp = res["reported"][("uavrt_detection", setting)]
        k = int(np.argmin(np.abs(rp.pn0_dbhz.to_numpy(float) - float(s.pulse_over_N0_dBHz))))
        rows.append({"test": s.test, "radio": s.radio, "pn0_dbhz": float(s.pulse_over_N0_dBHz), "pulses": len(g),
                     "bench_level_sd_db": float(np.std(lev, ddof=1)), "bench_level_robust_sd_db": robust_sd(lev),
                     "bench_snr_median_db": float(np.median(g.snr_db)),
                     "sim_pn0_dbhz": float(rp.pn0_dbhz.iloc[k]), "sim_level_sd_db": float(rp.level_sd_db.iloc[k]),
                     "sim_level_robust_sd_db": float(rp.level_robust_sd_db.iloc[k]),
                     "sim_snr_median_db": float(rp.snr_median_db.iloc[k])})
    return pd.DataFrame(rows)
