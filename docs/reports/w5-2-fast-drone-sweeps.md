# w5-2-fast-drone-sweeps: the kinematic drone, the search-algorithm interface, the batch runner and the two short misses

**Status:** Done. **Date:** 2026-12-18. **Branch:** w5-2-fast-drone-sweeps.
**Commit:** see the pull request (the work is 3c9feac; the phase-3 summary and this report follow). **Pull request:** draft, opened from this branch.

A search algorithm can now fly a simulated drone step by step, hearing only the reports that reach
the ground station. The batch runner ran phase 3's test unattended: 360 trials of a lawnmower survey
at Graythwaite in 60 s on 12 processes, about 1.7 s a trial. Every trial reran from its folder alone
with every file the same (all 360 checked).

The two kinds of short miss are in, and one of them is wrong as the contract states it. Reports lost
on the radio link at Cumbria's measured rate (8 in 4,861) give single misses at the field's rate:
7 [4, 10] simulated over the five Cumbria flights, 7 real. But confirming found segments at the flat
97.9% the contract now asks for gives 8 [3, 13] double misses and 22 [16, 28] triples, where the
field had 1 and 1. It also loses 9 to 14 more pulses per flight and tag. The 97.9% comes from w4-2's
mixed-level runs, where each pulse's level was drawn independently. At steady levels the same
detector confirmed 7,983 of 7,985 such segments (99.97%), and that share gives 0 [0, 1] doubles and
triples. I recommend the steady share until confirmation is measured against pulse-to-pulse
variation (item 1 under "For the coordinator").

**Words used below.** A **segment** is the stretch of samples uavrt_detection searches for three
pulses at a time. A segment is **found** when the detector sees the pulses in it, and
**confirmed** when it also accepts them as the tag's; only confirmed segments are reported.
**P/N0**: a pulse's power over the noise density, dB-Hz. **Detected**: confirmed by the detector on
the drone. **Reported**: in the ground station's pulse log. **Lost**: detected but dropped on the
radio link to the ground. A **run folder** is the folder one simulation writes (inputs, truth log,
pulse log). A **pose table** is the drone's track as a CSV file, one row per time. A **trial** is
one run in a sweep. Simulated values are the median with the 5 to 95% range in brackets.

## What was built

All in `uavrt_sim/fast/`, with new tests and `examples/fast/`:

- `detection.py`, `chain.py`, `logs.py`, `run.py` (w5-1's, changed): the two short misses, a
  `report_lost` truth-log column, and one chain step per pose-table row.
- `kinematic.py` (new): the kinematic drone.
- `sim.py` (new): the interface a search algorithm calls, and `fly()`.
- `sweep.py` (new): the batch runner and `verify`.
- `__main__.py`: `uavrt-sim fast fly`, `fast sweep` and `fast verify` beside w5-1's replay command.
- `examples/fast/`: the two example algorithms; the phase-3 sweep file and its summary
  (`phase3/index.csv`, `phase3/summary.txt`, made by `phase3_summary.py`); and the replay rerun
  (`replay_short_misses.py` and its results). The rerun is not an example, but `validation/` was
  outside my files.
- Tests: `test_fast_kinematic.py` (12), `test_fast_sim.py` (7), `test_fast_short_misses.py` (6),
  `test_fast_sweep.py` (7), one new in `test_fast_detection.py`.

### 1. The two short misses

- **Confirmation share.** A found segment after a found one is confirmed with probability
  4,350 / 4,442 = 0.9793, read at run time from w4-2's `grouping/confirmation_rule.csv`, and never
  after a miss. It reuses the segment's one uniform draw u: found is u < p, confirmed is u < p × 0.9793.
  Given found, u/p is uniform, so the share is exact whatever p is, and no other draw moves. A test
  checks that with the share, the reported pulses are a subset of those reported without it, for
  the same seed. A share of 1 gives back w5-1's model.
- **Radio-link loss.** After the detection model, each report the detector sends is dropped with
  probability `receiver.report_loss_fraction`, one draw per report from stream `report_link/<tag id>`.
  Nothing is drawn at 0. A lost pulse stays in the truth log with `reported` 0 and the new column
  **`report_lost`** 1; `reported_snr_db` holds the detector's SNR whenever either is 1. A lost
  pulse_detector fold report takes its fold's pulses with it. Detection draws were already on
  `detection/<tag id>`.
- **Cumbria's loss.** 8 / (4,853 + 8) = 0.00165. The 8 pulses were confirmed on the drone and never
  logged on the ground (w5-1's `results/radio_drops.txt`). The 4,853 are the compared pulses heard in
  the five flights. Only holes of 1 to 3 pulses were searched for drops, so this is a lower bound.

The replay was rerun with three settings (`examples/fast/replay_short_misses.py`; tables in
`replay_short_misses/<setting>/results/` in replay.py's own format). Misses are over all five flights
and both tags. Simulated values are over 50 totals; each total adds the five flights at different
seeds, because replay.py gives every flight seeds 0 to 49, and one seed's flights share their draws.

| Missed runs of | 1 pulse | 2 pulses | 3 pulses | 4 to 6 |
|---|---|---|---|---|
| Real | 7 | 1 | 1 | 4 |
| w5-1's rules, stepped per row | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 8 [3, 13] |
| Contract: 97.9% and loss 0.00165 | 7 [4, 10] | 8 [3, 13] | 22 [16, 28] | 9 [3, 15] |
| Steady share 99.97% and loss 0.00165 | 7 [5, 10] | 0 [0, 1] | 0 [0, 1] | 8 [3, 13] |

How much the other replay results moved (`replay_short_misses/moved.txt`, fitted noise floor):

- **w5-1's rules, stepped per row.** Every table is byte for byte w5-1's.
- **Contract.** Pulses heard drop by 9 to 14 per flight and tag, all but tag A on the long-range
  flight, which hears none either way. That moves the surveys away from the field: 300 ft tag A
  now 503, where the field heard 535 and w5-1 simulated 517. Median SNRs move by at most 0.11 dB.
- **Steady share.** Heard counts move by 0 or 1 pulse; median SNRs by at most 0.03 dB.

The same split shows in w4-2's bench data. With the measured share, w5-1's steady-level check fails:
at 29 dB-Hz and above the model reports about 98% of pulses, below the measured 95% intervals
(0.987 to 1.0) at 47 of 96 levels. That test now runs with share 1, which is what it tests (the
found curves). On the mixed-level runs the share helps: worst cell 0.080 from the measured share
(w5-1: 0.087), mean bias +1.5 points (w5-1: +3.1).

### 2. The kinematic drone (`kinematic.py`)

- **Frame and commands.** A point mass in the take-off point's east-north plane. It holds height
  above take-off, as PX4 holds altitude; heights above sea level follow gap 3. Commands are GoTo
  (latitude, longitude, height above take-off or above sea level, speed, yaw), Hold (brake at the
  acceleration limit and stay), Velocity, and End.
- **Motion.** Integrated every 0.02 s. The wanted speed toward a target is min(limit, sqrt(2 a d)),
  the speed from which it can still stop, and the acceleration is limited in size.
- **Default limits.** PX4 v1.14.3, the Cumbria drone's firmware (commit 1dacb4c, read from
  `mc_pos_control_params.c`): MPC_XY_CRUISE 5 m/s, MPC_XY_VEL_MAX 12 m/s, MPC_ACC_HOR 3 m/s², MPC_Z_V_AUTO_UP
  3 m/s, MPC_Z_V_AUTO_DN 1.5 m/s, MPC_ACC_UP_MAX 4 m/s², MPC_ACC_DOWN_MAX 3 m/s², MPC_YAWRAUTO_MAX
  45 deg/s. All can be overridden. PX4's jerk limit is left out.
- **Heading.** Along the horizontal velocity above 0.5 m/s, unless commanded, turning at the yaw-rate limit.
- **Roll and pitch.** From the last tick's acceleration: tilt = arctan(a_horizontal / (g + a_up)),
  which is arctan(a / g) in level flight (Corke, *Robotics, Vision and Control*, 2nd ed., 2017,
  section 4.2). The brief gave arctan(a / g); I kept the vertical term because it is the same force
  balance. No antenna swing.
- **Minimum height above ground.** 10 m by default (the simulator's own value, not PX4's). The
  vertical target is raised to 10 m above the highest ground under the drone and up to 5 s ahead,
  looked up every 0.5 s in the site's elevation model. run.json gives the lowest height above
  ground (`min_agl_m`) and the time spent more than 0.5 m under the 10 m (`below_min_agl_s`).
- **Pose table.** Written at 10 rows a second by default. Each row is rounded as the file holds it
  before the chain sees it, so a replay of the written table is bit-identical to the flight.

### 3. The interface (`sim.py`)

`Sim(scenario, out_dir, limits=..., pose_rate_hz=10, start_above_takeoff_m=0, start_yaw_deg=0,
start_utc=...)`:

- The take-off point is the scenario's `takeoff` (gap 10).
- `start()` gives the first Update. `command(cmd)` sets the command. `advance(step_s)` flies a whole
  number of pose rows and returns an **Update**: `t_s`, `state` and `reports`.
- The state is a **DroneState**: time, latitude, longitude, heights above sea level, above take-off
  and above ground, velocity east, north and up, roll, pitch, yaw, and `at_target`.
- The reports are the **GroundReports** that reached the ground station in the step: `t_s` (the
  pulse's start), `received_s`, tag id and TagTracker number, frequency, SNR, noise density, and the
  drone's pose as the pulse log records it. Nothing from the truth.
- `finish(algorithm_info)` writes the run folder. It holds w5-1's files, plus `commands.csv` (one row
  each time the command changes) and run.json's `algorithm` block (spec, name, version, settings,
  summary, the source file's SHA-256) and `drone` block (limits, rates, height checks).

An algorithm is an object with `step(update) -> command or None`; optional `name`, `version`,
`settings` and `summary()`. `fly(scenario, algorithm, out_dir, duration_s=, step_s=)` runs the loop.

**Delay.** A report arrives once its segment is decided, at the step after the segment's third
pulse. On the synthetic site, with 1.505 s pulse intervals and 1 s steps, the delay from the pulse's
start was 1.55 s at the median (5 to 95%: 0.01 to 3.10 s), always within 2 intervals plus one step.
This is the model's delay. The real detector's is not measured, and gap 8's 0.25 s clock lag is not added.

### 4. The examples

These show the interface; they are not results.

- **`Lawnmower`.** East-west lines over a box, then home. Its estimate of each tag's position is the
  drone's position at the strongest report.
- **`TowardStrongest`.** One leg out; then to where the strongest report of one tag was heard, a
  circle, and an end there. On the synthetic flat site it ended 15.5 m from tag A in the one run
  the test makes.

### 5. The batch runner (`sweep.py`)

Its format is under "For the coordinator", item 3. Trials run on a stated number of processes.
Finished trials are skipped on rerun. A failed trial is recorded and the sweep goes on.
`uavrt-sim fast verify FOLDER [--random N]` reruns run folders from themselves and compares every
file except `created_utc` lines.

### 6. Phase 3's test

`examples/fast/phase3_graythwaite.yaml`, run as `uavrt-sim fast sweep ... --processes 12` on Michael's Mac (14 cores):

- **Setup.** The Graythwaite site and both tags from w5-1's 200 ft replay scenario (fitted EIRPs,
  w4-1's fading, Cumbria detection settings), the measured radio loss, and the contract's 97.9%
  share. The lawnmower flew the real survey's box: lines from 128 m south to 299 m north of
  take-off, 100 to 565 m east, 61 m apart, at 6.7 m/s.
- **Swept.** 2 heights (61 and 121.9 m) × shadowing sigma (2.9, 3.65 and 4.4 dB) × K (-3, -0.5 and
  +2 dB) × 20 seeds = 360 trials.
- **Time.** 360 done, 0 failed, in 60 s (66 s for the whole command). Per trial in a worker: 1.7 s
  [1.6, 2.1], up to 7 s for a worker's first trial, which builds the link model; about 1.2 s on its
  own. Each flight lasts 719 to 739 s, so a trial runs about 430 times faster than real time on one
  core. The sweep folder takes 302 MB.
- **Reproduction.** All 360 trials reran from their folders alone, every file the same, each with a
  fresh link model where the sweep's workers had reused theirs.

Pulses reported per trial, from `phase3/summary.txt` (about 484 sent per tag):

| | Tag A | Tag B |
|---|---|---|
| All trials | 464 [450, 478], 436 to 481 | 468.5 [457, 482], 452 to 486 |
| 61 m / 121.9 m | 458 / 472 | 465 / 478 |
| Sigma 2.9 / 3.65 / 4.4 dB | 466 / 465 / 463 | 468.5, the same at each |
| K -3 / -0.5 / +2 dB | 463 / 464 / 466 | 468.5, the same at each |
| Lost on the radio link | 1 [0, 2] per trial | 1 [0, 2] per trial |

Tag B is strong everywhere over this box. Its misses come only from the confirmation share and the
radio loss, whose draws are the same for a given seed, so its counts do not change with sigma or K.
The lawnmower's crude estimate fell 92 m [36, 224] from tag A and 104 m [44, 190] from tag B.

## How it was checked

- **Offline tests.** `python -m pytest -m "not network"`: 164 passed (131 before, 33 new), including
  `tests/test_contract.py`. Each test states its tolerance.
- **Reproduction.** A flown run reruns from its folder byte for byte (`test_fast_sim.py`). In
  sweeps: 3 trials (`test_fast_sweep.py`), then all 360 phase-3 trials (`uavrt-sim fast verify`).
- **What the algorithm hears.** Exactly the pulse log's records, to 6 decimals (`test_fast_sim.py`).
- **The drone.** Each speed and acceleration limit holds to 1e-9. A 500 m leg takes d/v + v/a within
  0.2 s. Tilt matches arctan(3 / 9.80665) within 0.006 degrees. Hold stops within 0.1 m of
  v² / 2a. It stays within 0.5 m of the 10 m floor over a 1-in-10 slope, and a cliff it cannot
  climb shows in `below_min_agl_s`. Pose rows equal the written table to the bit
  (`test_fast_kinematic.py`).
- **Radio loss.** The lost share is within 4 binomial standard errors of 0.2. Adding a tag leaves
  the other tags' losses unchanged. The detector's decisions don't change with the loss
  (`test_fast_short_misses.py`).
- **w5-1's replay check.** `validation/fast_replay/replay.py --check` now fails on four tables
  (heard, runs, SNR quantiles, summary), as expected: they were made under the old confirmation
  rule. Its run-folder check passes. With w5-1's rules and per-row stepping, all its tables come
  out byte for byte (`replay_short_misses/stepping-only/`).
- **Not checked.**
  - The real detector's report delay.
  - The drone against a real PX4 track. Its limits are PX4's defaults; the Cumbria flights used
    their own mission speed.
  - Confirmation against pulse-to-pulse level spread (no such table exists).
  - Whether the radio loss depends on range or signal.
  - The kinematic drone on terrain steep enough to break the floor at a real site.
  - The `pulse_detector` path inside `Sim` (tested only through `simulate`).
  - The examples beyond the runs quoted.

## For the coordinator

1. **The confirmation share (decision needed).** Section 13's flat 97.9% makes 8 doubles and 22
   triples where Cumbria had 1 and 1, takes 9 to 14 pulses per flight and tag, and fails w5-1's
   steady-level check. w4-2's data split by what varies:
   - mixed runs, level drawn per pulse: about 98% at every mean level from 24 to 35 dB-Hz;
   - steady runs: 7,983 of 7,985 at 29 dB-Hz and above;
   - the field: 2 unconfirmed segments among roughly 1,700 found after found, about 99.9%.

   So unconfirmation follows the pulse-to-pulse spread, not the level. I recommend the steady
   share, 0.9997, from w4-2's segments (`data/uavrt_segments.csv.gz`, `ca-` and `cb-` runs at
   29 dB-Hz and above). It is closest to the field (0 [0, 1] doubles and triples, real 1 and 1). The
   case against: it is the steady-signal number, and fading gives some spread. A later task could
   measure the share against the spread within a segment, or feed w4-2's detector Cumbria-like
   fading. I built the contract's rule. Changing it is one argument: `FastChain(confirm_share=...)`
   today, or a scenario key if the contract wants one.
2. **The algorithm interface,** proposed for section 13, "The drone":
   > **Kinematic** (task w5-2, `fast/kinematic.py`): a point mass in the take-off point's
   > east-north plane, holding height above take-off, commanded by `GoTo(lat_deg, lon_deg,
   > above_takeoff_m | amsl_m, speed_m_per_s, yaw_deg)`, `Hold(yaw_deg)`,
   > `Velocity(east_m_per_s, north_m_per_s, up_m_per_s, yaw_deg)` and `End()`, within `Limits`
   > whose defaults are PX4 v1.14.3's multicopter mission parameters. It draws no random numbers.
   > Its rows (10 a second by default) are rounded as the pose table holds them before the chain
   > sees them.
   >
   > **The search algorithm** (`fast/sim.py`) is an object with `step(update) -> command or None`.
   > An Update holds `t_s`, `state` (time, position, heights above sea level, take-off and ground,
   > velocity, attitude, at_target) and `reports`: the pulse-log records that reached the ground
   > station during the step (time, tag id and number, frequency, SNR, noise density, the drone's
   > pose), each with `received_s`. It never sees the truth log. The run folder adds `commands.csv`
   > and run.json's `algorithm` and `drone` blocks.
3. **The sweep file,** proposed as a new subsection of section 13: the keys `name`, `scenario`,
   `set`, `algorithm: {class, settings}` or `poses`, `flight: {duration_s, step_s, pose_rate_hz,
   limits}`, `vary` (dotted paths into the scenario, `tags[i]` or `tags[id]`, or
   `algorithm.settings.<key>`, each a list or `{from, to, count}`) and `seeds` (a count or a list).
   Optional `processes`. Trials run over every combination in file order, the seeds varying
   fastest. The sweep folder holds `sweep.yaml`, `index.csv` and `trials/tNNNNN/` (a run folder
   plus `trial.json`). Full text in `sweep.py`'s docstring.
4. **Contract additions this needs:**
   - truth-log column `report_lost` (section 7, the fast simulator's added columns);
   - run.json's new `counts` names (`detected`, `report_lost`, `reports_lost`) and keys
     (`confirm_share`, `report_loss_fraction`, `algorithm`, `drone`);
   - the rule that a run folder steps the chain once per pose-table row (`chain.py`'s docstring),
     which makes a flown run and its replay identical;
   - unit suffixes for rates, which section 1 lacks: I used `_m_per_s`, `_m_per_s2` and `_deg_per_s`.
5. **Stale replay results.** `validation/fast_replay/results/` was made under the old rule, so
   `replay.py --check` fails until it is regenerated. Two choices: rerun replay.py once item 1 is
   decided (and have `make_inputs.py` put the loss into its scenarios), or move
   `examples/fast/replay_short_misses.py` and its results under `validation/fast_replay/`.
6. **`min_agl_m` says little.** At Graythwaite it is 11.2 m in every trial: it catches the climb-out
   just past the 10 m floor. `below_min_agl_s` (0 s in every trial) is the useful number. A better
   definition (say, from the first GoTo reached) is a small change if wanted.
7. **Smaller points.**
   - The `drone` random stream stays unused.
   - A flight's `start_utc` defaults to 2026-01-01T00:00:00.000Z, so a run does not depend on when
     it was made.
   - Sweep workers reuse one link model for scenarios that differ only in seed, fading, name and
     the receiver's noise floor, loss and detector (verified by the 360 reruns).
   - No packages were added to `pyproject.toml`.

## For Michael

Nothing.
