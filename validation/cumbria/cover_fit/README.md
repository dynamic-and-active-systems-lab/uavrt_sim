# Cover over the Graythwaite tags: fitted on the surveys, tested on the range line

Task w2-6. The loss in the vegetation over a tag is ITU-R P.833-10 equation (1) along the direct
path from the tag to the drone (`docs/INTERFACES.md` section 6, rule 9; `uavrt_sim/models/cover.py`).
This folder fits that loss's shape against angle for tags A and B on the three surveys of
2025-11-21, and tests the fitted shape on the range line flown the same morning, with only a new
offset per tag. The findings are in the task report, `docs/reports/w2-6-cover-fit.md`.

## Rebuilding

From the repository root, with the Graythwaite lidar in the shared data folder and the project
installed (`pip install -e .`, which brings `scipy`):

```bash
python validation/cumbria/cover_fit/fit_cover.py --rerun           # link model at every pulse, then the fits
python validation/cumbria/cover_fit/fit_cover.py                   # the fits only, from predictions.csv.gz
python validation/cumbria/cover_fit/fit_cover.py --check           # re-create into a temporary folder, compare
python validation/cumbria/cover_fit/fit_cover.py --check --rerun   # the same, link model included
```

Every run also writes a scenario file with each fitted cover in `cover.yaml`, loads it with
`scenario.load_scenario`, runs the link model at 240 pulses (60 per tag and kind of flight) for each, and stops with an error if the
received power differs from the fit's own arithmetic by more than 1e-6 dB.

## Files

| File | What it holds |
|---|---|
| `fit_cover.py` | The script. Its docstring defines every quantity. |
| `predictions.csv.gz` | The link model with no cover at every survey and range-line pulse, for the baseline (hanging half-wave dipole, tag horizontally polarized, clutter off the path), the drone antenna isotropic, and the tag vertically polarized. |
| `results.csv` | One row per link-model variant, cover model, tag and kind of flight: fitted parameters, number of values fitted per tag, offset, MAD, 10th to 90th percentile, RMS, the spread of median residuals across angle bins, and the change in MAD from no cover with a 5 to 95% block-bootstrap interval. |
| `angle_bins.csv` | Median residual and its standard error in each angle bin, for the same rows. |
| `cover.yaml` | Two fitted covers for each tag, as scenario `cover:` blocks: P.833 with gamma, A_m and extent fitted, and with A_m held at P.833-10 equation (2). Neither is recommended (task report). |
| `canopy.csv` | Canopy height estimates: GLO-30 (a radar surface model) minus the lidar's bare ground, at and around each tag and at the take-off points. |
| `b_minus_a.csv` | Tag B's median residual minus tag A's in each angle bin, surveys, no cover, for each link-model variant. |
| `steep_by_side.csv` | Survey pulses with the drone at least 60 degrees above the tag, split by whether it was north or south of the tag. |
| `tag_b_moves.csv` | Not asked for by the brief: tag B moved up to 20 m north and east, to see whether a position error explains its excess at steep angles. |
| `cross_validation.csv` | Not asked for by the brief: the shape fitted on two surveys and tested on the third. |
| `summary.txt` | All of the above as text. |
| `figures/residual_vs_angle.png` | Median residual against angle per model, surveys and range line. Re-created by every run but not compared by `--check`, since PNG bytes depend on the matplotlib version and fonts. |
