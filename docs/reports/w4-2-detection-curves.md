# w4-2-detection-curves: detection curves of both detectors on simulated samples

**Status:** Done. **Date:** 2026-12-17. **Branch:** w4-2-detection-curves.
**Commit:** see the pull request (this line is written before the commit). **Pull request:** draft, opened from this branch.

**P/N0** below is a pulse's power while on over the noise density, in dB-Hz, at the detector's
input; it does not depend on the detector. A pulse is **reported** when the detector sends it on as
a confirmed pulse.

The uavrt_detection build that matches what flew at Cumbria, run with the Cumbria settings, reports
10% of pulses at 24.3 dB-Hz, 50% at 26.0 and 98% at 28.4, with either tag's frequency offset. Don
Gagne's pulse_detector.py, run as the controller would start it (K 20, false-alarm probability
0.05), reports 50% of its 20-pulse folds at 19.2 dB-Hz, 6.8 dB lower, and confirms 50% at about
21.3 dB-Hz. Run with the bench test's settings, simulated uavrt_detection matches the bench to
within about 1 dB: first detections at 26 to 27 dB-Hz and every pulse at 31 dB-Hz, a reported SNR
19.4 to 20.0 dB below P/N0 against the bench's 19.6, and the same scatter in the reported level
(0.8 to 0.9 dB simulated, 0.9 to 1.0 dB on the bench at 41.7 dB-Hz). Of the 1.7 dB pulse-to-pulse
scatter w4-1 found where the drone hovered, the detector itself accounts for 1.0 dB (0.8 to 1.2);
the other 1.4 dB is the tag or its surroundings and belongs in the tag signal model. The Cumbria
flights cannot test the curve tightly: they heard far more pulses than the link model's prediction
plus w4-1's fading allow (113 missed against 323 expected). One fitted offset would be +8.2 dB,
which the noise floor cannot explain; most of it is the prediction's error at low predicted levels.

## What was built

A new folder, `validation/detection/`, laid out like w4-1's `validation/cumbria/fading_fit/`:

- `feed.py` makes the samples with this project's tag model (`uavrt_sim/models/tag_signal.py`) and
  sends them in the detectors' UDP format. `run_detector.py` starts a detector as
  MavlinkTagController2 starts it and runs the feed. `make_plans.py` and `plans/` hold every run's
  settings with their sources.
- `curves.py` is the main script: `--parse` reads the detector logs into `data/`, the default run
  makes the tables and figures from `data/`, and `--check` re-creates them in a temporary folder
  and compares byte for byte. `parse_logs.py` reads the logs. `grouping.py` covers item 3,
  `bench_field.py` items 4 to 6, and `detection_figures.py` the figures.
- The detection model: for each detector and setting,
  `uavrt_detection/{cumbria_tag_a, cumbria_tag_b, cumbria_15ms_pulse, bench_hf, bench_mini}/` and
  `pulse_detector/cumbria_tag/`, each with `curve.csv`, `reported.csv` and `settings.yaml`, and
  per-detector `README.md` files saying how the fast simulator should use them.
  `validation/detection/README.md` defines every file and column.

The runs: 222 runs, 147,480 pulses into uavrt_detection (58 hours of stream) and 10,627 folds into
pulse_detector.py (89 hours). Their logs stay outside the repository, in
`~/uavrt_sim_data/detection_runs/` on the Mac and `~/w4-2/runs/` in the VM.

### The answers, item by item

**1. One scale.** For uavrt_detection, reported SNR = P/N0 - 16.4 dB for 30 ms pulses, flat
from 29 to 60 dB-Hz (`reported.csv`, `pn0_minus_snr_median_db`, 16.2 to 16.6 dB for both tag
offsets), and P/N0 - 19.4 to 20.0 dB for 15 ms pulses (bench settings, HF+ and Mini, at 31 and
41.7 dB-Hz). That is the bench's 19.6 dB, and the 3 dB between the two is the pulse length: the
SNR is the pulse's power over the noise in about 1.3/tp to 1.4/tp hertz (44 Hz for 30 ms, 93 Hz
for 15 ms). Near the threshold the difference shrinks to 12.5 to 15 dB, because only pulses that
noise lifted are reported. The reported noise density is within 0.1 dB of the true one, with a
spread of 0.2 to 0.4 dB (1 to 2 dB above 50 dB-Hz, where the pulse leaks into the estimate).
pulse_detector.py logs each fold's SNR as P/N0 - 16.4 dB, the same as uavrt_detection, and its
report's SNR as the mean P/N0 - 3.35 dB, which is the per-pulse SNR plus 10 log10(20) = 13.0 dB.
w4-1's predicted SNR is on uavrt_detection's reported-SNR scale: its "measured" level is reported
SNR plus noise density (`fading_data.py`), and the tag's offset is the median of measured minus
predicted over heard pulses. So P/N0 = predicted SNR + 16.4 dB at the strong signals that set the
offset. How each was verified: the detectors' own logged values against the values fed, over every
run; the bench's 19.6 dB against the simulated bench settings; the w4-1 relation by reading its
code, not by a test.

