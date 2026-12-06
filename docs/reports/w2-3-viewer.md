# w2-3-viewer: offline browser viewer and paper figures

**Status:** Done. **Date:** 2026-12-06. **Branch:** w2-3-viewer.
**Commit:** f1caa92 (the code; this report and the screenshots are the commits after it).
**Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/17 (draft).

## What was built

`uavrt-sim view <volume.nc>` writes one HTML file that opens in a browser with no internet. A
default volume (two tags, 81 by 81 points, 7 heights) with a cross-section and 3,464 pulses gives
a 5.8 MB page. The page holds plotly.js (from the plotly Python package), the data and the
viewer's script, all inline. It also carries a Content-Security-Policy, a browser rule that
refuses every network request, so even code inside plotly.js that knows a web address cannot
fetch it.

The page has four tabs:

- **Map and slices.** An overhead map of received power over shaded relief computed from the
  stored ground heights, with ground contours and the tags marked. A height slider works in
  three references: above the ground below the drone (the stored levels, the default), above a
  chosen tag, and above sea level. The last two interpolate each column within its computed band
  and are blank outside it. Beside the map are three vertical slices, height above sea level
  against east, against north, and along a line drawn on the map, each with the ground filled in
  underneath and the map's current height drawn as a dashed line. Clicking the map moves the
  east and north slices.
- **3D.** The ground surface, one to three surfaces of equal power at levels the user sets, the
  tags, and the pulses at their logged heights. Heights are above sea level, with a selectable
  vertical exaggeration.
- **Cross-sections.** From each `--section` file: power against distance for every height, then,
  as checkboxes, the near and far model losses, the blend weight and the antenna gain when the
  file has them. Under them the terrain, the clutter, the drone's path, and the straight line
  from the tag to the drone at a point the user picks by clicking a curve. A note says whether
  that line is clear or which obstacle blocks it first.
- **About this file.** Every attribute of each file, and the scenario and site files' full text.

Controls that apply across the tabs:

- **Tags.** One tag, or the strongest of all tags at each point.
- **Threshold.** "Shade where heard" marks power at or above a set level, labeled "dBm at the
  receiver input", on the map, the slices and the 3D view.
- **Pulses.** With `--pulses`, measured pulses in the layout of `validation/cumbria/pulses.csv`
  appear on the map and in 3D. The track is drawn per flight, and pulses are colored by signal
  density (SNR plus the logged noise density, dBm/Hz) or by SNR. They can be filtered by flight
  and by tag.
- **Difference.** With `--compare`, a second volume on the same grid. The page then shows the
  second minus the first on a diverging scale centered on 0 dB, and it refuses, with a message
  naming what differs, if the grids do not match.
- **Synthetic warning.** A synthetic file gets a large red "SYNTHETIC" banner and a line in
  the About tab.

`uavrt-sim figures <file>... --out <folder>` writes PNG and PDF: an overhead map and east and
north vertical slices for a volume, and a two-panel cross-section with terrain for a section.
The figures use the same color scales and default color ranges as the page; the page's color
scales are sampled from the same matplotlib colormaps. Synthetic files get a "SYNTHETIC"
watermark.

Color scales, all readable with the common color vision deficiencies:

- viridis for power;
- ColorBrewer RdBu, reversed so red is stronger, for differences;
- plasma for measured pulses;
- the Okabe and Ito palette for lines that stand for categories, such as heights and flights.

