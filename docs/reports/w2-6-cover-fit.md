# w2-6-cover-fit: the cover over the Graythwaite tags, fitted on the surveys and tested on the range line

**Status:** Done. **Date:** 2026-12-07. **Branch:** w2-6-cover-fit.
**Commit:** 1d48b7f (fit and outputs), then this report. **Pull request:** see the branch's draft
pull request, opened with this report as its description.

An angle-dependent cover loss does not improve the fit at Graythwaite, and the little it gains on
the surveys does not survive on the range line. The best fit of ITU-R P.833-10 on the surveys
lowers the MAD (median absolute deviation of the residuals) by 0.04 dB for tag A and 0.18 dB for
tag B. It gets there only by running the cover's maximum loss to its 80 dB limit, which would
need the tags to radiate several watts. With that maximum held at P.833's own 11.95 dB, the gain
is 0.01 dB. On the range line, no fitted cover changes the MAD by more than its sampling
uncertainty, and P.833 with its default values makes it worse for both tags on both kinds of
flight, by 0.2 to 0.9 dB.

Tag B's excess at steep angles, the hypothesis behind this task, does not come from elevation.
At 60 to 83 degrees it is +15.4 dB with the drone north of the tag and +4.5 dB with it south. A
cover loss that depends on elevation alone cannot produce that. My recommendation is no cover
for these two tags, and not to use P.833's defaults for tags whose cover is unknown.

## What was built

All in `validation/cumbria/cover_fit/`. The README there lists every file.

- `fit_cover.py` runs the link model at every survey and range-line pulse, fits each cover
  model, and writes the outputs. `--check` re-creates them in a temporary folder and compares
  byte for byte; `--check --rerun` reruns the link model too.
- `cover.yaml` holds two fitted covers per tag as scenario `cover:` blocks. `results.csv`
  holds every number in this report. The diagnostics are in `angle_bins.csv`,
  `b_minus_a.csv`, `steep_by_side.csv`, `tag_b_moves.csv`, `cross_validation.csv` and
  `canopy.csv`, with `summary.txt` as a text version and `figures/residual_vs_angle.png`.

Terms, as in the comparison (`validation/cumbria/comparison/compare.py`, whose functions I
reuse):

- **Offset:** for each tag and kind of flight, the median of measured minus predicted.
- **Residual:** measured minus (predicted plus offset).
- **Angle:** the elevation of the drone seen from the tag, positive with the drone above.
- **Angle spread:** the largest minus the smallest median residual among angle bins with at
  least 10 pulses (bins 0, 10, 20, 30, 45, 60, 90 degrees).

The fitted pulses are those with the drone at least 6 m above take-off, as in the comparison:
3,136 on the surveys and 1,001 on the range line.

**Baseline:** the comparison's scenario with clutter off the path (`path_clutter: false`) and
no cover. It is the report's "full model, no clutter". The cover loss is subtracted from the
received power and depends only on the angle and the cover's numbers. So the link model runs
once per variant, and each candidate cover is applied through `models/cover.cover_loss_db`, the
function the link model itself calls. Every run then checks this against the real thing (see
"How it was checked").

**Fitting:** least squares with the soft-L1 loss (scipy `least_squares`), which stops the deep
fades from pulling the fit. Its scale is 1.4826 times the MAD of the no-cover residuals. The
fitted shape is used as it is; the offset is then refitted as a median so that every model's
statistics are computed the same way. Each fit starts from 3 to 36 starting points and keeps
the best.

**What the data can determine.** In P.833-10 equation (1) the path length enters only as
d·gamma, with d = (canopy height minus tag height) / sin(angle), or extent / cos(angle) where the
path leaves through the side. So the canopy height and gamma, the loss per meter, cannot be
fitted separately; only their product can. I fixed the canopy height at the lidar estimate below
and fitted gamma. The script confirms this numerically: doubling the canopy height and rescaling
gamma and the extent changes the loss by at most 1.4e-14 dB.

## Results

### Surveys