**2. Feeding the detectors.** Both take samples faster than real time. Neither compares packet
time stamps with its own clock: uavrt_detection compares each stamp with the previous packet's
(`uavrt_detection.m` lines 215-235, commit 766a385), and pulse_detector.py does the same
(`iq_stream.py`). What can lose samples is a full socket buffer or receive ring while the detector
is busy, so the feed waits for the detector, reading its console. uavrt_detection ran at about 35
to 45 times real time per instance, two at once in the VM; pulse_detector.py at about 36 times,
six at once on the Mac. Every log was checked: 221 of 222 runs lost nothing after start-up, and in
the other (`bm-021.0`) one packet was zero-filled and the buffer reset once, both in the first 4
seconds of noise before the first pulse (`run_health.csv`). The rebuilt stream matched the five
sample values uavrt_detection prints for every one of 5,601 segments in the mixed-level runs, so
the samples it saw are the samples made.

- uavrt_detection: the VM's build, `~/repos/uavrt_detection/uavrt_detection`, commit 766a385
  (2026-08-31, "Regenerate codegen after ROS2 removal"), executable SHA-256 92286a57..., built with
  the repository's `make` on Ubuntu 24.04 aarch64. The Cumbria build was "no later than 57668745"
  (5766874, 2025-03-18); the two commits between change only ROS2 code and the config writer
  (`git diff 5766874 766a385`, read by hand), so the detection is the same code. It reads its
  threshold cache from `$HOME`, so HOME was set to `~/w4-2/cache`; the VM's rig was not touched.
  Settings as flown: 3,750 samples/s, tp 30 ms, tip 1.505 s, tipu 60 ms, tipj 20 ms, K 3,
  false-alarm probability 0.01, `freqSearchHardLock`. The Cumbria Pi's own threshold cache is not
  in the archive; this run built its own (N99-M4-J2-K3: mu -242,901.67, sigma 16,819.35). A
  different 100-trial cache would move the threshold by about +-0.2 dB (95%), from the sampling
  spread of the fit (simulated, not measured on a second cache).
- pulse_detector.py: MavlinkTagController2 commit 37082ff, from the hub's checkout, Python 3.12
  with numpy 2.5.5 and scipy from the worktree's environment, with the controller's arguments
  (`CommandHandler.cpp`, `_startPythonDetector`) and TagTracker's Python-mode defaults (TagTracker
  3087d20: K 20, false-alarm probability 5e-2, detection margin 1.0, confidence ratio 1.3), at
  3,840 samples/s. Every cycle ran all 40 threshold permutations, so its time budget never cut in.
