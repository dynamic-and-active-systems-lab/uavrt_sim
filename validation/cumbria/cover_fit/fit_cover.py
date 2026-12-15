"""Fit the loss in the cover over each Graythwaite tag (ITU-R P.833-10) on the surveys; test it
on the range line (task w2-6).

The cover loss is ITU-R P.833-10 (09/2021) equation (1), A_m [1 - exp(-d gamma / A_m)], with d
the length of the straight path from the tag to the drone antenna inside the cover
(models/cover.py; docs/INTERFACES.md section 6, rule 9). It is subtracted from the link model's
received power and depends on nothing but the elevation angle of the drone seen from the tag and
the cover's numbers. So the link model is run once per scenario variant with no cover, and each
candidate cover is applied to those predictions through models/cover.cover_loss_db, the same
function link.Link calls. The script then checks that claim: it loads cover.yaml into the
scenario (TagSpec.cover), runs link.Link at every pulse, and compares (verify_through_scenario).

Run from the repository root, with the Graythwaite lidar in the shared data folder:

    python validation/cumbria/cover_fit/fit_cover.py --rerun   # link model at every pulse (minutes)
    python validation/cumbria/cover_fit/fit_cover.py           # fits and outputs from predictions.csv.gz
    python validation/cumbria/cover_fit/fit_cover.py --check   # re-create into a temporary folder
                                                                # and compare byte for byte
    python validation/cumbria/cover_fit/fit_cover.py --check --rerun   # the same, link model included

Writes, next to this file: predictions.csv.gz (the link model with no cover, three variants),
results.csv (every model, tag, variant and flight kind: parameters and residual statistics),
angle_bins.csv (median residual by angle), b_minus_a.csv (tag B minus tag A by angle),
steep_by_side.csv (steep pulses north and south of each tag), tag_b_moves.csv (tag B moved),
cross_validation.csv (shape fitted on two surveys, tested on the third), cover.yaml (the fitted
cover per tag, for a scenario), canopy.csv (canopy height estimates at the tags), summary.txt and
figures/residual_vs_angle.png. The figure is re-created but not compared by --check (PNG bytes
depend on the matplotlib version and fonts).

Definitions (the same as validation/cumbria/comparison/compare.py, whose functions are reused):
measured density = snr_db + noise_dbm_per_hz; offset = median of measured minus predicted over a
tag's fitted pulses; residual = measured - (predicted + offset); MAD = median absolute deviation
about the median; angle = the elevation of the drone seen from the tag, which is minus the
link model's elevation_at_drone_deg (positive with the drone above).
"""

from __future__ import annotations

import argparse
import csv
import filecmp
import gzip
import io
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
REPO = HERE.parents[2]
COMPARISON = HERE.parent / "comparison"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(COMPARISON))

import compare  # noqa: E402  (validation/cumbria/comparison/compare.py)
from rf_prop import cover, geometry, link  # noqa: E402
from uavrt_sim.models import scenario as scn  # noqa: E402
from rf_prop.types import Attitude, GeoPoint  # noqa: E402

log = logging.getLogger("cumbria_cover_fit")

PREDICTIONS = HERE / "predictions.csv.gz"
OUTPUTS = ("results.csv", "angle_bins.csv", "b_minus_a.csv", "steep_by_side.csv", "tag_b_moves.csv", "cover.yaml", "canopy.csv", "cross_validation.csv",
           "summary.txt")

# Link-model variants (brief, item 4). Each changes one thing from the baseline: the comparison's
# scenario with the site's clutter off the path (docs/INTERFACES.md section 6, rule 3) and no cover.
VARIANTS = (
    ("baseline", "hanging half-wave dipole, tag horizontally polarized"),
    ("isotropic_rx", "drone antenna isotropic"),
    ("vertical_pol", "tag polarization vertical"),
)
KINDS = ("survey", "range_line")

# Angle bins (degrees above the tag's horizontal), the same as the comparison's depression-angle
# bins: over these distances the drone's depression angle and the tag's elevation angle are equal.
ANGLE_BINS_DEG = compare.ANGLE_BINS_DEG

# Canopy height used to express the fitted cover. Only gamma (canopy height - tag height) can be
# fitted (see fit_p833); the height itself comes from GLO-30 minus the lidar ground (canopy.csv).
# Rounded to the meter: the estimate is no better than that.
CANOPY_RADIUS_M = 10.0  # median of GLO-30 minus lidar within this distance of the tag

# P.833-10 Table 1 gives gamma only at 105.9 MHz and up; its equation (2) gives A_m. Fit bounds,
# wide enough not to bind except where the data push a parameter to a limit (reported if so).
GAMMA_BOUNDS_DB_PER_M = (1e-4, 20.0)
A_M_BOUNDS_DB = (0.0, 80.0)
EXTENT_BOUNDS_M = (0.1, 2000.0)
LINEAR_SLOPE_BOUNDS_DB_PER_DEG = (-2.0, 2.0)

# Pulses are correlated in time (fading, the drone's attitude), so the uncertainty of a MAD
# difference is estimated by resampling blocks of this many consecutive pulses of one tag
# (moving-block bootstrap: Kunsch, Annals of Statistics 17 (1989) 1217).
BOOT_BLOCK = 20
BOOT_N = 2000
BOOT_SEED = 20261207


# --- data and the link model --------------------------------------------------------------------


def base_scenario() -> scn.ScenarioSpec:
    """The comparison's scenario with clutter off the path and no cover: the brief's baseline."""
    sc = scn.load_scenario(compare.SCENARIO_PATH)
    return replace(sc, propagation=replace(sc.propagation, path_clutter=False),
                   transmitters=tuple(replace(t, cover=None) for t in sc.tags))


def variant_scenario(base: scn.ScenarioSpec, name: str) -> scn.ScenarioSpec:
    if name == "baseline":
        return base
    if name == "isotropic_rx":
        return replace(base, receiver=replace(base.receiver, antenna=replace(base.receiver.antenna, pattern="isotropic")))
    if name == "vertical_pol":
        return replace(base, transmitters=tuple(replace(t, polarization="vertical") for t in base.tags))
    raise ValueError(name)


