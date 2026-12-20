---
description: "Task w5-3: the tag's random direction term in the fast simulator, the Cumbria replay regenerated under the current rules, and its far-range bracket with two-ray alone"
---

You are task w5-3 (task id `w5-3-direction-and-replay`) in `~/Developer/uavrt_sim`. Before anything
else, make your own worktree and branch, `w5-3-direction-and-replay`, as `CLAUDE.md` describes under
"Your branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md` section 13, above all "Where the results can be trusted" and "The tag's
   direction term" (both new on 2026-12-19), and the chain per pulse.
3. `docs/reports/w5-1-fast-replay.md` and `docs/reports/w5-2-fast-drone-sweeps.md`, and the code in
   `uavrt_sim/fast/`.
4. rf_prop's task rp2-1 report, step 5 (`docs/reports/rp2-1-residual-diagnosis.md` in
   `~/Developer/rf_prop`, read-only) and its tables in `studies/rp2-1-residual-diagnosis/tables/`
   (`direction_fit.csv`): what Cumbria tag B's direction term looked like.
5. `validation/fast_replay/` (`make_inputs.py`, `replay.py`, its README).
6. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report.

## What this task is

Three small pieces of follow-up, all in the fast simulator and its replay:

- **The tag's direction term** that the contract now defines, which rf_prop's coordinator asked
  for after finding about 10 dB at Cumbria tag B.
- **The replay regenerated.** `validation/fast_replay/results/` was made before task w5-2 added the
  two kinds of short miss (with the confirmation share the coordinator then set: steady by level),
  so `replay.py --check` fails. Regenerate it under the current rules.
- **The far-range bracket.** rf_prop's model is validated only to 500 m. The replay gets a second
  set of runs with the blend pushed out (two-ray alone), so the report shows how much the
  far-range results depend on the far model.

**You own** (besides your report, `docs/reports/w5-3-direction-and-replay.md`): `uavrt_sim/fast/`,
the tests `tests/test_fast_*.py`, and `validation/fast_replay/`. Everything else is read-only,
including the contract, `models/scenario.py` (it already reads `direction`) and
`tests/test_contract.py`.

**Pre-approved packages:** none beyond `pyproject.toml`'s.

## Do

1. **The direction term,** exactly as section 13 says: the random shape, drawn once per tag from
   `tag_direction/<tag id>`; scaled to the tag's `peak_to_peak_db` and to a median of 0 over azimuth;
   applied above `above_elevation_deg`; added to the received power before the level jitter; logged as
   `direction_db` in the truth log. Azimuth and elevation are the drone's as seen from the tag (from
   rf_prop's `LinkResult`; say how you turned them around). Tests: the range and median over azimuth;
   zero below the elevation; reproducible per seed; adding a tag leaves the other tags' terms
   unchanged; nothing changes for a tag without `direction`; the step-by-step `Sim` and a replay agree.
   Then a short check in your report: the term at 10 dB above 60 degrees against tag B's fitted one
   (rp2-1's `direction_fit.csv`): similar size, of course not the same shape.
2. **The replay regenerated.** Run `make_inputs.py` (its scenarios now carry the measured radio
   loss) and `replay.py` as they stand, under the current rules, and commit the new results and
   figures. Report what moved against w5-1's results: pulses heard, SNR, the runs of misses (the
   field's short misses should now come out about right, as w5-2's `steady-share` setting showed),
   false reports. Do not add the direction term to the main replay: its shape is random and would
   not reproduce tag B's.
3. **The far-range bracket.** A second set of replay runs with `propagation.blend_start_m` and
   `blend_end_m` beyond the site (say 50,000 and 60,000 m: two-ray alone), everything else the same,
   in its own results folder, with `--check` covering it. Compare the two sets with the field by
   distance band (0 to 500 m, 500 to 1,000 m, beyond 1,500 m): pulses heard, median SNR. Say which bands
   the far model and two-ray bracket the field in, and where neither does. Remember the transmit
   powers are fitted on the surveys with the blend; say whether the bracket runs need their own fit,
   and if so do it the same way and say so.
4. **README** of `validation/fast_replay/`: the rule from section 13 that results beyond 500 m are
   pessimistic and unvalidated, and how to read the bracket.

## Done when

The direction term is built and tested; `replay.py --check` passes for both sets; the offline tests
pass; and the report answers what moved in the regenerated replay, and how far apart the two sets
are by distance band against the field.

## Report

Write `docs/reports/w5-3-direction-and-replay.md` in the format in `docs/reports/README.md`, then
commit, push and open a draft pull request as `CLAUDE.md` describes under "Finishing".

## Out of scope

Changes to rf_prop, the link or fading; fitting the direction term to tag B; the channel filter
(gap 12).
