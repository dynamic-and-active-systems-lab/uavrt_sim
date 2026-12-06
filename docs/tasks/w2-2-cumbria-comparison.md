---
description: "Task w2-2: compare predicted and measured signal for the Graythwaite validation flights"
---

You are task w2-2 (task id `w2-2-cumbria-comparison`) in `~/Developer/uavrt_sim`. Before
anything else, make your own worktree and branch, `w2-2-cumbria-comparison`, as `CLAUDE.md`
describes under "Your branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`, then `docs/INTERFACES.md`: sections 2, 3, 6 and 9 above all.
2. `DESIGN.md` section 13, "Validation against the Cumbria flights": the plan this task carries
   out.
3. `docs/reports/w1-5-cumbria-dataset.md`, including the coordinator's response at the end, and
   `validation/cumbria/README.md`, `tags.yaml`, `flights.yaml`: the measured data and every
   caveat about it.
4. `uavrt_sim/models/link.py` and `sites/cumbria-graythwaite/site.yaml`.
5. `~/Developer/uavrt/docs/WRITING_RULES.md`.

## What this task is

The first test of the simulator against reality: at each confirmed pulse of the three Graythwaite
surveys (200, 300 and 400 ft over two tags under rocks and a root ball), predict the received
power with `link.Link` and compare it with what the receiver measured. The aim is to learn how
well the model's shape (how signal changes with position, distance, angle and height) matches,
not to make it fit. **Do not change any model.** Fit only what the brief allows below, and
report everything else as found.

**You own** (besides your report): `validation/cumbria/comparison/` (scripts, a scenario file,
small result tables, figures, and a `requirements.txt` for anything beyond the project's
dependencies) and `tests/test_cumbria_comparison.py` if you write tests.

**Pre-approved packages:** `matplotlib`, for figures; list it in
`validation/cumbria/comparison/requirements.txt`, not in `pyproject.toml`.

## Method

1. **Scenario.** On `sites/cumbria-graythwaite/site.yaml`, one tag per test tag from
   `validation/cumbria/tags.yaml`: its position and frequency, height above ground 0.05 m,
   horizontal polarization (contract section 6, rule 2), and an EIRP of 0 dBm (a placeholder; see
   step 4). Receiver: the hanging half-wave dipole (the PHW150C is an end-fed half-wave), hung
   `height_below_drone_m` below the drone's position by the 15 ft (4.6 m) cable plus whatever the
   dataset's README says about the whip; cable loss 0 (absorbed by the offset).
2. **Drone heights:** contract section 9, gap 3. Drone height above sea level = the lidar's
   ground at the take-off point + the GPS antenna's height on the landed drone (about 0.3 m; say
   what you used) + `drone_above_takeoff_m`. Not the logged GPS height, which reads 5 to 6.5 m
   high.
3. **Predictions:** `link.Link(scenario).received_power` at every pulse in
   `validation/cumbria/pulses.csv`, with the logged attitude. Keep every component of the result.
4. **Measured quantity:** signal density in dBm/Hz, `snr_db + noise_dbm_per_hz` (w1-5 report,
   item 4). Compare it with the predicted received power through **one constant offset per tag**,
   fitted (state how: median of differences is a good default). The offset absorbs transmit
   power, the frequency-bin conversion, cable loss and an angle-independent burrow loss.
5. **What to look at,** per tag and per flight:
   - predicted against measured, and residuals against slant range, elevation angle at the drone,
     height and ground distance;
   - the spread of residuals (median absolute deviation and the 10th to 90th percentile range), to
     set against the fading spreads phase 3 will need;
   - **whether the burrow loss varies with angle** (w1-5, item 5): offsets fitted in bins of
     elevation angle, with their uncertainty. If tag B's advantage over tag A changes from about
     20 dB at steep angles to about 10 dB at shallow ones, say whether any variant below explains
     it;
   - pulses predicted above -90 dBm at the receiver input, flagged as outside the Mini's bench
     tests, kept in the comparison and shown separately.
6. **Variants,** each run in full and compared by residual spread, not by eye. Change one thing at
   a time from the baseline:
   - elevation: lidar first (baseline) against GLO-30 only (`scenario.with_elevation`);
   - polarization: horizontal (baseline) against vertical;
   - tag height: 0.05 m (baseline), 0.3 m, 1 m;
   - ground: `wet_ground` (baseline), `medium_dry_ground`;
   - drone antenna: half-wave dipole (baseline) against isotropic;
   - tag positions moved by up to 5 m (their stated accuracy): does the fit improve a lot for a
     small move? Report it, but do not adopt moved positions.

## Outputs

In `validation/cumbria/comparison/`: the script that does all of the above from the committed
dataset and the lidar in `~/uavrt_sim_data/` (re-runnable); a per-pulse CSV of predictions and
residuals for the baseline; a summary table of every variant; and figures as PNG (predicted
against measured, residuals against angle and range, and the measured and predicted values along
each flight track). Keep the committed outputs small (under about 5 MB in total).

## Done when

The comparison runs end to end, every item in Method has an answer in the report (including
"could not tell" where that is the answer), the offline tests pass, and the report is written,
committed, pushed and opened as a draft pull request (`CLAUDE.md`, "Finishing"). Put two or three
of the most telling figures in the pull request description.

## Out of scope

Changing any model or the contract, fitting anything beyond the per-tag offsets (and the
angle-binned offsets used only as a diagnostic), fading, and the signal volumes (task w2-1).