| Cover model | Values fitted per tag | MAD A | MAD B | 10th–90th A | 10th–90th B | RMS A | RMS B | Angle spread A | Angle spread B |
|---|---|---|---|---|---|---|---|---|---|
| No cover (baseline) | 1: offset | 4.17 | 3.68 | 15.90 | 14.75 | 6.80 | 6.29 | 4.11 | 12.43 |
| P.833 defaults, canopy height from lidar | 1 | 4.38 | 3.99 | 17.09 | 15.96 | 7.40 | 6.64 | 6.23 | 12.14 |
| P.833, gamma and A_m fitted, no extent limit | 3 | 4.17 | 3.67 | 15.90 | 14.60 | 6.80 | 6.10 | 4.11 | 8.48 |
| P.833, gamma, A_m and extent fitted | 4 | 4.13 | 3.49 | 15.72 | 14.69 | 6.69 | 5.97 | 4.50 | 5.19 |
| P.833, gamma and extent fitted, A_m = 11.95 dB | 3 | 4.16 | 3.66 | 15.85 | 14.52 | 6.76 | 6.16 | 3.80 | 10.59 |
| Linear in angle | 2 | 4.10 | 3.75 | 15.77 | 14.73 | 6.71 | 6.21 | 5.93 | 11.30 |

All values in dB. A_m is P.833's maximum attenuation; 11.95 dB is its equation (2) at 173.7 MHz.

With no cover, tag A's median residual stays within ±2.5 dB in every angle bin. Tag B's stays
within −1.3 to +1.5 dB below 60 degrees and is +11.2 ± 1.5 dB at 60 to 90 degrees (47 pulses).
That one bin is all the shape there is to fit. A P.833 loss falls smoothly with angle, as
1/sin(angle) until it saturates, so it can match a step confined to one bin only by saturating
everywhere below 60 degrees. That needs a large A_m.

Fitting gamma and A_m with no extent limit gives no shape at all. For tag A the loss is 33.5 dB
at every angle, which the offset absorbs entirely. For tag B, A_m hits its 80 dB limit. The fit
with the extent limit is the only one that bends where the data do (figure, top right), and it
lowers tag B's survey MAD by 0.18 dB (5–95% interval −0.31 to +0.01).

The extra cross-check (not in the brief) fits the shape on two surveys and tests it on the
third. The fit with the extent limit lowered the held-out MAD by 0.09 to 0.24 dB in all six
cases. The fit with A_m held at 11.95 dB changed it by −0.11 to +0.07 dB.

### Are the fitted values physical?

No for the full fits. For the fit with A_m held, the numbers are plausible but change nothing.

**Canopy height.** The field notebook gives no heights, only "under tree root ball" for tag A
and "under rocks" for tag B. The data folder holds only the lidar's bare ground (a DTM), not its
surface model, and the Environment Agency catalog address I tried no longer answers. So I
estimated the canopy as GLO-30 (a radar surface model, which reads the treetops) minus the lidar
ground. Within 10 m of the tag that gives a median 12.0 m at tag A (range 6.6 to 17.4 m) and
13.1 m at tag B (11.9 to 16.6 m); within 30 m of tag B it is 15.6 m. On open grass at the
take-off points the same difference is −2.8 m, so GLO-30 reads low here. A canopy of 12 to 16 m
is the best I can say. The fits use 12 m and 13 m.

**Full fit (gamma, A_m and extent).** Gamma is 12 dB/m for tag A and 8.3 dB/m for tag B, against
0.04 dB/m in P.833-10 Table 1 (105.9 MHz): 200 to 300 times larger. A_m sits at the 80 dB limit,
against 11.95 dB from P.833-10 equation (2). The cover loss comes out at 59 to 73 dB.

The offsets then put a floor under the tags' power. The measured density is per 33.2 Hz
detector bin, so adding 15.2 dB gives a pulse's power (approximately; `compare.BIN_DB`). Cable
and polarization losses only add to that, so the tag's EIRP (effective isotropic radiated
power) is at least offset + 15.2 dB. For the full fit that is +38.6 dBm for tag A and +45.5 dBm
for tag B, 7 W and 35 W. With no cover the same arithmetic gives at least −32.7 and −24.0 dBm.
A battery tag of a few grams cannot radiate watts, so the full fit is not physical.

**A_m held at 11.95 dB.** Gamma is 0.79 dB/m for tag A and 0.63 dB/m for tag B, 15 to 20 times
Table 1. The extent is 14.2 m for tag A and 23.5 m for tag B, about the size of a root ball or
rock pile under a tree's crown. The loss is 7.3, 7.9 and 6.6 dB at 5, 30 and 80 degrees for
tag A, and 8.5, 8.9 and 6.0 dB for tag B. That is almost a constant, which the offset absorbs.
It lowers the survey MAD by 0.01 dB for each tag.

### Range line: the fitted shape, a new offset only

Change in MAD from no cover, with the 5–95% interval from a moving-block bootstrap (blocks of 20
consecutive pulses of one tag, 2,000 paired resamples; Kunsch, Annals of Statistics 17 (1989)
1217). Pulses close in time are correlated, which is why I resampled blocks rather than single
pulses.

