#!/usr/bin/env python3
"""Detection curves of uavrt_detection and pulse_detector.py, measured on simulated receiver samples
(task w4-2). Run from the repository root:

    python validation/detection/curves.py --parse          # read the saved detector runs into data/
    python validation/detection/curves.py                  # tables and figures from data/
    python validation/detection/curves.py --check          # re-create everything in a temporary
                                                           # folder and compare byte for byte
    python validation/detection/curves.py --check --parse  # the same, reading the runs again

The runs themselves (run_detector.py, plans/) are not repeated here: their folders stay outside the
repository, in $UAVRT_DETECTION_RUNS (default ~/uavrt_sim_data/detection_runs, with vm/ and mac/).
--parse reads them into data/ (committed); everything after that reads only data/.

Definitions.
- P/N0, dB-Hz: the pulse's power while on (IQ units squared) over the white-noise density (IQ units
  squared per hertz) of the samples fed to the detector. feed.py sets both.
- reported (uavrt_detection): the pulse was printed with confirmation status 1 and was not held back as
  a repeat; that is what the detector sends on as a confirmed pulse (uavrt_detection.m lines 470-560)
  and what the Cumbria pulse logs hold. "found" or "detected": printed at all, confirmed or not.
- reported (pulse_detector.py): its fold (cycle) was reported as a detection at the tag's frequency
  (within MATCH_HZ). "confirmed": that report had detection status 1 (score at least the confidence
  ratio times the threshold and no dominant fold), the controller's confirmed_status.
- reported level: reported SNR plus 10 log10(reported noise PSD), dB re 1 IQ unit^2/Hz, the quantity
  w4-1 calls "measured" (fading_data.py: snr_db + noise_dbm_per_hz) before the receiver calibration.
  Its error is that minus (P/N0 + N0), i.e. minus the true pulse power in dB re 1 IQ unit^2.
- start-up: the first START_PULSES pulses of each constant-level uavrt_detection run are left out of
  its curve (the first group found is never confirmed, as nothing came before it); for
  pulse_detector.py only folds lying wholly inside the pulse train are counted.
"""

from __future__ import annotations

import argparse
import filecmp
import json
import math
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))
import parse_logs as pl  # noqa: E402

RUNS = Path(os.environ.get("UAVRT_DETECTION_RUNS", Path.home() / "uavrt_sim_data" / "detection_runs"))
DATA = HERE / "data"
START_PULSES = 10
BLOCK_PULSES = 30      # bootstrap block: 10 uavrt_detection groups of three
N_BOOT = 2000
BOOT_SEED = 20261217
Z95 = 1.959963984540054

# Groups of runs: (detector folder, setting folder, run-id prefix).
GROUPS = {
    ("uavrt_detection", "cumbria_tag_a"): "ca-",
    ("uavrt_detection", "cumbria_tag_b"): "cb-",
    ("uavrt_detection", "cumbria_15ms_pulse"): "cw-",
    ("uavrt_detection", "bench_hf"): "bh-",
    ("uavrt_detection", "bench_mini"): "bm-",
    ("pulse_detector", "cumbria_tag"): "pc-",
}
NOISE_RUNS = {"uavrt_detection": "cn-", "pulse_detector": "pn-"}
MIXED_RUNS = {"uavrt_detection": "cm-", "pulse_detector": "pm-"}


# --- parsing ---------------------------------------------------------------------------------------


def run_dirs():
    for host in ("vm", "mac"):
        d = RUNS / host
        if not d.is_dir():
            continue
        for r in sorted(d.iterdir()):
            if (r / "run.json").exists() and not r.name.endswith("-warm"):
                yield r


def fmt_frame(df: pd.DataFrame, digits: dict) -> pd.DataFrame:
    out = df.copy()
    for c, n in digits.items():
        if c in out:
            out[c] = out[c].map(lambda v, n=n: "" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:.{n}f}")
    return out


