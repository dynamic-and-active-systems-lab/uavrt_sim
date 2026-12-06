# w2-2-cumbria-comparison: predicted against measured signal at Graythwaite

**Status:** Done. **Date:** 2026-12-06. **Branch:** w2-2-cumbria-comparison.
**Commit:** 62b76ef. **Pull request:**
https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/18 (draft).

## Result

The two-ray model gets the shape of the measured signal right at Graythwaite, and the terrain
model, as the site is set up, gets it badly wrong. The **two-ray model** is the near-range
model: a direct ray plus one ray reflected off flat ground at the tag. The **terrain model** is
ITU-R P.1812 run over a lidar profile, used beyond 250 m ground distance and blended in fully
by 500 m. With one constant offset per tag:

- **Baseline** (the full link model): residuals have a median absolute deviation (MAD) of 9.0 dB
  for tag A and 5.5 dB for tag B, and a 10th-to-90th percentile range of 33 and 26 dB. Almost
  all of that is one trend. The model predicts 2 to 8 dB too much signal from 50 to 300 m and
  16 to 20 dB too little beyond 400 m. Across the blend zone the terrain model's loss exceeds the
  two-ray model's by a median 23 dB (10th to 90th percentile 15 to 30 dB; `variants.csv`).
- **The cause is the site's clutter setting,** forest 15 m high on every lidar point (marked as
  a guess in the site file). With the clutter removed, the terrain model sits a median 2.7 dB
  from the two-ray model in the blend zone, and the residual spread halves: MAD 4.3 and 3.8 dB,
  10th to 90th percentile 16 and 15 dB. The GLO-30 elevation variant improves by almost as
  much, for the same reason: contract section 6, rule 3 sets clutter to zero on GLO-30 points.
- **With the two-ray model alone,** the median residual stays within ±2.2 dB of zero from 50 to
  500 m ground distance for both tags, and within ±0.5 dB between the 200, 300 and 400 ft
  flights. That second number answers the w1-5 puzzle: tag A's signal falls only 2 to 4 dB from
  200 to 400 ft, and the model reproduces it, because the ground reflection's height gain offsets
  part of the extra range.
- **The burrow loss does depend on angle, for tag B only.** Tag B's advantage over tag A is
  20.6 ± 2.4 dB with the drone 60 to 90° above the tag and 9 to 11 dB at every shallower angle
  (two-ray model alone). No variant removes it. Tag A's angle-binned offsets stay within 4 dB of each other at all
  angles. Tag B is heard about 10 dB stronger than predicted when the drone is steeply above it.
- **Tag position does not matter at this precision.** Moving either tag by up to 5 m changes the
  residual MAD by less than 0.7 dB. Moves of up to 40 m change it by less than 0.5 dB on the
  passes within 150 m, where a move matters most.

![Residuals against geometry, baseline](../../validation/cumbria/comparison/figures/residuals_vs_geometry.png)

## What was built

`validation/cumbria/comparison/`:

- `compare.py` runs everything from the committed dataset and the lidar in `~/uavrt_sim_data/`:
  predictions at every pulse, the offset fit, the statistics, nine variants and the tag-position
  search. About 10 minutes with `--wide`, under a minute with `--quick`.
- `figures.py` makes the figures.
- `scenario.yaml` is the baseline scenario.
- Outputs: `pulses_baseline.csv` (every pulse, every component of the prediction), `variants.csv`,
  `angle_bins.csv`, `per_flight.csv`, `position_search.csv`, `position_search_wide.csv`,
  `distance_bins.csv`, `summary.txt`, and eight figures in `figures/`. All committed outputs
  come to 2.3 MB.
- `README.md` lists the files; `requirements.txt` lists matplotlib.

`tests/test_cumbria_comparison.py` has nine tests (below).

## Method, as carried out

**Scenario.** Site `sites/cumbria-graythwaite/site.yaml` unchanged. Tags A and B at their
notebook positions and nominal frequencies (173.705 and 173.874 MHz), 0.05 m above the ground,
horizontal polarization, EIRP 0 dBm, polarization loss 0 (both are constants absorbed by the
offset). Receiver: hanging half-wave dipole, cable loss 0.