| Cover model | Tag A (no cover MAD 5.12 dB) | Tag B (no cover MAD 5.63 dB) |
|---|---|---|
| P.833 defaults | +0.42 (−0.04 to +0.81) | +0.89 (+0.06 to +1.13) |
| P.833, gamma and A_m fitted | +0.00 | +0.22 (−0.03 to +0.42) |
| P.833, gamma, A_m and extent fitted | −0.30 (−0.61 to +0.26) | −0.21 (−0.46 to +0.14) |
| P.833, A_m = 11.95 dB | −0.11 (−0.22 to +0.11) | +0.06 (−0.12 to +0.22) |
| Linear in angle | −0.33 (−0.61 to +0.21) | +0.17 (−0.05 to +0.47) |

All in dB. Every interval for a fitted shape includes zero, so the range line does not confirm
any of them. The defaults make tag B worse beyond the interval and tag A worse at the edge of it.

Two limits on this test:

- After the 6 m filter, the range line has no pulse with the drone 60 degrees or more above
  either tag. It cannot test tag B's steep-angle excess at all.
- With no cover, the range line's residual falls as the angle rises. For tag A it is +5.2 dB at
  0 to 10 degrees and −1.9 to −3.8 dB above 10. For tag B it is +2.2 dB, then −1.8 to −9.3 dB.
  That is the opposite of a cover loss. The low angles are also the farthest pulses, so this is
  probably the distance error of the validation report's section 14, not angle. I did not
  separate the two.

### What else could cause the angle dependence

Changing the drone antenna or the tag's polarization changes each tag's angle dependence as much
as any cover does. At 60 to 90 degrees, with no cover, the median residual is:

| Link-model variant | Tag A | Tag B | B minus A | B minus A in the other bins |
|---|---|---|---|---|
| Hanging half-wave dipole, tag horizontal (baseline) | −0.2 | +11.2 | +11.3 ± 2.5 | −1.2 to +1.7 |
| Drone antenna isotropic | −10.6 | +2.1 | +12.6 ± 2.7 | −0.9 to +2.9 |
| Tag polarization vertical | +7.6 | +18.7 | +11.1 ± 2.4 | −0.7 to +1.4 |

All in dB. With the antenna isotropic, tag A's angle spread rises from 4.1 to 13.0 dB and tag
B's falls from 12.4 to 4.8 dB. So the isotropic antenna removes most of tag B's steep-angle
excess when tag B is looked at alone, but gives tag A a deficit of the same size.

Neither variant removes the difference between the tags. Both act on the two tags alike (the
same drone, the same angles), and tag B minus tag A at 60 to 90 degrees stays at 11 to 13 dB in
all three. Under vertical polarization a fitted cover does help tag B on the surveys (A_m held:
−0.39 dB, interval −0.66 to −0.13), but not on the range line (+0.16 dB, −0.32 to +0.80).

**Direction, not elevation.** Tag B's steep pulses come from two legs of the survey pattern:

| Tag B, drone 60° or more above it | Pulses | Median angle | Baseline | Isotropic | Vertical |
|---|---|---|---|---|---|
| North of the tag: the leg 14 m north, all three flights | 28 | 72° | +15.4 ± 1.5 | +3.3 ± 0.8 | +22.8 ± 1.5 |
| South of the tag: the leg 13 to 47 m south, 300 and 400 ft flights | 19 | 66° | +4.5 ± 2.9 | −4.6 ± 1.9 | +11.9 ± 2.9 |

All in dB (`steep_by_side.csv`). The north leg is 8 to 11 dB stronger than the south leg in
every variant. All of tag A's 26 steep pulses are north of it, at −0.2 dB. A cover in the
contract's model depends on elevation only, so it cannot fit this.

A position error does not explain it either, at least not one of up to 20 m. Moving tag B 10 or
20 m north or northeast leaves its 60–90° median at +11.5 to +12.9 dB, and its survey MAD at 3.66
to 3.86 dB against 3.68 (`tag_b_moves.csv`). Moving it 10 m south lowers the excess to +8.5 dB
but raises the MAD to 4.32 dB.

I tested none of the remaining explanations. Three are possible: rocks shielding tag B on its
south side; the whip's orientation, since a horizontal whip radiates differently along its axis
and across it (contract section 9, gap 5); or a position error larger than 20 m or in another
direction.

## How it was checked