def parse_all(data: Path) -> None:
    data.mkdir(parents=True, exist_ok=True)
    runs, upulses, usegs, ufalse, pcycles, ppulses = [], [], [], [], [], []
    for d in run_dirs():
        meta = json.loads((d / "run.json").read_text())
        if not meta.get("finished"):
            print(f"skipping unfinished run {d.name}", file=sys.stderr)
            continue
        tmeta, truth = pl.read_truth(d)
        s = meta["settings"]
        n0_db = float(tmeta["noise_db"])
        row = {"run_id": d.name, "detector": s["detector"], "settings": meta["settings_name"],
               "offset_hz": float(tmeta["offset_hz"]), "tp_fed_s": float(tmeta["tp"]), "tip_s": float(tmeta["tip"]),
               "levels": tmeta["levels"], "n_pulses": int(tmeta["n_pulses"]), "seed": int(tmeta["seed"]),
               "noise_db": n0_db, "fs": float(tmeta["fs"]), "stream_s": float(tmeta["total_s"]), "commit": meta.get("commit"),
               "wall_s": meta.get("wall_s"), "host": meta.get("host")}
        tag_hz = s["center_mhz"] * 1e6 + float(tmeta["offset_hz"])
        if s["detector"] == "uavrt_detection":
            segs, reps, h = pl.parse_uavrt(d, locate_segments=d.name.startswith(MIXED_RUNS["uavrt_detection"]))
            row.update(h)
            row["exe_sha256"] = meta.get("exe_sha256")
            cache = meta.get("threshold_cache_files_after") or {}
            row["threshold_cache"] = ";".join(f"{k}={'/'.join(v)}" for k, v in sorted(cache.items()))
            reps["match"] = pl.match(truth, reps.t0_s.to_numpy(), reps.freq_hz.to_numpy(), tag_hz)
            row["segments_located"] = int((segs.get("start_sample", pd.Series([], dtype=int)) >= 0).sum()) if "start_sample" in segs else None
            n = len(truth)
            rep = np.zeros(n, bool)
            det = np.zeros(n, bool)
            nprint = np.zeros(n, int)
            snr = np.full(n, np.nan)
            noise = np.full(n, np.nan)
            seg = np.full(n, -1)
            mode = np.array([""] * n, dtype=object)
            # One print per pulse is kept for the reported values: the confirmed, non-repeat one if any,
            # else the first.
            order = reps.assign(pri=(~((reps.con == 1) & ~reps.repeat)).astype(int)).sort_values(["pri", "seg"], kind="stable")
            for r in order.itertuples():
                if r.match < 0:
                    continue
                nprint[r.match] += 1
                det[r.match] = True
                if r.con == 1 and not r.repeat:
                    rep[r.match] = True
                if seg[r.match] < 0:
                    seg[r.match], mode[r.match] = r.seg, r.mode
                    snr[r.match], noise[r.match] = r.snr_db, 10 * math.log10(r.noise_psd) if r.noise_psd > 0 else np.nan
            start_sample = np.round((truth.start_s.to_numpy() - float(tmeta["epoch_ns"]) / 1e9) * float(tmeta["fs"])).astype(int)
            upulses.append(pd.DataFrame({"run_id": d.name, "index": truth["index"], "start_sample": start_sample,
                                         "pn0_dbhz": truth.pn0_dbhz,
                                         "reported": rep.astype(int), "found": det.astype(int), "prints": nprint,
                                         "snr_db": snr, "noise_db": noise, "seg": seg, "mode": mode}))
            f = reps[(reps.match < 0)]
            if len(f):
                ufalse.append(pd.DataFrame({"run_id": d.name, "t_s": f.t0_s - float(tmeta["epoch_ns"]) / 1e9,
                                            "freq_offset_hz": f.freq_hz - s["center_mhz"] * 1e6, "snr_db": f.snr_db,
                                            "con": f.con, "repeat": f.repeat.astype(int)}))
            sg = segs[["seg", "mode", "n_samples", "found"]].copy()
            sg["confirmed"] = sg.seg.map(reps[(reps.con == 1)].groupby("seg").size()).fillna(0).astype(int).gt(0).astype(int)
            sg["start_sample"] = segs["start_sample"] if "start_sample" in segs else -1
            sg.insert(0, "run_id", d.name)
            sg["found"] = sg.found.astype(int)
            usegs.append(sg)
        else:
            cyc, startup, h = pl.parse_pydet(d)
            row.update({k: v for k, v in h.items()})
            row["samples_needed"] = startup["samples_needed"]
            fs = float(tmeta["fs"])
            epoch = float(tmeta["epoch_ns"]) / 1e9
            st = truth.start_s.to_numpy()
            lv = truth.pn0_dbhz.to_numpy()
            seg_s = startup["samples_needed"] / fs
            first = st[0] if len(st) else math.inf
            last = st[-1] if len(st) else -math.inf
            rows = []
            for c in cyc.itertuples():
                t0 = c.timestamp_ns / 1e9
                inside = (st >= t0) & (st < t0 + seg_s)
                idx = np.flatnonzero(inside)
                lin = 10 ** (lv[idx] / 10) if idx.size else np.array([])
                detected = bool(getattr(c, "detected", False))
                fq = getattr(c, "freq_hz", np.nan)
                correct = detected and abs(fq - float(tmeta["offset_hz"])) <= pl.MATCH_HZ
                folds = getattr(c, "fold_snrs", None)
                rows.append({"run_id": d.name, "cycle": c.cycle, "t_s": t0 - epoch, "n_pulses": int(np.isfinite(lv[idx]).sum()),
                             "whole": int(t0 >= first - 1e-9 and t0 + seg_s <= last + 1.505),
                             "first_index": int(idx[0]) if idx.size else -1,
                             "pn0_mean_lin_dbhz": 10 * math.log10(np.nanmean(lin)) if idx.size and np.isfinite(lin).any() else np.nan,
                             "detected": int(detected), "correct": int(correct),
                             "confirmed": int(correct and getattr(c, "status", 0) == 1),
                             "high": int(detected and getattr(c, "status", 0) == 1),
                             "freq_offset_hz": fq, "snr_db": getattr(c, "snr_db", np.nan),
                             "score_ratio": getattr(c, "score_ratio", np.nan),
                             "best_score_ratio": getattr(c, "best_score_ratio", np.nan),
                             "noise_db": 10 * math.log10(c.noise_psd) if c.noise_psd and c.noise_psd > 0 else np.nan,
                             "max_fold_fraction": getattr(c, "max_fold_fraction", np.nan),
                             "fold_snrs": "|".join(f"{v:.2f}" for v in folds) if isinstance(folds, list) else ""})
                if d.name.startswith(MIXED_RUNS["pulse_detector"]):
                    for k, i in enumerate(idx):
                        ppulses.append({"run_id": d.name, "index": int(i), "pn0_dbhz": lv[i], "cycle": c.cycle, "fold": k})
            pcycles.append(pd.DataFrame(rows))
        runs.append(row)
    R = pd.DataFrame(runs)
    R.to_csv(data / "runs.csv", index=False)
    import bench_field
    shutil.copyfile(bench_field.BENCH_SRC, data / "bench_threshold_results.csv")
    bench_field.channel_noise_profile(data / "field_channel_noise.csv")
    bench_field.bench_pulses(data / "bench_pulses.csv")
    def cat(frames):
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    U = cat(upulses)
    fmt_frame(U, {"pn0_dbhz": 4, "snr_db": 4, "noise_db": 4}).to_csv(data / "uavrt_pulses.csv.gz", index=False)
    S = cat(usegs)
    S.to_csv(data / "uavrt_segments.csv.gz", index=False)
    F = pd.concat(ufalse, ignore_index=True) if ufalse else pd.DataFrame(columns=["run_id", "t_s", "freq_offset_hz", "snr_db", "con", "repeat"])
    fmt_frame(F, {"t_s": 3, "freq_offset_hz": 0, "snr_db": 4}).to_csv(data / "uavrt_unmatched.csv", index=False)
    C = cat(pcycles)
    fmt_frame(C, {"t_s": 3, "pn0_mean_lin_dbhz": 4, "freq_offset_hz": 1, "snr_db": 4, "score_ratio": 4,
                  "best_score_ratio": 4, "noise_db": 4, "max_fold_fraction": 4}).to_csv(data / "pydet_cycles.csv.gz", index=False)
    PP = pd.DataFrame(ppulses)
    fmt_frame(PP, {"pn0_dbhz": 4}).to_csv(data / "pydet_mixed_pulses.csv.gz", index=False)
    print(f"parsed {len(R)} runs: {len(U)} uavrt_detection pulses, {len(C)} pulse_detector cycles")


