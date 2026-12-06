---
description: "Task w1-3b: pass each site's refractivity (dN and N0 from the ITU maps) into the P.1812 wrapper"
---

You are task w1-3b (task id `w1-3b-site-refractivity`) in `~/Developer/uavrt_sim`. Before
anything else, make your own worktree and branch, `w1-3b-site-refractivity`, as `CLAUDE.md`
describes under "Your branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`, then `docs/INTERFACES.md` sections 5, 6, 7 and 9 (gap 7).
2. `docs/reports/w1-3-terrain-model.md`, item 4 for the coordinator: the finding this task acts on.
3. `uavrt_sim/models/terrain_model.py`, `tests/test_terrain_model.py`, and
   `uavrt_sim/models/scenario.py` (read-only to you; `SiteSpec` now has
   `refractivity_lapse_n_units_per_km` and `sea_level_refractivity_n_units`).
4. `~/Developer/uavrt/docs/WRITING_RULES.md`.

## What this task is

Today `terrain_loss` always uses the ITU's global reference refractivity (dN 40.1, N0 315). Sites
can now give their own median values from the ITU-R P.1812 maps. Add two optional arguments at
the end of `terrain_loss`, `refractivity_lapse_n_units_per_km: float | None = None` and
`sea_level_refractivity_n_units: float | None = None`, and pass them to Py1812 when given; when
either is None, keep today's reference values for that one. Record which values were used in
`notes`.

**You own** (besides your report): `uavrt_sim/models/terrain_model.py`,
`tests/test_terrain_model.py`, and, as a one-time exception the coordinator grants for this task,
the `terrain_model` entry of `tests/test_contract.py`, which must list the two new arguments in
that order. Nothing else.

**Pre-approved packages:** none.

## Tests

- With no refractivity given, every existing result is unchanged.
- With the Ponui values (dN 43.3, N0 333.7), Py1812 receives exactly those, and `notes` says so.
- The ITU validation examples still pass.
- Values outside the range the ITU maps contain raise `ValueError` naming the argument (find the
  range from the Recommendation, and cite it).

## Done when

All tests pass offline, the contract test passes with the new entry, and the report is written,
committed, pushed and opened as a draft pull request (`CLAUDE.md`, "Finishing").

## Out of scope

Looking values up from the maps at run time (they cannot be redistributed; site files carry
them), anything outside the files you own.
