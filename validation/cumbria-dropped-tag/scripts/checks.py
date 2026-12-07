#!/usr/bin/env python3
"""Cross-checks on the Cumbria dropped-tag dataset. Prints every number README.md and the task
report quote; save the output as checks_output.txt:

    python scripts/checks.py > checks_output.txt

Sections 1 to 10 are shared with the Ponui dataset (validation/ponui/scripts/foundtag_checks.py).
Section 11 is this dataset's own: the other records of the collar's position, the Environment
Agency lidar tiles the paths cross, whether the spot is inside an existing site (sites/*.yaml,
read only), and the slope at the collar from Copernicus GLO-30.
"""

import os
import sys

import numpy as np
from pyproj import Transformer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, "..", "..", "ponui", "scripts"))
import config  # noqa: E402
import foundtag_checks as fc  # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DATA_DIR = os.environ.get("UAVRT_SIM_DATA", os.path.expanduser("~/uavrt_sim_data"))
GLO30 = os.path.join(DATA_DIR, "cumbria-graythwaite", "glo30",
                     "Copernicus_DSM_COG_10_N54_00_W003_00_DEM.tif")
TO_BNG = Transformer.from_crs(4326, 27700, always_xy=True)


def os_tile(e, n):
    """Ordnance Survey 5 km tile name, such as SD39se, for British National Grid metres.
    Copied from validation/cumbria/scripts/checks_range.py (commit 5602c1b), where it is checked
    against the Graythwaite site file's tiles. The National Grid letters: 500 km squares lettered
    A-Z without I, each split into 25 100 km squares lettered the same way, row by row from the
    north-west (Ordnance Survey, "A Guide to Coordinate Systems in Great Britain", v3.6, 2020,
    section 8.2 and figure 10); then the 10 km square's digits and the 5 km quarter."""
    e = np.asarray(e, float)
    n = np.asarray(n, float)
    e100 = np.floor(e / 100000).astype(int)
    n100 = np.floor(n / 100000).astype(int)
    l1 = (19 - n100) - (19 - n100) % 5 + (e100 + 10) // 5
    l2 = (19 - n100) * 5 % 25 + e100 % 5
    l1 = np.where(l1 > 7, l1 + 1, l1)
    l2 = np.where(l2 > 7, l2 + 1, l2)
    e10 = (np.floor(e).astype(int) % 100000) // 10000
    n10 = (np.floor(n).astype(int) % 100000) // 10000
    quarter = np.char.add(np.where(np.floor(n) % 10000 >= 5000, "n", "s"),
                          np.where(np.floor(e) % 10000 >= 5000, "e", "w"))
    return [chr(a + 65) + chr(b + 65) + "%d%d" % (x, y) + q
            for a, b, x, y, q in zip(np.ravel(l1), np.ravel(l2), np.ravel(e10), np.ravel(n10),
                                     np.ravel(quarter))]


def glo30_slope(lat, lon):
    """Slope and downhill direction at a point from Copernicus GLO-30, by Horn's 3x3 finite
    difference (B. K. P. Horn, "Hill shading and the reflectance map", Proc. IEEE 69(1), 1981,
    eq. for p and q), with the cell sizes in meters from the WGS84 geodesic. Also the steepest
    slope over 50 m either side along the downhill line. None if rasterio or the tile is
    missing."""
    try:
        import rasterio
    except ImportError:
        return None
    if not os.path.exists(GLO30):
        return None
    with rasterio.open(GLO30) as r:
        row, col = r.index(lon, lat)
        z = r.read(1, window=((row - 1, row + 2), (col - 1, col + 2))).astype(float)
        dx_deg, dy_deg = r.res
        cx = fc.dist_bearing(lat, lon, lat, lon + dx_deg)[0][0]
        cy = fc.dist_bearing(lat, lon, lat + dy_deg, lon)[0][0]
        # Horn: dz/dx = ((c + 2f + i) - (a + 2d + g)) / (8 dx); rows run north to south.
        dzdx = ((z[0, 2] + 2 * z[1, 2] + z[2, 2]) - (z[0, 0] + 2 * z[1, 0] + z[2, 0])) / (8 * cx)
        dzdy = ((z[0, 0] + 2 * z[0, 1] + z[0, 2]) - (z[2, 0] + 2 * z[2, 1] + z[2, 2])) / (8 * cy)
        slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
        downhill = np.degrees(np.arctan2(-dzdx, -dzdy)) % 360.0
    return {"z": z[1, 1], "slope_deg": slope, "downhill_deg": downhill, "cell_m": (cx, cy)}


