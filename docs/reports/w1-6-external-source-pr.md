# w1-6-external-source-pr: external IQ source option for Don's controller

**Status:** Done. **Date:** 2026-12-06. **Branch:** w1-6-external-source-pr (this report).
**Commit:** `808e270` on branch `external-iq-source` in `~/Developer/uavrt/MavlinkTagController2`,
based on Don's `main` at `37082ff` (fetched 2026-12-06; nothing newer on his GitHub).
**Pull request:** the one to Don is not opened; Michael opens it, text below. The report's own
draft pull request in `uavrt_sim`: https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/11.

## What was built

`MavlinkTagController2 --simulator external` now runs everything ordinary simulator mode runs
except Don's simulator, `iq_simulator.py`, which generates IQ (the receiver's complex
samples). That means the decimator (the program that cuts the
768,000 samples per second receiver stream down to 3,840) starts with no frequency shift, the
detectors start, and so does the controller's drone-position feed. Port 5555 is left free for
another program, which will be `uavrt_sim`. At start of detection the controller logs, and sends
the ground station, "Waiting for external IQ on tcp://127.0.0.1:5555".

The change is three files in Don's repository: `controller/CommandHandler.cpp` (one `if` around
the existing simulator launch in the function that starts the receiver front end),
`controller/main.cpp` (a startup log line and a comment line) and `controller/README.md` (one
row in the options table). Ignoring re-indentation, it is 17 added lines and 1 removed
(`git diff -w 37082ff 808e270`). Every other `--simulator` value runs exactly the code it ran
before.

## How it was checked

All runs were in the Parallels VM (Ubuntu 24.04, aarch64), from a separate checkout in
`~/uavrt-w16` so the simulation rig in `~/uavrt-rig` was not touched.

1. Build and Don's tests. A release build of everything with tests enabled has no compiler
   warnings. Don's C++ tests (ctest): 20 passed, 2 skipped (they need a real HF+ receiver). His
   Python tests (pytest): detector 209 passed, simulator 30 passed, analyzer 168 passed.