# --- statistics ------------------------------------------------------------------------------------


def wilson(k, n, z=Z95):
    """Wilson score interval (E. B. Wilson, JASA 22 (1927) 209)."""
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))


def block_ci(y_by_run, rng, n_boot=N_BOOT, block=BLOCK_PULSES):
    """95% interval of a share from a moving-block bootstrap (H. R. Kunsch, Annals of Statistics 17
    (1989) 1217) over each run's pulses in order, blocks of BLOCK_PULSES, so the correlation between
    neighbouring pulses (groups of three, lock from one group to the next) is kept. Falls back to the
    Wilson interval when every pulse has the same outcome (the bootstrap then has no spread)."""
    y = np.concatenate(y_by_run)
    k, n = int(y.sum()), y.size
    if k in (0, n):
        return wilson(k, n)
    starts, lens = [], []
    for r in y_by_run:
        nb = max(1, len(r) - block + 1)
        starts.append(nb)
        lens.append(len(r))
    stats = np.empty(n_boot)
    for b in range(n_boot):
        tot, cnt = 0.0, 0
        for r, nb, L in zip(y_by_run, starts, lens):
            m = int(math.ceil(L / block))
            s = rng.integers(0, nb, m)
            v = np.concatenate([r[i:i + block] for i in s])[:L]
            tot += v.sum()
            cnt += v.size
        stats[b] = tot / cnt
    lo, hi = np.percentile(stats, [2.5, 97.5])
    w = wilson(k, n)
    # Never narrower than the binomial interval.
    return (min(lo, w[0]), max(hi, w[1]))


