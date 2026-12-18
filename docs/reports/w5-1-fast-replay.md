# w5-1-fast-replay: the fast simulator's core, and a replay of the Cumbria flights

**Status:** Done. **Date:** 2026-12-18. **Branch:** w5-1-fast-replay.
**Commit:** 7f3fc3b (the work; this report added after). **Pull request:** draft, opened from this branch.

On the three surveys, flown within 750 m of the tags, the simulated pulse logs come close to the
real ones. Pulses heard per tag fall within 0 to 18 pulses of the real counts (out of about 500),
always inside or within 5 pulses of the 5 to 95% range over 50 seeds. The reported SNR's median
is within 1.3 dB, and its 5 to 75% points within 1.8 dB. Further out the simulator hears too little.
On the range line it hears 422 of tag A's pulses where the drone heard 502, and from 500 to 1,000 m
only 28 where the drone heard 104. On the long-range flight (1.5 to 2.2 km) it hears none of tag A's
pulses (real: 70) and 470 of tag B's (real: 646). Close in, it reports SNRs up to 8.5 dB too high.
That pattern is the link model's, not the simulator's: the prediction falls too fast with distance,
which w4-2 already saw as a slope of 0.52 to 0.95 dB of measurement per dB of prediction. Lowering the
noise floor by w4-2's 8.2 dB fixes the far counts (long-range B 633, A 58, range line A 474) but
raises every survey's median SNR by about 8 dB, so a constant offset cannot be the explanation. Two
differences belong to the simulator itself. Its misses come in chunks of 4 or more pulses, where the
real logs also have 7 single, 1 double and 1 triple miss. The drone's own detector logs show that 8 of
those 12 pulses were confirmed on the drone and lost on the way to the ground station, and the other 4
were found but not confirmed at strong signal, which the detection model's always-confirm rule leaves
out. And one noise floor per flight misstates tag A's SNR by 0.4 to 2.7 dB, because tag A sat at the
channel's edge, where the noise is lower.

**Words used below.** P/N0: a pulse's power while on over the noise density at the detector's
input, dB-Hz. A **segment** is the stretch of samples uavrt_detection searches for three pulses at
a time; a **group** is a segment it confirmed. **Reported**: sent on by the detector and written to
the pulse log. **Compared pulses**: those inside a flight's pose table (the drone's track, one row a
second) with the drone at least 6 m above take-off. Simulated values are the median over 50 seeds
with the 5 to 95% range in brackets.

## What was built

A new package, `uavrt_sim/fast/`, run as `python -m uavrt_sim.fast SCENARIO POSES [--out FOLDER]`
or `--rerun RUN_FOLDER --out FOLDER`:

- `detection.py`, the detection model for both detectors, reading w4-2's tables in
  `validation/detection/` at run time (folder `$UAVRT_DETECTION_TABLES` to override);
- `chain.py`, the chain per pulse: pulse trains, the drone's pose, rf_prop's batched link plus its
  fading field, the level jitter, P/N0, detection; it steps forward in time;
- `drone.py`, the pose table and the replay drone; `logs.py`, the truth log and TagTracker's pulse
  log; `run.py`, one run and its folder; `synthetic.py`, a flat test site needing no downloads;
- tests `tests/test_fast_detection.py`, `test_fast_chain.py`, `test_fast_run.py`, `test_fast_drone.py`;
- `validation/fast_replay/`: `make_inputs.py` (pose tables, scenarios, `inputs.csv`), `replay.py`
  (5 flights x 2 noise variants x 50 seeds, tables, figures, `--check`), the inputs, `results/`,
  `figures/` and a README.

### 1. The detection model

