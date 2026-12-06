# w2-1-signal-volumes: signal volumes, cross-sections, offline prefetch and map export

**Status:** Done. **Date:** 2026-12-06. **Branch:** w2-1-signal-volumes.
**Commit:** 7e31087 (the code; this report is the commit after it). **Pull request:**
https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/16 (draft).

## What was built

`uavrt-sim volume`, `section`, `prefetch` and `export` work, and real volumes for Cumbria and
Ponui each take about 12 to 14 s on this Mac with 12 processes. Every value is one call to the
link model (`link.Link.received_power`, the coordinator's function that combines terrain, both
propagation models and the drone antenna); nothing in this task touches the physics.

Files, all new:

- `uavrt_sim/maps/volume.py`: the grid, the parallel evaluation and the section line.
- `uavrt_sim/maps/prefetch.py`: downloads, then the offline check.
- `uavrt_sim/maps/export.py`: GeoTIFF and KMZ, with a small PNG writer and a 5 by 7 pixel font
  for the legend, because no image package is allowed.
- `uavrt_sim/maps/provenance.py`: the file attributes the contract asks for.
- `uavrt_sim/maps/cli.py`: the four subcommands, dispatched by `uavrt_sim/cli.py`.
- `scenarios/cumbria-validation.yaml` and `scenarios/ponui-planning.yaml`, every guessed number
  marked GUESS in a comment.
- `tests/test_maps_volume.py` (18 tests) and `tests/test_maps_prefetch.py` (3 tests).

How the pieces behave:

- **Grid.** East and north positions are whole multiples of the spacing from the site's reference
  point, so every volume of a site lines up. Each tag is computed over its own square (the
  extent, 2 km by default) centered on it. All tags share one grid, so a grid point outside a
  tag's square is NaN for that tag. At Cumbria the two tags are 100 m apart, which leaves 572
  NaN columns per tag and height at the edges.
- **Heights.** The drone antenna's height above the ground below it, as the contract says. The
  drone's own height above sea level passed to the link model is ground + height + the antenna's
  4.6 m drop, because the link model subtracts the drop itself.
- **Failures.** A point the link model cannot evaluate raises `ValueError` there; it becomes NaN,
  is counted in the file's `points_not_evaluated` attribute with the first few reasons, and the
  run continues.