def robust_sd(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return 1.4826 * float(np.median(np.abs(x - np.median(x)))) if x.size else np.nan


def garwood(k, t_h):
    """Exact Poisson 95% interval for a rate (F. Garwood, Biometrika 28 (1936) 437), per hour."""
    from scipy.stats import chi2
    lo = 0.0 if k == 0 else chi2.ppf(0.025, 2 * k) / 2
    hi = chi2.ppf(0.975, 2 * k + 2) / 2
    return lo / t_h, hi / t_h


# --- tables ----------------------------------------------------------------------------------------


def level_of(run_id):
    m = re.search(r"-(\d+\.\d)$", run_id)
    return float(m.group(1)) if m else np.nan


def uavrt_curve(U, R, prefix, rng):
    sel = U[U.run_id.str.startswith(prefix)]
    sel = sel[sel["index"] >= START_PULSES]
    out = []
    for lv, g in sel.groupby("pn0_dbhz"):
        by_run = [r.sort_values("index")["reported"].to_numpy() for _, r in g.groupby("run_id")]
        found = g.found.to_numpy()
        k, n = int(g.reported.sum()), len(g)
        lo, hi = block_ci(by_run, rng)
        out.append({"pn0_dbhz": lv, "pulses": n, "reported": k, "share_reported": k / n, "ci95_lo": lo, "ci95_hi": hi,
                    "share_found": found.mean(), "runs": g.run_id.nunique()})
    return pd.DataFrame(out)


def uavrt_reported(U, prefix, n0_db):
    sel = U[U.run_id.str.startswith(prefix) & (U.reported == 1) & (U["index"] >= START_PULSES)]
    out = []
    for lv, g in sel.groupby("pn0_dbhz"):
        snr = g.snr_db.to_numpy(float)
        nz = g.noise_db.to_numpy(float)
        off = lv - snr
        lev = snr + nz - (lv + n0_db)
        out.append({"pn0_dbhz": lv, "reported": len(g),
                    "snr_median_db": np.median(snr), "pn0_minus_snr_median_db": np.median(off),
                    "pn0_minus_snr_mean_db": np.mean(off), "snr_sd_db": np.std(snr, ddof=1) if len(g) > 1 else np.nan,
                    "snr_robust_sd_db": robust_sd(snr),
                    "noise_error_median_db": np.median(nz - n0_db), "noise_sd_db": np.std(nz, ddof=1) if len(g) > 1 else np.nan,
                    "level_error_median_db": np.median(lev), "level_sd_db": np.std(lev, ddof=1) if len(g) > 1 else np.nan,
                    "level_robust_sd_db": robust_sd(lev)})
    return pd.DataFrame(out)


def pydet_curve(C, prefix):
    sel = C[C.run_id.str.startswith(prefix) & (C.whole == 1)]
    out = []
    for rid, g in sel.groupby("run_id"):
        lv = level_of(rid)
        n = len(g)
        k = int(g.correct.sum())
        kc = int(g.confirmed.sum())
        lo, hi = wilson(k, n)
        clo, chi = wilson(kc, n)
        out.append({"pn0_dbhz": lv, "folds": n, "pulses": int(g.n_pulses.sum()), "reported": k, "share_reported": k / n,
                    "ci95_lo": lo, "ci95_hi": hi, "confirmed": kc, "share_confirmed": kc / n, "conf_ci95_lo": clo,
                    "conf_ci95_hi": chi, "wrong_frequency": int((g.detected - g.correct).sum())})
    return pd.DataFrame(out).sort_values("pn0_dbhz")


def pydet_reported(C, prefix, n0_db):
    sel = C[C.run_id.str.startswith(prefix) & (C.whole == 1) & (C.correct == 1)]
    out = []
    for rid, g in sel.groupby("run_id"):
        lv = level_of(rid)
        snr = g.snr_db.to_numpy(float)
        nz = g.noise_db.to_numpy(float)
        folds = np.concatenate([np.array(s.split("|"), float) for s in g.fold_snrs if s])
        lev = snr + nz - (lv + n0_db)
        out.append({"pn0_dbhz": lv, "folds": len(g), "snr_median_db": np.median(snr),
                    "pn0_minus_snr_median_db": np.median(lv - snr), "snr_sd_db": np.std(snr, ddof=1) if len(g) > 1 else np.nan,
                    "noise_error_median_db": np.median(nz - n0_db), "level_error_median_db": np.median(lev),
                    "level_sd_db": np.std(lev, ddof=1) if len(g) > 1 else np.nan,
                    "fold_snr_median_db": np.median(folds), "pn0_minus_fold_snr_median_db": np.median(lv - folds),
                    "fold_snr_sd_db": np.std(folds, ddof=1), "fold_snr_robust_sd_db": robust_sd(folds)})
    return pd.DataFrame(out).sort_values("pn0_dbhz")


def false_reports(R, U, F, C):
    """False reports per hour on noise alone."""
    rows = []
    nr = R[R.run_id.str.startswith(NOISE_RUNS["uavrt_detection"])]
    hours = nr.stream_s.sum() / 3600
    f = F[F.run_id.isin(nr.run_id)]
    for what, m in (("confirmed, sent", (f.con == 1) & (f.repeat == 0)), ("found (printed, any status)", f.repeat == 0)):
        k = int(m.sum())
        lo, hi = garwood(k, hours)
        rows.append({"detector": "uavrt_detection", "setting": "cumbria", "what": what, "hours": hours, "reports": k,
                     "per_hour": k / hours, "ci95_lo": lo, "ci95_hi": hi})
    nc = C[C.run_id.str.startswith(NOISE_RUNS["pulse_detector"])]
    hours = R[R.run_id.str.startswith(NOISE_RUNS["pulse_detector"])].stream_s.sum() / 3600
    for what, m in (("reported (any status)", nc.detected == 1), ("confirmed (status 1)", nc.high == 1)):
        k = int(m.sum())
        lo, hi = garwood(k, hours)
        rows.append({"detector": "pulse_detector", "setting": "cumbria_tag", "what": what, "hours": hours, "reports": k,
                     "per_hour": k / hours, "ci95_lo": lo, "ci95_hi": hi, "folds": len(nc), "per_fold": k / max(len(nc), 1)})
    return pd.DataFrame(rows)


def interp_level(curve, share, col="share_reported"):
    """P/N0 where the curve (made nondecreasing) first reaches share, by linear interpolation."""
    x = curve.pn0_dbhz.to_numpy(float)
    y = np.maximum.accumulate(curve[col].to_numpy(float))
    i = np.flatnonzero(y >= share)
    if not i.size:
        return np.nan
    i = i[0]
    if i == 0:
        return x[0]
    return x[i - 1] + (share - y[i - 1]) * (x[i] - x[i - 1]) / (y[i] - y[i - 1])


def write_csv(df, path, digits=4):
    df = df.copy()
    for c in df.columns:
        if df[c].dtype.kind == "f":
            df[c] = df[c].map(lambda v: "" if not np.isfinite(v) else f"{v:.{digits}f}")
    df.to_csv(path, index=False)


def build(out: Path, data: Path) -> dict:
    import grouping
    import bench_field
    rng = np.random.default_rng(BOOT_SEED)
    R = pd.read_csv(data / "runs.csv")
    U = pd.read_csv(data / "uavrt_pulses.csv.gz")
    S = pd.read_csv(data / "uavrt_segments.csv.gz")
    F = pd.read_csv(data / "uavrt_unmatched.csv")
    C = pd.read_csv(data / "pydet_cycles.csv.gz", keep_default_na=True)
    C["fold_snrs"] = C.fold_snrs.fillna("")
    PP = pd.read_csv(data / "pydet_mixed_pulses.csv.gz")
    n0 = float(R.noise_db.iloc[0])
    res = {"curves": {}, "reported": {}}
    summary = []
    plans = yaml.safe_load((HERE / "plans" / "vm.yaml").read_text())["settings"]
    plans.update(yaml.safe_load((HERE / "plans" / "mac.yaml").read_text())["settings"])
    for (det, setting), prefix in GROUPS.items():
        d = out / det / setting
        d.mkdir(parents=True, exist_ok=True)
        if det == "uavrt_detection":
            cv = uavrt_curve(U, R, prefix, rng)
            rp = uavrt_reported(U, prefix, n0)
        else:
            cv = pydet_curve(C, prefix)
            rp = pydet_reported(C, prefix, n0)
        write_csv(cv, d / "curve.csv")
        write_csv(rp, d / "reported.csv")
        rr = R[R.run_id.str.startswith(prefix)]
        settings_yaml(d / "settings.yaml", det, setting, rr, plans)
        res["curves"][(det, setting)] = cv
        res["reported"][(det, setting)] = rp
        col = "share_reported"
        summary.append({"detector": det, "setting": setting,
                        **{f"pn0_at_{int(p * 100)}pct_dbhz": interp_level(cv, p, col) for p in (0.1, 0.5, 0.9, 0.98)},
                        "pulses": int(cv.pulses.sum())})
    S_ = pd.DataFrame(summary)
    S_["rise_10_90_db"] = S_.pn0_at_90pct_dbhz - S_.pn0_at_10pct_dbhz
    write_csv(S_, out / "summary_levels.csv", 2)
    fa = false_reports(R, U, F, C)
    write_csv(fa, out / "false_reports.csv")
    res["false"] = fa
    res["summary"] = S_
    health = R[[c for c in ("run_id", "detector", "stream_s", "segments", "stale_after_start", "missing_samples",
                            "skipped_segments", "lag_resets", "gaps", "ring_dropped", "unanalysed", "n_perm_min",
                            "segments_located") if c in R]]
    write_csv(health, out / "run_health.csv", 1)
    res["health"] = health
    res["grouping"] = grouping.build(out, U, S, C, PP, R, res)
    res["bench_field"] = bench_field.build(out, U, R, res)
    import detection_figures
    detection_figures.draw(out, res, U, C)
    return res


def levels_text(levels):
    """The P/N0 levels fed, as one line: constant levels as their range and count, others as written."""
    const = sorted(float(v.split(":")[1]) for v in set(levels) if v.startswith("const:"))
    other = sorted(v for v in set(levels) if not v.startswith("const:"))
    parts = [f"constant, {len(const)} levels from {const[0]:g} to {const[-1]:g} dB-Hz"] if const else []
    return "; ".join(parts + other)


def settings_yaml(path, det, setting, rr, plans):
    names = sorted(set(rr.settings))
    s = {k: v for k, v in plans[names[0]].items() if k not in ("port_base",)}
    doc = {"detector": det, "setting": setting, "settings_name": names[0], "detector_settings": s,
           "commit": sorted(set(rr.commit.dropna()))}
    if det == "uavrt_detection":
        doc["executable_sha256"] = sorted(set(rr.exe_sha256.dropna()))
        doc["threshold_cache"] = sorted(set(rr.threshold_cache.dropna()))
        doc["build"] = ("uavrt_detection at commit 766a385 (dynamic-and-active-systems-lab/uavrt_detection; "
                        "8225e15 removed ROS2 from the Cumbria build's source, 5766874 of 2025-03-18, and 766a385 "
                        "regenerated the C++), built with `make` (matlab-coder-utils/Makefile, submodule "
                        "1fd4b1c) in Michael's Parallels VM, Ubuntu 24.04 on aarch64, executable dated 2026-08-31")
        doc["input"] = ("UDP datagrams of 1 time stamp + 1,023 complex float32 samples at Fs, as airspy_channelize "
                        "(Mini) or airspyhf_decimator (HF+) send them; fed by feed.py")
    else:
        doc["python"] = "3.12 (the worktree's .venv: numpy, scipy as pinned by pip at the time; see run.json)"
        doc["input"] = "UDP datagrams as airspyhf_decimator sends them (3,840 samples/s, HF+ chain); fed by feed.py"
    doc["fed"] = {"offset_hz": sorted(set(rr.offset_hz)), "pulse_width_s": sorted(set(rr.tp_fed_s)),
                  "interval_s": sorted(set(rr.tip_s)), "noise_db_re_iq2_per_hz": sorted(set(rr.noise_db)),
                  "levels_dbhz": levels_text(rr.levels), "runs": len(rr), "stream_hours": round(float(rr.stream_s.sum()) / 3600, 2)}
    doc["receiver_path"] = ("none simulated: white Gaussian noise and the tag's tone at the detector's input, "
                            "with no channel filter, gain, clipping or rate error")
    path.write_text(yaml.safe_dump(doc, sort_keys=False, width=110))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parse", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if not a.check:
        if a.parse:
            parse_all(DATA)
        build(HERE, DATA)
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        data = tmp / "data"
        if a.parse:
            parse_all(data)
        else:
            shutil.copytree(DATA, data)
        build(tmp, data)
        bad = []
        for p in sorted(tmp.rglob("*")):
            if p.is_dir() or p.suffix == ".png":
                continue
            rel = p.relative_to(tmp)
            ref = HERE / rel
            if not ref.exists():
                bad.append(f"{rel}: not in the repository")
            elif rel.suffix == ".gz":
                import gzip
                if gzip.open(p).read() != gzip.open(ref).read():
                    bad.append(f"{rel}: differs")
            elif not filecmp.cmp(p, ref, shallow=False):
                bad.append(f"{rel}: differs")
        print("\n".join(bad) if bad else "check: every table re-created byte for byte")
        return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
