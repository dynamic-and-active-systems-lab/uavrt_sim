"""Build the Graythwaite validation report: report.html (self-contained) and report.pdf.

Two steps, run from the repository root:

    python validation/cumbria/report/build_report.py --rerun   # models at every pulse (needs the lidar)
    python validation/cumbria/report/build_report.py           # figures, HTML and PDF from saved results

--rerun evaluates the current link model (uavrt_sim/models/link.py) at all 3,247 pulses of
validation/cumbria/pulses.csv for each variant in VARIANTS, with the Graythwaite lidar from the
shared data folder (~/uavrt_sim_data), and writes:

- predictions.csv.gz: every pulse, every variant's components;
- terrain.npz: the lidar ground on a 10 m grid around the flights, for the map figures;
- profiles.json: the terrain under a few example paths, for the profile figure.

Without --rerun, those files are read. The "level plane" variants come from task w2-2's per-pulse
output (validation/cumbria/comparison/pulses_baseline.csv), computed before the near model's
ground plane followed the slope (pull request #19); they are shown for comparison.

The statistics (offset, residual, MAD) are defined in validation/cumbria/comparison/compare.py
and reused from there, so this report and task w2-2's numbers mean the same things.

The PDF is printed from the HTML by headless Chrome (--print-to-pdf) when Chrome is found;
otherwise only the HTML is written. Equations are MathML, which Safari, Chrome and Firefox
render without a network connection.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import html
import io
import json
import logging
import math
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
COMPARISON = HERE.parent / "comparison"
sys.path.insert(0, str(COMPARISON))
sys.path.insert(0, str(REPO))

import compare  # noqa: E402  (task w2-2's definitions: pulses, offsets, spread)

log = logging.getLogger("report")

PREDICTIONS = HERE / "predictions.csv.gz"
TERRAIN = HERE / "terrain.npz"
PROFILES = HERE / "profiles.json"
META = HERE / "meta.json"
TERRAIN_STEP_M = 5.0  # map grid for the figures only

# Variants evaluated with the current link model. Each changes one thing from task w2-2's
# baseline scenario (validation/cumbria/comparison/scenario.yaml).
VARIANTS = (
    ("full_forest", "Full model, site as configured", "two-ray inside 250 m, P.1812 beyond 500 m, "
     "blended between; forest clutter 15 m on every lidar point"),
    ("full_bare", "Full model, no clutter", "as above, with the site's clutter removed, so P.1812 "
     "sees the bare lidar ground"),
    ("two_ray", "Two-ray alone", "the near model at every distance (blend pushed beyond the "
     "farthest pulse)"),
)
# Variants from task w2-2's run (level near plane, terrain profiles at 31 m).
LEVEL_VARIANTS = (
    ("lvl_full_forest", "Full model, as configured, level plane (#18)", ""),
    ("lvl_two_ray", "Two-ray alone, level plane (#18)", ""),
)
SHORT = {"full_forest": "Full model, forest clutter", "full_bare": "Full model, no clutter",
         "two_ray": "Two-ray alone", "lvl_full_forest": "Full, forest, level (#18)",
         "lvl_two_ray": "Two-ray, level (#18)"}
COMPONENTS = ("power_dbm", "near_db", "far_db", "weight", "slope_deg", "clamped")
GEOMETRY = ("ground_distance_m", "slant_range_m", "elevation_at_drone_deg", "azimuth_drone_to_tag_deg",
            "drone_amsl_m", "tag_ground_amsl_m", "rx_height_above_tag_ground_m")

# --- the model runs (need the lidar) ------------------------------------------------------------


def _scenarios():
    from uavrt_sim.models import scenario as scn

    base = scn.load_scenario(compare.SCENARIO_PATH)
    return {
        "full_forest": base,
        "full_bare": replace(base, site=replace(base.site, clutter=None)),
        "two_ray": replace(base, propagation=replace(base.propagation, blend_start_m=5000.0, blend_end_m=6000.0)),
    }, base


def rerun() -> None:
    from uavrt_sim.models import link, terrain
    from uavrt_sim.models.types import Attitude, GeoPoint

    pulses = compare.load_pulses()
    flights = compare.load_flights()
    scenarios, base = _scenarios()
    dem = None
    cols: dict[str, np.ndarray] = {}
    n = len(pulses)
    for name, sc in scenarios.items():
        lk = link.Link(sc, dem=dem)
        dem = lk.dem
        amsl, ground = compare.drone_amsl_m(lk.dem, flights, pulses)
        tags = {t.id: t for t in sc.tags}
        out = {k: np.full(n, np.nan) for k in COMPONENTS}
        geo = {k: np.full(n, np.nan) for k in GEOMETRY}
        for i in range(n):
            drone = GeoPoint(float(pulses.lat_deg[i]), float(pulses.lon_deg[i]), float(amsl[i]))
            att = Attitude(float(pulses.roll_deg[i]), float(pulses.pitch_deg[i]), float(pulses.yaw_deg[i]))
            r = lk.received_power(tags[pulses.tag[i]], drone, att)
            out["power_dbm"][i] = r.received_power_dbm
            out["near_db"][i] = r.near_loss_db
            out["far_db"][i] = r.far_loss_db
            out["weight"][i] = r.blend_weight
            out["slope_deg"][i] = r.notes.get("near_plane_slope_deg", np.nan)
            out["clamped"][i] = float("near_rx_height_clamped_from_m" in r.notes)
            for k in GEOMETRY:
                geo[k][i] = amsl[i] if k == "drone_amsl_m" else getattr(r, k)
        for k, v in out.items():
            cols[f"{name}__{k}"] = v
        if name == "full_forest":
            cols.update(geo)
            META.write_text(json.dumps({"takeoff_ground_amsl_m": ground}, indent=1))
        log.info("%s done", name)

    _write_predictions(pulses, cols)
    _write_terrain(dem, pulses, base)
    _write_profiles(dem, terrain, pulses, cols, base)


def _write_predictions(pulses, cols) -> None:
    import csv

    keys = list(cols)

    def fmt(v):
        return f"{v:.4f}" if np.isfinite(v) else ("" if np.isnan(v) else str(v))

    with gzip.open(PREDICTIONS, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["flight_id", "utc_unix_s", "tag", "lat_deg", "lon_deg", "above_takeoff_m"] + keys)
        for i in range(len(pulses)):
            w.writerow([pulses.flight_id[i], f"{pulses.utc_unix_s[i]:.3f}", pulses.tag[i], f"{pulses.lat_deg[i]:.7f}",
                        f"{pulses.lon_deg[i]:.7f}", f"{pulses.above_takeoff_m[i]:.2f}"] + [fmt(cols[k][i]) for k in keys])


def _write_terrain(dem, pulses, base) -> None:
    from uavrt_sim.models import geometry

    ref = base.site.reference
    lat0, lon0 = float(ref.lat_deg), float(ref.lon_deg)
    from uavrt_sim.models.types import GeoPoint

    e, nn, _ = geometry.geodetic_to_enu(pulses.lat_deg, pulses.lon_deg, np.zeros(len(pulses)), GeoPoint(lat0, lon0, 0.0))
    pad = 150.0
    east = np.arange(math.floor((e.min() - pad) / 10) * 10, e.max() + pad, TERRAIN_STEP_M)
    north = np.arange(math.floor((nn.min() - pad) / 10) * 10, nn.max() + pad, TERRAIN_STEP_M)
    E, N = np.meshgrid(east, north)
    lat, lon, _ = geometry.enu_to_geodetic(E.ravel(), N.ravel(), np.zeros(E.size), GeoPoint(lat0, lon0, 0.0))
    z = np.asarray(dem.elevation_amsl_m(np.asarray(lat), np.asarray(lon)), float).reshape(E.shape)
    np.savez_compressed(TERRAIN, east_m=east, north_m=north, ground_amsl_m=z.astype("float32"),
                        reference=np.array([lat0, lon0]))


def _write_profiles(dem, terrain, pulses, cols, base) -> None:
    """Terrain under the path from each tag to its farthest pulse and to one pulse at 350 m."""
    out = []
    d = cols["ground_distance_m"]
    for tag in base.tags:
        sel = np.flatnonzero(pulses.tag == tag.id)
        picks = {"farthest": sel[np.nanargmax(d[sel])], "350 m": sel[np.nanargmin(np.abs(d[sel] - 350.0))]}
        for label, i in picks.items():
            p = terrain.terrain_profile(dem, tag.position.lat_deg, tag.position.lon_deg,
                                        float(pulses.lat_deg[i]), float(pulses.lon_deg[i]), spacing_m=2.0)
            out.append({"tag": tag.id, "label": label, "index": int(i),
                        "distance_m": np.round(p.distance_m, 2).tolist(),
                        "ground_amsl_m": np.round(p.ground_amsl_m, 2).tolist(),
                        "drone_amsl_m": float(cols["drone_amsl_m"][i]),
                        "tag_height_agl_m": float(tag.height_agl_m),
                        "flight_id": str(pulses.flight_id[i])})
    PROFILES.write_text(json.dumps(out))


# --- loading ------------------------------------------------------------------------------------


class Data:
    """Pulses, the fit mask, and per variant: predicted power, offsets, residuals, components."""

    def __init__(self):
        self.pulses = compare.load_pulses()
        p = self.pulses
        self.fit = p.above_takeoff_m >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M
        self.measured = p.measured_dbm_per_hz
        self.flight = np.array([f.rsplit("-", 1)[-1] for f in p.flight_id])
        self.var: dict[str, dict[str, np.ndarray]] = {}
        self.labels: dict[str, str] = {}
        self.notes: dict[str, str] = {}
        self.geo: dict[str, np.ndarray] = {}
        self.rerun_available = PREDICTIONS.exists()
        if self.rerun_available:
            self._load_predictions()
        self._load_level()
        for name, v in self.var.items():
            self._fit(name, v)

    def _load_predictions(self):
        import csv

        with gzip.open(PREDICTIONS, "rt") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != len(self.pulses):
            raise SystemExit(f"{PREDICTIONS} has {len(rows)} rows, pulses.csv {len(self.pulses)}: rerun")
        for i, r in enumerate(rows[:50]):
            assert r["tag"] == self.pulses.tag[i] and r["flight_id"] == self.pulses.flight_id[i]

        def col(k):
            return np.array([float(r[k]) if r[k] not in ("",) else np.nan for r in rows])

        for name, label, note in VARIANTS:
            self.var[name] = {k: col(f"{name}__{k}") for k in COMPONENTS}
            self.labels[name], self.notes[name] = label, note
        self.geo = {k: col(k) for k in GEOMETRY}
        self.takeoff_ground = json.loads(META.read_text())["takeoff_ground_amsl_m"] if META.exists() else None

    def _load_level(self):
        import csv

        with open(COMPARISON / "pulses_baseline.csv", newline="") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == len(self.pulses)
        assert all(r["utc_time"] == t and r["tag"] == g for r, t, g in zip(rows, self.pulses.utc_time, self.pulses.tag))

        def col(k):
            return np.array([float(r[k]) if r[k] not in ("",) else np.nan for r in rows])

        near = col("near_loss_db")
        # Task w2-2's scenario has EIRP, polarization loss and cable loss all 0, so the received
        # power is minus the blended link loss, and the two-ray-alone power is minus the near loss.
        self.var["lvl_full_forest"] = {"power_dbm": col("received_power_dbm"), "near_db": near,
                                       "far_db": col("far_loss_db"), "weight": col("blend_weight"),
                                       "slope_deg": np.zeros(len(rows)),
                                       "clamped": np.array([r["rx_clamped_to_ground"] == "true" for r in rows], float)}
        self.var["lvl_two_ray"] = {"power_dbm": -near, "near_db": near, "far_db": np.full(len(rows), np.nan),
                                   "weight": np.zeros(len(rows)), "slope_deg": np.zeros(len(rows)),
                                   "clamped": self.var["lvl_full_forest"]["clamped"]}
        for name, label, note in LEVEL_VARIANTS:
            self.labels[name], self.notes[name] = label, note
        if not self.geo:
            self.geo = {k: col(k) for k in GEOMETRY}
            self.takeoff_ground = None

    def _fit(self, name, v):
        offsets, resid = {}, np.full(len(self.pulses), np.nan)
        for t in ("A", "B"):
            sel = self.pulses.tag == t
            offsets[t] = compare.fit_offset_db(self.measured[sel & self.fit], v["power_dbm"][sel & self.fit])
            resid[sel] = self.measured[sel] - (v["power_dbm"][sel] + offsets[t])
        v["offset"] = offsets
        v["predicted"] = v["power_dbm"] + np.array([offsets[t] for t in self.pulses.tag])
        v["residual"] = resid

    @property
    def names(self):
        return list(self.var)

    def sel(self, tag=None, flight=None, fit=True):
        s = np.ones(len(self.pulses), bool)
        if fit:
            s &= self.fit
        if tag:
            s &= self.pulses.tag == tag
        if flight:
            s &= self.flight == flight
        return s


# --- figures ------------------------------------------------------------------------------------

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LightSource, LinearSegmentedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

INK, INK_2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
MEASURED = "#3d3d3d"
# Categorical slots 1 to 3 of the reference palette (dataviz skill, references/palette.md),
# which pass the all-pairs color-vision checks; the level-plane variants reuse their hue, dashed.
STYLE = {
    "two_ray": dict(color="#257de0", ls="-"),
    "full_forest": dict(color="#f47230", ls="-"),
    "full_bare": dict(color="#00b894", ls="-"),
    "lvl_two_ray": dict(color="#257de0", ls=(0, (4, 2))),
    "lvl_full_forest": dict(color="#f47230", ls=(0, (4, 2))),
}
# Sequential, one hue light to dark: the flight's height.
FLIGHTS = {"200ft": "#b3a4f2", "300ft": "#7d62e6", "400ft": "#3f22a8"}
FLIGHT_M = {"200ft": 61.0, "300ft": 91.4, "400ft": 121.9}
DIVERGING = LinearSegmentedColormap.from_list("resid", ["#1f5fae", "#d9d9d9", "#c0362c"])
SIGNAL = LinearSegmentedColormap.from_list("signal", ["#f1eefc", "#9d8bec", "#3f22a8", "#160a4a"])
DIST_EDGES = np.array([0, 25, 50, 75, 100, 125, 150, 175, 200, 250, 300, 350, 400, 450, 500, 600, 700, 850])

plt.rcParams.update({
    "font.size": 8.5, "font.family": "DejaVu Sans", "axes.edgecolor": INK_2, "axes.labelcolor": INK,
    "xtick.color": INK_2, "ytick.color": INK_2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "axes.titlesize": 9,
    "axes.titleweight": "bold", "axes.titlecolor": INK, "figure.dpi": 100, "savefig.dpi": 160,
    "axes.axisbelow": True,
})


def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor=SURFACE)
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def _binned(x, y, edges, min_n=8, q=(25, 75)):
    xc, med, lo, hi = [], [], [], []
    for a, b in zip(edges[:-1], edges[1:]):
        s = (x >= a) & (x < b) & np.isfinite(y)
        if s.sum() >= min_n:
            xc.append(0.5 * (a + b))
            med.append(np.median(y[s]))
            pl, ph = np.percentile(y[s], q)
            lo.append(pl)
            hi.append(ph)
    return np.array(xc), np.array(med), np.array(lo), np.array(hi)


def _blend_band(ax, start=250.0, end=500.0):
    ax.axvspan(start, end, color="#f2f2f2", zorder=0, lw=0)


def _models(d):
    order = ["two_ray", "full_bare", "full_forest", "lvl_two_ray", "lvl_full_forest"]
    return [n for n in order if n in d.var]


def _model_handles(d, names=None):
    return [Line2D([], [], lw=1.8, **STYLE[n], label=d.labels[n]) for n in (names or _models(d))]


def fig_site(d) -> str:
    fig, ax = plt.subplots(figsize=(7.2, 5.4))
    if TERRAIN.exists():
        t = np.load(TERRAIN)
        e, n, z = t["east_m"], t["north_m"], t["ground_amsl_m"]
        ls = LightSource(azdeg=315, altdeg=45)
        step = float(e[1] - e[0])
        shade = ls.hillshade(z, vert_exag=1.5, dx=step, dy=step)
        ax.imshow(shade, extent=(e[0] - step / 2, e[-1] + step / 2, n[0] - step / 2, n[-1] + step / 2), origin="lower",
                  cmap="gray", vmin=-0.2, vmax=1.4, zorder=0, interpolation="bilinear")
        cs = ax.contour(e, n, z, levels=np.arange(np.floor(np.nanmin(z) / 20) * 20, np.nanmax(z), 20),
                        colors="#8a8a8a", linewidths=0.4, zorder=1)
        ax.clabel(cs, fontsize=6, fmt="%d m")
    en = _enu(d)
    for fl, c in FLIGHTS.items():
        s = d.flight == fl
        ax.plot(en["east"][s], en["north"][s], ".", ms=2.2, color=c, label=f"{fl} flight ({FLIGHT_M[fl]:.0f} m above take-off)", zorder=3)
    for tag, (te, tn) in en["tags"].items():
        ax.plot(te, tn, marker="*", ms=13, color="#ec4647", mec=INK, mew=0.6, zorder=5)
        ax.annotate(f"tag {tag}", (te, tn), xytext=(6, -12), textcoords="offset points", fontsize=8.5,
                    fontweight="bold", color=INK, zorder=6)
        for r, lsty in ((250, ":"), (500, "--")):
            ax.add_patch(plt.Circle((te, tn), r, fill=False, ls=lsty, lw=0.7, color="#ec4647", alpha=0.7, zorder=2))
    ax.plot(*en["takeoff"], marker="^", ms=8, color="#008a17", mec=INK, mew=0.6, zorder=5)
    ax.annotate("take-off", en["takeoff"], xytext=(6, 4), textcoords="offset points", fontsize=8)
    ax.set_aspect("equal")
    if TERRAIN.exists():
        ax.set_xlim(e[0], e[-1])
        ax.set_ylim(n[0], n[-1])
    ax.set_xlabel("east of the site reference point (m)")
    ax.set_ylabel("north (m)")
    ax.grid(False)
    h = [Line2D([], [], marker=".", ls="", ms=8, color=c, label=f"{fl} flight") for fl, c in FLIGHTS.items()]
    h += [Line2D([], [], ls=":", color="#ec4647", label="250 m from a tag (blend starts)"),
          Line2D([], [], ls="--", color="#ec4647", label="500 m (terrain model alone)")]
    ax.legend(handles=h, loc="upper left", fontsize=7.5, framealpha=0.85, frameon=True, edgecolor="none")
    return _png(fig)


def _enu(d):
    from uavrt_sim.models import geometry
    from uavrt_sim.models.types import GeoPoint

    import yaml

    site = yaml.safe_load((REPO / "sites/cumbria-graythwaite/site.yaml").read_text())
    ref = GeoPoint(site["reference"]["lat_deg"], site["reference"]["lon_deg"], 0.0)
    p = d.pulses
    e, n, _ = geometry.geodetic_to_enu(p.lat_deg, p.lon_deg, np.zeros(len(p)), ref)
    sc = yaml.safe_load(compare.SCENARIO_PATH.read_text())
    tags = {}
    for t in sc["tags"]:
        te, tn, _ = geometry.geodetic_to_enu(t["lat_deg"], t["lon_deg"], 0.0, ref)
        tags[t["id"]] = (float(te), float(tn))
    fl = compare.load_flights()
    tp = next(iter(fl.values()))["takeoff_point"]
    toe, ton, _ = geometry.geodetic_to_enu(tp["lat_deg"], tp["lon_deg"], 0.0, ref)
    return {"east": e, "north": n, "tags": tags, "takeoff": (float(toe), float(ton))}


def fig_measured_map(d) -> str:
    en = _enu(d)
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 3.9), sharex=True, sharey=True)
    lo, hi = np.percentile(d.measured[d.fit], [2, 99.5])
    for ax, tag in zip(axes, ("A", "B")):
        s = d.sel(tag)
        order = np.argsort(d.measured[s])
        sc = ax.scatter(en["east"][s][order], en["north"][s][order], c=d.measured[s][order], s=5, cmap="viridis",
                        vmin=lo, vmax=hi, lw=0)
        te, tn = en["tags"][tag]
        ax.plot(te, tn, "*", ms=12, color="#ec4647", mec=INK, mew=0.6)
        ax.set_title(f"Tag {tag}")
        ax.set_aspect("equal")
        ax.set_xlabel("east (m)")
    axes[0].set_ylabel("north (m)")
    cb = fig.colorbar(sc, ax=axes, shrink=0.85, pad=0.02)
    cb.set_label("measured signal density (dBm/Hz)")
    return _png(fig)


def fig_distance(d) -> str:
    """Measured signal and model against ground distance, then the residuals."""
    fig, axes = plt.subplots(2, 2, figsize=(7.6, 6.4), sharex=True, gridspec_kw={"height_ratios": [1.6, 1]})
    dist = d.geo["ground_distance_m"]
    for j, tag in enumerate(("A", "B")):
        ax, rx = axes[0, j], axes[1, j]
        s = d.sel(tag)
        _blend_band(ax)
        _blend_band(rx)
        for fl, c in FLIGHTS.items():
            f = s & (d.flight == fl)
            ax.scatter(dist[f], d.measured[f], s=3, color=c, alpha=0.55, lw=0)
        x, m, _, _ = _binned(dist[s], d.measured[s], DIST_EDGES)
        ax.plot(x, m, "o", ms=4, color=INK, zorder=5)
        for n in _models(d):
            v = d.var[n]
            x, m, lo, hi = _binned(dist[s], v["predicted"][s], DIST_EDGES)
            ax.plot(x, m, lw=1.6, **STYLE[n], zorder=4)
            x, m, lo, hi = _binned(dist[s], v["residual"][s], DIST_EDGES)
            rx.plot(x, m, lw=1.6, marker="o", ms=2.5, **STYLE[n])
            if not n.startswith("lvl"):
                rx.fill_between(x, lo, hi, color=STYLE[n]["color"], alpha=0.10, lw=0)
        rx.axhline(0, color=INK_2, lw=0.8)
        ax.set_title(f"Tag {tag}")
        ax.set_ylim(np.percentile(d.measured[s], 0.5) - 4, np.percentile(d.measured[s], 99.8) + 4)
        rx.set_ylim(-25, 30)
        rx.set_xlabel("ground distance, tag to drone (m)")
        rx.set_xlim(0, 800)
    axes[0, 0].set_ylabel("signal density (dBm/Hz)")
    axes[1, 0].set_ylabel("residual, measured − model (dB)")
    h = [Line2D([], [], marker=".", ls="", ms=7, color=c, label=f"measured, {fl}") for fl, c in FLIGHTS.items()]
    h += [Line2D([], [], marker="o", ls="", ms=4, color=INK, label="measured, median in each bin")]
    fig.legend(handles=h + _model_handles(d), loc="lower center", ncol=3, fontsize=7.2, bbox_to_anchor=(0.5, -0.07))
    return _png(fig)


def fig_along_track(d) -> str:
    """Each flight in time order: measured pulses and the models."""
    names = [n for n in ("two_ray", "full_bare", "full_forest", "lvl_full_forest") if n in d.var]
    fig, axes = plt.subplots(3, 2, figsize=(7.8, 8.4), sharey="col")
    dist = d.geo["ground_distance_m"]
    for i, fl in enumerate(FLIGHTS):
        for j, tag in enumerate(("A", "B")):
            ax = axes[i, j]
            s = d.sel(tag, fl, fit=False)
            t = d.pulses.utc_unix_s[s]
            t = (t - t.min()) / 60.0
            # Shade by ground distance: white inside 250 m, light gray in the blend band, darker beyond.
            for a, b, shade in ((250, 500, "#f2f2f2"), (500, 1e9, "#e3e3e3")):
                inb = (dist[s] >= a) & (dist[s] < b)
                for seg in _runs(inb):
                    ax.axvspan(t[seg[0]], t[seg[1]], color=shade, lw=0, zorder=0)
            ax.plot(t, d.measured[s], ".", ms=2.4, color=MEASURED, zorder=3)
            for n in names:
                ax.plot(t, d.var[n]["predicted"][s], lw=1.1, **STYLE[n], zorder=4)
            ax.set_title(f"Tag {tag}, {fl} flight ({FLIGHT_M[fl]:.0f} m)")
            if i == 2:
                ax.set_xlabel("minutes since the first pulse")
            if j == 0:
                ax.set_ylabel("signal density (dBm/Hz)")
    h = [Line2D([], [], marker=".", ls="", ms=6, color=MEASURED, label="measured pulse")] + _model_handles(d, names)
    h += [plt.Rectangle((0, 0), 1, 1, color="#f2f2f2", label="250–500 m (blend)"),
          plt.Rectangle((0, 0), 1, 1, color="#e3e3e3", label="beyond 500 m")]
    fig.legend(handles=h, loc="lower center", ncol=3, fontsize=7.2, bbox_to_anchor=(0.5, -0.05))
    fig.tight_layout()
    return _png(fig)


def _runs(mask):
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    breaks = np.flatnonzero(np.diff(idx) > 1)
    starts = np.r_[idx[0], idx[breaks + 1]]
    ends = np.r_[idx[breaks], idx[-1]]
    return list(zip(starts, ends))


def fig_altitude(d) -> str:
    """Signal against distance for each flight height: measured (points) and model (lines)."""
    names = [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var] or ["lvl_two_ray", "lvl_full_forest"]
    edges = np.array([0, 50, 100, 150, 200, 250, 300, 400, 500, 650, 800])
    fig, axes = plt.subplots(len(names), 2, figsize=(7.6, 2.6 * len(names) + 0.6), sharex=True, sharey="col")
    axes = np.atleast_2d(axes)
    dist = d.geo["ground_distance_m"]
    for i, n in enumerate(names):
        for j, tag in enumerate(("A", "B")):
            ax = axes[i, j]
            _blend_band(ax)
            for fl, c in FLIGHTS.items():
                s = d.sel(tag, fl)
                x, m, lo, hi = _binned(dist[s], d.measured[s], edges, min_n=6)
                ax.errorbar(x, m, yerr=[m - lo, hi - m], fmt="o", ms=3.5, color=c, elinewidth=0.6, capsize=0)
                x, m, _, _ = _binned(dist[s], d.var[n]["predicted"][s], edges, min_n=6)
                ax.plot(x, m, lw=1.5, color=c, ls=STYLE[n]["ls"])
            ax.set_title(f"Tag {tag} — {SHORT[n]}", fontsize=8.5)
            if j == 0:
                ax.set_ylabel("dBm/Hz")
            if i == len(names) - 1:
                ax.set_xlabel("ground distance (m)")
    h = [Line2D([], [], marker="o", ls="", ms=4, color=c, label=f"measured, {fl}: median and quartiles")
         for fl, c in FLIGHTS.items()]
    h += [Line2D([], [], color=c, lw=1.5, label=f"model, {fl}") for fl, c in FLIGHTS.items()]
    fig.legend(handles=h, loc="lower center", ncol=2, fontsize=7.2, bbox_to_anchor=(0.5, -0.06))
    fig.tight_layout()
    return _png(fig)


def fig_per_flight(d) -> str:
    names = _models(d)
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.9), sharey=True)
    w = 0.8 / len(names)
    for ax, tag in zip(axes, ("A", "B")):
        for k, n in enumerate(names):
            med = [np.median(d.var[n]["residual"][d.sel(tag, fl)]) for fl in FLIGHTS]
            mad = [compare.spread(d.var[n]["residual"][d.sel(tag, fl)])["mad_db"] for fl in FLIGHTS]
            x = np.arange(3) + (k - (len(names) - 1) / 2) * w
            ax.bar(x, med, width=w * 0.9, color=STYLE[n]["color"], alpha=0.45 if n.startswith("lvl") else 0.9,
                   hatch="///" if n.startswith("lvl") else None, edgecolor="white", lw=0.5)
            ax.errorbar(x, med, yerr=mad, fmt="none", ecolor=INK_2, elinewidth=0.7)
        ax.axhline(0, color=INK_2, lw=0.8)
        ax.set_xticks(range(3), [f"{fl}\n({FLIGHT_M[fl]:.0f} m)" for fl in FLIGHTS])
        ax.set_title(f"Tag {tag}")
    axes[0].set_ylabel("dB")
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=STYLE[n]["color"], alpha=0.45 if n.startswith("lvl") else 0.9,
                                      hatch="///" if n.startswith("lvl") else None, label=d.labels[n]) for n in names],
               loc="upper center", ncol=2, fontsize=7.2, bbox_to_anchor=(0.5, -0.04))
    return _png(fig)


def fig_scatter(d) -> str:
    names = [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var] or ["lvl_two_ray", "lvl_full_forest"]
    fig, axes = plt.subplots(2, len(names), figsize=(2.6 * len(names) + 0.6, 5.4), sharex="row", sharey="row")
    axes = np.atleast_2d(axes).reshape(2, len(names))
    dist = d.geo["ground_distance_m"]
    for i, tag in enumerate(("A", "B")):
        s = d.sel(tag)
        lo, hi = np.percentile(d.measured[s], [0.5, 99.8])
        for j, n in enumerate(names):
            ax = axes[i, j]
            p = d.var[n]["predicted"][s]
            sc = ax.scatter(p, d.measured[s], c=np.minimum(dist[s], 800), s=3, cmap="viridis_r", vmin=0, vmax=800, lw=0, alpha=0.7)
            ax.plot([lo - 10, hi + 10], [lo - 10, hi + 10], color=INK, lw=0.8)
            ax.set_xlim(lo - 8, hi + 8)
            ax.set_ylim(lo - 8, hi + 8)
            st = compare.spread(d.var[n]["residual"][s])
            ax.text(0.03, 0.97, f"MAD {st['mad_db']:.1f} dB\nRMS {st['rms_db']:.1f} dB", transform=ax.transAxes,
                    va="top", fontsize=7.5, color=INK)
            ax.set_title(f"{tag} · {SHORT[n]}", fontsize=8)
            if j == 0:
                ax.set_ylabel("measured (dBm/Hz)")
    fig.supxlabel("model, after the tag's offset (dBm/Hz)", fontsize=8.5)
    cb = fig.colorbar(sc, ax=axes, shrink=0.8, pad=0.02)
    cb.set_label("ground distance (m)")
    return _png(fig)


def fig_hist(d) -> str:
    names = _models(d)
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.8), sharey=True)
    bins = np.arange(-35, 45, 1.5)
    for ax, tag in zip(axes, ("A", "B")):
        for n in names:
            r = d.var[n]["residual"][d.sel(tag)]
            ax.hist(r[np.isfinite(r)], bins=bins, histtype="step", lw=1.4, color=STYLE[n]["color"],
                    ls=STYLE[n]["ls"], density=True)
        ax.axvline(0, color=INK_2, lw=0.8)
        ax.set_title(f"Tag {tag}")
        ax.set_xlabel("measured − model (dB)")
    axes[0].set_ylabel("fraction of pulses per dB")
    fig.legend(handles=_model_handles(d, names), loc="upper center", ncol=2, fontsize=7.2, bbox_to_anchor=(0.5, -0.04))
    return _png(fig)


def fig_angle(d) -> str:
    names = _models(d)
    dep = -d.geo["elevation_at_drone_deg"]
    bins = compare.ANGLE_BINS_DEG
    fig, axes = plt.subplots(1, 3, figsize=(7.8, 2.9))
    centers = 0.5 * (np.array(bins[:-1]) + np.array(bins[1:]))
    for ax, tag in zip(axes[:2], ("A", "B")):
        s = d.sel(tag)
        for n in names:
            rows = compare.angle_bin_offsets(dep[s], d.measured[s], d.var[n]["predicted"][s], bins)
            off = np.array([r["offset_db"] for r in rows])
            se = np.array([r["se_db"] for r in rows])
            ax.errorbar(centers, off, yerr=se, lw=1.4, marker="o", ms=3, capsize=0, **STYLE[n])
        ax.axhline(0, color=INK_2, lw=0.8)
        ax.set_title(f"Tag {tag}: residual by angle")
        ax.set_xlabel("angle below the drone's horizontal (°)")
    axes[0].set_ylabel("median residual ± standard error (dB)")
    ax = axes[2]
    for n in names:
        a = compare.angle_bin_offsets(dep[d.sel("A")], d.measured[d.sel("A")], d.var[n]["power_dbm"][d.sel("A")], bins)
        b = compare.angle_bin_offsets(dep[d.sel("B")], d.measured[d.sel("B")], d.var[n]["power_dbm"][d.sel("B")], bins)
        diff = np.array([y["offset_db"] - x["offset_db"] for x, y in zip(a, b)])
        se = np.array([math.hypot(x["se_db"], y["se_db"]) for x, y in zip(a, b)])
        ax.errorbar(centers, diff, yerr=se, lw=1.4, marker="o", ms=3, capsize=0, **STYLE[n])
    ax.set_title("Tag B minus tag A")
    ax.set_xlabel("angle below the drone's horizontal (°)")
    ax.set_ylabel("difference of fitted offsets (dB)")
    fig.legend(handles=_model_handles(d, names), loc="lower center", ncol=3, fontsize=7.2, bbox_to_anchor=(0.5, -0.2))
    fig.tight_layout()
    return _png(fig)


def fig_far_near(d) -> str:
    names = [n for n in ("full_forest", "full_bare", "lvl_full_forest") if n in d.var]
    dist = d.geo["ground_distance_m"]
    fig, ax = plt.subplots(figsize=(7.0, 3.2))
    _blend_band(ax)
    for n in names:
        v = d.var[n]
        g = v["far_db"] - v["near_db"]
        s = d.fit & np.isfinite(g)
        ax.scatter(dist[s], g[s], s=2.5, color=STYLE[n]["color"], alpha=0.25, lw=0)
        x, m, lo, hi = _binned(dist[s], g[s], DIST_EDGES)
        ax.plot(x, m, lw=1.8, **STYLE[n], label=d.labels[n])
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.set_xlabel("ground distance (m)")
    ax.set_ylabel("terrain-model loss − two-ray loss (dB)")
    ax.set_title("Where the two models disagree (both tags; points are pulses, lines medians)")
    ax.set_xlim(240, 850)
    ax.legend(fontsize=7.5, loc="center right")
    return _png(fig)


def fig_profiles(d) -> str | None:
    if not PROFILES.exists():
        return None
    prof = json.loads(PROFILES.read_text())
    fig, axes = plt.subplots(2, 2, figsize=(7.8, 5.0))
    for ax, p in zip(axes.ravel(), prof):
        x = np.array(p["distance_m"])
        z = np.array(p["ground_amsl_m"])
        ax.fill_between(x, z.min() - 10, z, color="#c9b99a", lw=0)
        ax.fill_between(x, z, z + 15.0, color="#7fb77e", alpha=0.45, lw=0, label="clutter as configured: forest, 15 m")
        tz = z[0] + p["tag_height_agl_m"]
        ax.plot([0, x[-1]], [tz, p["drone_amsl_m"] - 5.0], color=INK, lw=0.9, label="direct path to the drone antenna")
        ax.plot(0, tz, "*", ms=10, color="#ec4647", mec=INK, mew=0.5)
        ax.plot(x[-1], p["drone_amsl_m"] - 5.0, "v", ms=6, color=INK)
        ax.set_title(f"Tag {p['tag']}, {p['label']} pulse ({p['flight_id'].rsplit('-', 1)[-1]})")
        ax.set_xlabel("distance from the tag (m)")
        ax.set_ylabel("height above sea level (m)")
        ax.set_ylim(z.min() - 10, max(z.max() + 20, p["drone_amsl_m"] + 5))
    axes[0, 0].legend(fontsize=7, loc="upper left")
    fig.tight_layout()
    return _png(fig)


def fig_slope(d) -> str | None:
    if "two_ray" not in d.var:
        return None
    dist = d.geo["ground_distance_m"]
    fig, axes = plt.subplots(1, 3, figsize=(7.8, 2.8))
    s = d.fit
    slope = d.var["two_ray"]["slope_deg"]
    ax = axes[0]
    ax.hist(slope[s & np.isfinite(slope)], bins=np.arange(-20, 21, 1), color="#257de0", alpha=0.85)
    ax.set_xlabel("near model's plane slope (°; + uphill toward drone)")
    ax.set_ylabel("pulses")
    ax.set_title("Ground slope under the paths")
    ax = axes[1]
    diff = d.var["two_ray"]["power_dbm"] - d.var["lvl_two_ray"]["power_dbm"]
    ax.scatter(dist[s], diff[s], s=2.5, c=slope[s], cmap=DIVERGING, vmin=-12, vmax=12, lw=0)
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.set_xlabel("ground distance (m)")
    ax.set_ylabel("sloped − level two-ray (dB)")
    ax.set_ylim(-4, 10)
    ax.set_title("Change from the level plane")
    ax.set_xlim(0, 800)
    ax = axes[2]
    ax.scatter(slope[s], diff[s], s=2.5, color="#257de0", alpha=0.4, lw=0)
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.set_xlabel("plane slope (°)")
    ax.set_ylabel("sloped − level two-ray (dB)")
    ax.set_ylim(-4, 10)
    ax.set_title("Change against slope")
    fig.tight_layout()
    return _png(fig)


def fig_residual_map(d) -> str:
    en = _enu(d)
    names = [n for n in ("two_ray", "full_forest") if n in d.var] or ["lvl_two_ray", "lvl_full_forest"]
    fig, axes = plt.subplots(len(names), 2, figsize=(7.4, 3.5 * len(names)), sharex=True, sharey=True)
    axes = np.atleast_2d(axes)
    for i, n in enumerate(names):
        for j, tag in enumerate(("A", "B")):
            ax = axes[i, j]
            s = d.sel(tag)
            r = d.var[n]["residual"][s]
            order = np.argsort(np.abs(r))
            sc = ax.scatter(en["east"][s][order], en["north"][s][order], c=r[order], s=4, cmap=DIVERGING,
                            vmin=-20, vmax=20, lw=0)
            te, tn = en["tags"][tag]
            ax.plot(te, tn, "*", ms=11, color="#ffd400", mec=INK, mew=0.6)
            for rr, lsty in ((250, ":"), (500, "--")):
                ax.add_patch(plt.Circle((te, tn), rr, fill=False, ls=lsty, lw=0.7, color=INK_2))
            ax.set_aspect("equal")
            ax.set_title(f"Tag {tag} — {SHORT[n]}", fontsize=8)
    cb = fig.colorbar(sc, ax=axes, shrink=0.7, pad=0.02)
    cb.set_label("residual, measured − model (dB): red = heard more than predicted")
    return _png(fig)


# --- equations and tables -------------------------------------------------------------------------


def eq(tex: str, display: bool = True) -> str:
    from latex2mathml.converter import convert

    return convert(tex, display="block" if display else "inline")


def _f(v, nd=1):
    return "–" if v is None or not np.isfinite(v) else f"{v:.{nd}f}"


def summary_rows(d):
    rows = []
    for n in _models(d):
        for tag in ("A", "B"):
            st = compare.spread(d.var[n]["residual"][d.sel(tag)])
            rows.append((n, tag, d.var[n]["offset"][tag], st))
    return rows


def band_rows(d):
    dist = d.geo["ground_distance_m"]
    bands = ((0, 100), (100, 250), (250, 400), (400, 2000))
    out = []
    for n in _models(d):
        for tag in ("A", "B"):
            meds = []
            for a, b in bands:
                s = d.sel(tag) & (dist >= a) & (dist < b)
                meds.append((np.median(d.var[n]["residual"][s]) if s.any() else np.nan, int(s.sum())))
            out.append((n, tag, meds))
    return bands, out


def flight_rows(d):
    out = []
    for n in _models(d):
        for tag in ("A", "B"):
            out.append((n, tag, [np.median(d.var[n]["residual"][d.sel(tag, fl)]) for fl in FLIGHTS]))
    return out


def table(headers, rows, cls="") -> str:
    h = "".join(f"<th>{html.escape(x)}</th>" for x in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>'


def swatch(d, n) -> str:
    st = STYLE[n]
    dash = "dashed" if n.startswith("lvl") else "solid"
    return (f'<span class="sw" style="border-top:3px {dash} {st["color"]}"></span>{html.escape(d.labels[n])}')


def sensitivity_table() -> str:
    import csv

    with open(COMPARISON / "variants.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    by = {}
    for r in rows:
        by.setdefault((r["variant"], r["description"]), {})[r["tag"]] = r
    out = []
    for (v, desc), t in by.items():
        out.append((html.escape(desc), t["A"]["mad_db"], t["B"]["mad_db"], t["A"]["p10_p90_db"], t["B"]["p10_p90_db"],
                    t["A"]["far_minus_near_median_db"]))
    return table(["Variant (one change from task w2-2's baseline; level plane, 31 m profiles)",
                  "MAD A (dB)", "MAD B (dB)", "10–90% A (dB)", "10–90% B (dB)", "far − near, blend band (dB)"], out, "num")


PULSE_INTERVAL_S = 1.505  # validation/cumbria/tags.yaml, both tags


def detection_fraction(d):
    """Share of the tag's pulses that were heard, by ground distance, from the gaps between
    consecutive confirmed pulses: a gap of k intervals means k - 1 pulses were missed, placed
    at the mean distance of the two pulses either side. Gaps over 60 s (turns away, the end of
    a leg) are left out, because nothing says the drone was in range then."""
    dist = d.geo["ground_distance_m"]
    heard = {t: [] for t in ("A", "B")}
    missed = {t: [] for t in ("A", "B")}
    for tag in ("A", "B"):
        for fl in FLIGHTS:
            s = np.flatnonzero(d.sel(tag, fl, fit=False))
            s = s[np.argsort(d.pulses.utc_unix_s[s])]
            t = d.pulses.utc_unix_s[s]
            heard[tag].extend(dist[s])
            for a, b, g in zip(s[:-1], s[1:], np.diff(t)):
                k = int(round(g / PULSE_INTERVAL_S))
                if 1 < k and g <= 60.0:
                    missed[tag].extend([0.5 * (dist[a] + dist[b])] * (k - 1))
    return {t: (np.array(heard[t]), np.array(missed[t])) for t in heard}


def fig_detection(d) -> str:
    frac = detection_fraction(d)
    fig, ax = plt.subplots(figsize=(6.6, 2.8))
    for tag, c in (("A", "#257de0"), ("B", "#f47230")):
        h, m = frac[tag]
        xs, ys = [], []
        for a, b in zip(DIST_EDGES[:-1], DIST_EDGES[1:]):
            nh = ((h >= a) & (h < b)).sum()
            nm = ((m >= a) & (m < b)).sum()
            if nh + nm >= 15:
                xs.append(0.5 * (a + b))
                ys.append(100.0 * nh / (nh + nm))
        ax.plot(xs, ys, marker="o", ms=3, lw=1.6, color=c, label=f"tag {tag}")
    _blend_band(ax)
    ax.set_ylim(0, 105)
    ax.set_xlim(0, 850)
    ax.set_xlabel("ground distance (m)")
    ax.set_ylabel("% of pulses heard")
    ax.set_title("Pulses heard, from gaps in the pulse sequence (all three flights)")
    ax.legend(fontsize=7.5)
    return _png(fig)


# --- the page -------------------------------------------------------------------------------------

CSS = """
:root { --ink:#191919; --ink2:#5c5c5c; --rule:#dedede; --accent:#3f22a8; --bg:#ffffff; --note:#f6f4fd; }
* { box-sizing: border-box; }
body { font: 15px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
       color: var(--ink); background: var(--bg); margin: 0; }
main { max-width: 900px; margin: 0 auto; padding: 32px 28px 80px; }
h1 { font-size: 28px; line-height: 1.2; margin: 0 0 6px; }
h2 { font-size: 21px; margin: 44px 0 10px; padding-top: 10px; border-top: 2px solid var(--ink); }
h3 { font-size: 16.5px; margin: 28px 0 6px; }
p, li { max-width: 72ch; }
.meta { color: var(--ink2); font-size: 13px; margin-bottom: 18px; }
.lead { font-size: 16.5px; }
figure { margin: 18px 0 26px; break-inside: avoid; page-break-inside: avoid; }
figure img { width: 100%; height: auto; display: block; border: 1px solid var(--rule); }
figcaption { font-size: 13px; color: var(--ink2); margin-top: 6px; max-width: 80ch; }
figcaption b { color: var(--ink); }
table { border-collapse: collapse; font-size: 13px; margin: 10px 0 20px; break-inside: avoid; }
th, td { padding: 4px 9px; border-bottom: 1px solid var(--rule); text-align: left; vertical-align: top; }
th { border-bottom: 1.5px solid var(--ink); font-weight: 600; }
table.num td:not(:first-child):not(:nth-child(2)) { text-align: right; font-variant-numeric: tabular-nums; }
.sw { display: inline-block; width: 22px; margin: 0 6px 3px 0; vertical-align: middle; }
.box { background: var(--note); border-left: 3px solid var(--accent); padding: 10px 16px; margin: 16px 0; }
.eq { margin: 10px 0 4px; overflow-x: auto; }
.eqnote { font-size: 13px; color: var(--ink2); margin: 0 0 14px; }
math[display="block"] { font-size: 1.08em; }
code { font-size: 0.92em; background: #f3f3f3; padding: 1px 4px; border-radius: 3px; }
nav ol { font-size: 14px; margin-top: 4px; }
@media print {
  body { font-size: 10.5pt; }
  main { max-width: none; padding: 0; }
  h2 { break-after: avoid; }
  h3 { break-after: avoid; }
  a { color: inherit; text-decoration: none; }
}
@page { size: letter; margin: 16mm 14mm; }
"""


def build_html(d, figs: dict[str, str | None], commit: str) -> str:
    dist = d.geo["ground_distance_m"]
    n_all, n_fit = len(d.pulses), int(d.fit.sum())
    per = {(t, fl): int(((d.pulses.tag == t) & (d.flight == fl)).sum()) for t in ("A", "B") for fl in FLIGHTS}
    rerun = d.rerun_available
    S = {(n, t): compare.spread(d.var[n]["residual"][d.sel(t)]) for n in _models(d) for t in ("A", "B")}

    def med_band(n, tag, a, b):
        s = d.sel(tag) & (dist >= a) & (dist < b)
        return float(np.median(d.var[n]["residual"][s])) if s.any() else np.nan

    tr = "two_ray" if rerun else "lvl_two_ray"
    ff = "full_forest" if rerun else "lvl_full_forest"
    near_range = max(abs(med_band(tr, t, a, b)) for t in ("A", "B")
                     for a, b in ((50, 100), (100, 150), (150, 200), (200, 250), (250, 300), (300, 400), (400, 500)))
    fl_meds = {t: [np.median(d.var[tr]["residual"][d.sel(t, fl)]) for fl in FLIGHTS] for t in ("A", "B")}
    fl_spread = max(max(v) - min(v) for v in fl_meds.values())
    g = d.var[ff]["far_db"] - d.var[ff]["near_db"]
    gs = d.fit & np.isfinite(g) & (dist > 250)
    gap_ff = float(np.median(g[gs]))
    gap_fb = None
    if "full_bare" in d.var:
        g2 = d.var["full_bare"]["far_db"] - d.var["full_bare"]["near_db"]
        gap_fb = float(np.median(g2[d.fit & np.isfinite(g2) & (dist > 250)]))
    far_ff = {t: med_band(ff, t, 400, 2000) for t in ("A", "B")}
    dep = -d.geo["elevation_at_drone_deg"]
    a_rows = compare.angle_bin_offsets(dep[d.sel("A")], d.measured[d.sel("A")], d.var[tr]["power_dbm"][d.sel("A")])
    b_rows = compare.angle_bin_offsets(dep[d.sel("B")], d.measured[d.sel("B")], d.var[tr]["power_dbm"][d.sel("B")])
    bma = [y["offset_db"] - x["offset_db"] for x, y in zip(a_rows, b_rows)]

    frac = detection_fraction(d)
    heard_min = 100.0
    for h, m in frac.values():
        for lo, hi in zip(DIST_EDGES[:-1], DIST_EDGES[1:]):
            nh, nm = ((h >= lo) & (h < hi)).sum(), ((m >= lo) & (m < hi)).sum()
            if nh + nm >= 15:
                heard_min = min(heard_min, 100.0 * nh / (nh + nm))

    parts = []
    P = parts.append
    P("<h1>Predicted and measured signal at Graythwaite, Cumbria</h1>")
    P(f'<div class="meta">uavrt_sim validation report · built {dt.date.today().isoformat()} from commit '
      f"<code>{html.escape(commit)}</code> · {n_all:,} pulses from the 200, 300 and 400 ft flights of "
      f"2025-11-21 · generated by <code>validation/cumbria/report/build_report.py</code></div>")
    if not rerun:
        P('<div class="box"><b>Draft.</b> This build uses only task w2-2\'s saved per-pulse results, '
          "computed with the level ground plane (pull request #18). The rerun with the current models, "
          "no clutter, and the sloped plane needs the lidar and has not been run yet.</div>")

    P("<h2 class='summary'>Summary</h2>")
    P("<ul class='lead'>")
    P(f"<li><b>Every altitude was used.</b> All three survey flights over the two tags (61, 91 and 122 m above "
      f"take-off) are in the comparison: {n_all:,} confirmed pulses, of which {n_fit:,} were fitted. The other "
      f"{n_all - n_fit} pulses were heard with the drone less than 6 m above take-off.</li>")
    P(f"<li><b>The two-ray model alone matches the shape of the measurements.</b> After one constant offset "
      f"per tag, its median residual stays within ±{near_range:.1f} dB of zero in every distance band from 50 to "
      f"500 m. The median residuals of the three flights differ by at most {fl_spread:.1f} dB for either tag, so "
      f"the model also gets the change with height right. The typical scatter about the model (MAD) is "
      f"{S[(tr, 'A')]['mad_db']:.1f} dB for tag A and {S[(tr, 'B')]['mad_db']:.1f} dB for tag B.</li>")
    P(f"<li><b>The full model, as the site is configured, predicts too little signal beyond the blend.</b> "
      f"Its median residual beyond 400 m is {far_ff['A']:+.1f} dB (tag A) and {far_ff['B']:+.1f} dB (tag B). "
      f"There, P.1812's loss exceeds the two-ray loss by a median {gap_ff:.1f} dB"
      + (f"; with the clutter removed the gap is {gap_fb:.1f} dB" if gap_fb is not None else "")
      + ". The site file's clutter, forest 15 m high on every lidar point, was a guess.</li>")
    if "full_bare" in d.var:
        P(f"<li><b>Without the clutter, the full model does as well as the two-ray model:</b> MAD "
          f"{S[('full_bare', 'A')]['mad_db']:.1f} dB (tag A) and {S[('full_bare', 'B')]['mad_db']:.1f} dB (tag B), with "
          f"P.1812 a median {gap_fb:.1f} dB from the two-ray model where both apply. At these distances (under "
          f"{np.nanmax(dist[d.fit]):.0f} m) P.1812 over bare ground adds little to the two-ray loss.</li>")
    P(f"<li><b>Tag B is heard more strongly than predicted when the drone is steeply above it.</b> Tag B minus "
      f"tag A is {bma[-1]:.1f} dB at 60–90° below the drone against {np.nanmedian(bma[:-1]):.1f} dB (median) at "
      f"shallower angles. No model setting tried explains it; it most likely comes from the tag in its burrow.</li>")
    P("<li><b>What this cannot show:</b> absolute level. The tags' transmit power is unknown, so every "
      "comparison here is of shape, after one fitted offset per tag.</li>")
    P("</ul>")

    P("@@NAV@@")

    # 1 ------------------------------------------------------------------------------------------
    P("<h2>The flights and the data</h2>")
    P("<p>On 2025-11-21 the drone flew the same survey pattern three times over two radio tags hidden under "
      "pine marten burrow sites near Graythwaite, on the west side of Windermere. Tag A (173.705 MHz) was under a "
      "tree's root ball and tag B (173.874 MHz) under rocks. The receiving antenna was a half-wave whip hanging on "
      "15 ft of cable under the drone. The dataset (task w1-5, <code>validation/cumbria/</code>) keeps every "
      "confirmed pulse with the drone's position, height and attitude at the moment it arrived.</p>")
    P(table(["Flight", "Height above take-off", "Pulses, tag A", "Pulses, tag B"],
            [(fl, f"{FLIGHT_M[fl]:.1f} m", per[("A", fl)], per[("B", fl)]) for fl in FLIGHTS], "num"))
    P(_figure(figs["site"], "Figure 1. The site.", "Flight tracks of the three flights (one dot per pulse) over a "
      "shaded relief of the 1 m Environment Agency lidar, sampled every 5 m, with 20 m contours. The three flights "
      "followed the same horizontal pattern, so the 400 ft track hides the others. Stars: the tags at "
      "their notebook positions. Dotted and dashed circles: 250 m and 500 m from each tag, where the near model hands "
      "over to the terrain model."))
    P(_figure(figs["measured_map"], "Figure 2. Measured signal.", "Each pulse at the drone's position, colored by "
      "the measured signal density; all three heights overlaid, strongest drawn on top."))

    # 2 ------------------------------------------------------------------------------------------
    P("<h2>What is compared</h2>")
    P("<p>The receiver logs, for each pulse, a signal-to-noise ratio and the noise density in the same frequency "
      "bin. Their sum is the measured signal density:</p>")
    P(eq(r"S_i = \mathrm{SNR}_i + N_{0,i} \quad [\mathrm{dBm/Hz}]"))
    P("<p>The model gives the median received power at the antenna terminals for an isotropic transmitter of "
      "EIRP 0 dBm (contract section 3):</p>")
    P(eq(r"P_i = \mathrm{EIRP} - L_{\mathrm{pol}} - L_{\mathrm{link},i} - L_{\mathrm{cable}} = -L_{\mathrm{link},i}"))
    P("<p class='eqnote'>EIRP, polarization loss and cable loss are set to 0 here; they are constants and end up in "
      "the offset.</p>")
    P("<p>Transmit power, the conversion from a pulse's power to the density in one bin, cable loss and any "
      "constant burrow loss are unknown, so each tag gets one offset, the median over its fitted pulses:</p>")
    P(eq(r"c_{\mathrm{tag}} = \operatorname{median}_{i \in \mathrm{tag}} \left( S_i - P_i \right), \qquad "
         r"r_i = S_i - \left( P_i + c_{\mathrm{tag}} \right)"))
    P("<p>A positive residual <i>r</i> means the receiver heard more than the model predicts. Spread is reported as "
      "the median absolute deviation, robust to the deep fades and occasional outliers in pulse data:</p>")
    P(eq(r"\mathrm{MAD} = \operatorname{median}_i \left| r_i - \operatorname{median}_j r_j \right|"))
    P("<p>For a normal distribution the standard deviation is 1.4826 MAD. Medians in bins carry the large-sample "
      "standard error (Kendall and Stuart, 1977, §10.10):</p>")
    P(eq(r"\mathrm{SE}\left[\operatorname{median}\right] = \sqrt{\pi/2}\;\frac{1.4826\,\mathrm{MAD}}{\sqrt{n}}"))
    P(f"<p><b>Fitted pulses.</b> {n_fit:,} of the {n_all:,} pulses: those with the drone at least 6 m above "
      "take-off. Below that the antenna, 5 m under the drone, is on or near the ground.</p>")

    # 3 ------------------------------------------------------------------------------------------
    P("<h2>The models</h2>")
    P("<h3>Geometry</h3>")
    P("<p>Drone height above sea level follows the contract (section 9, gap 3): the ground at the take-off point "
      "from the same elevation model, plus 0.3 m for the GPS antenna on the landed drone, plus the logged height "
      "above take-off. The receiving antenna is treated as a point 5.0 m below the drone: 4.57 m of cable plus a "
      "quarter wavelength to the middle of the half-wave element.</p>")
    P(eq(r"z_{\mathrm{ant}} = z_{\mathrm{ground}}(\mathrm{take\text{-}off}) + 0.3\,\mathrm{m} + h_{\mathrm{above\,take\text{-}off}} - 5.0\,\mathrm{m}"))
    P("<p>The tags are 0.05 m above the ground, horizontally polarized (whips lying on the ground), and isotropic. "
      "The drone antenna is an ideal half-wave dipole hanging straight down, whose gain toward each ray is applied "
      "separately.</p>")
    P("<h3>Near model: two rays over a plane</h3>")
    P("<p>A direct ray and one ray reflected from a smooth plane at the tag, by the image method (ITU-R P.528-5, "
      "equations 61–66, on a flat earth). With tag height <i>h</i><sub>t</sub>, antenna height "
      "<i>h</i><sub>r</sub> and distance <i>d</i>, all measured in the plane's frame:</p>")
    P(eq(r"r_1 = \sqrt{d^2 + (h_r - h_t)^2}, \quad r_2 = \sqrt{d^2 + (h_r + h_t)^2}, \quad "
         r"\psi = \arctan\frac{h_t + h_r}{d}, \quad \Delta = r_2 - r_1 = \frac{4 h_t h_r}{r_1 + r_2}"))
    P(eq(r"\frac{E}{E_0} = g_d + \Gamma(\psi)\, g_r \,\frac{r_1}{r_2}\, e^{-j k \Delta}, \qquad "
         r"L_{\mathrm{near}} = 20\log_{10}\frac{4\pi r_1}{\lambda} - 20\log_{10}\left|\frac{E}{E_0}\right|"))
    P("<p class='eqnote'><i>g</i><sub>d</sub>, <i>g</i><sub>r</sub>: drone-antenna amplitude gains toward the "
      "direct and reflected rays; <i>k</i> = 2π/λ. The free-space term is P.528-5 equation 25.</p>")
    P("<p>The ground reflects with the Fresnel coefficient for horizontal polarization (ITU-R P.527-6, equation 92) "
      "and the complex permittivity of wet ground (P.527-6 equations 58–70, silty loam, water content 0.5):</p>")
    P(eq(r"\Gamma_H(\psi) = \frac{\sin\psi - \sqrt{\varepsilon - \cos^2\psi}}{\sin\psi + \sqrt{\varepsilon - \cos^2\psi}}, "
         r"\qquad \varepsilon = \varepsilon' - j\,\frac{\sigma}{2\pi f \varepsilon_0}"))
    if rerun:
        P("<p><b>Sloped plane</b> (contract section 6, rule 6, since pull request #19). The plane passes through the "
          "tag's ground point and is tilted, along the path, to the least-squares slope of the terrain profile "
          "<i>(x<sub>k</sub>, Δz<sub>k</sub>)</i> between tag and drone, the same fit ITU-R P.1812 uses for its "
          "smooth-Earth surface (Annex 1, Attachment 1, §5.6.1), pinned at the tag:</p>")
        P(eq(r"\alpha = \arctan\frac{\sum_k x_k\,\Delta z_k}{\sum_k x_k^2}, \qquad "
             r"h_r = \Delta z\cos\alpha - d\sin\alpha, \qquad d' = d\cos\alpha + \Delta z\sin\alpha"))
        P("<p class='eqnote'>Δz: the antenna's height above the tag's ground point. Each ray's angle in the plane's "
          "frame is turned back into a world angle, <i>e</i> − α, for the drone antenna's gain. The earlier level "
          "plane is α = 0.</p>")
    P("<h3>Far model: ITU-R P.1812-8</h3>")
    P("<p>Beyond 250 m the terrain model is ITU-R P.1812-8 (through Py1812, checked against the ITU's 63 test "
      "profiles) over the lidar profile from tag to drone, at 50% of locations and 50% of time, with the site's "
      "refractivity (ΔN 40.4, N<sub>0</sub> 323.0). It includes diffraction over the terrain and, where clutter is "
      "set, the clutter's height on the profile. P.1812 does not accept antennas below 1 m, so the tag is placed at "
      "1 m and the two-ray model supplies the difference:</p>")
    P(eq(r"L_{\mathrm{far}}(h_t) = L_{\mathrm{P.1812}}(1\,\mathrm{m}) + L_{\mathrm{near}}(h_t) - L_{\mathrm{near}}(1\,\mathrm{m})"))
    P("<h3>The blend</h3>")
    P("<p>Between 250 and 500 m the two losses, in dB, are blended with a smoothstep weight (DESIGN.md §8):</p>")
    P(eq(r"w = \operatorname{clip}\!\left(\frac{d - 250}{500 - 250}, 0, 1\right), \quad s = 3w^2 - 2w^3, \quad "
         r"L_{\mathrm{link}} = (1 - s)\,L_{\mathrm{near}} + s\,L_{\mathrm{far}}"))
    P("<h3>Variants compared</h3>")
    P(table(["Variant", "What it is"],
            [(swatch(d, n), html.escape(d.notes[n] or ("Task w2-2's run: the ground plane level at the tag's ground, "
                                                        "terrain profiles at the GLO-30 spacing of 31 m.")))
             for n in _models(d)]))

    # 4 ------------------------------------------------------------------------------------------
    P("<h2>Signal against distance</h2>")
    P(_figure(figs["distance"], "Figure 3. Measured signal and the models against ground distance.",
              "Top: every fitted pulse, colored by flight, with the measured median in each distance bin (black) and each "
              "model's median after its offset. Bottom: median residual per bin, with the 25–75% range shaded for the "
              "current models. Gray band: the blend, 250–500 m. The vertical streak near 250 m is the climb after "
              "take-off, which is about that far from both tags."))
    bands, brows = band_rows(d)
    P(table(["Model", "Tag"] + [f"{a}–{b if b < 2000 else '…'} m" for a, b in bands],
            [(swatch(d, n), t, *[f"{_f(m)} <span style='color:#999'>({k})</span>" for m, k in meds]) for n, t, meds in brows],
            "num"))
    P("<p class='eqnote'>Median residual (dB) in each band; number of pulses in brackets.</p>")

    # 5 ------------------------------------------------------------------------------------------
    P("<h2>Each flight in time order</h2>")
    P("<p>The same data as the drone flew it: each leg toward and away from a tag shows as a rise and fall. "
      "Shading marks when the drone was in the blend band or beyond. The rise at the start of each panel is "
      "the climb after take-off, about 250 m from the tags.</p>")
    P(_figure(figs["along"], "Figure 4. Measured pulses and the models along each flight.",
              "Rows: the 200, 300 and 400 ft flights; columns: the two tags. Includes the pulses heard below 6 m, "
              "which were not fitted (start and end of each flight)."))

    # 6 ------------------------------------------------------------------------------------------
    P("<h2>The three heights</h2>")
    P(f"<p>Doubling the height from 61 to 122 m changes the measured signal less than the longer range alone "
      f"would suggest. In the two-ray model the reason is the ground reflection: with the tag on the ground, the "
      f"reflected ray adds more as the drone climbs, offsetting part of the extra range. The question is whether "
      f"each model reproduces the change. For the two-ray model the median residual per flight is "
      f"{', '.join(f'{v + 0.0:+.1f}'.replace('-0.0', '+0.0') for v in fl_meds['A'])} dB for tag A and "
      f"{', '.join(f'{v + 0.0:+.1f}'.replace('-0.0', '+0.0') for v in fl_meds['B'])} dB for tag B (200, 300, 400 ft).</p>")
    P(_figure(figs["altitude"], "Figure 5. Signal against distance, by flight height.",
              "Points: measured median and quartiles per distance bin for each flight. Lines: the model for the same "
              "pulses. One row per model; if a model gets the height dependence right, each colored line runs through "
              "its own points."))
    P(_figure(figs["per_flight"], "Figure 6. Median residual for each flight.", "Error bars: MAD within the flight."))

    # 7 ------------------------------------------------------------------------------------------
    P("<h2>Overall agreement</h2>")
    P(table(["Model", "Tag", "Offset (dB)", "n", "Median (dB)", "MAD (dB)", "10th–90th (dB)", "RMS (dB)"],
            [(swatch(d, n), t, _f(o, 1), st["n"], _f(st["median_db"], 2), _f(st["mad_db"]), _f(st["p10_p90_db"]),
              _f(st["rms_db"])) for n, t, o, st in summary_rows(d)], "num"))
    P("<p class='eqnote'>The offset is the fitted constant, measured density minus predicted power; it differs "
      "between models because their mean levels differ.</p>")
    P(_figure(figs["scatter"], "Figure 7. Measured against predicted, every fitted pulse.",
              "Black line: one to one. Color: ground distance. Points far below the line beyond 500 m in the "
              "configured model are the clutter effect of section 8."))
    P(_figure(figs["hist"], "Figure 8. Distribution of residuals.", "Normalized histograms of measured minus model."))

    # 8 ------------------------------------------------------------------------------------------
    P("<h2>Where the two models disagree</h2>")
    P("<p>The blend hides any disagreement between near and far models by averaging them. Plotting the two losses "
      "against each other where both are evaluated shows it directly.</p>")
    if gap_fb is not None and "lvl_full_forest" in d.var:
        gl = d.var["lvl_full_forest"]["far_db"] - d.var["lvl_full_forest"]["near_db"]
        gap_lvl = float(np.median(gl[d.fit & np.isfinite(gl) & (dist > 250)]))
        P(f"<p>Without clutter, P.1812 and the two-ray model agree to a median {gap_fb:.1f} dB beyond 250 m. With "
          f"the 15 m forest layer the gap is {gap_ff:.1f} dB, and it depends on how finely the profile is sampled: "
          f"task w2-2's run, with profile points every 31 m, gave {gap_lvl:.1f} dB. Between the two runs the near "
          f"model's plane also changed, by a median of about 1 dB (section 11), so most of that change is in P.1812. "
          f"A result that moves by {gap_ff - gap_lvl:.0f} dB with the sampling is a sign that a uniform 15 m layer "
          f"reaching to within a few meters of a tag on the ground is not a fair description of this site. The site's "
          f"clutter setting is the open question this comparison leaves.</p>")
    P(_figure(figs["far_near"], "Figure 9. Terrain-model loss minus two-ray loss, beyond 250 m.",
              "With the site's 15 m forest clutter, P.1812 adds tens of dB the measurements do not show (figure 3)."))
    if figs.get("profiles"):
        P(_figure(figs["profiles"], "Figure 10. The terrain under four paths.",
                  "Brown: lidar ground. Green: the 15 m clutter layer as configured. Line: the direct path from the tag "
                  "(star) to the drone antenna (triangle). With the layer in place the path starts inside it at "
                  "every pulse, since the tag is on the ground."))

    # 9 ------------------------------------------------------------------------------------------
    P("<h2>Angle, and the burrows</h2>")
    P("<p>A burrow can shield a tag more from some directions than others. Fitting the offset separately in bins of "
      "the angle at which the drone sees the tag shows whether anything the model misses depends on angle.</p>")
    P(_figure(figs["angle"], "Figure 11. Residual against the angle below the drone's horizontal.",
              "Left and middle: median residual in each angle bin, ± standard error. Right: tag B's fitted offset minus "
              "tag A's in each bin; a constant would mean a burrow loss independent of angle."))
    P(table(["Angle below horizontal"] + [f"{r['bin_lo_deg']:.0f}–{r['bin_hi_deg']:.0f}°" for r in a_rows],
            [("pulses, A / B", *[f"{x['n']} / {y['n']}" for x, y in zip(a_rows, b_rows)]),
             (f"B − A, {d.labels[tr]} (dB)", *[_f(v) for v in bma])], "num"))

    # 10 -----------------------------------------------------------------------------------------
    P("<h2>Residuals on the map</h2>")
    P(_figure(figs["resid_map"], "Figure 12. Residuals at the drone's position.",
              "Red: heard more than predicted; blue: less. Circles at 250 and 500 m from the tag."))

    if figs.get("slope"):
        P("<h2>Level against sloped ground plane</h2>")
        sl = d.var["two_ray"]["slope_deg"][d.fit]
        dd = (d.var["two_ray"]["power_dbm"] - d.var["lvl_two_ray"]["power_dbm"])[d.fit]
        p5, p50, p95 = np.nanpercentile(sl, [5, 50, 95])
        q5, q50, q95 = np.nanpercentile(dd, [5, 50, 95])
        nclamp = int(d.var["two_ray"]["clamped"][d.fit].sum()), int(d.var["lvl_two_ray"]["clamped"][d.fit].sum())
        P(f"<p>Pull request #19 tilts the near model's plane to the terrain. Under these flights the slopes are "
          f"gentle: median {p50:+.1f}°, 90% between {p5:+.1f}° and {p95:+.1f}° (negative: the ground falls from the "
          f"tag toward the drone). The tilt raises the two-ray prediction by a median {q50:+.1f} dB (5th to 95th "
          f"percentile {q5:+.1f} to {q95:+.1f} dB), mostly on the steeper paths. Pulses with the antenna below the "
          f"plane: {nclamp[0]} with the sloped plane, {nclamp[1]} with the level one; the drone was far enough up "
          f"that the 50 dB steps found in the signal volumes (task w2-1, at 10 m above the ground) do not arise "
          f"here. The residual spread changes little (section 7).</p>")
        P(_figure(figs["slope"], "Figure 13. What the sloped plane changes.",
                  "Left: the fitted slope under each fitted pulse's path. Middle: two-ray power with the sloped plane "
                  "minus with the level plane, against distance, colored by slope (red uphill toward the drone, blue "
                  "downhill). Right: the same difference against slope."))

    # 12 -----------------------------------------------------------------------------------------
    P("<h2>Other model settings</h2>")
    P("<p>Task w2-2 also ran one change at a time from its baseline (level plane, forest clutter). These were not "
      "rerun for this report.</p>")
    P(sensitivity_table())

    P("<h2>Pulses heard and missed</h2>")
    P("<p>Only pulses the detector confirmed are in the data. Where the signal is near the detection threshold, "
      "weak pulses are missed and the median of those heard is biased upward. The gaps in each tag's pulse "
      "sequence show where this happens.</p>")
    P(_figure(figs["detection"], "Figure 14. Share of pulses heard against distance.",
              "A gap of k pulse intervals (1.505 s) between confirmed pulses counts k − 1 missed pulses, placed at "
              "the mean distance of the pulses either side. Gaps over 60 s are left out."))

    P("<h2>Limits of this comparison</h2>")
    P("<ul>"
      "<li><b>Absolute level is not tested.</b> Transmit power, cable loss and the receiver's calibration are "
      "unknown; one offset per tag absorbs them.</li>"
      f"<li><b>Detection bias</b> is small here: by the gaps in the pulse sequence, at least {heard_min:.0f}% of "
      "each tag's pulses were heard in every distance bin with enough pulses to say (figure 14). Where pulses "
      "are missed, the measured median is biased upward. Gaps longer than 60 s are not counted, so a tag lost "
      "for a whole leg would not show.</li>"
      "<li><b>Tag positions</b> are from a phone or handheld GPS under trees; task w2-2 found that moves of up to "
      "5 m change the residual spread by under 0.7 dB.</li>"
      "<li><b>Heights.</b> Drone heights come from the take-off ground plus the logged height; the 0.3 m GPS height "
      "and the 5.0 m antenna drop are not measured. The tags' heights (0.05 m) and orientation are assumptions.</li>"
      "<li><b>Fading</b> is not modeled; the residual spread of about 4–6 dB MAD includes it, and bounds it from "
      "above.</li>"
      "<li><b>One site, one day, two tags.</b></li>"
      "</ul>")

    P("<h2>Rebuilding this report</h2>")
    P("<p>From the repository root, with the Graythwaite lidar in the shared data folder:</p>"
      "<pre><code>python validation/cumbria/report/build_report.py --rerun   # models at every pulse\n"
      "python validation/cumbria/report/build_report.py           # figures, report.html, report.pdf</code></pre>"
      "<p>Sources: ITU-R P.527-6 (09/2021); ITU-R P.528-5 (09/2021); ITU-R P.1812-8 (2025) through Py1812 commit "
      "6c9061d; Kendall and Stuart, <i>The Advanced Theory of Statistics</i>, vol. 1, 4th ed. (1977); Rousseeuw and "
      "Croux, JASA 88 (1993) 1273. Data: <code>validation/cumbria/</code> (task w1-5); statistics and baseline "
      "scenario: <code>validation/cumbria/comparison/</code> (task w2-2).</p>")

    body = "\n".join(parts)
    titles = []

    def number(m):
        titles.append(m.group(1))
        return f'<h2 id="s{len(titles)}">{len(titles)}. {m.group(1)}</h2>'

    body = re.sub(r"<h2>(.*?)</h2>", number, body)
    nav = "".join(f'<li><a href="#s{i + 1}">{t}</a></li>' for i, t in enumerate(titles))
    body = body.replace("@@NAV@@", f"<nav><b>Contents</b><ol>{nav}</ol></nav>")
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width, initial-scale=1'><title>Graythwaite validation report</title>"
            f"<style>{CSS}</style></head><body><main>{body}</main></body></html>")


def _figure(png: str | None, title: str, caption: str) -> str:
    if not png:
        return ""
    return (f'<figure><img alt="{html.escape(title)}" src="data:image/png;base64,{png}">'
            f"<figcaption><b>{html.escape(title)}</b> {html.escape(caption)}</figcaption></figure>")


def _commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def _chrome() -> str | None:
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        if shutil.which(name):
            return shutil.which(name)
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    return str(mac) if mac.exists() else None


def build() -> None:
    d = Data()
    figs = {
        "site": fig_site(d), "measured_map": fig_measured_map(d), "distance": fig_distance(d),
        "along": fig_along_track(d), "altitude": fig_altitude(d), "per_flight": fig_per_flight(d),
        "scatter": fig_scatter(d), "hist": fig_hist(d), "far_near": fig_far_near(d), "profiles": fig_profiles(d),
        "angle": fig_angle(d), "resid_map": fig_residual_map(d), "slope": fig_slope(d),
        "detection": fig_detection(d),
    }
    page = build_html(d, figs, _commit())
    out = HERE / "report.html"
    out.write_text(page)
    log.info("wrote %s (%.1f MB)", out, out.stat().st_size / 1e6)
    chrome = _chrome()
    if chrome:
        pdf = HERE / "report.pdf"
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf}", out.as_uri()], check=True, capture_output=True, timeout=180)
        log.info("wrote %s (%.1f MB)", pdf, pdf.stat().st_size / 1e6)
    else:
        log.warning("Chrome not found: no PDF")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rerun", action="store_true", help="evaluate the models at every pulse (needs the lidar)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.rerun:
        rerun()
    build()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