Files: `uavrt_sim/viz/` (`core.py` for the shared computations, `page.py`, `figures.py`,
`cli.py`, and the page's `viewer.html`, `viewer.js`, `viewer.css`), `tests/test_viz_*.py`,
`tests/data/viz/`. Screenshots are in `docs/reports/w2-3-viewer/`.

Choices the brief left open, made so they are visible:

1. **"Above the tag"** means above the tag itself, its ground height plus its height above
   ground. In "strongest of all tags" mode the user picks which tag the height is measured from.
2. **Difference with different ground.** Two volumes count as on the same grid when east,
   north, stored heights, tag ids and site reference point match. Ground heights may differ,
   since comparing GLO-30 against lidar is one reason to difference volumes. Each file is
   interpolated in its own columns, then subtracted.
3. **Missing values in 3D.** Outside the computed band there is no value. For power, the 3D view
   fills it with a value below every level, so a strong region that reaches the band's edge is
   closed off there. For a difference it fills with 0 dB, so only regions that really differ
   are closed off. The page says this under the 3D view.
4. **Pulse positions** are placed on the grid by a quadratic least-squares fit from the file's own
   `lat_deg` and `lon_deg` grids to east and north, so they land where the computing code put
   the grid, whatever projection it used. On the synthetic volume the fit's largest miss is
   under a nanometer.
5. **Measured pulses are colored by signal density in dBm/Hz**, not converted to the predicted
   power in dBm. The w1-5 README calls the one-bin conversion (about +15.2 dB) approximate, so
   the page shows the two on separate scales and says that they differ in unit.

## How it was checked

Offline tests, all passing (492 in the whole suite, including the interface contract test):

- `tests/test_viz_columns.py`:
  - **Column interpolation.** A column whose power is linear in height above sea level comes
    back exactly within the band (to 1e-12 dB on a float64 column, and to float32 rounding,
    1e-4 dB, on a volume). Every point outside the band is NaN, with more than 500 points
    checked each way.
  - **Other height checks.** "Above the tag" equals "above sea level" shifted by the tag's
    height, stored levels come back unchanged, and vertical slices obey the same linear check.
  - **Shaded relief.** Flat ground gives the sine of the sun's altitude, and a tilted plane
    gives the exact dot product of its normal and the direction to the light.
  - **Pulse placement.** The latitude-longitude fit puts the tags at their stored east and
    north positions within 1 cm.
  - **Grid comparison.** It accepts a different ground and rejects a different east grid,
    different heights, or a 5 m shift.
- `tests/test_viz_page.py`:
  - **No network references.** `uavrt-sim view` on a synthetic volume writes exactly one HTML
    file. Parsed as HTML, no script, link, img or other tag has an `http://`, `https://` or
    `//` source, every script is inline, and outside the scripts no `src=` and no address
    appears at all. The page carries the policy `default-src 'none'`.
  - **Data and safety.** The embedded data decode back to the file's values, NaN included.
    Text in a file such as `</script>` cannot break out of the data element.
  - **Size and refusals.** The default-size page is under 25 MB. The difference view refuses
    mismatched grids, both in Python and from the command (exit code 2, a message, no file
    written).
  - **Pulse reading.** The w1-5 pulse layout is read, and signal density equals `snr_db` plus
    `noise_dbm_per_hz` on a sample of real rows.
- `tests/test_viz_figures.py`: figures are written, as valid PNG and PDF, for a synthetic volume
  and section, and for one tag at a chosen height.
- `tests/test_viz_js.py`: the page's JavaScript `columnInterp`, run under node, matches the
  Python `column_interp` on 200 random columns (over 400 points inside their bands, the rest
  outside), so the page's slices and the tested Python agree. Skipped where node is not
  installed. It ran, not skipped, in both GitHub checks on this pull request (Python 3.10 and
  3.12: 492 passed, none skipped).

In a browser, by me, in Chrome through Claude in Chrome. The extension will not open `file://`
pages, so the pages were served from a local server on 127.0.0.1. Each view was checked by
screenshot:

- **Map and slices.** The overhead map in all three height references. A map click moves the
  slices. A line drawn with the button and a drag gives the third slice, with the tag on it
  marked. Threshold shading worked; above sea level at 190 m the hill top is correctly blank,
  since that height is below its computed band.
- **3D.** It drew in power and in difference mode. The difference mode check found and fixed
  two bugs: wrong initial levels, and surfaces wrapping the whole band.
- **Cross-section.** All three components were shown, and clicking a curve moved the line of
  sight.
- **About tab and pulses.** The About tab showed the provenance. The synthetic pulses showed
  on the map, and the real Cumbria pulses on a synthetic volume moved to Graythwaite: the survey
  pattern appears and starts at the recorded launch point, about 105 m west and 102 m north of
  the reference I chose, which matches a hand calculation.
- **Difference.** The +4 dB and −2 dB bumps I added to the second synthetic volume appear red
  and blue.
- **Network and console.** The browser's network log showed only the page itself and inline
  `data:` images. There were no console errors.

Opened from disk (`file://`) with headless Chrome, GPU off: the page draws. That run showed the
map depended on WebGL for the pulses; I switched them to ordinary SVG, and the map now draws
without WebGL. Only the 3D view needs WebGL.

Size and speed, on this Mac, for the default volume page (5.8 MB):

| What | Measured |
|---|---|
| Page fully loaded (navigation timing, two loads) | 0.6 s and 2.0 s |
| Map and three slices redrawn after a control change (mean of 5) | 45 to 86 ms |
| 3D view computed and drawn (315,000 points, three runs) | 1.2 to 2.1 s |
| Building the page in Python | 0.2 to 2 s |

Not checked:

- **No real volume yet.** Task w2-1 is producing them in parallel, so only synthetic files
  were viewed.
- **Other browsers.** I did not try Safari or Firefox.
- **No hands-on `file://` session.** The `file://` check was a headless screenshot, not
  someone clicking through the page.
- **3D speed scales with the grid.** It goes with the number of points: the page thins the
  horizontal grid to at most 90 by 90 and uses 48 heights, but a much larger volume would be
  slower and was not tried.
- **Real volumes may be larger.** Python decides the page size and warns above 25 MB, but a
  volume much larger than the default (hundreds of points a side, many tags) was not tried.

## For the coordinator

1. **Packages added to `pyproject.toml`:** `plotly>=5.18` and `matplotlib>=3.7`, both
   pre-approved in the brief. Installed here: plotly 7.2.0, matplotlib 3.11.2.
2. **Package data.** The page's template, script and style sheet (`viewer.html`, `viewer.js`,
   `viewer.css`) are not Python files. Editable installs, which CI uses, find them. A built
   wheel would leave them out unless `pyproject.toml` gets
   `[tool.setuptools.package-data] uavrt_sim = ["viz/*.html", "viz/*.js", "viz/*.css"]`.
   That file is outside what I may edit.