uavrt_detection is w4-2's group model. Segments of three pulses start every 2.878 pulse intervals
at a random phase. A segment is found with the measured chance at the linear mean of its pulses'
P/N0, from the search rows after a miss and the other rows otherwise. A found segment is confirmed if
the one before was found, and a confirmed segment reports its three pulses, none twice. The segment
table pools tag A's and tag B's settings, as w4-2 did, since they differ only in frequency offset.
The reported SNR is P/N0 minus the table's median difference at that level. Its error is drawn so
that the reported level (SNR plus noise) scatters by the table's `level_sd_db`, the detector's
1.0 dB share of the pulse-to-pulse scatter. Reported noise is the true density plus the table's
error and spread. pulse_detector decides once per fold of 20 intervals, with `share_reported` and
`share_confirmed` at the fold's linear-mean P/N0, and logs one report per confirmed fold, stamped
with the fold's start. False reports are a Poisson process at 0.12 per hour (uavrt_detection's
confirmed rate on noise; 0 for pulse_detector). Their SNRs are drawn from the 205 noise-only
detections w4-2 logged with an SNR.

Against w4-2's checks:

- Steady levels: outside the measured 95% interval at 3 of 96 levels (tag A 24.0 dB-Hz, tag B 25.5 and
  28.0), against 4 for w4-2's own model, and nowhere more than 0.11 from the measured share (the
  test's bound, w4-2's own). At every level it is within 0.018 of w4-2's model value.
- Mixed-level runs (each pulse's P/N0 drawn independently, 16,000 pulses): within 0.087 of the measured
  share in every cell of at least 100 pulses, and 3.1 points high on average. w4-2's model scored
  0.093 and 2.7 points.
- Where they differ: in nothing but the segment grid's phase. With the grid forced to phase 0, as
  w4-2 evaluated its model, every mixed-run cell is within 0.016 of w4-2's model share. At a random
  phase single cells move by up to 0.07, because their pulses then sit elsewhere in their segments.
  A run's shares average over all phases.
- False reports: 2,494 expected in 20,000 hours, observed within 4 Poisson standard deviations, with
  exponential gaps.
- Settings without a measured segment table (the bench settings, the 15 ms pulse) are refused with
  a message naming the two that have one.

### 2. The chain

The median link comes from rf_prop's batched call, one tag position against all of a step's drone
positions. Shadowing and fast fading come from rf_prop's `FadingField`, built from the scenario
exactly as `Link.faded_power` builds it. A test compares every pulse of a 1.2 km pass (P.1812
included beyond 250 m) with `Link.faded_power` called pulse by pulse: received power and every
truth-log component agree within 1e-6 dB, and shadowing and fading within 1e-9 dB. Per-tag streams:
adding a third tag leaves tags A and B's times, jitter, fading, P/N0 and reports exactly as they
were (tested). The jitter is drawn for every pulse, simulated or not, so a gap in the pose table
does not shift later draws.

Speed: building the link takes about 1 s per scenario. After that a flight of 13 to 15 minutes takes
0.3 s (200 ft survey, 1,056 pulses) to 0.8 s (long-range flight, 1,534 pulses, the terrain model at
every pulse), one process, measured on Michael's Mac. The replay's 500 flight runs took 64 s on 5
processes.

### 3. Replay drone and logs

The pose table follows contract section 13, interpolated linearly, yaw the short way round. A run
folder holds `scenario.yaml` (with `site: site.yaml`), `site.yaml`, `poses.csv`, `run.json`,
`truth.csv` and `Pulse-<start>.csv`. Tested: a rerun from the folder alone gives every file byte for
byte except the `created_utc` lines. The pulse log, read back positionally as the hub's
`readpulsetable.py` reads it, gives the truth log's times, positions, heights (gap 3 inverted, then
applied again), attitude and SNRs to the log's 6 decimals. The hub's reader itself (uavrt_postflight
on this Mac) reads it with no warning; the test skips that part where the reader is absent. Every
field is a finite number. Columns the model has no value for: `stft_score` is set so that the
detector's own relation between score, noise and SNR holds, as it does on every real pulse;
`group_seq_counter` counts groups per tag from 1; `group_snr` is the linear mean of the group's SNRs,
which is how the real logs' column relates to their SNRs; `antenna_offset` is 0;
`predict_next_start_seconds` is the start plus 1.505 - 0.060 - 0.020 s, the 1.425 s the real logs show.

### 4. Pose tables

