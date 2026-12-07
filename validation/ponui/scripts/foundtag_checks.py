"""Shared cross-checks for the found-tag datasets (validation/ponui and
validation/cumbria-dropped-tag). Each folder's checks.py calls run() with its config and the
dataset-specific parts (elevation tiles, sites, slope). Prints every number the READMEs and the
task report quote; the output is saved as checks_output.txt.

Reads the dataset's own CSV files and, where a flight has one, its PX4 log. Network access is
not used. pyproj (a project dependency) is needed; rasterio (also a project dependency) only for
the elevation look-ups, which are skipped with a note if it or a raster is missing.
"""

import csv
import datetime as dt
import os
import re
from collections import defaultdict

import numpy as np
from pyproj import Geod

import foundtag

GEOD = Geod(ellps="WGS84")


# ----------------------------------------------------------------------------------------------
# Loading

def load_csv(path):
    """A CSV written by the build, as a dict of numpy arrays (numbers where they parse)."""
    with open(path, newline="") as fh:
        rows = list(csv.reader(fh))
    head, body = rows[0], rows[1:]
    out = {}
    for i, name in enumerate(head):
        col = [r[i] for r in body]
        try:
            out[name] = np.array([float(v) if v != "" else np.nan for v in col])
        except ValueError:
            out[name] = np.array(col)
    return out


def subset(d, mask):
    return {k: v[mask] for k, v in d.items()}


