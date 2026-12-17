# pulse_detector.py: detection model for the fast simulator

Measured on simulated receiver samples (task w4-2) with Don Gagne's detector from
MavlinkTagController2 commit 37082ff, run on the Mac with the arguments the controller would give it
for the Cumbria tag: 3,840 samples/s (the HF+ chain), pulse width 30 ms, interval 1.505 s, K 20,
false-alarm probability 0.05, detection margin 1.0, confidence ratio 1.3 (TagTracker's defaults for
Python mode). Fed 30 ms pulses at +480 Hz from the channel center. No field data exists for it.

`cumbria_tag/curve.csv`: at each constant P/N0 (pulse power while on over the noise density,
dB-Hz), the share of folds reported at the tag's frequency (any status) and the share confirmed
(detection status 1: score at least 1.3 times the threshold and no single fold carrying more than
80% of it), each with its 95% Wilson interval and the fold count. `cumbria_tag/reported.csv`: the
fold's reported SNR and noise density against the true values, and the SNR the detector logs for
each of the 20 pulses (the "fold SNR"). `grouping/`: the mixed-level runs. `../README.md` defines
every column.

## How the fast simulator should use it

The detector decides once per cycle of 20 pulse intervals (116,116 samples, 30.2 s) and reports at
most one detection per cycle, stamped with the cycle's start time, not a pulse's.

1. Cut the tag's pulses into consecutive cycles of 20 intervals, at a random phase.
2. Take the linear mean of the 20 pulses' P/N0 (mean of 10^(x/10), back to dB). It predicts the
   decision far better than the mean in dB, the median or the strongest pulse
   (`grouping/fold_statistic.csv`: log likelihood -478 against -537 to -731 for reported).
3. The cycle is reported with the probability `share_reported` in `cumbria_tag/curve.csv` at that
   mean, and confirmed with `share_confirmed`. On the mixed-level runs the reported share at a
   given mean matches the constant-level curve; the confirmed share falls below it above the
   curve's 50% point when the pulses vary (68% against 91% for means of 22 to 22.5 dB-Hz;
   `grouping/mixed_folds_vs_constant_curve.csv`), so the constant-level confirmed curve is an
   upper bound under fading.
4. The reported SNR is the mean P/N0 minus 3.35 dB at strong signals (`reported.csv`,
   `pn0_minus_snr_median_db`), with a spread of 0.1 to 0.5 dB; it equals the single-pulse SNR plus
   10 log10(20) = 13.0 dB. The per-pulse fold SNR is P/N0 minus 16.4 dB, with a spread of about
   2.5 dB near the threshold and 0.8 dB at strong signals (`fold_snr_sd_db`).

The curve rises from 10% at 17.0 dB-Hz to 90% at 20.4 dB-Hz (50% at 19.2) for reported folds, and
reaches 50% confirmed at about 21.3 dB-Hz. On noise alone it reported 2.4 folds per hour (39 in
16.1 hours, 2.0% of folds, against its nominal 5%) and confirmed none (`../false_reports.csv`).

## What it does not include

The HF+ decimator and its filters, any second pulse interval (--tip-secondary), the rotation
(ARM) mode, and the time budget of the threshold's permutations: every cycle here ran all 40
permutations (`../run_health.csv`, `n_perm_min`), which a slower computer may not.