def load_all_pulses():
    pulses = compare.load_pulses(kinds=KINDS)
    flights = compare.load_flights()
    kind = np.array([flights[f].get("kind", "survey") for f in pulses.flight_id])
    return pulses, flights, kind


def rerun_predictions(path: Path) -> None:
    """link.Link at every survey and range-line pulse, for each variant, with no cover."""
    pulses, flights, kind = load_all_pulses()
    base = base_scenario()
    cols: dict[str, np.ndarray] = {}
    dem = None
    for name, _ in VARIANTS:
        t0 = time.time()
        sc = variant_scenario(base, name)
        lk = link.Link(sc, dem=dem)
        dem = lk.dem
        amsl, _ = compare.drone_amsl_m(lk.dem, flights, pulses)
        tags = {t.id: t for t in sc.tags}
        p = np.full(len(pulses), np.nan)
        el = np.full(len(pulses), np.nan)
        dist = np.full(len(pulses), np.nan)
        for i in range(len(pulses)):
            drone = GeoPoint(float(pulses.lat_deg[i]), float(pulses.lon_deg[i]), float(amsl[i]))
            att = Attitude(float(pulses.roll_deg[i]), float(pulses.pitch_deg[i]), float(pulses.yaw_deg[i]))
            r = lk.received_power(tags[pulses.tag[i]], drone, att)
            p[i], el[i], dist[i] = r.received_power_dbm, r.elevation_at_rx_deg, r.ground_distance_m
        cols[f"{name}__power_dbm"] = p
        if name == "baseline":
            cols["elevation_at_drone_deg"], cols["ground_distance_m"], cols["drone_amsl_m"] = el, dist, amsl
        log.info("link model, %s: %.0f s", name, time.time() - t0)
    rows = []
    for i in range(len(pulses)):
        r = {"flight_id": pulses.flight_id[i], "utc_time": pulses.utc_time[i], "tag": pulses.tag[i], "kind": kind[i]}
        for k, v in cols.items():
            r[k] = repr(float(v[i]))  # full precision, so the fits re-create exactly
        rows.append(r)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    # mtime=0: the same predictions give the same bytes.
    with open(path, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
        g.write(buf.getvalue().encode())


class Data:
    def __init__(self, predictions: Path):
        self.pulses, self.flights, self.kind = load_all_pulses()
        with gzip.open(predictions, "rt") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != len(self.pulses):
            raise SystemExit(f"{predictions} has {len(rows)} rows, the pulses {len(self.pulses)}: run with --rerun")
        for i, r in enumerate(rows):
            if r["tag"] != self.pulses.tag[i] or r["utc_time"] != self.pulses.utc_time[i]:
                raise SystemExit(f"{predictions} row {i} is not the same pulse: run with --rerun")
        col = lambda k: np.array([float(r[k]) for r in rows])  # noqa: E731
        self.power = {name: col(f"{name}__power_dbm") for name, _ in VARIANTS}
        self.angle_deg = -col("elevation_at_drone_deg")  # the drone seen from the tag
        self.distance_m = col("ground_distance_m")
        self.measured = self.pulses.measured_dbm_per_hz
        self.in_fit = self.pulses.above_takeoff_m >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M

    def sel(self, tag: str, kind: str) -> np.ndarray:
        return self.in_fit & (self.pulses.tag == tag) & (self.kind == kind)


# --- canopy height at the tags ------------------------------------------------------------------


def canopy_estimates(sc: scn.ScenarioSpec) -> list[dict]:
    """GLO-30 (a radar surface model: treetops in forest) minus the lidar's bare ground, at each tag
    and around it, and at the take-off points (open grass, where the difference is the two
    models' disagreement, not vegetation). The lidar ground here is the Environment Agency's
    composite DTM; no lidar surface model (DSM) was available for this task."""
    from rf_prop import terrain

    dem_l = terrain.Dem.from_site(sc.site, ["ea_lidar_dtm_1m"])
    dem_g = terrain.Dem.from_site(sc.site, ["glo30"])
    rows = []

    def diff(lat, lon):
        return float(dem_g.elevation_amsl_m(lat, lon) - dem_l.elevation_amsl_m(lat, lon))

    for t in sc.tags:
        o = GeoPoint(t.position.lat_deg, t.position.lon_deg, 0.0)
        for radius_m in (0.0, 10.0, 20.0, 30.0):
            vals = []
            for de in np.arange(-radius_m, radius_m + 1e-9, 2.0):
                for dn in np.arange(-radius_m, radius_m + 1e-9, 2.0):
                    if de * de + dn * dn <= radius_m * radius_m + 1e-9:
                        lat, lon, _ = geometry.enu_to_geodetic(de, dn, 0.0, o)
                        vals.append(diff(float(lat), float(lon)))
            v = np.array(vals)
            rows.append({"where": f"tag {t.id}", "radius_m": radius_m, "n": v.size, "median_m": float(np.median(v)),
                         "min_m": float(v.min()), "max_m": float(v.max())})
    for fid, fl in compare.load_flights().items():
        if fl.get("kind", "survey") in KINDS:
            tp = fl["takeoff_point"]
            d = diff(tp["lat_deg"], tp["lon_deg"])
            rows.append({"where": f"take-off {fid.removeprefix('cumbria-2025-11-21-')}", "radius_m": 0.0, "n": 1,
                         "median_m": d, "min_m": d, "max_m": d})
    return rows


def canopy_height_m(canopy_rows: list[dict], tag: str) -> float:
    r = next(r for r in canopy_rows if r["where"] == f"tag {tag}" and r["radius_m"] == CANOPY_RADIUS_M)
    return float(round(r["median_m"]))


# --- the models ---------------------------------------------------------------------------------


def cover_loss(spec: scn.TagCoverSpec, tag: scn.TagSpec, angle_deg: np.ndarray) -> np.ndarray:
    """The link model's own cover loss (models/cover.py), toward the drone at angle_deg."""
    return np.asarray(cover.cover_loss_db(spec, tag.frequency_hz, tag.height_agl_m, angle_deg), float)


def robust_scale_db(r: np.ndarray) -> float:
    """1.4826 MAD: the standard deviation of a normal distribution with this MAD
    (Rousseeuw and Croux, JASA 88 (1993) 1273, section 1)."""
    r = r[np.isfinite(r)]
    return 1.4826 * float(np.median(np.abs(r - np.median(r))))


def robust_fit(fun, x0s, bounds, f_scale):
    """scipy least_squares with the soft-L1 loss, rho(z) = 2 (sqrt(1 + z) - 1), from several
    starting points; the best cost wins. Soft-L1 keeps the deep fades (a long tail of negative
    residuals) from pulling the fit, as the median does for the offset."""
    from scipy.optimize import least_squares

    best = None
    lo, hi = bounds
    for x0 in x0s:
        x0 = np.clip(np.asarray(x0, float), np.asarray(lo) + 1e-9, np.asarray(hi) - 1e-9)
        r = least_squares(fun, x0, bounds=bounds, loss="soft_l1", f_scale=f_scale, x_scale="jac",
                          xtol=1e-12, ftol=1e-12, gtol=1e-12, max_nfev=20000)
        if best is None or r.cost < best.cost - 1e-9:
            best = r
    return best


class Model:
    """One way of predicting each tag's angle dependence. fit() sets self.params[tag] from the
    survey pulses; loss() gives the extra loss at each angle (dB, positive = weaker)."""

    name = ""
    description = ""
    n_shape = 0  # numbers per tag besides the offset

    def __init__(self):
        self.params: dict[str, dict] = {}

    def fit(self, tag: scn.TagSpec, angle_deg, measured, power, canopy_m):
        pass

    def loss(self, tag: scn.TagSpec, angle_deg) -> np.ndarray:
        return np.zeros(np.shape(angle_deg))

    def cover_spec(self, tag: scn.TagSpec):
        return None


class NoCover(Model):
    name = "no_cover"
    description = "baseline: the link model with no cover, offset only"


class P833Default(Model):
    name = "p833_default"
    description = "P.833-10 with its defaults; only canopy_height_m set (GLO-30 minus lidar)"

    def fit(self, tag, angle_deg, measured, power, canopy_m):
        self.params[tag.id] = {"canopy_height_m": canopy_m}

    def cover_spec(self, tag):
        return scn.TagCoverSpec(canopy_height_m=self.params[tag.id]["canopy_height_m"])

    def loss(self, tag, angle_deg):
        return cover_loss(self.cover_spec(tag), tag, angle_deg)


class P833Fit(Model):
    """P.833-10 equation (1) with gamma and A_m fitted (and the extent, if with_extent).

    The loss depends on gamma and the canopy height only through gamma (canopy - tag height):
    d gamma = min(gamma (h_c - h_t) / sin e, gamma x / cos e). So the canopy height cannot be
    fitted separately from gamma; it is fixed at the GLO-30 estimate and gamma fitted. Any other
    height gives the same loss with gamma scaled by (estimate - h_t) / (height - h_t);
    check_degeneracy confirms it numerically."""

    def __init__(self, with_extent: bool, fixed_a_m: bool = False):
        super().__init__()
        self.with_extent = with_extent
        self.fixed_a_m = fixed_a_m
        if fixed_a_m:
            self.name = "p833_fit_am_default"
            self.description = "P.833-10 fitted: gamma and extent; A_m from P.833-10 equation (2)"
        else:
            self.name = "p833_fit_extent" if with_extent else "p833_fit"
            self.description = ("P.833-10 fitted: gamma, A_m and extent" if with_extent
                                else "P.833-10 fitted: gamma and A_m, extent unlimited")
        self.n_shape = 1 + (0 if fixed_a_m else 1) + (1 if with_extent else 0)

    def _names(self):
        return (["specific_attenuation_db_per_m"] + ([] if self.fixed_a_m else ["max_attenuation_db"])
                + (["extent_m"] if self.with_extent else []))

    def fit(self, tag, angle_deg, measured, power, canopy_m):
        ok = np.isfinite(power)
        a, m, p = angle_deg[ok], measured[ok], power[ok]
        scale = robust_scale_db(m - p)
        names = self._names()
        a_m_default = cover.default_max_attenuation_db(tag.frequency_hz)

        def spec_of(x):
            q = dict(zip(names, (float(v) for v in x)))
            return scn.TagCoverSpec(canopy_height_m=canopy_m, specific_attenuation_db_per_m=q["specific_attenuation_db_per_m"],
                                    max_attenuation_db=q.get("max_attenuation_db", a_m_default), extent_m=q.get("extent_m"))

        def fun(x):
            return m - (p - cover_loss(spec_of(x[:-1]), tag, a) + x[-1])

        bounds = {"specific_attenuation_db_per_m": GAMMA_BOUNDS_DB_PER_M, "max_attenuation_db": A_M_BOUNDS_DB,
                  "extent_m": EXTENT_BOUNDS_M}
        lo = [bounds[k][0] for k in names] + [-200.0]
        hi = [bounds[k][1] for k in names] + [200.0]
        c0 = float(np.median(m - p))
        starts = []
        for g in (0.01, 0.04, 0.2, 1.0):
            for am in ((a_m_default,) if self.fixed_a_m else (3.0, 12.0, 30.0)):
                for x in ((3.0, 15.0, 60.0) if self.with_extent else (None,)):
                    starts.append([g] + ([] if self.fixed_a_m else [am]) + ([x] if x is not None else []) + [c0 - am / 2])
        r = robust_fit(fun, starts, (lo, hi), scale)
        spec = spec_of(r.x[:-1])
        self.params[tag.id] = {"canopy_height_m": canopy_m, "specific_attenuation_db_per_m": spec.specific_attenuation_db_per_m,
                               "max_attenuation_db": spec.max_attenuation_db, "extent_m": spec.extent_m}
        at = [k for k, v, l, h in zip(names, r.x[:-1], lo, hi) if min(v - l, h - v) <= 1e-6 * max(1.0, abs(h))]
        self.params[tag.id]["at_bound"] = "+".join(at)

    def cover_spec(self, tag):
        q = self.params[tag.id]
        return scn.TagCoverSpec(canopy_height_m=q["canopy_height_m"], specific_attenuation_db_per_m=q["specific_attenuation_db_per_m"],
                                max_attenuation_db=q["max_attenuation_db"], extent_m=q["extent_m"])

    def loss(self, tag, angle_deg):
        return cover_loss(self.cover_spec(tag), tag, angle_deg)


class LinearAngle(Model):
    """The brief's simpler alternative: a loss linear in the angle, slope_db_per_deg * angle_deg,
    plus a constant that the offset absorbs (two numbers per tag with the offset)."""

    name = "linear_angle"
    description = "loss linear in the angle: slope fitted (plus the offset)"
    n_shape = 1

    def fit(self, tag, angle_deg, measured, power, canopy_m):
        ok = np.isfinite(power)
        a, m, p = angle_deg[ok], measured[ok], power[ok]
        scale = robust_scale_db(m - p)

        def fun(x):
            return m - (p - x[0] * a + x[1])

        c0 = float(np.median(m - p))
        r = robust_fit(fun, [[0.0, c0], [-0.2, c0], [0.2, c0]],
                       ([LINEAR_SLOPE_BOUNDS_DB_PER_DEG[0], -200.0], [LINEAR_SLOPE_BOUNDS_DB_PER_DEG[1], 200.0]), scale)
        self.params[tag.id] = {"slope_db_per_deg": float(r.x[0])}

    def loss(self, tag, angle_deg):
        return self.params[tag.id]["slope_db_per_deg"] * np.asarray(angle_deg, float)


def make_models() -> list[Model]:
    return [NoCover(), P833Default(), P833Fit(False), P833Fit(True), P833Fit(True, fixed_a_m=True), LinearAngle()]


# --- statistics ---------------------------------------------------------------------------------


def residuals(d: Data, model: Model, tag: scn.TagSpec, variant: str, sel: np.ndarray) -> tuple[float, np.ndarray]:
    """Offset (median, as compare.fit_offset_db) and residuals for the pulses in sel."""
    pred = d.power[variant][sel] - model.loss(tag, d.angle_deg[sel])
    off = compare.fit_offset_db(d.measured[sel], pred)
    return off, d.measured[sel] - (pred + off)


def angle_range_db(angle_deg, resid, min_n=10) -> float:
    """Largest minus smallest median residual among angle bins with at least min_n pulses: how
    much angle dependence is left (the comparison's angle_offset_range_db)."""
    meds = []
    for lo, hi in zip(ANGLE_BINS_DEG[:-1], ANGLE_BINS_DEG[1:]):
        s = (angle_deg >= lo) & (angle_deg < hi) & np.isfinite(resid)
        if s.sum() >= min_n:
            meds.append(float(np.median(resid[s])))
    return max(meds) - min(meds) if meds else float("nan")


def mad(r: np.ndarray) -> float:
    r = r[np.isfinite(r)]
    return float(np.median(np.abs(r - np.median(r))))


def block_bootstrap_mad_diff(r_new: np.ndarray, r_old: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    """5th and 95th percentiles of MAD(r_new) - MAD(r_old) over moving-block resamples of the same
    pulses (paired: one resample serves both). Each model's offset is refitted on the resample, as
    MAD is taken about the median."""
    n = len(r_new)
    nb = math.ceil(n / BOOT_BLOCK)
    starts_max = max(n - BOOT_BLOCK, 0) + 1
    diffs = np.empty(BOOT_N)
    for b in range(BOOT_N):
        st = rng.integers(0, starts_max, nb)
        idx = (st[:, None] + np.arange(BOOT_BLOCK)[None, :]).ravel()[:n]
        idx = idx[idx < n]
        diffs[b] = mad(r_new[idx]) - mad(r_old[idx])
    return float(np.percentile(diffs, 5)), float(np.percentile(diffs, 95))


# --- the analysis -------------------------------------------------------------------------------


def analyze(d: Data, sc: scn.ScenarioSpec, canopy_rows: list[dict]):
    tags = {t.id: t for t in sc.tags}
    canopy = {t: canopy_height_m(canopy_rows, t) for t in tags}
    results, bins, fitted = [], [], {}
    rng = np.random.default_rng(BOOT_SEED)
    for variant, vdesc in VARIANTS:
        models = make_models()
        fitted[variant] = models
        base_resid = {}
        for m in models:
            for t, tag in tags.items():
                s = d.sel(t, "survey")
                m.fit(tag, d.angle_deg[s], d.measured[s], d.power[variant][s], canopy[t])
            for t, tag in tags.items():
                for kind in KINDS:
                    s = d.sel(t, kind)
                    off, r = residuals(d, m, tag, variant, s)
                    st = compare.spread(r)
                    key = (t, kind)
                    if m.name == "no_cover":
                        base_resid[key] = r
                    lo95 = hi95 = float("nan")
                    if m.name != "no_cover":
                        lo95, hi95 = block_bootstrap_mad_diff(r, base_resid[key], rng)
                    q = m.params.get(t, {})
                    a = d.angle_deg[s]
                    results.append({
                        "variant": variant, "model": m.name, "tag": t, "kind": kind,
                        "shape_fitted_on": "surveys" if m.n_shape else "",
                        "n_fitted_per_tag": m.n_shape + 1,
                        "n": st["n"], "offset_db": off,
                        # Measured density is per 33.2 Hz bin; + BIN_DB gives the pulse's power
                        # (compare.BIN_DB, approximate). With EIRP 0 in the scenario, offset + BIN_DB
                        # is the tag's EIRP minus every loss the model leaves out (cable,
                        # polarization), so the EIRP is at least this.
                        "eirp_at_least_dbm": off + compare.BIN_DB, "mad_db": st["mad_db"], "p10_p90_db": st["p10_p90_db"],
                        "rms_db": st["rms_db"], "angle_range_db": angle_range_db(a, r),
                        "mad_minus_no_cover_db": st["mad_db"] - mad(base_resid[key]),
                        "mad_minus_no_cover_p5_db": lo95, "mad_minus_no_cover_p95_db": hi95,
                        "canopy_height_m": q.get("canopy_height_m", float("nan")),
                        "specific_attenuation_db_per_m": q.get("specific_attenuation_db_per_m", float("nan")),
                        "max_attenuation_db": q.get("max_attenuation_db", float("nan")),
                        "extent_m": q.get("extent_m") if q.get("extent_m") is not None else float("nan"),
                        "slope_db_per_deg": q.get("slope_db_per_deg", float("nan")),
                        "at_bound": q.get("at_bound", ""),
                        "loss_at_5_deg_db": float(m.loss(tags[t], np.array([5.0]))[0]) if t in m.params or m.name == "no_cover" else float("nan"),
                        "loss_at_30_deg_db": float(m.loss(tags[t], np.array([30.0]))[0]) if t in m.params or m.name == "no_cover" else float("nan"),
                        "loss_at_80_deg_db": float(m.loss(tags[t], np.array([80.0]))[0]) if t in m.params or m.name == "no_cover" else float("nan"),
                        "variant_description": vdesc, "model_description": m.description,
                    })
                    for lo, hi in zip(ANGLE_BINS_DEG[:-1], ANGLE_BINS_DEG[1:]):
                        b = (a >= lo) & (a < hi) & np.isfinite(r)
                        bins.append({"variant": variant, "model": m.name, "tag": t, "kind": kind,
                                     "bin_lo_deg": lo, "bin_hi_deg": hi, "n": int(b.sum()),
                                     "median_residual_db": float(np.median(r[b])) if b.any() else float("nan"),
                                     "se_db": compare.median_standard_error_db(r[b])})
    return results, bins, fitted, canopy


def b_minus_a(d: Data) -> list[dict]:
    """Tag B's median residual minus tag A's in each angle bin, surveys, no cover, per link-model
    variant. A change of the drone antenna or the tag's polarization acts on both tags alike (the
    same drone, the same angles), so an angle effect that it explains would leave this flat."""
    rows = []
    sc = base_scenario()
    tags = {t.id: t for t in sc.tags}
    for variant, _ in VARIANTS:
        res = {}
        for t in ("A", "B"):
            s = d.sel(t, "survey")
            _, r = residuals(d, NoCover(), tags[t], variant, s)
            res[t] = (d.angle_deg[s], r)
        for lo, hi in zip(ANGLE_BINS_DEG[:-1], ANGLE_BINS_DEG[1:]):
            row = {"variant": variant, "bin_lo_deg": lo, "bin_hi_deg": hi}
            se2 = 0.0
            for t in ("A", "B"):
                a, r = res[t]
                b = (a >= lo) & (a < hi) & np.isfinite(r)
                row[f"n_{t}"] = int(b.sum())
                row[f"median_{t}_db"] = float(np.median(r[b]))
                se2 += compare.median_standard_error_db(r[b]) ** 2
            row["b_minus_a_db"] = row["median_B_db"] - row["median_A_db"]
            row["se_db"] = math.sqrt(se2)
            rows.append(row)
    return rows


def steep_by_side(d: Data) -> list[dict]:
    """Survey pulses with the drone at least 60 degrees above the tag, split by whether the
    drone was north or south of the tag: median residual (no cover) for each link-model variant.
    A loss that depends on elevation alone, as the P.833 cover does, gives both sides the same."""
    sc = base_scenario()
    rows = []
    for tag in sc.tags:
        s = d.sel(tag.id, "survey")
        steep = s & (d.angle_deg >= 60.0)
        north = d.pulses.lat_deg > tag.position.lat_deg
        for side, sel in (("north", steep & north), ("south", steep & ~north)):
            row = {"tag": tag.id, "side": side, "n": int(sel.sum()),
                   "angle_median_deg": float(np.median(d.angle_deg[sel])) if sel.any() else float("nan")}
            for variant, _ in VARIANTS:
                _, r = residuals(d, NoCover(), tag, variant, s)
                full = np.full(len(d.angle_deg), np.nan)
                full[s] = r
                row[f"median_residual_{variant}_db"] = float(np.median(full[sel])) if sel.any() else float("nan")
                row[f"se_{variant}_db"] = compare.median_standard_error_db(full[sel])
            rows.append(row)
    return rows


# Extra diagnostic: tag B moved by these (east, north) meters. The field-review prototype put the
# strongest signal from tag B 22 to 41 m northeast of its recorded position (validation/cumbria/tags.yaml).
TAG_B_MOVES_M = ((0.0, 0.0), (0.0, -10.0), (0.0, 10.0), (0.0, 20.0), (10.0, 10.0), (10.0, 20.0), (20.0, 20.0))


def tag_b_moves(d: Data) -> list[dict]:
    """Tag B moved, baseline link model, no cover, offset refitted: does the steep excess go?"""
    sc = base_scenario()
    lk = link.Link(sc)
    amsl, _ = compare.drone_amsl_m(lk.dem, d.flights, d.pulses)
    tag = next(t for t in sc.tags if t.id == "B")
    p = d.pulses
    rows = []
    for kind in KINDS:
        idx = np.flatnonzero(d.sel("B", kind))
        for de, dn in TAG_B_MOVES_M:
            lat, lon, _ = geometry.enu_to_geodetic(de, dn, 0.0, GeoPoint(tag.position.lat_deg, tag.position.lon_deg, 0.0))
            moved = replace(tag, position=GeoPoint(float(lat), float(lon)))
            pred, ang = np.empty(len(idx)), np.empty(len(idx))
            for j, i in enumerate(idx):
                r = lk.received_power(moved, GeoPoint(float(p.lat_deg[i]), float(p.lon_deg[i]), float(amsl[i])),
                                      Attitude(float(p.roll_deg[i]), float(p.pitch_deg[i]), float(p.yaw_deg[i])))
                pred[j], ang[j] = r.received_power_dbm, -r.elevation_at_rx_deg
            m = d.measured[idx]
            res = m - pred - compare.fit_offset_db(m, pred)
            st = compare.spread(res)
            steep = ang >= 60.0
            rows.append({"kind": kind, "east_m": de, "north_m": dn, "n": st["n"], "mad_db": st["mad_db"],
                         "rms_db": st["rms_db"], "angle_range_db": angle_range_db(ang, res), "n_60_90": int(steep.sum()),
                         "median_60_90_db": float(np.median(res[steep])) if steep.any() else float("nan")})
    return rows


def cross_validate_flights(d: Data, sc: scn.ScenarioSpec, canopy: dict) -> list[dict]:
    """Extra, not in the brief: fit the shape on two surveys, test on the third (its own offset)."""
    tags = {t.id: t for t in sc.tags}
    fids = sorted({f for f, k in zip(d.pulses.flight_id, d.kind) if k == "survey"})
    rows = []
    for held in fids:
        for t, tag in tags.items():
            train = d.sel(t, "survey") & (d.pulses.flight_id != held)
            test = d.sel(t, "survey") & (d.pulses.flight_id == held)
            base = None
            for m in make_models():
                m.fit(tag, d.angle_deg[train], d.measured[train], d.power["baseline"][train], canopy[t])
                _, r = residuals(d, m, tag, "baseline", test)
                if base is None:
                    base = mad(r)
                rows.append({"held_out_flight": held, "tag": t, "model": m.name, "n": int(np.isfinite(r).sum()),
                             "mad_db": mad(r), "mad_minus_no_cover_db": mad(r) - base})
    return rows


def check_degeneracy(d: Data, sc: scn.ScenarioSpec, fitted: dict) -> float:
    """Largest change in cover loss at the survey pulses' angles when the canopy height is doubled
    and gamma scaled to keep gamma (canopy - tag height) the same. Zero (to rounding) shows that
    the canopy height and gamma cannot be fitted separately."""
    worst = 0.0
    m = next(x for x in fitted["baseline"] if x.name == "p833_fit_extent")
    for tag in sc.tags:
        spec = m.cover_spec(tag)
        h2 = 2.0 * spec.canopy_height_m
        k = (spec.canopy_height_m - tag.height_agl_m) / (h2 - tag.height_agl_m)
        spec2 = replace(spec, canopy_height_m=h2, specific_attenuation_db_per_m=spec.specific_attenuation_db_per_m * k,
                        extent_m=spec.extent_m / k)
        a = d.angle_deg[d.sel(tag.id, "survey")]
        worst = max(worst, float(np.max(np.abs(cover_loss(spec, tag, a) - cover_loss(spec2, tag, a)))))
    return worst


def verify_through_scenario(d: Data, cover_yaml: Path, n_per_tag_kind: int = 60) -> float:
    """For each fit in cover.yaml: write a scenario file (the comparison's scenario.yaml with
    path_clutter false and each tag's `cover:` block), load it with scenario.load_scenario
    (TagSpec.cover), run link.Link at a spread of pulses, and compare with the no-cover
    prediction minus models/cover.cover_loss_db for the same cover. Returns the largest
    difference, dB."""
    fits = yaml.safe_load(cover_yaml.read_text())["fits"]
    worst = 0.0
    lk0 = None
    for covers in fits.values():
        raw = yaml.safe_load(compare.SCENARIO_PATH.read_text())
        raw["site"] = str((compare.SCENARIO_PATH.parent / raw["site"]).resolve())
        raw["propagation"]["path_clutter"] = False
        for t in raw["tags"]:
            assert t["height_agl_m"] == covers[t["id"]]["height_agl_m"], "cover.yaml was fitted for another tag height"
            t["cover"] = covers[t["id"]]["cover"]
        with tempfile.TemporaryDirectory(prefix="cover_fit_scenario_") as tmp:
            path = Path(tmp) / "scenario.yaml"
            path.write_text(yaml.safe_dump(raw, sort_keys=False))
            sc = scn.load_scenario(path)
        assert all(t.cover is not None for t in sc.tags)
        lk = link.Link(sc, dem=None if lk0 is None else lk0.dem)
        lk0 = lk
        amsl, _ = compare.drone_amsl_m(lk.dem, d.flights, d.pulses)
        p = d.pulses
        for tag in sc.tags:
            for kind in KINDS:
                idx = np.flatnonzero(d.sel(tag.id, kind))
                for i in idx[np.linspace(0, len(idx) - 1, min(n_per_tag_kind, len(idx))).astype(int)]:
                    r = lk.received_power(tag, GeoPoint(float(p.lat_deg[i]), float(p.lon_deg[i]), float(amsl[i])),
                                          Attitude(float(p.roll_deg[i]), float(p.pitch_deg[i]), float(p.yaw_deg[i])))
                    expect = d.power["baseline"][i] - cover_loss(tag.cover, tag, np.array([d.angle_deg[i]]))[0]
                    if np.isfinite(expect) or np.isfinite(r.received_power_dbm):
                        worst = max(worst, abs(r.received_power_dbm - expect))
    return worst


# --- output -------------------------------------------------------------------------------------


def _fmt(v):
    if isinstance(v, (bool, np.bool_)):
        return "true" if v else "false"
    if isinstance(v, (float, np.floating)):
        if not np.isfinite(v):
            return "" if np.isnan(v) else ("inf" if v > 0 else "-inf")
        return f"{v:.4g}" if abs(v) < 0.01 and v != 0 else f"{v:.3f}"
    return str(v)


def write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(v) for k, v in r.items()})


