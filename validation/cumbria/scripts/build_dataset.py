#!/usr/bin/env python3
"""Build the Cumbria validation dataset from the raw flight logs.

Reads, for each of the three flights in config.FLIGHTS:
  - the ground station's pulse log (TagTracker, Pulse-*.csv), through uavrt_postflight's
    readpulsetable, which handles the format hazards;
  - the PX4 flight log (.ulg), for the take-off point's height, UTC time, and the vehicle's
    position and attitude at the time of each unconfirmed pulse;
  - the drone's detector logs (detector_<id>.log), the only place unconfirmed pulses are kept.

Writes, into validation/cumbria/:
  pulses.csv                      confirmed pulses from the two detectors set to the tags' real
                                  pulse interval (ids 40 and 42): one row per physical pulse
  secondary_detector_pulses.csv   confirmed pulses from the detectors set to 1.000 s (ids 41, 43)
  unconfirmed_pulses.csv          every unconfirmed detection in the detector logs
  flights.yaml                    each flight's files, times, take-off point and settings
  SHA256SUMS                      hashes of the four files above

Usage:
  python build_dataset.py           build and overwrite the files
  python build_dataset.py --check   build into a temporary folder and compare byte for byte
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

OUTPUTS = ("pulses.csv", "secondary_detector_pulses.csv", "unconfirmed_pulses.csv",
           "flights.yaml")

PULSE_COLUMNS = (
    "flight_id", "utc_time", "utc_unix_s", "pi_clock_s", "tag_id", "tag_name", "frequency_hz",
    "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "drone_above_takeoff_m",
    "roll_deg", "pitch_deg", "yaw_deg", "snr_db", "group_snr_db",
    "noise_psd_iq2_per_hz", "noise_dbm_per_hz", "stft_score", "group_seq_counter", "group_ind",
)
SECONDARY_COLUMNS = PULSE_COLUMNS + ("detector_interpulse_s", "same_pulse_as_primary")
UNCONFIRMED_COLUMNS = PULSE_COLUMNS + ("position_source", "repeat_of_earlier_row",
                                       "same_pulse_as_confirmed")


# ----------------------------------------------------------------------------------------------
# Reading the raw files

def load_reader():
    """Import readpulsetable from uavrt_postflight, and warn if it is not the version used."""
    path = os.path.join(config.POSTFLIGHT_PY, "readpulsetable.py")
    with open(path, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    if digest != config.READER_SHA256:
        print("WARNING: %s differs from uavrt_postflight commit %s; the output may differ."
              % (path, config.READER_COMMIT[:7]), file=sys.stderr)
    spec = importlib.util.spec_from_file_location("readpulsetable", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_attitude_columns(path, command_id):
    """Roll, pitch and yaw (fields 17-19) and the raw altitude (field 16) of each pulse record.

    readpulsetable keeps only the first 16 fields, so the attitude is read here and joined to
    its table on (tag_id, start_time_seconds), parsed from the same text so the keys match
    exactly. In this build of TagTracker (header "# 7, ... orientation_x, _y, _z, _w") fields
    17-19 hold roll, pitch and yaw in degrees and field 20 is always 0; checks.py confirms this
    against the PX4 log's attitude.
    """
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
    """Every pulse row uavrt_detection printed to its log ("EXPECTED GCS ENTRY").

    Each row has twelve fields: tag_id, frequency_hz, start_time_seconds,
    predict_next_start_seconds, snr, stft_score, group_seq_counter, group_ind, group_snr,
    noise_psd, detection_status, confirmed_status. Times are the Pi's clock, to the millisecond.
    """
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


def quaternion_to_euler_deg(q):
    """Roll, pitch, yaw in degrees from PX4's attitude quaternion [w, x, y, z].

    Tait-Bryan angles in the yaw-pitch-roll (3-2-1) order PX4 uses, as in PX4's
    src/lib/matrix/matrix/Euler.hpp (Euler from Dcm), written out for a unit quaternion.
    """
    w, x, y, z = q.T
    roll = np.degrees(np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
    pitch = np.degrees(np.arcsin(np.clip(2 * (w * y - z * x), -1.0, 1.0)))
    yaw = np.degrees(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    return roll, pitch, yaw


def load_px4(path):
    """The parts of a PX4 log this dataset uses, with times converted to UTC seconds."""
    ulog = ULog(path, ["sensor_gps", "vehicle_global_position", "vehicle_attitude",
                       "home_position", "vehicle_land_detected", "vehicle_status"])
    topics = {}
    for d in ulog.data_list:
        if d.multi_id == 0:
            topics[d.name] = d.data

    # Boot time to UTC: the GPS receiver's UTC stamp against PX4's time of the message that
    # carried it. The message's timestamp_sample would be better, but PX4 leaves it at 0 for
    # this CAN-bus GPS, so the time from the receiver's fix to PX4 receiving it (not measured;
    # typically a fraction of a second) is left in the UTC times.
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

    # The home position in force during the flight; the relative altitude logged with each
    # pulse is measured from it. PX4 sets it around arming and take-off (it was updated up to a
    # few seconds after take-off on these flights) and, with COM_HOME_IN_AIR = 0 as here, not
    # again until after landing. So: the last one set before the middle of the flight.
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

def horizontal_distance_m(lat1, lon1, lat2, lon2):
    """Small-distance approximation: an equirectangular projection on a sphere of the WGS84
    mean radius (IUGG, R1 = 6371008.8 m). Under 0.1% error at these few-hundred-meter spans,
    and it is used only to compare positions, never written to the dataset."""
    r = 6371008.8
    lat0 = np.radians(0.5 * (lat1 + lat2))
    dn = np.radians(lat1 - lat2) * r
    de = np.radians(lon1 - lon2) * r * np.cos(lat0)
    return np.hypot(dn, de)


def fit_clock_offset(pi_s, lat, lon, alt_rel, px4):
    """Seconds to add to the Pi's clock to get UTC, for one flight.

    The Pi has no battery-backed clock and had no network in the field, so its clock was days
    off and was reset differently on every boot. MavlinkTagController stamps each pulse with
    the vehicle position nearest the pulse's own time (TelemetryCache::telemetryForTime,
    sampled every 0.5 s), so the logged track is the vehicle's track on the Pi's clock. The
    offset is the shift that best lays it onto the PX4 log's track: the median horizontal
    distance between them, over airborne pulses, minimized by a 1 s grid search within 15
    minutes of the first guess and then a 0.01 s search within 2 s of the best.
    """
    air = alt_rel > 5.0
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


def noise_dbm_per_hz(noise_psd):
    with np.errstate(divide="ignore"):
        return 10.0 * np.log10(noise_psd) + config.NOISE_CAL_DB


def pulse_row(r):
    """One output row; r is a dict with the PULSE_COLUMNS keys as numbers or strings."""
    return [
        r["flight_id"], utc_iso(r["utc_unix_s"]), "%d.%03d" % divmod(
            int(round(r["utc_unix_s"] * 1000.0)), 1000),
        r["pi_clock_fmt"] % r["pi_clock_s"], "%d" % r["tag_id"], r["tag_name"],
        "%d" % r["frequency_hz"],
        fmt(r["drone_lat_deg"], "%.7f"), fmt(r["drone_lon_deg"], "%.7f"),
        fmt(r["drone_amsl_m"], "%.2f"), fmt(r["drone_above_takeoff_m"], "%.2f"),
        fmt(r["roll_deg"], "%.2f"), fmt(r["pitch_deg"], "%.2f"), fmt(r["yaw_deg"], "%.2f"),
        "%.4f" % r["snr_db"], "%.4f" % r["group_snr_db"],
        "%.7g" % r["noise_psd"], "%.2f" % noise_dbm_per_hz(r["noise_psd"]),
        "%.6g" % r["stft_score"], "%d" % r["group_seq_counter"], "%d" % r["group_ind"],
    ]


def write_csv(path, columns, rows):
    with open(path, "w", newline="\n") as fh:
        fh.write(",".join(columns) + "\n")
        for row in rows:
            fh.write(",".join(row) + "\n")


# ----------------------------------------------------------------------------------------------
# Building

def build_flight(flight, reader):
    root = config.DATA_ROOT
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
    # readpulsetable replaces a missing altitude with 0; make sure none was missing.
    if not np.all(np.isfinite(raw_alt)):
        raise ValueError("%s has pulse records without an altitude" % pulse_path)
    if not np.all(table.confirmed_status == 1):
        raise ValueError("%s has unconfirmed pulses; this build expects none" % pulse_path)

    px4 = load_px4(os.path.join(root, flight["px4_log"]))
    offset_s, fit_m = fit_clock_offset(table.start_time_seconds, table.lat, table.lon,
                                       table.alt_rel, px4)

    fid = flight["flight_id"]
    confirmed = {}
    primary, secondary = [], []
    primary_times = {tid: table.start_time_seconds[table.tag_id == tid]
                     for tid in config.PRIMARY_IDS}
    for i in range(len(table)):
        tid = int(table.tag_id[i])
        r = {
            "flight_id": fid, "utc_unix_s": table.start_time_seconds[i] + offset_s,
            "pi_clock_s": table.start_time_seconds[i], "pi_clock_fmt": "%.6f",
            "tag_id": tid, "tag_name": config.TAG_NAME_BY_ID[tid],
            "frequency_hz": table.frequency_hz[i],
            "drone_lat_deg": table.lat[i], "drone_lon_deg": table.lon[i],
            # Height above mean sea level: the PX4 home position's GPS height, set when the
            # vehicle armed, plus the relative altitude logged with the pulse. checks.py shows
            # this equals the PX4 log's own global altitude at the pulse time.
            "drone_amsl_m": px4["home_amsl_m"] + table.alt_rel[i],
            "drone_above_takeoff_m": table.alt_rel[i],
            "roll_deg": roll[i], "pitch_deg": pitch[i], "yaw_deg": yaw[i],
            "snr_db": table.snr[i], "group_snr_db": table.group_snr[i],
            "noise_psd": table.noise_psd[i], "stft_score": table.stft_score[i],
            "group_seq_counter": table.group_seq_counter[i], "group_ind": table.group_ind[i],
        }
        row = pulse_row(r)
        if tid in config.PRIMARY_IDS:
            primary.append(row)
        else:
            others = primary_times[config.TAGS[config.TAG_NAME_BY_ID[tid]]["primary_id"]]
            same = bool(np.any(np.abs(others - table.start_time_seconds[i])
                               < config.SAME_PULSE_WINDOW_S))
            secondary.append(row + ["%.3f" % config.DETECTOR_INTERPULSE_S[tid],
                                    "true" if same else "false"])
        confirmed.setdefault(tid, []).append(table.start_time_seconds[i])

    unconfirmed = []
    for tid in sorted(config.TAG_NAME_BY_ID):
        rows = read_detector_log(
            os.path.join(root, flight["pi_log_dir"], "detector_%d.log" % tid), tid)
        rows = rows[np.argsort(rows[:, 2], kind="stable")]
        t_pi = rows[:, 2]
        is_conf = rows[:, 11] == 1
        conf_t = t_pi[is_conf]
        for j in np.where(~is_conf)[0]:
            t_utc = t_pi[j] + offset_s
            inside = px4["t_gp"][0] <= t_utc <= px4["t_gp"][-1]
            if inside:
                lat = float(np.interp(t_utc, px4["t_gp"], px4["lat"]))
                lon = float(np.interp(t_utc, px4["t_gp"], px4["lon"]))
                amsl = float(np.interp(t_utc, px4["t_gp"], px4["alt"]))
                rel = amsl - px4["home_amsl_m"]
                ro = float(np.interp(t_utc, px4["t_att"], px4["roll"]))
                pi_ = float(np.interp(t_utc, px4["t_att"], px4["pitch"]))
                ya = float(np.interp(t_utc, px4["t_att"], px4["yaw_unwrapped"]))
                ya = (ya + 180.0) % 360.0 - 180.0
            else:
                lat = lon = amsl = rel = ro = pi_ = ya = None
            r = {
                "flight_id": fid, "utc_unix_s": t_utc, "pi_clock_s": t_pi[j],
                "pi_clock_fmt": "%.3f", "tag_id": tid, "tag_name": config.TAG_NAME_BY_ID[tid],
                "frequency_hz": rows[j, 1], "drone_lat_deg": lat, "drone_lon_deg": lon,
                "drone_amsl_m": amsl, "drone_above_takeoff_m": rel,
                "roll_deg": ro, "pitch_deg": pi_, "yaw_deg": ya,
                "snr_db": rows[j, 4], "group_snr_db": rows[j, 8], "noise_psd": rows[j, 9],
                "stft_score": rows[j, 5], "group_seq_counter": rows[j, 6],
                "group_ind": rows[j, 7],
            }
            repeat = j > 0 and (t_pi[j] - t_pi[j - 1]) < 0.02
            same_conf = bool(np.any(np.abs(conf_t - t_pi[j]) < 0.02))
            unconfirmed.append(pulse_row(r) + ["px4_log" if inside else "none",
                                               "true" if repeat else "false",
                                               "true" if same_conf else "false"])

    summary = {
        "flight": flight, "px4": px4, "offset_s": offset_s, "fit_m": fit_m,
        "n_primary": len(primary), "n_secondary": len(secondary),
        "n_unconfirmed": len(unconfirmed),
        "counts": {tid: int(np.sum(table.tag_id == tid)) for tid in config.TAG_NAME_BY_ID},
        "survey_rel_m": float(np.median(table.alt_rel[table.alt_rel > 0.5 * flight[
            "survey_altitude_ft"] * 0.3048])),
    }
    return primary, secondary, unconfirmed, summary


def flights_yaml(summaries):
    """flights.yaml. The fixed text is hand-written with its sources; the numbers are derived."""
    lines = [
        "# The three Cumbria flights in this dataset: the same scan flown at 200, 300 and 400 ft",
        "# over two test tags, 2025-11-21, from one launch point. Written by",
        "# scripts/build_dataset.py; edit that script, not this file. Paths are relative to",
        "# FLIGHT_TESTING_DATA in Michael Shafer's OneDrive. Times are UTC.",
        "",
        "# Common to all three flights. Sources are given per item.",
        "common:",
        "  site: Graythwaite, west of Windermere, Cumbria, England  # notebook, 2025-11-21",
        "  date: 2025-11-21",
        "  aircraft: NAU VHF drone, CubePilot Cube Orange+ running PX4  # PX4 log header",
        "  gps: CubePilot Here3+ on CAN  # uavrt hub, aircraft/NAU_VHF_DRONE.md",
        "  receiver:",
        "    model: Airspy Mini",
        "    serial: '0x10A862DC344C5563'  # airspy_rx.log in each Pi log folder",
        "    location: inside the drone's RF shield, plugged into the Raspberry Pi  "
        "# uavrt hub, testing/2025-11-24-cumbria-mini-choke/README.md",
        "    command: /usr/bin/airspy_rx -f 173.705000 -a 3000000 -r /dev/stdout -h 21 -t 0  "
        "# MavlinkTagController.log",
        "    gain: sensitivity preset 21 of 0-21 (the '-h 21' option; the maximum)",
        "    center_frequency_hz: 173705000",
        "    sample_rate_hz: 3000000",
        "    processing: csdr-uavrt fir_decimate_cc 8 to 375 kHz, then airspy_channelize to "
        "3750 Hz channels  # uavrt hub, docs/SOFTWARE_CONTEXT.md section 4",
        "  antenna:",
        "    model: Larsen (Pulse Electronics) PHW150C, end-fed half-wave for 144-174 MHz, "
        "no ground plane  # uavrt hub, aircraft/NAU_VHF_DRONE.md",
        "    whip: trimmed with a NanoVNA to about 173 MHz for Cumbria; exact frequency and "
        "length not recorded  # same",
        "    mounting: hangs below the aircraft on its coax  # same",
        "    cable: RG-316, 15 ft (about 4.6 m)  # uavrt hub, testing/2025-11-24-cumbria-mini-"
        "choke/README.md",
        "    choke: common-mode choke at the receiver's SMA connector, fitted on every flight "
        "from 2025-11-18 to 2025-11-24  # same",
        "    cable_loss_db: not measured for this cable at 173 MHz",
        "  detector:",
        "    software: uavrt_detection, built from a commit no later than 57668745 "
        "(2025-03-18); 'ros2enable: false' in the configs  # detector_<id>.config",
        "    pulse_width_s: 0.030  # 'tp' in detector_<id>.config (the detector's setting)",
        "    pulses_per_group: 3  # 'K'",
        "    false_alarm_probability: 0.01",
        "    ids: {40: 'tag A, 1.505 s interval', 41: 'tag A, 1.000 s interval', "
        "42: 'tag B, 1.505 s interval', 43: 'tag B, 1.000 s interval'}",
        "  ground_station: TagTracker on a Herelink controller (writes the pulse logs)",
        "  pulse_log_reader: uavrt_postflight %s, python/readpulsetable.py"
        % config.READER_COMMIT[:7],
        "  noise_calibration_db: %.2f  # noise_dbm_per_hz = 10*log10(noise_psd) + this; "
        "uavrt hub tools/analysis/pulse_log_noise.py" % config.NOISE_CAL_DB,
        "  launch_point_notebook: {lat_deg: %.6f, lon_deg: %.6f}  "
        "# notebook, 2025-11-21 entry 3" % (config.NOTEBOOK_LAUNCH["lat_deg"],
                                            config.NOTEBOOK_LAUNCH["lon_deg"]),
        "",
        "flights:",
    ]
    for s in summaries:
        f, p = s["flight"], s["px4"]
        ft = f["survey_altitude_ft"]
        lines += [
            "  - flight_id: %s" % f["flight_id"],
            "    notebook_entry: %d" % f["notebook_entry"],
            "    survey_altitude: {ft: %d, m: %.1f, logged_median_above_takeoff_m: %.1f}"
            % (ft, ft * 0.3048, s["survey_rel_m"]),
            "    files:",
            "      pulse_log: %s" % f["pulse_log"],
            "      px4_log: %s" % f["px4_log"],
            "      pi_log_dir: %s" % f["pi_log_dir"],
            "    utc:",
            "      armed: %s" % utc_iso(p["armed_utc"]),
            "      takeoff: %s" % utc_iso(p["takeoff_utc"]),
            "      landing: %s" % utc_iso(p["landing_utc"]),
            "    takeoff_point:  # PX4 home position in force during the flight",
            "      lat_deg: %.7f" % p["home_lat"],
            "      lon_deg: %.7f" % p["home_lon"],
            "      amsl_m: %.2f  # GPS height above mean sea level; see README" % p["home_amsl_m"],
            "    gps_in_flight: {eph_m: %.2f, epv_m: %.2f, satellites: %d, fix_types: %s}"
            % (p["gps_eph_m"], p["gps_epv_m"], p["gps_sats"], p["gps_fix_types"]),
            "    pi_clock_to_utc_offset_s: %.2f  # add to the Pi's time stamps" % s["offset_s"],
            "    clock_fit_median_horizontal_m: %.2f" % s["fit_m"],
            "    px4_boot_to_utc_spread_s: %.3f" % p["boot_to_utc_spread_s"],
            "    px4: {version: %s, hardware: %s}" % (p["px4_version"], p["px4_hardware"]),
            "    confirmed_pulses_in_log: {40: %d, 41: %d, 42: %d, 43: %d}"
            % tuple(s["counts"][k] for k in (40, 41, 42, 43)),
            "    unconfirmed_pulses_in_detector_logs: %d" % s["n_unconfirmed"],
        ]
    return "\n".join(lines) + "\n"


def build(out_dir):
    reader = load_reader()
    primary, secondary, unconfirmed, summaries = [], [], [], []
    for flight in config.FLIGHTS:
        p, s, u, summary = build_flight(flight, reader)
        primary += p
        secondary += s
        unconfirmed += u
        summaries.append(summary)
    write_csv(os.path.join(out_dir, "pulses.csv"), PULSE_COLUMNS, primary)
    write_csv(os.path.join(out_dir, "secondary_detector_pulses.csv"), SECONDARY_COLUMNS,
              secondary)
    write_csv(os.path.join(out_dir, "unconfirmed_pulses.csv"), UNCONFIRMED_COLUMNS,
              unconfirmed)
    with open(os.path.join(out_dir, "flights.yaml"), "w", newline="\n") as fh:
        fh.write(flights_yaml(summaries))
    with open(os.path.join(out_dir, "SHA256SUMS"), "w", newline="\n") as fh:
        for name in OUTPUTS:
            with open(os.path.join(out_dir, name), "rb") as g:
                fh.write("%s  %s\n" % (hashlib.sha256(g.read()).hexdigest(), name))
    for s in summaries:
        print("%s: offset %.2f s, fit %.2f m, %d primary, %d secondary, %d unconfirmed"
              % (s["flight"]["flight_id"], s["offset_s"], s["fit_m"], s["n_primary"],
                 s["n_secondary"], s["n_unconfirmed"]))


def main(argv):
    if "--check" in argv:
        tmp = tempfile.mkdtemp(prefix="cumbria_check_")
        try:
            build(tmp)
            bad = [n for n in OUTPUTS + ("SHA256SUMS",)
                   if not filecmp.cmp(os.path.join(tmp, n), os.path.join(config.OUT_DIR, n),
                                      shallow=False)]
        finally:
            shutil.rmtree(tmp)
        if bad:
            print("DIFFERENT: " + ", ".join(bad))
            return 1
        print("All files re-created byte for byte.")
        return 0
    build(config.OUT_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
