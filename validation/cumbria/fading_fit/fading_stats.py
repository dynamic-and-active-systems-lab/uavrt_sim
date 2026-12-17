"""Statistics of the residuals, measured and simulated (task w4-1).

A residual is measured - (predicted + offset) in dB, the offset one constant per tag: the median
of measured - predicted over the tag's pulses in the set (compare.fit_offset_db). The statistics,
each for every tag and for the tags pooled:

- the residual's quantiles at QUANTILES_PCT (numpy.percentile, linear interpolation);
- below10: the fraction of pulses more than 10 dB below the tag's median (the residual is
  centered on each tag's median by the offset, so this is the fraction with residual < -10 dB);
- the semivariogram gamma(h) = (1 / 2 N(h)) sum over pairs (r_i - r_j)^2 (Matheron's classical
  estimator: G. Matheron, "Principles of geostatistics," Economic Geology 58 (1963) 1246;
  N. Cressie, Statistics for Spatial Data, rev. ed., Wiley, 1993, equation 2.4.2), over the pairs
  of pulses of one tag in one flight whose horizontal separation (drone positions) falls in the
  lag bin h, LAG_EDGES_M. Optionally only pairs whose drone heights differ by less than a set amount
  (fit_fading.MAX_PAIR_DH_M). The offset cancels in r_i - r_j.

The simulated residuals come from rf_prop's fading model (contract section 13): fast fading F
(Rician, K-factor k_factor_db) plus shadowing S (Gaussian field, sigma shadowing_sigma_db,
correlation exp(-d / shadowing_corr_distance_m)), both losses in dB at the pulses' own positions,
plus, optionally, independent receiver noise N of a fixed size (fit_fading.hover_noise). The
received signal is the median minus the losses, so the simulated residual is
r = -(F + S + N) - median over the tag's pulses of -(F + S + N): the offset is fitted to the
simulation exactly as to the measurements.

How the simulation is made fast without changing a number. rf_prop.fading.FadingField draws the
fast-fading waves from the stream "fast_fading" and the shadowing waves from "shadowing", the same
draws whatever the values (rf_prop/fading.py, "Random draws"), so for one seed:
- F depends on k_factor_db alone (the scattered field s(x) is the same for every K);
- S is sigma times the field built with sigma = 1, and the correlation distance only rescales the
  same wave numbers (|k_n| = sqrt((1 - u)^-2 - 1) / d_c).
So F is computed once per (seed, K) and the unit shadowing once per (seed, d_c), both through
FadingField itself, and S = sigma * S_1. Simulation.check_decomposition compares that with a
FadingField built with all three values. The semivariogram is a sum of squares of
dF + sigma dS + sigma_n dN over pairs, so it is assembled from pair sums of the six products, each
computed once per K, per d_c or per (K, d_c).
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

QUANTILES_PCT = (2, 5, 10, 25, 50, 75, 90, 95, 98)
LAG_EDGES_M = (0.0, 1.0, 2.0, 5.0, 10.0, 20.0, 40.0, 80.0, 160.0)
BELOW_DB = -10.0
N_LAGS = len(LAG_EDGES_M) - 1
POOLED = "pooled"


def stat_names(group: str) -> list[str]:
    q = [f"{group}:q{p:02d}" for p in QUANTILES_PCT]
    g = [f"{group}:gamma_{LAG_EDGES_M[i]:g}_{LAG_EDGES_M[i + 1]:g}" for i in range(N_LAGS)]
    return q + [f"{group}:below10"] + g


def lag_label(i: int) -> str:
    return f"{LAG_EDGES_M[i]:g} to {LAG_EDGES_M[i + 1]:g} m"


class PulseSet:
    """A set of pulses to compute statistics on: tags, flights, positions, and the pairs for the
    semivariogram (same tag, same flight, separation below the last lag edge), sorted by tag and lag
    bin so a bin's pairs are contiguous."""

    def __init__(self, tag, flight, east_m, north_m, height_m=None, max_dh_m: float | None = None):
        """height_m and max_dh_m: if both given, only pairs whose drone heights differ by less than
        max_dh_m are pairs (fit_fading.MAX_PAIR_DH_M says why)."""
        self.max_dh_m = max_dh_m
        self.tag = np.asarray(tag, dtype=object)
        self.flight = np.asarray(flight, dtype=object)
        self.n = len(self.tag)
        self.tags = sorted(set(self.tag))
        self.groups = self.tags + [POOLED]
        self.members = {t: np.flatnonzero(self.tag == t) for t in self.tags}
        pi, pj, seg = [], [], []
        edges = np.asarray(LAG_EDGES_M)
        for ti, t in enumerate(self.tags):
            for fl in sorted(set(self.flight[self.tag == t])):
                idx = np.flatnonzero((self.tag == t) & (self.flight == fl))
                e, n = east_m[idx], north_m[idx]
                ii, jj = np.triu_indices(len(idx), k=1)
                d = np.hypot(e[ii] - e[jj], n[ii] - n[jj])
                b = np.searchsorted(edges, d, side="right") - 1
                ok = (b >= 0) & (b < N_LAGS)
                if max_dh_m is not None and height_m is not None:
                    h = np.asarray(height_m, float)[idx]
                    ok &= np.abs(h[ii] - h[jj]) < max_dh_m
                pi.append(idx[ii[ok]])
                pj.append(idx[jj[ok]])
                seg.append(ti * N_LAGS + b[ok])
        pi, pj, seg = (np.concatenate(a) for a in (pi, pj, seg))
        order = np.argsort(seg, kind="stable")
        self.pi, self.pj, self.seg = pi[order], pj[order], seg[order]
        self.n_seg = len(self.tags) * N_LAGS
        self.seg_count = np.bincount(self.seg, minlength=self.n_seg).astype(float)
        self.names = [s for g in self.groups for s in stat_names(g)]

    # --- statistics from residual matrices (rows: seeds, or one row for the measurements) ------

    def distribution(self, r: np.ndarray) -> dict[str, np.ndarray]:
        """Quantiles and below10 for every group; r is (rows, n), already centered per tag."""
        out = {}
        for g in self.groups:
            x = r if g == POOLED else r[:, self.members[g]]
            qs = np.percentile(x, QUANTILES_PCT, axis=1)
            for p, v in zip(QUANTILES_PCT, qs):
                out[f"{g}:q{p:02d}"] = v
            out[f"{g}:below10"] = np.mean(x < BELOW_DB, axis=1)
        return out

    def seg_sums(self, a: np.ndarray, b: np.ndarray | None = None, chunk: int = 50) -> np.ndarray:
        """sum over each segment's pairs of (a_i - a_j)(b_i - b_j); a, b are (rows, n). (rows, n_seg)."""
        out = np.zeros((a.shape[0], self.n_seg))
        starts = np.flatnonzero(np.r_[True, np.diff(self.seg) != 0])
        segs = self.seg[starts]
        for i in range(0, a.shape[0], chunk):
            da = a[i:i + chunk, self.pi] - a[i:i + chunk, self.pj]
            prod = da * da if b is None else da * (b[i:i + chunk, self.pi] - b[i:i + chunk, self.pj])
            out[i:i + chunk, segs] = np.add.reduceat(prod, starts, axis=1)
        return out

    def semivariogram(self, sums: np.ndarray) -> dict[str, np.ndarray]:
        """gamma for every group and lag bin from the segment sums of squared differences."""
        out = {}
        pooled_s = np.zeros((sums.shape[0], N_LAGS))
        pooled_n = np.zeros(N_LAGS)
        for ti, t in enumerate(self.tags):
            s = sums[:, ti * N_LAGS:(ti + 1) * N_LAGS]
            n = self.seg_count[ti * N_LAGS:(ti + 1) * N_LAGS]
            pooled_s += s
            pooled_n += n
            with np.errstate(invalid="ignore", divide="ignore"):
                g = s / (2.0 * n)
            for b in range(N_LAGS):
                out[f"{t}:gamma_{LAG_EDGES_M[b]:g}_{LAG_EDGES_M[b + 1]:g}"] = g[:, b]
        with np.errstate(invalid="ignore", divide="ignore"):
            g = pooled_s / (2.0 * pooled_n)
        for b in range(N_LAGS):
            out[f"{POOLED}:gamma_{LAG_EDGES_M[b]:g}_{LAG_EDGES_M[b + 1]:g}"] = g[:, b]
        return out

    def pair_counts(self) -> dict[str, float]:
        out = {}
        for ti, t in enumerate(self.tags):
            for b in range(N_LAGS):
                out[f"{t}:gamma_{LAG_EDGES_M[b]:g}_{LAG_EDGES_M[b + 1]:g}"] = self.seg_count[ti * N_LAGS + b]
        for b in range(N_LAGS):
            out[f"{POOLED}:gamma_{LAG_EDGES_M[b]:g}_{LAG_EDGES_M[b + 1]:g}"] = float(
                sum(self.seg_count[ti * N_LAGS + b] for ti in range(len(self.tags))))
        return out

    def center(self, x: np.ndarray) -> np.ndarray:
        """x minus each tag's median over the set (the per-tag offset); x is (rows, n)."""
        r = np.empty_like(x)
        for t, m in self.members.items():
            r[:, m] = x[:, m] - np.median(x[:, m], axis=1, keepdims=True)
        return r

    def statistics(self, residual: np.ndarray) -> np.ndarray:
        """Every statistic of already-centered residuals r (rows, n), as (rows, len(names))."""
        d = self.distribution(residual)
        d.update(self.semivariogram(self.seg_sums(residual)))
        return np.stack([d[k] for k in self.names], axis=1)


