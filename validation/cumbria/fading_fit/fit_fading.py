"""Fit rf_prop's fading model (Rician K-factor, shadowing sigma and correlation distance) to the
scatter of the Graythwaite survey residuals; test it on the range line and the found tags (task w4-1).

Run from the repository root (the project installed, `pip install -e .`):

    python validation/cumbria/fading_fit/fit_fading.py --rerun   # link model at every pulse (needs the lidar)
    python validation/cumbria/fading_fit/fit_fading.py           # everything else, from predictions.csv.gz
    python validation/cumbria/fading_fit/fit_fading.py --check   # re-create into a temporary folder,
                                                                 # compare byte for byte
    python validation/cumbria/fading_fit/fit_fading.py --check --rerun   # the same, link model included

Every run also checks the fitted values through a scenario: it loads fading.yaml into the
comparison's scenario, runs link.Link.faded_power at a sample of pulses, and stops if the losses
differ from the fit's own by more than 1e-9 dB. That needs the lidar in the shared data folder.

What is fitted. A residual is measured - (predicted + offset), dB, the predicted value the median
link model as it now stands (no clutter on the path, no cover) and the offset one constant per tag,
the median over the tag's pulses in the set (compare.fit_offset_db). The simulation does the same
with rf_prop's fading losses in place of the measurement (fading_stats.py). The statistics matched
are the residual's quantiles (2 to 98%), the fraction more than 10 dB below the median, and the
semivariogram in eight lag bins (fading_stats.py defines them). The fit set is the pulses of the
three surveys, heard, with the drone at least 6 m above take-off and a predicted signal-to-noise
ratio of at least the detection level (detection_level).

Definitions:
- predicted SNR, dB: predicted power + the tag's offset (over every heard pulse of its kind of flight
  with the drone at least 6 m up) - the median noise density of the tag's heard pulses in that flight.
  The level where pulses start to be missed is a level of this.
- detection level: the lowest predicted SNR at which the share of pulses heard, as a nondecreasing
  function of predicted SNR fitted by isotonic regression (pool-adjacent-violators: M. Ayer et al.,
  Annals of Mathematical Statistics 26 (1955) 641; R. E. Barlow et al., Statistical Inference under
  Order Restrictions, Wiley, 1972, chapter 1), reaches DETECT_SHARE.
- hover noise: the pulse-to-pulse scatter of the measured signal between consecutive pulses of one
  tag with the drone moved less than HOVER_MOVE_M in three dimensions, as a standard deviation of
  one pulse: 1.4826 MAD(difference) / sqrt(2) (Rousseeuw and Croux, JASA 88 (1993) 1273).
- distance between simulated and measured statistics: sum over the statistics used of
  rho((measured - simulated mean) / sd), sd the statistic's seed-to-seed standard deviation at the
  fitted values and rho Huber's loss with c = 1.345 (P. J. Huber, Annals of Mathematical Statistics
  35 (1964) 73; Huber and Ronchetti, Robust Statistics, 2nd ed., Wiley, 2009, section 4.5).
"""

from __future__ import annotations

import argparse
import csv
import filecmp
import logging
import math
import shutil
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fading_data as fdata  # noqa: E402
import fading_stats as fst  # noqa: E402
from fading_data import REPO, compare  # noqa: E402

log = logging.getLogger("cumbria_fading_fit")

PREDICTIONS = HERE / "predictions.csv.gz"
OUTPUTS = ("results.csv", "statistics.csv", "detection.csv", "surface.csv", "bootstrap.csv", "fading.yaml", "summary.txt")
FIGURES = ("detection.png", "fit.png", "surface.png", "heldout.png")
FIT_DATE = "2026-12-16"

# Scenario seeds for the simulation, and the seed of the receiver-noise draws (not rf_prop's).
N_SEEDS = 100
SEEDS = tuple(range(1, N_SEEDS + 1))
NOISE_SEED = 20261216

# "Almost every pulse heard" (brief, item 2): the isotonic share heard reaches this.
DETECT_SHARE = 0.98
DETECT_SHARES_REPORTED = (0.95, 0.98, 0.99)
DETECT_BIN_DB = 2.0

# Pairs for the semivariogram: pulses whose drone heights differ by less than this. During the
# climb after take-off the drone rises over one spot, so pairs at under 5 m horizontal separation
# are mostly pairs at heights tens of meters apart; there the measured residuals differ by much more
# than at the same separation along a leg (summary.txt, "Semivariogram"), which is the median model's
# height dependence near the ground, not fading or shadowing (rf_prop's shadowing does not depend on
# height, contract section 13). The fit uses these level pairs; the brief's all-pairs semivariogram is
# reported and fitted as a variant.
MAX_PAIR_DH_M = 5.0

HOVER_MOVE_M = 0.5  # a quarter wavelength at 150 MHz, rounded (brief, item 4a)
HOVER_INTERVAL_FACTOR = 1.2  # consecutive: no more than this many pulse intervals apart

HUBER_C = 1.345

K_COARSE_DB = (-math.inf, -6.0, -3.0, 0.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, math.inf)
SIGMA_COARSE_DB = tuple(float(s) for s in np.arange(0.0, 10.01, 1.0))
DC_COARSE_M = (1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 14.0, 20.0, 28.0, 40.0, 56.0, 80.0, 113.0, 160.0, 226.0, 320.0)
SIGMA_FINE_STEP_DB = 0.1
K_FINE_STEP_DB = 1.0
DC_FINE_N = 9
PILOT = (0.0, 3.0, 20.0)  # (K, sigma, d_c) for the first weights; the fit iterates from there

# Block bootstrap (Carlstein, Annals of Statistics 14 (1986) 1171; Kunsch, Annals of Statistics
# 17 (1989) 1217): non-overlapping blocks of consecutive pulses of one tag in one flight, each
# spanning at least BLOCK_FACTOR fitted correlation distances of flown path, resampled with
# replacement within the tag and flight.
N_BOOT = 200
BOOT_SEED = 20261216
BLOCK_FACTOR = 3.0

VERIFY_N = 60
# Seeds for the analytic check of the shadowing semivariogram. At lags under 2 m the per-seed value
# is set by the few waves with large wave numbers (the exponential correlation's spectrum has a heavy
# tail), so it is skewed and its mean over N_SEEDS seeds converges slowly; the check is also run
# with this many.
ANALYTIC_SEEDS = 2000

QUANTITY_LABEL = {"k_factor_db": "K-factor (dB)", "shadowing_sigma_db": "shadowing sigma (dB)",
                  "shadowing_corr_distance_m": "correlation distance (m)"}


# --- data ------------------------------------------------------------------------------------------


