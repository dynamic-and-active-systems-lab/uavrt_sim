"""Build the validation report (Graythwaite flights and the found tags): report.html (self-contained) and report.pdf.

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
TRACK_PREDICTIONS = HERE / "track_predictions.csv.gz"
TERRAIN = HERE / "terrain.npz"
PROFILES = HERE / "profiles.json"
META = HERE / "meta.json"
TERRAIN_STEP_M = 5.0  # map grid for the figures only

# Variants evaluated with the current link model. Each changes one thing from task w2-2's
# baseline scenario (validation/cumbria/comparison/scenario.yaml).
VARIANTS = (
    ("full_forest", "Full model, forest clutter on the path (old default)", "two-ray inside 250 m, "
     "P.1812 beyond 500 m, blended between; the site's forest clutter, 15 m, on every lidar point of "
     "the path (propagation.path_clutter: true; the default until 2026-12-07)"),
    ("full_bare", "Full model (current default)", "as above, with no clutter on the path, so P.1812 "
     "sees the bare lidar ground (contract section 6, rule 3)"),
    ("two_ray", "Two-ray alone", "the near model at every distance (blend pushed beyond the "
     "farthest pulse)"),
)
# Variants from task w2-2's run (level near plane, terrain profiles at 31 m).
LEVEL_VARIANTS = (
    ("lvl_full_forest", "Full model, forest clutter on the path, level plane (#18)", ""),
    ("lvl_two_ray", "Two-ray alone, level plane (#18)", ""),
)
SHORT = {"full_forest": "Full, path clutter (old)", "full_bare": "Full model (default)",
         "two_ray": "Two-ray alone", "lvl_full_forest": "Full, forest, level (#18)",
         "lvl_two_ray": "Two-ray, level (#18)"}
KINDS = ("survey", "range_line", "long_range")
KIND_LABEL = {"survey": "surveys", "range_line": "range line", "long_range": "long-range flight"}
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

    pulses = compare.load_pulses(kinds=None)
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
    _write_track_predictions(scenarios, dem, flights)
    _write_terrain(dem, pulses, base)
    _write_profiles(dem, terrain, pulses, cols, base)


def load_tracks(kinds=("range_line", "long_range")):
    """tracks.csv rows of the given flight kinds with the drone airborne (more than 5 m above
    take-off, the rule task w2-4 used for expected pulses), as arrays."""
    import csv

    flights = compare.load_flights()
    keep = {fid for fid, fl in flights.items() if fl.get("kind", "survey") in kinds}
    with open(compare.DATASET / "tracks.csv", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["flight_id"] in keep and float(r["drone_above_takeoff_m"]) > 5.0]
    out = {k: np.array([r[k] for r in rows]) for k in ("flight_id", "utc_time")}
    for k in ("utc_unix_s", "drone_lat_deg", "drone_lon_deg", "drone_above_takeoff_m", "roll_deg", "pitch_deg", "yaw_deg"):
        out[k] = np.array([float(r[k]) for r in rows])
    return out


def _write_track_predictions(scenarios, dem, flights) -> None:
    """Every model at every airborne second of the range line and the long-range flight, for
    both tags: where pulses were expected, heard or not."""
    import csv

    from uavrt_sim.models import link
    from uavrt_sim.models.types import Attitude, GeoPoint

    tr = load_tracks()
    n = len(tr["utc_unix_s"])
    ground = {fid: float(dem.elevation_amsl_m(fl["takeoff_point"]["lat_deg"], fl["takeoff_point"]["lon_deg"]))
              for fid, fl in flights.items()}
    amsl = np.array([ground[f] for f in tr["flight_id"]]) + compare.GPS_ANTENNA_ON_LANDED_DRONE_M + tr["drone_above_takeoff_m"]
    cols = {}
    for name, sc in scenarios.items():
        lk = link.Link(sc, dem=dem)
        for tag in sc.tags:
            pw = np.full(n, np.nan)
            dist = np.full(n, np.nan)
            for i in range(n):
                r = lk.received_power(tag, GeoPoint(float(tr["drone_lat_deg"][i]), float(tr["drone_lon_deg"][i]), float(amsl[i])),
                                      Attitude(float(tr["roll_deg"][i]), float(tr["pitch_deg"][i]), float(tr["yaw_deg"][i])))
                pw[i] = r.received_power_dbm
                dist[i] = r.ground_distance_m
            cols[f"{name}__{tag.id}__power_dbm"] = pw
            cols[f"{tag.id}__ground_distance_m"] = dist
        log.info("track %s done", name)
    with gzip.open(TRACK_PREDICTIONS, "wt", newline="") as f:
        w = csv.writer(f)
        keys = list(cols)
        w.writerow(["flight_id", "utc_unix_s", "drone_above_takeoff_m"] + keys)
        for i in range(n):
            w.writerow([tr["flight_id"][i], f"{tr['utc_unix_s'][i]:.3f}", f"{tr['drone_above_takeoff_m'][i]:.2f}"]
                       + [f"{cols[k][i]:.4f}" if np.isfinite(cols[k][i]) else str(cols[k][i]) for k in keys])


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
        self.pulses = compare.load_pulses(kinds=None)
        p = self.pulses
        flights = compare.load_flights()
        self.kind = np.array([flights[f].get("kind", "survey") for f in p.flight_id])
        # fit_all: every flight's fitted pulses; fit: the surveys' only, which most sections use.
        self.fit_all = p.above_takeoff_m >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M
        self.fit = self.fit_all & (self.kind == "survey")
        self.measured = p.measured_dbm_per_hz
        self.flight = np.array([f.removeprefix("cumbria-2025-11-21-") for f in p.flight_id])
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
            base_rows = list(csv.DictReader(f))
        # Task w2-2's run covers the survey flights only; other flights get no level-plane values.
        index = {(r["utc_time"], r["tag"]): r for r in base_rows}
        rows = [index.get((t, g)) for t, g in zip(self.pulses.utc_time, self.pulses.tag)]
        assert sum(r is not None for r in rows) == len(base_rows)

        def col(k):
            return np.array([float(r[k]) if r is not None and r[k] != "" else np.nan for r in rows])

        near = col("near_loss_db")
        # Task w2-2's scenario has EIRP, polarization loss and cable loss all 0, so the received
        # power is minus the blended link loss, and the two-ray-alone power is minus the near loss.
        self.var["lvl_full_forest"] = {"power_dbm": col("received_power_dbm"), "near_db": near,
                                       "far_db": col("far_loss_db"), "weight": col("blend_weight"),
                                       "slope_deg": np.zeros(len(rows)),
                                       "clamped": np.array([np.nan if r is None else float(r["rx_clamped_to_ground"] == "true")
                                                            for r in rows])}
        self.var["lvl_two_ray"] = {"power_dbm": -near, "near_db": near, "far_db": np.full(len(rows), np.nan),
                                   "weight": np.zeros(len(rows)), "slope_deg": np.zeros(len(rows)),
                                   "clamped": self.var["lvl_full_forest"]["clamped"]}
        for name, label, note in LEVEL_VARIANTS:
            self.labels[name], self.notes[name] = label, note
        if not self.geo:
            self.geo = {k: col(k) for k in GEOMETRY}
            self.takeoff_ground = None

    def _fit(self, name, v):
        """One offset per tag and kind of flight (surveys, range line, long-range flight), as task
        w2-4 advised: the range line's noise floor was 2 to 4 dB lower, and by the long-range
        flight the tags pulsed at another rate. v["offset"][tag] is the surveys' offset;
        v["offsets"][(tag, kind)] holds them all."""
        offsets, resid, pred = {}, np.full(len(self.pulses), np.nan), np.full(len(self.pulses), np.nan)
        for t in ("A", "B"):
            for k in KINDS:
                sel = (self.pulses.tag == t) & (self.kind == k)
                ok = sel & self.fit_all & np.isfinite(v["power_dbm"])
                if not ok.any():
                    continue
                offsets[(t, k)] = compare.fit_offset_db(self.measured[ok], v["power_dbm"][ok])
                pred[sel] = v["power_dbm"][sel] + offsets[(t, k)]
                resid[sel] = self.measured[sel] - pred[sel]
        v["offsets"] = offsets
        v["offset"] = {t: offsets.get((t, "survey"), np.nan) for t in ("A", "B")}
        v["predicted"] = pred
        v["residual"] = resid

    @property
    def names(self):
        return list(self.var)

    def sel(self, tag=None, flight=None, fit=True, kind="survey"):
        s = np.ones(len(self.pulses), bool)
        if fit:
            s &= self.fit_all
        if kind:
            s &= self.kind == kind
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
# The two flights task w2-4 added; colors outside the model and survey hues.
OTHER_FLIGHTS = {"range-line": "#c2185b", "long-range": "#8d6e00"}
OTHER_LABEL = {"range-line": "range line (09:35)", "long-range": "long-range flight (15:33)"}
KIND_COLOR = {"survey": "#3f22a8", "range_line": "#c2185b", "long_range": "#8d6e00"}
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
    tr = _track_enu()
    for fl, c in OTHER_FLIGHTS.items():
        s = tr["flight"] == fl
        ax.plot(tr["east"][s], tr["north"][s], "-", lw=1.0, color=c, zorder=3)
    for fl, c in FLIGHTS.items():
        s = d.flight == fl
        ax.plot(en["east"][s], en["north"][s], ".", ms=1.6, color=c, zorder=3)
    for tag, (te, tn) in en["tags"].items():
        ax.plot(te, tn, marker="*", ms=13, color="#ec4647", mec=INK, mew=0.6, zorder=5)
        ax.annotate(f"tag {tag}", (te, tn), xytext=(6, -12), textcoords="offset points", fontsize=8.5,
                    fontweight="bold", color=INK, zorder=6)
        for r, lsty in ((250, ":"), (500, "--")):
            ax.add_patch(plt.Circle((te, tn), r, fill=False, ls=lsty, lw=0.7, color="#ec4647", alpha=0.7, zorder=2))
    for label, (xe, xn) in en["takeoffs"].items():
        ax.plot(xe, xn, marker="^", ms=7, color="white", mec=INK, mew=0.9, zorder=5)
        ax.annotate(f"take-off, {label}", (xe, xn), xytext=(6, 3), textcoords="offset points", fontsize=7, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.7))
    ax.set_aspect("equal")
    if TERRAIN.exists():
        ax.set_xlim(e[0], e[-1])
        ax.set_ylim(n[0], n[-1])
    ax.set_xlabel("east of the site reference point (m)")
    ax.set_ylabel("north (m)")
    ax.grid(False)
    h = [Line2D([], [], marker=".", ls="", ms=8, color=FLIGHTS["400ft"], label="surveys (pulses; the three overlap)")]
    h += [Line2D([], [], color=c, lw=1.2, label=OTHER_LABEL[fl] + " track") for fl, c in OTHER_FLIGHTS.items()]
    h += [Line2D([], [], ls=":", color="#ec4647", label="250 m from a tag (blend starts)"),
          Line2D([], [], ls="--", color="#ec4647", label="500 m (terrain model alone)")]
    ax.legend(handles=h, loc="lower right", fontsize=7.5, framealpha=0.9, frameon=True, edgecolor="none")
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
    takeoffs = {}
    for fid, f in fl.items():
        label = {"survey": "surveys"}.get(f.get("kind", "survey"), fid.removeprefix("cumbria-2025-11-21-").replace("-", " "))
        tp = f["takeoff_point"]
        toe, ton, _ = geometry.geodetic_to_enu(tp["lat_deg"], tp["lon_deg"], 0.0, ref)
        takeoffs.setdefault(label, (float(toe), float(ton)))
    return {"east": e, "north": n, "tags": tags, "takeoffs": takeoffs, "ref": ref}


def _track_enu():
    from uavrt_sim.models import geometry

    tr = load_tracks()
    import yaml

    from uavrt_sim.models.types import GeoPoint

    site = yaml.safe_load((REPO / "sites/cumbria-graythwaite/site.yaml").read_text())
    ref = GeoPoint(site["reference"]["lat_deg"], site["reference"]["lon_deg"], 0.0)
    e, n, _ = geometry.geodetic_to_enu(tr["drone_lat_deg"], tr["drone_lon_deg"], np.zeros(len(tr["drone_lat_deg"])), ref)
    return {"east": e, "north": n, "flight": np.array([f.removeprefix("cumbria-2025-11-21-") for f in tr["flight_id"]])}


def load_track_predictions():
    import csv

    if not TRACK_PREDICTIONS.exists():
        return None
    with gzip.open(TRACK_PREDICTIONS, "rt", newline="") as f:
        rows = list(csv.DictReader(f))
    out = {"flight": np.array([r["flight_id"].removeprefix("cumbria-2025-11-21-") for r in rows])}
    for k in rows[0]:
        if k != "flight_id":
            out[k] = np.array([float(r[k]) for r in rows])
    return out


def _heard(d, tr, tag, flight, window_s=0.6):
    """For each track second, whether a pulse of this tag was confirmed within window_s."""
    s = d.sel(tag, flight, fit=False, kind=None)
    t = np.sort(d.pulses.utc_unix_s[s])
    tt = tr["utc_unix_s"]
    i = np.clip(np.searchsorted(t, tt), 1, max(len(t) - 1, 1))
    if len(t) == 0:
        return np.zeros(len(tt), bool)
    near = np.minimum(np.abs(t[i - 1] - tt), np.abs(t[np.minimum(i, len(t) - 1)] - tt))
    return near <= window_s


def range_leg_window(d):
    """The range line's straight leg: the longest stretch of the airborne track above 110 m with
    the course within 15 degrees of 43 degrees (task w2-4: a 1.4 km leg on course 43 degrees)."""
    tr = load_tracks(("range_line",))
    en = _track_enu()
    m = en["flight"] == "range-line"
    e, n, t, h = en["east"][m], en["north"][m], tr["utc_unix_s"], tr["drone_above_takeoff_m"]
    course = np.degrees(np.arctan2(np.gradient(e), np.gradient(n))) % 360
    ok = (np.abs(course - 43.0) < 15.0) & (h > 110.0)
    runs = _runs(ok)
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return t[a], t[b], (e[a], n[a]), (e[b], n[b])


def fig_range_leg(d) -> str:
    t0, t1, (e0, n0), (e1, n1) = range_leg_window(d)
    en = _enu(d)
    ux, uy = (e1 - e0), (n1 - n0)
    L = math.hypot(ux, uy)
    ux, uy = ux / L, uy / L
    names = [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var]
    fig, axes = plt.subplots(2, 1, figsize=(7.4, 6.0), sharex=True)
    for ax, tag in zip(axes, ("A", "B")):
        s = d.sel(tag, kind="range_line") & (d.pulses.utc_unix_s >= t0) & (d.pulses.utc_unix_s <= t1)
        x = ((en["east"][s] - e0) * ux + (en["north"][s] - n0) * uy) / 1000.0
        o = np.argsort(x)
        te, tn = en["tags"][tag]
        xa = ((te - e0) * ux + (tn - n0) * uy) / 1000.0
        ax.axvline(xa, color="#ec4647", lw=0.9, ls="--")
        ax.annotate(f"closest to tag {tag}", (xa, 1.0), xycoords=("data", "axes fraction"), xytext=(3, -10),
                    textcoords="offset points", fontsize=7.5, color="#c0362c")
        ax.plot(x, d.measured[s], ".", ms=3, color=MEASURED, zorder=3)
        xb, mb, _, _ = _binned(x[o], d.measured[s][o], np.arange(0, 1.6, 0.05), min_n=3)
        ax.plot(xb, mb, "o", ms=3.5, color=INK, zorder=5)
        for n in names:
            ax.plot(x[o], d.var[n]["predicted"][s][o], lw=1.4, **STYLE[n], zorder=4)
        ax.set_title(f"Tag {tag}: the range line's straight leg at 122 m (offsets fitted on the range line)")
        ax.set_ylabel("signal density (dBm/Hz)")
    axes[1].set_xlabel("distance along the leg from its southwest end (km); course 43°")
    h = [Line2D([], [], marker=".", ls="", ms=6, color=MEASURED, label="measured pulse"),
         Line2D([], [], marker="o", ls="", ms=4, color=INK, label="measured, median per 50 m")] + _model_handles(d, names)
    fig.legend(handles=h, loc="upper center", ncol=3, fontsize=7.2, bbox_to_anchor=(0.5, 0.03))
    return _png(fig)


def fig_all_distance(d) -> str:
    """Every flight, with each tag's survey offset: the level test from 20 m to 2.2 km."""
    names = [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var]
    dist = d.geo["ground_distance_m"]
    edges = np.r_[np.geomspace(20, 2400, 26)]
    fig, axes = plt.subplots(2, len(names), figsize=(7.8, 5.4), sharex=True, sharey=True)
    for i, tag in enumerate(("A", "B")):
        for j, n in enumerate(names):
            ax = axes[i, j]
            _blend_band(ax)
            off = d.var[n]["offsets"][(tag, "survey")]
            for k in KINDS:
                s = d.sel(tag, kind=k)
                res = d.measured[s] - (d.var[n]["power_dbm"][s] + off)
                ax.scatter(dist[s], res, s=1.5, color=KIND_COLOR[k], alpha=0.18, lw=0)
                x, m, lo, hi = _binned(dist[s], res, edges, min_n=6)
                ax.plot(x, m, marker="o", ms=2.8, lw=1.3, color=KIND_COLOR[k])
            ax.axhline(0, color=INK_2, lw=0.8)
            ax.set_xscale("log")
            ax.set_xlim(20, 2500)
            ax.set_ylim(-30, 50)
            ax.set_title(f"{tag} · {SHORT[n]}", fontsize=8)
            if j == 0:
                ax.set_ylabel("measured − model (dB)")
    fig.supxlabel("ground distance (m, log scale)", fontsize=8.5)
    h = [Line2D([], [], marker="o", ms=4, color=KIND_COLOR[k], label=KIND_LABEL[k] + ": median per bin") for k in KINDS]
    fig.legend(handles=h, loc="upper center", ncol=3, fontsize=7.2, bbox_to_anchor=(0.5, 0.0))
    return _png(fig)


