"""Predicted against measured signal for the Graythwaite validation flights (task w2-2).

At every confirmed pulse in validation/cumbria/pulses.csv, predict the median received power
with link.Link and compare it with the signal density the receiver measured, through one
constant offset per tag. Then repeat with one setting changed at a time (the variants), and
compare the variants by the spread of the residuals.

Run from the repository root, with the lidar in the shared data folder (~/uavrt_sim_data):

    python validation/cumbria/comparison/compare.py --wide     # everything, about 10 minutes
    python validation/cumbria/comparison/compare.py --quick    # reuse the last tag-position search

Writes, next to this file: pulses_baseline.csv (every pulse, every component of the
prediction), variants.csv, distance_bins.csv, angle_bins.csv, per_flight.csv,
position_search.csv (and position_search_wide.csv with --wide), summary.txt and the figures in
figures/. In per_flight.csv, "above_bench_tested" selects pulses by their prediction and
"measured_above_bench_tested" by their measurement. Nothing here changes a model: every
variant is a change of scenario.

Definitions used throughout:

- measured_dbm_per_hz: signal density, snr_db + noise_dbm_per_hz (validation/cumbria/README.md,
  "Noise and signal level"; task w1-5 report, item 4).
- offset_db: per tag, the median over the fitted pulses of measured minus predicted. It absorbs
  the transmit power, the conversion from a pulse's power to the density in one frequency bin,
  cable loss and any burrow loss that does not depend on angle.
- residual_db: measured - (predicted + offset). Positive means the receiver heard more than the
  model predicts.
- MAD: median absolute deviation, median(|r - median(r)|), of the residuals in a group.
- depression_deg: the angle below the drone antenna's horizontal at which the tag lies, which is
  minus the contract's elevation angle at the drone (docs/INTERFACES.md section 2).
"""

from __future__ import annotations

import argparse
import csv
import logging
import math
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATASET = HERE.parent  # validation/cumbria
sys.path.insert(0, str(REPO))

from rf_prop import geometry, link  # noqa: E402
from uavrt_sim.models import link_fields, scenario as scn  # noqa: E402
from rf_prop.types import Attitude, GeoPoint  # noqa: E402

log = logging.getLogger("cumbria_comparison")

SCENARIO_PATH = HERE / "scenario.yaml"

# Height of the GPS antenna above the ground on the landed drone. Not measured; the w1-5 report
# (item 2) and the brief both say "about 0.3 m". Contract section 9, gap 3: drone height above
# sea level = elevation model's ground at the take-off point + this + drone_above_takeoff_m.
GPS_ANTENNA_ON_LANDED_DRONE_M = 0.3

# Pulses with the drone less than this above the take-off point are predicted and kept in the
# per-pulse file, but left out of the offset fit and the statistics: the antenna hangs 5.0 m
# below the drone (scenario.yaml), so below 6 m it is lying on, or dragging over, the ground,
# which no part of the model represents.
MIN_ABOVE_TAKEOFF_FOR_FIT_M = 6.0

# One frequency bin of the detector is 33.2 Hz wide (113-sample window at 3750 samples per
# second; validation/cumbria/README.md and checks_output.txt section 4): 10 log10(33.2) = 15.2 dB
# from density in dBm/Hz to the power of a tone in that bin. Approximate (README), used only to
# flag pulses stronger than the receiver's bench tests.
BIN_DB = 10.0 * math.log10(3750.0 / 113.0)
# The Airspy Mini was bench-tested up to -90 dBm at the input and was linear there (w1-5 report,
# item 2; coordinator's response, item 6): flag stronger pulses rather than drop them.
BENCH_TESTED_MAX_DBM = -90.0

# Depression-angle bins, degrees, the same as checks.py used for the measured-only comparison.
ANGLE_BINS_DEG = (0.0, 10.0, 20.0, 30.0, 45.0, 60.0, 90.0)

# Tag-position search: offsets on a square grid of this step, within this radius (the stated
# accuracy of the tag positions: a few meters; the brief says up to 5 m).
POSITION_STEP_M = 1.0
POSITION_RADIUS_M = 5.0
# The search also reports pulses within this ground distance of the recorded position alone.
POSITION_CLOSE_M = 150.0


# --- data ---------------------------------------------------------------------------------------