def weighted_statistics(ps: PulseSet, delta: np.ndarray, w: np.ndarray) -> np.ndarray:
    """The measured statistics of a resample that takes pulse i w_i times (block bootstrap).

    delta: measured minus predicted, (n,). The offset is refitted per tag on the resample (the
    median of the repeated values); quantiles and below10 are those of the repeated values; the
    semivariogram counts pair (i, j) w_i w_j times. Pairs of a pulse with its own copy are not
    pairs (they are not in PulseSet's list), so a repeated block adds no zero-lag pairs."""
    w = np.asarray(w, float)
    rep = np.repeat(np.arange(ps.n), w.astype(int))
    r = np.empty(ps.n)
    for t, m in ps.members.items():
        sel = rep[np.isin(rep, m)]
        r[m] = delta[m] - np.median(delta[sel])
    out = {}
    for g in ps.groups:
        idx = rep if g == POOLED else rep[np.isin(rep, ps.members[g])]
        x = r[idx]
        for p, v in zip(QUANTILES_PCT, np.percentile(x, QUANTILES_PCT)):
            out[f"{g}:q{p:02d}"] = v
        out[f"{g}:below10"] = float(np.mean(x < BELOW_DB))
    d2 = (r[ps.pi] - r[ps.pj]) ** 2
    pw = w[ps.pi] * w[ps.pj]
    s = np.bincount(ps.seg, weights=pw * d2, minlength=ps.n_seg)
    c = np.bincount(ps.seg, weights=pw, minlength=ps.n_seg)
    for ti, t in enumerate(ps.tags):
        for b in range(N_LAGS):
            k = ti * N_LAGS + b
            out[f"{t}:gamma_{LAG_EDGES_M[b]:g}_{LAG_EDGES_M[b + 1]:g}"] = s[k] / (2 * c[k]) if c[k] else np.nan
    for b in range(N_LAGS):
        ks = [ti * N_LAGS + b for ti in range(len(ps.tags))]
        cs = c[ks].sum()
        out[f"{POOLED}:gamma_{LAG_EDGES_M[b]:g}_{LAG_EDGES_M[b + 1]:g}"] = s[ks].sum() / (2 * cs) if cs else np.nan
    return np.array([out[k] for k in ps.names])