class Context:
    """The pulses, their offsets, predicted SNR, east and north, and each dataset's scenario."""

    def __init__(self, predictions: Path):
        from rf_prop import geometry
        from rf_prop.types import GeoPoint

        self.P = P = fdata.Pulses(predictions)
        self.scenario = {key: fdata.scenario_for(key, path) for key, _, path, _ in fdata.DATASETS}
        fit_heard = P.heard & P.fitted
        self.offset = {}
        for key in sorted({(d, k, t) for d, k, t in zip(P.dataset, P.kind, P.tag)}):
            s = fit_heard & (P.dataset == key[0]) & (P.kind == key[1]) & (P.tag == key[2])
            self.offset[key] = compare.fit_offset_db(P.measured_dbm_per_hz[s], P.power_dbm[s])
        noise = {}
        for key in sorted({(f, t) for f, t in zip(P.flight_id, P.tag)}):
            s = P.heard & (P.flight_id == key[0]) & (P.tag == key[1])
            noise[key] = float(np.median(P.noise_dbm_per_hz[s]))
        self.noise_med = noise
        off = np.array([self.offset[(d, k, t)] for d, k, t in zip(P.dataset, P.kind, P.tag)])
        nz = np.array([noise[(f, t)] for f, t in zip(P.flight_id, P.tag)])
        self.psnr = P.power_dbm + off - nz
        self.delta = P.measured_dbm_per_hz - P.power_dbm
        self.east = np.full(P.n, np.nan)
        self.north = np.full(P.n, np.nan)
        for key, sc in self.scenario.items():
            s = P.dataset == key
            ref = sc.site.reference
            e, n, _ = geometry.geodetic_to_enu(P.lat_deg[s], P.lon_deg[s], np.zeros(s.sum()), GeoPoint(ref.lat_deg, ref.lon_deg, 0.0))
            self.east[s], self.north[s] = e, n

    def mask(self, dataset, kind=None, tag=None, without_flight=None, heard=True, level=None):
        P = self.P
        s = P.fitted & (P.dataset == dataset)
        if heard:
            s &= P.heard
        if kind is not None:
            s &= P.kind == kind
        if tag is not None:
            s &= P.tag == tag
        if without_flight is not None:
            s &= P.flight_id != without_flight
        if level is not None:
            s &= self.psnr >= level
        return s


class FitSet:
    """Measured statistics and the simulation for one set of pulses."""

    def __init__(self, ctx: Context, name: str, mask: np.ndarray, dataset: str, all_pairs: bool = False):
        P = ctx.P
        self.name, self.dataset = name, dataset
        self.idx = np.flatnonzero(mask)
        i = self.idx
        self.ps = fst.PulseSet(P.tag[i], P.flight_id[i], ctx.east[i], ctx.north[i], P.above_takeoff_m[i],
                               None if all_pairs else MAX_PAIR_DH_M)
        self.delta = ctx.delta[i]
        self.residual = self.ps.center(self.delta[None, :])[0]
        self.measured = self.ps.statistics(self.residual[None, :])[0]
        self.sim = fst.Simulation(ctx.scenario[dataset], self.ps, P.lat_deg[i], P.lon_deg[i], P.amsl_m[i], SEEDS, NOISE_SEED)
        self.time = P.utc_unix_s[i]
        self.flight = P.flight_id[i]
        self.tag = P.tag[i]
        self.ps_east, self.ps_north = ctx.east[i], ctx.north[i]

    @property
    def names(self):
        return self.ps.names


# --- detection level -------------------------------------------------------------------------------


def isotonic_increasing(y: np.ndarray) -> np.ndarray:
    """Least-squares nondecreasing fit to y (already ordered by x), by pool-adjacent-violators."""
    vals, wts, lens = [], [], []
    for v in np.asarray(y, float):
        vals.append(v)
        wts.append(1.0)
        lens.append(1)
        while len(vals) > 1 and vals[-2] > vals[-1]:
            w = wts[-2] + wts[-1]
            v2 = (vals[-2] * wts[-2] + vals[-1] * wts[-1]) / w
            n2 = lens[-2] + lens[-1]
            vals[-2:], wts[-2:], lens[-2:] = [v2], [w], [n2]
    return np.repeat(vals, lens)


def detection_groups(ctx: Context) -> dict[str, np.ndarray]:
    """Pulses (heard and missed, drone at least 6 m up) whose predicted SNR is trusted: the surveys and
    the range line, both tags, and tag B on the long-range flight. Tag A on the long-range flight is left
    out: it was heard in one airborne second in ten, so its own offset, fitted on the few strongest
    pulses, is biased upward (validation report, section 15)."""
    out = {}
    for kind, tag in (("survey", "A"), ("survey", "B"), ("range_line", "A"), ("range_line", "B"), ("long_range", "B")):
        out[f"{kind} {tag}"] = ctx.mask("cumbria", kind, tag, heard=False)
    return out


def detection_level(ctx: Context):
    groups = detection_groups(ctx)
    pool = np.zeros(ctx.P.n, bool)
    for m in groups.values():
        pool |= m
    x = ctx.psnr[pool]
    y = ctx.P.heard[pool].astype(float)
    order = np.argsort(x, kind="stable")
    xs, iso = x[order], isotonic_increasing(y[order])
    levels = {}
    for share in DETECT_SHARES_REPORTED:
        hit = np.flatnonzero(iso >= share)
        levels[share] = float(xs[hit[0]]) if hit.size else math.nan
    # Table: 2 dB bins of predicted SNR, per group and pooled.
    every = np.isfinite(ctx.psnr) & ctx.P.fitted
    lo = math.floor(np.min(ctx.psnr[every]) / DETECT_BIN_DB) * DETECT_BIN_DB
    hi = math.ceil(np.max(ctx.psnr[every]) / DETECT_BIN_DB) * DETECT_BIN_DB
    edges = np.arange(lo, hi + DETECT_BIN_DB / 2, DETECT_BIN_DB)
    rows = []
    # The found tags too, for comparison only (not in the pooled curve or the level): another
    # receiver setup at Ponui (validation report, section 18), and one tag each.
    shown = {f"found {t}": ctx.mask(key, tag=t, heard=False) for key, t in (("ponui", "ch19"), ("ponui", "mauri"), ("collar", "hazel"))}
    for name, m in list(groups.items()) + [("pooled", pool)] + list(shown.items()):
        b = np.digitize(ctx.psnr[m], edges) - 1
        hrd = ctx.P.heard[m]
        for k in range(len(edges) - 1):
            s = b == k
            if not s.any():
                continue
            row = {"group": name, "psnr_lo_db": edges[k], "psnr_hi_db": edges[k + 1], "expected": int(s.sum()),
                   "heard": int(hrd[s].sum()), "share_heard": float(hrd[s].mean())}
            if name == "pooled":
                inb = (xs >= edges[k]) & (xs < edges[k + 1])
                row["isotonic_share"] = float(iso[inb].mean())
            rows.append(row)
    return levels, rows, (xs, iso), groups


# --- the fit -----------------------------------------------------------------------------------------


def huber(z: np.ndarray) -> np.ndarray:
    a = np.abs(z)
    return np.where(a <= HUBER_C, 0.5 * z * z, HUBER_C * (a - 0.5 * HUBER_C))