def utc_hms(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def dist_bearing(lat0, lon0, lat, lon):
    """Ground (WGS84 geodesic) distance in meters and bearing in degrees from (lat0, lon0)."""
    lat = np.atleast_1d(lat)
    lon = np.atleast_1d(lon)
    az, _, d = GEOD.inv(np.full(lat.shape, lon0), np.full(lat.shape, lat0), lon, lat)
    return d, az % 360.0


def compass(az):
    names = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W",
             "WNW", "NW", "NNW"]
    return names[int(((az + 11.25) % 360) // 22.5)]


def train_period_s(t, nominal):
    """A detector's pulse interval from its whole train: the time from first to last pulse over
    the number of intervals, counting each spacing as the whole number of nominal intervals it
    spans (so missed pulses do not bias it). Spacings within 10% of a whole number only."""
    t = np.sort(t)
    d = np.diff(t)
    k = np.round(d / nominal)
    ok = (k >= 1) & (np.abs(d - k * nominal) < 0.1 * nominal)
    if ok.sum() < 3:
        return float("nan")
    return float(np.sum(d[ok]) / np.sum(k[ok]))


def airborne(t_utc, rel, px4):
    """True where the drone was flying: by PX4's land detector where there is a PX4 log (the
    Ponui flights followed terrain and passed through their take-off height in the air), else
    more than 5 m above take-off."""
    if px4 is None:
        return np.asarray(rel) > 5.0
    k = np.clip(np.searchsorted(px4["t_land"], t_utc, side="right") - 1, 0, None)
    return px4["landed"][k] == 0


# ----------------------------------------------------------------------------------------------
# Sections

def section(title):
    print()
    print("=" * 100)
    print(title)
    print("=" * 100)


def check_files_and_clock(cfg, pulses, px4s, extra_px4=()):
    section("1. Which files belong together, and the clock")
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        ground_s, pi_s = foundtag.session_start_s(cfg, f)
        p = subset(pulses, pulses["flight_id"] == fid)
        first_pi = np.min(p["pi_clock_s"])
        print("%s:" % fid)
        print("   pulse-log name %s UTC; Pi folder name %s (Pi clock); first pulse %.1f s after "
              "the folder name" % (utc_hms(ground_s), utc_hms(pi_s), first_pi - pi_s))
        px4 = px4s.get(fid)
        if px4 is None:
            print("   no PX4 log. Offset = names' difference - %.2f s (config.SESSION_LAG_S) = "
                  "%.2f s" % (cfg.SESSION_LAG_S, ground_s - pi_s - cfg.SESSION_LAG_S))
            continue
        print("   PX4 log armed %s UTC, %.0f s after the pulse-log name"
              % (utc_hms(px4["armed_utc"]), px4["armed_utc"] - ground_s))
        # Refit, and fit the halves separately.
        t, la, lo, rel = p["pi_clock_s"], p["drone_lat_deg"], p["drone_lon_deg"], \
            p["drone_above_takeoff_m"]
        # The offset the dataset uses (fitted by the build on every detector's records).
        off = float(np.round(np.median(p["utc_unix_s"] - p["pi_clock_s"]), 2))
        air = np.abs(rel) > 5.0
        plat = np.interp(t[air] + off, px4["t_gp"], px4["lat"])
        plon = np.interp(t[air] + off, px4["t_gp"], px4["lon"])
        dd = foundtag.horizontal_distance_m(la[air], lo[air], plat, plon)
        mid = np.median(t[air])
        h1 = foundtag.fit_clock_offset(t[t < mid], la[t < mid], lo[t < mid], rel[t < mid], px4)
        h2 = foundtag.fit_clock_offset(t[t >= mid], la[t >= mid], lo[t >= mid], rel[t >= mid],
                                       px4)
        print("   dataset's offset %.2f s: the primary detector's logged positions a median "
              "%.2f m from the PX4 track, 95%% within %.2f m (%d pulses more than 5 m from "
              "take-off height); refitted on each half of those pulses: %.2f and %.2f s"
              % (off, np.median(dd), np.percentile(dd, 95), air.sum(), h1[0], h2[0]))
        print("   session-start lag (names' difference minus the dataset's offset): %.2f s"
              % (ground_s - pi_s - off))
    # Flights sharing one boot of the Pi share its clock: their offsets should agree.
    offs = {}
    for f in cfg.FLIGHTS:
        if f["flight_id"] in px4s and px4s[f["flight_id"]] is not None:
            p = subset(pulses, pulses["flight_id"] == f["flight_id"])
            offs[f["flight_id"]] = float(np.median(p["utc_unix_s"] - p["pi_clock_s"]))
    ids = list(offs)
    for a, b in zip(ids[:-1], ids[1:]):
        if abs(offs[a] - offs[b]) < 60:
            print("   %s and %s: offsets %.2f s apart; one boot of the Pi, so the same clock: an "
                  "independent check of the fit" % (a, b, abs(offs[a] - offs[b])))
    for name, path in extra_px4:
        print("Other PX4 log, %s:" % name)
        try:
            from pyulog import ULog
            u = ULog(path, ["sensor_gps", "vehicle_land_detected", "vehicle_status"])
            topics = {d.name: d.data for d in u.data_list if d.multi_id == 0}
            gps = topics.get("sensor_gps")
            n_utc = int(np.sum(gps["time_utc_usec"] > 0)) if gps is not None else 0
            dur = (u.last_timestamp - u.start_timestamp) / 1e6
            land = topics.get("vehicle_land_detected")
            flew = bool(land is not None and np.any(land["landed"] == 0))
            armed = topics.get("vehicle_status")
            was_armed = bool(armed is not None and np.any(armed["arming_state"] == 2))
            print("   %.0f s long; GPS messages with UTC: %d; armed: %s; left the ground: %s"
                  % (dur, n_utc, was_armed, flew))
            if n_utc:
                ok = gps["time_utc_usec"] > 0
                b2u = np.median(gps["time_utc_usec"][ok] - gps["timestamp"][ok].astype(float))
                print("   UTC %s to %s" % (utc_hms((u.start_timestamp + b2u) / 1e6),
                                         utc_hms((u.last_timestamp + b2u) / 1e6)))
        except Exception as exc:  # report, do not stop the checks
            print("   could not read: %r" % (exc,))


def check_heights_attitude(cfg, pulses, px4s, ground_at=None):
    section("2. Heights and attitude against the PX4 log")
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        px4 = px4s.get(fid)
        p = subset(pulses, pulses["flight_id"] == fid)
        if px4 is None:
            print("%s: no PX4 log; drone_amsl_m is empty; attitude not checked" % fid)
            o = np.argsort(p["utc_unix_s"])
            rel = p["drone_above_takeoff_m"][o]
            below = np.arange(len(rel)) < np.where(rel > 5.0)[0][0]
            d = dist_bearing(np.median(p["drone_lat_deg"][o][below]),
                             np.median(p["drone_lon_deg"][o][below]),
                             f["notebook_launch"]["lat_deg"], f["notebook_launch"]["lon_deg"])[0]
            print("   primary pulses logged before the drone first passed 5 m: %d; their median "
                  "position is %.1f m from the notebook's launch point" % (below.sum(), d[0]))
            continue
        t = p["utc_unix_s"]
        alt = np.interp(t, px4["t_gp"], px4["alt"])
        dz = p["drone_amsl_m"] - alt
        att = {k: np.interp(t, px4["t_att"], px4[k]) for k in ("roll", "pitch", "yaw_unwrapped")}
        dr = p["roll_deg"] - att["roll"]
        dp = p["pitch_deg"] - att["pitch"]
        dy = foundtag.wrap180(p["yaw_deg"] - att["yaw_unwrapped"])
        print("%s: drone_amsl_m - PX4 altitude median %.2f m (5-95%% %.2f to %.2f); logged - PX4 "
              "attitude median roll %.2f, pitch %.2f, yaw %.2f deg; 90%% within %.1f, %.1f, "
              "%.1f deg" % (fid, np.median(dz), *np.percentile(dz, [5, 95]), np.median(dr),
                            np.median(dp), np.median(dy), *[np.percentile(np.abs(x), 90)
                                                            for x in (dr, dp, dy)]))
        print("   take-off point %.7f, %.7f, %.2f m above mean sea level (GPS); notebook launch "
              "%.0f m away" % (px4["home_lat"], px4["home_lon"], px4["home_amsl_m"],
                               dist_bearing(px4["home_lat"], px4["home_lon"],
                                            f["notebook_launch"]["lat_deg"],
                                            f["notebook_launch"]["lon_deg"])[0][0]))
        if ground_at is not None:
            g = ground_at(px4["home_lat"], px4["home_lon"])
            if g is not None:
                print("   %s: %.2f m; GPS take-off height minus that: %.2f m"
                      % (g[1], g[0], px4["home_amsl_m"] - g[0]))
        print("   GPS receiver's 'alt' equals 'alt_ellipsoid' on every sample: %s"
              % px4["gps_alt_equals_ellipsoid"])
        after = (px4["t_gp"] > px4["landing_utc"] + 2.0) & (px4["t_gp"] < px4["landing_utc"]
                                                             + 10.0)
        if after.any():
            land_d = dist_bearing(px4["home_lat"], px4["home_lon"],
                                  np.median(px4["lat"][after]), np.median(px4["lon"][after]))
            print("   after landing, %.0f m from the take-off point: PX4 height above take-off "
                  "%.2f m (the height estimate's drift over the flight, if it landed on level "
                  "ground)" % (land_d[0][0], np.median(px4["alt"][after]) - px4["home_amsl_m"]))


def check_detector_formula(cfg, pulses):
    section("3. The detector's own formula: noise_psd = stft_score * dt^2 / T / (1 + 10^(snr/10))")
    dt_s = 1.0 / 3750.0
    t_win = pulses["stft_score"] * dt_s ** 2 / pulses["noise_psd_iq2_per_hz"] / \
        (1.0 + 10.0 ** (pulses["snr_db"] / 10.0))
    n = t_win / dt_s
    ok = pulses["stft_score"] >= 1e-4  # scores logged to 6 decimals: small ones are coarse
    print("window implied by the logged columns, pulses with stft_score >= 1e-4 (%d of %d): "
          "median %.2f samples, 5-95%% %.2f to %.2f" % (ok.sum(), len(n), np.median(n[ok]),
                                                        *np.percentile(n[ok], [5, 95])))
    for tp in sorted({float(c) for c in pulses_tp(cfg)}):
        nw = int(np.floor(tp * 3750 + 0.5))  # MATLAB's round(), half away from zero
        print("   detector pulse width %.3f s -> %d-sample window, bin %.1f Hz, one bin = %.1f dB "
              "above a density" % (tp, nw, 3750.0 / nw, 10 * np.log10(3750.0 / nw)))


def pulses_tp(cfg):
    out = set()
    for f in cfg.FLIGHTS:
        for tid in tuple(f["primary_ids"]) + tuple(f["secondary_ids"]):
            c = foundtag.read_detector_config(os.path.join(
                cfg.DATA_ROOT, f["pi_log_dir"], "detector_%d.config" % tid))
            out.add(c["tp"])
    return out


def check_intervals(cfg, pulses, secondary):
    section("4. Pulse intervals: which detector heard the tag's real interval")
    both = {k: np.concatenate([pulses[k], secondary[k]]) for k in pulses}
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        for tid in tuple(f["primary_ids"]) + tuple(f["secondary_ids"]):
            m = (both["flight_id"] == fid) & (both["tag_id"] == tid)
            t = np.sort(both["utc_unix_s"][m])
            nominal = cfg.DETECTOR_INTERPULSE_S[tid]
            d = np.diff(t)
            near = np.mean(np.abs(d - nominal) < 0.1) if len(d) else float("nan")
            print("%s detector %d (set for %.3f s): %d confirmed, median SNR %.1f dB, %.0f%% of "
                  "spacings within 0.1 s of the setting, median spacing %s, train period %s"
                  % (fid, tid, nominal, m.sum(), np.median(both["snr_db"][m]) if m.any() else
                     float("nan"), 100 * near, "%.4f s" % np.median(d) if len(d) else "-",
                     "%.4f s" % train_period_s(t, np.median(d)) if len(d) > 3 else "-"))
    # The secondary detector's pulses: real pulses heard twice, or noise.
    for f in cfg.FLIGHTS:
        s = subset(secondary, secondary["flight_id"] == f["flight_id"])
        same = s["same_pulse_as_primary"] == "true"
        print("%s secondary: %d pulses, %d the primary's heard again (median SNR %s), %d not "
              "(median SNR %s)" % (f["flight_id"], len(same), same.sum(),
                                   "%.1f" % np.median(s["snr_db"][same]) if same.any() else "-",
                                   (~same).sum(), "%.1f" % np.median(s["snr_db"][~same])
                                   if (~same).any() else "-"))


def check_receiver(cfg, pulses, unconfirmed, px4s):
    section("5. Receiver, detector settings and noise, per flight")
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        pi_dir = os.path.join(cfg.DATA_ROOT, f["pi_log_dir"])
        command, serial = foundtag.read_receiver(pi_dir)
        with open(os.path.join(pi_dir, "airspy_channelize.log"), errors="replace") as fh:
            resets = sum(1 for line in fh if "Resetting buffers" in line)
        controller = [n for n in ("MavlinkTagController.log", "MavLinkController.txt")
                      if os.path.exists(os.path.join(pi_dir, n))]
        print("%s: %s; serial %s; controller log %s; channelizer buffer resets %d"
              % (fid, command, serial, controller, resets))
        for tid in tuple(f["primary_ids"]) + tuple(f["secondary_ids"]):
            c = foundtag.read_detector_config(os.path.join(pi_dir, "detector_%d.config" % tid))
            keep = ("channelCenterFreqMHz", "tagFreqMHz", "Fs", "tp", "tip", "tipu", "tipj", "K",
                    "opMode", "excldFreqs", "falseAlarmProb", "ros2enable", "startInRunState")
            print("   detector %d: %s" % (tid, ", ".join("%s %s" % (k, c.get(k)) for k in keep)))
        p = subset(pulses, pulses["flight_id"] == fid)
        px4 = px4s.get(fid)
        air = airborne(p["utc_unix_s"], p["drone_above_takeoff_m"], px4)
        ground = ~air & (np.abs(p["drone_above_takeoff_m"]) < 1.0)
        print("   primary detector's noise, dBm/Hz: median %.1f in the air (%d pulses), %s on the "
              "ground (%d)" % (np.median(p["noise_dbm_per_hz"][air]), air.sum(),
                              "%.1f" % np.median(p["noise_dbm_per_hz"][ground])
                              if ground.any() else "-", ground.sum()))
    # Pulse-log format of each file.
    for f in cfg.FLIGHTS:
        with open(os.path.join(cfg.DATA_ROOT, f["pulse_log"]), errors="replace") as fh:
            head = fh.readline().strip()
            counts = defaultdict(int)
            for line in fh:
                counts[len(line.split(","))] += 1
        print("%s pulse log: header starts %r, %s fields per record (count: %s)"
              % (f["flight_id"], head[:40], sorted(counts), dict(counts)))


def check_flight_shape(cfg, pulses, tracks, px4s):
    section("6. Each flight against the found position")
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        found = cfg.FOUND[f["tag"]]
        tr = subset(tracks, (tracks["flight_id"] == fid) & (tracks["track_source"] != "none"))
        air = airborne(tr["utc_unix_s"], tr["drone_above_takeoff_m"], px4s.get(fid))
        d, az = dist_bearing(found["lat_deg"], found["lon_deg"], tr["drone_lat_deg"],
                             tr["drone_lon_deg"])
        ld, laz = dist_bearing(found["lat_deg"], found["lon_deg"],
                               f["notebook_launch"]["lat_deg"], f["notebook_launch"]["lon_deg"])
        i = int(np.argmin(np.where(air, d, np.inf)))
        print("%s (tag position %s during the flight):" % (fid, "known" if
                                                            f["tag_position_known"] else
                                                            "NOT known"))
        print("   launch (notebook) %.0f m %s of the found position; airborne %d s; track %.0f to "
              "%.0f m from it, closest %.0f m (at %.1f m above take-off)"
              % (ld[0], compass(laz[0]), air.sum(), d[air].min(), d[air].max(), d[i],
                 tr["drone_above_takeoff_m"][i]))
        print("   height above take-off in the air: median %.1f m, %.1f to %.1f m"
              % (np.median(tr["drone_above_takeoff_m"][air]),
                 np.min(tr["drone_above_takeoff_m"][air]),
                 np.max(tr["drone_above_takeoff_m"][air])))
        p = subset(pulses, pulses["flight_id"] == fid)
        dens = p["snr_db"] + p["noise_dbm_per_hz"]
        order = np.argsort(-dens)[:10]
        pd_, paz = dist_bearing(found["lat_deg"], found["lon_deg"], p["drone_lat_deg"],
                                p["drone_lon_deg"])
        print("   ten strongest pulses (signal density): %.0f to %.0f m from the found position, "
              "median %.0f m; their mean position %.0f m %s of it"
              % (pd_[order].min(), pd_[order].max(), np.median(pd_[order]),
                 *(lambda dd, aa: (dd[0], compass(aa[0])))(*dist_bearing(
                     found["lat_deg"], found["lon_deg"], np.mean(p["drone_lat_deg"][order]),
                     np.mean(p["drone_lon_deg"][order])))))
        print("   heard pulses: %.0f to %.0f m from the found position" % (pd_.min(), pd_.max()))


def check_heard_vs_distance(cfg, pulses, tracks, bands, px4s):
    section("7. Pulses heard against ground distance from the found position")
    print("Expected = seconds the drone spent in the band in the air (by PX4's land detector, "
          "or more than 5 m above take-off without a PX4 log), from tracks.csv, over the primary "
          "detector's train period. Heard = the primary detector's pulses in the air, binned by "
          "their own logged position.")
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        found = cfg.FOUND[f["tag"]]
        tr = subset(tracks, (tracks["flight_id"] == fid) & (tracks["track_source"] != "none"))
        air = airborne(tr["utc_unix_s"], tr["drone_above_takeoff_m"], px4s.get(fid))
        p = subset(pulses, pulses["flight_id"] == fid)
        p_air = airborne(p["utc_unix_s"], p["drone_above_takeoff_m"], px4s.get(fid))
        period = train_period_s(p["utc_unix_s"], np.median(np.diff(np.sort(p["utc_unix_s"]))))
        dt_ = dist_bearing(found["lat_deg"], found["lon_deg"], tr["drone_lat_deg"][air],
                           tr["drone_lon_deg"][air])[0]
        dp = dist_bearing(found["lat_deg"], found["lon_deg"], p["drone_lat_deg"][p_air],
                          p["drone_lon_deg"][p_air])[0]
        cells = []
        for lo, hi in zip(bands[:-1], bands[1:]):
            secs = np.sum((dt_ >= lo) & (dt_ < hi))
            heard = np.sum((dp >= lo) & (dp < hi))
            if secs:
                cells.append("%d-%d m: %d/%.0f (%.0f%%)" % (lo, hi, heard, secs / period,
                                                            100 * heard * period / secs))
        print("%s (train period %.4f s; farthest heard %.0f m):" % (fid, period, dp.max()))
        print("   " + "; ".join(cells))


def check_saturation(cfg, pulses, window_samples, px4s):
    section("8. The strongest pulses: saturation")
    bin_db = 10 * np.log10(3750.0 / window_samples)
    print("Pulse power at the receiver input is roughly signal density + %.1f dB (one %d-sample "
          "bin), approximate as in validation/cumbria/README.md." % (bin_db, window_samples))
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        found = cfg.FOUND[f["tag"]]
        p = subset(pulses, pulses["flight_id"] == fid)
        dens = p["snr_db"] + p["noise_dbm_per_hz"]
        air = airborne(p["utc_unix_s"], p["drone_above_takeoff_m"], px4s.get(fid))
        top = np.argsort(-dens)[:5]
        d = dist_bearing(found["lat_deg"], found["lon_deg"], p["drone_lat_deg"][top],
                         p["drone_lon_deg"][top])[0]
        print("%s: strongest SNR %.1f dB; strongest signal density %.1f dBm/Hz (about %.0f dBm "
              "at the input); five strongest %.0f to %.0f m from the found position, at %s m "
              "above take-off; their noise %.1f to %.1f dBm/Hz against the flight's airborne "
              "median %.1f; pulses above -90 dBm at the input: %d"
              % (fid, p["snr_db"].max(), dens.max(), dens.max() + bin_db, d.min(), d.max(),
                 ", ".join("%.0f" % v for v in p["drone_above_takeoff_m"][top]),
                 p["noise_dbm_per_hz"][top].min(), p["noise_dbm_per_hz"][top].max(),
                 np.median(p["noise_dbm_per_hz"][air]), np.sum(dens + bin_db > -90)))
        print("   ten strongest signal densities, dBm/Hz: %s"
              % ", ".join("%.1f" % v for v in np.sort(dens)[::-1][:10]))


def check_movement(cfg, pulses, tracks, px4s):
    section("9. Could the tag have moved? Flight times and where each flight's signal peaked")
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        tr = subset(tracks, (tracks["flight_id"] == fid) & (tracks["track_source"] != "none"))
        found = cfg.FOUND[f["tag"]]
        p = subset(pulses, pulses["flight_id"] == fid)
        dens = p["snr_db"] + p["noise_dbm_per_hz"]
        top = np.argsort(-dens)[:10]
        d, az = dist_bearing(found["lat_deg"], found["lon_deg"],
                             np.mean(p["drone_lat_deg"][top]), np.mean(p["drone_lon_deg"][top]))
        px4 = px4s.get(fid)
        if px4 is not None:
            span = "take-off %s, landing %s UTC" % (utc_hms(px4["takeoff_utc"])[11:],
                                                    utc_hms(px4["landing_utc"])[11:])
        else:
            air = np.abs(tr["drone_above_takeoff_m"]) > 1.0
            span = "above 1 m from %s to %s UTC (about +-1 s)" % (
                utc_hms(tr["utc_unix_s"][air][0])[11:], utc_hms(tr["utc_unix_s"][air][-1])[11:])
        print("%s: %s; ten strongest pulses centered %.0f m %s of the found position"
              % (fid, span, d[0], compass(az[0])))


# ----------------------------------------------------------------------------------------------
# Elevation coverage

def bounding_boxes(cfg, tracks):
    section("10. Bounding boxes: found position, launch points and track")
    boxes = {}
    for f in cfg.FLIGHTS:
        fid = f["flight_id"]
        tr = subset(tracks, (tracks["flight_id"] == fid) & (tracks["track_source"] != "none"))
        found = cfg.FOUND[f["tag"]]
        lats = np.concatenate([tr["drone_lat_deg"], [found["lat_deg"],
                                                    f["notebook_launch"]["lat_deg"]]])
        lons = np.concatenate([tr["drone_lon_deg"], [found["lon_deg"],
                                                    f["notebook_launch"]["lon_deg"]]])
        boxes[fid] = (lats.min(), lats.max(), lons.min(), lons.max())
        ew = dist_bearing(lats.min(), lons.min(), lats.min(), lons.max())[0][0]
        ns = dist_bearing(lats.min(), lons.min(), lats.max(), lons.min())[0][0]
        print("%s: lat %.6f to %.6f, lon %.6f to %.6f (%.0f m east-west, %.0f m north-south)"
              % (fid, *boxes[fid], ew, ns))
    allb = np.array(list(boxes.values()))
    print("all flights: lat %.6f to %.6f, lon %.6f to %.6f" % (allb[:, 0].min(), allb[:, 1].max(),
                                                              allb[:, 2].min(), allb[:, 3].max()))
    return boxes


def line_points(cfg, tracks, px4s, step_m=10.0):
    """Points every step_m along each straight line from the found position to each airborne
    track position, as (lat, lon) arrays: what a terrain profile from tag to drone reads."""
    lats, lons = [], []
    for f in cfg.FLIGHTS:
        tr = subset(tracks, (tracks["flight_id"] == f["flight_id"])
                    & (tracks["track_source"] != "none"))
        air = airborne(tr["utc_unix_s"], tr["drone_above_takeoff_m"], px4s.get(f["flight_id"]))
        found = cfg.FOUND[f["tag"]]
        for la, lo in zip(tr["drone_lat_deg"][air], tr["drone_lon_deg"][air]):
            d = dist_bearing(found["lat_deg"], found["lon_deg"], la, lo)[0][0]
            n = max(2, int(d / step_m) + 1)
            pts = GEOD.npts(found["lon_deg"], found["lat_deg"], lo, la, n)
            lons += [found["lon_deg"]] + [q[0] for q in pts] + [lo]
            lats += [found["lat_deg"]] + [q[1] for q in pts] + [la]
    return np.array(lats), np.array(lons)


def raster_value(path, lat, lon, crs_epsg=None):
    """The raster's value at one point (nearest cell), or None if rasterio or the file is
    missing or the point is outside."""
    try:
        import rasterio
        from pyproj import Transformer
    except ImportError:
        return None
    if not os.path.exists(path):
        return None
    with rasterio.open(path) as r:
        x, y = lon, lat
        if r.crs is not None and r.crs.to_epsg() != 4326:
            x, y = Transformer.from_crs(4326, r.crs.to_epsg(), always_xy=True).transform(lon, lat)
        row, col = r.index(x, y)
        if not (0 <= row < r.height and 0 <= col < r.width):
            return None
        return float(r.read(1, window=((row, row + 1), (col, col + 1)))[0, 0])


def raster_values(paths, lat, lon):
    """Values at many points (nearest cell) from a set of tiles in one CRS; NaN outside them.
    None if rasterio is missing."""
    try:
        import rasterio
        from pyproj import Transformer
    except ImportError:
        return None
    lat = np.atleast_1d(lat)
    lon = np.atleast_1d(lon)
    out = np.full(lat.shape, np.nan)
    for path in paths:
        with rasterio.open(path) as r:
            x, y = lon, lat
            if r.crs is not None and r.crs.to_epsg() != 4326:
                x, y = Transformer.from_crs(4326, r.crs.to_epsg(), always_xy=True).transform(
                    lon, lat)
            b = r.bounds
            inside = (x >= b.left) & (x < b.right) & (y > b.bottom) & (y <= b.top)
            if inside.any():
                vals = np.array([v[0] for v in r.sample(zip(np.asarray(x)[inside],
                                                            np.asarray(y)[inside]))], float)
                if r.nodata is not None:
                    vals[vals == r.nodata] = np.nan
                out[inside] = vals
    return out


def read_site_bounds(path):
    """bounds: {south_deg, north_deg, west_deg, east_deg} from a site.yaml, without editing it."""
    with open(path) as fh:
        text = fh.read()
    m = re.search(r"bounds:\s*\{([^}]*)\}", text)
    vals = dict((k.strip(), float(v)) for k, v in (kv.split(":") for kv in m.group(1).split(",")))
    return vals