- **Through a real scenario.** Every run writes a scenario file with each fitted cover from
  `cover.yaml` as the tags' `cover:` block, loads it with `scenario.load_scenario`, and runs
  `link.Link` at 240 pulses per cover (60 per tag and kind of flight). The received power equals
  the fit's arithmetic, the no-cover prediction minus `cover_loss_db`, to 0.00 dB. A difference
  over 1e-6 dB stops the script. This checks the link model's arithmetic for the rounded values
  in `cover.yaml`. The statistics in `results.csv` use the unrounded fit, rounded there to 3
  significant figures. I did not recompute the statistics with the rounded values.
- **Baseline against the validation report.** My no-cover predictions match the validation
  report's "full model, no clutter" predictions (`validation/cumbria/report/predictions.csv.gz`)
  at all 4,314 pulses, to 5e-5 dB in power and elevation angle (that file's rounding). This was a
  one-off script, not part of `fit_cover.py`.
- **Degeneracy** of canopy height and gamma: checked in the script, as above.
- **Re-creation.** `fit_cover.py --check --rerun` re-created every output except the PNG byte
  for byte, the link model included. The figure is re-created but not compared, because PNG
  bytes depend on the matplotlib version and fonts.
- **Offline tests.** `python -m pytest -m "not network"`: 533 passed.
- **Not checked.**
  - No unit tests cover `fit_cover.py`. Pytest collects only `tests/`, and I own only my
    folder.
  - Multiple starting points do not prove a global optimum. The parameters at their limits are
    flagged in `results.csv` (column `at_bound`).
  - A fit that minimizes the MAD directly might give somewhat different values. I did not try
    one.
  - The canopy estimate is from a 30 m radar model, not lidar.

## For the coordinator

1. **Recommended cover for the Graythwaite scenario: none, for both tags.** The fitted covers
   do not improve the range line, and the only one that helps the surveys is not physical. If a
   scenario needs a `cover:` block anyway, use the one with A_m held. For tag A:
   `{canopy_height_m: 12, extent_m: 14.2, specific_attenuation_db_per_m: 0.79,
   max_attenuation_db: 12.0}`. For tag B:
   `{canopy_height_m: 13, extent_m: 23.5, specific_attenuation_db_per_m: 0.63,
   max_attenuation_db: 12.0}`. Between 5, 30 and 80 degrees its loss varies by only 1.3 dB
   (tag A) and 2.9 dB (tag B). Do not use the full fit with A_m of 80 dB.
2. **P.833 defaults for tags whose cover is unknown: no, on this evidence.** With a canopy of 12
   to 13 m the defaults give 4.4 to 4.7 dB of loss at 5 degrees, 0.9 to 1.0 dB at 30 and 0.5 dB at 80. The
   measurements show no extra loss at low angles. The defaults made the MAD worse for both tags
   on the surveys (+0.21 dB, interval +0.01 to +0.42; +0.31 dB, +0.13 to +0.53) and on the range
   line (+0.42 and +0.89 dB). The absolute level of a cover loss would still matter to a
   simulator's detection range, but these data cannot measure it, since the offsets absorb it. I
   would treat it as part of the uncertainty in the tag's EIRP rather than as a loss that depends
   on angle. This is one site and two tags; the found-tag datasets (task w2-5) are the next test.
3. **The contract's cover depends on elevation only**, and tag B's excess depends on direction:
   about 11 dB between the legs north and south of it at similar angles. Representing it would
   need either a cover that varies with azimuth or the vector polarization of contract section 9,
   gap 5. I have not decided either.
4. **The drone antenna's pattern moves each tag's angle dependence by up to 10 dB at steep
   angles** (isotropic against the ideal dipole). Until the NEC model of the real antenna exists
   (phase 5), an angle trend for a single tag at Graythwaite cannot be put down to cover. A
   difference between two tags is the safer test. An observation outside this task: with the tag
   vertically polarized and no cover, the range line's MAD is lower for both tags (4.95 and 4.58
   dB against 5.12 and 5.63), but tag B's survey MAD is higher (3.91 against 3.68).
5. **The range line has no pulses with the drone 60 degrees or more above either tag**, so
   behavior at steep angles needs another flight to test.
6. **Package added:** `scipy>=1.10` to `dependencies` in `pyproject.toml`, pre-approved by the
   brief, for the fit. Tested with scipy 1.18.1.

## For Michael

1. Anything you or the field team remember about the tags' surroundings would separate the
   explanations in item 3 above. That means which side of tag B the rocks were on and whether it
   was open to the north, which way each tag's whip lay, and the canopy height over each tag.
   Photos would do.
