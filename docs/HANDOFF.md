# Coordinator handoff

For the Claude chat session that coordinates uavrt_sim and rf_prop. Written on 2026-12-16 by the
coordinator session that ran from November to December 2026, when Michael moved coordination to a
new chat. Read this first, then the files it points to. Update it, or retire it into
`docs/PLAN.md`, as items close.

## Read, in order

1. uavrt_sim: `CLAUDE.md`, `DESIGN.md`, `docs/PLAN.md` (statuses, next work, decisions log),
   `docs/INTERFACES.md`.
2. rf_prop: `CLAUDE.md`, `README.md`, `docs/INTERFACES.md`, `docs/PLAN.md`.
3. The validation report, `validation/cumbria/report/report.html`: its front sections ("Why this
   analysis", Summary, Conclusions, "What comes next") say what the field comparison means.
4. Task reports in `docs/reports/` when a piece of work touches what a task built.

## The job

- You are the coordinator for both repositories (`CLAUDE.md` in each defines the role). You own
  the contracts, the design, the plans, the shared code, the task briefs and the CI workflows;
  you write briefs, review every task's report and pull request, and make the small coordinator
  changes yourself on `coord-*` branches. Michael merges everything.
- One coordinator for both for now, because the next work (fading and shadowing) spans them. When
  Michael's other project starts using rf_prop, rf_prop gets its own coordinator and uavrt_sim
  asks it for changes as contract section 12 says.
- Where work goes: propagation physics to rf_prop (task ids `rp…`); tags, pulses, the SITL
  injector, the fast simulator and validation to uavrt_sim (task ids `w…`).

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

- **This cloud session:** clone and push branches to both repositories; open pull requests with
  `gh api repos/<owner>/<repo>/pulls -f title=... -f head=... -f base=main -F body=@file`. It
  cannot create repositories, push tags, push to `main` or force-push. For tags, give Michael the
  command.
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
| rf_prop v0.2.0 | rf_prop | released 2026-12-16 (fading, batch); uavrt_sim pinned to it after a rerun check (predictions identical) |
| Faster batch for the localization project | rf_prop | `workers` added by the coordinator, release v0.3.0 (2026-12-16); an approximate far model only if the localization project still needs more speed (rf_prop `docs/PLAN.md`) |
| Fading and shadowing | rf_prop (model), uavrt_sim (fit) | done: w4-1 merged 2026-12-17, values in `validation/cumbria/fading_fit/fading.yaml` (K 0 dB, sigma 3.6 dB, 80 m; upper bounds). Deep fades still underpredicted; see uavrt_sim and rf_prop plans |
| Detection model, fast simulator | uavrt_sim | detection model done (w4-2 merged 2026-12-17, `validation/detection/`); its proposed interface for the fast simulator is in the w4-2 report, "For the coordinator" item 1, for the contract when the fast simulator is briefed |
| Signal file schema 2, viewer point layer, default heights to 250 m, link speedups, NEC antenna | rf_prop | its `docs/PLAN.md` |
| Ponui example scenario on lidar | uavrt_sim `scenarios/example-ponui.yaml` | forces GLO-30 today |
| Antenna swing from flight logs | uavrt_sim | offered to Michael, no answer yet |
| Field tests | Michael | `docs/field-test-plan.md` |

## Also kept here

- `docs/booklet/`: "Signals from the Ground", a 36-page reader on the propagation theory written
  for Michael on 11 December 2026, with its LaTeX source and figure script (see its README).
