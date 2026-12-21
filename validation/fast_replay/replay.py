"""Replay the five Cumbria flights in the fast simulator and compare the simulated pulse logs with
the real ones (task w5-1, item 6), with the far-range bracket (task w5-3).

Run from the repository root, with the Graythwaite lidar in the shared data folder:

    python validation/fast_replay/replay.py           # tables, summaries and figures (about 3 minutes)
    python validation/fast_replay/replay.py --check   # re-create both sets' tables in a temporary
                                                      # folder and compare byte for byte; also run the
                                                      # 200 ft flight of each set through
                                                      # `python -m uavrt_sim.fast` and check that its
                                                      # run folder regenerates byte for byte

Two sets of runs (SETS), each with its own scenarios, results and figures:

- **blend** (scenarios/, results/, figures/): rf_prop's default, two-ray close in and P.1812 beyond
  250 to 500 m, the replay of task w5-1, rerun under the current rules;
- **two-ray** (scenarios_two_ray/, results_two_ray/, figures_two_ray/): the far-range bracket of
  INTERFACES section 13, "Where the results can be trusted": the blend pushed beyond the site, so
  two-ray alone, with the transmit power refitted on the surveys the same way (make_inputs.py).

rf_prop's model is validated to 500 m from the tag only. Beyond that it predicts too little signal,
so the blend set's pulses heard and SNRs there are pessimistic and unvalidated; two-ray alone has no
terrain. Neither is validated beyond 500 m: the two sets bound the answer there.
results_two_ray/bracket.csv and bracket.txt set the two against the field by distance band (BANDS_M).

Inputs: make_inputs.py's scenarios/, scenarios_two_ray/ and poses/, and validation/cumbria/pulses.csv
(the real pulses).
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
- **short misses** (results/short_misses.csv): missed runs of 1, 2, 3 and 4 to 6 pulses added over
  all five flights and both tags. Simulated: median and 5 to 95% range over 50 totals, total k adding
  flight number f's (0 to 4) seed (k + 10 f) mod 50, because one seed draws the same streams on every
  flight (task w5-2's examples/fast/replay_short_misses.py, which this repeats).
- **off-train** (real only): a heard pulse whose time to each neighbour is more than 0.1 s from a
  whole number of intervals: the real logs' candidates for false reports. The simulated false
  reports are the detection model's.
- **share heard along the track** (maps): heard over sent (simulated, seed 0 for the real share) in 20 s windows of the flight.
- **distance bands** (the bracket, fitted variant only): BANDS_M by horizontal distance, per flight
  and tag and pooled over the flights ("all"). Pulses heard as above; median SNR: the median reported
  SNR of the heard pulses in the band (simulated: its median and 5 to 95% range over seeds). Where the
  field falls (heard_field, snr_field): "below both" if the real value is below both sets' 5% points,
  "above both" if above both sets' 95% points, else "inside" (within the span of the two sets' 5 to
  95% ranges); empty where the band has fewer than 5 pulses sent.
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
# The two sets of runs: scenario folder, results folder, figures folder, and a line for the summary.
SETS = {
    "blend": ("scenarios", "results", "figures",
              "rf_prop's default blend (two-ray to 250 m, P.1812 from 500 m)"),
    "two-ray": ("scenarios_two_ray", "results_two_ray", "figures_two_ray",
                "the far-range bracket: two-ray alone (blend from 50 km), transmit power refitted with it"),
}
BANDS_M = ((0, 500), (500, 1000), (1000, 1500), (1500, 10**6))
MIN_SENT_FOR_BAND = 5
SHORT_MISSES = ("1-1", "2-2", "3-3", "4-6")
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


def band_label(lo, hi):
    return bin_label(lo, hi) if hi < 10**6 else f">{lo}"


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
    st["_dist"], st["_snr"] = np.asarray(heard_dist, float), np.asarray(heard_snr, float)
    if sent_dist is not None:
        st["_sent_dist"] = np.asarray(sent_dist, float)
        st["sent"] = len(sent_dist)
        for (lo, hi) in zip(DIST_BINS_M[:-1], DIST_BINS_M[1:]):
            st[("sent_dist", bin_label(lo, hi))] = int(np.sum((sent_dist >= lo) & (sent_dist < hi)))
        for (lo, hi) in zip(HEIGHT_BINS_M[:-1], HEIGHT_BINS_M[1:]):
            st[("sent_height", bin_label(lo, hi))] = int(np.sum((sent_h >= lo) & (sent_h < hi)))
    return st


# --- real and simulated ---------------------------------------------------------------------------


def context(flight: str, set_name: str = "blend"):
    """Scenario, drone, inputs row per tag, take-off base height and the window of one flight."""
    from uavrt_sim.fast.drone import ReplayDrone
    from uavrt_sim.models.scenario import load_scenario

    sc = load_scenario(HERE / SETS[set_name][0] / f"{flight}.yaml")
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
    """All seeds of one set, flight and variant (a worker process)."""
    set_name, flight, variant = args
    from rf_prop import link
    from uavrt_sim.fast.run import simulate

    sc, drone, inp, base = context(flight, set_name)
    sc = replace(sc, receiver=replace(sc.receiver, noise_floor_dbm_per_hz=sc.receiver.noise_floor_dbm_per_hz + VARIANTS[variant]))
    lk = link.Link(sc)
    out = []
    for seed in SEEDS:
        out.append(sim_stats(simulate(replace(sc, seed=seed), drone, link=lk), base))
    return set_name, flight, variant, out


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
    short = []
    n = len(SEEDS)
    for variant in VARIANTS:
        for k in SHORT_MISSES:
            r = sum(real[fl][t][("missed", k)] for fl in FLIGHTS for t in ("A", "B"))
            per = [sum(sims[(fl, variant)][(s + 10 * f) % n][t][("missed", k)] for f, fl in enumerate(FLIGHTS)
                       for t in ("A", "B")) for s in range(n)]
            short.append({"variant": variant, "missed_run_length": k, "real": r,
                          **dict(zip(("sim_median", "sim_p05", "sim_p95"), band(per)))})
    return {"heard": heard, "snr_quantiles": snr, "runs": runs, "false_reports": false, "short_misses": short}


def write_table(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(list(rows[0]))
        for r in rows:
            w.writerow([fmt(v) if not isinstance(v, str) else v for v in r.values()])


def summary_text(tabs: dict, inputs: list[dict], set_name: str = "blend") -> str:
    eirp = "eirp_dbm" if set_name == "blend" else "eirp_two_ray_dbm"
    L = ["Fast-simulator replay of the five Cumbria flights (tasks w5-1 and w5-3). Written by validation/fast_replay/replay.py.",
         f"Set '{set_name}': {SETS[set_name][3]}.",
         "Beyond 500 m from a tag rf_prop's model is not validated and predicts too little signal (INTERFACES section 13):",
         "pulses heard and SNRs there are pessimistic and unvalidated; results_two_ray/bracket.txt bounds them.",
         f"Simulated: median over {len(SEEDS)} seeds [5%, 95%]. Compared pulses: inside each pose table, drone at least",
         f"{MIN_ABOVE_TAKEOFF_M:g} m above take-off. Variant 'noise-8.2': the noise floor 8.2 dB lower (w4-2's field offset).", ""]
    L.append("Inputs (inputs.csv): per-flight noise floor and each tag's own median noise, dBm/Hz")
    for r in inputs:
        L.append(f"  {r['flight_id'][19:]:11s} {r['tag']}  floor {r['noise_floor_dbm_per_hz']}  tag {r['tag_noise_median_dbm_per_hz']}"
                 f"  interval {r['interval_s']} s  EIRP {r[eirp]} dBm")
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
    L += ["", "6. Short misses, all flights and both tags: missed runs by length, real | sim median [5%, 95%] of 50 totals"]
    for r in tabs["short_misses"]:
        L.append(f"  {r['variant']:10s} {r['missed_run_length']:>4s} pulses  real {r['real']:3d} | "
                 f"sim {r['sim_median']:3.0f} [{r['sim_p05']:3.0f}, {r['sim_p95']:3.0f}]")
    L += ["", "7. False reports: real off-train pulses | simulated, median [5%, 95%], total over all seeds"]
    for r in tabs["false_reports"]:
        if r["variant"] == "fitted":
            L.append(f"  {r['flight']:11s} {r['tag']}  real {r['real_off_train']:3d} | sim {r['sim_median']:.0f} "
                     f"[{r['sim_p05']:.0f}, {r['sim_p95']:.0f}], {r['sim_total_over_seeds']} in {len(SEEDS)} runs")
    return "\n".join(L) + "\n"


# --- the far-range bracket ------------------------------------------------------------------------


def band_values(st: dict, lo: float, hi: float) -> tuple[int, int | None, float]:
    """(heard, sent or None, median SNR) of one statistics dict in one distance band."""
    d, snr = st["_dist"], st["_snr"]
    m = (d >= lo) & (d < hi)
    sent = int(np.sum((st["_sent_dist"] >= lo) & (st["_sent_dist"] < hi))) if "_sent_dist" in st else None
    return int(m.sum()), sent, float(np.median(snr[m])) if m.any() else math.nan


def pooled(stats: list[dict]) -> dict:
    """One statistics dict holding the heard and sent pulses of several flights."""
    out = {"_dist": np.concatenate([s["_dist"] for s in stats]), "_snr": np.concatenate([s["_snr"] for s in stats])}
    if all("_sent_dist" in s for s in stats):
        out["_sent_dist"] = np.concatenate([s["_sent_dist"] for s in stats])
    return out


def where(real: float, ranges: list[tuple[float, float]]) -> str:
    """Where the field falls against the two sets' 5 to 95% ranges (module docstring)."""
    if not math.isfinite(real) or not all(math.isfinite(x) for r in ranges for x in r):
        return ""
    if real < min(r[0] for r in ranges):
        return "below both"
    if real > max(r[1] for r in ranges):
        return "above both"
    return "inside"


