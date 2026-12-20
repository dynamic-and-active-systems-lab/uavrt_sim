# Plan

Owned by the coordinator. Which tasks exist, what each depends on, and where each stands.
The phases are defined in `DESIGN.md` section 12; this file breaks them into tasks that can run
at the same time.

**Starting a task:** open Claude Code in `~/Developer/uavrt_sim` and type the task's short command
(`/w1-1`, `/w3-1` and so on), or say `Do the task in docs/tasks/<task id>.md`. The task makes its own worktree and branch, and finishes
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
| w1-1 | `w1-1-geometry-and-terrain.md` (`/w1-1`) | Geometry; elevation sources, cache and terrain profiles | `models/geometry.py`, `models/terrain.py`, their tests | merged (#5); moved to rf_prop |
| w1-2 | `w1-2-two-ray.md` (`/w1-2`) | Two-ray model with ITU-R P.527 ground constants | `models/tworay.py`, its tests | merged (#3); moved to rf_prop |
| w1-3 | `w1-3-terrain-model.md` (`/w1-3`) | Wrapper for ITU-R P.1812 (and NTIA ITM if quick), checked against the ITU's test data | `models/terrain_model.py`, its tests | merged (#4); moved to rf_prop |
| w1-4 | `w1-4-antenna.md` (`/w1-4`) | Antenna patterns, pattern files, mounting geometry | `models/antenna.py`, its tests | merged (#9); moved to rf_prop |
| w1-5 | `w1-5-cumbria-dataset.md` (`/w1-5`) | A clean dataset from the Cumbria flights over tags at known positions | `validation/cumbria/` | merged (#13) |
| w1-6 | `w1-6-external-source-pr.md` (`/w1-6`) | The pull request to Don Gagne's controller adding an external simulator source; answers the open plumbing questions | a branch in `~/Developer/uavrt/MavlinkTagController2` | merged (#11); its branch is Don's pull request #210 |

Follow-ups from the wave 1 reports, each small:

| Task | Brief (command) | Builds | Needs |
|---|---|---|---|
| w1-1b | `w1-1b-tiled-sources-and-data-folder.md` (`/w1-1b`) | Lidar sources made of many tiles; the shared data folder; Ponui and Cumbria lidar in place | merged (#10) |
| w1-3b | `w1-3b-site-refractivity.md` (`/w1-3b`) | Each site's refractivity passed to the P.1812 wrapper | merged (#8) |

## Wave 2: signal volumes, viewing and the Cumbria check (phases 1 and 2)

| Task | Brief (command) | Builds | Status |
|---|---|---|---|
| coordinator | `models/link.py`, `io/signal_files.py`, `cli.py` | received power for one tag and drone position; the volume and section file layout; the `uavrt-sim` command | done |
| w2-1 | `w2-1-signal-volumes.md` (`/w2-1`) | volumes, cross-sections, offline prefetch, GeoTIFF and KMZ export, scenarios for Cumbria and Ponui | merged (#16) |
| w2-3 | `w2-3-viewer.md` (`/w2-3`) | the offline browser viewer and paper figures | merged (#17) |
| w2-2 | `w2-2-cumbria-comparison.md` (`/w2-2`) | Cumbria comparison: predicted against measured signal at every pulse, per tag and altitude, with model variants | merged (#18) |
| w2-4 | `w2-4-cumbria-range-flights.md` (`/w2-4`) | the 2025-11-21 range test and long-range flight added to the Cumbria dataset, with 1 Hz drone tracks and the lidar tiles they need | merged (#22) |
| w2-5 | `w2-5-found-tag-datasets.md` (`/w2-5`) | validation datasets from three tags found on the ground after drone searches: Ponui kiwi under a bush (2025-03-20) and in a burrow (2025-03-23), and a dropped collar on a steep Cumbria slope (2025-11-20) | merged (#26) |
| w2-6 | `w2-6-cover-fit.md` (`/w2-6`) | fit the ITU-R P.833 cover loss at each Cumbria tag on the surveys and test it on the range line | merged (#31) |

## Wave 3: the SITL injector's plumbing (phase 4, early)

| Task | Brief (command) | What | Waits on |
|---|---|---|---|
| w3-1 | `w3-1-sitl-injector.md` (`/w3-1`) | the SITL injector: pose from a second PX4 MAVLink stream, tuning from the operator's start of detection, IQ from the link model on Don's port 5555 under `--simulator external`, truth log, end-to-end run in the VM; then the pull request to Don with the results | done: #37 merged 2026-12-12; hub #1 (rig scripts) open; pull request to Don, DonLakeFlyer/MavlinkTagController2 #210, opened 2026-12-12 |

## Next (as of 2026-12-16)

Physics goes to rf_prop (its own plan: rf_prop's `docs/PLAN.md`); UAV-RT's own parts stay here.
`docs/HANDOFF.md` lists everything open across both repositories.

| Work | Repository | Notes |
|---|---|---|
| Fading and shadowing: fit Rician fading and a spatially correlated shadowing field to the validation residuals | model in rf_prop, fit and data here | **Done 2026-12-17** (w4-1, merged): K 0 dB, shadowing sigma 3.6 dB, correlation distance 80 m, upper bounds, in `validation/cumbria/fading_fit/fading.yaml`; 95% ranges K -3 to +2 dB, sigma 2.9 to 4.4 dB, distance 28 to 160 m. They assume 1.7 dB of independent pulse-to-pulse scatter, measured where the drone hovered, which rf_prop does not model: it goes in this repository's tag signal or detection model. Open: the model's deep-fade share is about half the measured one on the range line and at CH19, and no setting matches the low tail and the 5 to 20 m correlation together (w4-1 report, item 7); candidate terms are in rf_prop's plan. |
| Detection model: probability of hearing a pulse against predicted SNR | here | **Done 2026-12-17** (w4-2, merged): curves in `validation/detection/`. uavrt_detection reports 50% of pulses at 26.0 dB-Hz pulse power over noise density and 98% at 28.4, matching the bench test within about 1 dB; Don's pulse_detector.py reports 50% of its 20-pulse folds at 19.2 dB-Hz. Detection depends on neighboring pulses (groups of three, folds of 20), so the fast simulator uses the group model in the w4-2 report, not a per-pulse curve. Of w4-1's 1.7 dB pulse-to-pulse scatter, the detector gives 1.0 dB and the tag or antenna 1.4 dB (goes in the tag signal model). Open: the tags' real pulse width (30 ms assumed; a 15 ms pulse needs 4.4 dB more), measurable from the Cumbria IQ recordings. |
| Prediction against measurement at low levels | here (validation), rf_prop if a model changes | from w4-2 item 6: among heard pulses, the measured level rises only 0.52 to 0.95 dB per dB of predicted level, and far fewer weak pulses were missed than the model plus fading expects (113 against 323). The median model's error is partly independent of the truth, which flattens that slope and makes weak-signal predictions pessimistic. Look at it before relying on predictions near the detection limit. |
| Fast simulator | here, on rf_prop | **Done 2026-12-18** (w5-1 and w5-2, merged): `uavrt-sim fast` (replay a pose table), `fast fly` (a search algorithm flies a kinematic drone and hears only what reaches the ground station), `fast sweep` and `fast verify`. Phase 3's test passed: 360 trials of a lawnmower survey at Graythwaite in 60 s on 12 processes, every one rerun byte for byte from its folder. Short misses: radio-link loss (1 in about 600) and unconfirmed segments at the measured steady share by level (decided by the coordinator, w5-2 item 1). Replaying Cumbria: surveys match, beyond about 500 m too few heard (rf_prop's model, rp2-1). To do: regenerate `validation/fast_replay/` results under the new rules (needs the lidar; Michael's Mac). Later: channel filter (gap 12), report delay of the real detector. |
| Validity, the tag's direction term, and the replay regenerated | here | From rf_prop's coordinator, 2026-12-19: rf_prop's model is validated to 500 m (its contract, gap 8); beyond, levels and detection ranges are pessimistic, gradients usable. Contract section 13 now says so, adds the bracketing run with two-ray alone, and a random per-tag direction term (`direction` on a tag; about 10 dB for Cumbria tag B above 60 degrees, rp2-1). Task w5-3 (`/w5-3`) builds the term, regenerates `validation/fast_replay/` under the current rules, and adds the two-ray bracket to the replay. |
| SITL injector guard: refuse to run unless PX4 is the simulator | here | follow-up from w3-1 (contract section 7) |
| Viewer: measured minus predicted, default heights to 250 m, Ponui example on lidar | rf_prop (viewer) and here (pulses, scenario) | from the review of 2026-12-08 |
| The hanging antenna: NEC model of whip, coax and chokes; cable swing | rf_prop (pattern), here (swing from flight logs) | the null overhead is shallower than modeled |
| A front end for setting up runs | here (scenarios) and rf_prop (viewer) | Michael, 2026-12-17: eventually a page to set up scenarios and sites (tags, receiver, fading, imagery) and start runs, instead of editing YAML by hand. Not yet. |
| Field tests | Michael | `docs/field-test-plan.md`; the bench test of mortality-mode power settles the 2 km result |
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