**Antenna height below the drone: 5.0 m.** That is the 15 ft (4.57 m) of RG-316 plus a quarter
wavelength (0.43 m at 173.8 MHz) to the middle of the half-wave element, where a point-antenna
model belongs. The dataset's README says only that the whip was trimmed to "about 173 MHz", with
its length not recorded. The contract calls this value the feed point; see "For the coordinator",
item 3. Not checked: where on the drone the cable leaves, relative to the GPS antenna that the
logged position refers to.

**Drone heights** (contract section 9, gap 3): ground at the take-off point from the elevation
model in use, plus 0.3 m for the GPS antenna on the landed drone (not measured; the figure the
w1-5 report and the brief both give), plus the logged height above take-off. Lidar ground at
take-off: 121.18 to 121.19 m above sea level for the three flights (EGM2008). For the GLO-30
variant the GLO-30 ground was used, 118.37 to 118.38 m, so drone and terrain stay on one model.

**Which pulses are fitted.** All 3,247 are predicted and kept in `pulses_baseline.csv`. The fit
and every statistic use the 3,136 with the drone at least 6 m above take-off. Below that the
antenna, 5 m under the drone, is lying on or dragging over the ground, which no part of the
model represents. The 111 left out are on the ground or just lifting off; the receiver heard them
a median 29 dB stronger than the model predicts.

**Measured quantity and offset.** Signal density, `snr_db + noise_dbm_per_hz`, in dBm/Hz. One
offset per tag: the median, over the fitted pulses, of measured minus predicted. Baseline
offsets: −43.0 dB for tag A, −35.3 dB for tag B. The residual is measured minus (predicted plus
offset); positive means the receiver heard more than the model predicts.

**Spread statistics.** MAD is the median of |residual − median residual|. Percentiles are
numpy's linear interpolation. Angle-binned offsets carry the standard error of a median,
√(π/2) × 1.4826 MAD / √n, which assumes roughly normal residuals within a bin.

## Answers to each item in the brief's method

### Predicted against measured, and residuals against geometry

`figures/predicted_vs_measured.png`, `figures/residuals_vs_geometry.png`,
`figures/along_track.png` and `figures/residual_map.png`. Baseline median residual by ground
distance (`distance_bins.csv`):

| Ground distance (m) | 0–50 | 50–100 | 100–150 | 150–200 | 200–250 | 250–300 | 300–400 | 400–500 | 500–700 |
|---|---|---|---|---|---|---|---|---|---|
| Tag A, baseline (dB) | −5.5 | −4.9 | −7.5 | −6.2 | −7.3 | −5.7 | +4.4 | +15.8 | +20.0 |
| Tag B, baseline (dB) | +6.7 | −3.0 | −3.5 | −4.3 | −4.3 | −2.2 | +6.1 | +20.2 | too few |
| Tag A, two-ray alone (dB) | −0.1 | +0.4 | −2.2 | −0.9 | −1.9 | −1.2 | +0.2 | +1.7 | +3.9 |
| Tag B, two-ray alone (dB) | +9.7 | −0.1 | −0.6 | −1.3 | −1.4 | +0.5 | +0.2 | +0.8 | too few |

Against height, the baseline's median residual per flight is +1.3, −0.4 and −0.6 dB for tag A
at 200, 300 and 400 ft, and +0.6, −0.1 and −0.2 dB for tag B (`per_flight.csv`). The model's
change with height matches the measurement to within 2 dB. Against slant range and elevation
angle, the residuals follow the ground-distance trend above, since all three are tied together
at a fixed flight height. The residual map shows the far northern legs, 400 to 600 m from the
tags, in red.

The along-track figure shows the same thing pulse by pulse: on the far legs the prediction dips
to −150 to −160 dBm/Hz while the measurement stays near −130 to −140.

![Measured and predicted along each flight](../../validation/cumbria/comparison/figures/along_track.png)