One per flight in `validation/fast_replay/poses/`, from `tracks.csv` at one row a second, with
heights per gap 3 (ground at take-off from the elevation model + 0.3 m + logged height above
take-off). The four PX4 flights' tables run from arming to the end of the log. On the range line a
row is kept only if a position logged with a pulse lies within 1 s of it. The table carries
`max_gap_s: 2`, so the simulator would leave out any hole between logged positions longer than 2 s.
That loses nothing: the logged positions are at most 1.52 s apart, and no row was dropped. The
long-range flight's intervals are 1.0069 s (tag B) and 1.0050 s (tag A, measured from only 72 pulses).

### 5. Replay scenarios

`validation/fast_replay/scenarios/<flight>.yaml`. The setup is the comparison's scenario with no
clutter on the path and no cover, which is w4-1's median model. On top of it: w4-1's fading block,
`level_jitter_db: 1.4`, 30 ms pulses, the true carriers (median logged frequency: -1,809 Hz for A
and -648 Hz for B from the stamped one), each flight's measured interval, and uavrt_detection with
`cumbria_tag_a` and `cumbria_tag_b`. Transmit power is the surveys' median measured-minus-predicted
density at heard pulses at least 6 m up: -47.94 dB (A) and -39.20 dB (B). Adding the 16.4 dB between
P/N0 and reported SNR at strong signals gives EIRP -31.53 and -22.80 dBm. The predictions behind
those offsets match w4-1's, made with rf_prop 0.2.0, within 1e-12 dB at all 3,136 survey pulses,
with rf_prop 0.4.0 as pinned. Noise floor: the median `noise_dbm_per_hz` of each flight's heard
pulses, both tags (the logged noise_psd, 10 log10(noise_psd) - 59.81 dB, the Airspy Mini's bench
calibration): -158.0, -157.9, -159.2, -161.2 and -157.0 dBm/Hz.

### 6. The comparison, flight by flight

From `validation/fast_replay/results/summary.txt`:

| Flight, tag | Heard, real | Heard, simulated | Sent | Median SNR, real / simulated (dB) |
|---|---|---|---|---|
| 200 ft, A | 484 | 480 [458, 490] | 496 | 24.1 / 24.1 |
| 200 ft, B | 495 | 495 [493, 496] | 496 | 35.0 / 36.3 |
| 300 ft, A | 535 | 517 [500, 533] | 540 | 25.5 / 25.3 |
| 300 ft, B | 536 | 539 [534, 540] | 540 | 35.8 / 37.1 |
| 400 ft, A | 543 | 530 [521, 538] | 543 | 27.9 / 28.1 |
| 400 ft, B | 543 | 543 [535, 544] | 544 | 38.0 / 39.0 |
| Range line, A | 502 | 422 [405, 441] | 502 | 25.8 / 29.8 |
| Range line, B | 499 | 502 [501, 503] | 502 | 41.1 / 35.2 |
| Long-range, A | 70 | 0 [0, 0] | 735 | 11.4 / none heard |
| Long-range, B | 646 | 470 [364, 570] | 733 | 19.4 / 14.6 |

- **Surveys.** Within the seed range everywhere except tag A on the 300 and 400 ft flights. There
  the simulator misses 13 to 18 more pulses than the drone did, at 100 to 250 m and in the climbs
  (6 to 40 m up). Tag A's simulated SNRs sit a little low at both ends: the 95% point 1.8 to 2.1 dB
  below the real one and the 5% point 0.5 to 0.9 dB below.
- **Range line.** Tag A: everything within 500 m matches. From 500 to 750 m the simulator hears 22
  [12, 29] of 34 (real 35), and from 750 to 1,000 m 6 [0, 29] of 69 (real 69), all on the 400 ft
  leg southwest (`figures/map_range-line.png`). Its upper SNRs run too high: 95% point 45.9 against
  37.4 dB. Tag B: counts right, but the real SNRs run 6 dB above the simulated ones at the 25% and 50%
  points, converging at the top (95%: 51.5 against 52.0 dB). That fits the 6.3 dB by which the range
  line's own offset for B exceeds the surveys' (w4-1: -32.9 against -39.2 dB).
- **Long-range flight.** Too few heard for both tags. Tag B's simulated SNRs are 4.5 to 6.1 dB low at
  every quantile from 5 to 95%. Tag A, heard on 70 of 735 pulses in the field, is never heard in 50 seeds.
