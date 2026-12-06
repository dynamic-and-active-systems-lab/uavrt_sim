---
description: "Task w2-3: offline browser viewer and paper figures for signal volumes and cross-sections"
---

You are task w2-3 (task id `w2-3-viewer`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w2-3-viewer`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`, then `docs/INTERFACES.md` sections 1, 2 and 7 ("Signal volume and section files").
2. `uavrt_sim/io/signal_files.py`: the files you read, and `synthetic_volume` and
   `synthetic_section`, which you build against (task w2-1 is producing real files at the same
   time). Read-only to you, as is `uavrt_sim/cli.py`.
3. `~/Developer/uavrt/docs/WRITING_RULES.md`.

## What this task is

Michael needs to look at predicted signal around a tag, in the office and in the field with no
internet. Build a viewer that turns one signal volume file (plus optional section files and
measured flights) into **one self-contained HTML file** that opens in any browser offline: no
CDN, no server, no network request of any kind. Plus a small set of static figures for papers
from the same files.

**You own** (besides your report): `uavrt_sim/viz/` (new package, including `uavrt_sim/viz/cli.py`
with a `main(argv)` for the `view` and `figures` subcommands that `uavrt_sim/cli.py` dispatches
to), `tests/test_viz_*.py`, `tests/data/viz/`.

**Pre-approved packages:** `plotly` (its Python package carries plotly.js, which you embed in
the page) and `matplotlib` (for figures).

## The viewer: what it must show

1. **Overhead heat map** of received power for a chosen tag, with a height slider, and a choice of
   height reference: above the ground below the drone (the stored levels; default), above the
   tag, above sea level. The last two are interpolated column by column within the stored band;
   outside it, blank, never extrapolated. Background: shaded relief computed from
   `ground_amsl_m`, so it works offline. Tags marked.
2. **Vertical slices** through the volume: height against east, height against north, and along
   any line the user draws on the overhead map, with the ground drawn underneath.
3. **3D view, rotatable:** the ground surface and isosurfaces at chosen power levels (one to
   three, user-set), with the tags marked. Above-sea-level coordinates, so hills look like hills.
4. **Threshold view:** shade where the power is above a user-set level ("heard"), on the overhead
   map and in 3D. Label the unit plainly (dBm at the receiver input); the real detection model
   comes later.
5. **Tags:** each alone, or the strongest of all tags at each point.
6. **Cross-sections** from section files: power against distance for each height, with the
   terrain profile, clutter and the straight line to the drone below, and the components (near,
   far, blend weight, antenna gain) toggleable when the file has them.
7. **Measured flights on top**, optional: a CSV in the layout task w1-5 writes
   (`validation/cumbria/pulses.csv`; if it does not exist yet, read its brief,
   `docs/tasks/w1-5-cumbria-dataset.md`, and accept those columns): the track on the maps and the
   pulses colored by measured power.
8. **Difference view:** given two volume files on the same grid, the second minus the first,
   with a diverging color scale centered on 0 dB. Refuse, with a clear message, if the grids
   differ.
9. **Provenance:** a panel showing the file's scenario and site text, code version and creation
   time. A synthetic file is labeled as synthetic in large type.

Color scales must be readable by people with common color vision deficiencies, and every axis
says its unit.

## Figures

`uavrt-sim figures <file> --out <folder>`: PNG and PDF, matplotlib, for an overhead slice, a
vertical slice and a cross-section with its terrain. Same color scales as the viewer.

## Size and speed

A default volume (two tags, about 80 by 80 points, 7 heights) must give a page under about
25 MB that opens and responds within a few seconds on this Mac. Say what you measured. If
interaction in the browser is slow, precompute what you must in Python, but keep the page one
file.

## Tests

- `uavrt-sim view` on a synthetic volume writes one HTML file that contains no `http://` or
  `https://` reference a browser would fetch (check the script and link tags, and any `src=`).
- Column interpolation: on a synthetic column where power is linear in height above sea level,
  the "above sea level" slice reproduces it exactly within the band and is blank outside it.
- The difference view refuses mismatched grids.
- Figures are written for a synthetic volume and section.

## Done when

All offline tests pass, the contract test passes, you have opened the page yourself (in a browser
through Claude in Chrome or by screenshotting it with a headless browser) and checked each view,
and the report is written, committed, pushed and opened as a draft pull request (`CLAUDE.md`,
"Finishing"). Attach one or two screenshots to the pull request description.

## Out of scope

Computing volumes (task w2-1), fading, ParaView export (the files already open in ParaView).
