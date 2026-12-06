# w1-1b-tiled-sources-and-data-folder: elevation sources made of many tiles, and the shared data folder

**Status:** Done. **Date:** 2026-12-06. **Branch:** w1-1b-tiled-sources-and-data-folder.
**Commit:** 4d16a3c (code), plus the commit adding this report. **Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/10 (draft).


## What was built

Both sites' lidar now opens straight from the shared data folder as one 1 m elevation source
each, and GLO-30 (the Copernicus 30 m global surface model) caches its tiles there too. All 313
offline tests pass, and so do all 5 network tests.

Changes, all in `uavrt_sim/models/terrain.py` (the elevation module) and `tests/test_terrain.py`:

- **GLO-30 cache folder.** Tiles go to `<data folder>/glo30/`, where the data folder is
  `SiteSpec.data_folder` (`~/uavrt_sim_data/<site name>/` unless `$UAVRT_SIM_DATA` says
  otherwise). A site built by hand without a data folder, as the tests do, keeps the old
  `<site folder>/dem/`.
- **Glob patterns.** A `file` source's path may be a glob pattern such as
  `ea_lidar_dtm_1m/*.tif`. Every matching file belongs to the one source, taken in order of
  path. A pattern matching nothing raises `FileNotFoundError` naming the folder, the pattern and
  where the data comes from, the same error as a missing single file.
- **Mosaic and lookup in turn: both are implemented.** Files that share a grid are mosaicked
  onto one grid. Sharing a grid means the same horizontal coordinate system and post spacing,
  with post positions differing by whole posts. The usual national lidar case, and both real
  datasets, are one shared grid. Any file off that grid starts a grid of its own, and the grids
  are looked up one after another, in order of their first file. Two consequences:
  - Interpolation is exact across the edge between two tiles on one grid.
  - Between two grids that do not line up, a point is covered only if one grid has all four
    surrounding posts. Otherwise it falls through to the next source.
- **Overlapping tiles.** Where tiles on one grid overlap, the first file's posts win unless they
  hold no data.
- **Lower memory when reading.** Tiles are read straight into floating point, and no-data posts
  are blanked by comparing with the file's nodata value. GDAL's mask is used only when a file has
  an internal mask or an alpha band. The old masked-array read held extra copies of each tile.
  This cut the peak when opening the Cumbria lidar from 1.15 GB to 0.8 GB.

## The data, in place

- **Ponui.** The four LINZ tiles (BA33_10000_0403, 0404, 0503, 0504) are in
  `~/uavrt_sim_data/ponui/linz_lidar_dem_1m/`.
  - I downloaded them again from the `nz-elevation` bucket
    (`auckland/auckland-part-2_2024/dem_1m/2193/`).
  - They are byte-identical (`cmp`) to the copies task w1-1 left in its scratch folder.
  - The bucket names them `.tiff`. I saved them as `.tif` so the site file's pattern `*.tif`
    matches.
- **Cumbria.** Michael's six Environment Agency tiles (NY30SW, NY30NW, NY30SE, NY30NE, NY40SW,
  NY40NW) were already in place and read without change.
  - They are 5 by 5 km, 1 m, float32, British National Grid (EPSG:27700).
  - They meet on one grid with no shared posts and no gaps.
  - The `.tif.aux.xml` and `.tif.xml` files next to them do not match `*.tif`.

## How it was checked

New offline tests, on small GeoTIFFs written inside each test:

- **Tiles behave as one source.** A tilted plane in UTM coordinates is cut into six tiles that
  meet without shared posts, like the Environment Agency's, and read through a glob.
  - It is exact (within 1e-7 m) at 400 random points.
  - It is exact at 200 points placed halfway between the last post of one tile and the first of
    the next, along every tile edge.
  - The six files become one grid.
- **A gap falls through.** With one tile missing, every point in the hole, or within one post of
  it, takes the second source's height and name. All other points are exact on the plane. With no
  second source, the hole raises "not covered".
- **Tiles off the grid.** Three tiles in one folder:
  - one on the grid;
  - one shifted half a post east;
  - one in latitude and longitude instead of UTM.

  They form three grids, each exact inside itself. A point between the first two, needing posts
  from both, is not covered.
- **Overlap.** The first file wins where tiles overlap, and the second fills the first's no-data
  hole.
- **No data.** Both ways of marking no data blank their posts:
  - a nodata value (in an integer file);
  - an internal mask (in a float file).

  The test asserts that each file really takes its intended path.
