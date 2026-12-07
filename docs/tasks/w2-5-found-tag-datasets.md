---
description: "Task w2-5: validation datasets from three found tags (two Ponui kiwi, one dropped Cumbria tag)"
---

You are task w2-5 (task id `w2-5-found-tag-datasets`) in `~/Developer/uavrt_sim`. Before anything else,
make your own worktree and branch, `w2-5-found-tag-datasets`, as `CLAUDE.md` describes under "Your branch
and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `validation/cumbria/README.md`, `validation/cumbria/scripts/` and `docs/reports/w2-4-cumbria-range-flights.md`:
   the Cumbria dataset, which is the pattern for this task: the same files, columns, units and rules.
3. `docs/INTERFACES.md` sections 1, 2 and 9 (gap 3, drone height).
4. `~/Developer/uavrt/uavrt_postflight/CLAUDE.md`: the hazards in TagTracker's pulse logs.
5. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and READMEs.

## What this task is

The Cumbria surveys were flown over tags whose positions were known in advance. Three more data sets
have a tag that was searched for with the drone and then **found on the ground**, so its true
position is known afterwards. They are at other places, in other vegetation, and one is on a steep
slope, which the Cumbria data lacks. This task turns them into validation datasets. It builds no
models and runs no comparison.

The raw data is in Michael's OneDrive. Read it there; do not copy raw logs into the repository.
`FLIGHT_TESTING_DATA` below is
`~/Library/CloudStorage/OneDrive-NorthernArizonaUniversity/FLIGHT_TESTING_DATA`.

1. **Ponui, day 5, kiwi under a bush** (`FLIGHT_TESTING_DATA/2025-03-20-Ponui-Day5-Thur`).
   - Leave out `Pulse-2025-03-19-20-43-41-207` entirely.
   - The first flight after it showed a maximum, but the bird was not found there; Michael
     thinks it moved. Keep that flight in the dataset, marked as one where the tag's position is
     not known (it is still useful for testing an estimator), and do not give it the found
     position.
   - The two flights after that showed the bird further west, and it was found under a bush, not
     in a burrow. Those two are the validation flights.
2. **Ponui, day 8, kiwi in a burrow** (`FLIGHT_TESTING_DATA/2025-03-23-Ponui-Day8-Sun`): three flights.
3. **Cumbria, a dropped tag** (`FLIGHT_TESTING_DATA/2025-11-20-Cumbria-Day4-Thur/HERELINK_LOGS/01-Pulse-2025-11-20-11-19-23-114.csv`):
   a collar tag that had fallen off an animal, searched for with the drone and found on the ground on a
   steep slope. Find the flight's other logs (PX4 log, Pi logs) in the same day's folder.

**Found positions** are in the field notes:
- Ponui: `FLIGHT_TESTING_DATA/2025-03-NZ-Notebook Record/New Zealand Field Notebook Record.pdf`;
- Cumbria: the notebook named in `validation/cumbria/README.md`, the entry for 2025-11-20.

Quote each entry you use, and record how each position was measured (phone, handheld GPS, watch,
picked on a map) and when, relative to the flights.

**You own** (besides your report, `docs/reports/w2-5-found-tag-datasets.md`): two new folders,
`validation/ponui/` and `validation/cumbria-dropped-tag/`. You may import from
`validation/cumbria/scripts/` but not change it; if shared code needs to change, copy what you need
and say so under "For the coordinator".

**Pre-approved packages:** those already in `validation/cumbria/requirements.txt`.

## Build

For each of the two new folders, the same structure as `validation/cumbria/`:

- `pulses.csv`, `secondary_detector_pulses.csv`, `unconfirmed_pulses.csv`: same columns and units
  as Cumbria's; a column more only where these flights need it, explained in the README;
- `tracks.csv`: the drone at 1 Hz for every flight, as task w2-4 made for Cumbria;
- `flights.yaml`: each flight with its take-off point and a `kind` (`search` for these), and a
  field saying whether the tag's position is known during that flight (`false` for Ponui day 5's
  first flight);
- `tags.yaml`: each tag's frequency, pulse interval, found position, how and when it was recorded,
  and what it was under (bush, burrow, open slope);
- `scripts/` with a build that re-creates every file, and `--check`, as in Cumbria;
- `README.md`: the flights, what was found, the rules applied, and what is missing.

## Things to find out and report

- **Radio and antenna setup** for every flight: receiver, gain, detector settings, antenna and hang
  length. Michael expects the Ponui radio setup to differ from Cumbria's (much weaker signal). The
  comparison fits one offset per setup, so list exactly where setups differ. A different antenna
  or hang length matters more than a different gain, because it changes the pattern, not just the
  level.
- **Whether each tag could have moved** between the flights and being found, from the notes and the
  times.
- **TagTracker version and log format.** The March 2025 logs may predate the format the Cumbria
  build reads. Say what differs and how you handled it.
- **Pulses heard against distance** from the found position, per flight, as in task w2-4.
- **Receiver saturation** on close passes.
- **Elevation coverage.** Per flight, the latitude and longitude bounding box of the found position,
  launch points and track, and:
  - Ponui: whether it all lies inside `sites/ponui/site.yaml`'s bounds and LINZ tiles (the site's
    reference point and bounds are placeholders; propose real ones);
  - Cumbria: which Environment Agency 1 m lidar tiles (5 km quarter tiles, such as `SD39se`) the paths
    cross, and whether the spot is inside an existing site. The coordinator will download tiles and
    make sites; do not edit `sites/`.
- **The slope** at the dropped tag: from the lidar if a tile you need is already in
  `~/uavrt_sim_data`, otherwise from the notes.

## Done when

Both builds re-create every file byte for byte with `--check`, the offline tests pass, the READMEs are
written, and the report answers the questions above.

## Report

Write `docs/reports/w2-5-found-tag-datasets.md` in the format in `docs/reports/README.md`, then commit,
push and open a draft pull request as `CLAUDE.md` describes under "Finishing". Put tiles, bounds and
anything about shared code under "For the coordinator"; put anything only Michael can answer under
"For Michael".

## Out of scope

Any comparison with predictions, any model code, `sites/`, and `validation/cumbria/`.