### Spread of residuals, for the fading model in phase 3

| | MAD, tag A | MAD, tag B | 10th–90th, tag A | 10th–90th, tag B |
|---|---|---|---|---|
| Baseline | 9.0 dB | 5.5 dB | 33.4 dB | 25.8 dB |
| Two-ray alone | 4.1 dB | 3.8 dB | 15.8 dB | 15.2 dB |
| No clutter | 4.3 dB | 3.8 dB | 16.3 dB | 15.1 dB |

The baseline numbers are mostly model error at long range and should not be read as fading. The
two-ray-alone numbers are the better estimate of what phase 3 has to produce. They bound it from
above, because they also hold the model's remaining error, tag position error and the
detector's own SNR scatter. If the residuals were normal, a 15.2 dB range from the 10th to the
90th percentile would be a standard deviation of 5.9 dB (the range is 2.563 standard
deviations); the residuals were not tested for normality. Per flight, the baseline spread
shrinks slightly with height for both tags (tag A MAD 10.3, 9.0, 8.3 dB; tag B 5.9, 5.7,
5.3 dB).

### Does the burrow loss vary with angle?

Yes, for tag B, and no variant explains it. Offsets fitted in bins of depression angle (the
angle below the drone's horizontal at which the tag lies), with the two-ray model alone so that
the far-range error does not mix in (`angle_bins.csv`, `figures/offset_by_angle.png`):

| Depression angle | 0–10° | 10–20° | 20–30° | 30–45° | 45–60° | 60–90° |
|---|---|---|---|---|---|---|
| Pulses, A / B | 404 / 310 | 710 / 684 | 261 / 292 | 116 / 163 | 45 / 78 | 26 / 47 |
| Tag A offset (dB) | −46.3 ± 0.4 | −48.5 ± 0.3 | −50.4 ± 0.5 | −49.4 ± 0.8 | −48.3 ± 0.9 | −48.3 ± 1.9 |
| Tag B offset (dB) | −35.0 ± 0.3 | −39.3 ± 0.2 | −39.3 ± 0.4 | −40.2 ± 0.6 | −37.1 ± 0.8 | −27.6 ± 1.5 |
| B − A (dB) | 11.3 ± 0.5 | 9.2 ± 0.4 | 11.1 ± 0.7 | 9.2 ± 1.0 | 11.2 ± 1.2 | 20.6 ± 2.4 |

The step at 60 to 90° is tag B's alone. Its steep pulses and tag A's sit at the same angles
(medians 68.5° and 68.2°) and the same ground distances (medians 37 and 34 m), so the drone
antenna's pattern treats them alike. In the baseline the B − A difference reads 1.3 and 4.7 dB
at 0 to 20°, but that is the terrain model's error: tag A's shallow pulses are farther away than
tag B's.

Every variant gives B − A at 60 to 90° between 20.6 and 22.5 dB, against 8.8 to 14.6 dB at 20
to 60°. The isotropic drone antenna moves tag B's steep offset into line (−36.1 dB) but pushes tag
A's out (−57.4 dB against about −50), so it trades one misfit for another. Tag moves up to 40 m
do not help (below).

What could cause it, none of it tested here: the tag's own pattern (the model treats the tag
as isotropic, but a horizontal whip radiates most strongly broadside, which includes straight
up; contract section 9, gap 5), or an opening above tag B's rocks that tag A's root ball lacks.
A drone-antenna effect such as swing filling the dipole's null would show on both tags, and it
does not.

### Pulses predicted above −90 dBm at the receiver input

48 pulses, all tag B on the 200 ft flight, 18 to 93 m ground distance. "Predicted at the
receiver input" is predicted plus offset plus 15.2 dB for one 33.2 Hz frequency bin (dataset
README); that conversion is approximate. Their residuals: median −2.7 dB, MAD 4.9 dB, against
+0.1 and 5.6 dB for tag B's other pulses (`per_flight.csv`). They are drawn as open diamonds in
`figures/predicted_vs_measured.png`. Judged by measurement instead (density + 15.2 dB above
−90 dBm), 80 pulses qualify, all tag B, on all three flights, with a median residual of
+6.1 dB.