def bracket_rows(real: dict, sims: dict) -> list[dict]:
    rows = []
    for flight in FLIGHTS + ("all",):
        for tag in ("A", "B"):
            fls = FLIGHTS if flight == "all" else (flight,)
            R = pooled([real[f][tag] for f in fls])
            S = {sn: [pooled([sims[(sn, f, "fitted")][i][tag] for f in fls]) for i in range(len(SEEDS))] for sn in SETS}
            for lo, hi in BANDS_M:
                rh, _, rs = band_values(R, lo, hi)
                row = {"flight": flight, "tag": tag, "band_m": band_label(lo, hi)}
                vals = {sn: [band_values(x, lo, hi) for x in S[sn]] for sn in SETS}
                sent = band([v[1] for v in vals["blend"]])[0]
                row["sent_sim"] = sent
                row["heard_real"] = rh
                for sn in SETS:
                    k = sn.replace("-", "_")
                    row.update(dict(zip((f"heard_{k}_median", f"heard_{k}_p05", f"heard_{k}_p95"),
                                        band([v[0] for v in vals[sn]]))))
                row["snr_p50_real"] = rs
                for sn in SETS:
                    k = sn.replace("-", "_")
                    row.update(dict(zip((f"snr_p50_{k}_median", f"snr_p50_{k}_p05", f"snr_p50_{k}_p95"),
                                        band([v[2] for v in vals[sn]]))))
                ok = sent >= MIN_SENT_FOR_BAND
                row["heard_field"] = where(rh, [(row[f"heard_{k}_p05"], row[f"heard_{k}_p95"])
                                                for k in ("blend", "two_ray")]) if ok else ""
                row["snr_field"] = where(rs, [(row[f"snr_p50_{k}_p05"], row[f"snr_p50_{k}_p95"])
                                              for k in ("blend", "two_ray")]) if ok else ""
                rows.append(row)
    return rows