def _round_sig(x: float, sig: int = 3) -> float:
    return float(f"{x:.{sig}g}")


COVER_YAML_FITS = (
    ("p833_fit_extent", "gamma, A_m and extent fitted. A_m runs to its 80 dB bound: not physical (report)."),
    ("p833_fit_am_default", "gamma and extent fitted; A_m from P.833-10 equation (2), 11.95 dB at 173.7 MHz."),
)


def write_cover_yaml(path: Path, fitted: dict, sc: scn.ScenarioSpec) -> None:
    lines = [
        "# Fitted cover over each Graythwaite tag (task w2-6). Written by",
        "# validation/cumbria/cover_fit/fit_cover.py; do not edit. For a scenario, copy a tag's `cover:`",
        "# block under that tag.",
        "#",
        "# Neither fit is recommended: on the range line neither lowers the spread of the residuals",
        "# reliably, and tag B's excess at steep angles depends on direction, which no cover that",
        "# depends on elevation alone can represent. See docs/reports/w2-6-cover-fit.md.",
        "#",
        "# ITU-R P.833-10 equation (1) along the direct path from the tag to the drone",
        "# (docs/INTERFACES.md section 6, rule 9), fitted on the three surveys of 2025-11-21 with the",
        "# link model's baseline (hanging half-wave dipole, horizontal tag, path_clutter false) and one",
        "# offset per tag. Only gamma (canopy height - tag height) and gamma * extent are determined by",
        "# the data; canopy_height_m is GLO-30 minus the lidar ground within 10 m of the tag",
        "# (canopy.csv), rounded to the meter. Another canopy height h gives the same loss with gamma",
        "# multiplied, and extent divided, by (canopy_height_m - tag height) / (h - tag height).",
        "# Values rounded to 3 significant figures; results.csv has them in full.",
        "fits:",
    ]
    for name, desc in COVER_YAML_FITS:
        m = next(x for x in fitted["baseline"] if x.name == name)
        lines += [f"  {name}:  # {desc}"]
        for tag in sc.tags:
            q = m.params[tag.id]
            lines += [
                f"    {tag.id}:",
                f"      height_agl_m: {tag.height_agl_m}  # the tag height the fit assumed",
                "      cover:",
                f"        canopy_height_m: {q['canopy_height_m']:g}",
                f"        extent_m: {_round_sig(q['extent_m'])}",
                f"        specific_attenuation_db_per_m: {_round_sig(q['specific_attenuation_db_per_m'])}",
                f"        max_attenuation_db: {_round_sig(q['max_attenuation_db'])}",
            ]
    path.write_text("\n".join(lines) + "\n")


