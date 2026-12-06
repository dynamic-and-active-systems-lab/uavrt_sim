# w1-1-geometry-and-terrain: geometry and terrain

**Status:** Done. One measurement the brief asked for, the height step where England's lidar
meets GLO-30 in Cumbria, could not be made because the Environment Agency's download service
refused every request (see "For Michael"). **Date:** 2026-12-06. **Branch:** w1-1-geometry-and-terrain.
**Commit:** 10d204f (code), plus the commit adding this report. **Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/5, the draft
pull request for this branch.

## What was built

The simulator can now turn positions into distances, angles and terrain profiles. All 85
offline tests pass, and so do the 3 network tests.

- `uavrt_sim/models/geometry.py`, coordinates and angles:
  - geodetic to the local east-north-up frame (ENU) and back, through earth-centered coordinates
    (exact, not flat-earth);
  - geodesic distance and initial azimuth on WGS84 (pyproj's `Geod`, which implements Karney's
    algorithms);
  - look angles;
  - PX4's body-to-ENU rotation (yaw, then pitch, then roll).
- `uavrt_sim/models/terrain.py`, elevation data:
  - **Copernicus GLO-30.** Downloads only the tiles covering the site's bounds plus about 1 km,
    from the AWS open-data bucket into `<site folder>/dem/`, and skips tiles already there.
  - **Local files.** Reads a GeoTIFF in any map projection.
  - **One height datum.** Converts every source's heights to EGM2008 with PROJ's published geoid
    grids.
  - **Priority order.** Takes each point from the first chosen source that covers it, bilinear
    between grid posts.
  - **Profiles.** Builds evenly spaced profiles along the tag-to-drone geodesic, recording each
    point's source.
- Tests: `tests/test_geometry.py`, `tests/test_terrain.py`, and the reference data in
  `tests/data/geometry/` (with `SOURCE.md`).

The bucket, tile naming, post layout and license of GLO-30 are recorded in the comment at the top
of `terrain.py`.

Two details of GLO-30 shaped the code:

- **Tiles meet without gaps.** Its tiles do not share edge posts. The AWS readme says the south
  row and east column were removed. So tiles at the same latitude are joined onto one grid, and
  interpolation is exact across tile edges.
- **Spacing changes with latitude.** Longitude spacing changes at 50, 60, 70, 80 and 85 degrees.
  The code reads each tile's own spacing. Where two latitude bands meet, it interpolates along
  each band's edge row and then between the two rows.

## How it was checked

Geometry (`tests/test_geometry.py`, 23 tests):

- **ENU round trip.** Geodetic to ENU and back over a 20 km box, from -200 m to 3000 m, at
  Cumbria, Ponui and Svalbard (78 N): worst error under 1 mm, in both directions.
- **ENU against PROJ.** Compared with PROJ's own topocentric conversion (EPSG method 9836), an
  independent implementation: agreement within 1 micrometer.
- **Earth curvature.** A point 10 km east at the same height lies 7.8 m below the local
  horizontal plane, as earth curvature requires.
- **Geodesics against Karney's reference set.** 200 lines of Karney's published GeodTest set
  (CC0; source in `tests/data/geometry/SOURCE.md`), covering all nine of its categories:
  - Distances agree within 1 micrometer; the worst is 7 nanometers.
  - Azimuths agree within 1.1e-9 degrees, except for geodesics through or near a vertex (the
    point of highest latitude). There the azimuth is ill-conditioned and the worst case is
    4e-5 degrees. Those cases are tested at 1e-4 degrees.
- **Attitude.** The checks named in the brief pass: yaw 90 turns forward to east, pitch up raises
  forward, roll right turns the right wing toward down.
  - The order of rotations is tested too: yaw then pitch keeps forward in the east-up plane.
  - The matrix was compared term by term with PX4's `Dcm(const Euler&)` constructor in
    `src/lib/matrix/matrix/Dcm.hpp` (read on GitHub, not in a test).

Terrain (`tests/test_terrain.py`, 19 offline tests, 3 network tests). Offline tests build small
GeoTIFFs inside the test:

- **Bilinear interpolation.**
  - Exact (within 1e-8 m) on a tilted plane, both on a latitude-longitude grid and on a UTM grid
    looked up by latitude and longitude.
  - Returns posts exactly, and the mean of the four posts at a cell center.
  - Raises outside coverage and one micrometer past the last post.
