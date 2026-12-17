"""The pulses heard and the pulses missed, with the median link model at each (task w4-1).

A pulse that was **missed** is one the tag sent while the drone was airborne but no detector
confirmed. Its time is placed from the heard pulses around it (the tag pulses at a fixed interval)
and its position from the flight's one-second track (tracks.csv), interpolated to that time. The
median link model is run at heard and missed pulses alike, so the share heard can be set against the
predicted signal level (fit_fading.detection_level).

Run through fit_fading.py --rerun; nothing here is run on its own. Needs the lidar in the shared
data folder (~/uavrt_sim_data).

Definitions (validation/cumbria/comparison/compare.py, whose functions are reused):
measured density = snr_db + noise_dbm_per_hz (dBm/Hz); the drone's height above sea level = the
elevation model's ground at the take-off point + 0.3 m + the logged height above take-off (contract
section 9, gap 3); a pulse is "fitted" when the drone is at least 6 m above take-off.
"""

from __future__ import annotations

import csv
import gzip
import io
import logging
import math
import sys
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CUMBRIA = HERE.parent
COMPARISON = CUMBRIA / "comparison"
REPORT = CUMBRIA / "report"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(COMPARISON))

import compare  # noqa: E402  (validation/cumbria/comparison/compare.py)

log = logging.getLogger("cumbria_fading_fit")

# Datasets: key, folder, scenario, which flights. Cumbria: the surveys (fitted), the range line (held
# out) and the long-range flight (used only to find the signal level above which pulses are heard:
# its tags were in mortality mode and its offsets are uncertain, validation report section 15). The
# found tags: the flights during which the tag's position is known (flights.yaml,
# tag_position_known), as the report does.
DATASETS = (
    ("cumbria", CUMBRIA, compare.SCENARIO_PATH, ("survey", "range_line", "long_range")),
    ("ponui", REPO / "validation" / "ponui", REPORT / "scenarios" / "ponui.yaml", None),
    ("collar", REPO / "validation" / "cumbria-dropped-tag", REPORT / "scenarios" / "collar.yaml", None),
)

# A gap between two heard pulses of k intervals holds k - 1 missed pulses. The interval is taken
# per tag and flight as the median gap between consecutive heard pulses no longer than this many
# times the median gap (so long gaps do not pull it).
INTERVAL_GAP_FACTOR = 1.25
# A missed pulse is kept only where the track has a sample within this time of it (tracks.csv is
# one sample a second; the dropped collar's track has gaps where neither the pulse log nor a PX4
# log gives a position).
TRACK_MAX_GAP_S = 1.5

COLUMNS = ("dataset", "kind", "flight_id", "tag", "utc_unix_s", "heard", "lat_deg", "lon_deg",
           "above_takeoff_m", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg", "measured_dbm_per_hz",
           "noise_dbm_per_hz", "power_dbm", "ground_distance_m")


def scenario_for(key: str, path: Path):
    """The median model as it now stands: no clutter on the path (contract section 6, rule 3), no
    cover, no fading. The comparison's scenario asks for path clutter explicitly (it predates the
    change of default), so it is switched off here; the found tags' scenarios already leave it off."""
    from uavrt_sim.models import scenario as scn

    sc = scn.load_scenario(path)
    return replace(sc, propagation=replace(sc.propagation, path_clutter=False),
                   transmitters=tuple(replace(t, cover=None) for t in sc.tags))


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def heard_pulses(folder: Path, kinds) -> tuple[list[dict], dict]:
    """Confirmed pulses of the chosen flights: flights of the given kinds (None: all), and only those
    during which the tag's position is known."""
    flights = compare.load_flights(folder / "flights.yaml")
    keep = {fid for fid, fl in flights.items()
            if (kinds is None or fl.get("kind", "survey") in kinds) and fl.get("tag_position_known", True)}
    rows = [r for r in _read_csv(folder / "pulses.csv") if r["flight_id"] in keep]
    return rows, flights


def _interp_track(track: list[dict], t: np.ndarray) -> dict[str, np.ndarray]:
    """The track at times t, linearly interpolated; yaw through its unwrapped angle. NaN where the
    nearest track sample is more than TRACK_MAX_GAP_S away."""
    tt = np.array([float(r["utc_unix_s"]) for r in track])
    order = np.argsort(tt)
    tt = tt[order]
    out = {}
    for k in ("drone_lat_deg", "drone_lon_deg", "drone_above_takeoff_m", "roll_deg", "pitch_deg", "yaw_deg"):
        v = np.array([float(track[i][k]) if track[i][k] != "" else np.nan for i in order])
        if k == "yaw_deg":
            ok = np.isfinite(v)
            v[ok] = np.degrees(np.unwrap(np.radians(v[ok])))
        out[k] = np.interp(t, tt, v, left=np.nan, right=np.nan)
        if k == "yaw_deg":
            out[k] = np.mod(out[k], 360.0)
    j = np.clip(np.searchsorted(tt, t), 1, len(tt) - 1)
    near = np.minimum(np.abs(tt[j - 1] - t), np.abs(tt[j] - t))
    bad = near > TRACK_MAX_GAP_S
    for k in out:
        out[k][bad] = np.nan
    return out