def stat_index(names, group="pooled", kinds=("q", "below10", "gamma")) -> np.ndarray:
    """Indices of the statistics used in a distance: the group's quantiles but the median (zero by
    construction), below10 and the semivariogram bins, as chosen by kinds."""
    out = []
    for i, n in enumerate(names):
        g, s = n.split(":")
        if g != group or s == "q50":
            continue
        if (s.startswith("q") and "q" in kinds) or (s == "below10" and "below10" in kinds) or (s.startswith("gamma") and "gamma" in kinds):
            out.append(i)
    return np.array(out)


class Fit:
    """Grid search for (K, sigma, d_c), weighted by the seed-to-seed scatter at the fitted values."""

    def __init__(self, fs: FitSet, sigma_n: float, use: np.ndarray | None = None, label: str = ""):
        self.fs, self.sigma_n, self.label = fs, sigma_n, label
        self.use = stat_index(fs.names) if use is None else use
        self.points: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}
        self.coarse: list[tuple] = []

    def eval(self, k, s, dc):
        key = (float(k), round(float(s), 6), float(dc))
        if key not in self.points:
            a = self.fs.sim.statistics(key[0], key[1], key[2], self.sigma_n)
            self.points[key] = (a.mean(axis=0), a.std(axis=0, ddof=1))
        return self.points[key]

    def matrix(self):
        keys = list(self.points)
        M = np.stack([self.points[k][0] for k in keys])
        return keys, M

    def distances(self, measured, sd, use=None, keys_M=None):
        use = self.use if use is None else use
        keys, M = keys_M or self.matrix()
        z = (measured[use] - M[:, use]) / sd[use]
        return keys, huber(z).sum(axis=1)

    def _grid(self, ks, ss, dcs):
        for k in ks:
            for dc in dcs:
                for s in ss:
                    self.eval(k, s, dc)

    def _refine_axes(self, best):
        k, s, dc = best
        ki = K_COARSE_DB.index(k) if k in K_COARSE_DB else int(np.argmin([abs(k - c) if math.isfinite(c) else 1e9 for c in K_COARSE_DB]))
        nb = K_COARSE_DB[max(ki - 1, 0):ki + 2]
        fin = [v for v in nb if math.isfinite(v)]
        ks = set(nb)
        if len(fin) >= 1:
            lo_k, hi_k = min(fin), max(fin)
            if -math.inf in nb:
                lo_k -= 4.0 * K_FINE_STEP_DB  # toward Rayleigh
            ks |= set(np.round(np.arange(lo_k, hi_k + 1e-9, K_FINE_STEP_DB), 3))
        ks = sorted(float(v) for v in ks if v <= 30.0 or v == math.inf)
        ss = np.round(np.arange(max(0.0, s - 1.0), s + 1.0 + 1e-9, SIGMA_FINE_STEP_DB), 3)
        di = int(np.argmin(np.abs(np.log(np.array(DC_COARSE_M)) - math.log(dc))))
        dlo, dhi = DC_COARSE_M[max(di - 1, 0)], DC_COARSE_M[min(di + 1, len(DC_COARSE_M) - 1)]
        dcs = sorted({float(f"{v:.3g}") for v in np.geomspace(dlo, dhi, DC_FINE_N)} | {dc})
        return ks, ss, dcs

    def search(self, sd):
        self._grid(K_COARSE_DB, SIGMA_COARSE_DB, DC_COARSE_M)
        if not self.coarse:
            self.coarse = list(self.points)
        keys, D = self.distances(self.fs.measured, sd)
        best = keys[int(np.argmin(D))]
        self._grid(*self._refine_axes(best))
        keys, D = self.distances(self.fs.measured, sd)
        return keys[int(np.argmin(D))]

    def run(self, sd=None, max_iter=5, start=PILOT):
        """Fit; the weights are the seed-to-seed scatter at the current best, iterated to a fixed point
        (or given, and then not iterated). start: where the first weights are taken."""
        fixed = sd is not None
        self.converged = fixed
        best = tuple(float(v) for v in start)
        if sd is None:
            sd = self.eval(*best)[1]
        self.iterations = 0
        self.history = [best]
        for _ in range(max_iter):
            self.iterations += 1
            new = self.search(sd)
            self.history.append(new)
            if fixed:
                best = new
                break
            new_sd = self.eval(*new)[1]
            done = new == best
            self.converged = done
            best, sd = new, new_sd
            if done:
                break
        self.best, self.sd = best, sd
        keys, D = self.distances(self.fs.measured, sd)
        self.D = float(D[keys.index(best)])
        mean = self.points[best][0]
        with np.errstate(invalid="ignore", divide="ignore"):
            self.z = np.where(sd > 0, (self.fs.measured - mean) / sd, np.nan)
        return best

    def best_over_points(self, use, measured=None):
        """The best grid point for another choice of statistics (or measured values), with this fit's
        weights and the points it evaluated."""
        keys, D = self.distances(self.fs.measured if measured is None else measured, self.sd, use=use)
        i = int(np.argmin(D))
        return keys[i], float(D[i])


def profile(fit: Fit, which: int, keys, D):
    """The smallest distance at each value of one parameter, over the coarse grid."""
    vals = {}
    coarse = set(fit.coarse)
    for k, d in zip(keys, D):
        if k not in coarse:
            continue
        v = k[which]
        vals[v] = min(vals.get(v, math.inf), d)
    return sorted(vals.items())


# --- uncertainty -------------------------------------------------------------------------------------


def blocks(fs: FitSet, length_m: float) -> list[np.ndarray]:
    """Non-overlapping blocks of consecutive pulses (time order) of one tag in one flight, each closed
    once it spans at least length_m of flown horizontal path; the last block of a tag and flight joins
    the one before it if it is shorter. Returns, per tag and flight, a list of index arrays."""
    out = []
    e, n = fs.ps_east, fs.ps_north
    for t in sorted(set(fs.tag)):
        for fl in sorted(set(fs.flight)):
            idx = np.flatnonzero((fs.tag == t) & (fs.flight == fl))
            if idx.size == 0:
                continue
            idx = idx[np.argsort(fs.time[idx], kind="stable")]
            step = np.r_[0.0, np.hypot(np.diff(e[idx]), np.diff(n[idx]))]
            cur, path, bl = [], 0.0, []
            for j, st in zip(idx, step):
                if cur:
                    path += st
                cur.append(j)
                if path >= length_m:
                    bl.append(np.array(cur))
                    cur, path = [], 0.0
            if cur:
                if bl:
                    bl[-1] = np.r_[bl[-1], cur]
                else:
                    bl.append(np.array(cur))
            out.append(bl)
    return out


