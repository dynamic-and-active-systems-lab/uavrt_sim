---
description: "Task w3-1: the SITL injector, which feeds simulated receiver samples from the link model into Don's chain under --simulator external, tested end to end in the VM"
---

You are task w3-1 (task id `w3-1-sitl-injector`) in `~/Developer/uavrt_sim`. Before anything else,
make your own worktree and branch, `w3-1-sitl-injector`, as `CLAUDE.md` describes under "Your
branch and folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md`, above all section 7: "Scenario and site files" (pulse, timing and tuning
   keys), "HF+ IQ stream", "Truth log" and "Detection events"; and section 8 (random streams).
3. `DESIGN.md` sections 2 (decision 5), 4 (including the note of 2026-12-08) and 11.
4. `docs/reports/w1-6-external-source-pr.md`: the `--simulator external` change to Don's
   controller, how it was tested, and the six answers about his chain, with file and line. It is
   your map of Don's code.
5. `uavrt_sim/models/link.py` and `uavrt_sim/models/scenario.py`: the model you call and the
   scenario you read.
6. In the hub, `~/Developer/uavrt`: `CLAUDE.md` (its rules, since you change one hub file),
   `docs/SOFTWARE_CONTEXT.md` sections 5 to 7 (the HF+ chain, ZeroMQ packet, ports), and
   `tools/sim/sim_rig.sh`.
7. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report.

## What this task is

`uavrt_sim` computes what the drone's antenna receives from a tag over real terrain. This task
connects it to the real flight software: a program that takes the drone's pose from PX4 running
in software (SITL, software in the loop), works out each pulse's received power with the link
model, makes the receiver's samples (IQ) and publishes them where Don's `iq_simulator.py` would,
so Don's decimator, detector and controller, and TagTracker, run unchanged on top.

This is the plumbing, built now with the current link model: no fading or shadowing yet (phase 3
adds them), one tag, simple tag timing. The point is a chain that runs end to end and a truth log
that says exactly what was sent, so later physics drops in without replumbing.

Decided with Michael on 2026-12-08 (DESIGN.md section 4):

- **Don's code is not changed.** You run his controller from the branch `external-iq-source`
  (task w1-6; already built in the Parallels VM in `~/uavrt-w16`). After your end-to-end run, that
  branch's pull request goes to Don with your results; Michael opens it.
- **The scenario is the truth about the tag. The tags uploaded in TagTracker are the operator's
  belief**, logged but never used to make the signal.
- **Tuning** comes from the operator's start of detection, read off the injector's own PX4
  MAVLink stream, with the scenario's `receiver.tuned_frequency_hz` (or the tag's stamped
  frequency) as the fallback. Whether PX4 forwards those messages to that stream is not known:
  finding out is your first test.
- **Pose** comes from a second PX4 MAVLink stream (position and attitude at about 50 Hz), not
  from the controller's pose feed on port 6001 (5 Hz, no roll or pitch).
- **Pace by the wall clock**, sequence numbers rising by one per packet.

**You own** (besides your report, `docs/reports/w3-1-sitl-injector.md`):

- `uavrt_sim/sitl/` (new): the injector, run as `python -m uavrt_sim.sitl`.
- `uavrt_sim/models/tag_signal.py` (new): pulse times, the pulse envelope, the tag's IQ at a
  frequency offset, and receiver noise as IQ. The fast simulator will reuse it, so keep it free
  of sockets and files. Propose its signatures in your report; the coordinator adds them to the
  contract.
- Their tests, `tests/test_tag_signal.py` and `tests/test_sitl_*.py`, and fixtures in
  `tests/data/sitl/` with a `SOURCE.md`.
- `scenarios/sitl-graythwaite.yaml` (new), for the end-to-end run.
- In the hub, `~/Developer/uavrt`, only `tools/sim/sim_rig.sh` and its VM half
  `tools/sim/sim_rig_vm.sh` (the second added with Michael's approval on 2026-12-08, since the
  start and stop logic lives there), on a branch named `w3-1-sitl-injector` there, as the hub's
  `CLAUDE.md` says.

Read everything else; change nothing outside these. Nothing in `MavlinkTagController2`, PX4 or
TagTracker.

**Pre-approved packages:** `pyzmq` and `pymavlink`, added to `dependencies` in `pyproject.toml`
(CLAUDE.md, rule 6). Install them in the VM as well.

## Do

1. **Read Don's code first, and cite file and line** for: the IQ packet header
   (`shared/tagtracker_wireformat/zmq_iq_packet.h`); how TagTracker's tag upload and start and
   stop of detection reach the controller (message type, fields, and where the radio's tuned
   frequency is carried); and whether the detector's thresholds depend on the absolute level of
   the IQ samples or only on the signal-to-noise ratio (SNR).

2. **First test, go or no-go: does the injector's PX4 stream see the start of detection?** In the
   VM, start PX4 SITL with a second MAVLink instance in onboard mode on its own UDP port, with
   forwarding on, as well as the controller's usual link. Upload a tag and start detection
   through PX4 the way TagTracker does (w1-6's `~/uavrt-w16/mini_gcs.py` does this; adopt it into
   `uavrt_sim/sitl/` as the scripted ground station, since TagTracker cannot be scripted). Report
   which messages arrive on the second stream. If the upload or start of detection does not, say
   what PX4 setting would forward it, use the scenario's tuning, and carry on: nothing else
   depends on this.

3. **`models/tag_signal.py`**, every formula cited:
   - Pulse start times for one tag: stamped interval plus the fixed error, plus uniform jitter
     per pulse (stream `tag_timing`), from a random starting point in the cycle (`tag_phase`).
   - The envelope: `width_s` long, raised-cosine edges of `rise_s`.
   - The tag's complex baseband pulse at the stream offset (true carrier − tuned frequency),
     random carrier phase per pulse (`carrier_phase`), amplitude from the received power.
   - Complex Gaussian noise at the scenario's noise density (stream `noise`).
   - The scale from dBm at the receiver input to IQ units. Use the HF+ calibration in the hub if
     there is one; otherwise choose the scale that puts the noise where the detector sees it from
     Don's simulator, and say so. Record the constant in the truth log's comments.

4. **`sitl/`**: the pose reader (pymavlink), the detection watcher (step 2), the publisher
   (pyzmq; binds `tcp://127.0.0.1:5555`; Don's header; 768,000 samples per second; paced by the
   wall clock), the truth log and detection events (contract section 7, exactly), and the main
   loop: each pulse's power from `Link.received_power` with the latest pose and the antenna's
   mount (contract section 2). Refuse, with a clear message, a scenario with more than one tag, a
   tag without `pulse` and `timing`, or a stream offset beyond ±1.7 kHz. Also an offline mode
   that reads a pose track from a file and writes IQ to a file instead of the socket, for tests
   and for the fast simulator's agreement check later.