def write_figure(path: Path, d: Data, fitted: dict, sc: scn.ScenarioSpec) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tags = {t.id: t for t in sc.tags}
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5), sharex=True, sharey="row", constrained_layout=True)
    models = {m.name: m for m in fitted["baseline"]}
    colors = {"no_cover": "#444444", "p833_default": "#8d6e00", "p833_fit": "#1565c0", "p833_fit_extent": "#c2185b",
              "p833_fit_am_default": "#6a1b9a", "linear_angle": "#2e7d32"}
    centers = np.array([(lo + hi) / 2 for lo, hi in zip(ANGLE_BINS_DEG[:-1], ANGLE_BINS_DEG[1:])])
    for col, t in enumerate(("A", "B")):
        for row, kind in enumerate(KINDS):
            ax = axes[row, col]
            for name, m in models.items():
                s = d.sel(t, kind)
                _, r = residuals(d, m, tags[t], "baseline", s)
                a = d.angle_deg[s]
                meds, ses = [], []
                for lo, hi in zip(ANGLE_BINS_DEG[:-1], ANGLE_BINS_DEG[1:]):
                    b = (a >= lo) & (a < hi) & np.isfinite(r)
                    meds.append(np.median(r[b]) if b.sum() >= 5 else np.nan)
                    ses.append(compare.median_standard_error_db(r[b]) if b.sum() >= 5 else np.nan)
                shift = (list(models).index(name) - 2.5) * 0.8
                ax.errorbar(centers + shift, meds, yerr=ses, color=colors[name], marker="o", ms=4, capsize=2,
                            lw=1.2, label=f"{name} (MAD {mad(r):.2f} dB)")
            ax.axhline(0, color="k", lw=0.6)
            ax.set_title(f"Tag {t}, {'surveys (fitted)' if kind == 'survey' else 'range line (shape not refitted)'}")
            ax.legend(fontsize=7, loc="best")
            ax.grid(alpha=0.3)
            if row == 1:
                ax.set_xlabel("elevation of the drone seen from the tag (deg)")
            if col == 0:
                ax.set_ylabel("median residual (dB), ± standard error")
    fig.suptitle("Residual against angle, each model with its own offset (baseline link model)", fontsize=11)
    fig.savefig(path, dpi=110, metadata={"Software": None})
    plt.close(fig)


