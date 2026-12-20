# Coordinator handoff: uavrt_sim

For the Claude chat session that coordinates uavrt_sim. Written on 2026-12-16 by the coordinator
session that ran from November to December 2026; updated on 2026-12-18, when rf_prop got its own
coordinator (its handoff is rf_prop's `docs/HANDOFF.md`). Read this first, then the files it points to. Update it, or retire it into
`docs/PLAN.md`, as items close.

## Read, in order

1. uavrt_sim: `CLAUDE.md`, `DESIGN.md`, `docs/PLAN.md` (statuses, next work, decisions log),
   `docs/INTERFACES.md`.
2. rf_prop (read-only here): `README.md`, `docs/INTERFACES.md`, `CHANGELOG.md`, for what the
   pinned version provides.
3. The validation report, `validation/cumbria/report/report.html`: its front sections ("Why this
   analysis", Summary, Conclusions, "What comes next") say what the field comparison means.
4. Task reports in `docs/reports/` when a piece of work touches what a task built.

## The job

- You coordinate uavrt_sim (`CLAUDE.md` defines the role): the contract, the design, the plan,
  the shared code, the task briefs (task ids `w…`), the rf_prop pin; you review every task and
  merge it into `main` yourself, and Michael pushes.
- **rf_prop has its own coordinator** (since 2026-12-18), which you cannot see. Ask it for changes
  through Michael with a self-contained written note, as contract section 12 says. Propagation
  physics goes there; tags, pulses, the SITL injector, the fast simulator and validation stay
  here. Field findings that point at the model (deep fades, pessimistic weak-signal predictions,
  the antenna's shallow null) are measured here and decided there: rf_prop's handoff lists them as
  its next work. When it releases a model change, rerun the validation, move the pin, and refit
  what depends on the model (w4-1's fading values).

## Michael

- PI of UAV-RT. A mechanical engineer with a PhD in dynamics and controls, not trained in RF:
  explain radio in controls terms (transfer functions, cascades in decibels, random fields as
  disturbance models). He reads most replies on his phone: lead with the answer, keep it short.
- Writing rules for everything a person reads: the hub's `docs/WRITING_RULES.md`
  (`~/Developer/uavrt/`).
- He runs tasks himself in Claude Code on his Mac (`/w3-1` and so on) and tells you when one is
  done; then review its report and pull request.
- Photos of the Cumbria tag sites (tag A under a root plate, tag B's whip southeast under a
  leaning slab) are in `validation/cumbria/site_photos/`, approved by him for the public
  repository on 2026-12-16 (checked: no GPS or camera data in them). His Google Earth view with the
  camera directions is left out until he says whether Google's imagery terms allow it; it is in
  `~/uavrt_sim_data/site_photos/cumbria-graythwaite/`.
- **Coordinator changes** (contract, plan, briefs, shared code) are committed straight to `main` in
  his Mac checkouts through the device shell: no branch, no pull request (decided 2026-12-15). Write
  the commit messages and do any merges yourself; he pushes. Push before he starts a task, because
  tasks branch from `origin/main`. No CI to be built or changed: it uses his GitHub minutes.

## Tools and limits learned the hard way

- **This cloud session:** can clone the public repositories and fetch tasks' pushed branches, to
  review and run tests in a venv here. It cannot push to his remotes. Make coordinator edits on the
  Mac through the device shell, or here and move them as a patch (`device_commit_files`, then
  `git am`), then check that `git rev-parse HEAD^{tree}` on the Mac equals the tree you tested.
- **Deletion permission** in `~/Developer` must be granted again each session and after long
  pauses; without it git cannot replace files or remove its locks, and a merge stops halfway. Ask
  before the first merge. Commit in the VM with `git -c user.name=Claude -c user.email=noreply@anthropic.com`.
  Worktrees made on the Mac need `GIT_DIR`/`GIT_WORK_TREE` in the VM.
- **Michael's Mac:** reached through the device tools, with `~/Developer` and `~/uavrt_sim_data`
  connected. The device shell is a Linux VM on the Mac, not macOS: no SSH, no Mac `gh` login,
  so pushes over his SSH remotes are his to run. It can fetch from GitHub over HTTPS
  (`git fetch https://github.com/<owner>/<repo>.git main`): do that and merge before asking him to
  push, in case something reached GitHub's `main` by pull request (PR #42 did, 2026-12-16).
- **Terrain data in the cloud session** must be staged from `~/uavrt_sim_data` (set
  `UAVRT_SIM_DATA` or `RF_PROP_DATA` to the staged folder). PROJ's grid server, cdn.proj.org, is
  blocked: fetch grids from `raw.githubusercontent.com/OSGeo/PROJ-data`.
- **The rerun check:** `python validation/cumbria/report/build_report.py --rerun` (about 10
  minutes) rebuilds every prediction. Compare the decompressed `.csv.gz` files and the `.npz` and
  `.json` files with the committed ones; then restore the report folder with `git checkout`
  unless the change is meant to move the numbers. Do not restore with a blanket checkout of the
  folder while `build_report.py` itself has uncommitted edits: that once undid them. The
  `.npz` terrain arrays and `meta.json` can differ in the last digits (one float32 step at a single
  grid post, at most 15 µm) when the rerun is on a different machine; the predictions are what
  must match (seen 2026-12-16 on his Mac, cause not traced).

## Open, across both repositories

| Item | Where | State |
|---|---|---|
| `--simulator external` for Don's controller | DonLakeFlyer/MavlinkTagController2 #210 (draft, from Michael's fork) | submitted; waiting on Don's review |
| SITL rig scripts (`start external`) | hub, dynamic-and-active-systems-lab/uavrt #1 | open, unmerged |
| SITL injector refuses to run unless PX4 is the simulator | uavrt_sim | follow-up from w3-1; goes in the next task that touches `sitl/` |
| The VM rig's venv needs reinstalling (uavrt_sim now installs rf_prop) | Michael's Parallels VM, `~/uavrt-rig/repos/uavrt_sim/.venv` | before the next SITL run; `~/uavrt-w31` and `~/uavrt-w16` can go after Don merges #210 |
| The decimator's 0.25 s clock lag, on real flights too | uavrt_sim contract, gap 8 | not checked on hardware |
| rf_prop pin | `pyproject.toml` | v0.4.0 since 2026-12-18 (rerun check passed: predictions identical) |
| rf_prop's model work | rf_prop task rp2-1 | rp2-1 done. rf_prop's coordinator (2026-12-19): build on v0.4.0, no new release; its model is validated to 500 m (rf_prop contract, gap 8), beyond that levels and detection ranges are pessimistic and gradients usable; it will say before changing the far model. uavrt_sim's contract section 13 now says so and adds a per-tag direction term; task w5-3 builds it, regenerates the replay and adds the two-ray bracket. The long-range numbers still also depend on the tags' power in mortality mode (Michael's bench test). |
| **Fast simulator, next** | uavrt_sim `fast/` | contract section 13 written 2026-12-18 (adopts w4-2's group detection model; new scenario keys `pulse.level_jitter_db`, `receiver.detector`, a tag's `detector_setting`, `takeoff`). w5-1 and w5-2 merged 2026-12-18; phase 3 done. Contract section 13 has the algorithm interface and the sweep file. Confirmation share: steady by level (`confirmation_steady.csv`), not w4-2's pooled 97.9%. `validation/fast_replay/results/` must be regenerated under the new rules on Michael's Mac (lidar), then committed. |
| Weak-signal predictions | uavrt_sim validation | a small validation task on why predictions fall faster than measurements at low levels (w4-2, item 6) could run beside the fast simulator; any model change is rf_prop's |
| For Michael, from w4-2 | bench | the tags' transmit power (the biggest guess in the Ponui scenario); a noise-only recording of the Mini, for its spurs |
| Fading and shadowing | rf_prop (model), uavrt_sim (fit) | done: w4-1 merged 2026-12-17, values in `validation/cumbria/fading_fit/fading.yaml` (K 0 dB, sigma 3.6 dB, 80 m; upper bounds). Deep fades still underpredicted; see uavrt_sim and rf_prop plans |
| Detection model, fast simulator | uavrt_sim | detection model done (w4-2 merged 2026-12-17, `validation/detection/`); its proposed interface for the fast simulator is in the w4-2 report, "For the coordinator" item 1, for the contract when the fast simulator is briefed |
| Ponui example scenario on lidar | uavrt_sim `scenarios/example-ponui.yaml` | forces GLO-30 today |
| Antenna swing from flight logs | uavrt_sim | offered to Michael, no answer yet |
| Field tests | Michael | `docs/field-test-plan.md` |

## Also kept here

- `docs/booklet/`: "Signals from the Ground", a 36-page reader on the propagation theory written
  for Michael on 11 December 2026, with its LaTeX source and figure script (see its README).
