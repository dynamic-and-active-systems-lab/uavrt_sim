# w1-3b-site-refractivity: each site's refractivity reaches the P.1812 wrapper

**Status:** Done. **Date:** 2026-12-06. **Branch:** w1-3b-site-refractivity.
**Commit:** e37bc30 (code and tests; this line follows in the next commit). **Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/8 (draft).

## What was built

`terrain_loss`, the wrapper around the ITU-R P.1812-8 terrain path loss model, now takes two
optional arguments at the end, `refractivity_lapse_n_units_per_km` (dN, the refractivity lapse
rate through the lowest kilometer) and `sea_level_refractivity_n_units` (N0, the sea-level
surface refractivity). It passes each one to Py1812, the ITU's reference implementation in
Python, when it is given. Each one left as None keeps the global reference value used until now
(dN 40.1, N0 315, from the ITU-R P.453-14 reference atmosphere), independently of the other.
A value outside the range of the ITU maps raises `ValueError` naming the argument. The helper
`p1812_inputs`, which converts the wrapper's arguments into Py1812's, takes the same two
arguments in the same place.

`notes` now has a `refractivity` entry with the dN and N0 used and, for each, whether the caller
gave it or the reference atmosphere supplied it. The one-line `refractivity_source` remains, and
reads as before when neither value is given.

Files: `uavrt_sim/models/terrain_model.py`, `tests/test_terrain_model.py`, and the
`terrain_model` entry of `tests/test_contract.py` (the one-time exception the brief grants),
which now lists the two arguments in that order.

### The accepted range, and where it comes from

The wrapper accepts dN from 24.5 to 79.9 N-units/km and N0 from 294.2 to 389.2 N-units.
P.1812-8 Annex 1 section 3.5 and its Table 4 say that dN and N0 come from the digital maps
DN50.txt and N050.txt, a 1.5 degree global grid, read by bilinear interpolation between the four
nearest grid points. Interpolation cannot leave the range of the grid, so the grid's extremes
bound every value a site can take from the maps. I downloaded the Recommendation's own zip
(`R-REC-P.1812-8-202509-I!!ZIP-E.zip` from the ITU, SHA-256 `d3a51f29...8c5686`) and read the
two files with a one-off script: dN runs from 24.579 to 79.898 N-units/km and N0 from 294.251 to
389.136 N-units. I rounded those outward to 0.1, the precision the site files use. The zip's
`ReadMe.doc`, Tables 1 and 2, gives the extremes as dN 24.6 to 79.9 and N0 295 to 389. Those
agree with the files except for the N0 minimum, which it puts 0.7 N-units higher. I used the
files, because Py1812 interpolates the files. The maps were read in a scratch folder and are
not in the repository, because the ITU forbids redistributing them.

While reading the Recommendation I found that the module's comment cited "Annex 1 section 3.4"
for dN and N0. In P.1812-8 that section covers the terminals' distances from the coast. The
refractivity parameters are in section 3.5, so I corrected the comment.

## How it was checked

All by `python -m pytest -m "not network"`: 380 tests pass, 201 of them in
`tests/test_terrain_model.py` (76 of them new).

- **No refractivity given, results unchanged.** Before changing anything, I ran four calls with
  the code on `main` (commit 8222e1e): hilly and flat paths, both polarizations, 150 and 433 MHz,
  time percentages of 50 and 1. The test now requires the same losses to within 1e-9 dB, both
  with the arguments left out and with both passed as None. All 125 earlier tests in the file
  pass unchanged, including the 63 ITU validation examples, each to within 1e-6 dB.
- **Ponui values reach Py1812.** A test replaces Py1812's loss function with a wrapper that
  records its arguments. With dN 43.3 and N0 333.7 it receives exactly those, and the `notes`
  entries (`inputs`, `refractivity`, `refractivity_source`) and Py1812's own log all show
  those values.
- **One value given, the other from the reference.** Tested for each of the two arguments.
- **The values change the result.** On a shadowed path, the median effective Earth radius in
  Py1812's log matches P.1812-8 equations (6) and (7a), 6371 × 157 / (157 − dN) km, for both the
  reference dN and the Ponui dN. The troposcatter loss falls by more than 2 dB with the Ponui N0.
- **ITU validation examples through `terrain_loss` itself.** 51 of the ITU's 63 validation
  examples (15 of its 19 profiles) lie entirely inland, which is the only radio-climatic zone the
  wrapper uses. Until now the test had to replace the wrapper's refractivity after conversion.
  Now these 51 examples go through `terrain_loss` unaltered, with each profile's own dN and N0
  as arguments, and match the ITU's published loss to within 1e-6 dB. The other 12 still run
  through the existing test, which also substitutes their coastal and sea zones.
- **Range.** The four limits are accepted. Values 0.1 outside each limit raise, and so do NaN,
  infinity, a string, a negative dN (a sign error) and the two values swapped. Each raises a
  `ValueError` naming the argument, from both `terrain_loss` and `p1812_inputs`. The Ponui and
  Cumbria site files load and pass the check.
- **The tests fail when the code is wrong.** I ran four one-off mutations, each reverted
  afterward. Ignoring the given dN made 57 tests fail, and ignoring the given N0 made 56 fail.
  Removing the range check made 9 fail. Rounding the reference dN to 40.1 made the 4 regression
  tests fail.

Not checked by a test: the map extremes themselves. The test suite cannot read the maps, so a
test would only repeat my numbers. They come from the one-off script described above. Nor did I
check the site files' own values (Ponui 43.3 and 333.7, Cumbria 40.4 and 323.0) against the
maps; task w1-3 looked them up.

## For the coordinator

1. **Contract text.** `docs/INTERFACES.md` section 5, under `terrain_model.terrain_loss`, does
   not yet mention the two arguments. Suggested sentence: "Pass the site's
   `refractivity_lapse_n_units_per_km` and `sea_level_refractivity_n_units` from `SiteSpec`;
   None uses the ITU's global reference values. Values outside the range of the ITU maps (dN 24.5
   to 79.9 N-units/km, N0 294.2 to 389.2 N-units) raise `ValueError`." Section 9, gap 7 can then
   be marked decided. The link module (wave 2) is the caller that must pass them.
2. **Local measurements could fall outside the range.** P.1812-8 section 3.5 says to use the maps
   only "if local measurements are not available". A measured median dN can exceed the map's 79.9
   in strongly super-refractive coastal climates, and the wrapper would refuse it. The brief asked
   for the map range, and every site so far takes its values from the maps, so I followed the
   brief. If a site ever brings radiosonde data, the limit would need to widen to what P.1812
   accepts physically (dN below 157, where equation (6) breaks down).
3. **No packages added.**

## For Michael

Nothing.
