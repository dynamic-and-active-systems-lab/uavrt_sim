#!/usr/bin/env python3
"""Cross-checks on the Cumbria dataset. Prints the numbers README.md quotes.

Run after build_dataset.py:
  python checks.py > ../checks_output.txt

Sections:
  1. Clock alignment and positions: the logged track against the PX4 log's track.
  2. Height: drone_amsl_m against the PX4 log's own altitude; take-off heights; the GPS datum.
  3. Attitude: the logged roll, pitch and yaw against the PX4 log's attitude.
  4. The detector's columns agree with its formula (and give the STFT window length).
  5. Secondary detectors: how many of their pulses are the primary detectors' pulses.
  6. Receiver saturation: strongest pulses, and a comparison across altitudes.
  7. Tags: frequencies, intervals, distances.
  8. Optional: lidar and geoid cross-check of the take-off height (needs rasterio, pyproj, the
     cached lidar raster and internet access for the geoid grids; skipped otherwise).
Sections 1 to 8 cover the three survey flights only, as when the dataset was first built.
Sections 9 to 14 cover the range line and the long-range flight (task w2-4):
  9. Clock, positions, heights and attitude of the two new flights.
 10. Pulse intervals per flight and detector: the tags' change of interval.
 11. Receiver, gain and detector settings on all five flights.
 12. What each flight did: legs, heights and distances to the tags.
 13. Pulses heard against distance, from the track and each tag's pulse interval.
 14. Elevation coverage: bounding boxes and the lidar tiles the tag-to-drone lines cross.
 15. Receiver saturation on the range line's closest points.
"""

import csv
import os
import sys

import numpy as np
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import build_dataset as bd  # noqa: E402

FS_HZ = 3750.0  # channel sample rate, 'Fs' in every detector_<id>.config
SURVEY_FLIGHTS = [f for f in config.FLIGHTS if f["kind"] == "survey"]
NEW_FLIGHTS = [f for f in config.FLIGHTS if f["kind"] != "survey"]


def read_csv(name):
    with open(os.path.join(config.OUT_DIR, name)) as fh:
        rows = list(csv.DictReader(fh))
    cols = {}
    for k in rows[0]:
        vals = [r[k] for r in rows]
        try:
            cols[k] = np.array([float(v) if v != "" else np.nan for v in vals])
        except ValueError:
            cols[k] = np.array(vals)
    return cols


def subset(cols, mask):
    return {k: v[mask] for k, v in cols.items()}


def pct(a):
    return "median %.2f, 5th %.2f, 95th %.2f, max abs %.2f" % (
        np.median(a), np.percentile(a, 5), np.percentile(a, 95), np.max(np.abs(a)))