- **Pattern matching nothing.** Both an empty folder (holding only a `.tif.aux.xml`) and a
  missing folder raise `FileNotFoundError`. The message names the folder, the pattern `'*.tif'`
  and the Environment Agency. Both opening calls are checked: `ensure_dem` and `Dem.from_site`.
- **Real site file.** With `$UAVRT_SIM_DATA` pointed at a temporary folder, the Cumbria site
  file's pattern finds six synthetic tiles in `<data>/cumbria-ambleside/ea_lidar_dtm_1m/`.
- **GLO-30 cache.** With a data folder, synthetic GLO-30 tiles placed in `<data folder>/glo30/`
  are found and read, and nothing is written next to the site file. Without one, the folder is
  still `<site folder>/dem/`.

New network tests, which skip when the lidar files are not in place:

- For each site, the real lidar opens through the real site file as one 1 m grid covering the
  reference point.
- It agrees with GLO-30 there within 30 m. That bound catches only gross errors, such as a datum
  shift applied twice (about 50 m at both sites).
- Both ran and passed on this Mac.

Existing tests: all pass unchanged. One new test compares a GLO-30 height at 1e-3 m rather than
1e-9 m, because the GLO-30 mosaic is float32, as the real tiles are. The existing GLO-30 tests
pass at 1e-9 only because `assert_allclose` adds a relative tolerance of 1e-7.

The measurements below were made in scratch scripts, not tests.

## Measurements

All through this module's `Dem`, the real site files and the shared data folder. The datum
conversion to EGM2008 (the height datum every source is converted to) is included.

### Canopy effect at Cumbria

**At Cumbria, GLO-30 is more than 10 m above the lidar's bare ground on 9% of land points, and
more than 5 m above it on 18%.** That is about three quarters of Ponui's effect. Task w1-1 had
only FABDEM (a machine-learning estimate of bare earth) to compare with here, and found 1% and 6%.
FABDEM understated the effect, as that report expected.

Method, the same as task w1-1's:

- a 30 m lattice over the site's bounds;
- land means a lidar height above 45 m, which leaves out Windermere at about 39 m (2 m at Ponui,
  which leaves out the sea);
- a positive difference means GLO-30 is higher.

| Site, comparison | Points | Median | 10th pct | 90th pct | 99th pct | Above 5 m | Above 10 m |
|---|---|---|---|---|---|---|---|
| Cumbria, GLO-30 minus Environment Agency lidar | 42,844 | +0.6 m | -1.4 m | +9.4 m | +17.7 m | 18% | 9% |
| Cumbria, GLO-30 minus FABDEM (task w1-1) | 38,274 | +0.6 m | | +3.4 m | +10.7 m | 6% | 1% |
| Ponui, GLO-30 minus LINZ lidar, through the new mosaic | 26,748 | +1.2 m | -1.8 m | +11.0 m | +18.9 m | 27% | 12% |
| Ponui, GLO-30 minus LINZ lidar (task w1-1, tile by tile) | 25,680 | +1.1 m | | +10.9 m | +19.1 m | 27% | 12% |

The Ponui rows agree within 0.2 m, which checks the mosaic against task w1-1's one-tile-at-a-time
reading. Their point counts differ because task w1-1 trimmed 0.001 degrees inside each tile.

Caveat: the 45 m land rule keeps Rydal Water and any tarns above 45 m. Over water both models
are flat, so this pulls the statistics slightly toward zero. I did not measure by how much.

### Where the lidar ends

**At Cumbria the lidar ends along northing 500,000 m, the six tiles' southern edge.** That line
runs about 870 m south of the site's southern bound, in the last 130 m of the 1 km margin read
around the site. It is not inside the site itself.

- On the line, GLO-30 minus lidar at the last covered points (223 points at 30 m along 8.5 km of
  edge):
  - median +1.3 m;
  - 10th to 90th percentile -0.3 to +10.2 m;
  - 99th percentile +15.6 m;
  - more than 5 m on 25% of points.
- A profile reaching south of that line steps by that much where it switches to GLO-30.
- Elsewhere the lidar covers 99% of the site plus 1 km. Inside its coverage only 5 of 81,787
  lattice points fell in voids, which GLO-30 fills.
- The tiles that would remove this seam are SD39NW, SD39NE and SD49NW, the 5 km squares south of
  NY30SW, NY30SE and NY40SW.

**At Ponui the lidar also ends inside the margin, which task w1-1 could not see measuring one
tile at a time.**

