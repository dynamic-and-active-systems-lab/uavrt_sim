# Fading and shadowing fitted to the Graythwaite residuals

Task w4-1. rf_prop's random part of the signal (contract section 13: Rician fast fading with
K-factor `k_factor_db`, and Gaussian shadowing with standard deviation `shadowing_sigma_db` and
correlation distance `shadowing_corr_distance_m`) is fitted here to the scatter of the measured
signal about the median link model on the three Graythwaite surveys of 2025-11-21, and tested on
the range line flown the same morning and on the three tags found on the ground. The fitted
`fading:` block for a scenario is `fading.yaml`; the findings are in the task report,
`docs/reports/w4-1-fading-fit.md`. Nothing here changes a model.

## Rebuilding

From the repository root, with the project installed (`pip install -e .`) and the Graythwaite and
Ponui lidar in the shared data folder:

```bash
python validation/cumbria/fading_fit/fit_fading.py --rerun           # link model at every pulse, then the fit
python validation/cumbria/fading_fit/fit_fading.py                   # the fit only, from predictions.csv.gz
python validation/cumbria/fading_fit/fit_fading.py --check           # re-create into a temporary folder, compare
python validation/cumbria/fading_fit/fit_fading.py --check --rerun   # the same, link model included
```

The fit takes about ten minutes. Every run loads `fading.yaml` into the comparison's scenario, runs
`link.Link.faded_power` at 60 pulses, and stops if its shadowing and fading differ from the fit's
own by more than 1e-9 dB.

## How it works

1. `fading_data.py` runs the median link model (no clutter on the path, no cover) at every heard
   pulse and at every **missed** pulse: one the tag sent while the drone was at least 6 m above
   take-off but no detector confirmed. A missed pulse's time comes from the heard pulses either
   side (the tags pulse at a fixed interval), its position from the flight's one-second track.
2. The **detection level** is the predicted signal-to-noise ratio above which 98% of pulses were
   heard: the share heard, fitted as a nondecreasing function of predicted SNR by isotonic
   regression, on the surveys, the range line and tag B on the long-range flight. The fit uses
   only survey pulses above it, so that missed deep fades matter little.
3. A **residual** is measured minus (predicted plus offset), with one offset per tag, the median
   over the set. The statistics matched are the residual's quantiles, the fraction more than 10 dB
   below the median, and the semivariogram (half the mean squared difference of two pulses of one
   tag and one flight) in eight bins of horizontal separation from 0 to 160 m.
4. For each candidate (K, sigma, correlation distance), rf_prop's `FadingField` gives both losses
   at the pulses' own positions for 100 scenario seeds; receiver noise of the size measured where
   the drone hovered is added; the residuals and statistics are formed exactly as the measured
   ones and averaged over seeds.
5. The fit minimizes the sum of Huber losses of the z-scores, each statistic's difference from the
   simulated mean divided by its seed-to-seed standard deviation at the fitted values; coarse grid,
   then a finer one around the best. Uncertainty: leave one flight out, and resample blocks of
   flown track.

`fit_fading.py`'s docstring and `fading_stats.py`'s define every quantity.

**A change from the brief's semivariogram.** The fit counts only pairs of pulses whose drone
heights differ by less than 5 m. During each climb after take-off the drone rises over one spot,
so most pairs less than 5 m apart horizontally are tens of meters apart in height, and their
residuals differ far more than pairs at the same separation along a leg. That is the median
model's error in how the signal changes with height near the ground, which neither fading term
represents (rf_prop's shadowing does not depend on height). The brief's all-pairs semivariogram is
in `statistics.csv` and is fitted as a variant (`all_pairs` in `results.csv`).

## Files

| File | What it holds |
|---|---|
| `fit_fading.py` | The script: detection level, hover noise, the fits, uncertainty, held-out tests, outputs. |
| `fading_data.py` | Heard and missed pulses and the link model at each (`--rerun`). |
| `fading_stats.py` | The statistics and the simulation through rf_prop's `FadingField`. |
| `fading_figures.py` | The figures. |
| `predictions.csv.gz` | Every heard and missed pulse of the Graythwaite flights and the found tags, with the median model's prediction. |
| `fading.yaml` | The fitted values as a scenario's `fading:` block. |
| `results.csv` | Long table, one row per result, by `section`: residual spread per set and tag (`residuals`), the detection level and pulse counts (`detection`), hover noise (`hover`), every fit and variant (`fit`), leave-one-flight-out and bootstrap spread (`uncertainty`), rf_prop's analytic shadowing covariance against the simulation (`analytic_check`), and internal checks (`check`). |
| `statistics.csv` | Every statistic of every set: measured, simulated mean and seed-to-seed standard deviation at the fitted values, z-score; pulse and pair counts. |
| `detection.csv` | Pulses expected and heard in 2 dB bins of predicted SNR, per tag and flight kind and pooled, with the isotonic share; the three found tags too, for comparison only (they are not used for the level). |
| `surface.csv` | The distance at every grid point the main fit evaluated. |
| `bootstrap.csv` | The fitted values of each block-bootstrap resample. |
| `summary.txt` | All of the above as text. |
| `figures/` | `detection.png`, `fit.png`, `surface.png`, `heldout.png`. Re-created by every run but not compared by `--check`, since PNG bytes depend on the matplotlib version and fonts. |