- The stream: pulses at a fixed interval with a random carrier phase each, white noise at -98 dB
  re 1 IQ unit^2/Hz (-158 dBm/Hz at the Mini's calibration), offsets from the channel center of
  -1,809 Hz (tag A) and -398 Hz (tag B), the median logged frequencies at Cumbria, and +480 or
  +490 Hz for the bench settings and pulse_detector.py (-1,809 Hz is outside pulse_detector.py's
  usable band and the HF+ decimator's passband).

**3. The curves.** `summary_levels.csv`:

| Detector, setting | 10% | 50% | 90% | 98% |
|---|---|---|---|---|
| uavrt_detection, Cumbria, tag A offset | 24.3 | 26.0 | 27.6 | 28.4 |
| uavrt_detection, Cumbria, tag B offset | 24.5 | 26.0 | 27.4 | 27.9 |
| uavrt_detection, Cumbria settings, 15 ms pulse fed | 29.2 | 30.4 | 31.7 | above 32 |
| uavrt_detection, bench settings, HF+ | 27.3 | 28.6 | 29.9 | 30.5 |
| uavrt_detection, bench settings, Mini | 26.6 | 28.1 | 29.9 | 30.7 |
| pulse_detector.py, folds reported | 17.0 | 19.2 | 20.4 | 21.3 |

All in dB-Hz. uavrt_detection's curves are per pulse, from 990 pulses per level from 20 to 32
dB-Hz and 290 elsewhere, in 0.5 dB steps; the 95% intervals (moving-block bootstrap, blocks of 30
pulses) are 5 to 8 percentage points either side of the 50% point. pulse_detector.py's are per
fold of 20 pulses, 198 folds per level from 12 to 27 dB-Hz. The tag's offset makes no difference
in white noise. A 15 ms pulse under the 30 ms setting needs 4.4 dB more than a 30 ms pulse: 3 dB of
energy and the rest from the mismatched width.

False reports on noise alone (`false_reports.csv`, 16 hours each): uavrt_detection confirmed 2
(0.12 per hour, 95% interval 0.015 to 0.45) and found 206 that it did not confirm (12.8 per hour);
pulse_detector.py reported 39 folds (2.4 per hour, 2.0% of folds against its nominal 5%) and
confirmed none (below 0.23 per hour).

The reported level (SNR plus noise density) scatters by about 2.0 dB near uavrt_detection's
threshold, 1.5 dB at 30 dB-Hz, 1.0 dB at 35 dB-Hz, and levels off at 0.7 to 0.9 dB above 40 dB-Hz
(`reported.csv`, `level_sd_db`). Its median sits 16.4 dB below the true power, flat above 29 dB-Hz.

Grouping. uavrt_detection decides on segments that hold three pulses and advance 2.878 pulse
intervals (17,840 and 16,244 samples). On the mixed-level runs (each pulse's P/N0 drawn uniformly
from 18 to 38 dB-Hz, 16,000 pulses), the linear mean of a segment's three levels predicts best
whether it is found (`grouping/segment_statistic.csv`, logistic log likelihood -65.5, against -69.0
for the strongest pulse and -96.9 for the mean in dB). A found segment was confirmed in 97.9% of
4,442 cases where the segment before was also found, and never in 534 cases after a miss
(`grouping/confirmation_rule.csv`). So a weak pulse rides on strong neighbors and a strong one
suffers from weak neighbors: a pulse at 18 to 22 dB-Hz, never reported alone, was reported 73 to
80% of the time when its two neighbors averaged 28 to 36 dB-Hz, and a pulse at 36 to 38 dB-Hz only
76 to 86% of the time when its neighbors averaged 16 to 24 dB-Hz (`grouping/neighbour_effect.csv`).
A group model built from those three facts (segments of three, found with the steady-level
probability at their linear-mean level, confirmed if the segment before was found) reproduces the
steady-level curves within their 95% intervals at 92 of 96 levels (within 0.11 at the other four)
and the mixed runs' shares within 9 percentage points in every cell of 100 pulses or more, 2.7
points high on average. pulse_detector.py also decides on the linear mean of its 20 pulses (log
likelihood -478, against -537 to -731 for other statistics), and the steady-level curve at that
mean gives its reported share on the mixed runs; but when the pulses vary, fewer reports are
confirmed than the steady curve says above its 50% point (68% against 91% at means of 22 to
22.5 dB-Hz).

**4. The 1.7 dB.** At the hover pulses' own levels (median reported SNR 22.4 dB, so P/N0 about
38.8 dB-Hz), uavrt_detection's own error in the reported level gives 1.0 dB per pulse (0.8 to 1.2
over 400 draws) of w4-1's 1.70 dB, computed the way w4-1 computes it (1.4826 MAD of the pair
differences over the square root of 2). That leaves 1.4 dB, 65% of the variance, from elsewhere.
The bench test shows it is not the real receiver either: with a signal generator at constant
power, the reported level scattered by 0.90 dB (HF+) and 0.95 dB (Mini) at 41.7 dB-Hz, against 0.76
and 0.85 dB simulated, and by 1.63 dB at 31.7 dB-Hz against 1.70 simulated
(`comparison/bench_scatter.csv`). So the detector's part goes in the detection model
(`reported.csv`, by level), and the remaining 1.4 dB per pulse goes in the tag signal model or the
environment. These data cannot tell which: the tag's pulse-to-pulse power, or the hanging antenna
moving while the drone holds position, would look the same. A tag on the bench, received by cable,
would separate them.

