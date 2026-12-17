# uavrt_detection: detection model for the fast simulator

Measured on simulated receiver samples (task w4-2) with the build that matches what flew at Cumbria:
uavrt_detection commit 766a385, run in Michael's VM. Each folder holds one setting:

| Folder | Detector settings | Fed |
|---|---|---|
| `cumbria_tag_a/` | as flown at Cumbria: 3,750 samples/s, pulse width 30 ms, interval 1.505 s, uncertainty 60 ms, jitter 20 ms, K 3, false-alarm probability 0.01 | 30 ms pulses at tag A's offset, -1,809 Hz |
| `cumbria_tag_b/` | the same | 30 ms pulses at tag B's offset, -398 Hz |
| `cumbria_15ms_pulse/` | the same | 15 ms pulses (a pulse shorter than the setting) |
| `bench_hf/`, `bench_mini/` | the bench test's: 3,840 (HF+) or 3,750 (Mini) samples/s, 15 ms, 1.000 s, false-alarm probability 0.05 | 15 ms pulses at +480 or +490 Hz |

In each, `curve.csv` is the share of pulses reported at each constant P/N0 (pulse power while on over
the noise density, dB-Hz) with its 95% interval and pulse count, `reported.csv` the reported SNR,
noise density and level against the true values, and `settings.yaml` every setting, the build and
what was fed. `grouping/` and `comparison/` hold the grouping analysis and the bench and field
checks; `../README.md` defines every column.

## How the fast simulator should use it

The detector decides on groups of three pulses, not on single pulses, and a group is only sent if
the group before it was also found. A per-pulse curve alone gets the share right only when the level
is steady. With pulse-to-pulse fading it is not steady, so use the group model:

1. Lay a grid of segments over the tag's pulses: each segment holds three consecutive pulses, and
   segments start every 2.878 pulse intervals (for the Cumbria settings: 17,840 samples long,
   advancing 16,244 samples at 3,750 samples/s; `grouping/model_vs_mixed_summary.csv`,
   `step_pulses`). Start the grid at a random phase.
2. For each segment, take the linear mean of its three pulses' P/N0 (mean of 10^(x/10), back to dB).
   That statistic predicts best which segments are found (`grouping/segment_statistic.csv`: log
   likelihood -65.5 for the linear mean against -96.9 for the mean in dB and -69.0 for the
   strongest pulse, in search mode).
3. The segment is found with the probability in `grouping/found_by_level_and_mode.csv` at that mean:
   the search-mode rows (D) if the segment before found nothing, the C, I and T rows otherwise.
4. A found segment is confirmed if the segment before it was also found (measured: 97.9% of 4,442
   such segments confirmed, none of 534 after a miss; `grouping/confirmation_rule.csv`). A confirmed
   segment reports its three pulses; a pulse already reported by the segment before is not reported
   again.
5. Each reported pulse gets reported SNR = P/N0 - 16.4 dB (for 30 ms pulses; 19.6 to 20.0 dB for
   15 ms) plus an error whose spread depends on the level (`reported.csv`, `level_sd_db`: about
   2.0 dB near the threshold, 1.5 dB at 30 dB-Hz, 1.0 dB at 35 dB-Hz, 0.7 to 0.9 dB above 40 dB-Hz),
   and a noise density equal to the true one with a spread of 0.2 to 0.4 dB (more above 50 dB-Hz,
   where the strong pulse leaks into the noise estimate).

Checks of this model: on steady levels it gives the measured curves within their 95% intervals at
92 of 96 levels, and within 0.11 of the measured share at the other four
(`grouping/model_on_constant_levels.csv`); on the mixed-level runs, where every
pulse's level was drawn independently, its share reported by the pulse's own level and its
neighbours' level is within 9 percentage points of the measured share in every cell with at least
100 pulses, and 2.7 points high on average (`grouping/model_vs_mixed_summary.csv`).

False reports on noise alone, Cumbria settings: 0.12 per hour confirmed (2 in 16.0 hours, 95%
interval 0.015 to 0.45 per hour), 12.8 per hour found but not confirmed (`../false_reports.csv`).

## What it does not include

The receiver path is not simulated: no channel filter, gain, clipping or sample-rate error, and the
noise is white. In the Cumbria recordings the channelizer's noise is 2.5 dB lower at the channel
edges than at the center (`../data/field_channel_noise.csv`), and tag A sat at the edge. Whatever
threshold cache a given Pi built (100 random trials) moves its threshold by about +-0.2 dB (95%),
estimated from the fit's sampling spread, not measured on a second cache.