- **Priority.** Two overlapping sources at 100 m and 200 m: each point comes from the first listed
  source, `source_name` says which, and reversing the order reverses it. A no-data hole in the
  first source falls through to the second.
- **GLO-30 layout.** Tested with small synthetic tiles that have the bucket's post layout:
  - a plane spread across the two Cumbria tiles is exact across their shared edge;
  - a plane across the 50-degree band boundary (1 to 1.5 arc seconds) is exact through the gap.
- **Profiles.**
  - Both ends are exact, distances run from 0 and strictly increase, and every step equals
    length / ceil(length / spacing).
  - Each point is at its stated geodesic distance from the tag, within 1 micrometer.
  - Each point's source and clutter are filled in.
  - A path shorter than one step still has both ends.
- **Errors.** A missing local file raises an error naming the file and where to get it. A file
  whose own vertical datum contradicts the site file raises.
- **Network: summit heights.** Downloads tile N54 W003 and checks two broad, bare plateau
  summits against Ordnance Survey heights (positions from Wikipedia): Cross Fell, 893 m, and
  High Street, 828 m.
  - The test takes the highest point within 150 m, because the published positions are good to
    about 100 m.
  - Tolerance 4 m, the absolute vertical accuracy the Copernicus DEM product handbook specifies.
    I am quoting that figure from memory and did not re-read the handbook.
  - Measured: Cross Fell 1.1 m low, High Street 0.5 m low.
  - It also checks that a second call downloads nothing.
- **Network: datum conversion.** Converts a flat 100 m surface on ODN (UK Ordnance Datum Newlyn)
  and on NZVD2016 (New Zealand Vertical Datum 2016). The result must equal 100 m plus the
  national geoid's height minus EGM2008's, each looked up separately.
  - This checks the sign and how the steps chain together.
  - It does not check PROJ's grids themselves against independent published values; I found
    none I could reach.

Not checked by any test:

- **Grid download.** The code that downloads a missing PROJ grid ran once, on my first network
  run, and fetched four grids. No repeatable test covers it, because the grids then stay on disk.
- **England lidar.** The Environment Agency's lidar has not been read; I could not get any. A
  real New Zealand LINZ lidar tile was read through this code for the measurements below, but
  outside the test suite.
- **Antimeridian.** Sites crossing 180 degrees longitude are not supported or tested.

## Findings

### Surface model or bare earth

**GLO-30 puts the ground well above the real ground in forest: at Ponui, on 12% of land points it
is more than 10 m too high, and at the 99th percentile 19 m.** At Cumbria the effect is smaller
against the only bare-earth source I could reach.

Method: heights on a 30 m lattice over each site, through this module's `Dem`, comparing GLO-30
with a bare-earth source. Sea and Windermere are left out. A positive difference means GLO-30
is higher.

| Site, comparison | Points | Median | 90th percentile | 99th percentile | Share above 5 m | Share above 10 m |
|---|---|---|---|---|---|---|
| Ponui, GLO-30 minus LINZ 1 m lidar | 25,680 | +1.1 m | +10.9 m | +19.1 m | 27% | 12% |
| Ponui, GLO-30 minus FABDEM | 25,680 | +0.8 m | +7.3 m | +12.1 m | 23% | 3% |
| Ponui, FABDEM minus LINZ lidar | 25,680 | -0.1 m | +6.2 m | +14.1 m | 13% | 4% |
| Cumbria, GLO-30 minus FABDEM | 38,274 | +0.6 m | +3.4 m | +10.7 m | 6% | 1% |

Two caveats:

- **No England lidar.** The Cumbria row uses FABDEM, not lidar. FABDEM is a machine-learning
  estimate of bare earth, and at Ponui it removes only part of the canopy: compared with lidar,
  its 90th percentile is still 6 m high. So the Cumbria row probably understates the effect.
- **Areas differ slightly.** The Cumbria comparison covers longitudes east of 3 degrees west
  only, because I had only FABDEM's N54 W003 tile.

Bare-earth alternatives:

| Source | Coverage, spacing | License | Datum | How to get it |
|---|---|---|---|---|
| England, Environment Agency LIDAR Composite DTM 1m | about 99% of England, 1 m | Open Government Licence (version not stated on the record) | ODN, British National Grid (EPSG:27700) | 5 km GeoTIFF tiles from https://environment.data.gov.uk/survey; the service also offers an OGC Web Coverage Service, which refused all my requests |
| New Zealand, LINZ "Auckland Part 2 LiDAR 1m DEM (2024)" | covers Ponui, 1 m | CC BY 4.0 | NZVD2016, NZTM2000 (EPSG:2193) | plain HTTPS from the `nz-elevation` AWS open-data bucket, no account |
| United States, USGS 3DEP 1 m DEM | incomplete, 1 m | public domain | NAVD88 (GEOID18 or GEOID12B, by project), NAD83(2011) UTM | https://apps.nationalmap.gov/downloader/ |
| FABDEM V1-2 (University of Bristol), global | 1 arc second | CC BY-NC-SA 4.0, so no commercial use | EGM2008, WGS84 | 10 by 10 degree zips (949 MB for England's); single tiles can be pulled from the remote zip with byte-range requests |
| GEDTM30 v1.2.0 (OpenGeoHub), global | 30 m | CC BY 4.0 | not checked | Zenodo record 18887460 |

The lidar facts come from each provider's metadata, gathered by a research subagent:

- **Environment Agency** (data.gov.uk record). It says heights are referenced to Ordnance Datum
  Newlyn via OSTN15. It does not name OSGM15, the geoid model that goes with OSTN15; that pairing
  is my inference.
- **LINZ** (the collection's STAC record and the LINZ GeoTIFF specification on GitHub). It says
  NZVD2016 is not written into the files' own metadata, so the site file must state it, as
  `site.yaml` does.
- **USGS** (3DEP catalog and lidar base specification).

I fetched the four LINZ tiles that cover Ponui myself: BA33_10000_0403, 0404, 0503 and 0504.

### Height datums

GLO-30 and FABDEM are already on EGM2008. The other datums are converted by PROJ to "WGS 84 +
EGM2008 height" (EPSG:9518), using the transformation PROJ ranks best, which means the official
grids. Correction = EGM2008 height minus national height, from an 11 by 11 grid over each site's
bounds:

| Datum | Grids (from cdn.proj.org) | Correction at the site | Accuracy PROJ states for the chain |
|---|---|---|---|
| ODN (Cumbria) | `uk_os_OSGM15_GB.tif`, `uk_os_OSTN15_NTv2_OSGBtoETRS.tif`, `us_nga_egm08_25.tif` | -0.60 to -0.55 m | 1.2 m |
| NZVD2016 (Ponui) | `nz_linz_nzgeoid2016.tif`, `us_nga_egm08_25.tif` | +0.20 to +0.30 m | 1.2 m |
| NAVD88 (checked near Flagstaff, Arizona) | `us_noaa_g2018u0.tif` (GEOID18), `us_nga_egm08_25.tif` | +0.13 to +0.21 m | 2.1 m |

The stated accuracies are dominated by the steps PROJ treats as identity: ETRS89, NZGD2000 or
NAD83(2011) to WGS84. For heights, those steps matter far less than the stated figure for ETRS89
and NZGD2000.

For NAVD88 the identity step ignores NAD83(2011)'s real offset from WGS84, which is of the order of
a meter. That correction should not be trusted to better than about a meter. No current site uses
it.

The grids the two sites need total 90 MB, of which the global EGM2008 grid is 81 MB; GEOID18
adds 17 MB for a US site. Each downloads once, the first time a source needing it is opened. They are stored in PROJ's user data folder
(`~/Library/Application Support/proj` on a Mac), where later runs find them without the network.

### Height step where sources meet

**Not measured at Cumbria, because I could not get the England lidar.**

The step at a seam is GLO-30's height minus the lidar's at that spot. At Ponui the LINZ lidar
covers the whole island, and its edge is the shoreline, so there is no inland seam to measure.
Across Ponui's land, though, that difference has a median of +1.1 m and runs from -1.8 m to
+10.9 m (10th to 90th percentile). A seam crossing forest would step by up to the canopy height.
The code does not smooth it.

### Speed

A 1,000-point profile takes 0.29 ms from GLO-30 at Cumbria. From LINZ lidar with GLO-30 behind
it, including the datum conversion, it takes 0.47 ms. Each is the mean of 20 runs on this Mac,
timed in a scratch script.

The offline test suite asserts under 100 ms, on synthetic data. Opening the sources is the slow
part: a first GLO-30 download is about 45 MB at Cumbria.

## For the coordinator

1. **Packages added** to `dependencies` in `pyproject.toml`: `pyproj>=3.6` and `rasterio>=1.3`.
   Both installed from wheels on this Mac (Python 3.12, Apple silicon), so `tifffile` was not
   needed.
2. **`CLAUDE.md`'s setup fails on this Mac.** Its setup runs `python3 -m venv`, and `python3` here
   is Apple's Python 3.9.6, while `pyproject.toml` requires 3.10 or later. I used
   `/opt/homebrew/bin/python3.12`. Suggest naming `python3.12` in `CLAUDE.md`.
3. **Ponui has bare-earth lidar.** Recommendation: add it to `sites/ponui/site.yaml` as a `file`
   source (`vertical_datum: nzvd2016`, `surface: bare_earth`) listed ahead of GLO-30. That closes
   known gap 4 in the contract (surface or bare-earth elevation) for Ponui.
   - GLO-30 should stay the default where there is no lidar: it is what TagTracker shows the
     operator, and FABDEM removes only part of the canopy while adding a noncommercial license.
   - The case against: at Ponui the lidar and FABDEM disagree with each other by up to 14 m at
     the 99th percentile, so a forested site without lidar will stay uncertain whichever global
     model is chosen.
4. **A `file` source is one path, but lidar comes in tiles.** Ponui needs four LINZ tiles and
   Cumbria six Environment Agency tiles. GDAL's command-line tools, which would build a virtual
   mosaic (`.vrt`), are not installed on this Mac. I suggest letting `path` be a list or a
   wildcard pattern; the module can mosaic tiles that share a grid.
5. **Memory.** A source is read into memory for the site's bounds plus about 1 km. For 1 m lidar
   at Cumbria that is about 74 million posts, about 300 MB as 32-bit floats. That is fine for now.
   If sites grow, reading on demand would be the change.
6. **Open ocean.** GLO-30 has no tiles over open ocean, and the AWS readme says to assume 0 m
   there. At the moment such points are "not covered" and raise `ValueError`, as the contract
   says. Ponui's bounds include sea, but all of it is inside an existing tile, which holds 0 m
   over water, so this does not arise yet. A site with a long over-water path would need a
   decision.
7. **Drone straight overhead.** If the tag and the point under the drone coincide,
   `terrain_profile` raises `ValueError`, because `TerrainProfile` needs two distinct points.
   The link module (wave 2) must handle the drone straight overhead without asking for a profile.
8. **Profile spacing is even, which the contract does not say.** A path is cut into
   ceil(length / spacing_m) equal steps, so the step is never longer than requested. ITM in
   particular expects equal spacing. Suggest writing this into the contract, section 5.
9. **Public names beyond the stubs:**
   - `terrain.ElevationDataError`, raised when data or a datum grid cannot be obtained;
   - `terrain.glo30_tile_id`;
   - `terrain.VERTICAL_CRS_EPSG`;
   - `Dem.source_names`, the sources in priority order.

   `Dem(...)` takes already-opened sources and is meant to be reached only through
   `Dem.from_site`.
10. **Process-wide pyproj reset after a grid download.** After downloading a grid, the module
    resets pyproj's data folder to the same value. PROJ otherwise remembers within a process that
    the grid was missing. It does not change any result, but it is state outside the module, so I
    am naming it.
11. **ENU heights.** `geometry` treats heights above mean sea level as ellipsoidal heights in the
    ENU conversion, as its stub docstring says. The geoid is about 50 m above the ellipsoid at
    both sites, but nearly level across one site. So positions in ENU are offset vertically by
    almost the same amount everywhere, and relative geometry is unaffected.

## For Michael

1. **The England lidar for Cumbria needs fetching by hand.** The Environment Agency's Web
   Coverage Service answered every data request with HTTP 429, "too many requests". That held
   across about 20 minutes of attempts by the research subagent and one later retry from me.
   - What to fetch: "LIDAR Composite DTM 1m" tiles from https://environment.data.gov.uk/survey,
     covering Ordnance Survey 5 km squares NY30SW, NY30NW, NY30SE, NY30NE, NY40SW and NY40NW.
     The site plus 1 km spans eastings 333.5 to 342.1 km and northings 500 to 508.5 km.
   - Where to put them: `sites/cumbria-ambleside/dem/`.
   - Once they are there, and item 4 for the coordinator (one path or several) is settled, the
     Cumbria seam step and canopy effect can be measured against real lidar.
