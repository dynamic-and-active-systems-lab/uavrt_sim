---
description: "Task w1-3: wrap ITU-R P.1812 (and NTIA ITM if quick) for terrain path loss, checked against the published test data"
---

You are task w1-3 (task id `w1-3-terrain-model`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w1-3-terrain-model`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md`: the contract. Sections 1 to 5, 9, 10 and 11 apply to you directly.
3. `uavrt_sim/models/terrain_model.py` (your stub) and `uavrt_sim/models/types.py`
   (`TerrainProfile`, `TerrainLossResult`, `ClutterSpec`, `CLUTTER_CLASSES`).
4. `DESIGN.md` sections 8 and 13.
5. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and comments.

## What this task is

Beyond a few hundred meters, or when a ridge blocks the path, the simulator uses an established
terrain propagation model rather than anything home-made. Michael is not an RF propagation
specialist and will not validate a new model, so the whole value of this task is that the result
is the published model, faithfully called, with the published test cases to show it.

**You own** (besides your report, `docs/reports/w1-3-terrain-model.md`):
`uavrt_sim/models/terrain_model.py`, `tests/test_terrain_model.py`, `tests/data/terrain_model/`.
Nothing else. Keep the signature in the stub exactly as it is.

**Pre-approved packages:** a Python implementation of ITU-R P.1812 that is a translation of the
ITU's own reference code (search for "Py1812"; check who maintains it, which P.1812 edition it
implements, its license, and that it ships or points to the ITU's validation data), and NTIA's
ITM (Longley-Rice) library from NTIA's own repository, with whatever bindings NTIA provides or a
thin `ctypes` wrapper if it has none. If neither P.1812 option holds up, stop and report rather
than writing the model yourself.

## Build

1. `terrain_loss` with `model="p1812"`: convert the `TerrainProfile` into P.1812's inputs (it
   wants kilometers; convert inside), with the tag at index 0 as the transmitter. Map
   `CLUTTER_CLASSES` onto P.1812's clutter categories and representative heights, citing the
   table you used. Return the basic transmission loss at the requested time and location
   percentages, with `notes` holding the exact inputs passed and any sub-losses the
   implementation exposes.
2. `in_validity_range`: False when distance, either antenna height or frequency is outside the
   range the recommendation states. Evaluate anyway.
3. `model="itm"` if NTIA's library can be called in reasonable time (a few hours of work, not
   days). Otherwise raise `NotImplementedError` with a clear message and say so in the report.

## Things to find out and report

- **A tag below the model's minimum antenna height.** P.1812 is specified for antennas at least
  about 1 m above ground; a tag may be 5 cm up. Report exactly what the implementation does at
  0.05 m and 0.5 m (error, clamp, or a number), and propose a remedy with its source. One
  candidate: evaluate at the lowest valid height and correct with the two-ray model's height gain
  (contract section 9, gap 1). Do not implement the remedy; the coordinator decides.
- **Paths shorter than the model's minimum distance** (0.25 km for P.1812): what the
  implementation returns.
- **Speed:** time per call for 100-point and 1,000-point profiles. A map needs tens of thousands
  of calls, so say how long a 200 by 200 grid would take.
- **Where P.1812 and ITM disagree,** if you got both working, on the validation profiles.

## Tests

- The ITU's published validation examples for P.1812, through your wrapper, matching the
  published losses to the tolerance the ITU states (mark them `reference`; record the source in
  `tests/data/terrain_model/SOURCE.md`).
- Unit conversion: a profile built in meters gives the same loss as the reference called directly
  in kilometers.
- The validity flag on distances and heights just inside and just outside the stated limits.
- A sanity check: loss over a smooth, flat profile increases with distance.

## Done when

The reference tests pass, all tests pass offline, the contract test passes, and you have written
your report.

## Report

Write `docs/reports/w1-3-terrain-model.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Include
the implementation you used and why you trust it, the clutter mapping, the low-tag and
short-path findings with your proposed remedy, the timings, and the packages installed.

## Out of scope

The blend with two-ray (already written), fading, clutter from satellite data, any file outside
the ones you own.
