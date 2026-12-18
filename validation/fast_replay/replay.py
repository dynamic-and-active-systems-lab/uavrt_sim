"""Replay the five Cumbria flights in the fast simulator and compare the simulated pulse logs with
the real ones (task w5-1, item 6).

Run from the repository root, with the Graythwaite lidar in the shared data folder:

    python validation/fast_replay/replay.py           # tables, summary and figures (about 2 minutes)
    python validation/fast_replay/replay.py --check   # re-create the tables in a temporary folder and
                                                      # compare byte for byte; also run one flight
                                                      # through `python -m uavrt_sim.fast` and check
                                                      # that its run folder regenerates byte for byte

Inputs: make_inputs.py's scenarios/ and poses/, and validation/cumbria/pulses.csv (the real pulses).
For each flight, each of SEEDS, and each variant ("fitted": the scenario as made; "noise-8.2": its
noise floor 8.2 dB lower, the single offset w4-2's field check fitted, applied to show how much of
the gap it accounts for, not as a fix), the simulator runs the whole pose table in memory
(uavrt_sim.fast.run.simulate, the same chain as a run folder). Simulated values are given as the
median over seeds and the 5 to 95% range.

Definitions:

- **compared pulses**: pulses inside the pose table's time span with the drone at least 6 m above
  take-off (the real pulses by their logged time and height above take-off; the simulated ones by
  their time and their pose). Below 6 m the antenna hangs on the ground (compare.py,
  MIN_ABOVE_TAKEOFF_FOR_FIT_M).
- **heard**: a pulse in the pulse log, real or simulated (false reports counted separately);
  **sent**: the simulated pulses the tag sent in the set (the same in every seed to within one
  pulse).
- **distance**: horizontal distance from the tag's recorded position to the drone, rf_prop's
  geometry.ground_distance_m; **height**: above take-off.
- **runs**: maximal sequences of heard pulses one interval apart (a real gap is k intervals when
  round(gap / interval) = k, with the flight's measured interval, inputs.csv); **missed runs**: the
  k - 1 pulses missed in a gap of k intervals. Counted over the compared pulses.
- **off-train** (real only): a heard pulse whose time to each neighbour is more than 0.1 s from a
  whole number of intervals: the real logs' candidates for false reports. The simulated false
  reports are the detection model's.
- **share heard along the track** (maps): heard over sent (simulated, seed 0 for the real share) in 20 s windows of the flight.
"""

from __future__ import annotations

import argparse
import csv
import filecmp
import math
import shutil
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CUMBRIA = REPO / "validation" / "cumbria"
sys.path.insert(0, str(REPO))

SEEDS = range(50)
VARIANTS = {"fitted": 0.0, "noise-8.2": -8.2}
FLIGHTS = ("200ft", "300ft", "400ft", "range-line", "long-range")
FLIGHT_ID = {f: f"cumbria-2025-11-21-{f}" for f in FLIGHTS}
MIN_ABOVE_TAKEOFF_M = 6.0
DIST_BINS_M = (0, 100, 250, 500, 750, 1000, 1500, 2000, 2500)
HEIGHT_BINS_M = (6, 40, 75, 105, 140)
RUN_BINS = ((1, 1), (2, 2), (3, 3), (4, 6), (7, 12), (13, 30), (31, 100), (101, 10**6))
MISS_BINS = ((1, 1), (2, 2), (3, 3), (4, 6), (7, 20), (21, 10**6))
SNR_Q = (5, 10, 25, 50, 75, 90, 95)
WINDOW_S = 20.0
OFF_TRAIN_S = 0.1


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def bin_label(lo, hi):
    return f"{lo}-{hi}"


# --- statistics of one pulse log ------------------------------------------------------------------


