---
description: "Task w1-6: pull request to Don Gagne's MavlinkTagController2 adding an external IQ source for simulator mode; answer the plumbing questions"
---

You are task w1-6 (task id `w1-6-external-source-pr`). You work in
`~/Developer/uavrt/MavlinkTagController2`, not in `uavrt_sim`, except for your report. For the
report only, make a `uavrt_sim` worktree and branch named `w1-6-external-source-pr`, as
`~/Developer/uavrt_sim/CLAUDE.md` describes under "Your branch and folder". Read these first, in order:

1. `~/Developer/uavrt/CLAUDE.md`: the hub's rules. Don Gagne owns this repository; he is an
   unpaid volunteer and his repositories take pull requests, never direct pushes.
2. `~/Developer/uavrt/docs/SOFTWARE_CONTEXT.md` sections 5 to 7: the HF+ signal chain, the
   simulator path, the ZeroMQ packet format and the port map.
3. `~/Developer/uavrt_sim/DESIGN.md` sections 4 and 6.
4. `~/Developer/uavrt/docs/WRITING_RULES.md`.

## What this task is

`uavrt_sim` will eventually feed simulated receiver samples into the real flight software in
place of Don's simulator. Today the controller's `--simulator` option starts Don's
`simulator/iq_simulator.py` itself, and that script takes the ZeroMQ port. This task adds one
small option that runs the simulator receive path without starting Don's simulator, so an
external program can publish on the port, and prepares the pull request for Michael to open.

Don's review is the slowest step in the whole plan, which is why this runs now, long before
anything uses it.

## Build

1. A branch, `external-iq-source`, from the current `main`.
2. Read how simulator mode starts its processes (start with `CommandHandler`'s start-detection
   handling) before changing anything.
3. Add one option (suggested: `--simulator external`; follow the style of the existing argument
   handling). In that mode, start everything simulator mode starts except `iq_simulator.py`.
   Change nothing else.
4. If nothing publishes on the port, log clearly that the controller is waiting for an external
   IQ source and where.
5. Keep the change small enough to review in a few minutes: one option, one branch in the launch
   code, and a line in Don's documentation for the option.

## Check it

Use the simulated aircraft in the Parallels VM (`~/Developer/uavrt/tools/sim_rig.sh`; read it
first). With the new option and no publisher: the decimator and detectors start, Don's simulator
does not, and the waiting message appears. With Don's simulator started by hand on the port:
detection works as it does in ordinary simulator mode. Run Don's existing tests.

## Answer these, from the code, in your report

They decide how `uavrt_sim` connects later, so give file and line for each answer.

1. Which side of the ZeroMQ connection binds port 5555: Don's simulator, or the decimator?
2. What arguments the decimator gets in simulator mode, including sample rate and frequency
   shift.
3. Where the decimator gets the timestamp it attaches to each frame it sends the detector:
   from the ZeroMQ packet header, or from its own clock.
4. How the detector decides data is stale, and whether a source paced by wall-clock time would
   ever trip it.
5. How many tags the HF+ simulator path serves at once, and on which ports.
6. Which tag parameters the controller passes to Don's simulator.

## Done when

The branch builds, the checks above pass, and the pull request text is written. Do not push and
do not open the pull request; Michael does that.

## Report

Write `docs/reports/w1-6-external-source-pr.md` in your `uavrt_sim` worktree, in the format in
`docs/reports/README.md`, with the `MavlinkTagController2` branch name, its commit, the pull
request text for Don, and the six answers. Then commit, push and open a draft pull request for the
report in `uavrt_sim` as its `CLAUDE.md` describes under "Finishing".

## Out of scope

Any other change to Don's code, however tempting. Anything in TagTracker.