3. **Section files do not say where the tag is.** The section layout carries `tag_id` and the
   line's ends but not the tag's position or height. For the line of sight the page takes the
   section point nearest the volume's tag of that id, or the start of the line at ground level
   if the volume has no such tag, and says which it did. Suggest adding `tag_along_m` and
   `tag_height_agl_m` (or the tag's latitude and longitude) as section attributes.
4. **Drone heights for measured pulses.** The 3D view plots pulses at `drone_amsl_m` as logged,
   which is GPS height. The contract's gap 3 decision for comparisons (ground at take-off from
   the elevation model, plus the antenna's height on the landed drone, plus the height above
   take-off) would move them about 5 m. `pulses.csv` does not carry the antenna height, so I did
   not apply it. Say if the viewer should.
5. **"Above the tag"** is not defined in the contract. I took it to mean above the tag's own
   position (its ground plus its height above ground). Worth one line in section 7 so task w2-1's
   export uses the same meaning if it offers this reference.
6. **Screenshots** for the pull request are in `docs/reports/w2-3-viewer/`, next to this report.
   The brief does not name that folder; it was the only way to attach images to the pull request.
   Delete them after review if unwanted.
7. **Test data:** `tests/data/viz/pulses_sample.csv` is 9 rows cut from
   `validation/cumbria/pulses.csv`, with a `SOURCE.md`.
8. **Not shown yet:** the per-point components in a volume (near and far loss, blend weight,
   antenna gain) appear only in cross-sections, not on the volume's maps. The brief asked for
   them in cross-sections only; adding them as map fields would be quick.

## For Michael

1. Open one page from Finder once on your own Mac, to confirm the offline case by hand. Build a
   page from a synthetic volume like this:
   `python -c "from uavrt_sim.io import signal_files as s; s.write(s.synthetic_volume(), 'v.nc'); s.write(s.synthetic_section(), 's.nc')"`
   then `uavrt-sim view v.nc --section s.nc --pulses validation/cumbria/pulses.csv`, and open
   `v.html`. The Cumbria pulses will lie off this synthetic grid, which sits elsewhere. The
   page will say how many fall on it.
