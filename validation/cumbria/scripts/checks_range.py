#!/usr/bin/env python3
"""Sections 9 to 15 of checks.py: the range line and the long-range flight (task w2-4).

checks.py runs these after its own sections, which cover the three survey flights. Every number
the README and the w2-4 report quote about the two new flights is printed here.

Distances are ground distances: geodesics on the WGS84 ellipsoid (contract section 2), from
pyproj.Geod.inv, which implements Karney, "Algorithms for geodesics", J. Geodesy 87 (2013).
Heights above the tag are taken as the drone's height above the take-off point; the README says
how far that is from true.
"""

import os
import re

import numpy as np
import pyproj
import yaml
from pyulog import ULog

import config
import build_dataset as bd

FS_HZ = 3750.0  # channel sample rate, 'Fs' in every detector_<id>.config
GEOD = pyproj.Geod(ellps="WGS84")
NEW_FLIGHTS = [f for f in config.FLIGHTS if f["kind"] != "survey"]
AIRBORNE_M = 5.0  # above take-off; the same threshold checks.py and the clock fit use
BANDS_M = (0, 250, 500, 750, 1000, 1500, 2000, 2500, 3000)


def read_csv(name):
    import csv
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


def ground_m(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = np.broadcast_arrays(np.asarray(lat1, float), np.asarray(lon1, float),
                                                 np.asarray(lat2, float), np.asarray(lon2, float))
    _, _, d = GEOD.inv(lon1, lat1, lon2, lat2)
    return np.asarray(d)


def pct(a):
    return "median %.2f, 5th %.2f, 95th %.2f, max abs %.2f" % (
        np.median(a), np.percentile(a, 5), np.percentile(a, 95), np.max(np.abs(a)))


def os_tile(e, n):
    """Ordnance Survey 5 km tile name, such as SD39se, for British National Grid metres.

    The National Grid letters: 500 km squares lettered A-Z without I, each split into 25 100 km
    squares lettered the same way, row by row from the north-west (Ordnance Survey, "A Guide to
    Coordinate Systems in Great Britain", v3.6, 2020, section 8.2 and figure 10; the false origin
    sits at square SV). The digits are the 10 km square's easting and northing within the
    100 km square, and the suffix the 5 km quarter (ne, nw, se, sw) the Environment Agency names
    its lidar tiles by. Checked below against the site file's tile for the take-off point.
    """
    e = np.asarray(e, float)
    n = np.asarray(n, float)
    e100 = np.floor(e / 100000).astype(int)
    n100 = np.floor(n / 100000).astype(int)
    # Offset from the false origin: square SV is 500 km square S (index 18), 100 km square V.
    l1 = (19 - n100) - (19 - n100) % 5 + (e100 + 10) // 5
    l2 = (19 - n100) * 5 % 25 + e100 % 5
    l1 = np.where(l1 > 7, l1 + 1, l1)
    l2 = np.where(l2 > 7, l2 + 1, l2)
    e10 = (np.floor(e).astype(int) % 100000) // 10000
    n10 = (np.floor(n).astype(int) % 100000) // 10000
    quarter = np.char.add(np.where(np.floor(n) % 10000 >= 5000, "n", "s"),
                          np.where(np.floor(e) % 10000 >= 5000, "e", "w"))
    names = [chr(a + 65) + chr(b + 65) + "%d%d" % (x, y) + q
             for a, b, x, y, q in zip(np.ravel(l1), np.ravel(l2), np.ravel(e10), np.ravel(n10),
                                      np.ravel(quarter))]
    return names


def interval_s(t, nominal):
    """Median spacing of consecutive pulses within 0.1 s of the nominal interval."""
    d = np.diff(np.sort(t))
    d = d[np.abs(d - nominal) < 0.1]
    return float(np.median(d)) if len(d) else np.nan


def train_period_s(t, nominal):
    """A clean pulse train's period: its span over the number of intervals in it, counting each
    gap as the whole number of nominal intervals nearest to it. The detector's time stamps step
    by a few milliseconds, so single spacings scatter around the period (section 10)."""
    t = np.sort(t)
    return float((t[-1] - t[0]) / np.sum(np.round(np.diff(t) / nominal)))


def main(p, sec, unc, tags):
    with open(os.path.join(config.OUT_DIR, "flights.yaml")) as fh:
        fy = {f["flight_id"]: f for f in yaml.safe_load(fh)["flights"]}
    tr = read_csv("tracks.csv")
    tag_pos = {n: (t["position"]["lat_deg"], t["position"]["lon_deg"]) for n, t in tags.items()}
    confirmed = {k: np.concatenate([p[k], sec[k]]) for k in p}  # all four detectors

    # ------------------------------------------------------------------------------------------
    print("\n== 9. Clock, positions, heights and attitude of the two new flights")
    lags = []
    for f in config.FLIGHTS:
        if f["px4_log"] is None:
            continue
        g, pi = bd.session_start_s(f)
        lag = g - pi - fy[f["flight_id"]]["pi_clock_to_utc_offset_s"]
        lags.append(lag)
        print("%s: pulse-log name minus Pi-folder name minus fitted offset = %.2f s"
              % (f["flight_id"], lag))
    print("   median %.2f s, range %.2f to %.2f s: the range line's UTC is good to about %.1f s "
          "(the folder name has 1 s resolution on top)"
          % (np.median(lags), min(lags), max(lags), max(np.abs(np.array(lags)
                                                              - np.median(lags)))))
    for f in NEW_FLIGHTS:
        fid = f["flight_id"]
        m = p["flight_id"] == fid
        air = m & (p["drone_above_takeoff_m"] > AIRBORNE_M)
        if f["px4_log"] is not None:
            x = bd.load_px4(os.path.join(config.DATA_ROOT, f["px4_log"]))
            t = p["utc_unix_s"][air]
            lat = np.interp(t, x["t_gp"], x["lat"])
            lon = np.interp(t, x["t_gp"], x["lon"])
            print("%s: %d pulses (%d airborne); horizontal distance to the PX4 track: %s m"
                  % (fid, m.sum(), air.sum(),
                     pct(ground_m(p["drone_lat_deg"][air], p["drone_lon_deg"][air], lat, lon))))
            tt = p["pi_clock_s"][air]
            half = []
            for sel in (tt <= np.median(tt), tt > np.median(tt)):
                o, _ = bd.fit_clock_offset(tt[sel], p["drone_lat_deg"][air][sel],
                                           p["drone_lon_deg"][air][sel],
                                           p["drone_above_takeoff_m"][air][sel], x)
                half.append(o)
            print("   offset fitted to each half: %.2f and %.2f s" % tuple(half))
            d = p["drone_amsl_m"][m] - np.interp(p["utc_unix_s"][m], x["t_gp"], x["alt"])
            print("   drone_amsl_m minus PX4 global altitude: %s m; take-off %.2f m"
                  % (pct(d), x["home_amsl_m"]))
            for name, key in (("roll", "roll"), ("pitch", "pitch")):
                d = p[name + "_deg"][m] - np.interp(p["utc_unix_s"][m], x["t_att"], x[key])
                print("   %s: logged minus PX4 %s deg" % (name, pct(d)))
            yaw = np.interp(p["utc_unix_s"][m], x["t_att"], x["yaw_unwrapped"])
            d = (p["yaw_deg"][m] - yaw + 180.0) % 360.0 - 180.0
            print("   yaw: logged minus PX4 %s deg" % pct(d))
            print("   first pulse %.1f s after take-off, at %.1f m above it; last pulse %.1f s "
                  "before landing" % (p["utc_unix_s"][m].min() - x["takeoff_utc"],
                                      p["drone_above_takeoff_m"][m][np.argmin(
                                          p["utc_unix_s"][m])],
                                      x["landing_utc"] - p["utc_unix_s"][m].max()))
        else:
            h = bd.load_px4_home(os.path.join(config.DATA_ROOT, f["px4_home_log"]))
            tp = fy[fid]["takeoff_point"]
            print("%s: no PX4 log. %s: take-off %s UTC, log ends %s UTC (%.0f s later); "
                  "home %.7f, %.7f, %.2f m, %.1f m from this flight's logged take-off point"
                  % (fid, os.path.basename(f["px4_home_log"]), bd.utc_iso(h["takeoff_utc"]),
                     bd.utc_iso(h["end_utc"]), h["end_utc"] - h["takeoff_utc"], h["home_lat"],
                     h["home_lon"], h["home_amsl_m"],
                     ground_m(h["home_lat"], h["home_lon"], tp["lat_deg"], tp["lon_deg"])))
            x = ULog(os.path.join(config.DATA_ROOT, f["px4_home_log"]),
                     ["vehicle_global_position"])
            alt = x.data_list[0].data["alt"]
            print("   %s: highest %.1f m above its home; messages: %s"
                  % (os.path.basename(f["px4_home_log"]), alt.max() - h["home_amsl_m"],
                     "; ".join(sorted({m_.message.strip() for m_ in x.logged_messages
                                       if "ailsafe" in m_.message or "battery" in m_.message}))))
            c = confirmed["flight_id"] == fid
            ts, k = np.unique(confirmed["pi_clock_s"][c], return_index=True)
            rel = confirmed["drone_above_takeoff_m"][c][k]
            both = (rel[1:] > AIRBORNE_M) & (rel[:-1] > AIRBORNE_M)
            print("   logged track: %d time stamps over %.0f s; gaps between consecutive ones "
                  "while airborne: %s s" % (len(ts), ts[-1] - ts[0], pct(np.diff(ts)[both])))
            print("   the pulse log's first record is %.1f s after the Pi folder's name"
                  % (ts[0] - bd.session_start_s(f)[1]))
        nb = f["notebook_launch"]
        tp = fy[fid]["takeoff_point"]
        print("   notebook launch point %.1f m from the take-off point"
              % ground_m(nb["lat_deg"], nb["lon_deg"], tp["lat_deg"], tp["lon_deg"]))
        for n, (la, lo) in tag_pos.items():
            print("   take-off point to tag %s: %.0f m" % (n, ground_m(tp["lat_deg"],
                                                                    tp["lon_deg"], la, lo)))
    surv = fy["cumbria-2025-11-21-200ft"]["takeoff_point"]
    for f in NEW_FLIGHTS:
        tp = fy[f["flight_id"]]["takeoff_point"]
        print("%s take-off point is %.0f m from the survey flights' (200 ft)"
              % (f["flight_id"], ground_m(tp["lat_deg"], tp["lon_deg"], surv["lat_deg"],
                                          surv["lon_deg"])))

    # ------------------------------------------------------------------------------------------
    print("\n== 10. Pulse intervals per flight and detector (all confirmed pulses)")
    print("Share of consecutive pulses spaced within 30 ms of 1.505 s and of 1.007 s, and the "
          "median spacing near each.")
    for f in config.FLIGHTS:
        fid = f["flight_id"]
        for tid in sorted(config.TAG_NAME_BY_ID):
            m = (confirmed["flight_id"] == fid) & (confirmed["tag_id"] == tid)
            t = np.sort(confirmed["pi_clock_s"][m])
            d = np.diff(t)
            print("   %s id %d (%s, set for %.3f s): %d pulses, median SNR %.1f dB; spaced "
                  "1.505: %.2f (median %.4f), 1.007: %.2f (median %.4f)"
                  % (fid, tid, config.TAG_NAME_BY_ID[tid], config.DETECTOR_INTERPULSE_S[tid],
                     m.sum(), np.median(confirmed["snr_db"][m]),
                     np.mean(np.abs(d - 1.505) < 0.03), interval_s(t, 1.505),
                     np.mean(np.abs(d - 1.007) < 0.03), interval_s(t, 1.007)))
    lr = "cumbria-2025-11-21-long-range"
    m = sec["flight_id"] == lr
    for tid in (40, 42):
        s = m & (sec["tag_id"] == tid)
        same = sec["same_pulse_as_primary"][s] == "true"
        print("%s id %d (now secondary): %d pulses, %d within 0.1 s of a pulse of the 1.000 s "
              "detector on the same tag; median SNR of the rest %.1f dB"
              % (lr, tid, s.sum(), same.sum(), np.median(sec["snr_db"][s][~same])))
    m = (p["flight_id"] == lr) & (p["tag_id"] == 43)
    t = np.sort(p["pi_clock_s"][m])
    d = np.diff(t)
    print("%s id 43: spacing %.3f to %.3f s between %d of %d consecutive pulses; %d gaps "
          "longer than 1.5 s; first at %.1f m above take-off, last at %.1f m"
          % (lr, d[d < 1.5].min(), d[d < 1.5].max(), np.sum(d < 1.5), len(d), np.sum(d >= 1.5),
             p["drone_above_takeoff_m"][m][np.argmin(p["pi_clock_s"][m])],
             p["drone_above_takeoff_m"][m][np.argmax(p["pi_clock_s"][m])]))
    print("   over the whole flight, (last - first) / (pulses - 1 + missed) = %.4f s"
          % ((t[-1] - t[0]) / np.sum(np.round(d / 1.007))))
    last400 = p["utc_unix_s"][(p["flight_id"] == "cumbria-2025-11-21-400ft")].max()
    print("The last 1.505 s pulse of the 400 ft survey is at %s, the long-range flight's first "
          "1.007 s pulse at %s" % (bd.utc_iso(last400),
                                   bd.utc_iso(p["utc_unix_s"][m].min())))

    # ------------------------------------------------------------------------------------------
    print("\n== 11. Receiver, gain and detector settings, all five flights")
    ref_cfg = None
    for f in config.FLIGHTS:
        d = os.path.join(config.DATA_ROOT, f["pi_log_dir"])
        with open(os.path.join(d, "MavlinkTagController.log"), errors="replace") as fh:
            cmds = sorted(set(re.findall(r"/usr/bin/airspy_rx [^']*", fh.read())))
        with open(os.path.join(d, "airspy_rx.log"), errors="replace") as fh:
            serials = sorted(set(re.findall(r"Serial Number: (\S+)", fh.read())))
        cfg = []
        for tid in sorted(config.TAG_NAME_BY_ID):
            with open(os.path.join(d, "detector_%d.config" % tid)) as fh:
                cfg.append(fh.read().replace(os.path.basename(f["pi_log_dir"]), "<dir>"))
        ref_cfg = ref_cfg or cfg
        with open(os.path.join(d, "airspy_channelize.log"), errors="replace") as fh:
            resets = len(re.findall("Resetting buffers", fh.read()))
        print("%s: airspy_rx %s; serial %s; detector configs %s the 200 ft flight's apart "
              "from paths; channelizer buffer resets %d"
              % (f["flight_id"], cmds, serials, "match" if cfg == ref_cfg else "DIFFER FROM",
                 resets))
        for tid in f["primary_ids"]:
            m = ((p["flight_id"] == f["flight_id"]) & (p["tag_id"] == tid)
                 & (p["drone_above_takeoff_m"] > AIRBORNE_M))
            print("   id %d airborne: noise median %.1f dBm/Hz (5th %.1f, 95th %.1f), %d pulses"
                  % (tid, np.median(p["noise_dbm_per_hz"][m]),
                     np.percentile(p["noise_dbm_per_hz"][m], 5),
                     np.percentile(p["noise_dbm_per_hz"][m], 95), m.sum()))

    # ------------------------------------------------------------------------------------------
    print("\n== 12. What each flight did (tracks.csv, airborne = more than 5 m above take-off)")
    for f in config.FLIGHTS:
        fid = f["flight_id"]
        m = (tr["flight_id"] == fid) & (tr["drone_above_takeoff_m"] > AIRBORNE_M)
        la, lo, h = tr["drone_lat_deg"][m], tr["drone_lon_deg"][m], tr["drone_above_takeoff_m"][m]
        tp = fy[fid]["takeoff_point"]
        dist = {n: ground_m(la, lo, *tag_pos[n]) for n in tag_pos}
        print("%s: %d s airborne, height %.1f to %.1f m (median %.1f); up to %.0f m from "
              "take-off; tag A %.0f to %.0f m, tag B %.0f to %.0f m away"
              % (fid, m.sum(), h.min(), h.max(), np.median(h),
                 ground_m(la, lo, tp["lat_deg"], tp["lon_deg"]).max(), dist["A"].min(),
                 dist["A"].max(), dist["B"].min(), dist["B"].max()))
        if f["kind"] == "survey":
            continue
        # Straight legs: runs of at least 30 s at more than 3 m/s whose course stays within 15
        # degrees of the run's first course and whose height stays within 5 m.
        t = tr["utc_unix_s"][m]
        az, _, step = GEOD.inv(lo[:-1], la[:-1], lo[1:], la[1:])
        fast = (step / np.diff(t)) > 3.0
        i = 0
        while i < len(az):
            if not fast[i]:
                i += 1
                continue
            j = i
            while (j + 1 < len(az) and fast[j + 1] and abs((az[j + 1] - az[i] + 180) % 360 - 180)
                   < 15 and abs(h[j + 1] - h[i]) < 5 and t[j + 1] - t[j] < 1.5):
                j += 1
            if t[j + 1] - t[i] >= 30:
                s = slice(i, j + 2)
                course = GEOD.inv(lo[i], la[i], lo[j + 1], la[j + 1])
                print("   leg %s to %s UTC: %.0f s, %.0f m on course %.0f deg at %.1f m; from "
                      "%.5f, %.5f to %.5f, %.5f"
                      % (bd.utc_iso(t[i])[11:19], bd.utc_iso(t[j + 1])[11:19], t[j + 1] - t[i],
                         course[2], course[0] % 360, np.median(h[s]), la[i], lo[i], la[j + 1],
                         lo[j + 1]))
                for n in tag_pos:
                    dd = dist[n][s]
                    k = int(np.argmin(dd))
                    print("      tag %s: %.0f m at the start, %.0f m at the end, closest %.0f m "
                          "at %s" % (n, dd[0], dd[-1], dd[k], bd.utc_iso(t[s][k])[11:19]))
                i = j + 1
            else:
                i += 1

    # ------------------------------------------------------------------------------------------
    print("\n== 13. Pulses heard against distance")
    print("Expected pulses = airborne track seconds in the band / the tag's interval on that "
          "flight (the primary detector's whole train: span / intervals in it). Heard = primary-detector pulses "
          "logged while airborne, binned by their own logged position. Ground distance to the "
          "tag's recorded position.")
    for f in config.FLIGHTS:
        fid = f["flight_id"]
        mt = ((tr["flight_id"] == fid) & (tr["drone_above_takeoff_m"] > AIRBORNE_M)
              & (tr["track_source"] != "none"))
        for tid in f["primary_ids"]:
            name = config.TAG_NAME_BY_ID[tid]
            mp = ((p["flight_id"] == fid) & (p["tag_id"] == tid)
                  & (p["drone_above_takeoff_m"] > AIRBORNE_M))
            nominal = config.DETECTOR_INTERPULSE_S[tid]
            ivl = train_period_s(p["pi_clock_s"][(p["flight_id"] == fid)
                                                 & (p["tag_id"] == tid)],
                                 1.505 if nominal > 1.2 else 1.007)
            dt_ = ground_m(tr["drone_lat_deg"][mt], tr["drone_lon_deg"][mt], *tag_pos[name])
            dp = ground_m(p["drone_lat_deg"][mp], p["drone_lon_deg"][mp], *tag_pos[name])
            far = int(np.argmax(dp))
            slant = np.hypot(dp[far], p["drone_above_takeoff_m"][mp][far])
            print("%s, tag %s (id %d, interval %.4f s): farthest pulse %.0f m (slant %.0f m), "
                  "SNR %.1f dB, at %s" % (fid, name, tid, ivl, dp[far], slant,
                                          p["snr_db"][mp][far],
                                          bd.utc_iso(p["utc_unix_s"][mp][far])[11:19]))
            ht = tr["drone_above_takeoff_m"][mt]
            hp = p["drone_above_takeoff_m"][mp]
            # The long-range flight's climb and descent sit in its nearest band; show the share
            # with the drone at least 100 m up as well.
            floors = (AIRBORNE_M, 100.0) if f["kind"] == "long_range" else (AIRBORNE_M,)
            for floor in floors:
                cells = []
                for lo_, hi_ in zip(BANDS_M[:-1], BANDS_M[1:]):
                    secs = np.sum((dt_ >= lo_) & (dt_ < hi_) & (ht > floor))
                    if secs == 0:
                        continue
                    heard = np.sum((dp >= lo_) & (dp < hi_) & (hp > floor))
                    cells.append("%d-%d m: %d s, heard %d of %.0f (%.0f%%)"
                                 % (lo_, hi_, secs, heard, secs / ivl, 100 * heard * ivl / secs))
                print("   above %.0f m: " % floor + "; ".join(cells))

    # ------------------------------------------------------------------------------------------
    print("\n== 14. Elevation coverage")
    pyproj.network.set_network_enabled(False)  # the same answer with or without internet
    to_bng = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:27700", always_xy=True)
    e0, n0 = to_bng.transform(surv["lon_deg"], surv["lat_deg"])
    print("WGS84 to British National Grid: %s (stated accuracy %s m; tile edges are 5 km apart)"
          % (to_bng.get_last_used_operation().description,
             to_bng.get_last_used_operation().accuracy))
    print("check: the survey take-off point is E %.0f, N %.0f, tile %s (the site file says "
          "SD39se)" % (e0, n0, os_tile([e0], [n0])[0]))
    all_lat, all_lon = [], []
    tiles_all = set()
    for f in config.FLIGHTS:
        fid = f["flight_id"]
        m = (tr["flight_id"] == fid) & (tr["track_source"] != "none")
        tp = fy[fid]["takeoff_point"]
        la = np.concatenate([tr["drone_lat_deg"][m], [tp["lat_deg"]],
                             [v[0] for v in tag_pos.values()]])
        lo = np.concatenate([tr["drone_lon_deg"][m], [tp["lon_deg"]],
                             [v[1] for v in tag_pos.values()]])
        all_lat.append(la)
        all_lon.append(lo)
        tiles = set()
        de, dn = to_bng.transform(tr["drone_lon_deg"][m], tr["drone_lat_deg"][m])
        for name, (tla, tlo) in tag_pos.items():
            te, tn = to_bng.transform(tlo, tla)
            length = np.hypot(de - te, dn - tn)
            k = np.arange(int(np.ceil(length.max() / 5.0)) + 1)
            frac = np.minimum(k[None, :] * 5.0 / np.maximum(length[:, None], 1e-9), 1.0)
            ee = te + frac * (de - te)[:, None]
            nn = tn + frac * (dn - tn)[:, None]
            tiles |= set(os_tile(ee.ravel(), nn.ravel()))
        tiles_all |= tiles
        print("%s: lat %.5f to %.5f, lon %.5f to %.5f (track, take-off point and both tags); "
              "tiles crossed by the lines from each tag to every track position: %s"
              % (fid, la.min(), la.max(), lo.min(), lo.max(), " ".join(sorted(tiles))))
    la, lo = np.concatenate(all_lat), np.concatenate(all_lon)
    print("all five flights: lat %.5f to %.5f, lon %.5f to %.5f; tiles crossed: %s"
          % (la.min(), la.max(), lo.min(), lo.max(), " ".join(sorted(tiles_all))))
    e, n = to_bng.transform(lo, la)
    print("   in British National Grid: E %.0f to %.0f, N %.0f to %.0f"
          % (e.min(), e.max(), n.min(), n.max()))
    ge, gn = np.meshgrid(np.arange(e.min() - 1000, e.max() + 1001, 100.0),
                         np.arange(n.min() - 1000, n.max() + 1001, 100.0))
    print("   tiles covering that box plus a 1 km margin: %s"
          % " ".join(sorted(set(os_tile(ge.ravel(), gn.ravel())))))
    # The site's own bounds (read only; sites/ belongs to the coordinator), with the 1 km margin
    # its elevation code reads, as they are and with the south edge moved to 54.300.
    site = os.path.join(os.path.dirname(os.path.dirname(config.OUT_DIR)), "sites",
                        "cumbria-graythwaite", "site.yaml")
    with open(site) as fh:
        b = yaml.safe_load(fh)["bounds"]
    for south in (b["south_deg"], 54.300):
        sla, slo = np.meshgrid(np.linspace(south, b["north_deg"], 200),
                               np.linspace(b["west_deg"], b["east_deg"], 200))
        se, sn = to_bng.transform(slo.ravel(), sla.ravel())
        ge, gn = np.meshgrid(np.arange(se.min() - 1000, se.max() + 1001, 100.0),
                             np.arange(sn.min() - 1000, sn.max() + 1001, 100.0))
        print("site bounds with the south edge at %.3f, plus 1 km: tiles %s"
              % (south, " ".join(sorted(set(os_tile(ge.ravel(), gn.ravel()))))))

    # ------------------------------------------------------------------------------------------
    print("\n== 15. Receiver saturation on the range line's closest points")
    fid = "cumbria-2025-11-21-range-line"
    m = p["flight_id"] == fid
    ok = m & np.isfinite(p["snr_db"])
    n_w = 1.0 / (FS_HZ * p["noise_psd_iq2_per_hz"][ok] * (1 + 10 ** (p["snr_db"][ok] / 10))
                 / p["stft_score"][ok])
    bin_db = 10 * np.log10(FS_HZ / np.median(n_w))
    print("STFT window implied by the range line's pulses: %s samples; one bin %.1f dB"
          % (pct(n_w), bin_db))
    signal = p["snr_db"] + p["noise_dbm_per_hz"]
    peaks = {}
    for f in config.FLIGHTS:
        for tid in f["primary_ids"]:
            s = (p["flight_id"] == f["flight_id"]) & (p["tag_id"] == tid)
            peaks[(f["flight_id"], config.TAG_NAME_BY_ID[tid])] = signal[s].max()
    for tid in (40, 42):
        name = config.TAG_NAME_BY_ID[tid]
        s = m & (p["tag_id"] == tid) & (p["drone_above_takeoff_m"] > AIRBORNE_M)
        dh = ground_m(p["drone_lat_deg"][s], p["drone_lon_deg"][s], *tag_pos[name])
        h = p["drone_above_takeoff_m"][s]
        top = np.argsort(-signal[s])[:5]
        print("tag %s: %d airborne pulses; noise median %.1f dBm/Hz" % (
            name, s.sum(), np.median(p["noise_dbm_per_hz"][s])))
        print("   5 strongest: SNR %s dB; signal %s dBm/Hz; noise %s dBm/Hz; ground distance %s "
              "m; height %s m; est. input power max %.1f dBm" % (
                  np.round(p["snr_db"][s][top], 1).tolist(), np.round(signal[s][top], 1).tolist(),
                  np.round(p["noise_dbm_per_hz"][s][top], 1).tolist(),
                  np.round(dh[top]).astype(int).tolist(), np.round(h[top]).astype(int).tolist(),
                  signal[s][top[0]] + bin_db))
        close = np.argsort(dh)[:5]
        print("   5 closest: ground distance %s m, height %s m, SNR %s dB, signal %s dBm/Hz"
              % (np.round(dh[close]).astype(int).tolist(), np.round(h[close]).astype(int).tolist(),
                 np.round(p["snr_db"][s][close], 1).tolist(),
                 np.round(signal[s][close], 1).tolist()))
        print("   peak signal on each flight (dBm/Hz): %s" % ", ".join(
            "%s %.1f" % (k[0].rsplit("-", 1)[-1] if "range" not in k[0] and "long" not in k[0]
                         else k[0].split("2025-11-21-")[1], v)
            for k, v in peaks.items() if k[1] == name))
        # 200 ft against 400 ft legs at the same depression angle, as in section 6.
        dep = np.degrees(np.arctan2(h, dh))
        lo200 = np.abs(h - 61.0) < 5
        lo400 = np.abs(h - 122.9) < 5
        for a0, a1 in ((30, 90), (20, 30), (10, 20), (5, 10)):
            s2 = lo200 & (dep >= a0) & (dep < a1)
            s4 = lo400 & (dep >= a0) & (dep < a1)
            if s2.sum() < 3 or s4.sum() < 3:
                print("   %2d-%2d deg: too few (%d at 200 ft, %d at 400 ft)"
                      % (a0, a1, s2.sum(), s4.sum()))
                continue
            r2 = np.median(np.hypot(h[s2], dh[s2]))
            r4 = np.median(np.hypot(h[s4], dh[s4]))
            print("   %2d-%2d deg: n %d / %d, median range %.0f / %.0f m, median signal %.1f / "
                  "%.1f dBm/Hz at 200 / 400 ft: drop %.1f dB, free space %.1f dB"
                  % (a0, a1, s2.sum(), s4.sum(), r2, r4, np.median(signal[s][s2]),
                     np.median(signal[s][s4]), np.median(signal[s][s2]) - np.median(signal[s][s4]),
                     20 * np.log10(r4 / r2)))
