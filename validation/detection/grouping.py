"""How one pulse's chance of being reported depends on its neighbours (task w4-2, item 3), and a group
model of each detector for the fast simulator, checked against the mixed-level runs.

uavrt_detection works on segments of the stream, each long enough for K = 3 pulses plus the timing
uncertainty (uavrt_detection.m, updatebufferreadvariables: K (N + M) + J + 1 STFT windows), advancing
by the segment length minus an overlap. In each segment it sums the power of K pulses at the candidate
spacing (incoherent summation, waveform.m findpulse) and compares the sum with a threshold. A group
found in a segment is confirmed only if the segment before also found the tag at a consistent time and
frequency (confirmpulses.m); every pulse of a confirmed group is sent, except one already sent from the
overlap (the repeat rule). So the unit of decision is the group, not the pulse.

pulse_detector.py folds K = 20 pulses into one score per cycle (pulse_detector.py, fold_detect) and
reports at most one detection per cycle.

The mixed-level runs (each pulse's P/N0 drawn independently and uniformly) show which statistic of a
group's pulse levels decides; constant-level runs give the decision's probability as a function of it.
The group model below combines the two and is checked against the mixed runs it was not fitted to.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize

MODEL_SEED = 20261218
MODEL_REPS = 200


def write_csv(df, path, digits=4):
    df = df.copy()
    for c in df.columns:
        if df[c].dtype.kind == "f":
            df[c] = df[c].map(lambda v: "" if not np.isfinite(v) else f"{v:.{digits}f}")
    df.to_csv(path, index=False)


def lin_mean_db(x):
    x = np.asarray(x, float)
    return 10 * np.log10(np.mean(10 ** (x / 10))) if x.size else np.nan


def logistic_fit(x, y):
    """Maximum-likelihood logistic regression of y (0/1) on x: P = 1 / (1 + exp(-(a + b x)))."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x)
    x, y = x[ok], y[ok]

    def nll(p):
        z = p[0] + p[1] * x
        return float(np.sum(np.logaddexp(0, z)) - np.sum(y * z))

    r = minimize(nll, [-10.0, 0.4], method="Nelder-Mead", options={"xatol": 1e-8, "fatol": 1e-10, "maxiter": 20000})
    return r.x, -r.fun, int(ok.sum())


# --- uavrt_detection --------------------------------------------------------------------------------


def segment_table(U, S, R, prefix):
    """Mixed-run segments with the levels of the pulses lying wholly inside each."""
    rows = []
    for rid, segs in S[S.run_id.str.startswith(prefix)].groupby("run_id"):
        r = R[R.run_id == rid].iloc[0]
        tp_n = r.tp_fed_s * r.fs
        p = U[U.run_id == rid].sort_values("index")
        st = p.start_sample.to_numpy()
        lv = p.pn0_dbhz.to_numpy(float)
        rep = p.reported.to_numpy()
        segs = segs.sort_values("seg")
        prev_found = 0
        for sg in segs.itertuples():
            if sg.start_sample < 0:
                prev_found = sg.found
                continue
            inside = np.flatnonzero((st >= sg.start_sample) & (st + tp_n <= sg.start_sample + sg.n_samples))
            v = lv[inside]
            trip = [lin_mean_db(v[i:i + 3]) for i in range(max(0, v.size - 2))]
            rows.append({"run_id": rid, "seg": sg.seg, "mode": sg.mode, "found": sg.found, "confirmed": sg.confirmed,
                         "prev_found": prev_found, "n_inside": v.size,
                         "first_index": int(inside[0]) if inside.size else -1,
                         "mean_lin_db": lin_mean_db(v), "best_triple_db": max(trip) if trip else lin_mean_db(v),
                         "max_db": v.max() if v.size else np.nan, "min_db": v.min() if v.size else np.nan,
                         "median_db": np.median(v) if v.size else np.nan, "mean_db": v.mean() if v.size else np.nan})
            prev_found = sg.found
    return pd.DataFrame(rows)


def found_vs_level(U, S, R, prefixes):
    """P(segment found | constant P/N0, mode) from the constant-level runs, leaving out the segments in the
    noise before and after the pulse train (the first 6 and the last 10 of each run)."""
    rows = []
    for prefix in prefixes:
        sel = S[S.run_id.str.startswith(prefix)]
        for rid, g in sel.groupby("run_id"):
            lv = float(U[U.run_id == rid].pn0_dbhz.iloc[0])
            g = g[(g.seg >= 6) & (g.seg < g.seg.max() - 9)]
            for mode, h in g.groupby("mode"):
                rows.append({"setting": prefix, "pn0_dbhz": lv, "mode": mode, "segments": len(h), "found": int(h.found.sum())})
    df = pd.DataFrame(rows)
    df["share_found"] = df.found / df.segments
    return df