Could not tell whether the receiver compresses. Choosing pulses by their prediction biases the
residual negative, and choosing by measurement biases it positive, so neither number isolates
compression. The bench test of the Airspy Mini above −90 dBm is still the way to settle it.

### Variants, by residual spread

Each changes one thing from the baseline (`variants.csv`, `figures/variant_spread.png`):

| Variant | Offset A / B (dB) | MAD A / B (dB) | 10th–90th A / B (dB) |
|---|---|---|---|
| Baseline: lidar, horizontal, 0.05 m, wet ground, dipole | −43.0 / −35.3 | 9.0 / 5.5 | 33.4 / 25.8 |
| GLO-30 elevation only | −46.1 / −36.7 | 4.5 / 4.1 | 18.3 / 16.9 |
| Vertical polarization at the tag | −61.3 / −53.8 | 7.9 / 4.9 | 29.5 / 22.9 |
| Tag 0.3 m up | −55.0 / −47.4 | 9.0 / 5.5 | 33.1 / 25.5 |
| Tag 1 m up | −61.5 / −54.6 | 9.2 / 5.9 | 31.6 / 26.4 |
| Medium dry ground | −44.7 / −37.0 | 9.0 / 5.5 | 33.2 / 25.6 |
| Isotropic drone antenna | −42.1 / −34.7 | 9.5 / 5.7 | 35.0 / 26.3 |
| Extra: site clutter removed | −47.8 / −37.9 | 4.3 / 3.8 | 16.3 / 15.1 |
| Extra: two-ray alone | −48.3 / −38.3 | 4.1 / 3.8 | 15.8 / 15.2 |

The last two are not in the brief. I added them as diagnostics, to find where the far-range
error comes from; they change scenario settings, not models, and nothing adopts them.

- **Elevation.** GLO-30 halves the spread, but for the clutter reason above, not because its
  terrain is better. It is a surface model, so the link module gives its points zero clutter.
- **Polarization, tag height, ground.** Each moves the offset (tag height by up to 19 dB, since
  a tag higher up is predicted stronger) and changes the MAD by at most 1.1 dB and the 10th to
  90th percentile range by at most 3.9 dB, because the far-range error swamps them. Within the two-ray range they are not separately
  resolved by this comparison.
- **Drone antenna.** Isotropic is slightly worse than the dipole for both tags.
- **Tag positions** (`position_search.csv`, `figures/position_search.png`). On a 1 m grid within
  5 m, the best move improves tag A's MAD from 9.0 to 8.4 dB (4 m west, 3 m north) and tag B's
  from 5.5 to 5.4 dB. On the passes within 150 m, the improvement is under 0.1 dB for both. On a
  5 m grid within 40 m (`position_search_wide.csv`, beyond the brief), the close passes improve
  by at most 0.4 dB, at the edge of the grid. Over all pulses the wide search does better:
  tag A's MAD drops from 9.0 to 7.0 dB for a move 20 m north and 5 m west, and tag B's from 5.5
  to 4.8 dB for a move 25 m east and 30 m north. Those all-pulse gains come from trading against
  the far-range error, so they are weak evidence of position. Tag B's direction does agree with
  the field-review prototype, which put its strongest signal 22 to 41 m northeast of the
  recorded position (`validation/cumbria/tags.yaml`). Moved positions were not adopted.

![Offsets by angle](../../validation/cumbria/comparison/figures/offset_by_angle.png)

## How it was checked

`tests/test_cumbria_comparison.py`, nine tests:

- the offset fit is the median of differences and skips infinite predictions;
- the spread statistics on a hand-computed sample;
- the median's standard error against the normal-theory formula, on a 20,001-point sample laid
  on normal quantiles;