def bootstrap(fit: Fit, length_m: float):
    """Refit on N_BOOT block resamples. Only the measured statistics are recomputed; the simulated
    means and the weights stay those of the full set, and each replicate's best is taken over every grid
    point the full fit evaluated (the simulated statistics' expectation depends on how the pulses are
    spaced, which block resampling keeps, not on which pulses are drawn)."""
    fs = fit.fs
    bl = blocks(fs, length_m)
    rng = np.random.default_rng(BOOT_SEED)
    keys_M = fit.matrix()
    reps = []
    for _ in range(N_BOOT):
        w = np.zeros(fs.ps.n)
        for b in bl:
            for j in rng.integers(0, len(b), len(b)):
                w[b[j]] += 1
        m = fst.weighted_statistics(fs.ps, fs.delta, w)
        keys, D = fit.distances(m, fit.sd, keys_M=keys_M)
        reps.append(keys[int(np.argmin(D))])
    n_blocks = sum(len(b) for b in bl)
    return np.array(reps), n_blocks


def spread_of(values) -> dict:
    """Quantiles of fitted values (inverted-CDF quantiles, so an infinite K is a value, not a NaN)."""
    v = np.sort(np.asarray(values, float))
    q = lambda p: float(np.quantile(v, p, method="inverted_cdf"))  # noqa: E731
    return {"p2.5": q(0.025), "p16": q(0.16), "p50": q(0.5), "p84": q(0.84), "p97.5": q(0.975)}


# --- analytic check --------------------------------------------------------------------------------


def analytic_shadow_semivariogram(fs: FitSet, sigma: float, dc: float, n_seeds: int = N_SEEDS):
    """Pooled shadowing-only semivariogram per lag bin: from rf_prop's ensemble covariance
    (fading.shadowing_covariance_db2: sigma^2 exp(-d/d_c)), gamma = sigma^2 mean over the bin's pairs
    of (1 - exp(-d_ij / d_c)); and the same from the simulation's shadowing alone (mean over seeds,
    with its standard error)."""
    from rf_prop import fading

    P_lat, P_lon = fs.sim.lat, fs.sim.lon
    ps = fs.ps
    one_minus = np.zeros(len(ps.pi))
    local = np.zeros(ps.n, int)
    # Pairs are within one tag and flight; each pair's covariance comes from its group's matrix.
    tag_flight = np.array([f"{t}|{f}" for t, f in zip(ps.tag, ps.flight)], dtype=object)
    for key in sorted(set(tag_flight)):
        members = np.flatnonzero(tag_flight == key)
        local[members] = np.arange(len(members))
        cov = fading.shadowing_covariance_db2(sigma, dc, P_lat[members], P_lon[members])
        sel = tag_flight[ps.pi] == key
        one_minus[sel] = sigma * sigma - cov[local[ps.pi[sel]], local[ps.pj[sel]]]
    b = ps.seg % fst.N_LAGS
    analytic = np.array([one_minus[b == k].mean() for k in range(fst.N_LAGS)])
    sim_ = fs.sim if n_seeds == N_SEEDS else fst.Simulation(fs.sim.sc, ps, fs.sim.lat, fs.sim.lon, fs.sim.amsl,
                                                         range(1, n_seeds + 1), NOISE_SEED)
    S = sim_.shadow(dc) * sigma
    sums = ps.seg_sums(S)
    per = np.zeros((S.shape[0], fst.N_LAGS))
    cnt = np.zeros(fst.N_LAGS)
    for ti in range(len(ps.tags)):
        per += sums[:, ti * fst.N_LAGS:(ti + 1) * fst.N_LAGS]
        cnt += ps.seg_count[ti * fst.N_LAGS:(ti + 1) * fst.N_LAGS]
    sim = per / (2 * cnt)
    return analytic, sim.mean(axis=0), sim.std(axis=0, ddof=1) / math.sqrt(sim.shape[0])


# --- hover noise --------------------------------------------------------------------------------------


def hover_pairs(ctx: Context) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Consecutive heard pulses of one tag in one flight (surveys and range line, drone at least 6 m up),
    no more than HOVER_INTERVAL_FACTOR pulse intervals apart, with the drone moved less than
    HOVER_MOVE_M in three dimensions. Returns the two pulses' indices and the move, m."""
    P = ctx.P
    I, J, M = [], [], []
    base = P.heard & P.fitted & (P.dataset == "cumbria") & np.isin(P.kind, ["survey", "range_line"])
    for fl in sorted(set(P.flight_id[base])):
        for t in sorted(set(P.tag[base])):
            idx = np.flatnonzero(base & (P.flight_id == fl) & (P.tag == t))
            if idx.size < 2:
                continue
            idx = idx[np.argsort(P.utc_unix_s[idx], kind="stable")]
            dt = np.diff(P.utc_unix_s[idx])
            interval = float(np.median(dt))
            move = np.sqrt(np.diff(ctx.east[idx]) ** 2 + np.diff(ctx.north[idx]) ** 2 + np.diff(P.above_takeoff_m[idx]) ** 2)
            ok = (dt <= HOVER_INTERVAL_FACTOR * interval) & (move < HOVER_MOVE_M)
            I.append(idx[:-1][ok])
            J.append(idx[1:][ok])
            M.append(move[ok])
    return np.concatenate(I), np.concatenate(J), np.concatenate(M)


def robust_sd(x: np.ndarray) -> float:
    """1.4826 MAD, the standard deviation of a normal distribution with the same MAD."""
    x = np.asarray(x, float)
    return 1.4826 * float(np.median(np.abs(x - np.median(x))))


def hover_noise(ctx: Context) -> dict:
    I, J, M = hover_pairs(ctx)
    # Differences of measured minus predicted, so the median model's own change between the two pulses
    # (up to 1.6 dB where the drone's attitude changed, max_abs_model_change_db) is taken out.
    d = ctx.delta[J] - ctx.delta[I]
    dpred = ctx.P.power_dbm[J] - ctx.P.power_dbm[I]
    out = {"pairs": int(len(d)), "sigma_n_db": robust_sd(d) / math.sqrt(2.0),
           "rms_sigma_n_db": float(np.sqrt(np.mean(d * d) / 2.0)),
           "median_move_m": float(np.median(M)), "max_abs_model_change_db": float(np.max(np.abs(dpred)))}
    for kind in ("survey", "range_line"):
        s = ctx.P.kind[I] == kind
        out[f"pairs_{kind}"] = int(s.sum())
        out[f"sigma_n_db_{kind}"] = robust_sd(d[s]) / math.sqrt(2.0) if s.sum() > 2 else math.nan
    out["I"], out["J"] = I, J
    return out