- The four tiles' western edge, easting 1,789,600 m on the New Zealand map grid (NZTM2000),
  crosses land outside the island:
  - longitude 175.119 to 175.127 E;
  - latitude 36.811 to 36.848 S;
  - heights up to about 190 m in GLO-30.
- 2,601 lattice points of land there take GLO-30. None is inside the site's own bounds.
- The step at that edge (96 points): median +4.0 m, 10th to 90th percentile -0.2 to +7.9 m, 99th
  percentile +13.0 m.
- LINZ tiles BA33_10000_0402 and 0502 exist in the bucket (checked by HTTP HEAD) and would cover
  it.

### Opening cost

| Source | Files | Grid read (posts) | Grid memory | Time to open | Process memory after opening |
|---|---|---|---|---|---|
| Ponui, LINZ lidar | 4 | 13,408 by 9,600 | 491 MiB | 0.43 to 0.55 s | 1.02 to 1.06 GB |
| Cumbria, Environment Agency lidar | 6 | 8,677 by 8,638 | 286 MiB | 1.10 to 1.24 s | 0.78 to 0.80 GB |

How these were measured:

- Three runs each, a fresh Python process per run, on this Mac. The PROJ datum grids were
  already on disk.
- Time runs from calling `Dem.from_site` with the lidar alone until it returns.
- Memory is the process's peak resident size (`ru_maxrss`), from 55 MiB before opening. The
  current resident size measured by `ps` after opening was the same, so the memory is held, not
  only a peak.
- Most of Ponui's grid is sea (no data): the lidar covers 34% of the area read.
- The Python-side peak while opening (traced with `tracemalloc`) was 501 MiB at Cumbria and
  803 MiB at Ponui. That was measured before the last change, which removed one more copy. The
  rest of the process memory is outside numpy: GDAL's decoding buffers, or memory the allocator
  keeps after freeing it. I did not establish which.
- Making GDAL's block cache small (`GDAL_CACHEMAX` 16 MB) changed nothing.

## For the coordinator

1. **Packages:** none added.
2. **The contract could state the tiling rules.** `docs/INTERFACES.md` section 7 says a path may
   be a glob pattern. It does not say any of the following, and I suggest adding them:
   - files are taken in order of path;
   - files on one grid are mosaicked, and the first file's posts win where they overlap;
   - files off that grid are looked up in turn.
3. **Pattern and file extension.** LINZ publishes `.tiff` and the Ponui site file's pattern is
   `*.tif`, so I renamed the files on saving. Anyone fetching more LINZ tiles must do the same.
   Another option is a Ponui pattern of `*.tiff`. Do not widen the pattern to `*.tif*`: in the
   Environment Agency folder that would also match the `.tif.aux.xml` and `.tif.xml` sidecar
   files, which are not rasters.
4. **Seams in the margin at both sites** ("Where the lidar ends" above). Neither is inside a
   site's own bounds. They matter only for profile points more than about 870 m (Cumbria) or
   about 270 m (Ponui, west of its bounds) beyond the bounds. Cumbria needs three more Environment Agency
   tiles and Ponui two more LINZ tiles. At Ponui, adding them is a site-file and data decision,
   so I did not fetch them. The Ponui site file's comment lists four tiles.
5. **Memory is about 0.8 to 1 GB per lidar source per process.** That is fine for one process.
   If later waves run many processes in parallel, for maps for example, reading on demand or
   trimming all-no-data edges would be the change. Ponui's grid is two-thirds sea.
6. **Tests reach into private names.** The new tests use `terrain._file_paths`,
   `terrain._glo30_folder` and `Dem._sources[0].parts`. That is the same practice as the existing
   tests' use of `_glo30_tiles_needed`. No public names were added.
7. **Old cache folders.** `sites/*/dem/` is no longer used by real sites, though `.gitignore`
   still lists it. Tests building a site by hand still write there, inside their temporary
   folders. The main checkout has no such folders, so nothing needs deleting.

## For Michael

1. **Cumbria lidar: read, nothing to do.** Your six tiles are in the right place and open
   cleanly.
   - Optional: to remove the seam 870 m south of the site, also fetch SD39NW, SD39NE and SD49NW
     ("LIDAR Composite DTM 1m", https://environment.data.gov.uk/survey) into the same folder. The
     pattern picks them up with no other change.
2. **Ponui lidar: in place.** The four tiles are in `~/uavrt_sim_data/ponui/linz_lidar_dem_1m/`.
3. **GLO-30 tiles for both sites are now cached** in `~/uavrt_sim_data/<site>/glo30/`: 45 MB for
   Cumbria and 11 MB for Ponui, downloaded once by these measurements.
