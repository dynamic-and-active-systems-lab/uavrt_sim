---
description: "Task w2-4: add the 2025-11-21 range test and long-range flight to the Cumbria dataset"
---

You are task w2-4 (task id `w2-4-cumbria-range-flights`) in `~/Developer/uavrt_sim`. Before anything else,
make your own worktree and branch, `w2-4-cumbria-range-flights`, as `CLAUDE.md` describes under "Your
branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `validation/cumbria/README.md`: the dataset you are extending, how it was built, and why these two
   flights were left out ("Which flights, and why").
3. `docs/reports/w1-5-cumbria-dataset.md` and `docs/reports/w2-2-cumbria-comparison.md`: what the
   first build found, and what the comparison needed from the data.
4. `docs/INTERFACES.md` sections 1, 2 and 9 (gap 3, drone height).
5. `~/Developer/uavrt/uavrt_postflight/CLAUDE.md`: the hazards in TagTracker's pulse logs.
6. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and README.

## What this task is

The Cumbria dataset holds the three survey flights of 2025-11-21 over tags A and B, all within
about 650 m of the tags. Two more flights that day used the same tags, further away. Michael
says both can be used:

- **`Pulse-2025-11-21-09-35-00-804`**: a straight distance against signal strength test, from a
  different launch point.
- **`Pulse-2025-11-21-15-32-45-768`**: a flight many kilometers away, from a third launch point.

These are the only measurements of the tags beyond 650 m, which is where the terrain model
(ITU-R P.1812) does most of the work. This task adds them to the dataset. It builds no models
and runs no comparison.

**You own** (besides your report, `docs/reports/w2-4-cumbria-range-flights.md`): everything under
`validation/cumbria/` **except** `validation/cumbria/comparison/` and `validation/cumbria/report/`,
which belong to other work. Do not copy raw flight logs into the repository.

**Pre-approved packages:** those already in `validation/cumbria/requirements.txt`.

## Build

1. **Extend the build** (`scripts/config.py`, `scripts/build_dataset.py`) so it also produces the
   two flights, with the same columns and the same rules as the first three. Give each a
   descriptive flight id, such as `cumbria-2025-11-21-range-line` and
   `cumbria-2025-11-21-long-range`.
2. **The first three flights must not change.** Every existing row of `pulses.csv`,
   `secondary_detector_pulses.csv` and `unconfirmed_pulses.csv` must come out byte for byte the
   same, with the new flights' rows after them, and `build_dataset.py --check` must still pass.
   Add a column only if the new flights need it, and say why in the README.
3. **`flights.yaml`**: add both flights with their take-off points. Also fix the file so it parses
   as YAML: task w2-2 found it invalid at line 29, a string that needs quoting.
4. **`tracks.csv`** (new): each flight's drone position, heights and attitude from the PX4 log
   at 1 Hz, for all five flights, so that later work can tell where pulses were expected but
   not heard. At long range many pulses will be missed, and the pulses heard are biased toward
   the strong ones; the track is what makes that bias measurable. Same column names and units as
   `pulses.csv` where they overlap.
5. **README**: update "Which flights, and why", the flight table, and "What is missing".

## Things to find out and report

- **What each flight did.** Use the notebook (the scan named in the README, the entries before and
  after the survey flights), the logs and the track. For the range test: was it flown at one
  height, along one line, toward or away from which tag? For the long-range flight: where,
  how high, and how far from each tag. Quote the notebook entries.
- **Receiver and antenna settings.** For each of the five flights, the receiver gain and any change
  of antenna, cable or receiver between flights. The comparison fits one constant offset per
  tag; if a setting changed, the offset has to be fitted separately for each setting, so this
  matters.
- **Pulses heard against distance** for each flight and tag: the farthest pulse heard, and the
  share of the tag's pulses heard in distance bands, from the track and the tag's pulse interval
  (`tags.yaml`).
- **Elevation coverage.** The tags, the launch points and every track position, as a latitude and
  longitude bounding box per flight, and the names of the Environment Agency 1 m lidar tiles
  (Ordnance Survey 5 km quarter tiles, as in `sites/cumbria-graythwaite/site.yaml`, such as
  `SD39ne`) that the straight lines from each tag to every track position cross. The coordinator
  will download the tiles and extend the site; do not edit `sites/`.
- **Receiver saturation** on the range test's closest points, as in the first build.

## Done when

`build_dataset.py --check` re-creates every file byte for byte, the first three flights' rows are
unchanged, the README is updated, and the report answers the questions above.

## Report

Write `docs/reports/w2-4-cumbria-range-flights.md` in the format in `docs/reports/README.md`, then commit,
push and open a draft pull request as `CLAUDE.md` describes under "Finishing". Put the tile list and
bounding boxes under "For the coordinator". Put anything only Michael can answer under "For Michael".

## Out of scope

Any comparison with predictions, any model code, `sites/`, and anything outside
`validation/cumbria/` other than your report.