**5. Against the bench.** The bench's statements all hold for the simulated bench settings
(`comparison/bench.csv`): no pulse below 24.1 dB-Hz (simulated: under 0.2%); first detections at
25.5 to 26.5 dB-Hz (simulated: 1 to 8%, against the bench's 6%, 6% and, in one HF+ session, 24% at
26.5 dB-Hz); every pulse at 31.7 and 41.7 dB-Hz (simulated: 100%); the 50% point between 27 and 31
(simulated: 28.6 HF+, 28.1 Mini). Of 16 bench sessions, 13 fall inside the binomial 95% range of 50
pulses. The three outside: HF+ at 26.5 dB-Hz (12 against 1 to 8, the bench better by about 1 dB);
Mini at 27.2 dB-Hz (3 against 6 to 17); and Mini at 31.0 dB-Hz (31 against 49 to 50), where the
bench README records the detector following other peaks for the first 15 to 25 s before it locked
on, after which it reported every pulse. Noise alone does not reproduce that delay, so something in
the Mini's spectrum (the peaks were 132 and 329 Hz from the center) is not in the simulation. The
bench sessions recorded about 52 s after start-up, so "of ~50" is every pulse: on the bench the
real detector reported every pulse at strong signal with no gaps, as the simulation does. The
bench's 9 false confirmed pulses on the Mini (about 45 per hour, false-alarm probability 0.05) are
far above anything simulated with that setting: of 22 confirmed reports matching no pulse in 7.5
hours of the bench-setting runs, 18 were real pulses timed more than 0.1 s off, and 4 were away
from the tag's frequency (0.5 per hour; `data/uavrt_unmatched.csv`). The bench's false pulses are
not noise as simulated here.

**6. Against the Cumbria flights.** Over the 4,896 heard and missed pulses with a trusted
prediction (w4-1's detection groups), the simulated curve with w4-1's fading (K 0 dB, sigma 3.6 dB,
80 m, 100 seeds) and the remaining 1.4 dB per pulse expects 323 missed; 113 were
(`comparison/field_totals.csv`). The group model expects 256. The gap sits where the predicted SNR
is low: at predicted SNR 0 to 6 dB, 79 to 89% were heard against 6 to 23% expected
(`comparison/field_by_predicted_snr.csv`, `figures/field.png`). One offset, fitted by maximum
likelihood as the brief allows, is +8.2 dB (block bootstrap 6.2 to 11.1): +11.2 dB for tag A and
+5.9 dB for tag B (`comparison/field_offset_fit.csv`).

The noise floor does not explain it. The flights' noise (-156.6 to -162.3 dBm/Hz, median of heard
pulses per flight and tag, `comparison/field_noise.csv`) was 0 to 7 dB above the bench's (-161.4 to -164.1 dBm/Hz), which
would make the field worse, not better, and predicted SNR already uses each flight's own noise.
The prediction does. Among heard pulses above 8 dB predicted SNR, the measured level rises only
0.52 to 0.95 dB per dB of predicted SNR (`comparison/field_calibration_lines.csv`), so a pulse
predicted far below the rest is mostly far less weak than predicted. w4-1's fading model adds
scatter independent of the prediction and cannot represent that. Using each group's own measured
against predicted line, with its residuals resampled, the expected misses fall to 191. The rest is
the residuals' spread changing along the flight, which neither comparison captures. Tag A's larger
offset fits a second effect: the Cumbria recordings show the channelizer's noise 2.5 dB lower at
the channel edges than at the center (`data/field_channel_noise.csv`), and tag A sat at the edge,
so its reported SNR understates what the detector decides on. Tag A's weakest confirmed pulses
also report about 3 dB less SNR than tag B's (0.5% points 3.9 and 6.9 dB).

So the field check is consistent with the simulated curve but cannot test it to better than several
dB through the link model. The bench, which needs no link model, agrees to about 1 dB. The Ponui
data are left out, as the brief says (w4-1 report, item 6: Mauri was heard at only 69 to 87% even
at 16 to 22 dB predicted SNR).

## How it was checked