@dataclass
class Pulses:
    flight_id: np.ndarray
    utc_time: np.ndarray
    utc_unix_s: np.ndarray
    tag: np.ndarray
    lat_deg: np.ndarray
    lon_deg: np.ndarray
    above_takeoff_m: np.ndarray
    gps_amsl_m: np.ndarray
    roll_deg: np.ndarray
    pitch_deg: np.ndarray
    yaw_deg: np.ndarray
    measured_dbm_per_hz: np.ndarray

    def __len__(self) -> int:
        return len(self.tag)


SURVEY_KINDS = ("survey",)


def load_pulses(path: Path = DATASET / "pulses.csv", kinds: tuple[str, ...] | None = SURVEY_KINDS,
                flights_path: Path | None = None) -> Pulses:
    """Confirmed pulses. By default only the survey flights (flights.yaml `kind: survey`), which
    is what this comparison was built on; kinds=None keeps every flight. A flight with no `kind`
    in flights.yaml counts as a survey (the dataset before task w2-4 had only surveys)."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    if kinds is not None:
        flights = load_flights(flights_path or path.parent / "flights.yaml")
        keep = {fid for fid, fl in flights.items() if fl.get("kind", "survey") in kinds}
        rows = [r for r in rows if r["flight_id"] in keep]
    col = lambda k, t=float: np.array([t(r[k]) for r in rows])  # noqa: E731
    return Pulses(
        flight_id=col("flight_id", str),
        utc_time=col("utc_time", str),
        utc_unix_s=col("utc_unix_s"),
        tag=col("tag_name", str),
        lat_deg=col("drone_lat_deg"),
        lon_deg=col("drone_lon_deg"),
        above_takeoff_m=col("drone_above_takeoff_m"),
        # Empty where a flight has no PX4 log (validation/cumbria-dropped-tag); unused by the
        # comparison, which takes heights from the take-off ground (contract section 9, gap 3).
        gps_amsl_m=np.array([float(r["drone_amsl_m"]) if r["drone_amsl_m"] != "" else np.nan for r in rows]),
        roll_deg=col("roll_deg"),
        pitch_deg=col("pitch_deg"),
        yaw_deg=col("yaw_deg"),
        # Signal density = SNR + noise density, both in the same bin (README, "Noise and signal level").
        measured_dbm_per_hz=col("snr_db") + col("noise_dbm_per_hz"),
    )


def load_flights(path: Path = DATASET / "flights.yaml") -> dict[str, dict]:
    text = path.read_text()
    # flights.yaml as committed is not valid YAML as a whole: line 29 (common.detector.software)
    # has an unquoted "ros2enable: false" inside a plain value. Only the flights list is needed
    # here, and it parses on its own. Reported to the coordinator (w2-2 report).
    d = yaml.safe_load(text[text.index("\nflights:"):])
    return {fl["flight_id"]: fl for fl in d["flights"]}


def drone_amsl_m(dem, flights: dict[str, dict], pulses: Pulses) -> tuple[np.ndarray, dict[str, float]]:
    """Contract section 9, gap 3: ground at take-off (from the same elevation model the link
    uses) + GPS antenna height on the landed drone + logged height above take-off."""
    ground = {}
    for fid, fl in flights.items():
        tp = fl["takeoff_point"]
        ground[fid] = float(dem.elevation_amsl_m(tp["lat_deg"], tp["lon_deg"]))
    base = np.array([ground[f] for f in pulses.flight_id])
    return base + GPS_ANTENNA_ON_LANDED_DRONE_M + pulses.above_takeoff_m, ground


# --- predictions --------------------------------------------------------------------------------

RESULT_FIELDS = (
    "received_power_dbm", "ground_distance_m", "slant_range_m", "elevation_at_drone_deg",
    "azimuth_drone_to_tag_deg", "tag_ground_amsl_m", "rx_height_above_tag_ground_m",
    "rx_gain_direct_dbi", "near_loss_db", "far_loss_db", "far_basic_loss_db",
    "far_height_correction_db", "far_in_validity_range", "blend_weight", "blended_loss_db",
    "polarization_loss_db", "cable_loss_db",
)


def predict(lk: link.Link, tags: dict, pulses: Pulses, amsl_m: np.ndarray, which=None) -> dict[str, np.ndarray]:
    """link.Link.received_power at each pulse (or the pulses selected by `which`), every component kept."""
    idx = np.arange(len(pulses)) if which is None else np.flatnonzero(which)
    out = {k: np.full(len(idx), np.nan) for k in RESULT_FIELDS}
    out["elevation_sources"] = np.empty(len(idx), dtype=object)
    out["rx_clamped_to_ground"] = np.zeros(len(idx), dtype=bool)
    out["far_skipped"] = np.zeros(len(idx), dtype=bool)
    for j, i in enumerate(idx):
        drone = GeoPoint(float(pulses.lat_deg[i]), float(pulses.lon_deg[i]), float(amsl_m[i]))
        att = Attitude(float(pulses.roll_deg[i]), float(pulses.pitch_deg[i]), float(pulses.yaw_deg[i]))
        r = lk.received_power(tags[pulses.tag[i]], drone, att)
        for k in RESULT_FIELDS:
            out[k][j] = float(link_fields.value(r, k))
        out["elevation_sources"][j] = "+".join(r.elevation_sources)
        out["rx_clamped_to_ground"][j] = "near_rx_height_clamped_from_m" in r.notes
        out["far_skipped"][j] = "skipped" in r.notes.get("far", {}) or "far_unavailable" in r.notes
    return out


# --- statistics ---------------------------------------------------------------------------------


def fit_offset_db(measured: np.ndarray, predicted: np.ndarray) -> float:
    """Median of measured minus predicted over pulses with a finite prediction."""
    d = np.asarray(measured, float) - np.asarray(predicted, float)
    d = d[np.isfinite(d)]
    return float(np.median(d)) if d.size else float("nan")


def spread(residual: np.ndarray) -> dict[str, float]:
    """Median, MAD (about the median), 10th and 90th percentiles, and RMS of finite residuals."""
    r = np.asarray(residual, float)
    r = r[np.isfinite(r)]
    if r.size == 0:
        return {"n": 0, "median_db": np.nan, "mad_db": np.nan, "p10_db": np.nan, "p90_db": np.nan,
                "p10_p90_db": np.nan, "rms_db": np.nan}
    med = float(np.median(r))
    p10, p90 = (float(v) for v in np.percentile(r, [10, 90]))
    return {"n": int(r.size), "median_db": med, "mad_db": float(np.median(np.abs(r - med))),
            "p10_db": p10, "p90_db": p90, "p10_p90_db": p90 - p10, "rms_db": float(np.sqrt(np.mean(r * r)))}


def median_standard_error_db(values: np.ndarray) -> float:
    """Standard error of a sample median, sqrt(pi/2) sigma / sqrt(n), with sigma estimated
    robustly as 1.4826 MAD. Large-sample result for a normal population: Kendall and Stuart,
    The Advanced Theory of Statistics, vol. 1 (4th ed., 1977), section 10.10; the 1.4826 factor
    is 1/Phi^-1(3/4) (Rousseeuw and Croux, JASA 88 (1993) 1273, section 1)."""
    v = np.asarray(values, float)
    v = v[np.isfinite(v)]
    if v.size < 2:
        return float("nan")
    sigma = 1.4826 * float(np.median(np.abs(v - np.median(v))))
    return math.sqrt(math.pi / 2.0) * sigma / math.sqrt(v.size)


def angle_bin_offsets(depression_deg, measured, predicted, bins=ANGLE_BINS_DEG) -> list[dict]:
    """Offsets fitted separately in bins of depression angle: a diagnostic of whether the burrow
    loss (or anything else the model misses) depends on angle."""
    dep = np.asarray(depression_deg, float)
    d = np.asarray(measured, float) - np.asarray(predicted, float)
    out = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        sel = (dep >= lo) & (dep < hi) & np.isfinite(d)
        out.append({"bin_lo_deg": lo, "bin_hi_deg": hi, "n": int(sel.sum()),
                    "offset_db": float(np.median(d[sel])) if sel.any() else np.nan,
                    "se_db": median_standard_error_db(d[sel])})
    return out


# --- the comparison -----------------------------------------------------------------------------


@dataclass
class Run:
    name: str
    description: str
    pred: dict[str, np.ndarray]
    amsl_m: np.ndarray
    takeoff_ground_m: dict[str, float]
    offset_db: dict[str, float]
    residual_db: np.ndarray
    dem: object = None


def evaluate(name, description, sc, pulses, flights, fit_mask, dem=None) -> Run:
    t0 = time.time()
    lk = link.Link(sc, dem=dem)
    amsl, ground = drone_amsl_m(lk.dem, flights, pulses)
    tags = {t.id: t for t in sc.tags}
    pred = predict(lk, tags, pulses, amsl)
    p = pred["received_power_dbm"]
    offsets, resid = {}, np.full(len(pulses), np.nan)
    for t in tags:
        sel = pulses.tag == t
        offsets[t] = fit_offset_db(pulses.measured_dbm_per_hz[sel & fit_mask], p[sel & fit_mask])
        resid[sel] = pulses.measured_dbm_per_hz[sel] - (p[sel] + offsets[t])
    log.info("%s: %.0f s; offsets %s", name, time.time() - t0, {k: round(v, 2) for k, v in offsets.items()})
    return Run(name, description, pred, amsl, ground, offsets, resid, lk.dem)


def variants(base: scn.ScenarioSpec) -> list[tuple[str, str, scn.ScenarioSpec]]:
    """Each variant changes one thing from the baseline (the brief's list, then two extra
    diagnostics that are not in the brief, marked as such)."""
    def tags_with(**kw):
        return tuple(replace(t, **kw) for t in base.tags)

    def antenna(pattern):
        return replace(base.receiver, antenna=replace(base.receiver.antenna, pattern=pattern))

    return [
        ("baseline", "lidar then GLO-30; horizontal; tag 0.05 m; wet ground; half-wave dipole", base),
        ("glo30_only", "elevation from GLO-30 only (drone heights too)", scn.with_elevation(base, ["glo30"])),
        ("vertical_pol", "tag polarization vertical", replace(base, transmitters=tags_with(polarization="vertical"))),
        ("tag_0.3m", "tag height 0.3 m", replace(base, transmitters=tags_with(height_agl_m=0.3))),
        ("tag_1m", "tag height 1 m", replace(base, transmitters=tags_with(height_agl_m=1.0))),
        ("medium_dry_ground", "ground medium_dry_ground",
         replace(base, site=replace(base.site, ground_type="medium_dry_ground"))),
        ("isotropic_rx", "drone antenna isotropic", replace(base, receiver=antenna("isotropic"))),
        # Extra diagnostics, not in the brief: where the step at the near-far blend comes from.
        ("extra_no_clutter", "EXTRA: site clutter removed (P.1812 sees bare lidar ground)",
         replace(base, site=replace(base.site, clutter=None))),
        ("extra_near_only", "EXTRA: two-ray alone (blend pushed beyond the farthest pulse)",
         replace(base, propagation=replace(base.propagation, blend_start_m=5000.0, blend_end_m=6000.0))),
    ]


def depression(run: Run) -> np.ndarray:
    return -run.pred["elevation_at_drone_deg"]


def summarize(run: Run, pulses: Pulses, fit_mask: np.ndarray) -> list[dict]:
    rows = []
    for t in sorted(set(pulses.tag)) + ["both"]:
        sel = fit_mask & ((pulses.tag == t) if t != "both" else True)
        s = spread(run.residual_db[sel])
        row = {"variant": run.name, "description": run.description, "tag": t, "offset_db": run.offset_db.get(t, np.nan), **s}
        for fid in sorted(set(pulses.flight_id)):
            f = sel & (pulses.flight_id == fid)
            row[f"median_db_{fid[-5:]}"] = spread(run.residual_db[f])["median_db"]
        row["n_infinite_prediction"] = int((sel & ~np.isfinite(run.pred["received_power_dbm"])).sum())
        if t != "both":
            bins = angle_bin_offsets(depression(run)[sel], pulses.measured_dbm_per_hz[sel],
                                     run.pred["received_power_dbm"][sel])
            row["angle_offset_range_db"] = float(np.nanmax([b["offset_db"] for b in bins if b["n"] >= 10])
                                                 - np.nanmin([b["offset_db"] for b in bins if b["n"] >= 10]))
        rows.append(row)
    return rows


# Ground-distance bins for the residual-by-distance table, meters.
DISTANCE_BINS_M = (0.0, 50.0, 100.0, 150.0, 200.0, 250.0, 300.0, 400.0, 500.0, 700.0)


def distance_bins(run: Run, pulses: Pulses, fit_mask: np.ndarray) -> list[dict]:
    """Median residual per tag in bins of ground distance."""
    d = run.pred["ground_distance_m"]
    out = []
    for t in ("A", "B"):
        for lo, hi in zip(DISTANCE_BINS_M[:-1], DISTANCE_BINS_M[1:]):
            sel = fit_mask & (pulses.tag == t) & (d >= lo) & (d < hi)
            out.append({"variant": run.name, "tag": t, "bin_lo_m": lo, "bin_hi_m": hi, **spread(run.residual_db[sel])})
    return out


def far_minus_near(run: Run, sc: scn.ScenarioSpec, fit_mask: np.ndarray) -> dict:
    """Terrain-model link loss minus two-ray link loss where the terrain model has any weight."""
    p = run.pred
    sel = fit_mask & (p["ground_distance_m"] > sc.propagation.blend_start_m) & np.isfinite(p["far_loss_db"])
    g = p["far_loss_db"][sel] - p["near_loss_db"][sel]
    if g.size == 0:
        return {"far_minus_near_n": 0, "far_minus_near_median_db": np.nan, "far_minus_near_p10_db": np.nan,
                "far_minus_near_p90_db": np.nan}
    p10, p90 = np.percentile(g, [10, 90])
    return {"far_minus_near_n": int(g.size), "far_minus_near_median_db": float(np.median(g)),
            "far_minus_near_p10_db": float(p10), "far_minus_near_p90_db": float(p90)}


def b_minus_a_by_angle(run: Run, pulses: Pulses, fit_mask: np.ndarray) -> list[dict]:
    out = []
    per_tag = {}
    for t in ("A", "B"):
        sel = fit_mask & (pulses.tag == t)
        per_tag[t] = angle_bin_offsets(depression(run)[sel], pulses.measured_dbm_per_hz[sel],
                                       run.pred["received_power_dbm"][sel])
    for a, b in zip(per_tag["A"], per_tag["B"]):
        out.append({"variant": run.name, "bin_lo_deg": a["bin_lo_deg"], "bin_hi_deg": a["bin_hi_deg"],
                    "n_A": a["n"], "offset_A_db": a["offset_db"], "se_A_db": a["se_db"],
                    "n_B": b["n"], "offset_B_db": b["offset_db"], "se_B_db": b["se_db"],
                    "B_minus_A_db": b["offset_db"] - a["offset_db"],
                    "se_B_minus_A_db": math.hypot(a["se_db"], b["se_db"])})
    return out


def position_search(base_run: Run, sc, pulses, fit_mask, dem, radius_m=None, step_m=None) -> list[dict]:
    """Move each tag on a grid within POSITION_RADIUS_M of its recorded position; refit the
    offset; report the residual spread at each position. Diagnostic only: not adopted."""
    lk = link.Link(sc, dem=dem)
    rows = []
    # Close passes, where a move of a few meters changes the geometry most; at the recorded
    # positions these are all inside blend_start_m, so the two-ray model alone sets them.
    close = base_run.pred["ground_distance_m"] < POSITION_CLOSE_M
    radius_m = POSITION_RADIUS_M if radius_m is None else radius_m
    step_m = POSITION_STEP_M if step_m is None else step_m
    steps = np.arange(-radius_m, radius_m + 1e-9, step_m)
    for tag in sc.tags:
        sel = fit_mask & (pulses.tag == tag.id)
        origin = GeoPoint(tag.position.lat_deg, tag.position.lon_deg, 0.0)
        t0 = time.time()
        for de in steps:
            for dn in steps:
                if math.hypot(de, dn) > radius_m + 1e-9:
                    continue
                lat, lon, _ = geometry.enu_to_geodetic(de, dn, 0.0, origin)
                moved = replace(tag, position=GeoPoint(float(lat), float(lon)))
                pred = predict(lk, {tag.id: moved}, pulses, base_run.amsl_m, which=sel)
                p = pred["received_power_dbm"]
                m = pulses.measured_dbm_per_hz[sel]
                row = {"tag": tag.id, "east_m": float(de), "north_m": float(dn)}
                for suffix, sub in (("", np.ones(len(p), bool)), ("_close", close[sel])):
                    off = fit_offset_db(m[sub], p[sub])
                    s = spread(m[sub] - p[sub] - off)
                    row.update({f"n{suffix}": s["n"], f"offset{suffix}_db": off, f"mad{suffix}_db": s["mad_db"],
                                f"p10_p90{suffix}_db": s["p10_p90_db"], f"rms{suffix}_db": s["rms_db"]})
                rows.append(row)
        log.info("position search, tag %s: %.0f s", tag.id, time.time() - t0)
    return rows


# --- output -------------------------------------------------------------------------------------


def _fmt(v):
    if isinstance(v, (bool, np.bool_)):
        return "true" if v else "false"
    if isinstance(v, (float, np.floating)):
        if not np.isfinite(v):
            return "" if np.isnan(v) else ("inf" if v > 0 else "-inf")
        return f"{v:.2f}"
    return str(v)


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(v) for k, v in r.items()})


def read_csv_numbers(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path) as f:
        return [{k: (v if k == "tag" else float(v)) for k, v in r.items()} for r in csv.DictReader(f)]


def per_pulse_rows(run: Run, pulses: Pulses, fit_mask: np.ndarray) -> list[dict]:
    p = run.pred
    offset = np.array([run.offset_db[t] for t in pulses.tag])
    predicted_on_measured_scale = p["received_power_dbm"] + offset
    input_dbm = predicted_on_measured_scale + BIN_DB
    rows = []
    for i in range(len(pulses)):
        r = {
            "flight_id": pulses.flight_id[i], "utc_time": pulses.utc_time[i], "tag": pulses.tag[i],
            "drone_lat_deg": f"{pulses.lat_deg[i]:.7f}", "drone_lon_deg": f"{pulses.lon_deg[i]:.7f}",
            "drone_above_takeoff_m": pulses.above_takeoff_m[i], "drone_amsl_m": run.amsl_m[i],
            "measured_dbm_per_hz": pulses.measured_dbm_per_hz[i],
            "in_fit": bool(fit_mask[i]),
        }
        for k in RESULT_FIELDS:
            r[k] = bool(p[k][i]) if k == "far_in_validity_range" else p[k][i]
        r["elevation_sources"] = p["elevation_sources"][i]
        r["rx_clamped_to_ground"] = bool(p["rx_clamped_to_ground"][i])
        r["offset_db"] = offset[i]
        r["predicted_dbm_per_hz"] = predicted_on_measured_scale[i]
        r["residual_db"] = run.residual_db[i]
        r["predicted_input_dbm"] = input_dbm[i]
        r["above_bench_tested"] = bool(input_dbm[i] > BENCH_TESTED_MAX_DBM)
        rows.append(r)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="skip the tag-position search")
    ap.add_argument("--wide", action="store_true",
                    help="also search tag moves up to 40 m in 5 m steps (beyond the brief; diagnostic)")
    ap.add_argument("--out", type=Path, default=HERE, help="output folder (default: next to this script)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = args.out
    (out / "figures").mkdir(parents=True, exist_ok=True)

    pulses = load_pulses()
    flights = load_flights()
    base = scn.load_scenario(SCENARIO_PATH)
    fit_mask = pulses.above_takeoff_m >= MIN_ABOVE_TAKEOFF_FOR_FIT_M
    log.info("%d pulses, %d in the fit (drone at least %.0f m above take-off)",
             len(pulses), fit_mask.sum(), MIN_ABOVE_TAKEOFF_FOR_FIT_M)

    runs = []
    gaps = {}
    base_dem = None
    for name, desc, sc in variants(base):
        same_dem = scn.elevation_order(sc) == scn.elevation_order(base)
        run = evaluate(name, desc, sc, pulses, flights, fit_mask, dem=base_dem if same_dem else None)
        if name == "baseline":
            base_dem = run.dem
        gaps[name] = far_minus_near(run, sc, fit_mask)
        runs.append(run)
    baseline = runs[0]

    write_csv(out / "pulses_baseline.csv", per_pulse_rows(baseline, pulses, fit_mask))
    summary_rows = [{**r, **gaps[run.name]} for run in runs for r in summarize(run, pulses, fit_mask)]
    write_csv(out / "variants.csv", summary_rows)
    write_csv(out / "distance_bins.csv", [r for run in runs for r in distance_bins(run, pulses, fit_mask)])
    write_csv(out / "angle_bins.csv", [r for run in runs for r in b_minus_a_by_angle(run, pulses, fit_mask)])

    per_flight = []
    for t in ("A", "B"):
        for fid in sorted(set(pulses.flight_id)):
            sel = fit_mask & (pulses.tag == t) & (pulses.flight_id == fid)
            per_flight.append({"tag": t, "flight_id": fid, **spread(baseline.residual_db[sel])})
        bench = fit_mask & (pulses.tag == t)
        flag = (baseline.pred["received_power_dbm"] + baseline.offset_db[t] + BIN_DB) > BENCH_TESTED_MAX_DBM
        measured_flag = pulses.measured_dbm_per_hz + BIN_DB > BENCH_TESTED_MAX_DBM
        for label, sel in (("above_bench_tested", bench & flag), ("within_bench_tested", bench & ~flag),
                           ("measured_above_bench_tested", bench & measured_flag)):
            per_flight.append({"tag": t, "flight_id": label, **spread(baseline.residual_db[sel])})
    sel = ~fit_mask
    per_flight.append({"tag": "both", "flight_id": "not_in_fit_drone_below_6m", **spread(baseline.residual_db[sel])})
    write_csv(out / "per_flight.csv", per_flight)

    pos_rows, wide_rows = [], []
    if not args.quick:
        pos_rows = position_search(baseline, base, pulses, fit_mask, base_dem)
        write_csv(out / "position_search.csv", pos_rows)
        if args.wide:
            wide_rows = position_search(baseline, base, pulses, fit_mask, base_dem, radius_m=40.0, step_m=5.0)
            write_csv(out / "position_search_wide.csv", wide_rows)
    else:  # reuse the last search's results, if any, for the figures and the summary
        pos_rows = read_csv_numbers(out / "position_search.csv")
        wide_rows = read_csv_numbers(out / "position_search_wide.csv")

    import figures  # noqa: PLC0415 (matplotlib only when writing figures)

    figures.make_all(out / "figures", pulses, fit_mask, baseline, runs, pos_rows, BIN_DB, BENCH_TESTED_MAX_DBM,
                     ANGLE_BINS_DEG, base)

    with open(out / "summary.txt", "w") as f:
        f.write(f"pulses {len(pulses)}, in fit {int(fit_mask.sum())}\n")
        f.write(f"take-off ground (baseline elevation): {baseline.takeoff_ground_m}\n")
        f.write(f"take-off ground (glo30_only): {runs[1].takeoff_ground_m}\n")
        for r in summary_rows:
            f.write(f"{r['variant']:18s} {r['tag']:4s} n={r['n']:4d} offset={_fmt(r['offset_db']):>7s} "
                    f"MAD={_fmt(r['mad_db']):>6s} p10-p90={_fmt(r['p10_p90_db']):>6s} rms={_fmt(r['rms_db']):>6s} "
                    f"angle-offset range={_fmt(r.get('angle_offset_range_db', np.nan)):>6s} "
                    f"far-near median={_fmt(r['far_minus_near_median_db'])} "
                    f"p10={_fmt(r['far_minus_near_p10_db'])} p90={_fmt(r['far_minus_near_p90_db'])}\n")
        for label, prows in (("position search", pos_rows), ("wide position search (up to 40 m)", wide_rows)):
            for t in ("A", "B") if prows else ():
                rows = [r for r in prows if r["tag"] == t]
                at0 = next(r for r in rows if r["east_m"] == 0 and r["north_m"] == 0)
                for suffix in ("", "_close"):
                    best = min(rows, key=lambda r: r[f"mad{suffix}_db"])
                    f.write(f"{label} tag {t}{suffix or '_all'} (n {at0[f'n{suffix}']:.0f}): recorded MAD "
                            f"{at0[f'mad{suffix}_db']:.2f} p10-p90 {at0[f'p10_p90{suffix}_db']:.2f}; best MAD "
                            f"{best[f'mad{suffix}_db']:.2f} p10-p90 {best[f'p10_p90{suffix}_db']:.2f} at east "
                            f"{best['east_m']:+.0f} north {best['north_m']:+.0f} m\n")
    log.info("done; outputs in %s", out)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    raise SystemExit(main())