def model_found_prob(F, mode, level_db):
    """Interpolated P(found | level, mode); modes C, I and T (the detector expects the tag) share one
    curve, D (search) has its own (the found_vs_level table shows the difference)."""
    key = "D" if mode == "D" else "T"
    t = F[(F["mode"] == "D") if key == "D" else F["mode"].isin(["C", "I", "T"])]
    t = t.groupby("pn0_dbhz").agg(segments=("segments", "sum"), found=("found", "sum")).reset_index()
    x = t.pn0_dbhz.to_numpy(float)
    y = np.maximum.accumulate((t.found / t.segments).to_numpy(float))
    return np.interp(level_db, x, y, left=0.0, right=1.0)


def simulate_uavrt(levels, F, step_pulses, rng, reps=MODEL_REPS):
    """The group model on a sequence of pulse levels (dB-Hz, one per pulse interval). Segments hold three
    pulses each and start every step_pulses intervals (the detector's segment advance over the interval,
    2.88 for the Cumbria settings). Per segment: found with probability model_found_prob(mode, mean
    linear level of its three pulses); confirmed if found and the segment before was found; a confirmed
    segment reports its three pulses. Modes as the detector moves between them: D after a miss, C after
    an unconfirmed find, T after a confirmed one. Returns each pulse's share of reps reported."""
    n = len(levels)
    lin = 10 ** (np.asarray(levels, float) / 10)
    starts = np.arange(0, n - 2, step_pulses)
    first = np.floor(starts).astype(int)
    seg_lv = np.array([10 * math.log10(lin[i:i + 3].mean()) for i in first])
    pD = model_found_prob(F, "D", seg_lv)
    pT = model_found_prob(F, "T", seg_lv)
    out = np.zeros(n)
    for _ in range(reps):
        rep = np.zeros(n, bool)
        prev = False
        u = rng.random(len(first))
        for s, i in enumerate(first):
            found = u[s] < (pT[s] if prev else pD[s])
            if found and prev:
                rep[i:i + 3] = True
            prev = found
        out += rep
    return out / reps


def build_uavrt(out, U, S, R, res):
    d = out / "uavrt_detection" / "grouping"
    d.mkdir(parents=True, exist_ok=True)
    F = found_vs_level(U, S, R, ["ca-", "cb-"])
    write_csv(F, d / "found_by_level_and_mode.csv")
    seg = segment_table(U, S, R, "cm-")
    write_csv(seg, d / "mixed_segments.csv")
    # Which statistic of a segment's pulse levels decides whether it is found?
    stats = []
    for mode_set, name in ((["D"], "search (D)"), (["C", "I", "T"], "expecting the tag (C, I, T)")):
        g = seg[seg["mode"].isin(mode_set) & (seg.n_inside >= 3)]
        for col in ("mean_lin_db", "best_triple_db", "max_db", "median_db", "mean_db", "min_db"):
            (a, b), ll, n = logistic_fit(g[col], g.found)
            stats.append({"modes": name, "statistic": col, "segments": n, "log_likelihood": ll, "a": a, "b_per_db": b,
                          "level_at_50pct_db": -a / b if b else np.nan, "rise_10_90_db": 2 * math.log(9) / b if b else np.nan})
    ST = pd.DataFrame(stats)
    write_csv(ST, d / "segment_statistic.csv")
    # Confirmation rule: a found segment is confirmed when the one before was found.
    g = seg[seg.found == 1]
    rule = g.groupby("prev_found").agg(found_segments=("found", "size"), confirmed=("confirmed", "sum")).reset_index()
    rule["share_confirmed"] = rule.confirmed / rule.found_segments
    write_csv(rule, d / "confirmation_rule.csv")
    # Neighbour effect, per pulse: reported share by own level and by the mean level of its two neighbours.
    rows = []
    rng = np.random.default_rng(MODEL_SEED)
    step = {}
    for rid, p in U[U.run_id.str.startswith("cm-")].groupby("run_id"):
        r = R[R.run_id == rid].iloc[0]
        p = p.sort_values("index")
        lv = p.pn0_dbhz.to_numpy(float)
        sg = S[(S.run_id == rid) & (S.start_sample >= 0)].sort_values("seg")
        adv = np.median(np.diff(sg.start_sample.to_numpy())) / (r.fs * r.tip_s)
        step[rid] = adv
        model = simulate_uavrt(lv, F, adv, rng)
        nb = np.full(lv.size, np.nan)
        nb[1:-1] = 10 * np.log10((10 ** (lv[:-2] / 10) + 10 ** (lv[2:] / 10)) / 2)
        keep = p["index"].to_numpy() >= 10
        rows.append(pd.DataFrame({"run_id": rid, "own_db": lv, "neighbours_db": nb, "reported": p.reported.to_numpy(),
                                  "model": model})[keep])
    M = pd.concat(rows, ignore_index=True)
    M["own_bin"] = np.floor(M.own_db / 2) * 2
    M["nb_bin"] = np.floor(M.neighbours_db / 4) * 4
    tab = M.dropna().groupby(["own_bin", "nb_bin"]).agg(pulses=("reported", "size"), reported=("reported", "sum"),
                                                      model_share=("model", "mean")).reset_index()
    tab["share_reported"] = tab.reported / tab.pulses
    write_csv(tab, d / "neighbour_effect.csv")
    marg = M.groupby("own_bin").agg(pulses=("reported", "size"), reported=("reported", "sum"),
                                    model_share=("model", "mean")).reset_index()
    marg["share_reported"] = marg.reported / marg.pulses
    write_csv(marg, d / "mixed_by_own_level.csv")
    # The model on constant levels, against the measured curves.
    adv = float(np.median(list(step.values())))
    rows = []
    for setting in ("cumbria_tag_a", "cumbria_tag_b"):
        cv = res["curves"][("uavrt_detection", setting)]
        for lv, meas, lo, hi in zip(cv.pn0_dbhz, cv.share_reported, cv.ci95_lo, cv.ci95_hi):
            m = simulate_uavrt(np.full(600, lv), F, adv, rng, reps=50)[20:-20].mean()
            rows.append({"setting": setting, "pn0_dbhz": lv, "measured": meas, "ci95_lo": lo, "ci95_hi": hi, "model": m})
    CM = pd.DataFrame(rows)
    write_csv(CM, d / "model_on_constant_levels.csv")
    # How far the model is from the measured shares, over the cells of the neighbour table with at least
    # 100 pulses (the model's groups are not aligned with the detector's actual segments pulse by pulse,
    # so the comparison is made on shares, which average over alignment as the fast simulator will).
    big = tab[tab.pulses >= 100]
    diff = (big.model_share - big.share_reported).to_numpy(float)
    w = big.pulses.to_numpy(float)
    summ = pd.DataFrame([{"cells": len(big), "pulses": int(w.sum()),
                          "model_minus_measured_weighted_mean": float(np.sum(w * diff) / w.sum()),
                          "model_minus_measured_max_abs": float(np.max(np.abs(diff))),
                          "step_pulses": adv}])
    write_csv(summ, d / "model_vs_mixed_summary.csv")
    return {"F": F, "segments": seg, "statistics": ST, "rule": rule, "neighbour": tab, "marginal": marg,
            "model_constant": CM, "model_vs_mixed": summ, "step_pulses": adv, "mixed_pulses": len(M)}


