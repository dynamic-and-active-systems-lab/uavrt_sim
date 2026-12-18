---
description: "Task w5-2: the fast simulator's kinematic drone, the interface a search algorithm calls, the batch runner for sweeps, and the two measured kinds of short miss"
---

You are task w5-2 (task id `w5-2-fast-drone-sweeps`) in `~/Developer/uavrt_sim`. Before anything
else, make your own worktree and branch, `w5-2-fast-drone-sweeps`, as `CLAUDE.md` describes under
"Your branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `DESIGN.md`, sections 1, 2 (above all decisions 8 and 9: one seed reproduces a trial; uncertain
   parameters are swept, not chosen), 5 (the fast simulator) and 12 (phase 3's "done when").
3. `docs/INTERFACES.md` section 13 (the fast simulator; note what changed on 2026-12-18), section 8
   (random streams), section 9 (gaps 3, 12 to 14).
4. `docs/reports/w5-1-fast-replay.md`, above all "For the coordinator" item 1 (how to drive
   `FastChain` step by step), and the code it built: `uavrt_sim/fast/` (`chain.py`, `detection.py`,
   `drone.py`, `run.py`, `logs.py`) with its tests.
5. `validation/fast_replay/` (the replay scenarios and pose tables you will reuse) and
   `validation/detection/uavrt_detection/grouping/confirmation_rule.csv`.
6. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report.

## What this task is

w5-1 built the fast simulator's core and replayed real flights through it. This task makes it what
DESIGN.md section 5 is for: a tool for developing search algorithms. A search algorithm commands a
simulated drone step by step and hears only what the drone would report; a batch runner sweeps
trials over seeds and over the ranges of the uncertain parameters, each trial reproducible from its
own folder. It also adds the two kinds of short miss w5-1 measured, which the contract now allows.

**You own** (besides your report, `docs/reports/w5-2-fast-drone-sweeps.md`): `uavrt_sim/fast/` (you
may change w5-1's files there; keep their tests passing or say why one changed), new tests
`tests/test_fast_*.py` (and w5-1's, where its behavior changed on purpose), and a new folder
`examples/fast/`. Everything else is read-only, including the contract, `models/`, `cli.py` and
`tests/test_contract.py`. `uavrt-sim fast` already runs `uavrt_sim/fast/__main__.py`'s `main(argv,
prog)`; add subcommands there.

**Pre-approved packages:** none beyond `pyproject.toml`'s.

## Do

1. **The two short misses** (section 13, as changed 2026-12-18). A found segment after a found one is
   confirmed with the measured share from `confirmation_rule.csv`, not always; each report is
   dropped with `receiver.report_loss_fraction`, from stream `report_link/<tag id>`, and stays in
   the truth log marked as lost (a new column; say its name in your report). Detection draws move to
   `detection/<tag id>` if they are not there already. Rerun w5-1's replay with Cumbria's measured
   loss (8 in 5,000, or the exact figure from `validation/fast_replay/results/radio_drops.txt`) and
   say whether the simulated runs of misses now show singles, doubles and triples at about the field's
   rate. Say how much the other replay results moved.
2. **The kinematic drone** (`fast/kinematic.py`). A point mass in the local east-north-up frame that
   follows commands: go to a waypoint (latitude, longitude, height above take-off or above sea
   level), hold, or fly a velocity, within limits on horizontal speed, horizontal acceleration, climb
   and descent rate, and a minimum height above the ground under it (from the site's elevation, as
   rf_prop reads it). Default limits from PX4's multicopter defaults (cite the parameter names and the
   PX4 version), overridable. Heading points along the horizontal velocity unless commanded; roll and
   pitch follow from the horizontal acceleration by the standard quadrotor relation (tilt angle =
   arctan(a / g); cite a textbook). The hanging antenna's own swing stays out (phase 5). It writes its
   poses as a pose table, at a stated rate, so a run folder replays it exactly through w5-1's replay
   drone.
3. **The interface a search algorithm calls** (`fast/sim.py`), narrow and like what it will have on
   the aircraft (DESIGN.md section 5): start a simulation from a scenario and a take-off; send a
   command; advance by a time step; get back the drone's state (time, position, heights above
   take-off and above the ground, velocity, attitude) and the reports that reached the ground station
   in that step (time, tag, frequency, SNR, noise, the drone's pose at the report), never the truth.
   An algorithm is a Python object with one method that takes what came back and returns the next
   command. At the end the run folder is written as w5-1 writes it, with the realized pose table, the
   algorithm's name and version and its settings in `run.json`, and a command log beside the pose
   table. Reruns from the folder replay the pose table and reproduce every file. Reports arrive after
   their segments are decided (w5-1's item 1), so an algorithm sees them with the delay the real
   detector has; say how long.
4. **Two example algorithms** in `examples/fast/`: a lawnmower survey over a box (the kind flown at
   Cumbria: lines, spacing, height) and a simple adaptive one (for example, fly toward the strongest
   reports so far, then circle). They are examples of the interface, not research results: keep them
   short and say so.
5. **The batch runner** (`uavrt-sim fast sweep SWEEP.yaml`). A sweep file names a base scenario, an
   algorithm (`module:Class` and its settings) or a pose table, the parameters to vary (dotted paths
   into the scenario, such as `fading.shadowing_sigma_db` or `tags[0].eirp_dbm`, each with a list of
   values or a range and count), and the seeds (a count or a list). It writes a sweep folder: one run
   folder per trial, an index CSV with each trial's parameters, seed and summary numbers (pulses
   sent and reported per tag, and anything the algorithm reports, such as its estimate), and a copy of
   the sweep file. It runs trials in parallel on a stated number of processes, skips trials already
   finished when rerun, and any trial reproduces exactly from its folder alone.
6. **Phase 3's test** (DESIGN.md section 12): a sweep of a few hundred trials, unattended, on the
   Graythwaite site with both Cumbria tags: the lawnmower example at two heights, the shadowing
   sigma over w4-1's 95% range (2.9 to 4.4 dB), K over -3 to +2 dB, and 20 or more seeds. Then pick a
   few trials at random and rerun each from its folder alone: every file must match. Report the run
   time per trial and for the sweep, and the spread of pulses reported across the sweep.

## Done when

An algorithm can fly the simulated drone step by step and hear only reports; the batch runner runs
the phase-3 sweep unattended and its trials rerun byte for byte from their folders; the replay with
the two short misses is redone; the offline tests pass; and the report gives the timings, the
algorithm interface as built (for the contract), and what was not checked.

## Report

Write `docs/reports/w5-2-fast-drone-sweeps.md` in the format in `docs/reports/README.md`, then
commit, push and open a draft pull request as `CLAUDE.md` describes under "Finishing". Under "For
the coordinator", propose the algorithm interface and the sweep file format for the contract, in
the words the contract uses.

## Out of scope

Real search or estimation algorithms (beyond the two short examples); the channel filter (gap 12);
pulse_detector's own log record (gap 13); the SITL injector; antenna swing; changes to the link,
fading or detection tables.