def missed_times(t_heard: np.ndarray, t_lo: float, t_hi: float) -> np.ndarray:
    """Times of the pulses not heard: k - 1 evenly spaced in a gap of k intervals, and every interval
    before the first and after the last heard pulse back to t_lo and on to t_hi."""
    t = np.sort(t_heard)
    if len(t) < 2:
        return np.array([])
    gaps = np.diff(t)
    med = float(np.median(gaps))
    interval = float(np.median(gaps[gaps <= INTERVAL_GAP_FACTOR * med]))
    out = []
    for a, g in zip(t[:-1], gaps):
        k = int(round(g / interval))
        if k >= 2:
            out.extend(a + g * np.arange(1, k) / k)
    n_before = int(math.floor((t[0] - t_lo) / interval))
    out.extend(t[0] - interval * np.arange(1, n_before + 1))
    n_after = int(math.floor((t_hi - t[-1]) / interval))
    out.extend(t[-1] + interval * np.arange(1, n_after + 1))
    return np.sort(np.array(out, float))


def build_rows() -> list[dict]:
    """Every heard pulse and every missed one (airborne, at least 6 m above take-off), not yet predicted."""
    rows = []
    for key, folder, _, kinds in DATASETS:
        pulses, flights = heard_pulses(folder, kinds)
        tracks = {}
        for r in _read_csv(folder / "tracks.csv"):
            tracks.setdefault(r["flight_id"], []).append(r)
        for r in pulses:
            rows.append({
                "dataset": key, "kind": flights[r["flight_id"]].get("kind", "survey"), "flight_id": r["flight_id"],
                "tag": r["tag_name"], "utc_unix_s": float(r["utc_unix_s"]), "heard": 1,
                "lat_deg": float(r["drone_lat_deg"]), "lon_deg": float(r["drone_lon_deg"]),
                "above_takeoff_m": float(r["drone_above_takeoff_m"]), "roll_deg": float(r["roll_deg"]),
                "pitch_deg": float(r["pitch_deg"]), "yaw_deg": float(r["yaw_deg"]),
                "measured_dbm_per_hz": float(r["snr_db"]) + float(r["noise_dbm_per_hz"]),
                "noise_dbm_per_hz": float(r["noise_dbm_per_hz"]),
            })
        groups = sorted({(r["flight_id"], r["tag_name"]) for r in pulses})
        for fid, tag in groups:
            tr = tracks[fid]
            t_tr = np.array([float(r["utc_unix_s"]) for r in tr])
            t_h = np.array([float(r["utc_unix_s"]) for r in pulses if r["flight_id"] == fid and r["tag_name"] == tag])
            tm = missed_times(t_h, float(t_tr.min()), float(t_tr.max()))
            if tm.size == 0:
                continue
            at = _interp_track(tr, tm)
            ok = np.isfinite(at["drone_lat_deg"]) & (at["drone_above_takeoff_m"] >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M)
            for i in np.flatnonzero(ok):
                rows.append({
                    "dataset": key, "kind": flights[fid].get("kind", "survey"), "flight_id": fid, "tag": tag,
                    "utc_unix_s": float(tm[i]), "heard": 0,
                    "lat_deg": float(at["drone_lat_deg"][i]), "lon_deg": float(at["drone_lon_deg"][i]),
                    "above_takeoff_m": float(at["drone_above_takeoff_m"][i]), "roll_deg": float(at["roll_deg"][i]),
                    "pitch_deg": float(at["pitch_deg"][i]), "yaw_deg": float(at["yaw_deg"][i]),
                    "measured_dbm_per_hz": math.nan, "noise_dbm_per_hz": math.nan,
                })
    return rows


def rerun_predictions(path: Path) -> None:
    """The median link model at every heard and missed pulse; writes predictions.csv.gz."""
    from rf_prop import link
    from rf_prop.types import Attitude, GeoPoint

    rows = build_rows()
    for key, folder, scen_path, _ in DATASETS:
        t0 = time.time()
        sc = scenario_for(key, scen_path)
        lk = link.Link(sc)
        flights = compare.load_flights(folder / "flights.yaml")
        ground = {fid: float(lk.dem.elevation_amsl_m(fl["takeoff_point"]["lat_deg"], fl["takeoff_point"]["lon_deg"]))
                  for fid, fl in flights.items() if "takeoff_point" in fl}
        tags = {t.id: t for t in sc.tags}
        n = 0
        for r in rows:
            if r["dataset"] != key:
                continue
            r["amsl_m"] = ground[r["flight_id"]] + compare.GPS_ANTENNA_ON_LANDED_DRONE_M + r["above_takeoff_m"]
            res = lk.received_power(tags[r["tag"]], GeoPoint(r["lat_deg"], r["lon_deg"], r["amsl_m"]),
                                    Attitude(r["roll_deg"], r["pitch_deg"], r["yaw_deg"]))
            r["power_dbm"] = float(res.received_power_dbm)
            r["ground_distance_m"] = float(res.ground_distance_m)
            n += 1
        log.info("link model, %s: %d pulses, %.0f s", key, n, time.time() - t0)
    rows.sort(key=lambda r: (r["dataset"], r["flight_id"], r["tag"], r["utc_unix_s"]))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(COLUMNS), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: (repr(float(r[k])) if isinstance(r[k], float) else r[k]) for k in COLUMNS})
    # mtime=0: the same predictions give the same bytes.
    with open(path, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, filename="") as g:
        g.write(buf.getvalue().encode())


class Pulses:
    """predictions.csv.gz as arrays. str columns as object arrays, the rest float."""

    def __init__(self, path: Path):
        with gzip.open(path, "rt", newline="") as f:
            rows = list(csv.DictReader(f))
        self.n = len(rows)
        for k in COLUMNS:
            if k in ("dataset", "kind", "flight_id", "tag"):
                setattr(self, k, np.array([r[k] for r in rows], dtype=object))
            else:
                setattr(self, k, np.array([float(r[k]) for r in rows]))
        self.heard = self.heard.astype(bool)
        self.fitted = self.above_takeoff_m >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M