def fig_long_range(d, tr) -> str:
    """The long-range flight second by second: what each model predicts, with the tag's survey
    offset, and which seconds brought a pulse."""
    names = [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var]
    m = tr["flight"] == "long-range"
    t = (tr["utc_unix_s"][m] - tr["utc_unix_s"][m].min()) / 60.0
    fig = plt.figure(figsize=(7.8, 6.2))
    gs = fig.add_gridspec(2, 3, width_ratios=[2.3, 2.3, 1.4], wspace=0.35, hspace=0.35)
    for i, tag in enumerate(("A", "B")):
        heard = _heard(d, {"utc_unix_s": tr["utc_unix_s"][m]}, tag, "long-range")
        ax = fig.add_subplot(gs[i, :2])
        s = d.sel(tag, "long-range", fit=False, kind=None)
        tp = (d.pulses.utc_unix_s[s] - tr["utc_unix_s"][m].min()) / 60.0
        ax.plot(tp, d.measured[s], ".", ms=2.5, color=MEASURED, zorder=4)
        for n in names:
            pred = tr[f"{n}__{tag}__power_dbm"][m] + d.var[n]["offsets"][(tag, "survey")]
            ax.plot(t, pred, lw=1.0, **STYLE[n], zorder=3)
        ax.plot(t[~heard], np.full((~heard).sum(), ax.get_ylim()[0]), "|", ms=6, color="#c0362c", alpha=0.5)
        ax.set_title(f"Tag {tag}: long-range flight, models with the surveys' offset")
        ax.set_ylabel("dBm/Hz")
        if i == 1:
            ax.set_xlabel("minutes since take-off (red ticks: seconds with no pulse heard)")
        bx = fig.add_subplot(gs[i, 2])
        for n in names:
            pred = tr[f"{n}__{tag}__power_dbm"][m] + d.var[n]["offsets"][(tag, "survey")]
            edges = np.arange(np.floor(np.nanmin(pred)), np.ceil(np.nanmax(pred)) + 3, 3.0)
            xs, ys = [], []
            for a, b in zip(edges[:-1], edges[1:]):
                q = (pred >= a) & (pred < b)
                if q.sum() >= 10:
                    xs.append(0.5 * (a + b))
                    ys.append(100.0 * heard[q].mean())
            bx.plot(xs, ys, lw=1.4, marker="o", ms=2.5, **STYLE[n])
        bx.set_ylim(-3, 103)
        bx.set_title("seconds with a pulse", fontsize=8)
        bx.set_ylabel("%")
        bx.set_xlabel("model, survey offset (dBm/Hz)", fontsize=7.5)
    fig.legend(handles=[Line2D([], [], marker=".", ls="", ms=6, color=MEASURED, label="measured pulse")]
               + _model_handles(d, names), loc="upper center", ncol=4, fontsize=7.2, bbox_to_anchor=(0.5, 0.03))
    return _png(fig)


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