def runs_of(index: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Lengths of runs of consecutive pulse numbers, and of the holes between them (missed pulses)."""
    if index.size == 0:
        return np.array([], int), np.array([], int)
    index = np.sort(index)
    d = np.diff(index)
    breaks = np.flatnonzero(d != 1)
    starts = np.r_[0, breaks + 1]
    ends = np.r_[breaks, index.size - 1]
    return ends - starts + 1, d[d > 1] - 1


def binned_counts(values, bins) -> list[int]:
    return [int(np.sum((values >= lo) & (values <= hi))) for lo, hi in bins]


def log_stats(heard_dist, heard_h, heard_snr, heard_index, sent_dist=None, sent_h=None) -> dict:
    """Every compared statistic of one tag in one flight, from its heard pulses."""
    runs, miss = runs_of(heard_index)
    st = {"heard": len(heard_snr)}
    for (lo, hi) in zip(DIST_BINS_M[:-1], DIST_BINS_M[1:]):
        st[("dist", bin_label(lo, hi))] = int(np.sum((heard_dist >= lo) & (heard_dist < hi)))
    for (lo, hi) in zip(HEIGHT_BINS_M[:-1], HEIGHT_BINS_M[1:]):
        st[("height", bin_label(lo, hi))] = int(np.sum((heard_h >= lo) & (heard_h < hi)))
    q = np.percentile(heard_snr, SNR_Q) if len(heard_snr) else [math.nan] * len(SNR_Q)
    for p, v in zip(SNR_Q, q):
        st[("snr", f"p{p}")] = float(v)
    for (lo, hi), n in zip(RUN_BINS, binned_counts(runs, RUN_BINS)):
        st[("runs", bin_label(lo, hi) if hi < 10**6 else f">{lo - 1}")] = n
    for (lo, hi), n in zip(MISS_BINS, binned_counts(miss, MISS_BINS)):
        st[("missed", bin_label(lo, hi) if hi < 10**6 else f">{lo - 1}")] = n
    st[("runs", "mean length")] = float(np.mean(runs)) if runs.size else math.nan
    st[("runs", "count")] = int(runs.size)
    if sent_dist is not None:
        st["sent"] = len(sent_dist)
        for (lo, hi) in zip(DIST_BINS_M[:-1], DIST_BINS_M[1:]):
            st[("sent_dist", bin_label(lo, hi))] = int(np.sum((sent_dist >= lo) & (sent_dist < hi)))
        for (lo, hi) in zip(HEIGHT_BINS_M[:-1], HEIGHT_BINS_M[1:]):
            st[("sent_height", bin_label(lo, hi))] = int(np.sum((sent_h >= lo) & (sent_h < hi)))
    return st


# --- real and simulated ---------------------------------------------------------------------------


def context(flight: str):
    """Scenario, drone, inputs row per tag, take-off base height and the window of one flight."""
    from uavrt_sim.fast.drone import ReplayDrone
    from uavrt_sim.models.scenario import load_scenario

    sc = load_scenario(HERE / "scenarios" / f"{flight}.yaml")
    drone = ReplayDrone(HERE / "poses" / f"{flight}.csv")
    inp = {r["tag"]: r for r in read_csv(HERE / "inputs.csv") if r["flight_id"] == FLIGHT_ID[flight]}
    base = float(next(iter(inp.values()))["takeoff_ground_amsl_m"]) + 0.3
    return sc, drone, inp, base


def real_stats(flight: str, sc, drone, inp) -> dict:
    from rf_prop import geometry

    t0 = drone.start_utc_unix_s
    rows = [r for r in read_csv(CUMBRIA / "pulses.csv") if r["flight_id"] == FLIGHT_ID[flight]]
    out = {}
    for tag in sc.tags:
        rs = [r for r in rows if r["tag_name"] == tag.id]
        t = np.array([float(r["utc_unix_s"]) for r in rs]) - t0
        h = np.array([float(r["drone_above_takeoff_m"]) for r in rs])
        keep = (t >= drone.start_s) & (t <= drone.end_s) & (h >= MIN_ABOVE_TAKEOFF_M)
        T = float(inp[tag.id]["interval_s"])
        # Off-train pulses, over every pulse of the flight (neighbours on both sides).
        ta = np.sort(t)
        off = 0
        for i in range(ta.size):
            gaps = [g for g in (ta[i] - ta[i - 1] if i else None, ta[i + 1] - ta[i] if i + 1 < ta.size else None) if g is not None]
            if gaps and all(abs(g - round(g / T) * T) > OFF_TRAIN_S for g in gaps):
                off += int(keep[np.flatnonzero(t == ta[i])[0]])
        t, h = t[keep], h[keep]
        lat = np.array([float(r["drone_lat_deg"]) for r in rs])[keep]
        lon = np.array([float(r["drone_lon_deg"]) for r in rs])[keep]
        snr = np.array([float(r["snr_db"]) for r in rs])[keep]
        dist = np.asarray(geometry.ground_distance_m(lat, lon, tag.position.lat_deg, tag.position.lon_deg), float)
        index = np.round((t - t.min()) / T).astype(int) if t.size else np.array([], int)
        st = log_stats(dist, h, snr, index)
        st["false"] = off
        st["_t"] = t
        out[tag.id] = st
    return out


def sim_stats(sim, base: float) -> dict:
    from rf_prop import geometry

    out = {}
    for tag in sim.scenario.tags:
        recs = [r for r in sim.records if r.tag_id == tag.id and r.covered and r.amsl_m - base >= MIN_ABOVE_TAKEOFF_M]
        lat = np.array([r.lat_deg for r in recs])
        lon = np.array([r.lon_deg for r in recs])
        dist = np.asarray(geometry.ground_distance_m(lat, lon, tag.position.lat_deg, tag.position.lon_deg), float)
        h = np.array([r.amsl_m - base for r in recs])
        rep = np.array([r.reported for r in recs], bool)
        snr = np.array([r.reported_snr_db for r in recs])[rep] if rep.any() else np.array([])
        index = np.array([r.index for r in recs])[rep]
        st = log_stats(dist[rep], h[rep], snr, index, dist, h)
        st["false"] = sum(1 for x in sim.reports if x.tag_id == tag.id and x.false)
        st["_t_sent"] = np.array([r.t_s for r in recs])
        st["_t_heard"] = np.array([r.t_s for r in recs])[rep]
        st["_pn0"] = np.array([r.p_over_n0_db_hz for r in recs])
        out[tag.id] = st
    return out


def simulate_flight(args) -> tuple[str, str, list[dict]]:
    """All seeds of one flight and variant (a worker process)."""
    flight, variant = args
    from rf_prop import link
    from uavrt_sim.fast.run import simulate

    sc, drone, inp, base = context(flight)
    sc = replace(sc, receiver=replace(sc.receiver, noise_floor_dbm_per_hz=sc.receiver.noise_floor_dbm_per_hz + VARIANTS[variant]))
    lk = link.Link(sc)
    out = []
    for seed in SEEDS:
        out.append(sim_stats(simulate(replace(sc, seed=seed), drone, link=lk), base))
    return flight, variant, out


# --- tables -----------------------------------------------------------------------------------------


def fmt(v):
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return f"{v:.2f}"


def band(values):
    v = np.array(values, float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return math.nan, math.nan, math.nan
    return tuple(float(x) for x in np.percentile(v, [50, 5, 95]))


def tables(real: dict, sims: dict) -> dict[str, list[dict]]:
    heard, snr, runs, false = [], [], [], []
    for flight in FLIGHTS:
        for tag in ("A", "B"):
            R = real[flight][tag]
            for variant in VARIANTS:
                S = [s[tag] for s in sims[(flight, variant)]]
                base = {"flight": flight, "tag": tag, "variant": variant}
                sent = band([s["sent"] for s in S])[0]
                heard.append({**base, "group": "total", "bin": "all", "sent_sim": sent, "real": R["heard"],
                              **dict(zip(("sim_median", "sim_p05", "sim_p95"), band([s["heard"] for s in S])))})
                for group, sk in (("dist", "sent_dist"), ("height", "sent_height")):
                    for k in [k for k in R if isinstance(k, tuple) and k[0] == group]:
                        heard.append({**base, "group": {"dist": "distance_m", "height": "height_above_takeoff_m"}[group],
                                      "bin": k[1], "sent_sim": band([s[(sk, k[1])] for s in S])[0], "real": R[k],
                                      **dict(zip(("sim_median", "sim_p05", "sim_p95"), band([s[k] for s in S])))})
                for k in [k for k in R if isinstance(k, tuple) and k[0] == "snr"]:
                    snr.append({**base, "quantile": k[1], "real": R[k],
                                **dict(zip(("sim_median", "sim_p05", "sim_p95"), band([s[k] for s in S])))})
                for k in [k for k in R if isinstance(k, tuple) and k[0] in ("runs", "missed")]:
                    runs.append({**base, "what": {"runs": "heard run", "missed": "missed run"}[k[0]], "length": k[1],
                                 "real": R[k], **dict(zip(("sim_median", "sim_p05", "sim_p95"), band([s[k] for s in S])))})
                false.append({**base, "real_off_train": R["false"],
                              **dict(zip(("sim_median", "sim_p05", "sim_p95"), band([s["false"] for s in S]))),
                              "sim_total_over_seeds": int(sum(s["false"] for s in S))})
    return {"heard": heard, "snr_quantiles": snr, "runs": runs, "false_reports": false}


def write_table(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(list(rows[0]))
        for r in rows:
            w.writerow([fmt(v) if not isinstance(v, str) else v for v in r.values()])


def summary_text(tabs: dict, inputs: list[dict]) -> str:
    L = ["Fast-simulator replay of the five Cumbria flights (task w5-1). Written by validation/fast_replay/replay.py.",
         f"Simulated: median over {len(SEEDS)} seeds [5%, 95%]. Compared pulses: inside each pose table, drone at least",
         f"{MIN_ABOVE_TAKEOFF_M:g} m above take-off. Variant 'noise-8.2': the noise floor 8.2 dB lower (w4-2's field offset).", ""]
    L.append("Inputs (inputs.csv): per-flight noise floor and each tag's own median noise, dBm/Hz")
    for r in inputs:
        L.append(f"  {r['flight_id'][19:]:11s} {r['tag']}  floor {r['noise_floor_dbm_per_hz']}  tag {r['tag_noise_median_dbm_per_hz']}"
                 f"  interval {r['interval_s']} s  EIRP {r['eirp_dbm']} dBm")
    L += ["", "1. Pulses heard (compared pulses): real, simulated median [5%, 95%], of sent"]
    for r in tabs["heard"]:
        if r["group"] == "total":
            L.append(f"  {r['flight']:11s} {r['tag']} {r['variant']:10s} real {r['real']:5d}  sim {r['sim_median']:6.0f} "
                     f"[{r['sim_p05']:4.0f}, {r['sim_p95']:4.0f}] of {r['sent_sim']:4.0f}")
    L += ["", "2. Heard by horizontal distance (fitted variant): real / sim median [5%, 95%] / sent"]
    for r in tabs["heard"]:
        if r["group"] == "distance_m" and r["variant"] == "fitted" and r["sent_sim"] > 0:
            L.append(f"  {r['flight']:11s} {r['tag']} {r['bin']:>9s} m  {r['real']:4d} / {r['sim_median']:5.0f} "
                     f"[{r['sim_p05']:4.0f}, {r['sim_p95']:4.0f}] / {r['sent_sim']:4.0f}")
    L += ["", "3. Heard by height above take-off (fitted variant)"]
    for r in tabs["heard"]:
        if r["group"] == "height_above_takeoff_m" and r["variant"] == "fitted" and r["sent_sim"] > 0:
            L.append(f"  {r['flight']:11s} {r['tag']} {r['bin']:>7s} m  {r['real']:4d} / {r['sim_median']:5.0f} "
                     f"[{r['sim_p05']:4.0f}, {r['sim_p95']:4.0f}] / {r['sent_sim']:4.0f}")
    L += ["", "4. Reported SNR quantiles 5/25/50/75/95, dB: real | sim median"]
    snr = {}
    for r in tabs["snr_quantiles"]:
        snr.setdefault((r["flight"], r["tag"], r["variant"]), {})[r["quantile"]] = r
    for (fl, tg, var), q in snr.items():
        ks = ("p5", "p25", "p50", "p75", "p95")
        L.append(f"  {fl:11s} {tg} {var:10s} " + " ".join(f"{q[k]['real']:6.1f}" for k in ks) + "  | "
                 + " ".join(f"{q[k]['sim_median']:6.1f}" for k in ks))
    L += ["", "5. Runs of consecutive heard pulses: count and mean length, real | sim median [5%, 95%]"]
    rr = {}
    for r in tabs["runs"]:
        rr.setdefault((r["flight"], r["tag"], r["variant"]), {})[(r["what"], r["length"])] = r
    for (fl, tg, var), q in rr.items():
        c, m = q[("heard run", "count")], q[("heard run", "mean length")]
        one = q[("heard run", "1-1")]
        L.append(f"  {fl:11s} {tg} {var:10s} runs {c['real']:4d} | {c['sim_median']:5.0f} [{c['sim_p05']:4.0f}, {c['sim_p95']:4.0f}]"
                 f"   mean length {m['real']:6.1f} | {m['sim_median']:6.1f}   single pulses {one['real']:3d} | {one['sim_median']:4.0f}")
    L += ["", "6. False reports: real off-train pulses | simulated, median [5%, 95%], total over all seeds"]
    for r in tabs["false_reports"]:
        if r["variant"] == "fitted":
            L.append(f"  {r['flight']:11s} {r['tag']}  real {r['real_off_train']:3d} | sim {r['sim_median']:.0f} "
                     f"[{r['sim_p05']:.0f}, {r['sim_p95']:.0f}], {r['sim_total_over_seeds']} in {len(SEEDS)} runs")
    return "\n".join(L) + "\n"


# --- figures ----------------------------------------------------------------------------------------


def figures(out: Path, real: dict, sims: dict, tabs: dict) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fd = out / "figures"
    fd.mkdir(parents=True, exist_ok=True)
    real_c, sim_c, sim82_c = "#222222", "#2a6fbb", "#d9822b"
    # Heard by distance: share of sent, per flight and tag.
    fig, axes = plt.subplots(2, 5, figsize=(17, 6.5), sharey=True)
    for j, fl in enumerate(FLIGHTS):
        for i, tg in enumerate(("A", "B")):
            ax = axes[i, j]
            for var, c in (("fitted", sim_c), ("noise-8.2", sim82_c)):
                rows = [r for r in tabs["heard"] if r["flight"] == fl and r["tag"] == tg and r["variant"] == var
                        and r["group"] == "distance_m" and r["sent_sim"] > 5]
                x = np.arange(len(rows))
                s = np.array([r["sent_sim"] for r in rows])
                ax.fill_between(x, [r["sim_p05"] for r in rows] / s, [r["sim_p95"] for r in rows] / s, color=c, alpha=0.25, lw=0)
                ax.plot(x, np.array([r["sim_median"] for r in rows]) / s, "-o", color=c, ms=3,
                        label="simulated" if var == "fitted" else "simulated, noise -8.2 dB")
                if var == "fitted":
                    ax.plot(x, np.array([r["real"] for r in rows]) / s, "-s", color=real_c, ms=4, label="real")
                    ax.set_xticks(x, [r["bin"] for r in rows], rotation=60, fontsize=7)
            ax.set_title(f"{fl}, tag {tg}", fontsize=9)
            ax.set_ylim(0, 1.1)
            ax.grid(alpha=0.3)
    axes[0, 0].set_ylabel("share of pulses heard")
    axes[1, 0].set_ylabel("share of pulses heard")
    axes[1, 2].set_xlabel("horizontal distance from the tag, m")
    axes[0, 0].legend(fontsize=7, loc="lower left")
    fig.suptitle("Pulses heard against distance: real, and simulated (median, 5 to 95% over 50 seeds)")
    fig.tight_layout()
    fig.savefig(fd / "heard_by_distance.png", dpi=110)
    plt.close(fig)
    # SNR distributions: real against simulated quantiles.
    fig, axes = plt.subplots(2, 5, figsize=(17, 6.5), sharey=True)
    for j, fl in enumerate(FLIGHTS):
        for i, tg in enumerate(("A", "B")):
            ax = axes[i, j]
            for var, c in (("fitted", sim_c), ("noise-8.2", sim82_c)):
                rows = [r for r in tabs["snr_quantiles"] if r["flight"] == fl and r["tag"] == tg and r["variant"] == var]
                q = [int(r["quantile"][1:]) for r in rows]
                ax.fill_betweenx(q, [r["sim_p05"] for r in rows], [r["sim_p95"] for r in rows], color=c, alpha=0.25, lw=0)
                ax.plot([r["sim_median"] for r in rows], q, "-o", color=c, ms=3)
                if var == "fitted":
                    ax.plot([r["real"] for r in rows], q, "-s", color=real_c, ms=4)
            ax.set_title(f"{fl}, tag {tg}", fontsize=9)
            ax.grid(alpha=0.3)
    axes[1, 2].set_xlabel("reported SNR, dB")
    axes[0, 0].set_ylabel("percentile")
    axes[1, 0].set_ylabel("percentile")
    fig.suptitle("Reported SNR: real (black), simulated (blue), simulated with the noise 8.2 dB lower (orange)")
    fig.tight_layout()
    fig.savefig(fd / "snr.png", dpi=110)
    plt.close(fig)
    # Run lengths.
    fig, axes = plt.subplots(2, 5, figsize=(17, 6.5), sharey=True)
    for j, fl in enumerate(FLIGHTS):
        for i, tg in enumerate(("A", "B")):
            ax = axes[i, j]
            rows = [r for r in tabs["runs"] if r["flight"] == fl and r["tag"] == tg and r["variant"] == "fitted"
                    and r["what"] == "heard run" and r["length"] not in ("count", "mean length")]
            x = np.arange(len(rows))
            ax.bar(x - 0.2, [r["real"] for r in rows], 0.4, color=real_c, label="real")
            med = np.array([r["sim_median"] for r in rows])
            ax.bar(x + 0.2, med, 0.4, color=sim_c, label="simulated")
            ax.errorbar(x + 0.2, med, [med - [r["sim_p05"] for r in rows], np.array([r["sim_p95"] for r in rows]) - med],
                        fmt="none", ecolor="k", lw=0.8)
            ax.set_xticks(x, [r["length"] for r in rows], rotation=60, fontsize=7)
            ax.set_title(f"{fl}, tag {tg}", fontsize=9)
    axes[0, 0].set_ylabel("runs")
    axes[1, 0].set_ylabel("runs")
    axes[1, 2].set_xlabel("length of a run of consecutive heard pulses")
    axes[0, 0].legend(fontsize=7)
    fig.suptitle("Runs of consecutive heard pulses (simulated: median and 5 to 95% over 50 seeds)")
    fig.tight_layout()
    fig.savefig(fd / "runs.png", dpi=110)
    plt.close(fig)
    # Maps: share heard along the track, real and simulated.
    from uavrt_sim.fast.drone import ReplayDrone

    for fl in FLIGHTS:
        sc, drone, inp, base = context(fl)
        fig, axes = plt.subplots(2, 3, figsize=(15, 9.5))
        for i, tg in enumerate(("A", "B")):
            S = [s[tg] for s in sims[(fl, "fitted")]]
            S82 = [s[tg] for s in sims[(fl, "noise-8.2")]]
            edges = np.arange(drone.start_s, drone.end_s + WINDOW_S, WINDOW_S)
            sent = np.histogram(S[0]["_t_sent"], edges)[0].astype(float)
            shares = [np.histogram(real[fl][tg]["_t"], edges)[0] / np.maximum(sent, 1)]
            shares.append(np.mean([np.histogram(s["_t_heard"], edges)[0] / np.maximum(np.histogram(s["_t_sent"], edges)[0], 1) for s in S], axis=0))
            shares.append(np.mean([np.histogram(s["_t_heard"], edges)[0] / np.maximum(np.histogram(s["_t_sent"], edges)[0], 1) for s in S82], axis=0))
            p = ReplayDrone(HERE / "poses" / f"{fl}.csv").poses_at(0.5 * (edges[:-1] + edges[1:]))
            ok = sent > 0
            for j, (sh, title) in enumerate(zip(shares, ("real", "simulated", "simulated, noise -8.2 dB"))):
                ax = axes[i, j]
                ax.plot(p["lon_deg"], p["lat_deg"], "-", color="#bbbbbb", lw=0.6)
                sca = ax.scatter(p["lon_deg"][ok], p["lat_deg"][ok], c=np.clip(sh[ok], 0, 1), cmap="viridis", vmin=0, vmax=1, s=14)
                for t in sc.tags:
                    ax.plot(t.position.lon_deg, t.position.lat_deg, "*", color="red" if t.id == tg else "#888888", ms=12)
                ax.set_title(f"tag {tg}: {title}", fontsize=9)
                ax.set_aspect(1 / math.cos(math.radians(54.33)))
                ax.tick_params(labelsize=7)
        fig.colorbar(sca, ax=axes, shrink=0.6, label=f"share of pulses heard in {WINDOW_S:g} s windows")
        fig.suptitle(f"{fl}: where pulses were heard and missed (red star: the tag; the whole pose table, on the ground included)")
        fig.savefig(fd / f"map_{fl}.png", dpi=100)
        plt.close(fig)


# --- main -------------------------------------------------------------------------------------------


def build(out: Path, draw: bool = True, workers: int = 5) -> None:
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(f, v) for f in FLIGHTS for v in VARIANTS]
    t0 = time.time()
    sims = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for fl, var, res in ex.map(simulate_flight, jobs):
            sims[(fl, var)] = res
    print(f"simulated {len(jobs)} flight-variants x {len(SEEDS)} seeds in {time.time() - t0:.0f} s with {workers} processes")
    real = {}
    for fl in FLIGHTS:
        sc, drone, inp, _ = context(fl)
        real[fl] = real_stats(fl, sc, drone, inp)
    tabs = tables(real, sims)
    (out / "results").mkdir(exist_ok=True)
    for name, rows in tabs.items():
        write_table(out / "results" / f"{name}.csv", rows)
    (out / "results" / "summary.txt").write_text(summary_text(tabs, read_csv(HERE / "inputs.csv")))
    if draw:
        figures(out, real, sims, tabs)


def check_run_folder() -> bool:
    """One flight through `python -m uavrt_sim.fast`, then --rerun from its folder; every file the
    same apart from created_utc lines."""
    from uavrt_sim.fast.__main__ import main as fast_main

    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a", Path(d) / "b"
        fast_main([str(HERE / "scenarios" / "200ft.yaml"), str(HERE / "poses" / "200ft.csv"), "--out", str(a)])
        fast_main(["--rerun", str(a), "--out", str(b)])
        same = True
        for p in sorted(a.iterdir()):
            ta = [x for x in p.read_text().splitlines() if "created_utc" not in x]
            tb = [x for x in (b / p.name).read_text().splitlines() if "created_utc" not in x]
            same &= ta == tb
            print(f"  {p.name}: {'same' if ta == tb else 'DIFFERS'}")
        return same


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args(argv)
    if not a.check:
        build(HERE, workers=a.workers)
        return 0
    with tempfile.TemporaryDirectory() as d:
        build(Path(d), draw=False, workers=a.workers)
        names = sorted(p.name for p in (Path(d) / "results").iterdir())
        bad = [n for n in names if not filecmp.cmp(Path(d) / "results" / n, HERE / "results" / n, shallow=False)]
        print(f"tables: {'all ' + str(len(names)) + ' match' if not bad else 'differ: ' + ', '.join(bad)}")
    print("run folder regenerates byte for byte:")
    ok = check_run_folder()
    return 0 if ok and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