- angle-binned offsets recover a known angle-dependent offset;
- drone height follows contract section 9, gap 3, on a flat stand-in elevation model;
- the pulse loader's signal density equals SNR plus noise on the first row, and 3,247 pulses load;
- the scenario's tags match `tags.yaml` (positions, frequencies) and the baseline settings;
- each variant differs from the baseline in exactly one of site, tags, receiver or propagation;
- every 97th pulse re-predicted from scratch matches `pulses_baseline.csv` to the file's two
  decimals. This one needs the lidar and skips without it, so it runs on Michael's Mac and not
  on GitHub.

`python -m pytest -m "not network"`: 479 passed, 5 deselected.

Checked by eye, not by a test: every figure, after rendering, and every number in this report
against the committed outputs of the final run (`summary.txt`, `variants.csv`,
`distance_bins.csv`, `angle_bins.csv`, `per_flight.csv`).

Not checked:

- whether the residuals are normal (the 5.9 dB standard deviation above assumes it);
- the 0.3 m GPS antenna height and the 5.0 m antenna drop, neither measured;
- anything about the receiver's linearity above −90 dBm;
- whether the 15 m forest clutter matches the land cover between the tags and the flown area.
  I did not look at imagery.

## For the coordinator

1. **The far model, as the Graythwaite site is configured, is the largest error in the
   comparison.** With `clutter: {clutter_class: forest, height_m: 15}` on every lidar point,
   P.1812 predicts a median 23 dB more loss than the two-ray model where the two are blended,
   and the median residual climbs by about 22 dB from 250–300 m to 400–500 m. Without the clutter the two models
   agree to a median 2.7 dB and both match the measurement. My recommendation: before the site
   clutter is used for anything else, check it against land cover (the flown area may be partly
   open), and look at how P.1812's intermediate-point clutter treats a tag lying under a canopy
   edge, which ties in with contract section 9, gap 6. This is a site and contract question, so
   I changed neither. The case against acting on one site: two tags and three flights over one
   hillside are a small sample, and a forested path elsewhere may well need the clutter loss.
2. **`validation/cumbria/flights.yaml` is not valid YAML as a whole.** Line 29 has
   `'ros2enable: false'` inside an unquoted value, so `yaml.safe_load` raises. `compare.py`
   parses only the `flights:` list, which loads on its own. Quoting that value in w1-5's build
   script (and regenerating) would fix it.
3. **Which point `height_below_drone_m` names.** `AntennaSpec` says the feed point. The link
   module treats the antenna as a point, and for a half-wave dipole the point that fits is the
   middle of the element, a quarter wavelength below the feed of an end-fed whip. I used the
   middle (5.0 m rather than 4.57 m). The difference is under 0.1 dB at these ranges, but the
   contract could say which.
4. **Tag B's steep-angle excess** (about 10 dB, 60 to 90° only) is the strongest evidence so
   far for contract section 9, gap 5: the tag is modeled as an isotropic radiator, and a
   horizontal whip is not. Worth keeping in view when the vector polarization treatment is
   planned.
5. **Fading spreads for phase 3:** with the two-ray model alone, residual MAD 3.8 to 4.1 dB and
   10th-to-90th percentile range 15.2 to 15.8 dB per tag, an upper bound on shadowing plus fast
   fading plus everything else the model misses.
6. **Packages:** matplotlib only, listed in `validation/cumbria/comparison/requirements.txt`,
   not in `pyproject.toml`. `compare.py` imports it only when drawing, so the tests run without
   it.
7. **Blend distances.** Here the two-ray model alone stays within 4 dB in median out to 600 m,
   past `blend_end_m` (500 m). One site does not justify moving the blend, so this is a note,
   not a request.

## For Michael

1. **Land cover between the tags and the northern legs.** Is it forest all the way (and roughly
   how tall), or open ground with woodland patches? The far-range misfit depends on it.
2. **Tag B's burrow.** Was the space above tag B under its rocks open, or the tag's whip
   pointing upward, in a way tag A's root ball was not? Tag B is heard about 10 dB stronger than
   the model predicts only when the drone is almost overhead.
3. **The bench test above −90 dBm** still matters: 80 of tag B's pulses measured stronger than
   that, and this comparison cannot tell whether the receiver compressed on them.