def bracket_text(rows: list[dict]) -> str:
    L = ["The far-range bracket (task w5-3): the Cumbria replay with rf_prop's default blend and with two-ray alone,",
         "against the field, by horizontal distance from the tag. Written by validation/fast_replay/replay.py.",
         "Neither model is validated beyond 500 m (INTERFACES section 13); between them they bound the answer there.",
         f"Fitted variant. Simulated: median over {len(SEEDS)} seeds [5%, 95%]. 'field': where the real value falls against",
         "the two sets' 5 to 95% ranges (inside their span, below both or above both).", "",
         "1. Pulses heard: real | blend | two-ray, of sent"]
    for r in rows:
        if r["sent_sim"] < MIN_SENT_FOR_BAND:
            continue
        L.append(f"  {r['flight']:11s} {r['tag']} {r['band_m']:>9s} m  {r['heard_real']:5d} | "
                 f"{r['heard_blend_median']:5.0f} [{r['heard_blend_p05']:4.0f}, {r['heard_blend_p95']:4.0f}] | "
                 f"{r['heard_two_ray_median']:5.0f} [{r['heard_two_ray_p05']:4.0f}, {r['heard_two_ray_p95']:4.0f}] "
                 f"of {r['sent_sim']:5.0f}   {r['heard_field']}")
    L += ["", "2. Median reported SNR of the heard pulses, dB: real | blend | two-ray"]
    for r in rows:
        if r["sent_sim"] < MIN_SENT_FOR_BAND:
            continue
        f1 = lambda x: "  nan" if not math.isfinite(x) else f"{x:5.1f}"  # noqa: E731
        L.append(f"  {r['flight']:11s} {r['tag']} {r['band_m']:>9s} m  {f1(r['snr_p50_real'])} | "
                 f"{f1(r['snr_p50_blend_median'])} [{f1(r['snr_p50_blend_p05'])}, {f1(r['snr_p50_blend_p95'])}] | "
                 f"{f1(r['snr_p50_two_ray_median'])} [{f1(r['snr_p50_two_ray_p05'])}, {f1(r['snr_p50_two_ray_p95'])}]"
                 f"   {r['snr_field']}")
    return "\n".join(L) + "\n"


