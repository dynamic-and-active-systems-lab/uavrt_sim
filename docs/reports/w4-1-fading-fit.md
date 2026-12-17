# w4-1-fading-fit: fading and shadowing fitted to the Cumbria residuals

**Status:** Done. **Date:** 2026-12-16. **Branch:** w4-1-fading-fit.
**Commit:** e8820ca (the fit; this line added after). **Pull request:** draft, opened from this branch.

The fitted values are a Rician K-factor of 0 dB, a shadowing standard deviation of 3.6 dB and a
shadowing correlation distance of 80 m. They come from 3,019 pulses of the three Graythwaite surveys,
with 1.7 dB of receiver noise added in the simulation. They are upper bounds: the residuals also
hold tag B's direction-dependent loss, the antenna's shallow null and any tag position error, and
the fit cannot tell those from fading and shadowing. The standard deviation is fixed well (2.9 to
4.4 dB, 95% block-bootstrap range), the K-factor fairly well (-3 to +2 dB), and the correlation
distance poorly (28 to 160 m). Including the pulses near the detection limit changes only the
standard deviation, by +0.2 dB. With these values the simulation reproduces the measured spread
and deep-fade fraction for the dropped collar and for the kiwi Mauri. For the range line and the
kiwi CH19 it gives about half the measured share of deep fades. No single setting of the three
values matches the deep tail and the correlation at 5 to 20 m together (item 7).

## What was built

A new folder, `validation/cumbria/fading_fit/`, laid out like `cover_fit/`:

- `fit_fading.py`, the script. `--rerun` runs the link model, the default run does the fit,
  `--check` re-creates every output in a temporary folder and compares byte for byte.
- `fading_data.py` places the missed pulses and runs the link model at heard and missed pulses
  alike.
- `fading_stats.py` holds the statistics and the simulation through rf_prop's `FadingField`.
- `fading_figures.py` draws the four figures.
- Outputs: `fading.yaml` (the scenario block), `results.csv`, `statistics.csv`, `detection.csv`,
  `surface.csv`, `bootstrap.csv`, `summary.txt`, `predictions.csv.gz`, `figures/`, and a
  `README.md` that defines every file.

Definitions used below. A **residual** is measured minus (predicted plus offset), in dB. The
prediction is the median link model as it now stands (no clutter on the path, no cover), and the
offset is one constant per tag: the median over that tag's pulses in the set
(`compare.fit_offset_db`). **Predicted SNR** (signal-to-noise ratio) is the predicted power plus the
tag's offset minus the median noise density of that tag's heard pulses in the flight. The
**semivariogram** at a separation is half the mean squared difference between the residuals of
two pulses of the same tag in the same flight whose drone positions are that far apart
horizontally. **z** is the measured statistic minus the simulated mean, divided by the statistic's
seed-to-seed standard deviation at the fitted values.

### The answers, item by item

**1. Residuals.** With the model as it now stands, the surveys' fitted pulses (drone at least 6 m
above take-off) give the report's numbers. Tag A: 1,562 pulses, MAD 4.17 dB (normal-equivalent
6.18 dB), 10th to 90th percentile 15.9 dB, RMS 6.8 dB. Tag B: 1,574 pulses, MAD 3.68 dB
(5.45 dB), 14.8 dB, 6.3 dB. Residuals more than 10 dB below the median: 8.6% (A) and 7.5% (B).
The link model, rerun here, matches the report's predictions at all 5,032 Cumbria and 2,336
found-tag pulses to 5e-5 dB, the rounding of the report's file.

**2. Missed pulses.** The level is 17.9 dB of predicted SNR. Above it, 98% of pulses were heard;
it is also where 95% and 99% are reached. Method: each tag pulses at a fixed interval (1.505 s
during the surveys), so a gap of k intervals between heard pulses holds k - 1 missed ones. Each
missed pulse's position is interpolated from the flight's one-second track, and the link model is
run there. The share heard against predicted SNR is fitted as a nondecreasing curve by isotonic
regression on the surveys, the range line and tag B on the long-range flight. Tag A on the
long-range flight is left out: its own offset is biased upward, because only its strongest pulses
were heard (report section 15). The surveys missed few pulses: 22 of 3,158 expected with the drone
at least 6 m up, and 8 of 3,027 above the level. The fit keeps 3,019 of the 3,136 survey pulses;
115 of the 117 dropped are tag A's. Fitting on all 3,136 pulses gives the
same K-factor and correlation distance and a standard deviation of 3.8 dB in place of 3.6 dB.
`figures/detection.png` shows the curve.