- **Runs** (consecutive heard pulses) and **missed runs** (pulses missed between heard ones).
  Simulated misses come only in chunks of 4 or more, because a missed segment drops 3 pulses and the
  next cannot be confirmed. The real logs have 7 single, 1 double and 1 triple miss over the five
  flights, and the simulation none of 3 or fewer in any seed. The drone's detector logs say why
  (`validation/fast_replay/radio_drops.py`, `results/radio_drops.txt`). All 7 single misses, and the
  third pulse of the triple, were confirmed by the detector on the drone and never reached the ground
  station's log: lost on the radio link, 8 pulses in about 5,000. The double (300 ft, tag A) and
  the triple's first two pulses were found but not confirmed, at SNRs of 33 to 46 dB (one with no
  measurable signal). That is the 2.1% of found segments after a found one that w4-2 saw go
  unconfirmed (its grouping/confirmation_rule.csv: 4,350 of 4,442 confirmed), which the model's rule,
  confirm whenever the segment before was found, leaves out. Longer real misses are rarer than simulated ones on the long-range flight: tag B has 1 hole
  of 4 to 6 pulses in the field, against 5 [1, 11] of 4 to 6 and 4 [1, 7] of 7 to 20 simulated.
- **False reports.** The real logs have 1 off-train pulse in all five flights (long-range, tag A),
  a pulse more than 0.1 s from the train on both sides. The simulator gave 1 in its 500 flight runs.
  At 0.12 per hour that is consistent with 0.03 expected per tag per flight. The 500 runs hold only
  100 independent false-report draws (README, "Limits").
- **The 8.2 dB variant** (noise floor 8.2 dB lower): long-range B 633 [552, 660] heard (real 646),
  A 58 [10, 157] (real 70), range line A 474 (real 502). It shifts every survey's median SNR up by
  7.7 to 8.4 dB, away from the real ones, which matched before. The gap is a distance-dependent error in
  the prediction, not an offset.

### What is the model's and what is the simulator's

The model's, for rf_prop's coordinator:

1. Received power falls too fast with distance beyond about 500 m. The simulation is too strong
   close in (range line tag A's 95% SNR point 8.5 dB high) and too weak far out (range line A beyond
   500 m, both tags on the long-range flight). This is w4-2's slope of 0.52 to 0.95 dB per dB
   (its report, item 6) seen in pulse logs.
2. Tag B's offset changes from flight to flight: 6 dB stronger on the range line than on the
   surveys, as w4-1 found. A per-tag, direction-dependent term would show up here.
3. Too few deep fades on the range line (w4-1) cannot be seen in these counts: the simulation already
   misses more there than the field did.

The simulator's, which I could change or the contract should decide:

1. One noise floor per scenario. Tag A's own noise was 0.4 to 2.7 dB below each flight's median
   (channel edge, w4-2 item 6), so its simulated SNRs are low by that much for the same level: 2.7 dB
   on the long-range flight.