def write_summary(path: Path, results, cv_rows, ba_rows, side_rows, move_rows, canopy_rows, degeneracy_db, verify_db) -> None:
    out = []
    out.append("Cover fit at Graythwaite (task w2-6). Every number below is from results.csv, angle_bins.csv or canopy.csv.")
    out.append("")
    out.append("Canopy height estimate, GLO-30 minus lidar ground (m): median within radius; take-off rows are open grass")
    for r in canopy_rows:
        out.append(f"  {r['where']:22s} radius {r['radius_m']:4.0f} m  n {r['n']:4d}  median {r['median_m']:6.2f}  "
                   f"min {r['min_m']:6.2f}  max {r['max_m']:6.2f}")
    out.append("")
    out.append(f"Degeneracy check: doubling canopy_height_m with gamma and extent rescaled changes the loss by at most {degeneracy_db:.2e} dB")
    if verify_db is not None:
        out.append(f"Scenario check: link.Link with each fit in cover.yaml as TagSpec.cover differs from the fit's arithmetic by at most {verify_db:.2e} dB")
    out.append("")
    for variant, _ in VARIANTS:
        out.append(f"== link-model variant: {variant}")
        out.append(f"  {'model':16s} {'tag':3s} {'kind':10s} {'k':>2s} {'n':>5s} {'offset':>7s} {'MAD':>5s} {'dMAD':>6s} "
                   f"{'dMAD 5-95%':>14s} {'p10-90':>6s} {'RMS':>5s} {'angle rng':>9s} {'EIRP>=':>6s}  parameters")
        for r in results:
            if r["variant"] != variant:
                continue
            par = []
            for k, lab in (("canopy_height_m", "h_c"), ("specific_attenuation_db_per_m", "gamma"),
                           ("max_attenuation_db", "A_m"), ("extent_m", "x"), ("slope_db_per_deg", "slope")):
                if np.isfinite(r[k]):
                    par.append(f"{lab}={r[k]:.3g}")
            if r["at_bound"]:
                par.append(f"at bound: {r['at_bound']}")
            ci = (f"[{r['mad_minus_no_cover_p5_db']:+.2f},{r['mad_minus_no_cover_p95_db']:+.2f}]"
                  if np.isfinite(r["mad_minus_no_cover_p5_db"]) else "")
            out.append(f"  {r['model']:16s} {r['tag']:3s} {r['kind']:10s} {r['n_fitted_per_tag']:2d} {r['n']:5d} "
                       f"{r['offset_db']:7.2f} {r['mad_db']:5.2f} {r['mad_minus_no_cover_db']:+6.2f} {ci:>14s} "
                       f"{r['p10_p90_db']:6.2f} {r['rms_db']:5.2f} {r['angle_range_db']:9.2f} {r['eirp_at_least_dbm']:6.1f}  {' '.join(par)}")
        out.append("")
    out.append("== tag B minus tag A, median residual by angle, surveys, no cover (b_minus_a.csv)")
    for r in ba_rows:
        out.append(f"  {r['variant']:12s} {r['bin_lo_deg']:3.0f}-{r['bin_hi_deg']:2.0f} deg  n {r['n_A']:4d}/{r['n_B']:4d}  "
                   f"A {r['median_A_db']:+6.2f}  B {r['median_B_db']:+6.2f}  B-A {r['b_minus_a_db']:+6.2f} +- {r['se_db']:.2f}")
    out.append("")
    out.append("== drone at least 60 deg above the tag, north or south of it: median residual, no cover (steep_by_side.csv)")
    for r in side_rows:
        out.append(f"  tag {r['tag']} {r['side']:5s} n {r['n']:3d} angle {r['angle_median_deg']:4.0f}  " + "  ".join(
            f"{v} {r[f'median_residual_{v}_db']:+6.2f} +- {r[f'se_{v}_db']:.2f}" for v, _ in VARIANTS))
    out.append("")
    out.append("== extra: tag B moved, baseline link model, no cover (tag_b_moves.csv)")
    for r in move_rows:
        out.append(f"  {r['kind']:10s} east {r['east_m']:+4.0f} north {r['north_m']:+4.0f} m  MAD {r['mad_db']:5.2f}  RMS {r['rms_db']:5.2f}  "
                   f"angle range {r['angle_range_db']:5.2f}  median at 60-90 deg {r['median_60_90_db']:+6.2f} (n {r['n_60_90']})")
    out.append("")
    out.append("== extra: shape fitted on two surveys, MAD on the third (baseline link model)")
    for r in cv_rows:
        out.append(f"  held out {r['held_out_flight'][-5:]:6s} tag {r['tag']} {r['model']:16s} n {r['n']:4d} "
                   f"MAD {r['mad_db']:5.2f} dMAD {r['mad_minus_no_cover_db']:+5.2f}")
    path.write_text("\n".join(out) + "\n")