def main():
    p_all = read_csv("pulses.csv")
    sec_all = read_csv("secondary_detector_pulses.csv")
    unc_all = read_csv("unconfirmed_pulses.csv")
    with open(os.path.join(config.OUT_DIR, "tags.yaml")) as fh:
        tags = {t["name"]: t for t in yaml.safe_load(fh)["tags"]}
    survey_ids = [f["flight_id"] for f in SURVEY_FLIGHTS]
    p = subset(p_all, np.isin(p_all["flight_id"], survey_ids))
    sec = subset(sec_all, np.isin(sec_all["flight_id"], survey_ids))
    unc = subset(unc_all, np.isin(unc_all["flight_id"], survey_ids))
    px4 = {f["flight_id"]: bd.load_px4(os.path.join(config.DATA_ROOT, f["px4_log"]))
           for f in SURVEY_FLIGHTS}

    print("== 1. Clock alignment and positions (pulses.csv against the PX4 log)")
    for fid, x in px4.items():
        m = p["flight_id"] == fid
        t = p["utc_unix_s"][m]
        lat = np.interp(t, x["t_gp"], x["lat"])
        lon = np.interp(t, x["t_gp"], x["lon"])
        d = bd.horizontal_distance_m(p["drone_lat_deg"][m], p["drone_lon_deg"][m], lat, lon)
        air = p["drone_above_takeoff_m"][m] > 5
        print("%s: %d pulses; horizontal distance to the PX4 track, airborne: %s m"
              % (fid, m.sum(), pct(d[air])))
        # Is one offset enough? Fit the first and second halves of the flight separately.
        half = []
        tt = p["pi_clock_s"][m]
        for sel in (tt <= np.median(tt), tt > np.median(tt)):
            s = sel & air
            o, _ = bd.fit_clock_offset(tt[s], p["drone_lat_deg"][m][s],
                                       p["drone_lon_deg"][m][s],
                                       p["drone_above_takeoff_m"][m][s], x)
            half.append(o)
        print("   offset fitted to each half of the flight: %.2f s and %.2f s; PX4 boot-to-UTC "
              "spread %.3f s" % (half[0], half[1], x["boot_to_utc_spread_s"]))
        print("   first pulse %.1f s before take-off" % (x["takeoff_utc"] - t.min()))

    print("\n== 2. Height")
    for fid, x in px4.items():
        m = p["flight_id"] == fid
        t = p["utc_unix_s"][m]
        alt = np.interp(t, x["t_gp"], x["alt"])
        d = p["drone_amsl_m"][m] - alt
        print("%s: take-off %.2f m; drone_amsl_m minus PX4 global altitude: %s m"
              % (fid, x["home_amsl_m"], pct(d)))
        print("   GPS altitude field equals its ellipsoid-height field on every sample: %s"
              % x["gps_alt_equals_ellipsoid"])
    homes = np.array([x["home_amsl_m"] for x in px4.values()])
    hl = [(x["home_lat"], x["home_lon"]) for x in px4.values()]
    spread_h = max(bd.horizontal_distance_m(a[0], a[1], b[0], b[1]) for a in hl for b in hl)
    print("Take-off heights %s m: spread %.2f m, for take-off points %.2f m apart at most"
          % (np.round(homes, 2).tolist(), np.ptp(homes), spread_h))

    print("\n== 3. Attitude (logged against the PX4 log's attitude quaternion)")
    for fid, x in px4.items():
        m = p["flight_id"] == fid
        t = p["utc_unix_s"][m]
        for name, key in (("roll", "roll"), ("pitch", "pitch")):
            d = p[name + "_deg"][m] - np.interp(t, x["t_att"], x[key])
            print("%s %s: logged minus PX4 %s deg" % (fid, name, pct(d)))
        yaw = np.interp(t, x["t_att"], x["yaw_unwrapped"])
        d = (p["yaw_deg"][m] - yaw + 180.0) % 360.0 - 180.0
        print("%s yaw: logged minus PX4 %s deg; logged range %.1f to %.1f"
              % (fid, pct(d), p["yaw_deg"][m].min(), p["yaw_deg"][m].max()))

    print("\n== 4. Detector columns against its formula")
    # uavrt_detection.m (commit 57668745 and later): noise_psd = stft_score * dt^2/T /
    # (1 + 10^(snr/10)), with dt = 1/Fs and T = n_w/Fs, so noise_psd * (1 + 10^(snr/10)) /
    # stft_score = 1/(Fs * n_w) for every pulse.
    ok = np.isfinite(p["snr_db"])
    ratio = p["noise_psd_iq2_per_hz"][ok] * (1 + 10 ** (p["snr_db"][ok] / 10)) \
        / p["stft_score"][ok]
    n_w = 1.0 / (FS_HZ * ratio)
    print("STFT window implied by every pulse in pulses.csv: %s samples"
          % pct(n_w))
    print("   so the frequency bin is %.1f Hz wide (Fs / n_w)" % (FS_HZ / np.median(n_w)))
    print("Infinite SNR: pulses.csv %d, secondary %d, unconfirmed %d of %d"
          % (np.sum(~np.isfinite(p["snr_db"])), np.sum(~np.isfinite(sec["snr_db"])),
             np.sum(~np.isfinite(unc["snr_db"])), len(unc["snr_db"])))

    print("\n== 5. Secondary detectors (ids 41 and 43, set for a 1.000 s interval)")
    for tid in config.SECONDARY_IDS:
        m = sec["tag_id"] == tid
        same = sec["same_pulse_as_primary"][m] == "true"
        print("id %d: %d confirmed pulses; %d are a primary-detector pulse (median SNR %.1f dB),"
              " %d are not (median SNR %.1f dB)"
              % (tid, m.sum(), same.sum(), np.median(sec["snr_db"][m][same]), (~same).sum(),
                 np.median(sec["snr_db"][m][~same])))
        prim = p["pi_clock_s"][(p["tag_id"] == tid - 1)]
        other = sec["pi_clock_s"][m][~same]
        gap = np.array([np.min(np.abs(prim - x)) for x in other])
        print("   the %d that are not: median %.2f s from the nearest primary pulse"
              % (len(other), np.median(gap)))
    print("Confirmed rows in the drone's detector logs that the ground station did not log:")
    for f in SURVEY_FLIGHTS:
        fid = f["flight_id"]
        for tid in sorted(config.TAG_NAME_BY_ID):
            rows = bd.read_detector_log(os.path.join(config.DATA_ROOT, f["pi_log_dir"],
                                                     "detector_%d.log" % tid), tid)
            conf = rows[rows[:, 11] == 1, 2]
            src = sec if tid in config.SECONDARY_IDS else p
            logged = src["pi_clock_s"][(src["tag_id"] == tid) & (src["flight_id"] == fid)]
            gap = np.array([np.min(np.abs(logged - x)) for x in conf])
            miss = gap >= 0.002
            near = np.sum(gap[miss] < 0.005)
            print("   %s id %d: %d confirmed, %d not logged; of those %d lie 2-5 ms from a "
                  "logged pulse (the same pulse found twice), %d do not"
                  % (fid, tid, len(conf), miss.sum(), near, miss.sum() - near))
    for tid in sorted(config.TAG_NAME_BY_ID):
        m = unc["tag_id"] == tid
        print("unconfirmed id %d: %d rows, %d repeats, %d at a confirmed pulse's time, "
              "%d without PX4 position" % (
                  tid, m.sum(), np.sum(unc["repeat_of_earlier_row"][m] == "true"),
                  np.sum(unc["same_pulse_as_confirmed"][m] == "true"),
                  np.sum(unc["position_source"][m] == "none")))

    print("\n== 6. Receiver saturation")
    noise = p["noise_dbm_per_hz"]
    signal = p["snr_db"] + noise  # signal density, dBm/Hz: SNR is signal over noise density
    bin_db = 10 * np.log10(FS_HZ / np.median(n_w))
    print("Signal density = snr_db + noise_dbm_per_hz. Pulse power at the receiver input is "
          "roughly that plus %.1f dB (one %.1f Hz bin); approximate, see README." % (
              bin_db, FS_HZ / np.median(n_w)))
    geo = {}
    for name, tg in tags.items():
        tid = tg["detector_ids"]["primary"]
        for f in SURVEY_FLIGHTS:
            fid = f["flight_id"]
            m = (p["tag_id"] == tid) & (p["flight_id"] == fid)
            survey = p["drone_above_takeoff_m"] > f["survey_altitude_ft"] * 0.3048 - 5
            m &= survey
            dh = bd.horizontal_distance_m(p["drone_lat_deg"], p["drone_lon_deg"],
                                          tg["position"]["lat_deg"], tg["position"]["lon_deg"])
            # Tag taken at the take-off height: the lidar puts both tags within 1.5 m of it.
            h = p["drone_above_takeoff_m"]
            geo[(name, f["survey_altitude_ft"])] = (m, dh, h)
            top = np.argsort(-signal[m])[:5]
            print("tag %s, %d ft: %d pulses at survey height; noise median %.1f dBm/Hz" % (
                name, f["survey_altitude_ft"], m.sum(), np.median(noise[m])))
            print("   5 strongest: SNR %s dB; signal %s dBm/Hz; noise %s dBm/Hz; horizontal "
                  "distance %s m; est. input power max %.1f dBm" % (
                      np.round(p["snr_db"][m][top], 1).tolist(),
                      np.round(signal[m][top], 1).tolist(), np.round(noise[m][top], 1).tolist(),
                      np.round(dh[m][top]).astype(int).tolist(), signal[m][top[0]] + bin_db))
    print("Same depression angle, three altitudes: median signal (dBm/Hz) and median range."
          " Free space predicts the 200-to-400 ft drop from the range ratio alone;"
          " compression at 200 ft would make the measured drop smaller.")
    for name in tags:
        for lo, hi in ((60, 90), (45, 60), (30, 45), (20, 30), (10, 20)):
            meds, ranges, ns = [], [], []
            for ft in (200, 300, 400):
                m, dh, h = geo[(name, ft)]
                dep = np.degrees(np.arctan2(h, dh))
                s = m & (dep >= lo) & (dep < hi)
                ns.append(int(s.sum()))
                meds.append(np.median(signal[s]) if s.any() else np.nan)
                ranges.append(np.median(np.hypot(h[s], dh[s])) if s.any() else np.nan)
            print("   tag %s, %2d-%2d deg: n %s, range %s m, signal %s; drop 200->400 ft "
                  "%.1f dB, free space %.1f dB" % (
                      name, lo, hi, ns, np.round(ranges).astype(int).tolist(),
                      np.round(meds, 1).tolist(), meds[0] - meds[2],
                      20 * np.log10(ranges[2] / ranges[0])))

    print("Tag B minus tag A, median signal at the same depression angle and height (dB):")
    for lo, hi in ((60, 90), (45, 60), (30, 45), (20, 30), (10, 20)):
        diffs = []
        for ft in (200, 300, 400):
            meds = []
            for name in ("A", "B"):
                m, dh, h = geo[(name, ft)]
                dep = np.degrees(np.arctan2(h, dh))
                s = m & (dep >= lo) & (dep < hi)
                meds.append(np.median(signal[s]) if s.sum() >= 3 else np.nan)
            diffs.append(meds[1] - meds[0])
        print("   %2d-%2d deg: 200/300/400 ft %s" % (lo, hi, np.round(diffs, 1).tolist()))

    print("\n== 7. Tags")
    for name, tg in tags.items():
        tid = tg["detector_ids"]["primary"]
        m = p["tag_id"] == tid
        intervals = []
        for f in SURVEY_FLIGHTS:
            s = m & (p["flight_id"] == f["flight_id"])
            d = np.diff(np.sort(p["pi_clock_s"][s]))
            intervals.append(d[d < 2.0])
        print("tag %s: logged frequency %d to %d Hz; median interval between consecutive "
              "pulses %.3f s" % (name, p["frequency_hz"][m].min(), p["frequency_hz"][m].max(),
                                 np.median(np.concatenate(intervals))))
        for fid, x in px4.items():
            print("   %.0f m from the %s take-off point" % (bd.horizontal_distance_m(
                tg["position"]["lat_deg"], tg["position"]["lon_deg"], x["home_lat"],
                x["home_lon"]), fid))
    for name, tg in tags.items():
        d = bd.horizontal_distance_m(p["drone_lat_deg"], p["drone_lon_deg"],
                                     tg["position"]["lat_deg"], tg["position"]["lon_deg"])
        south = (p["drone_lat_deg"].min() - tg["position"]["lat_deg"]) * np.pi / 180 * 6371008.8
        print("tag %s: nearest pulse position %.1f m away; the southernmost pulse is %.1f m %s "
              "of the tag" % (name, d.min(), abs(south), "north" if south > 0 else "south"))
    a, b = tags["A"]["position"], tags["B"]["position"]
    print("tags A and B are %.0f m apart; tag B's two recorded positions are %.1f m apart" % (
        bd.horizontal_distance_m(a["lat_deg"], a["lon_deg"], b["lat_deg"], b["lon_deg"]),
        bd.horizontal_distance_m(b["lat_deg"], b["lon_deg"], b["also_recorded"][0]["lat_deg"],
                                 b["also_recorded"][0]["lon_deg"])))
    print("notebook launch point is %.1f m from the PX4 take-off point (200 ft flight)" % (
        bd.horizontal_distance_m(config.NOTEBOOK_LAUNCH["lat_deg"],
                                 config.NOTEBOOK_LAUNCH["lon_deg"],
                                 px4[SURVEY_FLIGHTS[0]["flight_id"]]["home_lat"],
                                 px4[SURVEY_FLIGHTS[0]["flight_id"]]["home_lon"])))

    print("\n== 8. Lidar and geoid cross-check (optional)")
    lidar_check(px4, tags)

    import checks_range  # noqa: E402  sections 9 to 15, for the two flights added later
    checks_range.main(p_all, sec_all, unc_all, tags)


