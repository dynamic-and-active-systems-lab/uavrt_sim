---
description: "Task w2-1: compute signal volumes and cross-sections from a scenario, prefetch for offline use, export GeoTIFF and KMZ"
---

You are task w2-1 (task id `w2-1-signal-volumes`) in `~/Developer/uavrt_sim`. Before anything
else, make your own worktree and branch, `w2-1-signal-volumes`, as `CLAUDE.md` describes under
"Your branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`, then `docs/INTERFACES.md`: all of it, but sections 6 and 7 ("Signal volume and
   section files") are the core of this task.
2. `uavrt_sim/models/link.py` (the function you call for every point), `uavrt_sim/io/signal_files.py`
   (the file layout you write; read-only to you), `uavrt_sim/cli.py` (read-only), and
   `uavrt_sim/models/scenario.py`.
3. `DESIGN.md` sections 8 to 12.
4. `~/Developer/uavrt/docs/WRITING_RULES.md`.

## What this task is

Turn the link model into data Michael can look at: a 3D block of predicted signal around each
tag, cross-sections along lines, and map exports. It must run in the field with no internet once a
site has been prefetched. Task w2-3 is building the viewer for these files at the same time,
against `signal_files.synthetic_volume`, so the file layout must be exactly the contract's.

**You own** (besides your report): `uavrt_sim/maps/` (new package, including `uavrt_sim/maps/cli.py`
with a `main(argv)` that handles the `prefetch`, `volume`, `section` and `export` subcommands that
`uavrt_sim/cli.py` dispatches to), `tests/test_maps_*.py`, `tests/data/maps/`, and
`scenarios/cumbria-validation.yaml` and `scenarios/ponui-planning.yaml` (new).

**Pre-approved packages:** none beyond those in `pyproject.toml`. Use the standard library's
`concurrent.futures` for parallel work.

## Build

1. **`uavrt-sim prefetch <scenario or site file>`:** download every elevation tile and every PROJ
   height-conversion grid the site's chosen sources need, then reopen everything with the network
   switched off (PROJ's network disabled, downloads refused) to prove it is complete. Print what
   was fetched, its size, and where it lives.
2. **`uavrt-sim volume <scenario> [--spacing-m] [--heights-m] [--extent-m] [--components]`:**
   evaluate `link.Link(scenario).received_power` on a grid of east and north positions around the
   tags and a list of heights above the ground below the drone (defaults: 2 km square around each
   tag, 25 m spacing, heights 10, 20, 30, 45, 60, 90, 120 m; say in your report if other defaults
   suit better). The drone antenna's height above sea level at each point is the ground there plus
   the height. Drone level, heading north. Write `received_power_dbm` and, with `--components`, the
   optional components, through `signal_files.write`, to
   `data_dir()/runs/<scenario name>/<UTC time>/signal_volume.nc`, with every attribute the contract
   lists. Run in parallel across columns. A point the link model cannot evaluate (outside
   elevation coverage) is NaN, never an error that stops the run.
3. **`uavrt-sim section <scenario> --tag <id> --to <lat,lon> | --azimuth-deg <deg> --length-m <m>`:**
   the same along one line from the tag, at a spacing no coarser than 5 m, with the terrain
   profile under it, written as a signal section file.
4. **`uavrt-sim export <volume file> [--height-m]`:** a GeoTIFF of each tag at each height (or the
   one asked for), and one KMZ for Google Earth with the tags marked and each height as a layer
   with a legend in dBm. Exports are read from the volume file only, never recomputed.
5. **Scenarios** for the two sites, using what is known: `cumbria-validation.yaml` (the
   two Graythwaite test tags on site `sites/cumbria-graythwaite/site.yaml`, horizontal,
   positions from `validation/cumbria/tags.yaml`; the Environment Agency lidar for it is in
   `~/uavrt_sim_data/cumbria-graythwaite/ea_lidar_dtm_1m/`) and `ponui-planning.yaml` (one sample kiwi tag, vertical
   and horizontal variants as two tags). Mark every guessed number as a guess in a comment.

## Measure and report

- Time per link evaluation in the near and far regions, and for a default volume, on this Mac
  with however many processes you used.
- Whether a volume over Ponui and over Cumbria completes, and anything odd in it (NaN regions,
  jumps, implausible values). Look at a few slices as images yourself; do not just check that the
  file exists.
- A list of shortcuts that would make volumes faster without changing results, with an estimate
  each. Do not implement any that change results.

## Tests

- A small volume and a section over a synthetic site (a GeoTIFF built in the test) validate
  against the contract, and a few points match direct `link` calls exactly.
- NaN where the site has no elevation data; the run still completes.
- The offline check: after prefetch, a volume runs with the network blocked (monkeypatch socket
  connections to fail in the test).
- Export: the GeoTIFF's georeferencing puts the tag's cell at the tag's latitude and longitude;
  the KMZ opens as a zip with a valid KML document inside.
- `uavrt-sim volume --help` and friends run.

## Done when

All offline tests pass, the contract test passes, real volumes for both sites have been computed
on this Mac and looked at, and the report is written, committed, pushed and opened as a draft pull
request (`CLAUDE.md`, "Finishing"). Do not commit the volumes themselves.

## Out of scope

Fading, the detection model, the viewer (task w2-3), any change to the models in
`uavrt_sim/models/`. If a model looks wrong, report it with the numbers.