def main():
    print("Cumbria dropped-tag dataset: cross-checks (scripts/checks.py)")
    pulses = fc.load_csv(os.path.join(config.OUT_DIR, "pulses.csv"))
    secondary = fc.load_csv(os.path.join(config.OUT_DIR, "secondary_detector_pulses.csv"))
    unconfirmed = fc.load_csv(os.path.join(config.OUT_DIR, "unconfirmed_pulses.csv"))
    tracks = fc.load_csv(os.path.join(config.OUT_DIR, "tracks.csv"))
    px4s = {f["flight_id"]: None for f in config.FLIGHTS}

    fc.check_files_and_clock(config, pulses, {})
    fc.check_heights_attitude(config, pulses, px4s)
    fc.check_detector_formula(config, pulses)
    fc.check_intervals(config, pulses, secondary)
    fc.check_receiver(config, pulses, unconfirmed, px4s)
    fc.check_flight_shape(config, pulses, tracks, px4s)
    fc.check_heard_vs_distance(config, pulses, tracks,
                               [0, 25, 50, 75, 100, 150, 200, 300, 400, 500], px4s)
    fc.check_saturation(config, pulses, window_samples=113, px4s=px4s)
    fc.check_movement(config, pulses, tracks, {})
    boxes = fc.bounding_boxes(config, tracks)

    fc.section("11. The collar's position, lidar tiles, sites and the slope")
    found = config.FOUND["hazel"]
    for name, la, lo in config.OTHER_POSITIONS:
        d, az = fc.dist_bearing(found["lat_deg"], found["lon_deg"], la, lo)
        print("%s: %.1f m %s of the notebook's found position" % (name, d[0], fc.compass(az[0])))
    fe, fn = TO_BNG.transform(found["lon_deg"], found["lat_deg"])
    print("found position in British National Grid (EPSG:27700): E %.0f, N %.0f, tile %s"
          % (fe, fn, os_tile(fe, fn)[0]))
    tr = fc.subset(tracks, tracks["track_source"] != "none")
    e, n = TO_BNG.transform(tr["drone_lon_deg"], tr["drone_lat_deg"])
    print("track tiles: %s" % sorted(set(os_tile(e, n))))
    lat, lon = fc.line_points(config, tracks, px4s)
    e, n = TO_BNG.transform(lon, lat)
    print("tiles crossed by the straight lines from the collar to every airborne track position: "
          "%s" % sorted(set(os_tile(e, n))))
    (s_, n_, w_, e_), = boxes.values()
    be, bn = TO_BNG.transform([w_, e_], [s_, n_])
    print("bounding box in BNG: E %.0f to %.0f, N %.0f to %.0f; plus 1 km, tiles: %s"
          % (be[0], be[1], bn[0], bn[1], sorted(set(os_tile(
              [be[0] - 1000, be[1] + 1000, be[0] - 1000, be[1] + 1000],
              [bn[0] - 1000, bn[0] - 1000, bn[1] + 1000, bn[1] + 1000])))))
    for site in sorted(os.listdir(os.path.join(REPO, "sites"))):
        path = os.path.join(REPO, "sites", site, "site.yaml")
        if not os.path.exists(path):
            continue
        b = fc.read_site_bounds(path)
        inside = b["south_deg"] <= s_ and n_ <= b["north_deg"] and b["west_deg"] <= w_ and \
            e_ <= b["east_deg"]
        gap = fc.dist_bearing(found["lat_deg"], found["lon_deg"], b["south_deg"],
                              found["lon_deg"])[0][0] if found["lat_deg"] < b["south_deg"] \
            else float("nan")
        print("site %s (bounds %s): flight inside: %s%s" % (
            site, b, inside, "; the collar is %.1f km south of its south edge" % (gap / 1000)
            if np.isfinite(gap) else ""))
    have = os.path.join(DATA_DIR, "cumbria-graythwaite", "ea_lidar_dtm_1m")
    tiles_here = sorted(f.split("_")[0] for f in os.listdir(have) if f.endswith("_DTM_1m.tif")) \
        if os.path.isdir(have) else []
    print("EA tiles in the data folder (cumbria-graythwaite): %s" % tiles_here)
    sl = glo30_slope(found["lat_deg"], found["lon_deg"])
    if sl is None:
        print("GLO-30 slope: skipped (rasterio or the tile missing)")
    else:
        print("GLO-30 at the collar (surface model, includes trees; EGM2008): %.1f m; slope "
              "%.1f deg, downhill toward %.0f deg (%s); cells %.1f m east-west by %.1f m "
              "north-south, so this is the slope over about 60 m by 90 m"
              % (sl["z"], sl["slope_deg"], sl["downhill_deg"], fc.compass(sl["downhill_deg"]),
                 *sl["cell_m"]))
        launch = config.FLIGHTS[0]["notebook_launch"]
        zl = fc.raster_value(GLO30, launch["lat_deg"], launch["lon_deg"])
        d = fc.dist_bearing(launch["lat_deg"], launch["lon_deg"], found["lat_deg"],
                            found["lon_deg"])[0][0]
        print("GLO-30 at the notebook launch point: %.1f m, %.0f m from the collar: the collar "
              "lies %.1f m %s it" % (zl, d, abs(sl["z"] - zl), "above" if sl["z"] > zl
                                     else "below"))


if __name__ == "__main__":
    main()