- `python validation/detection/curves.py --check` re-creates every table in a temporary folder
  and compares byte for byte: they matched. `--check --parse`, which reads all 222 runs' logs
  again, also matched. The figures are re-drawn but not compared.
- The stream each detector read is the stream made: every segment of the mixed-level runs was
  found in the rebuilt stream from the five values the detector prints (5,601 of 5,601).
- No samples lost: the health counts in `run_health.csv` for every run (above).
- The detector's own values against the truth: every number in `reported.csv` and `curve.csv` comes
  from the detectors' logs matched to the pulses fed (within 0.1 s and 100 Hz).
- Against real hardware: the bench's detections, SNR offset and level scatter (items 1, 4, 5).
- `python -m pytest -m "not network"`: 102 passed, including `tests/test_contract.py`. No tests
  were added; as for w4-1's folder, the checks are `--check` and the run-time comparisons.
- Not checked: the receiver path (channel filter, gain, clipping, the Mini's 0.1% sample-rate
  error), which is not simulated; another threshold cache (estimated, above); pulse_detector.py's
  second-interval and rotation modes; pulse_detector.py on a computer slow enough for its
  permutation time budget to cut in; the tags' real pulse width (the 30 ms setting was used).

## For the coordinator

1. Proposed interface for the detection model, for the contract. Per detector and setting, the
   files in `validation/detection/<detector>/<setting>/` plus `grouping/`:
   - Input, per pulse: emit time (s), tag id, true P/N0 (dB-Hz) at the detector's input, that is
     received power (dBm) minus noise density (dBm/Hz) after the receiver's own noise, and the
     noise density itself; the setting name; one random stream, say "detection".
   - uavrt_detection: lay segments of three pulse intervals every 2.878 intervals at a random
     phase; each is found with probability `found_by_level_and_mode.csv` at the linear mean of its
     three pulses' P/N0, using the search-mode (D) rows after a miss and the others otherwise; a
     found segment is confirmed if the one before was found; a confirmed segment reports its three
     pulses, none twice. Output per reported pulse: time, reported SNR = P/N0 - 16.4 dB (30 ms; the
     value per width in `reported.csv`) plus an error with the level's spread, noise density,
     group counter and index. False reports as a Poisson rate.
   - pulse_detector.py: cycles of K pulse intervals at a random phase; reported with
     `share_reported` and confirmed with `share_confirmed` at the linear mean of the cycle's P/N0;
     one output per cycle, stamped with its start: SNR = mean P/N0 - 3.35 dB, noise density.
   - A per-pulse curve alone is right only for steady levels; the grouping is what makes faded
     pulses come out right (item 3).
2. The tag signal model needs about 1.4 dB of independent pulse-to-pulse level variation (item 4),
   or the environment does; the detection model supplies the other 1.0 dB. If w4-1's fading fit is
   kept with its 1.7 dB of "receiver noise", the simulator should add only the detection model's
   error on top, not a further 1.7 dB.
3. For the link model, or a w4-1 follow-up: measured level against predicted level has a slope
   of 0.52 to 0.95 among heard pulses (item 6), so the median model's predictions spread wider than
   what was measured, most of all on the range line. w4-1's fading adds scatter independent of the
   prediction and cannot capture this.
4. The receiver path matters at the channel edge: the Cumbria channelizer's noise falls by 2.5 dB
   toward the edges, where tag A sat. DESIGN.md section 11 lists the receiver's gain, clipping and
   frequency error but not its channel filter; it may deserve a line.
5. No packages were added to `pyproject.toml`. In the VM, `~/w4-2/venv` holds numpy 2.5.5 and
   PyYAML 6.0.5 for the sample generator. Nothing in the VM's rig was changed; this task's files
   there are all in `~/w4-2/`.

## For Michael

1. The bench README says the Mini locked on slowly at +5 dBm, following peaks 132 and 329 Hz from
   the center before finding the generator. White noise alone does not do that, and the simulated
   false reports are far fewer than the bench's 9 on the Mini. If those peaks are spurs of the
   Mini, the fast simulator's false-report rate for the Mini will be too low; a noise-only
   recording from the Mini on the bench would settle it.
2. The tags' real pulse width was never measured (30 ms is the detector setting). A 15 ms pulse
   needs 4.4 dB more under the 30 ms setting, so if the tags' pulses are shorter than 30 ms the
   curve moves accordingly. The IQ recordings from Cumbria could measure it, if you want that done.
