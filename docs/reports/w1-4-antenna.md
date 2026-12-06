# w1-4-antenna: antenna patterns, pattern files and mounting geometry

**Status:** Done. **Date:** 2026-12-06. **Branch:** w1-4-antenna.
**Commit:** 652f555 (code and tests; this report is the commit after it). **Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/9 (draft).

## What was built

The drone antenna module is implemented to the contract's signatures. Its 66 tests and the
repository's other 304 tests pass offline. Interpolating pattern files in linear power and in dB
gives the same accuracy to within a few hundredths of a dB except next to a null. I chose linear
power, which handles nulls written as -inf or as very large negative numbers.

Files: `uavrt_sim/models/antenna.py`, `tests/test_antenna.py`, and in `tests/data/antenna/` a
half-wave dipole tabulated on a 5-degree grid (`half_wave_dipole_5deg.csv`) with a `SOURCE.md`.

- **Closed-form patterns.** Isotropic (0 dBi), short dipole (1.5 sin² theta, peak 1.76 dBi) and
  half-wave dipole ((4 / Cin(2 pi)) [cos((pi/2) cos theta) / sin theta]², peak 2.1509 dBi). Cin is
  the modified cosine integral, computed from its power series. All are lossless. At the exact
  axis nulls the gain is zero, returned as -inf dBi rather than a floor value, so an amplitude
  gain of 10^(g/20) comes out as exactly 0.
- **Pattern file loader** (`load_pattern_csv`, for the CSV format of `docs/INTERFACES.md`
  section 7). It requires the `frequency_hz` and `source` lines and the exact header, and it
  rejects a grid that is uneven or incomplete, that repeats a point, that includes phi = 360, or
  that does not span theta 0 to 180. Rows may come in any order. A gain of -inf is accepted as
  an exact null; NaN and +inf are rejected. The returned object also carries the frequency,
  source, grid steps and table.
- **Interpolation** is bilinear in theta and phi on linear power gain, with phi wrapping at 360.
  The reasons for linear power: a null in the table (an exact zero, or NEC's large negative
  number) only pulls its grid cell toward zero, instead of dragging the whole cell toward -inf
  as it would in dB; and the result never exceeds the largest neighboring table value. Measured
  on the 5-degree dipole table, sampled every 0.05 degrees in theta: at least 30 degrees from the
  axis the worst error is 0.026 dB in linear power and 0.027 dB in dB. From 15 degrees it is
  0.094 and 0.089 dB; from 5 degrees, 0.52 and 0.52 dB. Inside 5 degrees of the axis linear
  power fills the null in by up to 20 dB, while dB interpolation returns -inf across the whole
  cell. Neither follows the true shape there, and a NEC table will not have an exact null, so
  this matters little.
- **Mounting** (`antenna_axes_enu`). Body-fixed: the antenna axes are the body's forward, right
  and down axes, rotated by R = Rz(yaw) Ry(pitch) Rx(roll) and converted from north-east-down to
  east-north-up. Hanging: +x is the nose's heading projected onto the horizontal, +z is straight
  down and +y = z × x is the drone's right side; roll and pitch are ignored. Swing turns that
  whole frame by `swing_tilt_deg` about the horizontal axis at right angles to
  `swing_azimuth_deg`, which is the smallest rotation that tips +z toward that azimuth.
- **Gain toward a direction** (`gain_toward`). It projects the east-north-up direction onto the
  three axes, takes theta = arccos(z component / length) and phi = atan2(y, x), and looks up the
  pattern. Directions broadcast against each other and need not be unit length; a zero-length
  direction raises `ValueError`.

## How it was checked

Every item is a test in `tests/test_antenna.py`.

**Patterns.**

- Each closed-form pattern's linear gain was integrated over the sphere (midpoint rule, 2000
  steps in theta by 64 in phi). All three give 4 pi to 0.1%.
- Peaks were checked at broadside and as the maximum over a 0.25-degree sweep: 0, 1.761 and
  2.151 dBi, against the textbook 0, 1.76 and 2.15 dBi to within 0.005 dB.
- The half-wave constant 4 / Cin(2 pi) was compared with Cin(2 pi) found a second way: Simpson's
  rule on (1 - cos t) / t. Both give 2.43765.
- At theta = 60 degrees the half-wave gain matches a hand calculation from the formula, 0.390
  dBi.
- The nulls on the axis are exactly -inf, and theta outside 0 to 180 or NaN raises `ValueError`.

**Pattern files.**

- A 5-degree table written from the half-wave formula and loaded back matches the formula to
  better than 0.1 dB at off-grid points at least 15 degrees from the axis. Between 5 and 15
  degrees the error is under 0.6 dB and never negative. The brief's "away from the nulls" is
  taken to mean at least 15 degrees, the closest a 5-degree grid gets to 0.1 dB.
- Phi wrapping is checked on a table that varies with phi: halfway between phi 270 and phi 360
  gives the linear mean.
