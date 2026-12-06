---
description: "Task w1-2: two-ray model (direct plus ground-reflected ray) with ITU-R P.527 ground constants"
---

You are task w1-2 (task id `w1-2-two-ray`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w1-2-two-ray`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md`: the contract. Sections 1 to 5, 10 and 11 apply to you directly. Read
   the part of section 5 about `tworay.two_ray` twice: the sign of the elevation angles passed to
   the antenna gain functions is easy to get wrong.
3. `uavrt_sim/models/tworay.py` (your stub) and `uavrt_sim/models/types.py`.
4. `DESIGN.md` sections 8 and 13 (the reviewer's points about ground at the tag).
5. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and comments.

## What this task is

The two-ray model covers the short range, where a tag a few centimeters off the ground and a
drone tens to hundreds of meters away are joined by a direct ray and one ray reflected off the
ground. It sets where the signal's peaks and nulls fall as the drone changes height, which the
tag estimator will rely on, so it has to be right, and the tests have to show it is.

**You own** (besides your report, `docs/reports/w1-2-two-ray.md`): `uavrt_sim/models/tworay.py`,
`tests/test_tworay.py`, `tests/data/tworay/`. Nothing else. Keep the signatures in the stub
exactly as they are.

**Pre-approved packages:** none beyond numpy.

## Build

1. `ground_constants`: relative permittivity and conductivity for each of `GROUND_TYPES` as a
   function of frequency, from the current edition of ITU-R P.527 (its equations, not a table
   read off a graph). Cite the edition and equation numbers.
2. `reflection_coefficient`: the Fresnel coefficients for vertical and horizontal polarization,
   with the complex relative permittivity built from the conductivity and frequency. Textbooks
   use different sign conventions for the vertical case. Pick one from a named source, state it,
   and make sure the result behaves physically: both polarizations tend to -1 at grazing
   incidence.
3. `two_ray`: flat-earth image-method geometry, the two rays summed as complex fields with their
   path lengths, phases, the reflection coefficient and the antenna amplitude gains for each
   ray's direction (contract section 5), returned as a transmission loss in dB. Inputs broadcast.
   With no gains passed, the antennas are isotropic.

## Tests

- Reflection coefficient: tends to -1 at grazing for both polarizations; vertical polarization
  shows a minimum magnitude near the Brewster angle; a near-perfect conductor gives magnitude 1.
- Two-ray against closed forms: for distances much larger than the heights, the loss approaches
  the plane-earth law (40 dB per decade of distance, minus 20 log10 of the product of the
  heights); for heights much larger than the distance the loss oscillates around free-space loss.
- Peaks and nulls with height: at fixed distance, the heights of the first few maxima and minima
  as the receiver climbs match the path-difference formula.
- At least one comparison against a worked example or published figure from a named textbook or
  ITU document, with the source in `tests/data/tworay/SOURCE.md`.
- Gains: a gain function that returns 0 for downward directions removes the reflected ray at the
  receiver (check what that means for the sign of the angles you pass).
- Speed: one million evaluations in under a second on this Mac; report the measured time.

## Done when

All tests pass offline, the contract test passes, and you have written your report.

## Report

Write `docs/reports/w1-2-two-ray.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Include
which P.527 edition you used, your sign convention and its source, and anything about the
two-ray model's limits at a tag a few centimeters above rough, vegetated ground that the
coordinator should know (the surface wave, roughness). Do not implement those; describe them.

## Out of scope

Terrain, the surface wave, ground roughness, antenna patterns themselves (you only receive gain
functions), any file outside the ones you own.