def hover_model_scatter(ctx: Context, hv: dict, best) -> dict:
    """The fitted model's own pulse-to-pulse change over the hover pairs (no receiver noise): how much
    of the measured hover scatter fading and shadowing already give over moves under HOVER_MOVE_M."""
    P = ctx.P
    idx = np.unique(np.r_[hv["I"], hv["J"]])
    pos = {g: k for k, g in enumerate(idx)}
    ps = fst.PulseSet(P.tag[idx], P.flight_id[idx], ctx.east[idx], ctx.north[idx])
    sim = fst.Simulation(ctx.scenario["cumbria"], ps, P.lat_deg[idx], P.lon_deg[idx], P.amsl_m[idx], SEEDS, NOISE_SEED)
    k, s, dc = best
    L = sim.fast(k) + s * sim.shadow(dc)
    a = np.array([pos[i] for i in hv["I"]])
    b = np.array([pos[j] for j in hv["J"]])
    d = L[:, b] - L[:, a]
    per_seed = np.array([robust_sd(row) / math.sqrt(2.0) for row in d])
    return {"model_sigma_db_mean": float(per_seed.mean()), "model_sigma_db_sd": float(per_seed.std(ddof=1))}


# --- held-out sets and extra statistics ------------------------------------------------------------


EXTRA = ("mad_db", "p10_p90_db", "off10")


def extra_statistics(ps: fst.PulseSet, r: np.ndarray) -> dict[str, np.ndarray]:
    """MAD, 10th-to-90th percentile width and the fraction more than 10 dB off either way (the report's
    "spread" and "more than 10 dB off"), per group, for residuals r (rows, n)."""
    out = {}
    for g in ps.groups:
        x = r if g == fst.POOLED else r[:, ps.members[g]]
        med = np.median(x, axis=1, keepdims=True)
        out[f"{g}:mad_db"] = np.median(np.abs(x - med), axis=1)
        p10, p90 = np.percentile(x, [10, 90], axis=1)
        out[f"{g}:p10_p90_db"] = p90 - p10
        out[f"{g}:off10"] = np.mean(np.abs(x) > 10.0, axis=1)
    return out


def compare_set(fs: FitSet, best, sigma_n, set_name: str | None = None) -> list[dict]:
    """Measured against simulated statistics for one set at the given values: rows for statistics.csv."""
    k, s, dc = best
    sims = fs.sim.statistics(k, s, dc, sigma_n)
    simr = fs.sim.residuals(k, s, dc, sigma_n)
    ex_sim = extra_statistics(fs.ps, simr)
    ex_meas = extra_statistics(fs.ps, fs.residual[None, :])
    counts = fs.ps.pair_counts()
    rows = []
    names = fs.names + [f"{g}:{e}" for g in fs.ps.groups for e in EXTRA]
    for i, name in enumerate(names):
        if i < len(fs.names):
            m, a = fs.measured[i], sims[:, i]
        else:
            m, a = float(ex_meas[name][0]), ex_sim[name]
        g, stat = name.split(":")
        mean, sd = float(a.mean()), float(a.std(ddof=1))
        n = int((fs.ps.tag == g).sum()) if g != fst.POOLED else fs.ps.n
        rows.append({"set": set_name or fs.name, "group": g, "statistic": stat, "pulses": n,
                     "pairs": int(counts[name]) if name in counts else "",
                     "measured": float(m), "simulated_mean": mean, "simulated_sd": sd,
                     "z": (float(m) - mean) / sd if sd > 0 else ""})
    return rows


# --- outputs -------------------------------------------------------------------------------------------


def _fmt(v):
    if isinstance(v, (bool, np.bool_)):
        return "true" if v else "false"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    if isinstance(v, (float, np.floating)):
        v = float(v)
        if math.isnan(v):
            return ""
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return f"{v:.6g}"
    return str(v)


def write_csv(path: Path, rows: list[dict]) -> None:
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k, "")) for k in keys})


def k_text(k: float) -> str:
    if k == -math.inf:
        return "-inf (Rayleigh)"
    if k == math.inf:
        return "inf (no fast fading)"
    return f"{k:g} dB"


def k_yaml(k: float) -> str:
    return "-.inf" if k == -math.inf else ".inf" if k == math.inf else f"{k:g}"


def write_fading_yaml(path: Path, best, level_db: float, n_pulses: int) -> None:
    k, s, dc = best
    path.write_text(
        "# Fitted by task w4-1 (validation/cumbria/fading_fit/fit_fading.py) on " + FIT_DATE + " to the residuals of\n"
        f"# the median link model (no clutter on the path, no cover) at {n_pulses} pulses of the three Graythwaite\n"
        f"# surveys of 2025-11-21, those with predicted SNR at least {level_db:.1f} dB (above it {DETECT_SHARE:.0%} of pulses\n"
        "# were heard). Upper bounds: the residuals also hold the tags' direction-dependent loss, the antenna's\n"
        "# null and tag position error, which the fit cannot separate from fading and shadowing.\n"
        "fading:\n"
        "  enabled: true\n"
        f"  k_factor_db: {k_yaml(k)}\n"
        f"  shadowing_sigma_db: {s:g}\n"
        f"  shadowing_corr_distance_m: {dc:g}\n")


def verify_through_scenario(ctx: Context, fs: FitSet, fading_yaml: Path) -> float:
    """Load fading.yaml into the comparison's scenario (seed SEEDS[0]), run link.Link.faded_power at
    VERIFY_N pulses of the fit set and return the largest difference, dB, between its shadowing plus
    fading and the fit's own (fast fading plus sigma times the unit shadowing, seed SEEDS[0])."""
    from rf_prop import link
    from rf_prop.types import Attitude, GeoPoint
    from uavrt_sim.models import scenario as scn

    d = yaml.safe_load(compare.SCENARIO_PATH.read_text())
    d["site"] = str((compare.SCENARIO_PATH.parent / d["site"]).resolve())
    d["seed"] = SEEDS[0]
    d["fading"] = yaml.safe_load(fading_yaml.read_text())["fading"]
    d.setdefault("propagation", {})["path_clutter"] = False
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "scenario.yaml"
        p.write_text(yaml.safe_dump(d))
        sc = scn.load_scenario(p)
    lk = link.Link(sc)
    tags = {t.id: t for t in sc.tags}
    f = sc.fading
    k, s, dc = float(f["k_factor_db"]), float(f["shadowing_sigma_db"]), float(f["shadowing_corr_distance_m"])
    own = fs.sim.fast(k)[0] + s * fs.sim.shadow(dc)[0]
    P = ctx.P
    pick = np.linspace(0, fs.ps.n - 1, VERIFY_N).astype(int)
    worst = 0.0
    for j in pick:
        i = fs.idx[j]
        r = lk.faded_power(tags[P.tag[i]], GeoPoint(P.lat_deg[i], P.lon_deg[i], P.amsl_m[i]),
                           Attitude(P.roll_deg[i], P.pitch_deg[i], P.yaw_deg[i]))
        worst = max(worst, abs(r.shadowing_db + r.fading_db - own[j]))
    return worst


# --- the whole run -------------------------------------------------------------------------------------


