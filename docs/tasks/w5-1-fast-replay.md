---
description: "Task w5-1: the fast simulator's core (detection model, pulse chain, truth and pulse logs) and a replay of the Cumbria flights compared with what was really heard"
---

You are task w5-1 (task id `w5-1-fast-replay`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w5-1-fast-replay`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `DESIGN.md`, sections 1 (why this exists), 5 (the fast simulator) and 11 (receiver and truth log).
3. `docs/INTERFACES.md`, above all section 13 (the fast simulator: what to build, the chain per
   pulse, the detection model, the drone source, the outputs), then section 7 ("Truth log", "Pulse
   logs"), section 8 (random streams, including the per-tag rule) and section 9, gaps 3, 8 and 10.
4. `uavrt_sim/models/scenario.py` and `uavrt_sim/models/tag_signal.py`: the scenario keys you use
   (`pulse.level_jitter_db`, `receiver.detector`, a tag's `detector_setting`, `takeoff`) and the pulse
   trains.
5. rf_prop's contract (its `docs/INTERFACES.md` in the installed package's repository,
   github.com/dynamic-and-active-systems-lab/rf_prop at the pinned tag), sections 6, 13 and 14:
   `Link.faded_power`, `FadingField`, and the batched call.
6. The measured inputs: `docs/reports/w4-1-fading-fit.md` and `validation/cumbria/fading_fit/`;
   `docs/reports/w4-2-detection-curves.md` and `validation/detection/` (the README there and in
   `uavrt_detection/` and `pulse_detector/` are the detection model's specification).
7. The field data: `validation/cumbria/README.md` (`pulses.csv`, `tracks.csv`, `flights.yaml`,
   `tags.yaml`), `validation/cumbria/comparison/compare.py`, and how the TagTracker pulse logs were
   parsed in `validation/cumbria/scripts/`.
8. The hub's `docs/SOFTWARE_CONTEXT.md` section 9 (`~/Developer/uavrt`): TagTracker's pulse log.
9. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report.

## What this task is

The fast simulator turns a scenario and a drone's path into the pulses the drone would have heard,
without the flight controller, the radio or the detector. Section 13 of the contract decides its
design; you build its core and then test the whole chain end to end for the first time, by
replaying the five Cumbria flights with the tags where they really were and comparing the simulated
pulse logs with the real ones. A second task (w5-2) adds the kinematic drone, the interface a search
algorithm calls, and the batch runner, on top of what you build; keep that in mind, but do not build
it.

The replay is a test of the simulator, not a new fit. Everything it uses was measured or fitted
before (the link model, w4-1's fading, w4-2's detection model); the only values you choose are each
tag's transmit power and the noise floor, as item 5 says. Where the replay and the flights disagree,
measure and explain the disagreement; do not tune it away. Known in advance: the field heard far more
weak pulses than the model plus detection expects (w4-2 report, item 6, about 8 dB in predicted
SNR), and the model gives too few deep fades on the range line (w4-1). Both belong to rf_prop's
coordinator, who is working on the model; your job is to show how they appear in simulated pulse logs.

**You own** (besides your report, `docs/reports/w5-1-fast-replay.md`): a new package
`uavrt_sim/fast/` (with `python -m uavrt_sim.fast` as its command; the coordinator wires it into
`uavrt-sim` afterwards, so do not edit `uavrt_sim/cli.py`), new tests `tests/test_fast_*.py`, and a
new folder `validation/fast_replay/`. Everything else is read-only, including the contract,
`models/` and `tests/test_contract.py`.

**Pre-approved packages:** none beyond `pyproject.toml`'s.

## Do

1. **The detection model** (`fast/detection.py`), as section 13 and the w4-2 READMEs specify, for both
   detectors, reading w4-2's tables at run time. Test it against w4-2's own checks: on steady levels
   it must give each setting's measured curve within the curve's 95% interval (as w4-2's
   `grouping/model_on_constant_levels.csv` reports for its model), and on the mixed-level runs the
   measured shares w4-2 lists; false reports at the measured rate. Say where your model and w4-2's
   group model differ, if anywhere.
2. **The pulse chain** (`fast/`), per section 13: pulse trains per tag, the pose at each pulse, the
   link with fading, the level jitter, P/N0, detection. Per-tag streams for per-pulse draws. You may
   compute the median link once and the fading per seed, as long as the result equals
   `Link.faded_power`'s for every pulse (test it); use the batched call or worker processes if it
   helps, and say how long a run takes.
3. **Replay drone and logs.** The pose table of section 13, read and interpolated; the run folder
   with the scenario and site copies, `run.json`, the truth log and the TagTracker pulse log. Test:
   a run regenerates byte for byte from its folder; the pulse log reads back with the hub's rules
   (positional parsing, as `validation/cumbria/scripts/` parses the real logs) with the same times,
   positions, heights (gap 3) and SNRs as the truth log; every column has a value the hub's readers
   accept.
4. **Pose tables for the Cumbria flights,** from `tracks.csv`, heights per gap 3, one per flight.
   The range line has no PX4 log and its positions come only from heard pulses: interpolate across
   gaps no longer than a stated limit, leave longer gaps out, and say how much of the flight that
   loses. The long-range flight's tags pulsed every 1.007 s (the README says why).
5. **Replay scenarios** in `validation/fast_replay/scenarios/`: the Cumbria site, the two tags at
   their `tags.yaml` positions with their true carriers, 30 ms pulses, the interval per flight, w4-1's
   `fading` block, `level_jitter_db: 1.4`, the detector `uavrt_detection` with each tag's Cumbria
   setting. Transmit power: one per tag, set so the median model matches the three surveys (the
   per-tag offset `compare.fit_offset_db` gives, as w4-1 used); the range line and the long-range
   flight are then out of sample. Noise floor: each flight's median noise density from its own
   pulses, converted as the validation report does; say how.
6. **Compare,** for each of the five flights, real against simulated over at least 50 seeds (the
   simulated values as a median and a 5 to 95% band):
   - pulses heard per tag, in total and by horizontal distance and by height;
   - the reported SNR's distribution;
   - where pulses were heard and missed along the track (a map per flight);
   - the lengths of runs of consecutive reported pulses (this tests the grouping);
   - false reports.
   Then once more with the noise floor lowered by the 8.2 dB offset w4-2's field check fitted (not as a
   fix: to show how much of the gap that offset accounts for in pulse logs). Figures and a short
   README in `validation/fast_replay/`, with a script that re-makes the tables and figures and has a
   `--check` mode, as `validation/cumbria/fading_fit/` does.

## Done when

`python -m uavrt_sim.fast` runs a scenario with a pose table into a run folder that regenerates
byte for byte; the detection model passes item 1's checks; the five flights are replayed and
compared; the offline tests pass; and the report answers: how close the simulated pulse logs come to
the real ones, flight by flight, where they differ and by how much, and what of that is the model
(rf_prop's) against the simulator itself.

## Report

Write `docs/reports/w5-1-fast-replay.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Under "For the coordinator",
say what w5-2 needs from your code (how a step-by-step drone would call the chain), and what the
contract got wrong or left open.

## Out of scope

The kinematic drone, the algorithm interface and the batch runner (w5-2); the SITL injector; changes
to the link model, fading or the detection tables; new field data.
