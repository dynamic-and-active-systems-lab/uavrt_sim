---
description: "Task w4-1: fit the Rician K-factor, the shadowing standard deviation and its correlation distance to the Cumbria validation residuals"
---

You are task w4-1 (task id `w4-1-fading-fit`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w4-1-fading-fit`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. rf_prop's contract, `docs/INTERFACES.md` in `~/Developer/rf_prop`, section 13: the fading and
   shadowing model you are fitting, with its equations. `rf_prop/fading.py` is its code. Check first that
   `from rf_prop import fading` works in your environment. If it does not, rf_prop's task rp1-1 is not
   merged and pinned yet: stop, write a report saying so, and push nothing else.
3. `validation/cumbria/report/report.pdf` (or `.html`), above all the Summary, "Conclusions", and
   sections 15 and 19: the scatter found, and which pulses the receiver missed.
4. `validation/cumbria/comparison/compare.py` (`load_pulses`, `predict`, `fit_offset_db`, `spread`) and
   `validation/cumbria/cover_fit/fit_cover.py`: the loaders and the layout of a fitting task.
5. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report.

The lidar is in the shared data folder (`~/uavrt_sim_data/cumbria-graythwaite/`).

## What this task is

The validation report found the model's median right to a few dB but single pulses scattered by 5.4
to 7.3 dB with a heavy low tail, partly correlated over tens of meters. rf_prop now has a model for
that scatter with three numbers: the Rician K-factor in dB (`k_factor_db`), the shadowing standard
deviation (`shadowing_sigma_db`) and its correlation distance (`shadowing_corr_distance_m`). This
task finds the values that best reproduce the measured scatter, says how well they do and how sure
they are, and writes them where a scenario can use them. It changes no model.

A residual is `measured - (predicted + offset)` in dB, with the offset one constant per tag
(`compare.fit_offset_db`), as in the report. Everything not in the median model lands in the
residual: fast fading, shadowing, and also the tag's direction-dependent loss (tag B's 10 dB), the
antenna's shallow null and any error in the tag position. The fit cannot tell them apart, so its
values are upper bounds on fading and shadowing. Say that where you state them.

**You own** (besides your report, `docs/reports/w4-1-fading-fit.md`): a new folder,
`validation/cumbria/fading_fit/`. Read everything else; change nothing outside your folder.

**Pre-approved packages:** those already in `pyproject.toml`.

## Do

1. **Residuals.** For the three surveys, the median model as it now stands (no clutter on the path,
   no cover), one offset per tag. Report their pulse counts and their spread as the report does.
2. **Missed pulses bias the tail.** The pulses in the dataset are those the receiver heard, so
   deep fades are missing and the low tail of the residuals is too short. From the 1 Hz tracks
   (report section 15) find the predicted signal level above which almost every pulse was heard,
   and fit on the pulses above it, so that the missing fades matter little. State the level, how you
   found it, and how many pulses remain. Also fit on all pulses, and say how far the answers differ.
3. **Statistics to match.** For each tag and pooled: the residual quantiles at 2, 5, 10, 25, 50, 75,
   90, 95 and 98%; the fraction of pulses more than 10 dB below the median; and the semivariogram
   of the residuals (half the mean squared difference between two pulses of the same tag in the
   same flight) in lag bins by horizontal separation: 0 to 1, 1 to 2, 2 to 5, 5 to 10, 10 to 20, 20
   to 40, 40 to 80 and 80 to 160 m. Use the pairs only within one flight.
4. **Simulated statistics.** For a candidate (K, sigma, correlation distance), build a scenario with
   fading enabled, evaluate the two losses at the pulses' own positions (the drone positions, as
   the rest of the validation uses them) for many seeds (at least 100). Turn each seed's losses into
   residuals exactly as the measured ones are made: subtract a per-tag offset fitted the same way
   (`compare.fit_offset_db` is a median) on the same pulses. The offset absorbs part of the shadowing
   when the correlation distance is long against the survey, and the measured residuals have lost
   that part too. Then compute the same statistics and average them over seeds. The tag's direction
   term and the rest are not simulated, so say how the fit treats them.
4a. **Hovering.** Where the drone hovered, or moved less than a quarter wavelength (0.5 m) between
   pulses, the model's two losses do not change, so the measured pulse-to-pulse scatter there is
   receiver measurement noise or change over time (vegetation or the whip moving), which the model
   does not have. Measure it where the data allow and compare it with the scatter you fit. If it is
   not small, add it to the simulation as independent noise of that size and say so.
5. **Fit.** Choose the three values that make the simulated statistics closest to the measured
   ones: say what distance you minimize and why, and make it robust to the few extreme pulses. Search
   with a coarse grid first and refine, and show the surface so a reader can see how sharply the data
   fix each number. Give each value an uncertainty by leaving out one flight at a time and by
   resampling blocks of track within flights, each block longer than the fitted correlation
   distance (resampling single pulses would treat correlated pulses as independent and understate
   the uncertainty), and say which of the two is larger. Also give, at the fitted values, how much
   each statistic varies from seed to seed: the measured data are one realization of the field, so
   a match closer than that variation means nothing. Use it to weight the distance you minimize.
6. **Test on what was not fitted.** Keep the three values and compare the simulated and measured
   statistics on the range line (refit only each tag's offset) and on the three found-tag datasets.
   Does the fraction more than 10 dB off, and the spread, come out right?
7. **Adequacy.** Say whether any combination in the model reproduces the measured heavy low tail
   and the correlation at 5 to 40 m together, or whether the best fit trades one against the other.
   Search K from Rayleigh (`-.inf`) up to 30 dB, which is practically no fast fading (rf_prop 0.2.0
   also accepts `.inf` for none). If K runs to either end or the fit is poor, say so and say what the
   data would need. If your rf_prop has `fading.shadowing_covariance_db2` (0.2.0 and later), its
   analytic covariance is a check on the shadowing part of your simulated semivariogram. Do not add terms to the model; propose them under "For the coordinator".
8. **Write the values** to `validation/cumbria/fading_fit/fading.yaml`, one `fading:` block a
   scenario can use (contract section 13), with a comment line giving the data, the date and the
   level from item 2. Write the full numbers to `results.csv`, re-created by a script with a
   `--check` mode, as `cover_fit/` does.

## Done when

The script re-creates its outputs, the offline tests pass, and the report answers: what are the three
values, how sure are they, how much do they change if the missed pulses are included, and does the
fitted model reproduce the range line and the found tags.

## Report

Write `docs/reports/w4-1-fading-fit.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Give the values for the
scenario's `fading` block under "For the coordinator".

## Out of scope

The detection model (the chance of hearing a pulse given its signal level; the coordinator briefs
that next, from the same tracks), the tag's direction-dependent loss, changes to any model, the
contract, the comparison or the report, and field data not already in `validation/cumbria/`.