2. End to end. PX4 software-in-the-loop with its built-in quadcopter model (SIH) plus the controller from this
   branch. TagTracker cannot be scripted, so a throwaway pymavlink script
   (`~/uavrt-w16/mini_gcs.py` in the VM) played ground station through PX4, the same path
   TagTracker uses: it uploaded one tag (146.000 MHz, 15 ms pulse, 1 s interval, K = 3 pulses
   per detection), started detection with the Python detector, listened, and stopped. Three
   cases, each on the final commit:

   | Case | Processes running 20 s in | Pulse reports | Confirmed | Median signal-to-noise ratio |
   |---|---|---|---|---|
   | `--simulator strong` (today's behavior, baseline) | Don's simulator, decimator, detector | 17 in 60 s | 17 | 45.8 dB |
   | `--simulator external`, nothing publishing | decimator, detector; no simulator | 0 in 30 s | 0 | none |
   | `--simulator external`, Don's simulator started by hand | decimator, detector, the hand-started simulator | 17 in 60 s | 17 | 45.7 dB |

   In the second case the waiting line appeared in the controller log and arrived at the ground
   station as one status message, the decimator logged `IQ_STALL no_zmq_packets_s=5.0
   since=start` five seconds later, and the detector kept sending its 1 Hz heartbeat. In the
   third case the hand-started simulator was given the exact command line the controller had
   built for the `strong` case (read from that case's controller log), and it subscribed to the
   controller's position feed, which shows the feed still runs in external mode. Neither
   simulator case showed a timestamp gap or reset in the detector log.

   An earlier pass showed the waiting text at 61 characters being split by the controller into
   two status messages (MAVLink status text holds 50); it was shortened to 47 and all three cases
   rerun.

Not checked: the C++ detector (`uavrt_detection`, the ground station's other detection mode), the
collection flow (rotating through headings with `START_COLLECTION`), and the Pi. The external
branch only changes what happens before the decimator starts, so those paths see the same
processes, but no test ran them. I did not build on macOS.

## Pull request text for Don

Title: `controller: --simulator external runs simulator mode without iq_simulator.py`

> Adds one value to `--simulator`: `--simulator external`. It starts everything ordinary
> simulator mode starts (the decimator with `--shift-khz 0`, the detectors, the pose feed on
> 6001) except `iq_simulator.py`, so another program can publish IQ on `tcp://127.0.0.1:5555`
> in the same packet format.
>
> Why: Michael's lab is building a propagation simulator that works out what the drone's antenna
> would receive from a tag over real terrain, and it will publish that in your ZMQ IQ format in
> place of `iq_simulator.py`. Nothing uses this option yet. We are sending it early so it is not
> waiting on anyone later.
>
> What changes:
>
> - `CommandHandler::_startSdrFrontEnd`: in simulator mode with the preset `external`, skip
>   building and launching `iq_simulator.py`, and log and send the status text "Waiting for
>   external IQ on tcp://127.0.0.1:5555" (47 characters, so it stays one STATUSTEXT). The rest
>   of the diff there is your existing launch code moved into the `else`; `git diff -w` shows
>   10 added lines.
> - `main.cpp`: a startup log line for `external` (otherwise it would say the preset is used only
>   when no tag is configured) and a line in the preset comment.
> - `controller/README.md`: one row in the options table.
>
> Every other preset runs the same code as before. If nothing publishes, the decimator's existing
> `IQ_STALL` line shows up in its log after 5 s.
>
> One cosmetic thing I left alone: the START_DETECTION progress count still expects two
> front-end processes in simulator mode, so in external mode it is one step short until the
> detectors report ready, and then the operation finishes normally. Happy to adjust the step
> count if you would rather.
>
> The name `external` is your call.
>
> Tested in an Ubuntu 24.04 aarch64 VM with PX4 SIH SITL and the Python detector, one tag at
> 146.000 MHz (15 ms pulse, 1 s interval, K = 3), detection started by a small pymavlink script
> through PX4:
>
> - `--simulator strong`: 17 pulses in 60 s, all confirmed, median SNR 45.8 dB.
> - `--simulator external` with no publisher: decimator and `pulse_detector.py` running,
>   `iq_simulator.py` not, the waiting status text arrived, `IQ_STALL` after 5 s, no pulses,
>   detector heartbeats continued.
> - `--simulator external` with `iq_simulator.py` started by hand using the command line the
>   controller built for `strong`: 17 pulses, all confirmed, median SNR 45.7 dB.
> - `make test` equivalent (release ctest): 20 passed, 2 skipped (need HF+ hardware). pytest:
>   detector 209, simulator 30, analyzer 168 passed.
>
> Not tested: `uavrt_detection` mode, the collection flow, the Pi.
>
> 🤖 Generated with [Claude Code](https://claude.com/claude-code)

## Answers to the six questions

File and line numbers are in `MavlinkTagController2` at Don's `main`, `37082ff`, unless another
repository is named. The decimator, detector and simulator files are the same on the new branch;
`CommandHandler.cpp` lines after 357 move down by 10 on the branch.

1. Don's simulator binds port 5555; the decimator connects. The simulator opens a ZeroMQ
   publisher and calls `bind` on `tcp://127.0.0.1:5555` (`simulator/iq_simulator.py:605-610`).
   The decimator opens a subscriber and calls `connect` (`decimator/src/main.cpp:565` and `:584`,
   endpoint default at `:63`). So `uavrt_sim` must bind a publisher on `tcp://127.0.0.1:5555`.
   ZeroMQ normally lets a subscriber connect before the publisher binds and retries on its own,
   but in these tests the publisher always started first or at the same moment, so that order
   was not checked here.

2. Decimator arguments in simulator mode: `airspyhf_decimator --input-rate 768000
   --shift-khz 0 --ports 10000,10001` (`controller/CommandHandler.cpp:376`). Everything else
   is the default (`decimator/src/main.cpp:59-68`): endpoint `tcp://127.0.0.1:5555`, 1,024
   samples per output datagram (one timestamp plus 1,023 IQ samples), destination `127.0.0.1`,
   sample-rate tolerance 5,000 parts per million, not strict. The three filter stages divide by
   8, 5 and 5 (`:862-864`), giving 3,840 samples per second out. Because `--input-rate` is
   given, the rate in each packet header is only compared against 768,000 and logged if it is
   more than 0.5% off; it never changes the processing. The frequency shift is zero, so a tag
   must appear at (tag frequency minus the radio center frequency from start detection) hertz
   from zero in the stream, which is how the controller drives Don's simulator
   (`CommandHandler.cpp:2698`). The last filter stage cuts off at 0.45/5 of its 19,200 samples
   per second input, about 1,730 Hz, so the tag must sit within roughly ±1.7 kHz of the radio
   center. With real hardware the shift is 10 kHz instead (`CommandHandler.cpp:419-420`).

3. From its own clock, not the packet header. Each output datagram's timestamp comes from a
   timestamp encoder (`decimator/src/main.cpp:299-367`) that reads the system clock once, at the
   first output datagram (`:312-315`, `:351-353`), then adds output sample count divided by
   3,840 for every later datagram (`:319-330`, called at `:417`). The anchor is never reset
   while the decimator runs, and the controller starts a new decimator at each start of
   detection. The header's `timestamp_us` is stored (`:968-971`) only to log an apparent rate
   (`:1188`). The header's `sequence` matters: a jump in sequence numbers makes the
   decimator advance its output clock by the missing samples (`:975-996`), which the detector
   then sees as a time gap.

4. The detectors compare consecutive frame timestamps with each other, never with the wall
   clock, so a wall-clock-paced source does not trip them.
   - Python detector: for each datagram, gap = (this timestamp − last timestamp) − (last frame's
     samples / 3,840) (`detector/iq_stream.py:43-55`). A negative gap, or one of at least twice
     the pulse width (`detector/pulse_detector.py:2179`), resets the detection segment; a smaller
     positive gap is filled with zeros.
   - C++ detector (`uavrt_detection/uavrt_detection.m` at `766a385b`): within half a pulse width
     of the expected timestamp is fine (`:221-224`); late by up to one pulse interval is filled
     with zeros; later than that, or early by more than half a pulse width, sets the stale-data
     flag, flushes the UDP buffer and resets (`:232-237`). It also resets when timestamps within
     a segment drift by more than the interval uncertainty plus jitter (`:284-296`) and when
     processing a segment takes longer than 0.9 of its duration (`:455-460`).

   Since the decimator makes timestamps from sample count, a gap reaches the detector only from
   a skipped ZeroMQ sequence number or a lost UDP datagram between decimator and detector (one
   lost datagram is 266 ms, which resets the Python detector for any pulse shorter than 133 ms).
   A source running at wall-clock rate with sequence numbers rising by one per packet never
   trips either check, and neither would a source running somewhat fast or slow. Pacing still
   matters for a different reason: the detector reports each pulse at its stream time ("Stream
   time only", `detector/pulse_detector.py:2620-2622`), and the controller looks up the drone's
   position at that time (`controller/CommandHandler.cpp:907`, `:1038`). A source that runs slow
   or pauses makes stream time fall behind the wall clock, and pulses get the position from the
   wrong moment. So `uavrt_sim` should pace by wall clock, as `DESIGN.md` section 4 proposes,
   and should never skip a sequence number unless it means to simulate a dropout. Don's
   simulator paces the same way (`simulator/iq_simulator.py:728-734`).

5. One tag at a time, on UDP ports 10000 and 10001. At start of detection the controller
   rejects a second tag on the HF+ and simulator path with "IQ Simulator supports a single tag
   (one decimator channel)" (`controller/CommandHandler.cpp:503-511`), because every tag's
   detector would bind the same port (`controller/TagDatabase.h:59-66`: 10000 for the primary
   detector, 10001 for the secondary). The decimator sends every datagram to both ports
   (`decimator/src/main.cpp:462-490`). The Python detector runs one process per tag on 10000
   and handles both pulse rates itself; the C++ detector adds a second process on 10001 for a
   tag with two pulse rates. Don's simulator can make several signals (the `competing` level
   adds a second, unpatterned one 1 kHz from the tag), but only one uploaded tag is detected.

6. Tag parameters passed to Don's simulator (`controller/CommandHandler.cpp:2606-2763`), per
   tag: `--freq-offset-hz` = tag frequency − radio center frequency; `--tp` = pulse width;
   `--tip` = first pulse interval; and, for a tag with a second interval (which also becomes
   `--tip` on alternate starts of detection), `--tip-secondary`,
   `--switch-time` and `--switch-back-time`, worked out from the second interval, K and the
   `--sim-rate-switch`/`--sim-rate-burst` options (`:2705-2736`). `--snr` comes from the
   `--simulator` level, not the tag, and `--phase-offset` is always 0. Not passed: the interval
   uncertainty and jitter, false-alarm probability, channel fields, the precomputed threshold
   values, the tag id and the names. Passed for the whole run rather than per tag: `-P 5555`, a
   transmitter position 4 km from the first drone position along `--sim-tx-bearing-deg`
   (`:2632-2637`), the antenna pattern, the collar crystal offset `--pri-ppm`, and the optional
   noise source. The `silent` level runs the simulator's noise-only preset with no tag
   (`:2652-2655`).

## For the coordinator

1. The controller already publishes the drone's position in simulator mode, including external
   mode: topic `vehicle_pose` on `tcp://127.0.0.1:6001`, every 200 ms, JSON with controller wall
   time, latitude, longitude, altitude above launch and yaw (`controller/main.cpp:314-319`,
   `controller/SimulatorTelemetryPublisher.cpp:93-120`). It has no roll or pitch, so it is not
   enough for the antenna model; I would keep the separate PX4 MAVLink stream that `DESIGN.md`
   section 4 plans. Asking Don to add roll and pitch to this feed is the alternative.
2. The open question in `DESIGN.md` section 4 (where the decimator's timestamp comes from, and
   whether the stale-data check tolerates a synthetic source) is answered by questions 3 and 4
   above. Suggested contract items for the SITL injector: bind a publisher on
   `tcp://127.0.0.1:5555`; 768,000 samples per second; sequence rising by exactly one per packet;
   pace by wall clock; tag at (tag − radio center) hertz, within about ±1.7 kHz. Don's simulator
   sends 4,096 samples per packet (`simulator/iq_simulator.py:146`); nothing requires that size.
3. One tag at a time through the HF+ and simulator path (question 5). A multi-tag scenario can run
   in the fast simulator but not through SITL without a change to Don's code.
4. The throwaway ground-station script (`mini_gcs.py`) and case runner (`w16_case.sh`) are only
   in the VM under `~/uavrt-w16`. They upload a tag and run detection with no TagTracker, which
   the SITL injector's automated runs will need. Say if they should become a `uavrt_sim` tool in
   a later task.
5. The brief names `~/Developer/uavrt/tools/sim_rig.sh`; it is now `tools/sim/sim_rig.sh`. Its
   VM half accepts only the listed presets, so it refuses `start external`. That is a hub file I
   did not change; I ran the cases outside the rig.
6. The hub's `CLAUDE.md` asks every task to append to the hub's `docs/TASK_COMMS.md`. This brief
   puts the report here only, so I did not write to the hub.
7. No packages added to `pyproject.toml`. pymavlink was installed only in a scratch environment
   in the VM, for the throwaway script.

## For Michael

1. Open the pull request to Don. The branch is local only. From
   `~/Developer/uavrt/MavlinkTagController2`:
   `git push -u fork external-iq-source`, then
   `gh pr create --repo DonLakeFlyer/MavlinkTagController2 --base main --head mwshafer:external-iq-source`
   with the title and text above (the remote `fork` is `mwshafer/MavlinkTagController2`).
2. `~/uavrt-w16` in the VM (251 MB: a checkout and build of this branch, a PX4 working folder,
   the scripts and each case's logs) can be deleted once Don has merged or the logs are no
   longer wanted. The VM disk is 87% full.
