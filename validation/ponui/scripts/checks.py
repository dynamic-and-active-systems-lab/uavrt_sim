#!/usr/bin/env python3
"""Cross-checks on the Ponui found-tag dataset. Prints every number README.md and the task
report quote; save the output as checks_output.txt:

    python scripts/checks.py > checks_output.txt

Sections 1 to 10 are shared with the Cumbria dropped-tag dataset (foundtag_checks.py). Section
11 is Ponui's elevation coverage: the site file's bounds, the LINZ lidar tiles, and proposed
bounds. It reads sites/ponui/site.yaml and never writes it.
"""

import os
import sys

import numpy as np
from pyproj import Transformer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import config  # noqa: E402
import foundtag  # noqa: E402
import foundtag_checks as fc  # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SITE_YAML = os.path.join(REPO, "sites", "ponui", "site.yaml")
DATA_DIR = os.environ.get("UAVRT_SIM_DATA", os.path.expanduser("~/uavrt_sim_data"))
LINZ_DIR = os.path.join(DATA_DIR, "ponui", "linz_lidar_dem_1m")
GLO30 = os.path.join(DATA_DIR, "ponui", "glo30", "Copernicus_DSM_COG_10_S37_00_E175_00_DEM.tif")

# LINZ's 1:10,000 tiles of Topo50 sheet BA33, in NZTM2000 (EPSG:2193) meters. Each tile is
# 4,800 m east-west by 7,200 m north-south, named BA33_10000_RRCC with row RR counted from the
# north and column CC from the west, five of each (LINZ, "NZ 1:10k tile index", the Topo50 sheet
# subdivision). Sheet BA33's corner below was read off the four tiles in the data folder:
# BA33_10000_0403 spans E 1,789,600 to 1,794,400 and N 5,917,200 to 5,924,400, which puts row 1,
# column 1 at the corner E 1,780,000, N 5,946,000.
BA33_WEST_E, BA33_NORTH_N, TILE_E, TILE_N = 1780000.0, 5946000.0, 4800.0, 7200.0
TO_NZTM = Transformer.from_crs(4326, 2193, always_xy=True)


def linz_tile(e, n):
    col = np.floor((np.asarray(e) - BA33_WEST_E) / TILE_E).astype(int) + 1
    row = np.floor((BA33_NORTH_N - np.asarray(n)) / TILE_N).astype(int) + 1
    inside = (col >= 1) & (col <= 5) & (row >= 1) & (row <= 5)
    return [("BA33_10000_%02d%02d" % (r, c)) if ok else "outside sheet BA33"
            for r, c, ok in zip(np.ravel(row), np.ravel(col), np.ravel(inside))]


def ground_at(lat, lon):
    """LINZ 1 m DEM ground height (NZVD2016) at a point, from whichever tile holds it."""
    e, n = TO_NZTM.transform(lon, lat)
    name = linz_tile(e, n)[0]
    v = fc.raster_value(os.path.join(LINZ_DIR, name + ".tif"), lat, lon)
    if v is None:
        return None
    return v, "LINZ 1 m DEM ground (NZVD2016) at the take-off point, tile %s" % name


def line_of_sight(tracks, px4s, tiles, pulses):
    """For day 5: was there a bare-earth line of sight from the CH19 found position (tag on the
    ground) to the drone, and were pulses heard? Lidar ground every 2 m along the straight line;
    drone height by the contract's method. Vegetation, which bare-earth lidar leaves out, is
    not counted, so 'clear' means clear of ground only."""
    found = config.FOUND["ch19"]
    g_tag = fc.raster_values(tiles, found["lat_deg"], found["lon_deg"])
    if g_tag is None:
        return
    print("Day 5, CH19: seconds in the air within 150 m of the found position with a bare-earth "
          "line of sight to it, and primary pulses heard there:")
    for f in config.FLIGHTS:
        if f["tag"] != "ch19":
            continue
        fid = f["flight_id"]
        px4 = px4s[fid]
        tr = fc.subset(tracks, (tracks["flight_id"] == fid) & (tracks["track_source"] != "none"))
        air = fc.airborne(tr["utc_unix_s"], tr["drone_above_takeoff_m"], px4)
        d = fc.dist_bearing(found["lat_deg"], found["lon_deg"], tr["drone_lat_deg"],
                            tr["drone_lon_deg"])[0]
        g0 = fc.raster_values(tiles, px4["home_lat"], px4["home_lon"])[0]
        clear = np.zeros(len(d), bool)
        for i in np.where(air & (d < 150))[0]:
            n = max(3, int(d[i] / 2) + 2)
            la = np.linspace(found["lat_deg"], tr["drone_lat_deg"][i], n)
            lo = np.linspace(found["lon_deg"], tr["drone_lon_deg"][i], n)
            ground = fc.raster_values(tiles, la, lo)
            ray = np.linspace(g_tag[0], g0 + 0.3 + tr["drone_above_takeoff_m"][i], n)
            clear[i] = np.nanmin((ray - ground)[1:-1]) >= 0
        p = fc.subset(pulses, pulses["flight_id"] == fid)
        dp = fc.dist_bearing(found["lat_deg"], found["lon_deg"], p["drone_lat_deg"],
                             p["drone_lon_deg"])[0]
        cells = []
        for lo_, hi_ in ((0, 50), (50, 100), (100, 150)):
            band = air & (d >= lo_) & (d < hi_)
            cells.append("%d-%d m: %d s clear, %d s blocked, %d pulses heard"
                         % (lo_, hi_, np.sum(band & clear), np.sum(band & ~clear),
                            np.sum((dp >= lo_) & (dp < hi_))))
        print("   %s: %s" % (fid, "; ".join(cells)))