def lidar_check(px4, tags):
    """Environment Agency 1 m lidar DTM (heights on Ordnance Datum Newlyn, ODN) at the take-off
    point and the tags, against the GPS take-off heights. For checking only: no dataset value
    comes from an elevation model."""
    path = os.path.join(config.POSTFLIGHT_PY, "data", "dem", "EA_DTM_1m_cumbria_day5.tif")
    try:
        import pyproj
        import rasterio
    except ImportError:
        print("skipped: rasterio or pyproj not installed")
        return
    if not os.path.exists(path):
        print("skipped: %s not found" % path)
        return
    pyproj.network.set_network_enabled(True)
    lat0, lon0 = 54.32798, -2.97065
    h_ell = 100.0
    try:
        to_egm08 = pyproj.Transformer.from_crs("EPSG:4979", "EPSG:4326+3855", always_xy=True)
        to_odn = pyproj.Transformer.from_crs("EPSG:4979", "EPSG:27700+5701", always_xy=True)
        to_egm96 = pyproj.Transformer.from_crs("EPSG:4979", "EPSG:4326+5773", always_xy=True)
        n08 = h_ell - to_egm08.transform(lon0, lat0, h_ell)[2]
        nodn = h_ell - to_odn.transform(lon0, lat0, h_ell)[2]
        n96 = h_ell - to_egm96.transform(lon0, lat0, h_ell)[2]
    except Exception as exc:  # no grids, no network
        print("skipped: geoid grids unavailable (%s)" % exc)
        return
    if min(abs(n08), abs(nodn), abs(n96)) < 1.0:
        print("skipped: PROJ returned no geoid separation; the grids did not load")
        return
    print("geoid above the WGS84 ellipsoid at the site (PROJ grids): EGM2008 %.2f m, "
          "OSGM15 (ODN) %.2f m, EGM96 %.2f m" % (n08, nodn, n96))
    print("   so an EGM2008 height = ODN height - %.2f m, and = EGM96 height - %.2f m"
          % (n08 - nodn, n08 - n96))
    with rasterio.open(path) as r:
        def ground(lat, lon):
            row, col = r.index(lon, lat)
            z = r.read(1, window=((row - 2, row + 3), (col - 2, col + 3)))
            return float(z[2, 2]), float(z.min()), float(z.max())
        for fid, x in px4.items():
            g, lo, hi = ground(x["home_lat"], x["home_lon"])
            g08 = g - (n08 - nodn)
            print("%s take-off: lidar ground %.2f m ODN = %.2f m EGM2008 (5x5 m: %.2f to "
                  "%.2f ODN); GPS home %.2f m, %.2f m above the lidar ground"
                  % (fid, g, g08, lo, hi, x["home_amsl_m"], x["home_amsl_m"] - g08))
        for name, tg in tags.items():
            g, lo, hi = ground(tg["position"]["lat_deg"], tg["position"]["lon_deg"])
            print("tag %s: lidar ground %.2f m ODN (5x5 m: %.2f to %.2f)" % (name, g, lo, hi))
        first = next(iter(px4.values()))
        hl0 = (first["home_lat"], first["home_lon"])
        g08 = ground(*hl0)[0] - (n08 - nodn)
    homes = [x["home_amsl_m"] for x in px4.values()]
    print("   if the GPS heights were above the ellipsoid, not sea level, the take-off would be "
          "%.1f to %.1f m EGM2008, %.1f to %.1f m below the lidar ground"
          % (min(homes) - n08, max(homes) - n08, g08 - (max(homes) - n08),
             g08 - (min(homes) - n08)))


if __name__ == "__main__":
    main()