def residual_rows(ctx: Context, name: str, mask: np.ndarray) -> list[dict]:
    """The report's spread (compare.spread) per tag for a set, offsets refitted on the set."""
    rows = []
    P = ctx.P
    for t in sorted(set(P.tag[mask])):
        s = mask & (P.tag == t)
        off = compare.fit_offset_db(P.measured_dbm_per_hz[s], P.power_dbm[s])
        r = ctx.delta[s] - off
        sp = compare.spread(r)
        rows.append({"section": "residuals", "set": name, "group": t, "offset_db": off, **sp,
                     "sigma_eq_db": 1.4826 * sp["mad_db"], "off10": float(np.mean(np.abs(r) > 10.0)),
                     "below10": float(np.mean(r < -10.0))})
    return rows


def fit_row(name: str, fit: Fit, note: str, best=None, D=None) -> dict:
    k, s, dc = fit.best if best is None else best
    note += (f"; weights converged in {fit.iterations} passes" if fit.converged
             else f"; weights not converged after {fit.iterations} passes")
    return {"section": "fit", "set": name, "k_factor_db": k, "shadowing_sigma_db": s,
            "shadowing_corr_distance_m": dc, "distance": fit.D if D is None else D,
            "statistics_used": len(fit.use), "pulses": fit.fs.ps.n, "note": note}


def build(out: Path, predictions: Path, verify: bool) -> dict:
    t0 = time.time()
    (out / "figures").mkdir(parents=True, exist_ok=True)
    ctx = Context(predictions)
    results: list[dict] = []
    stat_rows: list[dict] = []
    R: dict = {}

    # Item 1: residuals as the report gives them.
    sets1 = {"surveys, every fitted pulse": ctx.mask("cumbria", "survey")}
    # Item 2: the detection level.
    levels, det_rows, iso, groups = detection_level(ctx)
    L = levels[DETECT_SHARE]
    R["levels"], R["level"] = levels, L
    for g, m in list(groups.items()):
        results.append({"section": "detection", "set": g, "expected": int(m.sum()), "heard": int((m & ctx.P.heard).sum()),
                        "missed_above_level": int((m & ~ctx.P.heard & (ctx.psnr >= L)).sum()),
                        "expected_above_level": int((m & (ctx.psnr >= L)).sum())})
    for share, lv in levels.items():
        results.append({"section": "detection", "set": f"level at {share:.0%} heard", "level_db": lv})
    main_mask = ctx.mask("cumbria", "survey", level=L)
    all_mask = ctx.mask("cumbria", "survey")
    sets1[f"surveys, predicted SNR >= {L:.1f} dB"] = main_mask
    sets1["range line, every fitted pulse"] = ctx.mask("cumbria", "range_line")
    for key, tag in (("ponui", "ch19"), ("ponui", "mauri"), ("collar", "hazel")):
        sets1[f"{tag}, every fitted pulse"] = ctx.mask(key, tag=tag)
    for name, m in sets1.items():
        results += residual_rows(ctx, name, m)
    log.info("detection level %.2f dB; fit set %d of %d pulses", L, main_mask.sum(), all_mask.sum())

    # Item 4a: hover noise.
    hv = hover_noise(ctx)
    sigma_n = round(hv["sigma_n_db"], 2)
    R["hover"], R["sigma_n"] = hv, sigma_n
    results.append({"section": "hover", "set": "surveys and range line", **{k: v for k, v in hv.items() if k not in ("I", "J")},
                    "sigma_n_used_db": sigma_n})

    # Item 5: the main fit.
    main = FitSet(ctx, "fit: surveys above the detection level", main_mask, "cumbria")
    fit = Fit(main, sigma_n)
    best = fit.run()
    R["best"] = best
    log.info("main fit %s, distance %.2f, %d points, %.0f s", best, fit.D, len(fit.points), time.time() - t0)
    results.append(fit_row("main", fit, f"level pairs (|dh| < {MAX_PAIR_DH_M:g} m), hover noise {sigma_n:g} dB; passes "
                           + " -> ".join(f"({k_text(h[0])}, {h[1]:g} dB, {h[2]:g} m)" for h in fit.history[1:])))
    dec = main.sim.check_decomposition(*best)
    direct = main.sim.statistics_direct(*best, sigma_n)
    assembled = main.sim.statistics(*best, sigma_n)
    R["checks"] = {"decomposition_db": dec, "semivariogram_assembly": float(np.nanmax(np.abs(direct - assembled)))}

    # Variants (items 2, 4a, 3).
    variants = {}
    fs_all = FitSet(ctx, "surveys, every fitted pulse", all_mask, "cumbria")
    variants["all_pulses"] = (Fit(fs_all, sigma_n), "every fitted survey pulse, missed pulses not allowed for")
    fs_pairs = FitSet(ctx, "surveys above the level, all pairs", main_mask, "cumbria", all_pairs=True)
    variants["all_pairs"] = (Fit(fs_pairs, sigma_n), "semivariogram over all pairs, whatever their height difference (the brief's definition)")
    variants["no_hover_noise"] = (Fit(main, 0.0), "no receiver noise in the simulation")
    for fl in sorted(set(ctx.P.flight_id[main_mask])):
        fs_l = FitSet(ctx, f"without {fl}", ctx.mask("cumbria", "survey", level=L, without_flight=fl), "cumbria")
        variants[f"without_{fl.removeprefix('cumbria-2025-11-21-')}"] = (Fit(fs_l, sigma_n), f"leave one flight out: {fl} left out")
    for name, (f, note) in variants.items():
        f.run(start=best)
        results.append(fit_row(name, f, note))
        log.info("variant %s: %s (%.0f s)", name, f.best, time.time() - t0)
    R["variants"] = {k: v[0] for k, v in variants.items()}

    # Choices of statistics, over the main fit's grid points and weights (items 5 and 7).
    for name, use, note in (
            ("tag_A", stat_index(main.names, "A"), "tag A's statistics only"),
            ("tag_B", stat_index(main.names, "B"), "tag B's statistics only"),
            ("distribution_only", stat_index(main.names, kinds=("q", "below10")), "quantiles and below10 only"),
            ("semivariogram_only", stat_index(main.names, kinds=("gamma",)), "semivariogram only"),
            ("tail_and_5_40m", np.array([main.names.index(n) for n in ("pooled:q02", "pooled:q05", "pooled:below10",
                                                                       "pooled:gamma_5_10", "pooled:gamma_10_20", "pooled:gamma_20_40")]),
             "low tail (2%, 5%, below10) and semivariogram at 5 to 40 m only")):
        b, D = fit.best_over_points(use)
        results.append({"section": "fit", "set": name, "k_factor_db": b[0], "shadowing_sigma_db": b[1],
                        "shadowing_corr_distance_m": b[2], "distance": D, "statistics_used": len(use),
                        "pulses": main.ps.n, "note": note + "; main fit's grid and weights"})
        R[name] = b
        if name in ("distribution_only", "semivariogram_only", "tail_and_5_40m"):
            stat_rows += compare_set(main, b, sigma_n, f"fit set at the {name.replace('_', ' ')} best")

    # Uncertainty: leave one flight out, and block bootstrap.
    lofo = {k: v[0].best for k, v in variants.items() if k.startswith("without_")}
    R["lofo"] = lofo
    for q, label in enumerate(("k_factor_db", "shadowing_sigma_db", "shadowing_corr_distance_m")):
        vals = np.array([b[q] for b in lofo.values()])
        row = {"section": "uncertainty", "set": "leave one flight out", "quantity": label,
               "fitted": best[q], "min": vals.min(), "max": vals.max()}
        x = np.log(vals) if q == 2 else vals
        if np.all(np.isfinite(x)):
            n = len(x)
            se = math.sqrt((n - 1) / n * np.sum((x - x.mean()) ** 2))  # jackknife (Efron and Tibshirani 1993, eq. 11.5)
            row["jackknife_se"] = se
            row["jackknife_se_unit"] = "factor" if q == 2 else "dB"
            if q == 2:
                row["jackknife_se"] = math.exp(se)
        results.append(row)
    block_m = BLOCK_FACTOR * best[2]
    reps, n_blocks = bootstrap(fit, block_m)
    R["boot"], R["block_m"], R["n_blocks"] = reps, block_m, n_blocks
    for q, label in enumerate(("k_factor_db", "shadowing_sigma_db", "shadowing_corr_distance_m")):
        sp = spread_of(reps[:, q])
        row = {"section": "uncertainty", "set": f"block bootstrap ({N_BOOT} resamples, blocks of {block_m:.0f} m)",
               "quantity": label, "fitted": best[q], **sp}
        results.append(row)
    log.info("uncertainty done (%.0f s)", time.time() - t0)

    # Statistics at the fit: measured, simulated mean and seed-to-seed scatter.
    stat_rows += compare_set(main, best, sigma_n)
    stat_rows += compare_set(fs_pairs, best, sigma_n)
    stat_rows += compare_set(fs_all, best, sigma_n)

    # Analytic check on the shadowing part of the semivariogram (item 7).
    an, sm, se = analytic_shadow_semivariogram(main, best[1], best[2])
    _, sm2, se2 = analytic_shadow_semivariogram(main, best[1], best[2], ANALYTIC_SEEDS)
    R["analytic"] = (an, sm, se, sm2, se2)
    for b in range(fst.N_LAGS):
        results.append({"section": "analytic_check", "set": fst.lag_label(b), "analytic_db2": an[b],
                        "simulated_db2": sm[b], "simulated_se_db2": se[b], "difference_in_se": (sm[b] - an[b]) / se[b] if se[b] > 0 else "",
                        f"simulated_{ANALYTIC_SEEDS}_seeds_db2": sm2[b], f"simulated_{ANALYTIC_SEEDS}_seeds_se_db2": se2[b]})

    # Item 6: held out.
    held = {}
    for name, key, kind, tag in (("range line", "cumbria", "range_line", None), ("Ponui ch19", "ponui", None, "ch19"),
                                 ("Ponui mauri", "ponui", None, "mauri"), ("collar hazel", "collar", None, "hazel")):
        for cut in ("above level", "every pulse"):
            m = ctx.mask(key, kind, tag, level=L if cut == "above level" else None)
            fs_h = FitSet(ctx, f"held out: {name}, {cut}", m, key)
            stat_rows += compare_set(fs_h, best, sigma_n)
            held[(name, cut)] = fs_h
    R["held"] = held
    log.info("held-out sets done (%.0f s)", time.time() - t0)

    # The model's own scatter over the hover pairs.
    hm = hover_model_scatter(ctx, hv, best)
    R["hover_model"] = hm
    results.append({"section": "hover", "set": "fitted model at the hover pairs, no receiver noise", **hm})

    for k, v in R["checks"].items():
        results.append({"section": "check", "set": k, "max_difference": v})

    write_fading_yaml(out / "fading.yaml", best, L, main.ps.n)
    if verify:
        worst = verify_through_scenario(ctx, main, out / "fading.yaml")
        R["verify"] = worst
        results.append({"section": "check", "set": "fading.yaml through link.Link.faded_power", "max_difference": worst})
        if worst > 1e-9:
            raise SystemExit(f"fading.yaml through the scenario differs from the fit by {worst} dB")

    write_csv(out / "results.csv", results)
    write_csv(out / "statistics.csv", stat_rows)
    write_csv(out / "detection.csv", det_rows)
    keys, D = fit.distances(main.measured, fit.sd)
    write_csv(out / "surface.csv", [{"k_factor_db": k[0], "shadowing_sigma_db": k[1], "shadowing_corr_distance_m": k[2],
                                     "distance": d, "coarse_grid": k in set(fit.coarse)} for k, d in sorted(zip(keys, D))])
    write_csv(out / "bootstrap.csv", [{"resample": i, "k_factor_db": r[0], "shadowing_sigma_db": r[1],
                                       "shadowing_corr_distance_m": r[2]} for i, r in enumerate(reps)])
    R.update(ctx=ctx, main=main, fit=fit, fs_all=fs_all, fs_pairs=fs_pairs, det_rows=det_rows, iso=iso,
             results=results, stat_rows=stat_rows)
    write_summary(out / "summary.txt", R)
    import fading_figures

    fading_figures.write_all(out / "figures", R)
    log.info("done (%.0f s)", time.time() - t0)
    return R