def main():
    print("Ponui found-tag dataset: cross-checks (scripts/checks.py)")
    pulses = fc.load_csv(os.path.join(config.OUT_DIR, "pulses.csv"))
    secondary = fc.load_csv(os.path.join(config.OUT_DIR, "secondary_detector_pulses.csv"))
    unconfirmed = fc.load_csv(os.path.join(config.OUT_DIR, "unconfirmed_pulses.csv"))
    tracks = fc.load_csv(os.path.join(config.OUT_DIR, "tracks.csv"))
    px4s = {f["flight_id"]: foundtag.load_px4(os.path.join(config.DATA_ROOT, f["px4_log"]))
            for f in config.FLIGHTS}
    extra = [(n, os.path.join(config.DATA_ROOT, config.PX4_DIR, n))
             for n in ("log_89_2025-3-20-09-52-42.ulg", "log_92_2025-3-20-12-34-50.ulg")]

    fc.check_files_and_clock(config, pulses, px4s, extra_px4=extra)
    fc.check_heights_attitude(config, pulses, px4s, ground_at=ground_at)
    for f in config.FLIGHTS:
        px4 = px4s[f["flight_id"]]
        g = fc.raster_value(GLO30, px4["home_lat"], px4["home_lon"])
        if g is not None:
            print("   %s: Copernicus GLO-30 surface (EGM2008, includes vegetation) at take-off "
                  "%.1f m" % (f["flight_id"], g))
    fc.check_detector_formula(config, pulses)
    fc.check_intervals(config, pulses, secondary)
    fc.check_receiver(config, pulses, unconfirmed, px4s)
    fc.check_flight_shape(config, pulses, tracks, px4s)
    fc.check_heard_vs_distance(config, pulses, tracks,
                               [0, 25, 50, 75, 100, 150, 200, 250, 300, 400], px4s)
    fc.check_saturation(config, pulses, window_samples=75, px4s=px4s)
    fc.check_movement(config, pulses, tracks, px4s)
    boxes = fc.bounding_boxes(config, tracks)

    fc.section("11. Elevation coverage: the site file and the LINZ tiles")
    site = fc.read_site_bounds(SITE_YAML)
    print("sites/ponui/site.yaml bounds (placeholders): %s" % site)
    for fid, (s, n, w, e) in boxes.items():
        inside = s >= site["south_deg"] and n <= site["north_deg"] and \
            w >= site["west_deg"] and e <= site["east_deg"]
        print("   %s inside the site bounds: %s" % (fid, inside))
    lat, lon = fc.line_points(config, tracks, px4s)
    e, n = TO_NZTM.transform(lon, lat)
    names = sorted(set(linz_tile(e, n)))
    have = sorted(f[:-4] for f in os.listdir(LINZ_DIR) if f.endswith(".tif")) \
        if os.path.isdir(LINZ_DIR) else []
    print("LINZ tiles crossed by the straight lines from each found position to every airborne "
          "track position: %s; tiles in the data folder: %s" % (names, have))
    tiles = [os.path.join(LINZ_DIR, t + ".tif") for t in have]
    for tag, pos in config.FOUND.items():
        g = fc.raster_values(tiles, pos["lat_deg"], pos["lon_deg"])
        if g is not None:
            print("found position of %s: LINZ ground %.2f m (NZVD2016)" % (tag, g[0]))
    print("The five strongest pulses of each flight with a known position: the drone's height "
          "above the found position's ground (contract's method) and slant distance:")
    for f in config.FLIGHTS:
        if not f["tag_position_known"]:
            continue
        found = config.FOUND[f["tag"]]
        px4 = px4s[f["flight_id"]]
        q = fc.subset(pulses, pulses["flight_id"] == f["flight_id"])
        top = np.argsort(-(q["snr_db"] + q["noise_dbm_per_hz"]))[:5]
        g0 = fc.raster_values(tiles, px4["home_lat"], px4["home_lon"])
        gt = fc.raster_values(tiles, found["lat_deg"], found["lon_deg"])
        if g0 is None:
            break
        h = g0[0] + 0.3 + q["drone_above_takeoff_m"][top] - gt[0]
        d = fc.dist_bearing(found["lat_deg"], found["lon_deg"], q["drone_lat_deg"][top],
                            q["drone_lon_deg"][top])[0]
        print("   %s: height %.0f to %.0f m, slant %.0f to %.0f m"
              % (f["flight_id"], h.min(), h.max(), np.hypot(h, d).min(), np.hypot(h, d).max()))
    print("Drone height above the LINZ ground under it, by the contract's method (section 9, gap "
          "3: ground at take-off + 0.3 m + height above take-off), in the air:")
    for f in config.FLIGHTS:
        tr = fc.subset(tracks, (tracks["flight_id"] == f["flight_id"])
                       & (tracks["track_source"] != "none"))
        px4 = px4s[f["flight_id"]]
        air = fc.airborne(tr["utc_unix_s"], tr["drone_above_takeoff_m"], px4)
        g0 = fc.raster_values(tiles, px4["home_lat"], px4["home_lon"])
        g = fc.raster_values(tiles, tr["drone_lat_deg"][air], tr["drone_lon_deg"][air])
        if g is None:
            print("   rasterio missing; skipped")
            break
        agl = g0[0] + 0.3 + tr["drone_above_takeoff_m"][air] - g
        print("   %s: median %.1f m, 5-95%% %.1f to %.1f m, lowest %.1f m"
              % (f["flight_id"], np.nanmedian(agl), *np.nanpercentile(agl, [5, 95]),
                 np.nanmin(agl)))
    line_of_sight(tracks, px4s, tiles, pulses)
    allb = np.array(list(boxes.values()))
    s_, n_, w_, e_ = allb[:, 0].min(), allb[:, 1].max(), allb[:, 2].min(), allb[:, 3].max()
    ce, cn = TO_NZTM.transform([w_, e_], [s_, n_])
    print("all flights in NZTM: E %.0f to %.0f, N %.0f to %.0f" % (ce[0], ce[1], cn[0], cn[1]))
    # A proposal: the flights' box plus 500 m, rounded out to 0.005 degrees; then check that it,
    # plus the 1 km margin the elevation code reads around a site, stays inside the tiles held.
    pad = 0.005
    prop = (np.floor((s_ - pad) / 0.005) * 0.005, np.ceil((n_ + pad) / 0.005) * 0.005,
            np.floor((w_ - pad) / 0.005) * 0.005, np.ceil((e_ + pad) / 0.005) * 0.005)
    print("proposed bounds: south %.3f, north %.3f, west %.3f, east %.3f" % prop)
    pe, pn = TO_NZTM.transform([prop[2], prop[3]], [prop[0], prop[1]])
    margin = (pe[0] - 1000, pe[1] + 1000, pn[0] - 1000, pn[1] + 1000)
    corners = linz_tile([margin[0], margin[1], margin[0], margin[1]],
                        [margin[2], margin[2], margin[3], margin[3]])
    print("   in NZTM: E %.0f to %.0f, N %.0f to %.0f; plus 1 km: E %.0f to %.0f, N %.0f to %.0f"
          % (pe[0], pe[1], pn[0], pn[1], *margin))
    print("   tiles at the corners of bounds plus 1 km: %s; all in the data folder: %s"
          % (sorted(set(corners)), set(corners) <= set(have)))
    mid = (0.5 * (prop[0] + prop[1]), 0.5 * (prop[2] + prop[3]))
    print("   center of the proposed bounds: %.4f, %.4f" % mid)


if __name__ == "__main__":
    main()
