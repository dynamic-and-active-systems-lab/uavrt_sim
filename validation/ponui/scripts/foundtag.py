"""Shared build for the found-tag validation datasets: validation/ponui/ and
validation/cumbria-dropped-tag/. Each folder's build_dataset.py passes its own config module.

The method is the Cumbria dataset's (validation/cumbria/scripts/build_dataset.py, commit
5602c1b), and so are the files, columns and units. The reading, clock-fit and writing functions
were copied from there rather than imported, because both folders' scripts import a module named
`config` and importing the Cumbria build would load the wrong one. Differences from the Cumbria
build, all because these flights need them:

  - one tag per flight, with its own detector ids (config.FLIGHTS[i]["primary_ids"] and
    "secondary_ids"); confirmed pulses from any other detector in the pulse log (another
    animal's tag listened for at the same time) are counted in flights.yaml and left out;
  - the clock fit selects airborne pulses by |height above take-off| > 5 m, not > 5 m, because
    the Ponui flights went down into gullies, below their take-off points;
  - a flight with no PX4 log and no stand-in for its take-off height (the dropped-tag flight) has
    drone_amsl_m empty, and its clock comes from config.SESSION_LAG_S;
  - flights.yaml carries each flight's receiver command, serial and detector settings, read from
    its own logs, since they differ between datasets.

Writes, into the dataset folder: pulses.csv, secondary_detector_pulses.csv,
unconfirmed_pulses.csv, tracks.csv, flights.yaml and SHA256SUMS.
"""

import datetime as dt
import filecmp
import hashlib
import importlib.util
import os
import re
import shutil
import sys
import tempfile

import numpy as np
from pyulog import ULog

OUTPUTS = ("pulses.csv", "secondary_detector_pulses.csv", "unconfirmed_pulses.csv",
           "flights.yaml", "tracks.csv")

PULSE_COLUMNS = (
    "flight_id", "utc_time", "utc_unix_s", "pi_clock_s", "tag_id", "tag_name", "frequency_hz",
    "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "drone_above_takeoff_m",
    "roll_deg", "pitch_deg", "yaw_deg", "snr_db", "group_snr_db",
    "noise_psd_iq2_per_hz", "noise_dbm_per_hz", "stft_score", "group_seq_counter", "group_ind",
)
SECONDARY_COLUMNS = PULSE_COLUMNS + ("detector_interpulse_s", "same_pulse_as_primary")
UNCONFIRMED_COLUMNS = PULSE_COLUMNS + ("position_source", "repeat_of_earlier_row",
                                       "same_pulse_as_confirmed")
TRACK_COLUMNS = (
    "flight_id", "utc_time", "utc_unix_s", "drone_lat_deg", "drone_lon_deg", "drone_amsl_m",
    "drone_above_takeoff_m", "roll_deg", "pitch_deg", "yaw_deg", "in_air", "track_source",
    "source_gap_s",
)


# ----------------------------------------------------------------------------------------------
# Reading the raw files (copied from the Cumbria build unless noted)

