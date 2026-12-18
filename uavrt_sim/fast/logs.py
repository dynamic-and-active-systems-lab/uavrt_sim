"""The fast simulator's output files: the truth log and TagTracker's pulse log (INTERFACES sections
7 and 13).

Truth log, `truth.csv`: the contract's columns in its order, then the fast simulator's five
(level_jitter_db, p_over_n0_db_hz, reported, reported_snr_db, report_lost), one row per pulse
simulated, in time order. reported is 1 for a pulse in the pulse log; report_lost (added by task
w5-2) is 1 for a pulse the detector confirmed whose report the radio link lost (INTERFACES section
13), so it is not in the pulse log; reported_snr_db is the detector's SNR whenever either is 1. Numbers are written as the SITL injector writes them (uavrt_sim/sitl/injector.py, _fmt):
Python's shortest repr after rounding to 9 decimals, or 6 decimals at 1e6 and above (the UTC times).

Pulse log, `Pulse-<start>.csv`: TagTracker's format as its CSVLogManager writes it (TagTracker
3087d20, custom/src/CSVLogManager.cc, _csvWritePulseHeader and _csvLogPulse): one header line
"# 7, tag_id, ..., antenna_offset" and one record per confirmed pulse, its fields joined by ", ",
the command id 7 (COMMAND_ID_PULSE, custom/tunnel-protocol/TunnelProtocol.h) first. Times, SNRs and
positions to 6 decimals, the noise density with 7 significant digits. How each column is filled:

- tag_id: the tag's number, 1, 2, ... in the scenario's order (run.json records the map);
- frequency_hz: the tag's true carrier, rounded to the hertz (the detector reports its estimate of
  it: channel center plus measured offset, gap 11);
- start_time_seconds: the pulse's start in UTC POSIX seconds (pose table's start_utc + the pulse's
  time; no receiver clock lag, gap 8); a pulse_detector report: its fold's start;
- predict_next_start_seconds: uavrt_detection's own guess, start + tip - tipu - tipj (1.425 s after
  the start at Cumbria's settings, as the real logs show); pulse_detector: start + tip;
- snr, noise_psd: from the detection model; noise_psd is the reported density in the receiver's
  units, 10^((noise_dbm_per_hz + c)/10), with c the receiver's calibration (NOISE_CAL_DB);
- stft_score: no model value; filled so that the detector's own relation holds, noise_psd =
  stft_score dt^2/T / (1 + 10^(snr/10)) with dt = 1/fs and T the window of ceil(tp fs) samples
  (validation/cumbria/README.md, "Noise and signal level": the real logs obey it on every pulse);
- group_seq_counter, group_ind, group_snr: the model's group number per tag (1, 2, ...), the
  pulse's place in its segment (1 to 3), and the linear mean of the segment's reported SNRs (which
  is how the real logs' group_snr relates to their snr: 17.62 dB from 16.94, 18.54 and 17.20 dB in
  the first group of the 200 ft survey's log);
- detection_status, confirmed_status: 1 and 1 (the pulse log holds confirmed pulses only);
- latitude, longitude: the drone at the pulse (for a report with no pulse of its own, at the
  report's time, from the pose table, or the last pose simulated if that time has none);
- altitude_rel: the drone's height above the take-off point, gap 3 inverted: drone_amsl_m - (the
  elevation model's ground at the take-off point + GPS_ANTENNA_ON_LANDED_DRONE_M);
- roll_deg, pitch_deg, yaw_deg: the attitude used; antenna_offset: 0.

TagTracker also writes a second header line for pulse_detector's own records, with a command id
defined outside its repository (uavrt_interfaces); it is left out here, and pulse_detector's
reports are written as ordinary records (INTERFACES section 13 asks for the 20-column format).
"""

from __future__ import annotations

import csv
import datetime as dt
import math
from pathlib import Path

import numpy as np

from .chain import PulseRecord, tag_carrier_hz

TRUTH_COLUMNS = (
    "tag_id", "pulse_index", "emit_wall_unix_s", "emit_px4_boot_s", "emit_stream_s",
    "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "roll_deg", "pitch_deg", "yaw_deg",
    "pose_age_s", "tag_carrier_hz", "tuned_frequency_hz", "stream_offset_hz", "slant_range_m",
    "elevation_at_drone_deg", "near_loss_db", "far_loss_db", "blend_weight", "rx_gain_direct_dbi",
    "polarization_loss_db", "tag_cover_loss_db", "cable_loss_db", "shadowing_db", "fading_db",
    "received_power_dbm", "noise_dbm_per_hz",
    "level_jitter_db", "p_over_n0_db_hz", "reported", "reported_snr_db", "report_lost",
)

PULSE_LOG_COLUMNS = (
    "tag_id", "frequency_hz", "start_time_seconds", "predict_next_start_seconds", "snr", "stft_score",
    "group_seq_counter", "group_ind", "group_snr", "noise_psd", "detection_status", "confirmed_status",
    "latitude", "longitude", "altitude_rel", "roll_deg", "pitch_deg", "yaw_deg", "antenna_offset",
)
COMMAND_ID_PULSE = 7

# Height of the GPS antenna above the ground on the landed drone, for gap 3. Not measured; task
# w1-5's report (item 2) says "about 0.3 m", and validation/cumbria/comparison/compare.py uses it
# (GPS_ANTENNA_ON_LANDED_DRONE_M).
GPS_ANTENNA_ON_LANDED_DRONE_M = 0.3

