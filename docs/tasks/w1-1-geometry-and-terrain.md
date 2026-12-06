---
description: "Task w1-1: geometry and terrain (coordinates, geodesics, elevation download and cache, terrain profiles)"
---

You are task w1-1 (task id `w1-1-geometry-and-terrain`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w1-1-geometry-and-terrain`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md`: the contract. Sections 1, 2, 4, 5, 10 and 11 apply to you directly.
3. `uavrt_sim/models/geometry.py`, `uavrt_sim/models/terrain.py` (your stubs),
   `uavrt_sim/models/types.py` and `uavrt_sim/models/scenario.py`.
4. `DESIGN.md` section 8, "Terrain and clutter data".
5. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and comments.

## What this task is

Implement the two stubs you own so that the rest of the simulator can turn positions into
distances, angles and terrain profiles. Every other propagation module depends on these being
right, so correctness and clear tests matter more than speed.

**You own** (besides your report, `docs/reports/w1-1-geometry-and-terrain.md`):
`uavrt_sim/models/geometry.py`, `uavrt_sim/models/terrain.py`, `tests/test_geometry.py`,
`tests/test_terrain.py`, `tests/data/geometry/`, `tests/data/terrain/`. Nothing else. Keep the
signatures in the stubs exactly as they are.

**Pre-approved packages:** `pyproj` (use its `Geod` for geodesics rather than writing your own),
and `rasterio` for reading GeoTIFFs. If `rasterio` will not install cleanly on this Mac, use
`tifffile` plus `pyproj` instead and say so.

## Build

1. `geometry.py`: geodetic to ENU and back (through earth-centered coordinates, exact, not a
   flat-earth approximation), geodesic distance and azimuth (pyproj `Geod`, WGS84), look angles,
   and the body-to-ENU rotation for PX4's attitude convention (contract section 2).
2. `terrain.py`, elevation sources. A site lists every elevation dataset it has
   (`SiteSpec.elevation_sources`), and the caller picks which to use and in what priority order
   (`docs/INTERFACES.md` section 7, "Elevation data is chosen per run"). Support both source types:
   - `copernicus_glo30`: a free global elevation model published as cloud-optimized GeoTIFF tiles
     on AWS open data (no account needed). Find the current bucket, tile naming and license from
     the official documentation, and record them in a comment. Download only the tiles covering
     the site's bounds into `<site folder>/dem/`; skip tiles already there. Above 50 degrees
     latitude the tiles' longitude spacing is coarser, so read each tile's own georeferencing
     rather than assuming one arc-second. GLO-30 is also what TagTracker and QGroundControl use
     for terrain (as of TagTracker commit 3087d20, November 2026:
     `src/Terrain/Providers/TerrainQueryCopernicus.cc`, fetched through Auterion's terrain service
     and cached as tiles 0.01 degrees across with heights in whole meters). Use the same dataset
     so heights above ground can match what the operator sees in TagTracker, but download it from
     the original source, not through Auterion's service.
   - `file`: a local GeoTIFF in any map projection, such as a national lidar terrain model:
     England's Environment Agency 1 m data, New Zealand's LINZ 1 m data, or the US Geological
     Survey's 3DEP 1 m data (coverage still incomplete). Fetched by hand for now; if the file is
     missing, say exactly which file and where to get it.
3. **Heights on one datum.** Convert every source's heights to EGM2008 using its
   `vertical_datum` (`scenario.VERTICAL_DATUMS`: EGM2008, UK Ordnance Datum Newlyn, New Zealand
   Vertical Datum 2016, US NAVD88). Use pyproj's published transformation grids, not a constant
   offset, and say in your report which grids and how big the correction is at the two example
   sites. Confirm each national product's datum from its own documentation. If a grid cannot be
   obtained, raise a clear error for that datum rather than skipping the conversion.
4. `Dem`: open the chosen sources in priority order. `elevation_amsl_m` takes each point from the
   first source that covers it, bilinear between grid posts; `ValueError` where none does.
   `source_name` reports which source each point used.
5. `terrain_profile`: points along the geodesic from the tag to the point below the drone, at the
   given spacing (default: the coarsest chosen source's resolution), both ends included,
   distances increasing from 0 at the tag, with `elevation_source` filled in for every point.

## Things to find out and report

- **Surface or bare-earth model.** Copernicus GLO-30 is a surface model: in forest it gives the
  height of the canopy, not the ground. That would make a tag in forest appear to sit on top of
  the trees, and it double-counts the clutter the terrain model adds separately. Measure how big
  the effect is at the two example sites if you can (compare with any bare-earth source you can
  reach), and list bare-earth alternatives with their licenses (FABDEM, national lidar terrain
  models such as England's Environment Agency 1 m data and New Zealand's LINZ data). Do not switch
  the default; the coordinator decides.
- **Height steps where sources meet.** Where a lidar file ends and GLO-30 takes over, how big is
  the jump in ground height at the Cumbria site, after datum conversion? Do not smooth it; report it.

## Tests

- Round trips: geodetic to ENU and back to within a millimeter, over a 20 km box.
- Geodesics against published reference values (for example Karney's GeodTest data, or
  Vincenty's 1975 worked examples), stating which.
- Rotation: yaw 90 degrees turns body forward into east; pitch up raises body forward above the
  horizon; roll right turns body right toward down.
- Elevation: a small synthetic GeoTIFF built inside the test (a tilted plane) on which bilinear
  interpolation must be exact; out-of-coverage raises.
- Priority: two overlapping synthetic sources at different heights; each point comes from the
  first listed source that covers it, and `source_name` says so. Reversing the order reverses it.
- One `network` test that downloads a real tile and checks the height of a well-surveyed summit
  against its published height, with a tolerance you justify.
- Profile: ends exact, spacing as requested, distances strictly increasing.

## Done when

All tests pass (`python -m pytest -m "not network"` offline, and your network test with the
internet), the contract test passes, and you have written your report.

## Report

Write `docs/reports/w1-1-geometry-and-terrain.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Include
the surface-model findings, the datum findings, the packages you installed, and the time to build
a 1,000-point profile.

## Out of scope

Clutter maps from satellite data, anything about propagation, any file outside the ones you own.
