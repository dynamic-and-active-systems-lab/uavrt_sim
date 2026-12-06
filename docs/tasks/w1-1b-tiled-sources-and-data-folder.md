---
description: "Task w1-1b: elevation sources made of many tiles, the shared data folder, and the Ponui and Cumbria lidar"
---

You are task w1-1b (task id `w1-1b-tiled-sources-and-data-folder`) in `~/Developer/uavrt_sim`.
Before anything else, make your own worktree and branch, `w1-1b-tiled-sources-and-data-folder`,
as `CLAUDE.md` describes under "Your branch and folder", and work only there. Then read these, in
order:

1. `CLAUDE.md`, then `docs/INTERFACES.md` sections 2, 5, 6 (rule 3), 7 and 9.
2. `docs/reports/w1-1-geometry-and-terrain.md`: the report of the task that wrote the module you
   are changing. Its items 3 to 6 for the coordinator are the background to this task.
3. `uavrt_sim/models/terrain.py`, `uavrt_sim/models/scenario.py` (read-only to you) and
   `tests/test_terrain.py`.
4. `~/Developer/uavrt/docs/WRITING_RULES.md`.

## What this task is

Three small changes to the elevation code that task w1-1 wrote, decided after its report:

1. **The shared data folder.** Large site data now lives outside the repository, in
   `scenario.data_dir()` (`$UAVRT_SIM_DATA`, else `~/uavrt_sim_data`), one folder per site,
   `SiteSpec.data_folder`. Cache GLO-30 tiles in `<data_folder>/glo30/` instead of
   `<site folder>/dem/`. A `SiteSpec` built by hand without a `data_folder` (as the tests do) keeps
   the old location, so existing tests keep working.
2. **A source made of many tiles.** A `file` source's `path` may now be a glob pattern, such as
   `<data_folder>/ea_lidar_dtm_1m/*.tif`. Read every matching file as one source. Tiles that share
   a grid (the usual case for national lidar) can be mosaicked; tiles that do not are looked up
   one after another. Report which you implemented. A pattern matching nothing is the "missing
   file" error, naming the folder and the pattern.
3. **The two lidar datasets, in place.**
   - Ponui: the four LINZ tiles task w1-1 fetched (BA33_10000_0403, 0404, 0503, 0504) go in
     `~/uavrt_sim_data/ponui/linz_lidar_dem_1m/`. Find them in task w1-1's worktree,
     `~/Developer/uavrt_sim_worktrees/w1-1-geometry-and-terrain/`, or fetch them again from the
     `nz-elevation` AWS bucket as that report describes.
   - Cumbria: Michael is putting the Environment Agency tiles in
     `~/uavrt_sim_data/cumbria-ambleside/ea_lidar_dtm_1m/`. If they are not there, say so and
     skip the Cumbria measurement.

**You own** (besides your report): `uavrt_sim/models/terrain.py`, `tests/test_terrain.py`. The
site files already point at the data folder; do not edit them.

**Pre-approved packages:** none beyond those already in `pyproject.toml`.

## Measure and report

- With the Cumbria lidar in place: the canopy effect (GLO-30 minus lidar over land, as task w1-1
  measured at Ponui) and the height step where the lidar's coverage ends, if it ends inside the
  site plus 1 km.
- How long opening each lidar source takes, and its memory use.

## Tests

- A glob of several synthetic tiles behaves as one source: interpolation is exact on a tilted
  plane across tile edges, and a gap between tiles falls through to the next source.
- A pattern matching nothing raises the missing-file error.
- The GLO-30 cache goes to `data_folder/glo30/` when the site has a data folder.
- Everything existing still passes.

## Done when

All tests pass offline, the contract test passes, and the report is written, committed, pushed
and opened as a draft pull request (`CLAUDE.md`, "Finishing").

## Out of scope

Choosing default sources (the site files decide), anything outside `terrain.py` and its tests.