**3. Statistics.** For each tag and pooled: quantiles at 2, 5, 10, 25, 50, 75, 90, 95 and 98%;
the fraction more than 10 dB below the median; and the semivariogram in the brief's eight bins
from 0 to 160 m, with pairs only within one flight. All are in `statistics.csv`.

One change, which the coordinator should judge. The fit counts only pairs of pulses whose drone
heights differ by less than 5 m. During each climb after take-off the drone rises over one spot,
so most pairs within 5 m horizontally are tens of meters apart in height. Those pairs differ far
more than pairs at the same separation along a leg. Pooled semivariogram at 0-1, 1-2 and 2-5 m:
46, 45 and 60 dB² for pairs at least 5 m apart in height, against 20, 25 and 27 dB² for pairs
less than 5 m apart. With level pairs only, the fit set's semivariogram rises from 18 dB² at 0-1 m to 38 dB² at
80-160 m, the shape of a correlated field. The jump with height reflects how the median
model's error changes with height near the ground, which neither fading term represents
(rf_prop's shadowing is the same at every height). The brief's all-pairs semivariogram is
reported too and fitted as a variant: K -1 dB, sigma 3.2 dB, correlation distance 87 m.

**4. Simulation.** For each candidate, rf_prop's `FadingField` gives both losses at the pulses'
own drone positions for 100 scenario seeds. Each seed's losses become residuals the same way as
the measured ones: the per-tag median over the same pulses is subtracted, so the offset absorbs
the same part of the shadowing. The statistics are then averaged over seeds. Two shortcuts make
the grid fast without changing a number. With one seed, rf_prop draws the same waves whatever the
values, so the fast fading depends on the K-factor alone and the shadowing is sigma times a unit
field. The semivariogram is then assembled from pair sums. Both shortcuts are checked at the
fitted values: 4e-15 dB against a `FadingField` built with all three values, and 3e-14 dB² against
the semivariogram computed directly. The tag's direction term, the antenna's null and position
error are not simulated. They are part of the measured residual, and the fit charges them to
fading and shadowing; that is why the values are upper bounds.

**4a. Hovering.** There are 133 pairs of consecutive pulses (55 on the surveys, 78 on the range
line) with the drone moved less than 0.5 m (median 0.07 m). Their measured-minus-predicted
differences give 1.70 dB per pulse (1.4826 MAD divided by the square root of 2; RMS gives
2.16 dB), 1.64 dB on the surveys and 1.70 dB on the range line. The fitted model alone gives
0.52 dB over the same pairs, so most of this is receiver noise or change over time. At 1.7 dB its
variance is under a tenth of the 38 dB² long-lag semivariogram, which is small but not negligible.
The simulation therefore adds independent normal noise of 1.7 dB to every pulse. Without it the
fit gives K 0 dB, sigma 3.9 dB and a correlation distance of 48 m.

**5. Fit.** The distance minimized is the sum, over 17 pooled statistics, of Huber's loss
(c = 1.345) of each z-score. The 17 are the quantiles except the median, which is zero by
construction, plus the deep-fade fraction and the eight semivariogram bins. Dividing by the
seed-to-seed standard deviation weights each statistic by how much one realization of the field
can move it, so no statistic counts for more than the data can show. Huber's loss stops one badly
matched statistic from dominating. The weights are recomputed at each new best until it stops
moving (five passes). The search is a coarse grid (15 K-factors from Rayleigh to 30 dB and none,
sigma 0 to 10 dB, correlation distance 1 to 320 m) and then a finer grid around the best. The
surface is in `figures/surface.png` and `surface.csv`. It is sharp in sigma and in K above 2 dB,
shallow toward Rayleigh, and shallow in correlation distance from about 20 to 320 m.

Uncertainty, 2.5 to 97.5% (16 to 84%) of 200 block-bootstrap refits: K -3 to +2 dB (-1 to +1),
sigma 2.9 to 4.4 dB (3.2 to 4.0), correlation distance 28 to 160 m (56 to 104). Each block is at
least 240 m of flown track (three fitted correlation distances), and blocks are resampled within
each tag and flight. Leaving one flight out gives K -1 to 0 dB, sigma 3.3 to 3.4 dB and correlation
distance 67 to 87 m. The bootstrap spread is the larger of the two for all three values, so it is
the one to quote. Seed-to-seed scatter of the statistics at the fitted values (pooled): quantiles
0.2 to 0.6 dB (0.58 dB at 2%), the deep-fade fraction 0.6 percentage points, and the
semivariogram 4 to 7 dB² below 5 m and 1.4 to 2.0 dB² from 5 to 160 m. Every match closer than
that means nothing. The fitted statistics are within 1.8 of it except the semivariogram at
10-20 m (z = -3.0).

**6. Held out.** The three values are kept, and only each tag's offset is refitted. Pulses are
taken above the same predicted-SNR level; figures are measured and simulated, pooled over tags:

| Set | Pulses | MAD (dB) | 10-90% (dB) | More than 10 dB off | More than 10 dB below |
|---|---|---|---|---|---|
| Range line | 872 | 4.6 / 4.0 | 19.0 / 15.6 | 15.9% / 10.3% | 14.2% / 7.5% |
| Ponui, CH19 | 201 | 4.8 / 3.8 | 22.3 / 15.0 | 16.4% / 9.5% | 14.9% / 7.1% |
| Ponui, Mauri | 205 | 3.6 / 3.7 | 15.5 / 14.7 | 10.7% / 8.7% | 10.2% / 7.1% |
| Dropped collar | 803 | 3.7 / 3.9 | 15.0 / 15.4 | 11.5% / 10.1% | 6.6% / 7.3% |

The collar and Mauri come out right. The range line and CH19 have about twice the simulated share
of deep fades and a wider spread. CH19 is the tag under a bush heard with an untrimmed antenna
(report section 18). On the range line, the pulses past the tags on the straight leg fell off
faster than any model (report section 14). For Ponui the level is less meaningful: Mauri was heard
at only 69 to 87% even at 16 to 22 dB predicted SNR, which suggests the detector or antenna setup
there differed. With every pulse in place of those above the level the results are similar (`summary.txt`,
item 6), except that the collar's share more than 10 dB off either way rises to 14.8% against
10.2% simulated.

**7. Adequacy.** No combination reproduces the deep low tail and the correlation at 5 to 40 m
together, and the best fit trades one against the other. Fitting the distribution alone gives
Rayleigh fading (K -inf), sigma 3.0 dB and a 226 m correlation distance, and misses the
semivariogram at 10-20 m by z = -4.8. Fitting the semivariogram alone gives K 2 dB, sigma 4.0 dB
and 40 m, and leaves the 5% quantile too shallow (z = -2.8). Fitting only the tail and the 5 to
40 m semivariogram gives K 4 dB and sigma 6.0 dB, but then the semivariogram at 80-160 m is too
large (z = -3.0). The reason is visible in `figures/fit.png`. The measured semivariogram is
26-27 dB² from 5 to 20 m, so the part that varies from pulse to pulse (fast fading plus noise)
can have at most about that much variance. A Rician fading with so little variance (K about
2 dB or more) has too light a low tail. The data would need a fast-fading term with a heavier low
tail for its variance than the Rician has, or deep fades from a separate cause (below). K does not
run to either end of its range: the best is 0 dB, though Rayleigh is only slightly worse.

rf_prop's analytic covariance (`fading.shadowing_covariance_db2`) checks the shadowing part of
the simulated semivariogram. With 100 seeds the two agree within 1 standard error from 2 to
160 m. At 0-1 and 1-2 m the simulation is 22% and 13% low, 3.4 and 2.3 standard errors. This is
slow convergence, not an error. Short lags depend on the few waves with the largest wave numbers,
so each seed's value is skewed (median 0.79 of the mean). With 2,000 seeds the ratio is 0.94 at
0-1 m and within 0.6% of 1 everywhere else. The amounts are 0.03 and 0.24 dB², against 18 to
23 dB² measured there, so they do not move the fit.

**8.** `fading.yaml` holds the block, with comment lines giving the data, the fit date and the
level. Every run loads it into the comparison's scenario, runs `link.Link.faded_power` at 60
pulses, and stops if the shadowing plus fading differ from the fit's own by more than 1e-9 dB
(largest difference 6e-12 dB).

## How it was checked

- `python validation/cumbria/fading_fit/fit_fading.py --check` re-creates `results.csv`,
  `statistics.csv`, `detection.csv`, `surface.csv`, `bootstrap.csv`, `fading.yaml` and
  `summary.txt` in a temporary folder and compares them byte for byte: they matched. The figures
  are re-created but not compared. Two full runs before it gave identical numbers.
- `--check --rerun` (the link model included) was not run. `--rerun` itself was run, and its
  predictions match the validation report's to 5e-5 dB (item 1).
- Internal checks in every run: the two simulation shortcuts (item 4), `fading.yaml` through
  `Link.faded_power` (item 8), and the analytic covariance (item 7).
- `python -m pytest -m "not network"`: 102 passed, including `tests/test_contract.py`. No tests
  were added. The folder's checks are its `--check` and the run-time comparisons above, as for
  `cover_fit/`.
- Not checked: how the result depends on the number of shadowing and fast-fading waves (the
  defaults, 200 and 64, were used); and whether 100 seeds put the grid's minimum in the same
  place as more seeds would. The weights and the surface use the same 100 seeds, so the minimum
  is not mixed between seed sets.

## For the coordinator

1. Values for the scenario's `fading` block (also `validation/cumbria/fading_fit/fading.yaml`):
   `enabled: true`, `k_factor_db: 0`, `shadowing_sigma_db: 3.6`, `shadowing_corr_distance_m: 80`.
   They are upper bounds and should be stated as such wherever they are used. If the simulator
   adds no receiver noise of its own, the fit without it (K 0 dB, sigma 3.9 dB, 48 m) is the
   consistent choice. The values above assume 1.7 dB of independent noise per pulse, as measured
   where the drone hovered.
2. The semivariogram uses only pairs less than 5 m apart in height (item 3). The brief did not
   say this; I added it because the take-off climbs otherwise fill the short-lag bins. The
   all-pairs fit is given alongside and is close (K -1 dB, sigma 3.2 dB, 87 m).
3. The model cannot match the low tail and the 5 to 20 m correlation together (item 7), and its
   deep-fade share is half the measured one on the range line and CH19 (item 6). I have added no
   term. Candidates for contract section 13, for you to judge:
   (a) a fast-fading distribution with a heavier low tail than the Rician for the same variance,
       such as Nakagami-m with m below 1 or a Rician whose K varies from place to place;
   (b) occasional deep fades from a separate cause, such as the hanging antenna swinging into
       its null, which would depend on attitude and geometry rather than position alone;
   (c) shadowing that changes with height (item 3), at least near the ground;
   (d) the per-tag, direction-dependent term the report already names (tag B's 10 dB). It sits in
       these residuals now, so it raises the fitted sigma and the long correlation distance (tag
       A alone: K -1 dB, sigma 4.0 dB, 160 m; tag B alone: K +1 dB, sigma 3.6 dB, 67 m).
4. For the detection-model brief: on the Cumbria flights the share heard rises from 30% just below
   0 dB predicted SNR to 80 to 90% at 0 to 6 dB, about 94% from 6 to 18 dB and above 99% beyond
   18 dB (`detection.csv`). At Ponui, Mauri was heard at only 69 to 87% at 16 to 22 dB (also in
   `detection.csv`, for comparison only), so the same curve may not carry over to
   that setup. `predictions.csv.gz` here already holds every missed pulse with its position and
   prediction.
5. The rf_prop pin was not touched; this used 0.2.0 as pinned. No packages were added to
   `pyproject.toml`.

## For Michael

Nothing.