2. No short misses. Two causes, both measured: radio-link drops between the drone and the ground
   station (8 pulses in about 5,000), which are not modeled; and found segments that are not
   confirmed (2.1% in w4-2's runs), which the contract's confirmation rule leaves out.
3. Nothing else showed up. The survey counts, distributions and runs agree within the seed range.

## How it was checked

- `python -m pytest -m "not network"`: 131 passed, 28 of them new (detection 11, chain 7, run 6,
  drone 4), including `tests/test_contract.py`. Each test states its tolerance and why.
- `python validation/fast_replay/make_inputs.py --check`: all 11 files re-created byte for byte.
- `python validation/fast_replay/replay.py --check`: all 5 result tables re-created byte for byte.
  It also runs the 200 ft flight through `python -m uavrt_sim.fast` and `--rerun`, and every file
  matched apart from `created_utc`. Figures are re-drawn, not compared.
- Not checked: pulse_detector against field data (none exists); the segment step of 2.878 intervals
  at the long-range flight's 1.0 s interval (measured only at 1.505 s, used as is); whether rf_prop's
  last-digit differences between batch sizes can flip a decision (stepping 10 s at a time gave
  identical reports in the test, levels within 1e-12 dB); reading the pulse log with MATLAB's
  `readpulsetable.m`, `pulseplotter2.m` or `uavrt_postflight`'s other tools beyond the Python reader.

## For the coordinator

1. **What w5-2 needs.** Build `FastChain(scenario, link=None)` once, then call
   `chain.step(until_s, drone)` as the drone moves. It simulates every pulse due before `until_s`
   and returns the new `PulseRecord`s and the new `Report`s (what the detector sends). Call
   `chain.finish(end_s)` at the end for the false reports still due. The drone source needs
   `pose_at(t_s) -> (GeoPoint, Attitude)`, raising `ValueError` where it has no pose, or a
   vectorized `poses_at(t_s)` returning arrays and a `covered` mask, as `ReplayDrone` has. It must
   know its poses up to `until_s`, so a kinematic drone should be advanced first and stepped behind.
   A pulse's `reported` flag is final only once its segments are decided, up to about 6 pulse
   intervals later. The search algorithm should therefore listen to the returned reports, not to
   the flags. `run.simulate` and `run.run` show the whole loop and the file writing, which takes a
   finished `Simulation`. A streaming writer is w5-2's to add if needed. Stepping and one step give
   the same pulses and reports; levels differ by about 1e-12 dB because rf_prop's batch arithmetic
   depends on the array length, so a stepped run is not byte-identical to a one-step run.
2. **Pose tables gained an optional `max_gap_s` comment** (`drone.py`): the time inside a longer gap
   between rows counts as outside the table. The contract should add it or say otherwise.
3. **Detection draws use one stream per tag**, `"detection/<tag id>"`, per section 8's per-tag rule;
   section 13 says only `detection`. Please make section 13 say which.
4. **One noise floor per receiver** costs tag A up to 2.7 dB of SNR (above). Options: a per-tag noise
   floor, or the channel filter's shape that DESIGN.md section 11 lists. My preference is the channel
   filter, since it is the measured cause (w4-2 item 6).
5. **No short misses.** Two changes would produce them, each from a measurement: (a) in section 13,
   confirm a found segment after a found one with the measured 97.9% (w4-2's confirmation_rule.csv)
   in place of always; (b) after the detection model, drop each report with the measured radio-link
   loss, 8 in about 5,000 pulses on these flights (`results/radio_drops.txt`; Michael does not know
   whether the Herelink link dropped messages, and these logs say it did). I recommend both; (a) is
   one line in `detection.py` once the contract allows it.
6. **The group model exists only for uavrt_detection's Cumbria settings.** The bench and 15 ms
   settings have per-pulse curves but no segment table, so the simulator refuses them. The 2.878
   interval step was measured at 1.505 s and is used unchanged at 1.0 s (long-range flight).
7. **pulse_detector's reports** go in the 20-column record (section 13). TagTracker writes them in
   its own 23-field record, whose position columns are elsewhere, so the hub's positional readers
   cannot read real pulse_detector logs. Its command id is defined outside TagTracker's repository
   (in uavrt_interfaces, not checked out here), so the simulated log has only TagTracker's first
   header line.
8. **Values in code, not in the scenario.** The GPS antenna's 0.3 m on the landed drone (gap 3) and
   the noise calibration per receiver type (Airspy Mini 59.81 dB; HF+ 95.51 dB, which the hub's
   script marks unchecked) live in `uavrt_sim/fast/logs.py`. The pose-table and pulse-log file names
   use UTC, where TagTracker uses local time.
9. **For the rf_prop pin check:** rf_prop 0.4.0 reproduces w4-1's 0.2.0 predictions at the 3,136
   survey pulses within 1e-12 dB (`make_inputs.py` prints it). That covers the surveys' median link
   only, not the validation report's full rerun.
10. `uavrt_sim/cli.py` was not touched. `python -m uavrt_sim.fast` is ready to be wired in.
11. No packages were added to `pyproject.toml`.

## For Michael

1. Answered on 2026-12-18: you did not know whether the Herelink link dropped pulse messages. The
   drone's detector logs show it did: 8 pulses confirmed on the drone are missing from the ground
   station's logs, about 1 in 600 (above). Nothing more is needed from you.