def load_reader(cfg):
    """Import readpulsetable from uavrt_postflight, and warn if it is not the version used."""
    path = os.path.join(cfg.POSTFLIGHT_PY, "readpulsetable.py")
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    if digest != cfg.READER_SHA256:
        print("WARNING: %s differs from uavrt_postflight commit %s; the output may differ."
              % (path, cfg.READER_COMMIT[:7]), file=sys.stderr)
    spec = importlib.util.spec_from_file_location("readpulsetable", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_attitude_columns(path, command_id):
    """Roll, pitch and yaw (fields 17-19) and the raw altitude (field 16) of each pulse record,
    keyed on (tag_id, start_time_seconds). In this TagTracker build (header "# 7, ...
    orientation_x, _y, _z, _w") fields 17-19 hold roll, pitch and yaw in degrees and field 20 is
    always 0; checks.py confirms it against the PX4 log's attitude."""
    out = {}
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "tag_id" in line:
                continue
            try:
                values = [float(f) for f in line.split(",")]
            except ValueError:
                continue
            if len(values) < 20 or values[0] != command_id:
                continue
            key = (values[1], values[3])
            if key in out:
                raise ValueError("duplicate pulse record %r in %s" % (key, path))
            out[key] = (values[16], values[17], values[18], values[15])
    return out


DETECTOR_ROW = re.compile(r"^\s*(\d+),\s*\d+,")


def read_detector_log(path, tag_id):
    """Every pulse row uavrt_detection printed to its log: tag_id, frequency_hz,
    start_time_seconds, predict_next_start_seconds, snr, stft_score, group_seq_counter,
    group_ind, group_snr, noise_psd, detection_status, confirmed_status (Pi clock, to 1 ms)."""
    rows = []
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            m = DETECTOR_ROW.match(line)
            if not m or int(m.group(1)) != tag_id:
                continue
            fields = [f.strip() for f in line.split(",")]
            if len(fields) != 12:
                raise ValueError("unexpected detector row in %s: %r" % (path, line))
            rows.append([float(f) for f in fields])
    return np.array(rows, dtype=float).reshape(-1, 12)


def read_detector_config(path):
    """The key: value pairs of a detector_<id>.config file, as strings."""
    out = {}
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            if ":" in line and not line.startswith("#"):
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip()
    return out


def read_receiver(pi_dir):
    """The airspy_rx command the drone's controller started, and the receiver's serial number,
    from the Pi log folder: MavlinkTagController.log (Cumbria, 2025-11) or MavLinkController.txt
    (Ponui, 2025-03), and airspy_rx.log."""
    command = None
    for name in ("MavlinkTagController.log", "MavLinkController.txt"):
        p = os.path.join(pi_dir, name)
        if os.path.exists(p):
            with open(p, "r", errors="replace") as fh:
                for line in fh:
                    m = re.search(r"(/usr/bin/)?airspy_rx -f [^\n]*?-t \d+", line)
                    if m:
                        command = m.group(0).replace("/usr/bin/", "")
                        break
        if command:
            break
    serial = None
    with open(os.path.join(pi_dir, "airspy_rx.log"), "r", errors="replace") as fh:
        for line in fh:
            m = re.search(r"Serial Number:\s*(0x[0-9A-Fa-f]+)", line)
            if m:
                serial = m.group(1)
                break
    return command, serial


def quaternion_to_euler_deg(q):
    """Roll, pitch, yaw in degrees from PX4's attitude quaternion [w, x, y, z]: Tait-Bryan
    angles in PX4's yaw-pitch-roll (3-2-1) order, as in PX4's src/lib/matrix/matrix/Euler.hpp."""
    w, x, y, z = q.T
    roll = np.degrees(np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
    pitch = np.degrees(np.arcsin(np.clip(2 * (w * y - z * x), -1.0, 1.0)))
    yaw = np.degrees(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    return roll, pitch, yaw


def load_px4(path):
    """The parts of a PX4 log this dataset uses, with times converted to UTC seconds.

    Boot time to UTC: the GPS receiver's UTC stamp against PX4's time of the message that
    carried it (PX4 leaves timestamp_sample at 0 for this CAN-bus GPS, so the receiver-to-PX4
    delay, not measured, stays in the UTC times). Home: the last home position set before the
    middle of the flight; with COM_HOME_IN_AIR = 0 it does not move in flight."""
    ulog = ULog(path, ["sensor_gps", "vehicle_global_position", "vehicle_attitude",
                       "home_position", "vehicle_land_detected", "vehicle_status"])
    topics = {}
    for d in ulog.data_list:
        if d.multi_id == 0:
            topics[d.name] = d.data

    gps = topics["sensor_gps"]
    ok = gps["time_utc_usec"] > 0
    diff_us = (gps["time_utc_usec"][ok].astype(np.float64)
               - gps["timestamp"][ok].astype(np.float64))
    boot_to_utc_s = float(np.median(diff_us)) / 1e6

    def utc(stamps_us):
        return stamps_us.astype(np.float64) / 1e6 + boot_to_utc_s

    gp = topics["vehicle_global_position"]
    att = topics["vehicle_attitude"]
    q = np.column_stack([att["q[%d]" % i] for i in range(4)])
    roll, pitch, yaw = quaternion_to_euler_deg(q)

    land = topics["vehicle_land_detected"]
    landed = land["landed"].astype(int)
    t_land = utc(land["timestamp"])
    takeoff_i = int(np.where(np.diff(landed) == -1)[0][0]) + 1
    landing_i = int(np.where(np.diff(landed) == 1)[0][-1]) + 1
    takeoff_utc = float(t_land[takeoff_i])
    landing_utc = float(t_land[landing_i])

    status = topics["vehicle_status"]
    armed = np.where(status["arming_state"] == 2)[0]
    armed_utc = float(utc(status["timestamp"])[armed[0]])

    if ulog.initial_parameters.get("COM_HOME_IN_AIR", 0) != 0:
        raise ValueError("%s: COM_HOME_IN_AIR is set; home may move in flight" % path)
    home = topics["home_position"]
    t_home = utc(home["timestamp"])
    hi = int(np.where(t_home <= 0.5 * (takeoff_utc + landing_utc))[0][-1])

    flying = (utc(gps["timestamp"]) >= takeoff_utc) & (utc(gps["timestamp"]) <= landing_utc)
    return {
        "boot_to_utc_s": boot_to_utc_s,
        "boot_to_utc_spread_s": float(np.ptp(diff_us)) / 1e6,
        "t_gp": utc(gp["timestamp"]), "lat": gp["lat"].astype(np.float64),
        "lon": gp["lon"].astype(np.float64), "alt": gp["alt"].astype(np.float64),
        "t_att": utc(att["timestamp"]), "roll": roll, "pitch": pitch,
        "yaw_unwrapped": np.degrees(np.unwrap(np.radians(yaw))),
        "home_lat": float(home["lat"][hi]), "home_lon": float(home["lon"][hi]),
        "home_amsl_m": float(home["alt"][hi]), "home_utc": float(t_home[hi]),
        "armed_utc": armed_utc,
        "takeoff_utc": takeoff_utc, "landing_utc": landing_utc,
        "t_land": t_land, "landed": landed,
        "gps_eph_m": float(np.median(gps["eph"][flying])),
        "gps_epv_m": float(np.median(gps["epv"][flying])),
        "gps_sats": int(np.median(gps["satellites_used"][flying])),
        "gps_fix_types": sorted(int(v) for v in np.unique(gps["fix_type"][flying])),
        "gps_alt_equals_ellipsoid": bool(np.all(gps["alt"] == gps["alt_ellipsoid"])),
        "px4_version": ulog.msg_info_dict.get("ver_sw", ""),
        "px4_hardware": ulog.msg_info_dict.get("ver_hw", ""),
    }


# ----------------------------------------------------------------------------------------------
# Aligning the Pi's clock to UTC

def session_start_s(cfg, flight):
    """The two clocks at the start of a session: the ground station's (UTC) from the pulse
    log's file name, and the Pi's from its log folder's name (config.PULSE_LOG_NAME)."""
    g = re.search(cfg.PULSE_LOG_NAME, flight["pulse_log"]).groups()
    ground = dt.datetime(*map(int, g[:6]), tzinfo=dt.timezone.utc).timestamp() + int(g[6]) / 1e3
    p = re.search(cfg.PI_DIR_NAME, flight["pi_log_dir"]).groups()
    pi = dt.datetime(*map(int, p), tzinfo=dt.timezone.utc).timestamp()
    return ground, pi


def horizontal_distance_m(lat1, lon1, lat2, lon2):
    """Equirectangular approximation on a sphere of the WGS84 mean radius (IUGG,
    R1 = 6371008.8 m); under 0.1% error over a few hundred meters. Used only to compare
    positions, never written to the dataset."""
    r = 6371008.8
    lat0 = np.radians(0.5 * (lat1 + lat2))
    dn = np.radians(lat1 - lat2) * r
    de = np.radians(lon1 - lon2) * r * np.cos(lat0)
    return np.hypot(dn, de)


def fit_clock_offset(pi_s, lat, lon, alt_rel, px4):
    """Seconds to add to the Pi's clock to get UTC, for one flight: the shift that best lays
    the track logged with the pulses onto the PX4 log's track (median horizontal distance over
    airborne pulses; 1 s grid within 15 minutes, then 0.01 s within 2 s). MavlinkTagController
    stamps each pulse with the vehicle position nearest the pulse's own time, sampled every
    0.5 s, so the logged track is the real track on the Pi's clock. Airborne here means more
    than 5 m above or below take-off (the Cumbria build used above only)."""
    air = np.abs(alt_rel) > 5.0
    t, la, lo = pi_s[air], lat[air], lon[air]

    def cost(c):
        plat = np.interp(t + c, px4["t_gp"], px4["lat"])
        plon = np.interp(t + c, px4["t_gp"], px4["lon"])
        return float(np.median(horizontal_distance_m(la, lo, plat, plon)))

    guess = round(px4["t_gp"][0] - pi_s[0])
    coarse = [guess + k for k in range(-900, 901)]
    best = coarse[int(np.argmin([cost(c) for c in coarse]))]
    fine = [round(best + k * 0.01, 2) for k in range(-200, 201)]
    costs = [cost(c) for c in fine]
    i = int(np.argmin(costs))
    return fine[i], costs[i]


# ----------------------------------------------------------------------------------------------
# Writing

def fmt(value, spec):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    return spec % value


def utc_iso(t):
    """ISO 8601 UTC to the millisecond, rounded the same way as the utc_unix_s column."""
    ms = int(round(t * 1000.0))
    stamp = dt.datetime.fromtimestamp(ms // 1000, dt.timezone.utc) \
        + dt.timedelta(milliseconds=ms % 1000)
    return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def pulse_row(cfg, r):
    """One output row; r is a dict with the PULSE_COLUMNS keys as numbers or strings."""
    with np.errstate(divide="ignore"):
        noise_dbm = 10.0 * np.log10(r["noise_psd"]) + cfg.NOISE_CAL_DB
    return [
        r["flight_id"], utc_iso(r["utc_unix_s"]), "%d.%03d" % divmod(
            int(round(r["utc_unix_s"] * 1000.0)), 1000),
        r["pi_clock_fmt"] % r["pi_clock_s"], "%d" % r["tag_id"], r["tag_name"],
        "%d" % r["frequency_hz"],
        fmt(r["drone_lat_deg"], "%.7f"), fmt(r["drone_lon_deg"], "%.7f"),
        fmt(r["drone_amsl_m"], "%.2f"), fmt(r["drone_above_takeoff_m"], "%.2f"),
        fmt(r["roll_deg"], "%.2f"), fmt(r["pitch_deg"], "%.2f"), fmt(r["yaw_deg"], "%.2f"),
        "%.4f" % r["snr_db"], "%.4f" % r["group_snr_db"],
        "%.7g" % r["noise_psd"], "%.2f" % noise_dbm,
        "%.6g" % r["stft_score"], "%d" % r["group_seq_counter"], "%d" % r["group_ind"],
    ]


def write_csv(path, columns, rows):
    with open(path, "w", newline="\n") as fh:
        fh.write(",".join(columns) + "\n")
        for row in rows:
            fh.write(",".join(row) + "\n")


def interp_track(t, src_t, src):
    """Values of each array in src at times t, linear in time; also the time from each t to the
    nearest source sample."""
    out = {k: np.interp(t, src_t, v) for k, v in src.items()}
    j = np.clip(np.searchsorted(src_t, t), 1, len(src_t) - 1)
    out["gap_s"] = np.minimum(np.abs(src_t[j] - t), np.abs(src_t[j - 1] - t))
    return out


def track_row(fid, t, lat, lon, amsl, rel, ro, pi_, ya, in_air, source, gap):
    return [
        fid, utc_iso(t), "%d.%03d" % divmod(int(round(t * 1000.0)), 1000),
        fmt(lat, "%.7f"), fmt(lon, "%.7f"), fmt(amsl, "%.2f"), fmt(rel, "%.2f"),
        fmt(ro, "%.2f"), fmt(pi_, "%.2f"), fmt(ya, "%.2f"), in_air, source, "%.2f" % gap,
    ]


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


# ----------------------------------------------------------------------------------------------
# Building

def build_flight(cfg, flight, reader, session_lag_s=None):
    """One flight's rows for every output file, and a summary for flights.yaml."""
    root = cfg.DATA_ROOT
    pulse_path = os.path.join(root, flight["pulse_log"])
    table, warning = reader.read_pulse_table(pulse_path)
    if warning:
        raise ValueError("readpulsetable warned on %s: %s" % (pulse_path, warning))
    command_ids = np.unique(table.command_id)
    if len(command_ids) != 1:
        raise ValueError("more than one record type kept in %s" % pulse_path)
    extra = read_attitude_columns(pulse_path, command_ids[0])
    if len(extra) != len(table):
        raise ValueError("%s: %d pulse records but %d attitude records"
                         % (pulse_path, len(table), len(extra)))
    keys = list(zip(table.tag_id, table.start_time_seconds))
    roll = np.array([extra[k][0] for k in keys])
    pitch = np.array([extra[k][1] for k in keys])
    yaw = np.array([extra[k][2] for k in keys])
    raw_alt = np.array([extra[k][3] for k in keys])
    if not np.all(np.isfinite(raw_alt)):
        raise ValueError("%s has pulse records without an altitude" % pulse_path)
    if not np.all(table.confirmed_status == 1):
        raise ValueError("%s has unconfirmed pulses; this build expects none" % pulse_path)

    fid = flight["flight_id"]
    own_ids = tuple(flight["primary_ids"]) + tuple(flight["secondary_ids"])
    ground_s, pi_s = session_start_s(cfg, flight)
    if flight["px4_log"] is not None:
        px4 = load_px4(os.path.join(root, flight["px4_log"]))
        offset_s, fit_m = fit_clock_offset(table.start_time_seconds, table.lat, table.lon,
                                           table.alt_rel, px4)
        home = px4
        home_amsl = px4["home_amsl_m"]
    else:
        px4 = None
        offset_s, fit_m = round(ground_s - pi_s - session_lag_s, 2), None
        home = {}
        home_amsl = None

    # The track logged with the pulses, on the Pi's clock: every record of every detector in
    # the log (the drone's position does not depend on the detector), one per time stamp.
    order = np.argsort(table.start_time_seconds, kind="stable")
    lt, first = np.unique(table.start_time_seconds[order], return_index=True)
    logged = {
        "lat": table.lat[order][first], "lon": table.lon[order][first],
        "rel": table.alt_rel[order][first], "roll": roll[order][first],
        "pitch": pitch[order][first],
        "yaw_unwrapped": np.degrees(np.unwrap(np.radians(yaw[order][first]))),
    }
    if px4 is None:
        up = np.where(logged["rel"] > 1.0)[0]
        before = (np.arange(len(lt)) < up[0]) & (np.abs(logged["rel"]) < 1.0)
        takeoff_note = "median position logged with the pulses before take-off"
        if not np.any(before):
            # Nothing was heard on the ground: use the vertical climb instead, every position
            # logged before the drone first passed 5 m.
            before = np.arange(len(lt)) < np.where(logged["rel"] > 5.0)[0][0]
            takeoff_note = ("median of the %d positions logged on the climb, below 5 m; none "
                            "was logged on the ground" % int(np.sum(before)))
        home = dict(home, logged_lat=float(np.median(logged["lat"][before])),
                    logged_lon=float(np.median(logged["lon"][before])),
                    takeoff_note=takeoff_note,
                    first_above_1m_utc=float(lt[up[0]] + offset_s),
                    last_above_1m_utc=float(lt[up[-1]] + offset_s),
                    track_gap_max_s=float(np.max(np.diff(lt[up[0]:up[-1] + 1]))))

    def position_at(t_utc):
        """Position, heights and attitude at UTC times t_utc, from the PX4 log or, without one,
        from the logged track; ok is False where neither covers the time."""
        t_utc = np.atleast_1d(np.asarray(t_utc, dtype=float))
        if px4 is not None:
            g = interp_track(t_utc, px4["t_gp"], {"lat": px4["lat"], "lon": px4["lon"],
                                                   "amsl": px4["alt"]})
            a = interp_track(t_utc, px4["t_att"], {"roll": px4["roll"], "pitch": px4["pitch"],
                                                    "yaw": px4["yaw_unwrapped"]})
            ok = (t_utc >= px4["t_gp"][0]) & (t_utc <= px4["t_gp"][-1])
            rel = g["amsl"] - px4["home_amsl_m"]
            return ok, g["lat"], g["lon"], g["amsl"], rel, a["roll"], a["pitch"], a["yaw"], \
                g["gap_s"], "px4_log"
        g = interp_track(t_utc - offset_s, lt, logged)
        ok = ((t_utc - offset_s >= lt[0]) & (t_utc - offset_s <= lt[-1])
              & (g["gap_s"] <= cfg.PULSE_LOG_TRACK_MAX_GAP_S))
        amsl = np.full(len(t_utc), np.nan) if home_amsl is None else home_amsl + g["rel"]
        return ok, g["lat"], g["lon"], amsl, g["rel"], g["roll"], g["pitch"], \
            g["yaw_unwrapped"], g["gap_s"], "pulse_log"

    primary_ids = tuple(flight["primary_ids"])
    primary_times = np.sort(np.concatenate(
        [table.start_time_seconds[table.tag_id == tid] for tid in primary_ids]))
    primary, secondary = [], []
    for i in range(len(table)):
        tid = int(table.tag_id[i])
        if tid not in own_ids:
            continue
        r = {
            "flight_id": fid, "utc_unix_s": table.start_time_seconds[i] + offset_s,
            "pi_clock_s": table.start_time_seconds[i], "pi_clock_fmt": "%.6f",
            "tag_id": tid, "tag_name": cfg.DETECTOR_TAG[tid],
            "frequency_hz": table.frequency_hz[i],
            "drone_lat_deg": table.lat[i], "drone_lon_deg": table.lon[i],
            # The PX4 home position's GPS height plus the relative altitude logged with the
            # pulse; empty where the flight has no PX4 log (README).
            "drone_amsl_m": None if home_amsl is None else home_amsl + table.alt_rel[i],
            "drone_above_takeoff_m": table.alt_rel[i],
            "roll_deg": roll[i], "pitch_deg": pitch[i], "yaw_deg": yaw[i],
            "snr_db": table.snr[i], "group_snr_db": table.group_snr[i],
            "noise_psd": table.noise_psd[i], "stft_score": table.stft_score[i],
            "group_seq_counter": table.group_seq_counter[i], "group_ind": table.group_ind[i],
        }
        row = pulse_row(cfg, r)
        if tid in primary_ids:
            primary.append(row)
        else:
            same = bool(np.any(np.abs(primary_times - table.start_time_seconds[i])
                               < cfg.SAME_PULSE_WINDOW_S))
            secondary.append(row + ["%.3f" % cfg.DETECTOR_INTERPULSE_S[tid],
                                    "true" if same else "false"])

    unconfirmed = []
    pi_dir = os.path.join(root, flight["pi_log_dir"])
    for tid in sorted(own_ids):
        rows = read_detector_log(os.path.join(pi_dir, "detector_%d.log" % tid), tid)
        rows = rows[np.argsort(rows[:, 2], kind="stable")]
        t_pi = rows[:, 2]
        is_conf = rows[:, 11] == 1
        conf_t = t_pi[is_conf]
        for j in np.where(~is_conf)[0]:
            t_utc = t_pi[j] + offset_s
            ok, la_, lo_, am_, re_, ro_, pi__, ya_, _, source = position_at(t_utc)
            inside = bool(ok[0])
            if inside:
                lat, lon, rel = float(la_[0]), float(lo_[0]), float(re_[0])
                amsl = None if np.isnan(am_[0]) else float(am_[0])
                ro, pi_, ya = float(ro_[0]), float(pi__[0]), wrap180(float(ya_[0]))
            else:
                lat = lon = amsl = rel = ro = pi_ = ya = None
            r = {
                "flight_id": fid, "utc_unix_s": t_utc, "pi_clock_s": t_pi[j],
                "pi_clock_fmt": "%.3f", "tag_id": tid, "tag_name": cfg.DETECTOR_TAG[tid],
                "frequency_hz": rows[j, 1], "drone_lat_deg": lat, "drone_lon_deg": lon,
                "drone_amsl_m": amsl, "drone_above_takeoff_m": rel,
                "roll_deg": ro, "pitch_deg": pi_, "yaw_deg": ya,
                "snr_db": rows[j, 4], "group_snr_db": rows[j, 8], "noise_psd": rows[j, 9],
                "stft_score": rows[j, 5], "group_seq_counter": rows[j, 6],
                "group_ind": rows[j, 7],
            }
            repeat = j > 0 and (t_pi[j] - t_pi[j - 1]) < 0.02
            same_conf = bool(np.any(np.abs(conf_t - t_pi[j]) < 0.02))
            unconfirmed.append(pulse_row(cfg, r) + [source if inside else "none",
                                                    "true" if repeat else "false",
                                                    "true" if same_conf else "false"])

    # The track at 1 Hz on whole UTC seconds: over the PX4 log, or over the pulse log.
    if px4 is not None:
        t0, t1 = px4["t_gp"][0], px4["t_gp"][-1]
    else:
        t0, t1 = lt[0] + offset_s, lt[-1] + offset_s
    t_track = np.arange(np.ceil(t0), np.floor(t1) + 1.0)
    ok, la_, lo_, am_, re_, ro_, pi__, ya_, gap, source = position_at(t_track)
    if px4 is not None:
        k = np.clip(np.searchsorted(px4["t_land"], t_track, side="right") - 1, 0, None)
        in_air = np.where(px4["landed"][k] == 0, "true", "false")
    else:
        in_air = np.full(len(t_track), "")
    track = []
    for n in range(len(t_track)):
        if ok[n]:
            track.append(track_row(fid, t_track[n], la_[n], lo_[n],
                                   None if np.isnan(am_[n]) else am_[n], re_[n], ro_[n],
                                   pi__[n], wrap180(ya_[n]), in_air[n], source, gap[n]))
        else:
            track.append(track_row(fid, t_track[n], None, None, None, None, None, None, None,
                                   in_air[n], "none", gap[n]))

    airborne = np.abs(table.alt_rel) > 5.0
    command, serial = read_receiver(pi_dir)
    configs = {tid: read_detector_config(os.path.join(pi_dir, "detector_%d.config" % tid))
               for tid in own_ids}
    summary = {
        "flight": flight, "px4": px4, "home": home, "offset_s": offset_s, "fit_m": fit_m,
        "session_lag_s": ground_s - pi_s - offset_s,
        "n_primary": len(primary), "n_secondary": len(secondary),
        "n_unconfirmed": len(unconfirmed), "n_track": len(track),
        "counts": {int(t): int(np.sum(table.tag_id == t)) for t in np.unique(table.tag_id)},
        "rel_stats": (float(np.median(table.alt_rel[airborne])),
                      float(np.min(table.alt_rel)), float(np.max(table.alt_rel))),
        "receiver_command": command, "receiver_serial": serial, "configs": configs,
    }
    return primary, secondary, unconfirmed, track, summary


def flights_yaml(cfg, summaries):
    """flights.yaml: the fixed text from config.py, with its sources; the numbers derived."""
    lines = list(cfg.YAML_TITLE) + [""] + list(cfg.COMMON_YAML) + ["", "flights:"]
    for s in summaries:
        f, p, h = s["flight"], s["px4"], s["home"]
        lines += [
            "  - flight_id: %s" % f["flight_id"],
            "    kind: %s" % f["kind"],
            "    local_date: %s" % f["local_date"],
            "    tag: %s" % f["tag"],
            "    tag_position_known: %s" % ("true" if f["tag_position_known"] else "false"),
        ]
        if "tag_position_note" in f:
            lines.append("    tag_position_note: \"%s\"" % f["tag_position_note"])
        lines += [
            "    notebook: {ref: \"%s\", quote: \"%s\"}" % (f["notebook_ref"],
                                                          f["notebook_quote"]),
            "    heights_above_takeoff_m: {median_airborne: %.1f, min: %.1f, max: %.1f}  "
            "# logged with the pulses; airborne = more than 5 m from take-off height"
            % s["rel_stats"],
            "    files:",
            "      pulse_log: %s" % f["pulse_log"],
            "      px4_log: %s" % (f["px4_log"] if p is not None
                                   else "null  # none exists for this flight; see README"),
            "      pi_log_dir: %s" % f["pi_log_dir"],
        ]
        if p is not None:
            lines += [
                "    utc:",
                "      armed: %s" % utc_iso(p["armed_utc"]),
                "      takeoff: %s" % utc_iso(p["takeoff_utc"]),
                "      landing: %s" % utc_iso(p["landing_utc"]),
                "    takeoff_point:  # PX4 home position in force during the flight",
                "      lat_deg: %.7f" % p["home_lat"],
                "      lon_deg: %.7f" % p["home_lon"],
                "      amsl_m: %.2f  # GPS height above mean sea level; see README"
                % p["home_amsl_m"],
            ]
        else:
            lines += [
                "    utc:  # no PX4 log: from the logged heights, on the session-start clock",
                "      first_logged_above_1m: %s" % utc_iso(h["first_above_1m_utc"]),
                "      last_logged_above_1m: %s" % utc_iso(h["last_above_1m_utc"]),
                "    takeoff_point:",
                "      lat_deg: %.7f  # %s" % (h["logged_lat"], h["takeoff_note"]),
                "      lon_deg: %.7f" % h["logged_lon"],
                "      amsl_m: null  # no PX4 log; drone_amsl_m is empty for this flight",
            ]
        lines.append("    launch_point_notebook: {lat_deg: %.6f, lon_deg: %.6f}" % (
            f["notebook_launch"]["lat_deg"], f["notebook_launch"]["lon_deg"]))
        if p is not None:
            lines += [
                "    gps_in_flight: {eph_m: %.2f, epv_m: %.2f, satellites: %d, fix_types: %s}"
                % (p["gps_eph_m"], p["gps_epv_m"], p["gps_sats"], p["gps_fix_types"]),
                "    pi_clock_to_utc_offset_s: %.2f  # add to the Pi's time stamps"
                % s["offset_s"],
                "    clock_fit_median_horizontal_m: %.2f" % s["fit_m"],
                "    px4_boot_to_utc_spread_s: %.3f" % p["boot_to_utc_spread_s"],
                "    px4: {version: %s, hardware: %s}" % (p["px4_version"], p["px4_hardware"]),
            ]
        else:
            lines += [
                "    pi_clock_to_utc_offset_s: %.2f  # add to the Pi's time stamps; from the "
                "session-start names, about +-1 s (README)" % s["offset_s"],
                "    logged_track_longest_gap_s: %.2f  # between take-off and landing"
                % h["track_gap_max_s"],
            ]
        lines += [
            "    receiver: {command: '%s', serial: '%s'}  # from the Pi log folder"
            % (s["receiver_command"], s["receiver_serial"]),
            "    detectors:  # from detector_<id>.config",
        ]
        for tid in tuple(f["primary_ids"]) + tuple(f["secondary_ids"]):
            c = s["configs"][tid]
            lines.append(
                "      %d: {role: %s, tag_freq_mhz: %s, interpulse_s: %s, interpulse_"
                "uncertainty_s: %s, pulse_width_s: %s, pulses_per_group: %s, "
                "false_alarm_probability: %s}"
                % (tid, "primary" if tid in f["primary_ids"] else "secondary",
                   c["tagFreqMHz"], c["tip"], c["tipu"], c["tp"], c["K"], c["falseAlarmProb"]))
        own = tuple(f["primary_ids"]) + tuple(f["secondary_ids"])
        lines.append("    confirmed_pulses_in_log: {%s}" % ", ".join(
            "%d: %d" % (k, s["counts"].get(k, 0)) for k in own))
        others = {k: v for k, v in s["counts"].items() if k not in own}
        if others:
            lines.append("    other_detectors_in_log_left_out: {%s}  # another tag; README"
                         % ", ".join("%d: %d" % kv for kv in sorted(others.items())))
        lines.append("    unconfirmed_pulses_in_detector_logs: %d" % s["n_unconfirmed"])
    if cfg.NOT_INCLUDED:
        lines += ["", "not_included:"]
        for name, why in cfg.NOT_INCLUDED:
            lines += ["  - pulse_log: %s" % name, "    why: \"%s\"" % why]
    return "\n".join(lines) + "\n"


def build(cfg, out_dir):
    reader = load_reader(cfg)
    results = {}
    for flight in cfg.FLIGHTS:
        lag = None if flight["px4_log"] is not None else cfg.SESSION_LAG_S
        results[flight["flight_id"]] = build_flight(cfg, flight, reader, session_lag_s=lag)
    primary, secondary, unconfirmed, tracks, summaries = [], [], [], [], []
    for flight in cfg.FLIGHTS:
        p, s, u, t, summary = results[flight["flight_id"]]
        primary += p
        secondary += s
        unconfirmed += u
        tracks += t
        summaries.append(summary)
    write_csv(os.path.join(out_dir, "pulses.csv"), PULSE_COLUMNS, primary)
    write_csv(os.path.join(out_dir, "secondary_detector_pulses.csv"), SECONDARY_COLUMNS,
              secondary)
    write_csv(os.path.join(out_dir, "unconfirmed_pulses.csv"), UNCONFIRMED_COLUMNS,
              unconfirmed)
    write_csv(os.path.join(out_dir, "tracks.csv"), TRACK_COLUMNS, tracks)
    with open(os.path.join(out_dir, "flights.yaml"), "w", newline="\n") as fh:
        fh.write(flights_yaml(cfg, summaries))
    with open(os.path.join(out_dir, "SHA256SUMS"), "w", newline="\n") as fh:
        for name in OUTPUTS:
            with open(os.path.join(out_dir, name), "rb") as g:
                fh.write("%s  %s\n" % (hashlib.sha256(g.read()).hexdigest(), name))
    for s in summaries:
        print("%s: offset %.2f s, %s, session lag %.2f s, %d primary, %d secondary, "
              "%d unconfirmed, %d track rows"
              % (s["flight"]["flight_id"], s["offset_s"],
                 "fit %.2f m" % s["fit_m"] if s["fit_m"] is not None else "no fit",
                 s["session_lag_s"], s["n_primary"], s["n_secondary"], s["n_unconfirmed"],
                 s["n_track"]))


def main(cfg, argv):
    if "--check" in argv:
        tmp = tempfile.mkdtemp(prefix="%s_check_" % cfg.DATASET)
        try:
            build(cfg, tmp)
            bad = [n for n in OUTPUTS + ("SHA256SUMS",)
                   if not filecmp.cmp(os.path.join(tmp, n), os.path.join(cfg.OUT_DIR, n),
                                      shallow=False)]
        finally:
            shutil.rmtree(tmp)
        if bad:
            print("DIFFERENT: " + ", ".join(bad))
            return 1
        print("All files re-created byte for byte.")
        return 0
    build(cfg, cfg.OUT_DIR)
    return 0
