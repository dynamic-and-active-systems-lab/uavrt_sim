# Detection curves of the two UAV-RT detectors, measured on simulated samples

Task w4-2. The real detectors were run on receiver samples (IQ) made by this project's tag model,
with the pulse level stepped through each detector's threshold, and their logs read back. This
folder holds the scripts, the run plans, the parsed results (`data/`), the tables the fast
simulator needs, and the checks against the bench test and the Cumbria flights. The findings are in
the task report, `docs/reports/w4-2-detection-curves.md`; how the fast simulator should use the
tables is in `uavrt_detection/README.md` and `pulse_detector/README.md`.

**P/N0** throughout is the pulse's power while on over the noise density, in dB-Hz, of the samples
at the detector's input. It does not depend on the detector.

## Rebuilding

From the repository root, with the project installed (`pip install -e .`):

```bash
python validation/detection/curves.py                  # tables and figures from data/ (15 s)
python validation/detection/curves.py --check          # re-create in a temporary folder, compare
python validation/detection/curves.py --parse          # read the detector runs into data/ first
python validation/detection/curves.py --check --parse  # the same, the runs read again (2 min)
```

`--parse` needs the runs in `$UAVRT_DETECTION_RUNS` (default `~/uavrt_sim_data/detection_runs/`,
with `vm/` and `mac/`), the bench test's logs and the Cumbria detectors' IQ recordings in Michael's
OneDrive (`FLIGHT_TESTING_DATA/`), and the hub's `testing/2026-11-27-bench-leakage-threshold/
threshold_results.csv`. Everything else reads only `data/` and the w4-1 files in
`validation/cumbria/fading_fit/`. The field check also needs the Graythwaite lidar in the shared
data folder, as w4-1 does.

## Running the detectors again

The runs are not repeated by `curves.py`. To repeat them:

1. `python make_plans.py` writes `plans/vm.yaml` (uavrt_detection, 162 runs, 58 hours of stream) and
   `plans/mac.yaml` (pulse_detector.py, 62 runs, 89 hours).
2. uavrt_detection, in the VM (`ssh uavrt-vm`): copy this folder to `~/w4-2/detection/`; put
   `rf_prop` 0.2.0 and `uavrt_sim/{__init__.py, models/__init__.py, models/scenario.py,
   models/tag_signal.py}` in `~/w4-2/src/`; make a venv `~/w4-2/venv` with numpy and PyYAML; then
   `W42_SRC=~/w4-2/src OPENBLAS_CORETYPE=ARMV8 ../venv/bin/python run_detector.py --plan
   plans/vm.yaml --all --out ~/w4-2/runs/vm --jobs 2`, running `bh-warm` and `bm-warm` alone first
   so that each setting's threshold cache is built once. It took about two hours, partly alongside the Mac runs.
3. pulse_detector.py, on the Mac: `OPENBLAS_NUM_THREADS=1 python run_detector.py --plan
   plans/mac.yaml --all --out ~/uavrt_sim_data/detection_runs/mac --jobs 6` (about 20 minutes).

Both detectors take samples faster than real time: neither compares packet time stamps with its
own clock (`feed.py`'s docstring gives the lines). `feed.py` holds back while the detector is busy
so no packet is lost, and `run_health.csv` shows every run's gaps and drops: none in 221 of the
222 runs. In `bm-021.0` one packet was lost (zero-filled) and the buffer reset once, both in its
first 4 seconds, in the 20 s of noise before its first pulse.

## Files

| File | What it is |
|---|---|
| `feed.py` | Makes the samples with `uavrt_sim/models/tag_signal.py` (pulses at a fixed interval, random carrier phase, a fixed offset from the channel center, white noise) and sends them in the detectors' UDP format, 1 time stamp + 1,023 complex float32 samples per datagram. Writes `truth.csv`. |
| `run_detector.py` | Runs one detector on one stream: writes its settings, starts it as MavlinkTagController2 does, runs `feed.py`, keeps the log. |
| `make_plans.py`, `plans/` | The run plans and the source of every setting. |
| `parse_logs.py` | Reads one run's log into segments, reported pulses and health counts, and matches reports to true pulses (within 0.1 s and 100 Hz). |
| `curves.py` | The main script: `--parse`, the tables, `--check`. Its docstring defines "reported", "found" and "confirmed". |
| `grouping.py` | Item 3: which statistic of a group's pulse levels decides, the confirmation rule, the neighbour effect, and the group model. |
| `bench_field.py` | Items 4 to 6: the 1.7 dB question, the bench test, the field check. |
| `detection_figures.py` | The figures. |
| `data/runs.csv` | One row per run: settings, stream length, the detector's commit and hash, threshold cache, health. |
| `data/uavrt_pulses.csv.gz` | One row per true pulse fed to uavrt_detection: P/N0, reported (0/1), found (0/1), times printed, reported SNR and noise density (dB re 1 IQ unit^2/Hz), segment and mode. |
| `data/uavrt_segments.csv.gz` | One row per segment: mode (D search, C confirmation, I frequency-informed search, T tracking), length, found, confirmed, start sample (mixed-level runs only; -1 elsewhere). |
| `data/uavrt_unmatched.csv` | Reports matching no true pulse: false reports, and true pulses timed more than 0.1 s off. |
| `data/pydet_cycles.csv.gz` | One row per pulse_detector.py cycle: whether it lies wholly inside the pulse train, pulses in it, their linear-mean P/N0, detected, at the right frequency (correct), confirmed, SNR, score ratio, noise, the 20 fold SNRs. |
| `data/pydet_mixed_pulses.csv.gz` | Mixed-level runs: each pulse's P/N0 and its cycle. |
| `data/bench_threshold_results.csv`, `data/bench_pulses.csv` | The bench test's results (a copy of the hub's) and its confirmed pulses at the generator's frequency. |
| `data/field_channel_noise.csv` | The noise spectrum across the channel in the Cumbria detectors' own IQ recordings. |
| `summary_levels.csv` | For each detector and setting, the P/N0 at which 10, 50, 90 and 98% of pulses are reported. |
| `false_reports.csv` | False reports per hour on noise alone, with exact Poisson 95% intervals. |
| `run_health.csv` | Per run: buffer resets after start-up, zero-filled gaps, skipped segments, lag resets (uavrt_detection); gaps, ring drops, threshold permutations (pulse_detector.py). |
| `<detector>/<setting>/curve.csv` | `pn0_dbhz`, `pulses`, `reported`, `share_reported` and its 95% interval `ci95_lo`, `ci95_hi`. uavrt_detection: a moving-block bootstrap over blocks of 30 pulses, never narrower than the Wilson interval; the first 10 pulses of each run are left out; `share_found` counts pulses found at all. pulse_detector.py: per fold, Wilson intervals, also for `share_confirmed`; `folds` counts cycles wholly inside the pulse train. |
| `<detector>/<setting>/reported.csv` | By P/N0, over reported pulses: median reported SNR, `pn0_minus_snr_median_db`, its spread, the noise estimate's error and spread, and the reported level's error (SNR + noise minus true power) and spread (`level_sd_db`, and 1.4826 MAD as `level_robust_sd_db`). pulse_detector.py adds the per-pulse fold SNR. |
| `<detector>/<setting>/settings.yaml` | The detector, its commit, every setting, what was fed, the receiver path. |
| `uavrt_detection/grouping/` | `found_by_level_and_mode.csv` (segments found by P/N0 and mode, steady levels), `segment_statistic.csv` (logistic fits of found against six statistics of a segment's pulse levels), `confirmation_rule.csv`, `mixed_segments.csv`, `neighbour_effect.csv` and `mixed_by_own_level.csv` (measured and group model), `model_on_constant_levels.csv`, `model_vs_mixed_summary.csv`. |
| `pulse_detector/grouping/` | `fold_statistic.csv`, `mixed_folds_vs_constant_curve.csv`, `mixed_folds.csv`. |
| `uavrt_detection/comparison/` | `hover_scatter.csv` and `level_error_by_level.csv` (item 4), `bench.csv`, `bench_scatter.csv`, `bench_snr_offset.csv` (item 5), `field_by_predicted_snr.csv`, `field_totals.csv`, `field_offset_fit.csv`, `field_calibration_lines.csv`, `field_noise.csv` (item 6). |
| `figures/` | `curves.png`, `reported.png`, `grouping.png`, `field.png`. Re-drawn by every run, not compared by `--check`. |