def build(out: Path, predictions: Path, verify: bool) -> None:
    (out / "figures").mkdir(parents=True, exist_ok=True)
    d = Data(predictions)
    sc = base_scenario()
    canopy_rows = canopy_estimates(sc)
    results, bins, fitted, canopy = analyze(d, sc, canopy_rows)
    cv_rows = cross_validate_flights(d, sc, canopy)
    ba_rows = b_minus_a(d)
    write_csv(out / "b_minus_a.csv", ba_rows)
    side_rows = steep_by_side(d)
    write_csv(out / "steep_by_side.csv", side_rows)
    move_rows = tag_b_moves(d)
    write_csv(out / "tag_b_moves.csv", move_rows)
    degeneracy_db = check_degeneracy(d, sc, fitted)
    write_csv(out / "results.csv", results)
    write_csv(out / "angle_bins.csv", bins)
    write_csv(out / "canopy.csv", canopy_rows)
    write_csv(out / "cross_validation.csv", cv_rows)
    write_cover_yaml(out / "cover.yaml", fitted, sc)
    verify_db = verify_through_scenario(d, out / "cover.yaml") if verify else None
    write_summary(out / "summary.txt", results, cv_rows, ba_rows, side_rows, move_rows, canopy_rows, degeneracy_db, verify_db)
    write_figure(out / "figures" / "residual_vs_angle.png", d, fitted, sc)
    if verify and verify_db > 1e-6:
        raise SystemExit(f"cover through the scenario differs from the fit by {verify_db} dB")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rerun", action="store_true", help="run the link model at every pulse first (minutes)")
    ap.add_argument("--check", action="store_true", help="re-create into a temporary folder and compare byte for byte")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.check:
        tmp = Path(tempfile.mkdtemp(prefix="cover_fit_check_"))
        try:
            pred = tmp / PREDICTIONS.name
            if args.rerun:
                rerun_predictions(pred)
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
        rerun_predictions(PREDICTIONS)
    build(HERE, PREDICTIONS, verify=True)
    log.info("done; outputs in %s", HERE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