def bracket_figure(path: Path, rows: list[dict]) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = {"real": "#222222", "blend": "#2a6fbb", "two_ray": "#c0392b"}
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5))
    for i, tag in enumerate(("A", "B")):
        rs = [r for r in rows if r["flight"] == "all" and r["tag"] == tag and r["sent_sim"] >= MIN_SENT_FOR_BAND]
        x = np.arange(len(rs))
        s = np.array([r["sent_sim"] for r in rs])
        ax = axes[i, 0]
        for j, k in enumerate(("blend", "two_ray")):
            med = np.array([r[f"heard_{k}_median"] for r in rs]) / s
            err = [med - np.array([r[f"heard_{k}_p05"] for r in rs]) / s, np.array([r[f"heard_{k}_p95"] for r in rs]) / s - med]
            ax.errorbar(x + (j - 0.5) * 0.15, med, err, fmt="o", color=colors[k], capsize=3,
                        label={"blend": "blend (default)", "two_ray": "two-ray alone"}[k])
        ax.plot(x, np.array([r["heard_real"] for r in rs]) / s, "s", color=colors["real"], ms=7, label="field")
        ax.set_xticks(x, [r["band_m"] + " m" for r in rs])
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("share of pulses heard")
        ax.set_title(f"tag {tag}, all flights: pulses heard", fontsize=10)
        ax.axvspan(0.5, len(rs) - 0.5, color="#eeeeee", zorder=0)
        ax.grid(alpha=0.3)
        ax = axes[i, 1]
        for j, k in enumerate(("blend", "two_ray")):
            med = np.array([r[f"snr_p50_{k}_median"] for r in rs])
            err = [med - np.array([r[f"snr_p50_{k}_p05"] for r in rs]), np.array([r[f"snr_p50_{k}_p95"] for r in rs]) - med]
            ax.errorbar(x + (j - 0.5) * 0.15, med, err, fmt="o", color=colors[k], capsize=3)
        ax.plot(x, [r["snr_p50_real"] for r in rs], "s", color=colors["real"], ms=7)
        ax.set_xticks(x, [r["band_m"] + " m" for r in rs])
        ax.set_ylabel("median reported SNR, dB")
        ax.set_title(f"tag {tag}, all flights: median SNR of the heard pulses", fontsize=10)
        ax.axvspan(0.5, len(rs) - 0.5, color="#eeeeee", zorder=0)
        ax.grid(alpha=0.3)
    axes[0, 0].legend(fontsize=8, loc="lower left")
    fig.suptitle("The far-range bracket: field against the default blend and two-ray alone (median, 5 to 95% over "
                 f"{len(SEEDS)} seeds).\nShaded: beyond 500 m, where neither model is validated.", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


# --- figures ----------------------------------------------------------------------------------------


def figures(out: Path, real: dict, sims: dict, tabs: dict, set_name: str = "blend") -> None:
    """The set's figures; sims holds that set's runs, keyed (flight, variant)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fd = out / SETS[set_name][2]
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
    fig.suptitle(f"Pulses heard against distance: real, and simulated (median, 5 to 95% over 50 seeds); set '{set_name}'")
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
        sc, drone, inp, base = context(fl, set_name)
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
    jobs = [(sn, f, v) for sn in SETS for f in FLIGHTS for v in VARIANTS]
    t0 = time.time()
    sims = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for sn, fl, var, res in ex.map(simulate_flight, jobs):
            sims[(sn, fl, var)] = res
    print(f"simulated {len(jobs)} set-flight-variants x {len(SEEDS)} seeds in {time.time() - t0:.0f} s with {workers} processes")
    real = {}
    for fl in FLIGHTS:
        sc, drone, inp, _ = context(fl)
        real[fl] = real_stats(fl, sc, drone, inp)
    inputs = read_csv(HERE / "inputs.csv")
    for sn, (_, res_dir, _, _) in SETS.items():
        own = {(fl, var): v for (s2, fl, var), v in sims.items() if s2 == sn}
        tabs = tables(real, own)
        (out / res_dir).mkdir(exist_ok=True)
        for name, rows in tabs.items():
            write_table(out / res_dir / f"{name}.csv", rows)
        (out / res_dir / "summary.txt").write_text(summary_text(tabs, inputs, sn))
        if draw:
            figures(out, real, own, tabs, sn)
    rows = bracket_rows(real, sims)
    write_table(out / SETS["two-ray"][1] / "bracket.csv", rows)
    (out / SETS["two-ray"][1] / "bracket.txt").write_text(bracket_text(rows))
    if draw:
        bracket_figure(out / SETS["two-ray"][2] / "bracket.png", rows)


def check_run_folder(set_name: str = "blend") -> bool:
    """One flight through `python -m uavrt_sim.fast`, then --rerun from its folder; every file the
    same apart from created_utc lines."""
    from uavrt_sim.fast.__main__ import main as fast_main

    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d) / "a", Path(d) / "b"
        fast_main([str(HERE / SETS[set_name][0] / "200ft.yaml"), str(HERE / "poses" / "200ft.csv"), "--out", str(a)])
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
    bad = []
    with tempfile.TemporaryDirectory() as d:
        build(Path(d), draw=False, workers=a.workers)
        for sn, (_, res_dir, _, _) in SETS.items():
            names = sorted(p.name for p in (Path(d) / res_dir).iterdir())
            if sorted(p.name for p in (HERE / res_dir).iterdir() if p.name != "radio_drops.txt") != names:
                bad.append(f"{res_dir}/ (file list)")
            b = [n for n in names if not (HERE / res_dir / n).is_file()
                 or not filecmp.cmp(Path(d) / res_dir / n, HERE / res_dir / n, shallow=False)]
            bad += [f"{res_dir}/{n}" for n in b]
            print(f"{res_dir}/: {'all ' + str(len(names)) + ' tables match' if not b else 'differ: ' + ', '.join(b)}")
    ok = True
    for sn in SETS:
        print(f"run folder of set '{sn}' regenerates byte for byte:")
        ok &= check_run_folder(sn)
    return 0 if ok and not bad else 1


if __name__ == "__main__":
    sys.exit(main())
