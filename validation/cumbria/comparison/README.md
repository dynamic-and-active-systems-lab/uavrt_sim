# Predicted against measured signal at Graythwaite

The simulator's link model (`uavrt_sim/models/link.py`) run at each of the 3,247 confirmed pulses
of the three Graythwaite surveys (`../pulses.csv`), and compared with the measured signal density
through one fitted offset per tag. The findings are in the task report,
`docs/reports/w2-2-cumbria-comparison.md`.

## Running it

From the repository root, with the Environment Agency lidar for the site in the shared data
folder (`~/uavrt_sim_data/cumbria-graythwaite/ea_lidar_dtm_1m/`) and GLO-30 cached or
downloadable:

```bash
pip install -r validation/cumbria/comparison/requirements.txt   # matplotlib
python validation/cumbria/comparison/compare.py --wide           # about 10 minutes
python validation/cumbria/comparison/compare.py --quick          # under a minute: no tag-position search
```

## Files

| File | What it holds |
|---|---|
| `compare.py` | The comparison: predictions, offset fit, statistics, variants, tag-position search. Its docstring defines every term used in the outputs. |
| `figures.py` | The figures, called by `compare.py`. |
| `scenario.yaml` | The baseline scenario: the two tags on the Graythwaite site, the hanging half-wave dipole. |
| `pulses_baseline.csv` | Every pulse with every component of the baseline prediction, the offset, the residual and the flags. |
| `variants.csv` | Per variant and tag: offset, residual spread, per-flight median residual, range of the angle-binned offsets. |
| `angle_bins.csv` | Per variant: offsets fitted in bins of depression angle, for each tag and for tag B minus tag A, with standard errors. |
| `per_flight.csv` | Baseline residual spread per tag and flight, and for pulses above and within the receiver's bench-tested range. |
| `position_search.csv`, `position_search_wide.csv` | Residual spread with each tag moved on a grid (up to 5 m in 1 m steps; up to 40 m in 5 m steps). |
| `summary.txt` | The headline numbers, as printed by the last run. |
| `figures/` | The PNG figures. |