5. **A check after each run**: compare the tuning in the truth log with the controller's own log
   (its start-detection settings and the decimator's command line, which must show no shift);
   match every pulse the detector confirmed to one truth-log pulse within the detector's timing
   tolerance; and give measured SNR minus true SNR per pulse. Any mismatch in tuning or shift
   fails the run.

6. **`sim_rig.sh`** in the hub: accept `start external`, start the second PX4 MAVLink stream, and
   start and stop the injector. Keep every existing preset working as it does now.

7. **`scenarios/sitl-graythwaite.yaml`**: one tag at Cumbria tag B's position
   (`validation/cumbria/tags.yaml`), with `pulse`, `timing` and `tuned_frequency_hz` filled in and
   every value that is a guess marked GUESS, as the other scenarios do. Set PX4's home position
   to the Graythwaite take-off point so the drone flies there. The VM's disk was 87% full in
   task w1-6: check free space before copying elevation data, copy only the lidar tiles the flight
   needs (or use GLO-30 and say so), and delete nothing of Michael's.

## Tests (offline, run on GitHub)

- The packet header's bytes against a packet recorded from Don's `iq_simulator.py` in the VM
  (`tests/data/sitl/`, with `SOURCE.md` saying how it was recorded).
- The same seed and pose track give byte-identical IQ offline; a different seed gives different IQ.
- Pulse times, envelope width, the offset (the peak of a Fourier transform) and the noise density
  (Welch's method) against the scenario, each to a stated tolerance.
- The truth log's columns are exactly the contract's, in order.
- The refusals in step 4.

## End to end, in the VM

Fly a straight line at 60 m above the take-off point toward and past the tag, using the scripted
ground station, with the Python detector. Done when:

1. the detector confirms pulses whose SNR rises as the drone closes and falls as it leaves;
2. every confirmed pulse matches one truth-log pulse (step 5), and the report gives measured
   minus true SNR (median and spread) and how far the controller's attached position is from
   the truth log's pose;
3. the tuning check passes;
4. two runs with a deliberately wrong upload behave as the tuning rule says: uploaded 1 kHz off the
   stamped frequency (the tag still heard, at −1 kHz in the stream), and 3 kHz off (not heard;
   the injector warns at start);
5. the offline tests pass.

Optional, if Michael has time: one run with TagTracker instead of the scripted ground station.
Put the steps under "For Michael" if you do not do it.

## Report

Write `docs/reports/w3-1-sitl-injector.md` in the format in `docs/reports/README.md`, then
commit, push and open a draft pull request as `CLAUDE.md` describes under "Finishing". Do the
same for the hub branch. Include:

- the answers from step 1 and the result of step 2, with file and line;
- the end-to-end results;
- **the pull request text for Don, updated**: w1-6's text (in its report) plus the end-to-end
  results, and this diagram, which GitHub renders. Fix anything in it that your reading of the
  code shows is wrong:

````markdown
```mermaid
flowchart TB
  PX4["PX4 SITL<br/>simulated drone"]
  TT["TagTracker<br/>ground station"]
  C["MavlinkTagController2"]
  S["iq_simulator.py<br/>fixed SNR, transmitter 4 km away"]
  U["uavrt_sim injector<br/>terrain, antennas, tag timing"]
  SC[("scenario file<br/>tag truth")]
  TL[("truth log")]
  D["airspyhf_decimator<br/>768,000 to 3,840 samples/s"]
  P["pulse detector"]

  TT <-->|MAVLink| PX4
  PX4 -->|"MAVLink, UDP 14540"| C
  C -->|"pose, tcp 6001"| S
  S -->|"IQ, ZeroMQ tcp 5555"| D
  PX4 -.->|"second MAVLink stream:<br/>pose, attitude, start of detection"| U
  SC -.-> U
  U -.-> TL
  U -.->|"IQ, ZeroMQ tcp 5555<br/>with --simulator external"| D
  D -->|"UDP 10000"| P
  P -->|pulses| C
  C -->|"pulse + drone position"| PX4

  classDef don fill:#eeeeee,stroke:#888888,color:#222222
  classDef replaced fill:#ece9fb,stroke:#6b5fc7,color:#2c246b
  classDef ours fill:#e1f5ee,stroke:#0f6e56,color:#08473a
  class PX4,TT,C,D,P don
  class S replaced
  class U,SC,TL ours
```
````

  Gray is Don's code, unchanged. Purple is his simulator, which `--simulator external` leaves
  out. Green, with dashed arrows, is what replaces it.

## Out of scope

Any change to Don's code, PX4 or TagTracker (say under "For the coordinator" if one is needed);
fading and shadowing; more than one tag; two-rate and mortality-mode tags; the receiver's 10 kHz
offset tuning and its tone; the NEC antenna pattern and cable swing; the fast simulator.