def fig_along_track(d, flights=tuple(FLIGHTS), kind="survey") -> str:
    """Each flight in time order: measured pulses and the models, with the drone's ground distance
    from the tag in a strip below each panel."""
    every = d.sel(fit=False, kind=kind)
    names = [n for n in ("two_ray", "full_bare", "full_forest", "lvl_full_forest")
             if n in d.var and np.isfinite(d.var[n]["predicted"][every & np.isin(d.flight, flights)]).any()]
    rows = len(flights)
    fig = plt.figure(figsize=(7.8, 3.1 * rows + 0.5))
    outer = fig.add_gridspec(rows, 2, hspace=0.32, wspace=0.22)
    dist = d.geo["ground_distance_m"]
    for i, fl in enumerate(flights):
        for j, tag in enumerate(("A", "B")):
            inner = outer[i, j].subgridspec(2, 1, height_ratios=[3.2, 1.0], hspace=0.08)
            ax = fig.add_subplot(inner[0])
            dx = fig.add_subplot(inner[1], sharex=ax)
            s = np.flatnonzero(d.sel(tag, fl, fit=False, kind=kind))
            s = s[np.argsort(d.pulses.utc_unix_s[s])]
            t = d.pulses.utc_unix_s[s]
            t = (t - t.min()) / 60.0
            # Shading by ground distance: white inside 250 m, light gray where the two models are
            # blended (250 to 500 m), darker where the terrain model alone applies (beyond 500 m).
            for a, b, shade in ((250, 500, "#f2f2f2"), (500, 1e9, "#e3e3e3")):
                inb = (dist[s] >= a) & (dist[s] < b)
                for seg in _runs(inb):
                    ax.axvspan(t[seg[0]], t[seg[1]], color=shade, lw=0, zorder=0)
            ax.plot(t, d.measured[s], ".", ms=2.4, color=MEASURED, zorder=3)
            for n in names:
                if np.isfinite(d.var[n]["predicted"][s]).any():
                    ax.plot(t, d.var[n]["predicted"][s], lw=1.1, **STYLE[n], zorder=4)
            title = f"{fl} flight ({FLIGHT_M[fl]:.0f} m)" if fl in FLIGHT_M else OTHER_LABEL.get(fl, fl)
            ax.set_title(f"Tag {tag}, {title}")
            plt.setp(ax.get_xticklabels(), visible=False)
            dx.plot(t, dist[s] / 1000.0, ".", ms=1.6, color=INK_2)
            dx.set_ylim(0, max(0.7, np.nanmax(dist[s]) / 1000.0 * 1.08))
            dx.grid(True)
            if j == 0:
                ax.set_ylabel("dBm/Hz")
                dx.set_ylabel("km", fontsize=7.5)
            if i == rows - 1:
                dx.set_xlabel("minutes since the first pulse")
    h = [Line2D([], [], marker=".", ls="", ms=6, color=MEASURED, label="measured pulse")] + _model_handles(d, names)
    h += [plt.Rectangle((0, 0), 1, 1, color="#f2f2f2", label="250–500 m: blend of the two models"),
          plt.Rectangle((0, 0), 1, 1, color="#e3e3e3", label="beyond 500 m: terrain model alone"),
          Line2D([], [], marker=".", ls="", ms=5, color=INK_2, label="strip: ground distance to the tag (km)")]
    fig.legend(handles=h, loc="upper center", ncol=3, fontsize=7.2, bbox_to_anchor=(0.5, 0.07 if rows > 1 else 0.02))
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
ol.concl > li { margin-bottom: 8px; }
@media print {
  body { font-size: 10.5pt; }
  main { max-width: none; padding: 0; }
  h2 { break-after: avoid; }
  h3 { break-after: avoid; }
  a { color: inherit; text-decoration: none; }
}
@page { size: letter; margin: 16mm 14mm; }
"""


def build_html(d, figs: dict[str, str | None], commit: str, fd=None, scat=None) -> str:
    dist = d.geo["ground_distance_m"]
    n_all, n_fit = int((d.kind == "survey").sum()), int(d.fit.sum())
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

    extra = {}
    found_summary = {}
    tr_pred = load_track_predictions()
    if rerun and tr_pred is not None and (d.kind != "survey").any():
        names3 = [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var]
        extra["rl_mad"] = {(n, t): compare.spread(d.var[n]["residual"][d.sel(t, kind="range_line")])["mad_db"]
                           for n in names3 for t in ("A", "B")}
        extra["lr_mad"] = {(n, t): compare.spread(d.var[n]["residual"][d.sel(t, kind="long_range")])["mad_db"]
                           for n in names3 for t in ("A", "B")}
        extra["lr_excess"] = {(n, t): d.var[n]["offsets"][(t, "long_range")] - d.var[n]["offsets"][(t, "survey")]
                              for n in names3 for t in ("A", "B")}
        extra["rl_excess"] = {(n, t): d.var[n]["offsets"][(t, "range_line")] - d.var[n]["offsets"][(t, "survey")]
                              for n in names3 for t in ("A", "B")}
        m = tr_pred["flight"] == "long-range"
        extra["lr_heard"] = {t: 100.0 * _heard(d, {"utc_unix_s": tr_pred["utc_unix_s"][m]}, t, "long-range").mean()
                             for t in ("A", "B")}
        dist_lr = {t: tr_pred[f"{t}__ground_distance_m"][m] for t in ("A", "B")}
        extra["lr_dist"] = {t: (np.nanmin(v), np.nanmax(v)) for t, v in dist_lr.items()}
        # Along the range line's straight leg: residual before and after each tag's closest approach.
        t0, t1, (e0, n0), (e1, n1) = range_leg_window(d)
        en = _enu(d)
        L = math.hypot(e1 - e0, n1 - n0)
        leg = {}
        for t in ("A", "B"):
            s = d.sel(t, kind="range_line") & (d.pulses.utc_unix_s >= t0) & (d.pulses.utc_unix_s <= t1)
            x = ((en["east"] - e0) * (e1 - e0) + (en["north"] - n0) * (n1 - n0)) / L
            te, tn = en["tags"][t]
            xa = ((te - e0) * (e1 - e0) + (tn - n0) * (n1 - n0)) / L
            for n in names3:
                res = d.var[n]["residual"]
                leg[(n, t)] = (float(np.median(res[s & (x < xa)])), float(np.median(res[s & (x > xa + 50)])),
                               int((s & (x < xa)).sum()), int((s & (x > xa + 50)).sum()))
        extra["leg"] = leg
        extra["leg_km"] = (t1 - t0, L / 1000.0)

    parts = []
    P = parts.append
    P("<h1>Predicted and measured signal: Graythwaite, Ponui and a dropped collar</h1>")
    P(f'<div class="meta">uavrt_sim validation report · built {dt.date.today().isoformat()} from commit '
      f"<code>{html.escape(commit)}</code> · {len(d.pulses):,} pulses from five Graythwaite flights of "
      f"2025-11-21" + (f" and {int(fd.fit.sum()):,} from three tags found on the ground" if fd is not None else "")
      + " · generated by <code>validation/cumbria/report/build_report.py</code></div>")
    if not rerun:
        P('<div class="box"><b>Draft.</b> This build uses only task w2-2\'s saved per-pulse results, '
          "computed with the level ground plane (pull request #18). The rerun with the current models, "
          "no clutter, and the sloped plane needs the lidar and has not been run yet.</div>")

    P("<h2 class='front'>Why this analysis</h2>")
    P("<p>uavrt_sim is to stand in for the field. Flight planning and the tag estimator will be developed and "
      "tested against the signal it produces, so that signal has to behave like real signal: the same fall "
      "with distance and drone height, the same effects of the ground, the terrain and the receiving antenna, "
      "and the same scatter about that trend. If it does not, planners and estimators tuned on it will fail in "
      "the field in ways the simulator never showed.</p>")
    P("<p>This report tests the model chosen for that (the two-ray model close in, ITU-R P.1812 over 1 m lidar "
      "farther out, blended between, received by a hanging half-wave dipole) against every flight in hand where "
      "a tag's true position is known. It asks four questions:</p><ol>"
      "<li>Does the model reproduce the shape of the measured signal: its fall with distance and height?</li>"
      "<li>Which parts of the model matter here, and which settings are wrong?</li>"
      "<li>How much scatter is left about the model, and what is it like? The simulator has to add it.</li>"
      "<li>What can these data not test?</li></ol>"
      "<p>Absolute level is not among them: the tags' transmit power is unknown, so each tag gets one fitted "
      "offset and only the shape is compared.</p>")
    P("<h2 class='summary'>Summary</h2>")
    P("<ul class='lead'>")
    P(f"<li><b>Five flights.</b> The three surveys over the two tags (61, 91 and 122 m above take-off, "
      f"{n_all:,} pulses) are the core of the comparison; most sections use them alone. Two more flights the same "
      f"day reach further: the range line ({int((d.kind == 'range_line').sum()):,} pulses, out to 1.1 km) and "
      f"the long-range flight ({int((d.kind == 'long_range').sum()):,} pulses, 1.6 to 2.2 km). Sections "
      f"@@SEC_RANGE@@ to @@SEC_OFFSETS@@ cover them.</li>")
    P(f"<li><b>The two-ray model alone matches the shape of the measurements.</b> After one constant offset "
      f"per tag, its median residual stays within ±{near_range:.1f} dB of zero in every distance band from 50 to "
      f"500 m. The median residuals of the three flights differ by at most {fl_spread:.1f} dB for either tag, so "
      f"the model also gets the change with height right. The typical scatter about the model (MAD) is "
      f"{S[(tr, 'A')]['mad_db']:.1f} dB for tag A and {S[(tr, 'B')]['mad_db']:.1f} dB for tag B.</li>")
    P(f"<li><b>With the site's forest clutter on the path (the default until this report), the full model "
      f"predicts too little signal beyond the blend.</b> Its median residual beyond 400 m is {far_ff['A']:+.1f} dB (tag A) and {far_ff['B']:+.1f} dB (tag B). "
      f"There, P.1812's loss exceeds the two-ray loss by a median {gap_ff:.1f} dB"
      + (f"; with the clutter removed the gap is {gap_fb:.1f} dB" if gap_fb is not None else "")
      + ". The site file's clutter, forest 15 m high on every lidar point, was a guess. Clutter on the path is "
      "now off by default (contract section 6, rule 3).</li>")
    if "full_bare" in d.var:
        P(f"<li><b>The full model as it now stands, with no clutter on the path, does as well as the two-ray "
          f"model:</b> MAD "
          f"{S[('full_bare', 'A')]['mad_db']:.1f} dB (tag A) and {S[('full_bare', 'B')]['mad_db']:.1f} dB (tag B), with "
          f"P.1812 a median {gap_fb:.1f} dB from the two-ray model where both apply. At these distances (under "
          f"{np.nanmax(dist[d.fit]):.0f} m) P.1812 over bare ground adds little to the two-ray loss.</li>")
    if fd is not None:
        _fst = {t: compare.spread(fd.residual["full_bare"][fd.sel(t)])["mad_db"] for t in fd.tags}
        _hz = fd.sel("hazel")
        _sl = fd.cols["near_plane_slope_deg"][_hz]
        _ud = abs(float(np.median(fd.residual["two_ray"][_hz][_sl > 5])) - float(np.median(fd.residual["two_ray"][_hz][_sl < -5])))
        P(f"<li><b>Three tags found on the ground after drone searches agree with this</b> (section "
          f"@@SEC_FOUND@@): MAD {_fst['mauri']:.1f} dB for a kiwi in a burrow on Ponui, {_fst['hazel']:.1f} dB for a "
          f"dropped collar on a 34° slope in Cumbria, and {_fst['ch19']:.1f} dB, with a wider tail, for a kiwi "
          f"under a bush heard with an untrimmed antenna. On the slope, the drone uphill and downhill of the "
          f"collar give median residuals {_ud:.1f} dB apart, the first test of the sloped ground plane on steep "
          f"ground.</li>")
    P(f"<li><b>Tag B is heard more strongly than predicted when the drone is steeply above it.</b> Tag B minus "
      f"tag A is {bma[-1]:.1f} dB at 60–90° below the drone against {np.nanmedian(bma[:-1]):.1f} dB (median) at "
      f"shallower angles. A cover loss that depends on elevation does not explain it (task w2-6); it depends on "
      f"direction, and Michael's photos show tag B's whip under the edge of a rock slab leaning over it from the "
      f"south-southeast and tag A under an upturned root plate (section 9).</li>")
    if extra:
        P(f"<li><b>Out to 1 km the picture holds.</b> On the range line, with its own offsets, the two-ray model's "
          f"MAD is {extra['rl_mad'][('two_ray', 'A')]:.1f} dB (tag A) and {extra['rl_mad'][('two_ray', 'B')]:.1f} dB "
          f"(tag B); with forest clutter on the path the full model's is {extra['rl_mad'][('full_forest', 'A')]:.1f} and "
          f"{extra['rl_mad'][('full_forest', 'B')]:.1f} dB.</li>")
        P(f"<li><b>At 2 km every model predicts too little signal</b>, if the tags' power was the same as during "
          f"the surveys. With the surveys' offset, tag B was heard a median {extra['lr_excess'][('two_ray', 'B')]:.0f} dB "
          f"stronger than the two-ray model predicts, {extra['lr_excess'][('full_bare', 'B')]:.0f} dB stronger than "
          f"the current full model, and {extra['lr_excess'][('full_forest', 'B')]:.0f} dB stronger than the "
          f"full model with forest clutter on the path. The tags had switched to their mortality-mode pulse rate by then, which may have changed "
          f"their power too.</li>")
    P("<li><b>What this cannot show:</b> absolute level. The tags' transmit power is unknown, so every "
      "comparison here is of shape, after fitted offsets (one per tag for the surveys).</li>")
    P("</ul>")

    if scat is not None:
        sig = {k: v["sigma_eq"] for k, v in scat["dist"].items()}
        sig_lo, sig_hi = min(sig.values()), max(sig.values())
        over10 = [v["over10"] for v in scat["dist"].values()]
        c_near = [c for a, b, _, c in scat["corr"] if b <= 2][0] if scat["corr"] else float("nan")
        c_mid = max(c for a, b, _, c in scat["corr"] if 5 <= a and b <= 40)
        c_far = [c for a, b, _, c in scat["corr"] if a >= 80][0]
        off_gap = abs(d.var["full_bare"]["offset"]["A"] - d.var["full_bare"]["offset"]["B"])
        P("<h2 class='front'>Conclusions</h2>")
        P("<ol class='concl'>"
          f"<li><b>The model is good enough to build the simulator on, within what was tested</b>: the drone 30 "
          f"to 120 m above the ground, tags within about 1 km, paths mostly in the open, at two sites, five tags "
          f"and four days. After one offset per tag the median error stays within about ±2 dB from 50 to 500 m "
          f"on the surveys and within about ±4 dB for the found tags where enough pulses were heard; the three "
          f"survey heights agree to 0.3 dB; and the typical scatter (MAD) is 3.5 to 6 dB on every flight, "
          f"including on a 34-degree slope and at Ponui. Question 1: yes.</li>"
          "<li><b>Within 1 km, geometry decides the signal</b>: the direct and ground-reflected rays with the tag on "
          "the ground, and the receiving antenna's pattern. The terrain model changed little at these ranges once "
          "clutter was off the path; it is kept for paths that terrain blocks, which these data barely test.</li>"
          "<li><b>One setting was wrong and is fixed</b>: clutter on the path. A 15 m forest layer made P.1812 "
          "predict 20 to 40 dB too little signal; from a drone the path is mostly clear. It is now off by default "
          "(contract section 6, rule 3). Question 2.</li>"
          "<li><b>What is left is not a propagation error a map can fix.</b> Three things remain, and the simulator "
          "should treat them as random, not model them in detail:<ul>"
          f"<li>scatter from pulse to pulse: a normal-equivalent spread of {sig_lo:.1f} to {sig_hi:.1f} dB "
          f"(1.4826 MAD) with a heavier low tail (deep fades); {min(over10):.0f} to {max(over10):.0f}% of pulses "
          f"are more than 10 dB off. Most of it is uncorrelated between pulses (correlation {c_near:.2f} for pulses "
          f"within 2 m of each other), but a part persists while the drone moves tens of meters (up to "
          f"{c_mid:.2f} at 5 to 40 m, falling to {c_far:.2f} beyond 80 m): fast fading plus a slower shadowing "
          f"(section @@SEC_SCATTER@@);</li>"
          "<li>the tag's own surroundings: rock or roots within a meter can change the signal by about 10 dB with "
          "direction (tag B, section 9), which no elevation-only cover model reproduces (task w2-6);</li>"
          "<li>the receiving antenna's null straight down is shallower than an ideal dipole's: over tag B the model "
          "predicts a deep dip that the data do not show (section 5).</li></ul>Question 3.</li>"
          f"<li><b>A tag's effective power cannot be assumed.</b> Two test tags placed the same day differ "
          f"by {off_gap:.1f} dB in fitted offset (transmitter plus burrow). An estimator has to estimate an "
          f"effective power per tag, and the simulator should draw one per tag.</li>"
          "<li><b>Beyond 1 km the question is open.</b> At 2 km every model predicted too little signal, by 7 dB "
          "(the current full model) to 17 dB (two-ray), but only if the tags kept their power in mortality mode, "
          "which is unknown. Paths blocked by terrain, where P.1812 should matter most, are hardly in the data. "
          "Question 4.</li></ol>")
        P("<h2 class='front'>What comes next</h2>")
        P("<ol class='concl'>"
          "<li><b>Fading and shadowing (phase 3).</b> Fit the simulator's random part to these residuals: a "
          "pulse-to-pulse fading term with the deep low tail, a slower shadowing term with a correlation distance "
          "of tens of meters, and a per-tag, direction-dependent term of about 10 dB. The residuals in "
          "<code>predictions.csv.gz</code> and <code>found_predictions.csv.gz</code> are the data for it.</li>"
          "<li><b>Which pulses are heard.</b> The simulator must also miss pulses as the receiver does. Fit the "
          "chance of hearing a pulse against predicted signal to noise from the second-by-second tracks (section "
          "@@SEC_LR@@ and the Ponui and collar flights).</li>"
          "<li><b>The antenna's null.</b> Until it is measured (field test 3) or modeled (NEC, phase 5), do not "
          "trust the ideal dipole's null straight down; over tag B the real one was much shallower.</li>"
          "<li><b>Field tests</b> (<code>docs/field-test-plan.md</code>), in this order: the bench test of power in "
          "mortality mode, which is cheap and settles the 2 km result; the same spot in the open, with the whip "
          "turned and under cover; a long line across a ridge, the first real test of P.1812 on a blocked path.</li>"
          "<li><b>Then the fast simulator and the SITL injector</b>, built on the model as it now stands plus the "
          "random parts above.</li></ol>"
          "<p>For the estimator, whoever builds it: per tag, the unknowns are east, north, one effective power and "
          "possibly a direction-dependent term; the scatter can be fixed from this validation (about 5.5 to 7 dB, "
          "heavy-tailed, so a robust likelihood), and missed pulses carry information too.</p>")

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
    if extra:
        rows5 = []
        flights_y = compare.load_flights()
        dist_all = d.geo["ground_distance_m"]
        for fid, fl in flights_y.items():
            short = fid.removeprefix("cumbria-2025-11-21-")
            sA, sB = (d.flight == short) & (d.pulses.tag == "A"), (d.flight == short) & (d.pulses.tag == "B")
            both = sA | sB
            rows5.append((html.escape(short), KIND_LABEL.get(fl.get("kind", "survey"), "survey").rstrip("s"),
                          f"{np.nanmin(dist_all[both]):.0f}–{np.nanmax(dist_all[both]):,.0f} m", int(sA.sum()), int(sB.sum())))
        P("<p>Two more flights that day used the same tags (task w2-4). The <b>range line</b> (09:35, from a "
          "launch point 330 m south-southwest of tag A) flew a 200 ft leg north past tag A and back, then at 400 ft "
          "a leg southwest away from the tags to 1.1 km and one straight 1.4 km leg northeast on course 43°, passing "
          "about 80 m from both tags. No flight-controller log of it survives, so its times and track come from "
          "its pulse log (good to about ±1 s). The <b>long-range flight</b> (15:33) was a climb to 125 m from a "
          "third launch point about 1.9 km south-southwest of the tags, a few circles, and a leg away to 2.25 km. "
          "Notebook entry 6: “Could lose sig from stronger tag @ 2.17 km. Got weaker tag but intermittently.”</p>")
        P(table(["Flight", "Kind", "Ground distance to the tags", "Pulses, tag A", "Pulses, tag B"], rows5, "num"))
        P("<p>Two things differ between the flights. By 15:33 both tags pulsed every 1.007 s instead of 1.505 s; "
          "this is the tags' mortality mode (notebook, 2025-11-17), which they enter after lying still for some "
          "time, and whether it also changes the transmitted power is not known. And on the range line the noise floor "
          "was 2 to 4 dB lower than on the other flights at the same receiver setting, for no recorded reason. So "
          "each kind of flight gets its own offset per tag (section 2), and comparing the offsets is itself a "
          "result (section @@SEC_OFFSETS@@).</p>")
    P(_figure(figs["site"], "Figure 1. The site.", "All five flights over a shaded relief of the 1 m Environment Agency lidar, sampled every 5 m, with 20 m contours. Dots: the three surveys' pulses "
      "(the surveys followed the same horizontal pattern, so the 400 ft flight hides the others). Lines: the airborne tracks of "
      "the range line and the long-range flight. Stars: the tags at "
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
    P("<p>The surveys share one offset per tag. The range line and the long-range flight each get their own, "
      "fitted the same way on their own pulses (section 1 says why). Sections before "
      "@@SEC_RANGE@@ use the surveys alone.</p>")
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
    P("<p>The same data as the drone flew it. The survey was a lawnmower pattern, so on every leg the drone "
      "flew away from the tags toward the eastern turn and back. The dips in both the measurements and the "
      "models are mostly those far ends of the legs, 300 to 520 m from the tags; the strip under each panel gives the "
      "ground distance so each dip can be matched to it. The light gray shading marks when the drone was 250 to "
      "500 m from the tag, where the link model blends the two-ray and P.1812 losses (section 3, \"The blend\"); "
      "the darker shading marks beyond 500 m, where P.1812 alone applies. The deep extra dips of the configured "
      "model fall in those shaded stretches: that is the clutter effect of section 8. The rise at the start of "
      "each panel is the climb after take-off, about 250 m from the tags.</p>")
    P("<p>One dip is in the model but not the measurements. Where the drone passes almost straight over tag B "
      "(about 15 m away, 80° below the drone, on the 300 and 400 ft flights), the model falls into the hanging "
      "dipole's null straight down, while the receiver heard tag B near its strongest. This is the excess of "
      "section 9.</p>")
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
              "forest-clutter variant are the clutter effect of section 8."))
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
    P("<p><b>What the excess is.</b> Task w2-6 (<code>validation/cumbria/cover_fit/</code>) fitted a loss in "
      "the vegetation over each tag that depends on the angle (ITU-R P.833-10, contract section 6, rule 9) and "
      "found that it does not improve the fit on the surveys or on the range line; the default values make it "
      "worse. Tag B's excess depends on direction instead: at 60 to 83 degrees above it, the drone heard it "
      "15.4 dB above the model from the leg 14 m north of it and 4.5 dB from the legs to the south. Michael's "
      "photos of 2025-11-21 (described in <code>validation/cumbria/tags.yaml</code>) show why that is plausible: "
      "tag B's whip lay under the edge of a rock slab leaning over it from the south-southeast, so a steep path "
      "south passes through rock and one north clears it; tag A lay under the soil and roots of an upturned "
      "root plate, above and to the northwest of it, where all of its steep pulses came from. Neither is "
      "measured, and the hanging antenna's swing near its null could add to it. A tag tucked into real cover "
      "can vary by about 10 dB with direction from things within a meter of it that no map shows; the "
      "simulator treats that as variation from tag to tag (the fading phase), and test 2 of "
      "<code>docs/field-test-plan.md</code> measures it.</p>")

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

    if extra:
        P("<h2>The range line</h2>")
        P(f"<p>The range line reaches 1.1 km, about twice as far as the surveys, with the same tags in the same "
          f"places, earlier the same morning. Fitted with its own offsets, the residual spread (MAD) is "
          f"{extra['rl_mad'][('two_ray', 'A')]:.1f} and {extra['rl_mad'][('two_ray', 'B')]:.1f} dB for the two-ray model "
          f"(tags A and B), {extra['rl_mad'][('full_bare', 'A')]:.1f} and {extra['rl_mad'][('full_bare', 'B')]:.1f} dB for "
          f"the current full model, and {extra['rl_mad'][('full_forest', 'A')]:.1f} and "
          f"{extra['rl_mad'][('full_forest', 'B')]:.1f} dB with forest clutter on the path.</p>")
        P(_figure(figs["along_rl"], "Figure 15. The range line in time order.",
                  "As figure 4: measured pulses and the models (each with the range line's own offsets), with the "
                  "drone's ground distance from the tag in the strip below. The deep trough near 7 minutes is the leg "
                  "southwest to 1.1 km."))
        lg = extra["leg"]
        P(f"<p>The straight leg, flown at 122 m on course 43° for {extra['leg_km'][1]:.1f} km "
          f"({extra['leg_km'][0]:.0f} s), is the cleanest distance test in the data: one height, one line, toward "
          f"and past both tags. Once the drone is past a tag, the signal falls off faster than any model predicts. "
          f"For the two-ray model the median residual is {lg[('two_ray', 'A')][0]:+.1f} dB before the closest "
          f"approach to tag A and {lg[('two_ray', 'A')][1]:+.1f} dB more than 50 m after it "
          f"({lg[('two_ray', 'A')][3]} pulses); for tag B, {lg[('two_ray', 'B')][0]:+.1f} and "
          f"{lg[('two_ray', 'B')][1]:+.1f} dB ({lg[('two_ray', 'B')][3]} pulses). The current full model gives "
          f"{lg[('full_bare', 'A')][1]:+.1f} and {lg[('full_bare', 'B')][1]:+.1f} dB after the tags. The pulses past "
          f"the tags are few, and the cause is not known: the tags' surroundings, the terrain northeast of them, or "
          f"the hanging antenna's attitude as the drone flies away from them are all possible.</p>")
        P(_figure(figs["range_leg"], "Figure 16. Signal along the range line's straight leg.",
                  "Pulses heard on the 1.4 km leg northeast at 122 m, against position along the leg. Dashed line: "
                  "the point of closest approach to the tag. Models with the range line's own offsets."))

        P("<h2>The long-range flight</h2>")
        P(f"<p>From 1.6 to 2.2 km (tag A {extra['lr_dist']['A'][0]:,.0f}–{extra['lr_dist']['A'][1]:,.0f} m, tag B "
          f"{extra['lr_dist']['B'][0]:,.0f}–{extra['lr_dist']['B'][1]:,.0f} m while airborne), a pulse was heard in "
          f"{extra['lr_heard']['A']:.0f}% of the airborne seconds for tag A and {extra['lr_heard']['B']:.0f}% for tag B. "
          f"The notebook's “could lose sig from stronger tag @ 2.17 km” does not match the log: tag B, the stronger, "
          f"was heard to the farthest point flown. Tag A's pulses are the few strongest of those that arrived, so "
          f"its median measured level is biased upward and its offset on this flight cannot be trusted.</p>")
        P(f"<p>Figure 17 tests the models without fitting anything to this flight: each model is run every "
          f"second along the track and shifted by the tag's <i>survey</i> offset. If the tags transmitted as "
          f"during the surveys, a correct model would run through tag B's pulses. For tag B, the two-ray model falls "
          f"{extra['lr_excess'][('two_ray', 'B')]:.0f} dB short, the current full model "
          f"{extra['lr_excess'][('full_bare', 'B')]:.0f} dB, and the forest-clutter variant "
          f"{extra['lr_excess'][('full_forest', 'B')]:.0f} dB. With the flight's own offset the spread about the "
          f"models is small (MAD {extra['lr_mad'][('two_ray', 'B')]:.1f}, {extra['lr_mad'][('full_bare', 'B')]:.1f} and "
          f"{extra['lr_mad'][('full_forest', 'B')]:.1f} dB), because over this short range of distances every "
          f"model's shape is nearly flat.</p>")
        P("<p>Which seconds brought a pulse does not separate the models. Each predicts tag A weaker than tag B "
          "here, by 9 to 18 dB depending on the model, and tag A was heard in about one airborne second in ten "
          "against nearly every second for tag B. Each model is therefore consistent with one detection threshold "
          "somewhere between its predictions for the two tags.</p>")
        P(_figure(figs["long_range"], "Figure 17. The long-range flight, second by second.",
                  "Left: each model along the airborne track with the tag's survey offset, the pulses heard (black), "
                  "and the seconds with no pulse heard (red ticks). Right: the share of seconds with a pulse against "
                  "the model's prediction, in 3 dB bins."))

        P("<h2>All five flights against distance</h2>")
        P("<p>With the surveys' offset applied to every flight, the residual against distance shows each "
          "model's distance dependence from 20 m to 2.2 km in one picture. This assumes the tags' power and the "
          "receiver's calibration were the same on all five flights, which section 1 gives reasons to doubt.</p>")
        P(_figure(figs["all_distance"], "Figure 18. Residual against distance, every flight, surveys' offsets.",
                  "Points: pulses; lines: medians in logarithmic distance bins, one color per kind of flight. Gray: "
                  "250–500 m, where the two models are blended."))

        P("<h2>Offsets by flight</h2>")
        P("<p>Each kind of flight's fitted offset, and its difference from the surveys'. With no change of tag "
          "power or receiver, a correct model would give the same offset for every flight; a positive difference "
          "means that flight's tags were heard more strongly than the model predicts relative to the surveys.</p>")
        orows = []
        for n in [n for n in ("two_ray", "full_bare", "full_forest") if n in d.var]:
            for t in ("A", "B"):
                o = d.var[n]["offsets"]
                orows.append((swatch(d, n), t, _f(o[(t, "survey")]), _f(o[(t, "range_line")]), _f(o[(t, "long_range")]),
                               f"{extra['rl_excess'][(n, t)]:+.1f}", f"{extra['lr_excess'][(n, t)]:+.1f}"
                               + (" *" if t == "A" else "")))
        P(table(["Model", "Tag", "Surveys (dB)", "Range line (dB)", "Long range (dB)", "Range line − surveys",
                 "Long range − surveys"], orows, "num"))
        P(f"<p class='eqnote'>* Tag A on the long-range flight: a pulse in only {extra['lr_heard']['A']:.0f}% of airborne "
          "seconds, so the offset is biased "
          "upward. The range line's offsets differ from the surveys' by different amounts for the two tags, so a "
          "change of receiver gain alone (which would move both equally) does not explain them.</p>")

    if fd is not None:
        c = fd.cols
        st = {(m, t): compare.spread(fd.residual[m][fd.sel(t)]) for m in fd.models for t in fd.tags}
        far_max = {t: float(np.nanmax(c["ground_distance_m"][fd.sel(t)])) for t in fd.tags}
        hz = fd.sel("hazel")
        sl = c["near_plane_slope_deg"][hz]
        up = {m: float(np.median(fd.residual[m][hz][sl > 5])) for m in ("two_ray", "full_bare")}
        down = {m: float(np.median(fd.residual[m][hz][sl < -5])) for m in ("two_ray", "full_bare")}
        n_up, n_down = int((sl > 5).sum()), int((sl < -5).sum())
        far_sel = hz & (c["ground_distance_m"] >= 400)
        hz_far = {m: float(np.median(fd.residual[m][far_sel])) for m in fd.models}
        hz_far_n = int(far_sel.sum())
        found_summary.update(st=st, up=up, down=down, far_max=far_max)
        P("<h2>Three tags found on the ground</h2>")
        P("<p>Three more tags were searched for with the drone and then found, so their true positions are "
          "known afterwards (task w2-5, <code>validation/ponui/</code> and <code>validation/cumbria-dropped-tag/</code>): "
          "two kiwi on Ponui Island, New Zealand, in March 2025, and a pine marten's shed collar on a steep slope "
          "4.2 km south of the Graythwaite tags, on 2025-11-20. All three positions were taken with the GPS on "
          "Michael's watch. They are other places, other vegetation, other tags, and for Ponui another antenna "
          "setup, so they test the model away from where it was looked at first. Each tag gets its own offset.</p>")
        P(table(["Tag", "Where it was", "Flights used", "Fitted pulses", "Farthest"],
                [(html.escape(FOUND_TAG_LABEL[t].split(" (")[0]),
                  {"ch19": "under a bush in a swamp", "mauri": "in a burrow", "hazel": "under leaf litter on a 34° slope"}[t],
                  len(set(c["flight_id"][fd.sel(t)])), int(fd.sel(t).sum()), f"{far_max[t]:.0f} m") for t in fd.tags], "num"))
        P("<p>Two cautions for Ponui. The receiving whip was untrimmed (resonant near 144 MHz, flown at 160 MHz) "
          "and the receiver hung outside its shield, so the antenna's real pattern is not the ideal dipole the "
          "model uses. And the flights were low, about 30 m above the ground, often behind terrain, and heard "
          "patchily: 44 to 103% of pulses within 100 m, 3 to 69% at 200 to 300 m (task w2-5), so the farther "
          "medians are biased toward the strong pulses. CH19's first search flight is left out: the bird had "
          "probably moved.</p>")
        P(_figure(figs.get("found_maps"), "Figure 19. The three found tags.",
                  "Each pulse at the drone's position, colored by measured signal, over the 1 m lidar's relief (5 m "
                  "grid, 10 m contours). Star: where the tag was found."))
        P(_figure(figs.get("found_distance"), "Figure 20. Signal and residual against distance, found tags.",
                  "Top: pulses and their median per bin, with each model's median after the tag's offset. Bottom: "
                  "median residual per bin. Inside 250 m every model is the two-ray model, so the lines coincide."))
        P(found_table(fd, d))
        P(f"<p>The spread about the model is close to the Graythwaite surveys' 3.5 to 4.2 dB: MAD "
          f"{st[('full_bare', 'mauri')]['mad_db']:.1f} dB for Mauri and {st[('full_bare', 'hazel')]['mad_db']:.1f} dB "
          f"for the collar, and {st[('full_bare', 'ch19')]['mad_db']:.1f} dB for CH19, whose 10th to 90th percentile "
          f"range ({st[('full_bare', 'ch19')]['p10_p90_db']:.0f} dB) is the widest of any tag. Ponui's paths stay "
          f"within {max(far_max['ch19'], far_max['mauri']):.0f} m, so P.1812 hardly enters; the collar's paths reach "
          f"{far_max['hazel']:.0f} m, and beyond 400 m the forest-clutter variant's median residual is "
          f"{hz_far['full_forest']:+.0f} dB against {hz_far['full_bare']:+.1f} dB for the current full model and "
          f"{hz_far['two_ray']:+.1f} dB for the two-ray model ({hz_far_n} pulses).</p>")
        P(f"<p><b>The steep slope.</b> The collar lay on ground falling about 34 degrees to the southeast (1 m "
          f"lidar). With the near model's ground plane tilted to the slope (contract section 6, rule 6), the "
          f"median residual with the drone uphill of the collar ({n_up} pulses, plane slope above +5 degrees) is "
          f"{up['two_ray']:+.1f} dB, and downhill ({n_down} pulses, below -5 degrees) {down['two_ray']:+.1f} dB, "
          f"for the two-ray model. Uphill and downhill agree to {abs(up['two_ray'] - down['two_ray']):.1f} dB, "
          f"consistent with the slope being handled. It is the first test of the sloped plane on steep ground, "
          f"but not a comparison: the level plane it replaced is no longer in the code, so how much the tilt "
          f"itself contributes was not measured.</p>")
        P(_figure(figs.get("found_slope"), "Figure 21. The collar on its slope.",
                  "Left: the slope of the near model's plane toward the drone at each pulse (positive: the drone "
                  "uphill). Right: the median residual against distance with the drone uphill and downhill, for the "
                  "two-ray model (solid) and the current full model (dotted)."))

    if scat is not None:
        P("<h2>The scatter about the model</h2>")
        P("<p>What is left after the model is what the simulator has to add as fading and shadowing. Two "
          "properties matter for that: its distribution, and how quickly it changes as the drone moves. Both are "
          "measured here on the current full model's residuals; the surveys for the correlation, every tag for "
          "the distribution.</p>")
        P(_figure(figs.get("scatter_corr"), "Figure 22. The scatter about the model.",
                  "Left: correlation between the residuals of two pulses from the same tag and flight, against how "
                  "far the drone moved between them (pairs at most 60 s apart; each flight's median removed). "
                  "Right: for each tag, the normal-equivalent spread (1.4826 MAD, bar) and the 1st to 99th percentile "
                  "(line); the longer left side is the deep fades."))
        P(table(["Drone moved"] + [f"{a}–{b} m" for a, b, _, _ in scat["corr"]],
                [("pairs", *[f"{n:,}" for _, _, n, _ in scat["corr"]]),
                 ("correlation", *[f"{c:.2f}" for _, _, _, c in scat["corr"]])], "num"))
        P("<p>Read with care: this is Pearson correlation, which the deep fades weigh heavily, and the pairs at "
          "under 2 m are mostly the drone hovering or turning, so the low value there is partly the drone's "
          "attitude changing. The pattern is a large part that changes from pulse to pulse and a smaller part, "
          "roughly a tenth to a third of the variance, that persists over tens of meters.</p>")

    P("<h2>Limits of this comparison</h2>")
    P("<ul>"
      "<li><b>Absolute level is not tested.</b> Transmit power, cable loss and the receiver's calibration are "
      "unknown; one offset per tag absorbs them.</li>"
      f"<li><b>Detection bias</b> is small on the surveys: by the gaps in the pulse sequence, at least {heard_min:.0f}% of "
      "each tag's pulses were heard in every distance bin with enough pulses to say (figure 14). It is large for "
      "tag A on the long-range flight (section @@SEC_LR@@). Where pulses "
      "are missed, the measured median is biased upward. Gaps longer than 60 s are not counted, so a tag lost "
      "for a whole leg would not show.</li>"
      "<li><b>Tag positions</b> are from a phone or handheld GPS under trees; task w2-2 found that moves of up to "
      "5 m change the residual spread by under 0.7 dB.</li>"
      "<li><b>Heights.</b> Drone heights come from the take-off ground plus the logged height; the 0.3 m GPS height "
      "and the 5.0 m antenna drop are not measured. The tags' heights (0.05 m) and orientation are assumptions.</li>"
      "<li><b>Fading</b> is not modeled; the residual spread of about 4–6 dB MAD includes it, and bounds it from "
      "above.</li>"
      "<li><b>The range line</b> has no flight-controller log; its positions and heights come from the pulse "
      "log, its times are good to about ±1 s.</li>"
      "<li><b>The tags' mortality mode</b> on the long-range flight may have changed their power; the comparison "
      "across flights in sections @@SEC_LR@@ to @@SEC_OFFSETS@@ depends on it not having done so.</li>"
      "<li><b>Few places and tags.</b> Two sites (Graythwaite and Ponui), four days, five tags; at Ponui the "
      "antenna setup differed from Cumbria's in ways that change its pattern (section @@SEC_FOUND@@), and the "
      "found tags' positions are watch-GPS fixes taken after the flights.</li>"
      "</ul>")

    P("<h2>Rebuilding this report</h2>")
    P("<p>From the repository root, with the Graythwaite lidar (including tile SD38ne) and the Ponui lidar in "
      "the shared data folder. The found tags' scenarios are in <code>validation/cumbria/report/scenarios/</code>.</p>"
      "<pre><code>python validation/cumbria/report/build_report.py --rerun   # models at every pulse\n"
      "python validation/cumbria/report/build_report.py           # figures, report.html, report.pdf</code></pre>"
      "<p>Sources: ITU-R P.527-6 (09/2021); ITU-R P.528-5 (09/2021); ITU-R P.833-10 (09/2021); ITU-R P.1812-8 (2025) through Py1812 commit "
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
    num = {t: i + 1 for i, t in enumerate(titles)}
    for key, title in (("RANGE", "The range line"), ("LR", "The long-range flight"),
                       ("SCATTER", "The scatter about the model"),
                       ("FOUND", "Three tags found on the ground"),
                       ("ALL", "All five flights against distance"), ("OFFSETS", "Offsets by flight")):
        if title in num:
            body = body.replace(f"@@SEC_{key}@@", str(num[title]))
    body = body.replace("@@NAV@@", f"<nav><b>Contents</b><ol>{nav}</ol></nav>")
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width, initial-scale=1'><title>uavrt_sim validation report</title>"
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


# --- the found-tag datasets (task w2-5) ------------------------------------------------------------

FOUND_PREDICTIONS = HERE / "found_predictions.csv.gz"
FOUND_TERRAIN = HERE / "found_terrain.npz"
FOUND = (
    # key, dataset folder, scenario, label
    ("ponui", REPO / "validation" / "ponui", HERE / "scenarios" / "ponui.yaml", "Ponui kiwi"),
    ("collar", REPO / "validation" / "cumbria-dropped-tag", HERE / "scenarios" / "collar.yaml", "Cumbria dropped collar"),
)
FOUND_TAG_LABEL = {"ch19": "Ponui, CH19 under a bush (2025-03-20)", "mauri": "Ponui, Mauri in a burrow (2025-03-23)",
                   "hazel": "Cumbria, Hazel's collar on a 34° slope (2025-11-20)"}
FOUND_TAG_COLOR = {"ch19": "#1baf7a", "mauri": "#2b6cb0", "hazel": "#b54708"}


def _found_variants(base):
    return {
        "two_ray": replace(base, propagation=replace(base.propagation, blend_start_m=5000.0, blend_end_m=6000.0)),
        "full_bare": base,
        "full_forest": replace(base, propagation=replace(base.propagation, path_clutter=True)),
    }


def _found_pulses(folder):
    """Pulses of the flights during which the tag's position is known (flights.yaml)."""
    flights = compare.load_flights(folder / "flights.yaml")
    p = compare.load_pulses(folder / "pulses.csv", kinds=None, flights_path=folder / "flights.yaml")
    keep = np.array([flights[f].get("tag_position_known", True) for f in p.flight_id])
    from dataclasses import fields

    return type(p)(**{f.name: getattr(p, f.name)[keep] for f in fields(p)}), flights