# --- pulse_detector.py ------------------------------------------------------------------------------


def build_pydet(out, C, PP, R, res):
    d = out / "pulse_detector" / "grouping"
    d.mkdir(parents=True, exist_ok=True)
    cyc = C[C.run_id.str.startswith("pm-") & (C.whole == 1)].copy()
    lv = PP.groupby(["run_id", "cycle"]).pn0_dbhz.apply(lambda s: np.asarray(s, float)).to_dict()
    for col, f in (("median_db", np.median), ("max_db", np.max), ("mean_db", np.mean), ("min_db", np.min)):
        cyc[col] = [f(lv[(r, c)]) if (r, c) in lv else np.nan for r, c in zip(cyc.run_id, cyc.cycle)]
    cyc["top1_share"] = [float(np.max(10 ** (lv[(r, c)] / 10)) / np.sum(10 ** (lv[(r, c)] / 10))) if (r, c) in lv else np.nan
                         for r, c in zip(cyc.run_id, cyc.cycle)]
    stats = []
    for target in ("correct", "confirmed"):
        for col in ("pn0_mean_lin_dbhz", "median_db", "max_db", "mean_db", "min_db"):
            (a, b), ll, n = logistic_fit(cyc[col], cyc[target])
            stats.append({"outcome": target, "statistic": col, "folds": n, "log_likelihood": ll, "a": a, "b_per_db": b,
                          "level_at_50pct_db": -a / b if b else np.nan})
    ST = pd.DataFrame(stats)
    write_csv(ST, d / "fold_statistic.csv")
    cv = res["curves"][("pulse_detector", "cumbria_tag")]
    x = cv.pn0_dbhz.to_numpy(float)
    cyc["model_reported"] = np.interp(cyc.pn0_mean_lin_dbhz, x, np.maximum.accumulate(cv.share_reported.to_numpy(float)), 0, 1)
    cyc["model_confirmed"] = np.interp(cyc.pn0_mean_lin_dbhz, x, np.maximum.accumulate(cv.share_confirmed.to_numpy(float)), 0, 1)
    cyc["bin"] = np.floor(cyc.pn0_mean_lin_dbhz * 2) / 2
    tab = cyc.groupby("bin").agg(folds=("correct", "size"), reported=("correct", "sum"), confirmed=("confirmed", "sum"),
                                 model_reported=("model_reported", "mean"), model_confirmed=("model_confirmed", "mean"),
                                 top1_share_median=("top1_share", "median")).reset_index().rename(columns={"bin": "pn0_mean_lin_dbhz"})
    tab["share_reported"] = tab.reported / tab.folds
    tab["share_confirmed"] = tab.confirmed / tab.folds
    write_csv(tab, d / "mixed_folds_vs_constant_curve.csv")
    write_csv(cyc.drop(columns=["fold_snrs"]), d / "mixed_folds.csv")
    return {"statistics": ST, "table": tab, "cycles": cyc}


def build(out, U, S, C, PP, R, res):
    return {"uavrt": build_uavrt(out, U, S, R, res), "pydet": build_pydet(out, C, PP, R, res)}
