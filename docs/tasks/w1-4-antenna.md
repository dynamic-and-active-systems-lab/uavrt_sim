---
description: "Task w1-4: antenna patterns, pattern files and mounting geometry for the drone's receiving antenna"
---

You are task w1-4 (task id `w1-4-antenna`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w1-4-antenna`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md`: the contract. Sections 1, 2, 4, 5, 7 (antenna pattern CSV), 10 and 11
   apply to you directly.
3. `uavrt_sim/models/antenna.py` (your stub) and `uavrt_sim/models/types.py` (`AntennaPattern`,
   `Attitude`, `AntennaMount`).
4. `DESIGN.md` section 10, "Drone antenna".
5. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and comments.

## What this task is

The drone's antenna is a PHW 150C whip hung upside down several meters below the drone on its
coax. For the first maps it is modeled as an ideal half-wave dipole hanging straight down, which
puts a null directly below the drone. Later a pattern computed with NEC (the standard antenna
simulation code) replaces it, through the CSV format in the contract. This task builds the
patterns, the file loader, and the geometry that turns a direction in the world into a direction
in the antenna's frame.

**You own** (besides your report, `docs/reports/w1-4-antenna.md`): `uavrt_sim/models/antenna.py`,
`tests/test_antenna.py`, `tests/data/antenna/`. Nothing else. Keep the signatures in the stub
exactly as they are.

**Pre-approved packages:** none beyond numpy. Do not use `geometry.py` (another task is writing
it); build the rotation you need for `body_fixed` from the attitude convention in contract
section 2, and test it independently.

## Build

1. `isotropic`, `short_dipole`, `half_wave_dipole`: closed-form patterns, each citing its textbook
   formula. Lossless, so each integrates to 4 pi steradians of linear gain.
2. `load_pattern_csv`: reads the contract's CSV format, checks the grid is complete and evenly
   spaced and that `frequency_hz` and `source` are present, and interpolates between grid points.
   Say whether you interpolate in dB or in linear power, and why.
3. `antenna_axes_enu` for both mounts, following the docstring and contract section 2. The
   hanging antenna ignores the drone's roll and pitch and takes its +x reference from the drone's
   heading.
4. `gain_toward`: ENU direction to theta and phi through the axes matrix, then the pattern.

## Tests

- Normalization: each closed-form pattern integrates to 4 pi (to 0.1%); peak gains are 0, 1.76
  and 2.15 dBi.
- A CSV written from the half-wave dipole on a 5-degree grid, loaded back, reproduces the formula
  to within 0.1 dB away from the nulls. Incomplete or unevenly spaced grids are rejected.
- Hanging mount: a direction straight down gives the dipole's null; a horizontal direction gives
  the peak; changing the drone's roll or pitch changes nothing; changing yaw changes phi only.
- Body-fixed mount: pitching the drone tilts the pattern as the attitude convention says.
- Swing: a tilt of 10 degrees toward the north moves the null 10 degrees toward the north.

## Done when

All tests pass offline, the contract test passes, and you have written your report.

## Report

Write `docs/reports/w1-4-antenna.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Include
the interpolation choice and anything in the contract's frame definitions you found ambiguous.

## Out of scope

NEC modeling, the cable-swing dynamics, the Telonics Yagi, any file outside the ones you own.