- Shuffling the rows gives the same table.
- The committed example file loads and matches the formula.
- Twelve malformed files are each rejected with the expected message: a missing theta row, one
  missing point, uneven theta, uneven phi, phi including 360, phi stopping short, a single phi
  value, missing frequency, missing source, a negative frequency, a duplicate point and a NaN
  gain. A wrong header is rejected too.

**Mounting.** The attitude convention was checked through physical statements, not against
another implementation, because the brief rules out the geometry module.

- Level with the nose north, the body axes are north, east and down.
- Yaw 90 degrees puts the nose east and the right wing south.
- Pitch 20 degrees raises the nose 20 degrees and points body down (and the dipole's null) north
  and 70 degrees below the horizontal. Straight down is then theta = 20 degrees, toward the tail
  (phi = 180).
- Roll 30 degrees lowers the right wing 30 degrees and swings body down toward the west.
- For the rotation order: at yaw 90, pitch 30 and roll 40, the nose stays east and 30 degrees up
  whatever the roll. Applying the rotations in the reverse order gives a different nose
  elevation.
- Every axes matrix tested is orthonormal with determinant +1.

**Hanging mount.**

- Straight down gives -inf dBi with the half-wave dipole, and every horizontal direction gives
  2.15 dBi.
- theta = 90 + elevation, as the contract's section 5 states, over elevations -90 to 90.
- Roll and pitch leave the matrix bit-for-bit unchanged.
- Changing yaw leaves theta unchanged and lowers phi by the yaw change.
- Heading east, the directions east, south and north have phi 0, 90 and 270.

**Swing.**

- A 10-degree tilt toward the north moves +z, and so the null, to north and 80 degrees below
  the horizontal. Straight down is then 10 degrees off the null. In the north-south plane every
  direction's theta shifts by 10 degrees in the right sense.
- A 25-degree tilt toward four different azimuths, at two headings, puts +z where it should be.
- A zero tilt changes nothing.
- Tilting toward the nose leaves +y in place and tips +x up by the tilt.

**Not checked.**

- No test compares the mounting against PX4's own code or against a flight log. The signs follow
  the contract's description of PX4's convention, which this module trusts.
- I cited the textbook formulas by book and section (Balanis, *Antenna Theory*, 4th ed.,
  sections 4.2 and 4.6; Abramowitz and Stegun 5.2.2 and 5.2.16 for Cin) and the rotation
  formulas by book and chapter (Stevens, Lewis and Johnson, *Aircraft Control and Simulation*,
  3rd ed., chapter 1; Goldstein, Poole and Safko, *Classical Mechanics*, 3rd ed., chapter 4).
  These references come from memory and were not checked against the books. I left out equation
  numbers because I could not verify them. The formulas themselves are verified numerically by
  the tests above.

## For the coordinator

1. **Which pattern drives the first maps.** `DESIGN.md` section 10 says phase 1 uses the short
   monopole's donut pattern (the short dipole, 1.76 dBi peak). The brief says the half-wave
   dipole (2.15 dBi). Both are available. The link module should name one, and DESIGN.md and the
   brief should agree.
2. **How the antenna's +x follows a swing.** The contract and the docstring say only where +z
   points under swing. I rotate the whole frame by the smallest rotation that tips +z the right
   way. For a symmetric pattern this has no effect. For a NEC pattern that varies with phi it
   does, so the pendulum task (phase 5) should know. If it computes a full orientation rather
   than two tilt angles, `antenna_axes_enu` would need a different input.
3. **Swing tilt is limited to 0 to 90 degrees.** Outside that, it raises `ValueError`. The
   contract is silent.
4. **phi runs clockwise seen from above for the hanging mount.** With +z down, +x forward and
   +y = z × x = right, phi is the azimuth measured clockwise from the nose, the same sense as
   compass azimuth. NEC models are normally drawn with +z up. Converting a NEC pattern of a
   whip hanging along NEC's -z into this frame needs theta → 180 - theta and, if NEC's +x is the
   nose, phi → 360 - phi. The contract's antenna pattern CSV section should say so before the
   NEC task writes files. Otherwise a pattern that varies with phi comes out mirrored.
5. **Nulls as -inf.** The contract does not say whether a pattern may return -inf dBi or whether
   a CSV may contain `-inf`. I allow both. Consequences for the link module: two-ray gets an
   amplitude gain of 0, which it already handles. The terrain-model path gets
   `link_loss_db = basic_loss_db - (-inf) = +inf`, but only for a direction exactly along the
   axis. With a vertical hanging antenna that means the drone straight above the tag, where
   section 6 rule 4 already says not to call the terrain model. With swing or a body-fixed mount
   the null can point at a tag off to the side, and that path would then give -inf received
   power.
6. **A single phi column is rejected.** The contract requires phi to run from 0 up to 360 in even
   steps, so a pattern symmetric about the axis can't be written with phi 0 alone; it needs at
   least two phi values. Allowing a single column would shrink rotationally symmetric files
   72-fold. The choice is yours.
7. Packages added to `pyproject.toml`: none.

## For Michael

Nothing.
