# Plan

Owned by the coordinator. Which tasks exist, what each depends on, and where each stands.
The phases are defined in `DESIGN.md` section 12; this file breaks them into tasks that can run
at the same time.

**Starting a task:** open Claude Code in `~/Developer/uavrt_sim` and type the task's short command
(`/w1-1` to `/w1-6`), or say `Do the task in docs/tasks/<task id>.md`. The task makes its own worktree and branch, and finishes
by pushing the branch and opening a draft pull request with its report
(`docs/reports/<task id>.md`). The coordinator reviews the report and the pull request; Michael
merges.

**Status** runs: not started, running, pull request open, changes asked, merged.

**Later:** when Claude Code projects reach Michael's account, this plan moves into a project. Each
task becomes a thread, the briefs and `CLAUDE.md` stay as they are, and the project's own
coordinator takes over the job the chat session does now.

## Wave 1: the separate pieces (phase 1, plus two side streams)

Each task owns its own files and needs nothing from the others. Any number can run at once;
Michael's review time is the real limit, so three or four at a time is the suggestion.

| Task | Brief (command) | Builds | Owns | Status |
|---|---|---|---|---|
| w1-1 | `w1-1-geometry-and-terrain.md` (`/w1-1`) | Geometry; elevation sources, cache and terrain profiles | `models/geometry.py`, `models/terrain.py`, their tests | merged (#5) |
| w1-2 | `w1-2-two-ray.md` (`/w1-2`) | Two-ray model with ITU-R P.527 ground constants | `models/tworay.py`, its tests | merged (#3) |
| w1-3 | `w1-3-terrain-model.md` (`/w1-3`) | Wrapper for ITU-R P.1812 (and NTIA ITM if quick), checked against the ITU's test data | `models/terrain_model.py`, its tests | approved, pull request #4 |
| w1-4 | `w1-4-antenna.md` (`/w1-4`) | Antenna patterns, pattern files, mounting geometry | `models/antenna.py`, its tests | not started |
| w1-5 | `w1-5-cumbria-dataset.md` (`/w1-5`) | A clean dataset from the Cumbria flights over tags at known positions | `validation/cumbria/` | not started |
| w1-6 | `w1-6-external-source-pr.md` (`/w1-6`) | The pull request to Don Gagne's controller adding an external simulator source; answers the open plumbing questions | a branch in `~/Developer/uavrt/MavlinkTagController2` | not started |

Follow-ups from the wave 1 reports, each small:

| Task | Brief (command) | Builds | Needs |
|---|---|---|---|
| w1-1b | `w1-1b-tiled-sources-and-data-folder.md` (`/w1-1b`) | Lidar sources made of many tiles; the shared data folder; Ponui and Cumbria lidar in place | the Cumbria tiles in `~/uavrt_sim_data/cumbria-ambleside/ea_lidar_dtm_1m/` (else it skips that measurement) |
| w1-3b | `w1-3b-site-refractivity.md` (`/w1-3b`) | Each site's refractivity passed to the P.1812 wrapper | pull request #4 merged |

## Wave 2: signal volumes, viewing and the Cumbria check (phases 1 and 2)

| Task | Brief (command) | Builds | Needs |
|---|---|---|---|
| coordinator | `models/link.py`, `io/signal_files.py`, `cli.py` | received power for one tag and drone position; the volume and section file layout; the `uavrt-sim` command | done |
| w2-1 | `w2-1-signal-volumes.md` (`/w2-1`) | volumes, cross-sections, offline prefetch, GeoTIFF and KMZ export, scenarios for Cumbria and Ponui | w1-4 merged (antenna patterns), w1-1b merged (tiled lidar) |
| w2-3 | `w2-3-viewer.md` (`/w2-3`) | the offline browser viewer and paper figures | running |
| w2-2 | `w2-2-cumbria-comparison.md` (`/w2-2`) | Cumbria comparison: predicted against measured signal at every pulse, per tag and altitude, with model variants | nothing more: w1-5's dataset, the Graythwaite site and its lidar are in place |
| w2-4 | `w2-4-cumbria-range-flights.md` (`/w2-4`) | the 2025-11-21 range test and long-range flight added to the Cumbria dataset, with 1 Hz drone tracks and the lidar tiles they need | nothing: the dataset and its build are merged |
| w2-5 | `w2-5-found-tag-datasets.md` (`/w2-5`) | validation datasets from three tags found on the ground after drone searches: Ponui kiwi under a bush (2025-03-20) and in a burrow (2025-03-23), and a dropped collar on a steep Cumbria slope (2025-11-20) | nothing: the Cumbria dataset is the pattern |
| w2-6 | `w2-6-cover-fit.md` (`/w2-6`) | fit the ITU-R P.833 cover loss at each Cumbria tag on the surveys and test it on the range line | #28 (cover model and path clutter off) merged |

## Wave 3: the SITL injector's plumbing (phase 4, early)

| Task | Brief (command) | What | Waits on |
|---|---|---|---|
| w3-1 | `w3-1-sitl-injector.md` (`/w3-1`) | the SITL injector: pose from a second PX4 MAVLink stream, tuning from the operator's start of detection, IQ from the link model on Don's port 5555 under `--simulator external`, truth log, end-to-end run in the VM; then the pull request to Don with the results | done: #37 merged 2026-12-12; hub #1 (rig scripts) open; pull request to Don, DonLakeFlyer/MavlinkTagController2 #210, opened 2026-12-12 |

## Later waves

Fading and the fast simulator (phase 3) and realism (phase 5), broken into tasks when wave 2 is
done. The SITL injector's plumbing moved ahead of phase 3 as wave 3. Two pieces are separate enough to start any time someone
is free: the NEC model of the hanging antenna, and the cable-swing model.

## Decisions log

- 2026-12-05: Model first, maps first (Michael). Plumbing and SITL after the physics.
- 2026-12-05: Parallel tasks against a written interface contract, with the chat session as
  coordinator (Michael).
- 2026-12-06: One branch, worktree and pull request per task; one report file per task instead of
  a shared comms file; tests run on GitHub for every pull request. Move to a Claude Code project
  when it is available on Michael's account; he is on the waitlist (Michael).
- 2026-12-06: Elevation data is chosen per run. Each site lists its sources (GLO-30, which
  TagTracker uses, plus national bare-earth lidar where it exists); each scenario or calling program
  picks the priority order (Michael).
- 2026-12-06: Wave 1 decisions (Michael): tags below 1 m use P.1812 at 1 m corrected by the two-ray
  height gain; tag polarization from the scenario (Cumbria tags lay on the ground: horizontal);
  per-site refractivity; ground constants from the ITU-R P.527-6 equations as task w1-2 mapped
  them. Large site data moves to a shared folder outside the repository (`~/uavrt_sim_data`).
- 2026-12-06: Correction: a tag near the ground gives no signal peaks and nulls with drone height
  (task w1-2). Vertical moves still help, through the reflection angle and the antenna pattern.
- 2026-12-06: Viewing (Michael): an offline, single-file browser viewer (heat maps by height with a
  choice of height reference, vertical slices, rotatable 3D isosurfaces, threshold, cross-sections
  with terrain, measured flights on top, differences); paper figures from the same files; ParaView
  later if needed (the files are NetCDF, which it opens). Everything must run offline once a site
  is prefetched.
- 2026-12-06: The validation flights were at Graythwaite, 12 km south of the Ambleside site first
  set up (task w1-5). New site `cumbria-graythwaite` with its own lidar tiles; Ambleside kept for
  the other Cumbria flights. Drone heights in comparisons are anchored to the elevation model at
  the take-off point, not to GPS height (contract section 9, gap 3).
- 2026-12-07: The 2025-11-21 range test (09:35) and long-range flight (15:32), left out of the first
  dataset, are to be used too (Michael): they are the only measurements beyond 650 m. Task w2-4
  adds them; the coordinator then extends the site's lidar and reruns the validation report.
- 2026-12-07: Clutter (Michael, after the validation report): the drone mostly sees the tag over
  open paths; the canopy at the tag acts as a local loss, not as clutter along the path. So: no
  P.1812 clutter along the path by default, and a separate loss at the tag, possibly depending on
  the angle, as a scenario setting, fitted on the Cumbria surveys and checked on the range line.
  Three found-tag datasets (task w2-5) follow as further validation, including a steep slope.
- 2026-12-07: Validation conclusions (validation report, "Conclusions" and "What comes next"):
  the model is good enough to build the simulator on within 1 km and 30 to 120 m drone heights
  (scatter 3.5 to 6 dB MAD at two sites, five tags); what remains is random (pulse-to-pulse
  fading with a deep low tail, slower shadowing over tens of meters, about 10 dB of
  direction-dependent effect from a tag's surroundings) or untested (beyond 1 km; terrain-blocked
  paths; mortality-mode power). Next: fit the fading and shadowing model and a detection model
  from these residuals, then the fast simulator; field tests in docs/field-test-plan.md.
- 2026-12-08: The SITL injector's plumbing is built now with the current link model, before
  fading (Michael). Don's code needs only task w1-6's `--simulator external`; its pull request goes
  to Don after the injector has run end to end through it, with one diagram of his chain and ours
  in place of his simulator. The scenario is the tag's truth; the injector takes the receiver's
  tuning and the uploaded tags (logged as the operator's belief) from TagTracker's start of
  detection on a second PX4 MAVLink stream, which also gives the pose with roll and pitch,
  falling back to the scenario's tuning. One tag; multi-tag through SITL later.
- 2026-12-12: Task w3-1 done. The injector listens on its own PX4 stream as the controller's
  component (191), sending only ping replies, because PX4 forwards the operator's commands only
  to links where it has seen that component; accepted for simulation only, with a check that
  refuses a real vehicle as a follow-up. The decimator's 0.25 s clock lag, which reaches real
  flights, is recorded in the contract (section 9, gap 8). The `--simulator external` pull
  request went to Don as #210.
- 2026-12-15: The propagation model moved to its own repository, rf_prop
  (Michael: other work needs it); first private, made public the same day. Moved with their
  history: the models (less tag_signal), maps,
  the signal file format, the viewer and their tests. Generic Python names in rf_prop
  (TransmitterSpec, received_power(transmitter, platform, attitude), five LinkResult fields
  renamed); the signal file format kept as schema 1. uavrt_sim keeps a tag layer (TagSpec and
  friends subclass rf_prop's) and its file column names, and depends on rf_prop pinned; both
  repositories are public, so anyone can install uavrt_sim. Follow-ups: a new
  signal file schema with transmitter names, and the viewer's measured-pulse layer moved behind a
  generic point-layer hook.