class Simulation:
    """rf_prop's fading fields at a set of pulses, for many seeds, cached per K and per d_c.

    scenario: the dataset's ScenarioSpec (its transmitters are the tags); tag, lat, lon, amsl: the
    pulses' tags and drone positions (the platform's reported position, contract section 13, as
    the median model uses it); seeds: the scenario seeds. noise: (seeds, n) standard normal draws
    for the receiver noise, scaled by sigma_n in residuals()."""

    def __init__(self, scenario, ps: PulseSet, lat, lon, amsl, seeds, noise_seed: int):
        self.sc = scenario
        self.ps = ps
        self.lat, self.lon, self.amsl = (np.asarray(a, float) for a in (lat, lon, amsl))
        self.seeds = list(seeds)
        # Receiver noise: not part of rf_prop's model, so not from its streams. One generator per
        # seed, from numpy's SeedSequence of (noise_seed, seed).
        self.noise = np.stack([np.random.default_rng([noise_seed, s]).standard_normal(ps.n) for s in self.seeds])
        self._fast: dict[float, np.ndarray] = {}
        self._shadow: dict[float, np.ndarray] = {}
        self._sums: dict = {}

    def _field(self, seed: int, k_db: float, sigma: float, dc: float):
        from rf_prop import fading

        fad = {"enabled": True, "k_factor_db": float(k_db), "shadowing_sigma_db": float(sigma),
               "shadowing_corr_distance_m": float(dc)}
        return fading.FadingField(replace(self.sc, seed=int(seed), fading=fad))

    def fast(self, k_db: float) -> np.ndarray:
        """Fast-fading loss, dB, (seeds, n)."""
        if k_db not in self._fast:
            out = np.zeros((len(self.seeds), self.ps.n))
            for si, s in enumerate(self.seeds):
                f = self._field(s, k_db, 1.0, 10.0)  # the shadowing values do not change F
                for t, m in self.ps.members.items():
                    out[si, m] = f.fast_fading_db(t, self.lat[m], self.lon[m], self.amsl[m])
            self._fast[k_db] = out
        return self._fast[k_db]

    def shadow(self, dc: float) -> np.ndarray:
        """Shadowing loss for sigma = 1 dB, (seeds, n)."""
        if dc not in self._shadow:
            out = np.zeros((len(self.seeds), self.ps.n))
            for si, s in enumerate(self.seeds):
                f = self._field(s, math.inf, 1.0, dc)  # K does not change S
                for t, m in self.ps.members.items():
                    out[si, m] = f.shadowing_db(t, self.lat[m], self.lon[m])
            self._shadow[dc] = out
        return self._shadow[dc]

    def check_decomposition(self, k_db: float, sigma: float, dc: float, seeds=(0, 1)) -> float:
        """Largest difference, dB, between F(K) + sigma S_1(d_c) and a FadingField built with all
        three values, over the pulses, for the given seed indices."""
        worst = 0.0
        F, S = self.fast(k_db), self.shadow(dc)
        for si in seeds:
            f = self._field(self.seeds[si], k_db, sigma, dc)
            for t, m in self.ps.members.items():
                direct = f.fast_fading_db(t, self.lat[m], self.lon[m], self.amsl[m]) + f.shadowing_db(t, self.lat[m], self.lon[m])
                worst = max(worst, float(np.max(np.abs(direct - (F[si, m] + sigma * S[si, m])))))
        return worst

    def residuals(self, k_db: float, sigma: float, dc: float, sigma_n: float) -> np.ndarray:
        """Simulated residuals (seeds, n), each tag centered on its median, as the measured ones."""
        x = -(self.fast(k_db) + sigma * self.shadow(dc) + sigma_n * self.noise)
        return self.ps.center(x)

    def _pair_sums(self, k_db: float, dc: float) -> dict[str, np.ndarray]:
        ps = self.ps
        F, S, Z = self.fast(k_db), self.shadow(dc), self.noise
        key = lambda *a: a  # noqa: E731
        c = self._sums
        if key("FF", k_db) not in c:
            c[key("FF", k_db)] = ps.seg_sums(F)
            c[key("FZ", k_db)] = ps.seg_sums(F, Z)
        if key("SS", dc) not in c:
            c[key("SS", dc)] = ps.seg_sums(S)
            c[key("SZ", dc)] = ps.seg_sums(S, Z)
        if key("ZZ") not in c:
            c[key("ZZ")] = ps.seg_sums(Z)
        if key("FS", k_db, dc) not in c:
            c[key("FS", k_db, dc)] = ps.seg_sums(F, S)
        return {"FF": c[("FF", k_db)], "FZ": c[("FZ", k_db)], "SS": c[("SS", dc)], "SZ": c[("SZ", dc)],
                "ZZ": c[("ZZ",)], "FS": c[("FS", k_db, dc)]}

    def statistics(self, k_db: float, sigma: float, dc: float, sigma_n: float) -> np.ndarray:
        """Every statistic for every seed, (seeds, len(names)). The semivariogram is assembled from
        the cached pair sums: sum (dF + s dS + n dZ)^2 = FF + s^2 SS + n^2 ZZ + 2s FS + 2n FZ + 2sn SZ."""
        ps = self.ps
        d = ps.distribution(self.residuals(k_db, sigma, dc, sigma_n))
        p = self._pair_sums(k_db, dc)
        sums = (p["FF"] + sigma * sigma * p["SS"] + sigma_n * sigma_n * p["ZZ"]
                + 2 * sigma * p["FS"] + 2 * sigma_n * p["FZ"] + 2 * sigma * sigma_n * p["SZ"])
        d.update(ps.semivariogram(sums))
        return np.stack([d[k] for k in ps.names], axis=1)

    def statistics_direct(self, k_db: float, sigma: float, dc: float, sigma_n: float) -> np.ndarray:
        """The same, with the semivariogram from the residuals directly (a check on statistics)."""
        return self.ps.statistics(self.residuals(k_db, sigma, dc, sigma_n))