# noise_dbm_per_hz = 10 log10(noise_psd) - NOISE_CAL_DB[receiver type]. Airspy Mini at gain 21: the
# hub's bench calibration of 2026-11-18 (tools/analysis/pulse_log_noise.py; validation/cumbria/README.md,
# "Noise and signal level"). HF+: the same script's "-59.81 - 35.7 (unchecked)".
NOISE_CAL_DB = {"airspy_mini": 59.81, "hf_plus": 59.81 + 35.7}


def fmt(v) -> str:
    """As the SITL injector's truth log (uavrt_sim/sitl/injector.py, _fmt)."""
    if v is None:
        return ""
    if isinstance(v, (bool, np.bool_)):
        return "1" if v else "0"
    if isinstance(v, (np.floating, np.integer)):
        v = v.item()
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return repr(round(v, 9)) if abs(v) < 1e6 else f"{v:.6f}"
    return str(v)


def truth_row(r: PulseRecord, start_utc_unix_s: float, carrier_hz: float, tuned_hz: float) -> list[str]:
    row = {
        "tag_id": r.tag_id, "pulse_index": r.index, "emit_wall_unix_s": start_utc_unix_s + r.t_s,
        "emit_px4_boot_s": None, "emit_stream_s": None,
        "drone_lat_deg": r.lat_deg, "drone_lon_deg": r.lon_deg, "drone_amsl_m": r.amsl_m,
        "roll_deg": r.roll_deg, "pitch_deg": r.pitch_deg, "yaw_deg": r.yaw_deg, "pose_age_s": 0.0,
        "tag_carrier_hz": carrier_hz, "tuned_frequency_hz": tuned_hz, "stream_offset_hz": carrier_hz - tuned_hz,
        **r.link,
        "shadowing_db": r.shadowing_db, "fading_db": r.fading_db, "received_power_dbm": r.received_power_dbm,
        "noise_dbm_per_hz": r.noise_dbm_per_hz, "level_jitter_db": r.level_jitter_db,
        "p_over_n0_db_hz": r.p_over_n0_db_hz, "reported": r.reported,
        "reported_snr_db": r.reported_snr_db if (r.reported or r.report_lost) else None,
        "report_lost": r.report_lost,
    }
    return [fmt(row[c]) for c in TRUTH_COLUMNS]


def write_truth(path: Path, comments: dict, records: list[PulseRecord], scenario, start_utc_unix_s: float,
                tuned_hz: float) -> None:
    carriers = {t.id: tag_carrier_hz(t) for t in scenario.tags}
    with open(path, "w", newline="") as f:
        for k, v in comments.items():
            f.write(f"# {k}: {v}\n")
        w = csv.writer(f, lineterminator="\n")
        w.writerow(TRUTH_COLUMNS)
        for r in sorted((r for r in records if r.covered), key=lambda r: (r.t_s, r.tag_id)):
            w.writerow(truth_row(r, start_utc_unix_s, carriers[r.tag_id], tuned_hz))


def pulse_log_name(start_utc_unix_s: float) -> str:
    """Pulse-yyyy-MM-dd-hh-mm-ss-zzz.csv, TagTracker's name (CSVLogManager::fileTimestamp), from the
    run's start in UTC (TagTracker uses the ground station's local time)."""
    ms = int(round(start_utc_unix_s * 1000.0))
    t = dt.datetime.fromtimestamp(ms // 1000, dt.timezone.utc)
    return f"Pulse-{t:%Y-%m-%d-%H-%M-%S}-{ms % 1000:03d}.csv"


def stft_score(noise_psd: float, snr_db: float, fs_hz: float, tp_s: float) -> float:
    """The score that makes noise_psd = score dt^2/T / (1 + 10^(snr/10)) hold (module docstring)."""
    window = math.ceil(tp_s * fs_hz - 1e-9)
    return noise_psd * (1.0 + 10.0 ** (snr_db / 10.0)) * window * fs_hz


def pulse_log_record(values: dict) -> str:
    v = values
    f6 = lambda x: f"{x:.6f}"  # noqa: E731  QString::arg(x, 0, 'f', 6)
    fields = [str(COMMAND_ID_PULSE), str(v["tag_id"]), str(v["frequency_hz"]), f6(v["start_time_seconds"]),
              f6(v["predict_next_start_seconds"]), f6(v["snr"]), f6(v["stft_score"]), str(v["group_seq_counter"]),
              str(v["group_ind"]), f6(v["group_snr"]), "%.7g" % v["noise_psd"], "1", "1", f6(v["latitude"]),
              f6(v["longitude"]), f6(v["altitude_rel"]), f6(v["roll_deg"]), f6(v["pitch_deg"]), f6(v["yaw_deg"]),
              f6(0.0)]
    return ", ".join(fields)


def pulse_log_header() -> str:
    return f"# {COMMAND_ID_PULSE}, " + ", ".join(PULSE_LOG_COLUMNS)


def read_pulse_log(path: Path) -> list[dict]:
    """Read a pulse log back by the hub's rules (uavrt_postflight readpulsetable.py, and
    validation/cumbria/scripts/build_dataset.py for the attitude): skip header lines (starting "#"
    or holding "tag_id"), parse each record positionally as numbers, keep records of the dominant
    command id with at least 16 fields; fields 17 to 19 are roll, pitch and yaw. Values as floats."""
    rows = []
    with open(path, errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "tag_id" in s:
                continue
            vals = []
            for x in s.split(","):
                try:
                    vals.append(float(x))
                except ValueError:
                    break
            if len(vals) >= 16:
                rows.append(vals)
    if not rows:
        return []
    ids, counts = np.unique([r[0] for r in rows], return_counts=True)
    keep = ids[np.argmax(counts)]
    names = ("command_id",) + PULSE_LOG_COLUMNS
    return [dict(zip(names, r)) for r in rows if r[0] == keep]