- **-inf** (the hanging dipole's null straight down, contract section 6 rule 8) is kept as -inf
  in the NetCDF file and written as nodata in GeoTIFFs, with the count in the GeoTIFF's metadata.
- **Parallel.** `concurrent.futures.ProcessPoolExecutor` over rows of the grid. Each worker opens
  the elevation data once. Default: every core but two (12 here).
- **GeoTIFF projection.** The orthographic projection on the WGS84 ellipsoid centered on the
  reference point, whose x and y are the grid's east and north. Checked against
  `geometry.enu_to_geodetic`: 0.7 mm apart at 3 km. So each GeoTIFF is the volume's own grid,
  with no resampling. The NetCDF file carries the same projection as a CF `crs` variable, so
  QGIS can place it.
- **KMZ.** Tags as placemarks; one folder per tag holding one overlay per height, set so only one
  height shows at a time; a legend in dBm on screen. Google Earth needs latitude-longitude
  rectangles, so the KMZ images (only) are resampled to WGS84 by nearest neighbor.

## Measurements

All on this Mac (14 cores, 10 of them performance cores, 38 GB of memory).

**Time per link evaluation, one process,** 200 random points per region around the first tag at
heights of 10 to 120 m:

| Region | Cumbria | Ponui |
|---|---|---|
| Near, under 250 m (two-ray model only) | 0.24 ms | 0.25 ms |
| Blend band, 250 to 500 m (both models) | 0.79 ms | 0.79 ms |
| Far, 500 to 1400 m (terrain model) | 0.82 ms | 0.79 ms |

**Default volume** (2 km square, 25 m spacing, 7 heights, 2 tags: 89,600 evaluations), Cumbria:

| Processes | Wall clock | Per evaluation |
|---|---|---|
| 1 | 71.9 s | 0.80 ms |
| 6 | 14.6 s | 0.16 ms |
| 12 | 11.3 s | 0.13 ms |

Ponui with 12 processes: 13.7 s. The 1-process and 12-process Cumbria volumes are bit-identical
(compared with `numpy.array_equal`). Memory: about 0.6 GB per process at Cumbria and 1.5 GB at
Ponui, because the elevation code reads the whole site (Ponui's 1 m lidar for the whole island)
in every process.

**Defaults.** I recommend keeping them. 25 m spacing is finer than the 31 m spacing the far
model's profiles use (item 2 under "For the coordinator"). The one place it is too coarse is
within about 50 m of a tag, where the antenna's null makes neighbors differ by up to 15 dB; a
section at 5 m covers that.

## What the volumes look like

Both volumes complete with no point failing (`points_not_evaluated` 0). I rendered every height
of both tags as images, plus the ground, the far-minus-near difference and the blend weight, and
looked at them. The overall shape is what I expected: a bright disc around each tag that widens
with height, shadows behind ridges in the far region, and a small dark dot straight above each
tag at the greater heights (the antenna's null). Values run from about -57 dBm (Ponui vertical
tag, 10 m up, beside it) down to -192 dBm. No NaN regions besides the squares' edges; every
grid point at both sites took its ground from the 1 m lidar.

Two things look odd, and both come from the models, not the volume code:

1. **Dark wedges inside 250 m at low heights.** At 10 m above the ground, the drone antenna is
   below the tag's ground plane in 125 of 312 grid cells within 250 m of Cumbria tag A, 189 of
   316 for tag B, and 131 of 314 for the Ponui tag. The link model then evaluates the two-ray
   model with the antenna at height 0 (contract section 6, rule 6), which gives a huge loss.
   Neighboring cells differ by up to 52 dB (Cumbria tag A, 47 m from the tag) and 59 dB (Ponui
   horizontal tag). At 30 m the count drops to 0 to 21 cells, and at 60 m to none. On sloping
   ground, low-altitude volumes near the tag are not trustworthy until rule 6 changes.
2. **The two models disagree in the blend band (250 to 500 m).** Far loss minus near loss there,
   median and 5th to 95th percentile, at 60 m up:

   | Tag | Median | 5 to 95% |
   |---|---|---|
   | Cumbria A | 23.5 dB | 7.7 to 32.1 dB |
   | Cumbria B | 18.4 dB | 11.5 to 27.0 dB |
   | Ponui vertical | 9.6 dB | -4.1 to 24.8 dB |
   | Ponui horizontal | 9.0 dB | -5.1 to 25.6 dB |

   The blend turns that into a steep fall of signal across the band: steps of up to 33 to 42 dB
   between 25 m neighbors at 30 m up, near 300 m from the Cumbria tags. DESIGN.md section 8
   warns that the blend hides exactly this disagreement. The Cumbria comparison (task w2-2)
   should test whether the measured signal falls this fast between 250 and 500 m.

**A rough check against the Cumbria flights,** not a validation: the predicted maximum at 60 m
up is -96 dBm for both tags with the guessed EIRP of -20 dBm. The measured maximum pulse power at
200 ft (about 61 m above take-off) is -95 dBm for tag A and -76 dBm for tag B, from
`snr_db + noise_dbm_per_hz + 15.2 dB` in `validation/cumbria/pulses.csv`, the approximate
conversion in task w1-5's report. Tag A matches by chance (its EIRP is a guess); tag B is 20 dB
stronger than predicted, the same per-tag difference task w1-5 reported.

## Shortcuts that would make volumes faster without changing results

None implemented: all of them are in the coordinator's code. Estimates come from profiling 200
far-region evaluations at Cumbria with `cProfile`.

1. **Compute the drone antenna's axes once per attitude.** The link model rebuilds them 7 times
   per evaluation, and a volume uses one attitude. About 14% of a far evaluation.
2. **Reuse the two-ray value already computed.** For a tag below 1 m, `Link._far` calls the
   two-ray model at the tag's real height again for the height correction, though
   `received_power` has just computed the same value. One of three two-ray calls: about 13%.
3. **One terrain profile per column, not per height.** The profile under a column is the same for
   all 7 heights. About 10% of a far evaluation, saved 6 times in 7.
4. **Evaluate the two-ray model for all heights at once.** It accepts arrays; per-point Python
   overhead dominates the near region (0.24 ms). Probably 3 to 5 times faster for near points,
   which are only 5% of a default volume. Needs an array version of `received_power`.
5. **Skip parsing the terrain model's notes** (`terrain_model._parse_reference_log`) when a map
   does not keep them: about 5%.
6. **Open elevation data only for the volume's area.** Would not speed up a run, but would cut
   Ponui's 1.5 GB per process to roughly a tenth, allowing all 14 cores.

Items 1 to 3 together would cut a far evaluation by roughly a third: a default volume from 11 s
to about 8 s with 12 processes.

## How it was checked

Offline tests, all on a synthetic site: a GeoTIFF built in the test with a 60 m hill and no data
east of one longitude. Its tag `t-off` sits off the grid, and `t-ref` sits on the reference point
so a grid point is straight above it.

- **Contract:** the volume and section pass `signal_files.validate_volume` and `validate_section`
  and survive `write` then `read` unchanged, with the scenario and site texts in their
  attributes.
- **Direct link calls:** a near point, a blend-band point and a far point, at both heights, are
  exactly equal (`==`) to `Link.received_power` called directly; so are the components. The
  same holds for three section points at 50, 350 and 650 m.
- **Section:** point spacing is at most 5 m, and the first point is -inf (the null straight above
  the tag).
- **Ground and positions:** ground and the latitude and longitude of grid points match the
  elevation data and `geometry.enu_to_geodetic`.
- **No elevation data:** volume and section points there are NaN, with source index -1. The run
  completes, `points_not_evaluated` is above zero, and every other point in the tag's square is
  evaluated. The point straight above `t-ref` is -inf at every height.
- **Parallel:** a 2-process volume equals the serial one exactly.
- **Offline:** prefetch with a stand-in downloader that writes a GLO-30-shaped tile and counts
  calls. Prefetch fetches the tile list and the tile once, and a second prefetch fetches
  nothing. Then socket connections, `create_connection` and name lookups are monkeypatched to
  fail and downloads to raise, and a volume still runs with no failed points. A separate test
  shows `prefetch.offline()` really blocks a socket connection, `urllib` and the terrain
  module's real downloader.
- **GeoTIFF:** for each tag, the tag's latitude and longitude, projected into the file's map
  projection, fall in the cell of the grid point nearest the tag. That cell's center converts
  back to the grid point's latitude and longitude within 1e-8 degrees, and every cell equals
  the volume (north up), with -inf written as nodata.
- **KMZ:** it opens as a zip whose first entry is `doc.kml`. That parses as KML 2.2 with both
  tags at their coordinates and one overlay per tag and height, and every image it names is a
  PNG in the archive.
- **Command line:** `--help` runs for all four subcommands through `uavrt_sim/cli.py`, and
  `volume`, `section` and `export` run end to end, writing to `data_dir()/runs/<scenario>/<UTC time>/`.

Run on this Mac, not by tests:

- `uavrt-sim prefetch` passed its offline check for `scenarios/cumbria-validation.yaml` (with a
  link evaluation) and `sites/ponui/site.yaml`. Nothing new was downloaded then: Graythwaite's
  GLO-30 tiles had been fetched minutes earlier by the first `Link` I built. So the reporting of
  fetched files was tested only with the stand-in downloader.
- I opened a KMZ's legend and one overlay as images, but not the KMZ in Google Earth, nor the
  GeoTIFFs in QGIS.

Full offline suite: 491 passed (`python -m pytest -m "not network"`), including the contract
test.

## For the coordinator

1. **The contract does not say what `elevation_sources` holds.** I wrote the names of the sources
   in effect, comma-separated in priority order (`ea_lidar_dtm_1m,glo30`), which
   `elevation_source_index` indexes from 0, with -1 where no source covers. The index variable
   also carries CF `flag_values` and `flag_meanings`, and `elevation_source_details` gives each
   source's type, datum, surface kind and path. Task w2-3 should read it the same way; section 7
   could say so.
2. **The far model samples 1 m lidar every 31 m.** `Link._far` sets the profile spacing from
   `Dem.resolution_m`, which is the coarsest chosen source (GLO-30, 30.9 m at both sites), even
   when every profile point comes from the 1 m lidar. Profiles had 14 points at 400 m and 47 at
   1400 m. Ridges narrower than about 30 m can be missed. A spacing from the sources actually
   under the path would fix it, at some cost in speed.
3. **Contract section 6, rule 6** (antenna below the tag's ground plane, two-ray at height 0)
   makes up to 60% of cells within 250 m unusable at 10 m above the ground on sloping sites,
   with 50 dB steps (numbers above).
4. **The far and near models differ by a median 9 to 24 dB in the blend band** at 60 m (table
   above).
5. **Speedups** 1 to 3 in the list above are in `link.py` and would cut volume time by about a
   third with identical results.
6. **Volume extras beyond the contract,** in case they should be added to it: `crs` (the grid's
   map projection), `tag_frequency_hz` and `tag_eirp_dbm` per tag, and the attributes
   `grid_spacing_m`, `extent_m`, `link_evaluations`, `points_not_evaluated` and
   `points_not_evaluated_reasons`, plus the attitude as three numbers.
7. **Packages:** none added.

## For Michael

1. **The Cumbria tags' power, make and the direction their whips lay** are not recorded, so EIRP
   (-20 dBm), the 10 dB polarization loss and a 5 cm height are guesses in
   `scenarios/cumbria-validation.yaml`. Tag B measured about 20 dB stronger than predicted with
   that guess. Anything you remember about the tags would replace a guess.
2. **The Ponui tag position** is a made-up inland point on the island, and the kiwi tag's
   frequency, power and heights are guesses. Give me a real burrow or roost position and tag
   model when you have them, and the planning volume can be rerun in 15 s.
3. **Volumes from this run** are in `~/uavrt_sim_data/runs/` (Cumbria with an `export/` folder
   holding GeoTIFFs and `cumbria-validation.kmz`); not committed. Opening the KMZ in Google
   Earth is the one check I could not do.
