---
description: "Task w2-6: fit the loss in the cover at each Cumbria tag (ITU-R P.833) on the surveys, test it on the range line"
---

You are task w2-6 (task id `w2-6-cover-fit`) in `~/Developer/uavrt_sim`. Before anything else, make your
own worktree and branch, `w2-6-cover-fit`, as `CLAUDE.md` describes under "Your branch and folder",
and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md`, especially section 3 and section 6, rules 3 and 9: clutter off the path,
   and the cover at the tag.
3. `uavrt_sim/models/cover.py` and `uavrt_sim/models/link.py`: the model you are fitting.
4. `validation/cumbria/report/report.pdf` (or `.html`): the validation report, above all sections 2
   (offsets), 7, 9 (angle, and tag B's excess at steep angles), 14 and 17.
5. `validation/cumbria/comparison/compare.py`: the statistics to reuse (offsets, MAD, angle bins).
6. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report.

The lidar is in the shared data folder (`~/uavrt_sim_data/cumbria-graythwaite/`).

## What this task is

Michael and the coordinator decided (2026-12-07) that the vegetation over a tag is a loss of its
own, not clutter along the path. The model is ITU-R P.833-10 equation (1) for a terminal in
woodland, along the direct path from the tag to the drone, leaving the cover through the canopy
top or its side. So the loss depends on the angle at which the drone sees the tag: largest low
down, levelling off at a maximum `A_m`. The constant part of any loss is absorbed by the fitted
offset per tag, so only the **shape against angle** can be tested. This task tests it.

Tag A was under a tree's root ball; tag B under rocks. Tag B was heard about 10 dB more strongly
than tag A, relative to the model, when the drone was 60 to 90 degrees above it (report section
9). A cover loss that falls as the angle rises would produce exactly that if tag B's cover were
denser or taller than tag A's. That is a hypothesis to test, not a result.

**You own** (besides your report, `docs/reports/w2-6-cover-fit.md`): a new folder,
`validation/cumbria/cover_fit/`. Read everything else; change nothing outside your folder.

**Pre-approved packages:** those already in `pyproject.toml` and `validation/cumbria/requirements.txt`,
plus `scipy` for the fit.

## Do

1. **Fit on the three surveys only** (`compare.load_pulses()` gives them). For each tag, fit the
   cover's `canopy_height_m`, `specific_attenuation_db_per_m` and `max_attenuation_db` (and
   `extent_m` if the data can say anything about it; if not, leave it unlimited and say so),
   together with the tag's offset. The link model with no cover and `path_clutter: false` is the
   baseline. Set the cover through the scenario (`TagSpec.cover`), so the fitted values are ones a
   scenario file can carry.
2. **Compare, on the surveys**: the baseline (offset only), P.833 with its defaults (only
   `canopy_height_m` set), P.833 fitted, and one simpler alternative, a loss linear in the angle (two
   numbers per tag). Report MAD, 10th to 90th percentile, RMS and the residual against angle, with
   the parameter count of each. Say whether the fitted values are physically sensible (canopy
   heights from the notebook or the lidar where you can find them).
3. **Test on the range line, without refitting the shape**: keep each tag's fitted cover and fit
   only a new offset per tag on the range line (`compare.load_pulses(kinds=("range_line",))`).
   Does the fitted cover lower the range line's MAD against the baseline? This is the test that
   counts; the surveys alone cannot tell a real angle effect from an error elsewhere that depends
   on angle (the drone antenna's pattern, the two-ray model's ground).
4. **Check what else could cause the angle dependence**: the same fits with the drone antenna
   isotropic instead of the hanging dipole, and with `polarization: vertical` instead of
   `horizontal`. If one of those removes it as well, say so.
5. **Write the fitted values** in a file a scenario can use, `validation/cumbria/cover_fit/cover.yaml`,
   one `cover:` block per tag, and the full numbers in `results.csv`, re-created by a script with a
   `--check` mode as in the other validation folders.

## Done when

The script re-creates its outputs, the offline tests pass, and the report answers: does an angle-
dependent cover loss improve the fit on the surveys, does the improvement survive on the range line,
and what values does it give each tag?

## Report

Write `docs/reports/w2-6-cover-fit.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Give the recommended values
for the scenario under "For the coordinator", including whether to use P.833's defaults for tags
whose cover is unknown.

## Out of scope

Changing any model code, the contract, the report or the comparison, and the found-tag datasets
(the coordinator adds those to the report after this task).