def _stat(rows, set_name, group, stat):
    for r in rows:
        if r["set"] == set_name and r["group"] == group and r["statistic"] == stat:
            return r
    raise KeyError((set_name, group, stat))


def write_summary(path: Path, R: dict) -> None:
    res, srows = R["results"], R["stat_rows"]
    k, s, dc = R["best"]
    main, fit = R["main"], R["fit"]
    lines = [
        "Fading and shadowing fitted to the Graythwaite survey residuals (task w4-1).",
        "Written by validation/cumbria/fading_fit/fit_fading.py; every number here is in results.csv, statistics.csv,",
        "detection.csv, surface.csv or bootstrap.csv.",
        "",
        f"Fitted values: k_factor_db {k_text(k)}, shadowing_sigma_db {s:g} dB, shadowing_corr_distance_m {dc:g} m,",
        f"on {main.ps.n} survey pulses with predicted SNR >= {R['level']:.1f} dB and {R['sigma_n']:g} dB of independent",
        "receiver noise in the simulation. Upper bounds on fading and shadowing: the residuals also hold everything",
        "else the median model misses (tag B's direction-dependent loss, the antenna's shallow null, tag position).",
        "",
        "1. Residuals: measured - (predicted + offset), one offset per tag (the median over the set).",
        f"   {'set':44s} tag     n   offset   MAD  1.4826MAD  10-90%   RMS  |r|>10  r<-10",
    ]
    for r in res:
        if r["section"] == "residuals":
            lines.append(f"   {r['set']:44s} {r['group']:5s} {r['n']:5d} {r['offset_db']:7.1f} {r['mad_db']:5.2f} {r['sigma_eq_db']:9.2f}"
                         f" {r['p10_p90_db']:7.1f} {r['rms_db']:5.1f} {r['off10']:6.1%} {r['below10']:6.1%}")
    lines += ["", "2. Detection level (predicted SNR, dB, where the isotonic share heard reaches the share):"]
    lines.append("   " + ", ".join(f"{sh:.0%}: {lv:.1f} dB" for sh, lv in R["levels"].items()))
    for r in res:
        if r["section"] == "detection" and "expected" in r:
            lines.append(f"   {r['set']:16s} expected {r['expected']:5d}, heard {r['heard']:5d}; above the level "
                         f"{r['expected_above_level']:5d} expected, {r['missed_above_level']} missed")
    lines += ["", "4a. Hover noise (consecutive pulses, drone moved < 0.5 m):"]
    hv, hm = R["hover"], R["hover_model"]
    lines.append(f"   {hv['pairs']} pairs (surveys {hv['pairs_survey']}, range line {hv['pairs_range_line']}); per pulse "
                 f"{hv['sigma_n_db']:.2f} dB (1.4826 MAD / sqrt 2), {hv['rms_sigma_n_db']:.2f} dB (RMS / sqrt 2); "
                 f"surveys {hv['sigma_n_db_survey']:.2f}, range line {hv['sigma_n_db_range_line']:.2f} dB.")
    lines.append(f"   The fitted model alone gives {hm['model_sigma_db_mean']:.2f} dB (seed-to-seed sd {hm['model_sigma_db_sd']:.2f}) "
                 f"over the same pairs. Used in the simulation: {R['sigma_n']:g} dB.")
    lines += ["", "5. Fits (distance: sum of Huber losses of the z-scores; z = (measured - simulated mean) / seed-to-seed sd):"]
    for r in res:
        if r["section"] == "fit":
            lines.append(f"   {r['set']:22s} K {k_text(r['k_factor_db']):22s} sigma {r['shadowing_sigma_db']:4.1f} dB  "
                         f"d_c {r['shadowing_corr_distance_m']:6.1f} m  distance {r['distance']:6.2f} "
                         f"({r['statistics_used']} statistics, {r['pulses']} pulses)  {r['note']}")
    lines += ["", "   Uncertainty:"]
    for r in res:
        if r["section"] == "uncertainty":
            if "min" in r:
                extra = f", jackknife SE {r['jackknife_se']:.3g}{' (factor)' if r.get('jackknife_se_unit') == 'factor' else ' dB'}" if "jackknife_se" in r else ""
                lines.append(f"   {r['set']:58s} {r['quantity']:26s} {_fmt(r['min'])} to {_fmt(r['max'])}{extra}")
            else:
                lines.append(f"   {r['set']:58s} {r['quantity']:26s} 2.5/16/50/84/97.5%: "
                             + " / ".join(_fmt(r[p]) for p in ("p2.5", "p16", "p50", "p84", "p97.5")))
    lines += ["", f"   Statistics at the fit (pooled; measured, simulated mean, seed-to-seed sd, z; {N_SEEDS} seeds):"]
    for r in srows:
        if r["set"] == main.name and r["group"] == "pooled":
            z = "" if r["z"] == "" else f"{r['z']:6.2f}"
            lines.append(f"   {r['statistic']:16s} {r['measured']:9.3f} {r['simulated_mean']:9.3f} {r['simulated_sd']:7.3f} {z}")
    lines += ["", "6. Held out (the fitted values, each tag's own offset):",
              "   set                                        pulses  MAD meas/sim   10-90% meas/sim   |r|>10 meas/sim   r<-10 meas/sim"]
    for (name, cut), fs_h in R["held"].items():
        g = "pooled"
        a, b, c, d = (_stat(srows, fs_h.name, g, st) for st in ("mad_db", "p10_p90_db", "off10", "below10"))
        lines.append(f"   {name + ', ' + cut:42s} {a['pulses']:6d}  {a['measured']:4.1f} / {a['simulated_mean']:4.1f}"
                     f"       {b['measured']:5.1f} / {b['simulated_mean']:5.1f}      {c['measured']:5.1%} / {c['simulated_mean']:5.1%}"
                     f"     {d['measured']:5.1%} / {d['simulated_mean']:5.1%}")
    lines += ["", "7. Adequacy: z-scores (pooled) of the low tail and the semivariogram at each fit's best values:"]
    keys = ("q02", "q05", "below10", "gamma_1_2", "gamma_5_10", "gamma_10_20", "gamma_20_40", "gamma_80_160")
    lines.append(f"   {'':40s}" + "".join(f"{k:>13s}" for k in keys))
    for set_name in [main.name] + [f"fit set at the {n.replace('_', ' ')} best" for n in ("distribution_only", "semivariogram_only", "tail_and_5_40m")]:
        zs = [_stat(srows, set_name, "pooled", k)["z"] for k in keys]
        label = "main fit" if set_name == main.name else set_name.removeprefix("fit set at the ")
        lines.append(f"   {label:40s}" + "".join(f"{z:13.2f}" for z in zs))
    lines += ["", "   Shadowing part of the simulated semivariogram against rf_prop's analytic covariance (pooled, dB^2):"]
    for r in res:
        if r["section"] == "analytic_check":
            lines.append(f"   {r['set']:12s} analytic {r['analytic_db2']:7.3f}  simulated {r['simulated_db2']:7.3f} "
                         f"(standard error {r['simulated_se_db2']:.3f}, difference {r['difference_in_se']:+.2f} SE); "
                         f"{ANALYTIC_SEEDS} seeds: {r[f'simulated_{ANALYTIC_SEEDS}_seeds_db2']:7.3f} "
                         f"(ratio to analytic {r[f'simulated_{ANALYTIC_SEEDS}_seeds_db2'] / r['analytic_db2']:.3f})")
    lines += ["", "Checks:"]
    for r in res:
        if r["section"] == "check":
            lines.append(f"   {r['set']}: largest difference {r['max_difference']:.3g}")
    path.write_text("\n".join(lines) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rerun", action="store_true", help="run the link model at every heard and missed pulse first")
    ap.add_argument("--check", action="store_true", help="re-create into a temporary folder and compare byte for byte")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.check:
        tmp = Path(tempfile.mkdtemp(prefix="fading_fit_check_"))
        try:
            pred = tmp / PREDICTIONS.name
            if args.rerun:
                fdata.rerun_predictions(pred)
            else:
                shutil.copy(PREDICTIONS, pred)
            build(tmp, pred, verify=True)
            names = OUTPUTS + ((PREDICTIONS.name,) if args.rerun else ())
            bad = [n for n in names if not filecmp.cmp(tmp / n, HERE / n, shallow=False)]
        finally:
            shutil.rmtree(tmp)
        if bad:
            print("DIFFERENT: " + ", ".join(bad))
            return 1
        print("All files re-created byte for byte" + (" (link model rerun)." if args.rerun else "."))
        return 0
    if args.rerun:
        fdata.rerun_predictions(PREDICTIONS)
    build(HERE, PREDICTIONS, verify=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