def rerun_found() -> None:
    import csv

    from uavrt_sim.models import geometry, link
    from uavrt_sim.models import scenario as scn
    from uavrt_sim.models.types import Attitude, GeoPoint

    rows = []
    grids = {}
    for key, folder, scen_path, _ in FOUND:
        base = scn.load_scenario(scen_path)
        pulses, flights = _found_pulses(folder)
        tags = {t.id: t for t in base.tags}
        dem = None
        per = {}
        for name, sc in _found_variants(base).items():
            lk = link.Link(sc, dem=dem)
            dem = lk.dem
            amsl, _ = compare.drone_amsl_m(dem, flights, pulses)
            res = []
            for i in range(len(pulses)):
                r = lk.received_power(tags[pulses.tag[i]],
                                      GeoPoint(float(pulses.lat_deg[i]), float(pulses.lon_deg[i]), float(amsl[i])),
                                      Attitude(float(pulses.roll_deg[i]), float(pulses.pitch_deg[i]), float(pulses.yaw_deg[i])))
                res.append(r)
            per[name] = res
            log.info("found %s %s done", key, name)
        for i in range(len(pulses)):
            g = per["full_bare"][i]
            rows.append({
                "dataset": key, "flight_id": pulses.flight_id[i], "utc_unix_s": f"{pulses.utc_unix_s[i]:.3f}",
                "tag": pulses.tag[i], "lat_deg": f"{pulses.lat_deg[i]:.7f}", "lon_deg": f"{pulses.lon_deg[i]:.7f}",
                "above_takeoff_m": f"{pulses.above_takeoff_m[i]:.2f}",
                "measured_dbm_per_hz": f"{pulses.measured_dbm_per_hz[i]:.4f}",
                "ground_distance_m": f"{g.ground_distance_m:.3f}", "elevation_at_drone_deg": f"{g.elevation_at_drone_deg:.4f}",
                "azimuth_drone_to_tag_deg": f"{g.azimuth_drone_to_tag_deg:.3f}",
                "rx_height_above_tag_ground_m": f"{g.rx_height_above_tag_ground_m:.3f}",
                "near_plane_slope_deg": f"{g.notes.get('near_plane_slope_deg', float('nan')):.3f}",
                **{f"{n}__power_dbm": f"{per[n][i].received_power_dbm:.4f}" for n in per},
                **{f"{n}__far_minus_near_db": f"{per[n][i].far_loss_db - per[n][i].near_loss_db:.4f}" for n in per},
            })
        # A 5 m ground grid around each tag for the maps (bare earth where the lidar covers).
        for t in base.tags:
            sel = pulses.tag == t.id
            ref = GeoPoint(t.position.lat_deg, t.position.lon_deg, 0.0)
            e, n, _ = geometry.geodetic_to_enu(pulses.lat_deg[sel], pulses.lon_deg[sel], np.zeros(sel.sum()), ref)
            half = max(np.abs(e).max(), np.abs(n).max()) + 60.0
            ax = np.arange(-half, half + 1e-9, TERRAIN_STEP_M)
            E, N = np.meshgrid(ax, ax)
            la, lo, _ = geometry.enu_to_geodetic(E.ravel(), N.ravel(), np.zeros(E.size), ref)
            z = np.asarray(dem.elevation_amsl_m(np.asarray(la), np.asarray(lo)), float).reshape(E.shape)
            grids[f"{t.id}__axis_m"] = ax
            grids[f"{t.id}__ground_amsl_m"] = z.astype("float32")
    with gzip.open(FOUND_PREDICTIONS, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    np.savez_compressed(FOUND_TERRAIN, **grids)


class FoundData:
    """The found-tag datasets: one offset per tag (each tag is one dataset and one day)."""

    def __init__(self):
        import csv

        with gzip.open(FOUND_PREDICTIONS, "rt", newline="") as f:
            rows = list(csv.DictReader(f))
        self.cols = {k: np.array([r[k] for r in rows]) for k in ("dataset", "flight_id", "tag")}
        for k in rows[0]:
            if k not in self.cols:
                self.cols[k] = np.array([float(r[k]) for r in rows])
        c = self.cols
        self.fit = c["above_takeoff_m"] >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M
        self.tags = [t for t in ("ch19", "mauri", "hazel") if (c["tag"] == t).any()]
        self.models = ("two_ray", "full_bare", "full_forest")
        self.offset, self.residual = {}, {}
        for m in self.models:
            pw = c[f"{m}__power_dbm"]
            res = np.full(len(pw), np.nan)
            for t in self.tags:
                s = c["tag"] == t
                o = compare.fit_offset_db(c["measured_dbm_per_hz"][s & self.fit], pw[s & self.fit])
                self.offset[(m, t)] = o
                res[s] = c["measured_dbm_per_hz"][s] - (pw[s] + o)
            self.residual[m] = res

    def sel(self, tag):
        return self.fit & (self.cols["tag"] == tag)


def fig_found_maps(fd) -> str:
    g = np.load(FOUND_TERRAIN)
    from uavrt_sim.models import geometry
    from uavrt_sim.models.types import GeoPoint
    from uavrt_sim.models import scenario as scn

    pos = {}
    for _, _, sp, _ in FOUND:
        for t in scn.load_scenario(sp).tags:
            pos[t.id] = t.position
    fig, axes = plt.subplots(1, len(fd.tags), figsize=(7.8, 3.3))
    c = fd.cols
    lo, hi = np.percentile(c["measured_dbm_per_hz"][fd.fit], [2, 99.5])
    for ax, t in zip(np.atleast_1d(axes), fd.tags):
        a = g[f"{t}__axis_m"]
        z = g[f"{t}__ground_amsl_m"]
        shade = LightSource(azdeg=315, altdeg=45).hillshade(z, vert_exag=1.5, dx=TERRAIN_STEP_M, dy=TERRAIN_STEP_M)
        ax.imshow(shade, extent=(a[0], a[-1], a[0], a[-1]), origin="lower", cmap="gray", vmin=-0.2, vmax=1.4,
                  interpolation="bilinear")
        cs = ax.contour(a, a, z, levels=np.arange(np.floor(np.nanmin(z) / 10) * 10, np.nanmax(z), 10),
                        colors="#8a8a8a", linewidths=0.35)
        s = c["tag"] == t
        e, n, _ = geometry.geodetic_to_enu(c["lat_deg"][s], c["lon_deg"][s], np.zeros(s.sum()),
                                           GeoPoint(pos[t].lat_deg, pos[t].lon_deg, 0.0))
        o = np.argsort(c["measured_dbm_per_hz"][s])
        sc = ax.scatter(e[o], n[o], c=c["measured_dbm_per_hz"][s][o], s=3, cmap="viridis", vmin=lo, vmax=hi, lw=0)
        ax.plot(0, 0, "*", ms=12, color="#ec4647", mec=INK, mew=0.6)
        ax.set_aspect("equal")
        ax.set_title({"ch19": "CH19, Ponui", "mauri": "Mauri, Ponui", "hazel": "Hazel's collar, Cumbria"}[t], fontsize=8)
        ax.set_xlabel("east of the tag (m)", fontsize=7.5)
        ax.grid(False)
        ax.tick_params(labelsize=7)
        del cs
    np.atleast_1d(axes)[0].set_ylabel("north (m)", fontsize=7.5)
    cb = fig.colorbar(sc, ax=axes, shrink=0.8, pad=0.02)
    cb.set_label("measured (dBm/Hz)", fontsize=7.5)
    return _png(fig)


def fig_found_distance(fd) -> str:
    edges = np.array([0, 25, 50, 75, 100, 150, 200, 250, 300, 400, 500, 650])
    c = fd.cols
    fig, axes = plt.subplots(2, len(fd.tags), figsize=(7.8, 5.6), sharex=True, gridspec_kw={"height_ratios": [1.5, 1]})
    for j, t in enumerate(fd.tags):
        ax, rx = axes[0, j], axes[1, j]
        s = fd.sel(t)
        d = c["ground_distance_m"][s]
        _blend_band(ax)
        _blend_band(rx)
        ax.scatter(d, c["measured_dbm_per_hz"][s], s=3, color=FOUND_TAG_COLOR[t], alpha=0.45, lw=0)
        x, m, _, _ = _binned(d, c["measured_dbm_per_hz"][s], edges, min_n=6)
        ax.plot(x, m, "o", ms=4, color=INK, zorder=5)
        for mname in fd.models:
            pred = c[f"{mname}__power_dbm"][s] + fd.offset[(mname, t)]
            x, m, _, _ = _binned(d, pred, edges, min_n=6)
            ax.plot(x, m, lw=1.6, **STYLE[mname])
            x, m, lo_, hi_ = _binned(d, fd.residual[mname][s], edges, min_n=6)
            rx.plot(x, m, lw=1.5, marker="o", ms=2.5, **STYLE[mname])
        rx.axhline(0, color=INK_2, lw=0.8)
        rx.set_ylim(-25, 25)
        ax.set_title(FOUND_TAG_LABEL[t].split(" (")[0], fontsize=8)
        rx.set_xlabel("ground distance (m)", fontsize=7.5)
        rx.set_xlim(0, 650)
    axes[0, 0].set_ylabel("dBm/Hz")
    axes[1, 0].set_ylabel("measured − model (dB)")
    h = [Line2D([], [], marker="o", ls="", ms=4, color=INK, label="measured, median per bin")]
    h += [Line2D([], [], lw=1.8, **STYLE[m], label=SHORT[m]) for m in fd.models]
    fig.legend(handles=h, loc="upper center", ncol=4, fontsize=7.2, bbox_to_anchor=(0.5, 0.02))
    return _png(fig)


def fig_found_slope(fd) -> str | None:
    """The collar on its slope: residual against distance, drone uphill against downhill."""
    if "hazel" not in fd.tags:
        return None
    c = fd.cols
    s = fd.sel("hazel")
    slope = c["near_plane_slope_deg"][s]
    d = c["ground_distance_m"][s]
    edges = np.array([0, 25, 50, 75, 100, 150, 200, 300, 450])
    fig, axes = plt.subplots(1, 2, figsize=(7.6, 3.4))
    ax = axes[0]
    ax.scatter(d, slope, s=3, color=FOUND_TAG_COLOR["hazel"], alpha=0.5, lw=0)
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.set_xlabel("ground distance (m)")
    ax.set_ylabel("plane slope toward the drone (°)")
    ax.set_title("Ground the near model sees")
    ax = axes[1]
    for name, mask, col in (("drone uphill (slope > +5°)", slope > 5, "#c0362c"),
                            ("drone downhill (slope < −5°)", slope < -5, "#1f5fae")):
        for mname in ("two_ray", "full_bare"):
            x, m, _, _ = _binned(d[mask], fd.residual[mname][s][mask], edges, min_n=6)
            ax.plot(x, m, marker="o", ms=3, lw=1.5, color=col, ls=STYLE[mname]["ls"] if mname == "two_ray" else (0, (2, 2)),
                    label=f"{name}, {SHORT[mname].lower()}")
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.set_xlabel("ground distance (m)")
    ax.set_ylabel("measured − model (dB)")
    ax.set_title("Residual, uphill against downhill")
    fig.tight_layout(rect=(0, 0.14, 1, 1))
    h, lab = ax.get_legend_handles_labels()
    fig.legend(h, lab, loc="lower center", ncol=2, fontsize=6.8, bbox_to_anchor=(0.5, 0.0))
    return _png(fig)


def found_table(fd, d_main) -> str:
    rows = []
    for t in fd.tags:
        for m in fd.models:
            st = compare.spread(fd.residual[m][fd.sel(t)])
            rows.append((html.escape(FOUND_TAG_LABEL[t]), swatch(d_main, m), st["n"], _f(st["median_db"], 2), _f(st["mad_db"]),
                         _f(st["p10_p90_db"]), _f(st["rms_db"])))
    return table(["Tag", "Model", "n", "Median (dB)", "MAD (dB)", "10th–90th (dB)", "RMS (dB)"], rows, "num")


# --- the scatter about the model, for the fading model --------------------------------------------

SCATTER_MOVE_EDGES_M = (0, 2, 5, 10, 20, 40, 80, 160)


def scatter_stats(d, fd=None, model="full_bare"):
    """The residual's distribution and how it decorrelates as the drone moves (surveys).

    Pairs of pulses from the same tag and flight, at most 60 s and 40 pulses apart; the
    correlation of their residuals (each flight's median removed) in bins of how far the drone
    moved between them. Pearson correlation, so the deep low tail weighs heavily."""
    from uavrt_sim.models import geometry
    from uavrt_sim.models.types import GeoPoint

    out = {"dist": {}, "corr": []}
    res = d.var[model]["residual"]
    for t in ("A", "B"):
        x = res[d.sel(t)]
        x = x[np.isfinite(x)]
        mad = float(np.median(np.abs(x - np.median(x))))
        out["dist"][t] = dict(mad=mad, sigma_eq=1.4826 * mad, std=float(x.std()), over10=float((np.abs(x) > 10).mean() * 100),
                              p1=float(np.percentile(x, 1)), p99=float(np.percentile(x, 99)))
    if fd is not None:
        for t in fd.tags:
            x = fd.residual[model][fd.sel(t)]
            mad = float(np.median(np.abs(x - np.median(x))))
            out["dist"][t] = dict(mad=mad, sigma_eq=1.4826 * mad, std=float(np.nanstd(x)),
                                  over10=float((np.abs(x) > 10).mean() * 100),
                                  p1=float(np.percentile(x, 1)), p99=float(np.percentile(x, 99)))
    p = d.pulses
    e, n, _ = geometry.geodetic_to_enu(p.lat_deg, p.lon_deg, np.zeros(len(p)), GeoPoint(float(np.mean(p.lat_deg)), float(np.mean(p.lon_deg)), 0.0))
    edges = SCATTER_MOVE_EDGES_M
    acc = {k: [] for k in range(len(edges) - 1)}
    for t in ("A", "B"):
        for fl in FLIGHTS:
            idx = np.flatnonzero(d.sel(t, fl))
            idx = idx[np.argsort(p.utc_unix_s[idx])]
            rr = res[idx] - np.median(res[idx])
            for i in range(len(idx)):
                for j in range(i + 1, min(i + 40, len(idx))):
                    if p.utc_unix_s[idx[j]] - p.utc_unix_s[idx[i]] > 60:
                        break
                    dm = math.hypot(e[idx[j]] - e[idx[i]], n[idx[j]] - n[idx[i]])
                    k = int(np.searchsorted(edges, dm, side="right")) - 1
                    if 0 <= k < len(edges) - 1:
                        acc[k].append((rr[i], rr[j]))
    for k, v in acc.items():
        v = np.array(v)
        if len(v) > 30:
            out["corr"].append((edges[k], edges[k + 1], len(v), float(np.corrcoef(v[:, 0], v[:, 1])[0, 1])))
    return out


def fig_scatter_corr(st) -> str:
    fig, axes = plt.subplots(1, 2, figsize=(7.6, 2.8))
    ax = axes[0]
    x = [0.5 * (a + b) for a, b, _, _ in st["corr"]]
    y = [c for _, _, _, c in st["corr"]]
    ax.plot(x, y, marker="o", ms=4, lw=1.6, color="#257de0")
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.set_xscale("log")
    ax.set_ylim(-0.1, 1.0)
    ax.set_xlabel("drone moved between the two pulses (m)")
    ax.set_ylabel("correlation of residuals")
    ax.set_title("Residual correlation, surveys")
    ax = axes[1]
    names = [k for k in ("A", "B", "ch19", "mauri", "hazel") if k in st["dist"]]
    lab = {"A": "Graythwaite A", "B": "Graythwaite B", "ch19": "Ponui CH19", "mauri": "Ponui Mauri", "hazel": "Collar"}
    yy = np.arange(len(names))
    for i, k in enumerate(names):
        v = st["dist"][k]
        ax.plot([v["p1"], v["p99"]], [i, i], color=INK_2, lw=1.2)
        ax.plot([-v["sigma_eq"], v["sigma_eq"]], [i, i], color="#257de0", lw=5, solid_capstyle="butt")
    ax.axvline(0, color=INK_2, lw=0.8)
    ax.set_yticks(yy, [lab[k] for k in names], fontsize=7.5)
    ax.set_xlabel("residual (dB)")
    ax.set_title("Spread: ±1.4826 MAD (bar), 1st–99th (line)")
    fig.tight_layout()
    return _png(fig)


def build() -> None:
    d = Data()
    figs = {
        "site": fig_site(d), "measured_map": fig_measured_map(d), "distance": fig_distance(d),
        "along": fig_along_track(d), "altitude": fig_altitude(d), "per_flight": fig_per_flight(d),
        "scatter": fig_scatter(d), "hist": fig_hist(d), "far_near": fig_far_near(d), "profiles": fig_profiles(d),
        "angle": fig_angle(d), "resid_map": fig_residual_map(d), "slope": fig_slope(d),
        "detection": fig_detection(d),
    }
    tr = load_track_predictions()
    if tr is not None and (d.kind != "survey").any():
        figs.update({"along_rl": fig_along_track(d, ("range-line",), kind="range_line"), "range_leg": fig_range_leg(d),
                     "long_range": fig_long_range(d, tr), "all_distance": fig_all_distance(d)})
    fd = FoundData() if FOUND_PREDICTIONS.exists() else None
    if fd is not None:
        figs.update({"found_maps": fig_found_maps(fd), "found_distance": fig_found_distance(fd),
                     "found_slope": fig_found_slope(fd)})
    st = scatter_stats(d, fd)
    figs["scatter_corr"] = fig_scatter_corr(st)
    page = build_html(d, figs, _commit(), fd, scat=st)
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
        rerun_found()
    build()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
