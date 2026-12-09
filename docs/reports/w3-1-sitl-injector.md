# w3-1-sitl-injector: the SITL injector, end to end through Don's chain

**Status:** Done. **Date:** 2026-12-08. **Branch:** w3-1-sitl-injector (uavrt_sim and the hub).
**Commit:** the branch's head (code at `3381801`; the end-to-end runs used `b846cc3`, whose
injector code is the same; hub `a7407ec`). **Pull request:**
https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/37 (draft). Hub:
https://github.com/dynamic-and-active-systems-lab/uavrt/pull/1 (draft).

The injector works end to end. Flying a straight line over Cumbria tag B in PX4 software in the
loop (SITL), with Don Gagne's controller in `--simulator external` mode and his Python detector,
the detector confirmed 41 of 41 detection reports; their signal-to-noise ratio (SNR) rose from
30 dB at 448 m to 52 dB at 54 m and fell to 24 dB at 858 m. Every one of the 123 pulses the
detector folded into those reports lies within the detector's own timing tolerance of exactly
one pulse in the injector's truth log. Measured minus true SNR per pulse is −1.6 dB (median),
which a model of the detector's windowing reproduces. The tuning check passed, and the two
deliberately wrong uploads behaved as the tuning rule says. The injector also sees the
operator's tag upload and start of detection on its own PX4 stream, by listening there as the
controller's MAVLink component; that choice is the coordinator's to confirm (item 2 below).

## What was built

- `uavrt_sim/models/tag_signal.py`: pulse times (stamped interval plus fixed error, uniform
  jitter, random phase), the raised-cosine pulse envelope, the tag's complex baseband pulse at
  the stream offset with a random carrier phase per pulse, complex Gaussian receiver noise, and
  dBm to IQ units. No sockets, files or clocks, so the fast simulator can reuse it.
- `uavrt_sim/sitl/` (`python -m uavrt_sim.sitl`, described in its `README.md`):
  `hfplus.py` (Don's 40-byte packet header, 768,000 samples per second, the HF+ calibration),
  `tunnel.py` (TagTracker's tunnel-protocol messages and the detection watcher), `live.py` (the
  pose reader and the ZeroMQ publisher paced by the wall clock), `injector.py` (the main loop,
  truth log and detection events, refusals, offline mode), `gcs.py` (the scripted ground
  station, adopted from task w1-6's `mini_gcs.py`, which now also flies the line), `check.py`
  (the check after each run).
- `scenarios/sitl-graythwaite.yaml`: one tag at Cumbria tag B, guesses marked GUESS.
- Tests: `tests/test_tag_signal.py`, `tests/test_sitl_header.py`, `test_sitl_tunnel.py`,
  `test_sitl_offline.py`, `test_sitl_check.py`, with fixtures in `tests/data/sitl/` and its
  `SOURCE.md`.
- In the hub, branch `w3-1-sitl-injector`: the simulation rig's two scripts,
  `tools/sim/sim_rig.sh` and its VM half `tools/sim/sim_rig_vm.sh`, take `start external
  [scenario]`. Michael approved changing the VM half too (2026-12-08), since all the rig's logic
  lives there.

## Step 1: Don's code

Line numbers are in MavlinkTagController2 at `808e270` (branch `external-iq-source`, task w1-6)
unless another file is named; lines of `controller/CommandHandler.cpp` after 357 are 10 lower
on Don's `main` (`37082ff`).

1. The IQ packet header is `shared/tagtracker_wireformat/zmq_iq_packet.h:34-44`: a packed
   little-endian struct of magic `0x5a514941` (uint32), version 1 (uint16), header size 40
   (uint16), sequence (uint64), timestamp in microseconds (uint64), sample rate, sample count,
   payload bytes and flags (uint32 each), constants at `:11-15`. One ZeroMQ message carries the
   header and the interleaved float32 I and Q together (`simulator/iq_simulator.py:690-691`);
   the validator (`zmq_iq_packet.h:156-197`) requires payload bytes = message size − header size
   = sample count × 8. The injector's header matches two packets recorded from Don's simulator
   byte for byte (test below).
2. Tag upload and start and stop of detection are MAVLink TUNNEL messages from the ground
   station, addressed to the controller (system 1, component 191) through PX4. The payload is a
   C struct from TagTracker's tunnel protocol, version 11 (`TunnelProtocol.h` at `66f6d24e`, the
   commit both TagTracker and the controller pin): a header of command and request id (`:102-109`),
   then for START_TAGS (command 2) and END_TAGS (3) an upload id and tag count (`:223-235`), for
   TAG (4) a `TagInfo_t` (`:136-175`) with the tag's `frequency_hz` (`:146`), pulse width,
   intervals, interval uncertainty and jitter in milliseconds, K, false-alarm probability and
   `channelizer_channel_center_frequency_hz` (`:164`), and for START_DETECTION (5) a
   `StartDetectionInfo_t` (`:177-199`) whose `radio_center_frequency_hz` (`:180`) is **the
   radio's tuned frequency**. STOP_DETECTION (6) has no body. The controller subscribes to TUNNEL
   (`controller/CommandHandler.cpp:103`) and dispatches by command
   (`controller/TunnelCommandDispatcher.cpp:119-123`; same lines on both branches). At start of
   detection it starts the receiver front end with `radio_center_frequency_hz`
   (`CommandHandler.cpp:578-581`), and in simulator mode the decimator always runs with
   `--shift-khz 0` (`:386`). The Python detector is given the tag's `frequency_hz` as `--freq`
   and the tag's channel center, not the radio's, as `--center-freq` (`:185`, `:192-203`); it uses
   the latter only to turn a measured offset into the absolute frequency it reports
   (`detector/pulse_detector.py:212-217`).
3. The Python detector's thresholds depend only on SNR, not on the absolute level of the
   samples. Each cycle's threshold comes from that cycle's own spectrogram, each frequency bin
   divided by its own noise estimate (`detector/pulse_detector.py:1141-1210`, the division at
   `:1180`); the fold scores are divided by the same noise before the comparison (`:1555`), and
   the SNR it reports is score over noise (`:1750`). Verified by reading only: I did not run the
   detector on the same samples at two scales. The C++ detector (`uavrt_detection`) was not read.
   The HF+ scale still matters for the logs: with it, the detector's own noise estimate in the
   end-to-end runs came out at the injected −163.5 dBm/Hz to within 0.02 dB (median).

## Step 2: does the injector's PX4 stream see the start of detection?

Go, by listening as the controller's component. Tested in the Parallels VM on 2026-12-08:
PX4 at `cd68f944d4` with its built-in quadcopter model (SIH), a second MAVLink instance in
onboard mode with forwarding on (UDP 14590 to 14591), the w1-6 controller in external mode, and
the scripted ground station uploading a tag and starting and stopping detection.

- Listening as component 192 (an honest second companion computer), the stream carried
  position, attitude and 35 other message types, the controller's heartbeat and its status
  texts, and **no TUNNEL message**: no upload, no start, no stop.
- Listening as component 191, the stream carried every TUNNEL command (START_TAGS, TAG,
  END_TAGS, START_DETECTION, STOP_DETECTION, SET_LOG_LEVEL), and the controller still received
  and acknowledged them all (detection started, 28 detector heartbeats).

The reason is in PX4's code: `Mavlink::forward_message`
(`src/modules/mavlink/mavlink_main.cpp:662-671` in the VM's PX4) forwards a message to another
link only if that link has already seen the message's target component
(`MavlinkReceiver::component_was_seen`, `mavlink_receiver.cpp:4356-4374`). **No PX4 setting
changes that**; `MAV_x_FORWARD` only switches forwarding on. So the injector listens as
component 191 and sends nothing except replies to PX4's own PING requests, addressed back to
PX4, which PX4 consumes and does not forward (`mavlink_main.cpp:648-651`); those replies are
what register component 191 on the injector's link. With this, every end-to-end run below logged
the operator's start with the right tuning. Without it, the controller's broadcast status text
"All processes started at center hz: 173.874" (`CommandHandler.cpp:623`) does reach the stream,
but it is rounded to 1 kHz and carries no tag details.

One practical finding: PX4 allows six MAVLink instances and SIH starts five, so a second
ground-station link (needed because TagTracker, open on the Mac, takes over PX4's usual one)
only fits if the unused camera-payload link (UDP 14280) is stopped; the rig does that in
external mode.

## How it was checked

### Offline tests (run on GitHub)

`python -m pytest -m "not network"`: 577 passed on the Mac (Python 3.12). New tests:

- Header bytes against two packets recorded from Don's `iq_simulator.py` in the VM
  (`tests/data/sitl/SOURCE.md`): the injector's encoder reproduces all 40 header bytes, and
  re-encoding the recorded samples reproduces the whole 32,808-byte packets.
- Determinism: the same seed and pose track give byte-identical packet files; another seed
  gives different bytes. Sequence numbers rise by one per packet.
- Pulse times against times worked out independently from the scenario and the named random
  streams (to 1 ns); jitter bounds and mean over 2,000 pulses (within 5 standard errors).
- Envelope against scipy's Tukey window (to 1e-12), and in the IQ file: width at half
  amplitude = width − rise, to 2 samples.
- Offset: the peak of a zero-padded Fourier transform of a pulse, within half a bin (0.4 Hz).
- Power: a pulse's flat-top power in the file equals the truth log's received power on the
  HF+ scale, to 0.01 dB.
- Noise density by Welch's method: within 0.05 dB in the noise generator and 0.1 dB in the
  IQ file; white across the band to 0.1 dB.
- Truth log columns are exactly the contract's, in order (the test spells them out rather
  than importing them); the five required comment lines come first; detection events have
  exactly the contract's keys.
- Refusals: two tags, a tag with no pulse or no timing, and a carrier beyond ±1.7 kHz of the
  scenario's tuning, each refused with a message by the code and by the command line (exit 2).
- Operator tuning: a start of detection 3 kHz off moves the stream offset, restarts the
  pulse count and logs a warning.
- The post-run check passes on run A's real logs (fixture `tests/data/sitl/run_a/`) and
  fails when the controller's tuning is changed, the decimator gets a shift, Don's simulator
  appears in the controller log, one folded pulse is moved 45 ms, or the operator's start is
  removed from the injector's events.

### End to end, in the VM

Each run: `tools/sim/sim_rig.sh start external` (rig scripts on the hub branch; controller at
`808e270`; injector at `b846cc3`), then the scripted ground station uploads the tag, takes off,
flies to 450 m before tag B, starts detection with the Python detector (K = 3 pulses per
detection), flies a straight line at 60 m above take-off on bearing 109° to 900 m past the tag
at 8 m/s, stops detection and returns; then the rig stops and the check runs. TagTracker was
open on the Mac throughout and connected to PX4 as usual. Logs are in the VM under
`~/uavrt-w31/runs/`.

| | A: correct upload | B: uploaded 1 kHz high | C: uploaded 3 kHz high |
|---|---|---|---|
| Tuned (controller log, and injector) | 173,874,000 Hz, both | 173,875,000 Hz, both | 173,877,000 Hz, both |
| Tag in the stream (truth) | −648 Hz | −1,648 Hz | −3,648 Hz |
| Detection reports, confirmed | 41 of 41 | 39 of 39 | 0 of 41 (40 "no detection", 1 unconfirmed at −1,241 Hz, noise) |
| Detector's frequency | −646 Hz (reported 173,873,354) | −1,655 Hz (35), −1,639 Hz (4) | none |
| Folded pulses matched to one truth pulse | 123 of 123 | 117 of 117 | none to match |
| Detector clock minus truth | 0.254 s | 0.255 s | |
| Timing residual (std; largest) | 5.7 ms; 13 ms | 5.9 ms; 12 ms | |
| Measured minus true SNR per pulse: median (5th to 95th percentile) | −1.64 dB (−3.04 to −0.35) | −1.94 dB (−3.36 to −0.94) | |
| Detector's noise minus injected | +0.02 dB (−0.48 to +0.37) | −3.56 dB | |
| Injector warned at the start | no | no | yes: "−3648 Hz away, outside the decimator's ±1700 Hz passband" |
| Check | PASS | PASS | PASS |

What the rows mean and how each was measured:

1. SNR rises then falls (done-criterion 1). Run A's report SNR against time has Spearman's
   rank correlation +0.97 before the closest report and −0.99 after it (run B: +0.97, −0.99).
2. Every confirmed pulse matches one truth pulse (criterion 2). The Python detector sends one
   report per detection cycle, stamped with the start of the segment it searched
   (`pulse_detector.py:2622`), and logs the K folded pulses as window positions on a comb. A
   pulse's time is the segment start plus its window index times the window step (15.1 ms). The
   decimator stamps its stream from the wall clock read once, at its first output frame
   (`decimator/src/main.cpp:312-315`, `:351-353`), so every detector time is late by a
   constant; the check estimates it as the median difference (0.254 s, about the 1,023 output
   samples, 0.266 s, the first frame waits for). The **detector's timing tolerance** is 1.5
   window steps, 22.7 ms: each folded pulse's power is the largest over one window either side
   of its comb position (`FOLD_LOCAL_RADIUS = 1`, `pulse_detector.py:67`), plus half a step for
   the window grid. No pulse is matched twice.
3. Measured minus true SNR. Per pulse, the detector's fold SNR is power in one 30.2 ms STFT
   window over the noise in such a window. The check compares it, with the noise's own +1
   removed, against the truth log's received power − noise density + 10 log10(30.2 ms). The
   median −1.64 dB is what the detector's measurement should give: a throwaway numerical model
   (scratch script, not in the repository) of a 30 ms pulse with 2 ms raised-cosine edges at a
   random start on the detector's window grid, taking the best of the three windows around the
   comb position, gives a median −1.66 dB (5th to 95th percentile −2.82 to −0.73 dB); the
   decimator's filters cost 0.03 dB at −648 Hz in the same model. Run B's median is 0.3 dB lower.
   Its tag sits on the decimator's roll-off, where the model gives −3.45 dB for a tone and the
   detector's noise there read −3.56 dB, so the SNR should barely change; I did not work out
   whether the filter's slope across the detector's frequency bin accounts for the 0.3 dB.
4. Position (criterion 2). The controller attaches to each report the drone's position at
   the report's time, which is the segment start (`CommandHandler.cpp:1048`). In run A that
   position is a median 3.6 m (largest 9.9 m) from the truth log's pose for the report's first
   folded pulse, because the drone flies on for up to 1.2 s between segment start and that
   pulse. Against the truth log's track interpolated at the time the controller looked the
   position up, it is a median 0.8 m (largest 1.8 m). Against the track at the true time the
   segment began (detector time − 0.254 s) it is a median 1.9 m (largest 3.6 m): the decimator's
   clock lag, at the drone's speed. Heights agree to 2 cm. Run B gives medians of 0.9 m and
   1.8 m for the last two.
5. Tuning check (criterion 3): passed in all three runs; every decimator ran with
   `--shift-khz 0` and `iq_simulator.py` never started.
6. Wrong uploads (criterion 4): B was heard, at −1.65 kHz, as the rule says (the brief
   expected −1 kHz in the stream, which assumed a tag with no offset of its own; tag B's is
   −648 Hz). C was not heard, and the injector warned at the start of detection.
7. Stream health: the decimator logged no malformed, dropped or out-of-order packets in any
   run, the detector flagged no gap, and the injector never fell behind the wall clock (run A:
   51,100 packets in 272.5 s of stream, exactly 768,000 samples a second). Poses were a median
   12 ms old (largest 26 ms) when used. PX4's clock ran at 0.89 of the wall clock.

Also checked in the VM: with the drone on the ground at take-off, 255 m from the tag, the
antenna hangs 4.6 m below the drone and so below the ground; the link model gave −178 dBm and
the detector heard nothing in 10 cycles (an earlier build, before `b846cc3`; the injector code
was the same). The rig's existing `strong` preset still works with the changed scripts: Don's
simulator, decimator and detector started, 7 of 7 reports confirmed in 40 s, PX4 home still
Flagstaff; and `start external` is refused while `strong` runs.

Not checked: a run with TagTracker instead of the scripted ground station (for Michael, below);
the C++ detector; the collection flow (START_COLLECTION; the watcher reads it but no test sent
it through PX4); anything on the Pi.

## Proposed signatures for `models/tag_signal.py`

For the contract (section 5). All times in seconds on the caller's axis; random generators come
from `rng.stream` with the names in section 8.

```python
true_interval_s(timing: TimingSpec) -> float
tag_phases_s(tags: Sequence[TagSpec], rng) -> np.ndarray        # stream "tag_phase", one draw per tag
class PulseTrain:                                                # one tag's pulses, in order
    def __init__(self, timing: TimingSpec, phase_s: float, timing_rng, phase_rng)  # "tag_timing", "carrier_phase"
    def peek(self) -> Pulse; def next(self) -> Pulse; def until(self, end_s: float) -> list[Pulse]
Pulse(index: int, start_s: float, carrier_phase_rad: float)       # frozen dataclass
pulse_envelope(t_s, width_s: float, rise_s: float = 0.0) -> np.ndarray
pulse_iq(t_s, pulse: PulseSpec, stream_offset_hz: float, power_iq2: float, carrier_phase_rad: float) -> np.ndarray
noise_iq(n_samples: int, noise_iq2_per_hz: float, sample_rate_hz: float, rng) -> np.ndarray   # complex64, stream "noise"
dbm_to_iq2(power_dbm, scale_db: float) -> np.ndarray             # power_iq2 = 10^((power_dbm + scale_db) / 10)
```

`_iq2` (IQ units squared, a power in receiver units) is a new suffix beside the contract's
`_iq2_per_hz`.

## Pull request text for Don, updated

Title: `controller: --simulator external runs simulator mode without iq_simulator.py`

> Adds one value to `--simulator`: `--simulator external`. It starts everything ordinary
> simulator mode starts (the decimator with `--shift-khz 0`, the detectors, the pose feed on
> 6001) except `iq_simulator.py`, so another program can publish IQ on `tcp://127.0.0.1:5555`
> in the same packet format.
>
> Why: Michael's lab has built a propagation simulator (uavrt_sim) that works out what the
> drone's antenna would receive from a tag over real terrain, and it now publishes that in your
> ZMQ IQ format in place of `iq_simulator.py`. It has run end to end through this branch with
> your decimator, Python detector and controller unchanged (results below).
>
> ```mermaid
> flowchart TB
>   PX4["PX4 SITL<br/>simulated drone"]
>   TT["TagTracker<br/>ground station"]
>   C["MavlinkTagController2"]
>   S["iq_simulator.py<br/>SNR set by --simulator at a transmitter 4 km away;<br/>falls with distance, varies with heading"]
>   U["uavrt_sim injector<br/>terrain, antennas, tag timing"]
>   SC[("scenario file<br/>tag truth")]
>   TL[("truth log")]
>   D["airspyhf_decimator<br/>768,000 to 3,840 samples/s"]
>   P["pulse detector"]
>
>   TT <-->|MAVLink| PX4
>   PX4 <-->|"MAVLink, UDP 14540"| C
>   C -->|"pose, tcp 6001"| S
>   S -->|"IQ, ZeroMQ tcp 5555"| D
>   PX4 -.->|"second MAVLink stream, UDP 14591:<br/>position, attitude, tag upload, start and stop of detection"| U
>   SC -.-> U
>   U -.-> TL
>   U -.->|"IQ, ZeroMQ tcp 5555<br/>with --simulator external"| D
>   D -->|"UDP 10000"| P
>   P -->|"pulses, UDP 50000"| C
>   C -->|"pulse + drone position"| PX4
>
>   classDef don fill:#eeeeee,stroke:#888888,color:#222222
>   classDef replaced fill:#ece9fb,stroke:#6b5fc7,color:#2c246b
>   classDef ours fill:#e1f5ee,stroke:#0f6e56,color:#08473a
>   class PX4,TT,C,D,P don
>   class S replaced
>   class U,SC,TL ours
> ```
>
> Gray is your code, unchanged. Purple is your simulator, which `--simulator external` leaves
> out. Green, with dashed arrows, is what replaces it. The injector reads its own PX4 MAVLink
> stream; to receive the tunnel commands addressed to the controller it listens there as
> component 191 and sends nothing but replies to PX4's pings.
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
> Tested in an Ubuntu 24.04 aarch64 VM with PX4 SIH SITL and the Python detector:
>
> - `--simulator strong`, one tag at 146.000 MHz (15 ms pulse, 1 s interval, K = 3), detection
>   started by a small pymavlink script through PX4: 17 pulses in 60 s, all confirmed, median
>   SNR 45.8 dB.
> - `--simulator external` with no publisher: decimator and `pulse_detector.py` running,
>   `iq_simulator.py` not, the waiting status text arrived, `IQ_STALL` after 5 s, no pulses,
>   detector heartbeats continued.
> - `--simulator external` with `iq_simulator.py` started by hand using the command line the
>   controller built for `strong`: 17 pulses, all confirmed, median SNR 45.7 dB.
> - `--simulator external` with uavrt_sim publishing: a scripted ground station uploaded a tag at
>   173.874 MHz (30 ms pulse, 1.505 s interval, K = 3) and flew the drone in a straight line at
>   60 m over the simulated tag, from 450 m before it to 900 m past it. 41 detections, all
>   confirmed; SNR rose from 30 dB at 448 m to 52 dB at 54 m and fell to 24 dB at 858 m. All
>   123 pulses the detector folded matched pulses the simulator sent, to 13 ms; your detector's
>   noise estimate matched the injected noise level to 0.02 dB (median). The decimator logged no
>   dropped or out-of-order packets. With the tag uploaded 1 kHz off it was still heard, 1.65 kHz
>   from the radio center; uploaded 3 kHz off, it was not.
> - `make test` equivalent (release ctest): 20 passed, 2 skipped (need HF+ hardware). pytest:
>   detector 209, simulator 30, analyzer 168 passed.
>
> Two things we noticed in your chain while doing this, neither changed here: every timestamp
> the decimator hands the detector is about 0.25 s later than the time the samples were sent, because
> it reads the clock once, when its first output frame (1,023 samples, 0.266 s) is complete
> (`decimator/src/main.cpp:312-315`); and the Python detector reports the start of the segment
> it searched, so the position attached to a pulse is the drone's position at the segment start,
> up to a pulse interval before the pulse itself.
>
> Not tested: `uavrt_detection` mode, the collection flow, the Pi.
>
> 🤖 Generated with [Claude Code](https://claude.com/claude-code)

## For the coordinator

1. Contract additions: the `tag_signal` signatures above; the suffix `_iq2`; the HF+ scale
   (`hfplus.IQ2_DB_ABOVE_DBM = 24.1`, from the hub's 2026-11-18 bench calibration, valid on the
   768,000 samples/s stream because the decimator's filters have unity gain at zero frequency,
   `decimator/src/main.cpp:203-209`).
2. The injector listens as component 191 on its own PX4 stream. It is the only way I found
   for it to see the operator's upload and start of detection without changing PX4 (step 2). It
   sends nothing as the controller except PING replies to PX4, which PX4 keeps; the controller
   was unaffected in every run. The alternatives are the controller's status text (tuning
   rounded to 1 kHz, no tags) or a change to PX4 or the controller. Please confirm or choose;
   `--component-id` switches it off.
3. The detector's clock lag reaches real flights. The real HF+ chain uses the same decimator,
   so every HF+ pulse time, and the position the controller attaches to it, should be about
   0.25 s late there too, plus whatever the USB adds: 1.3 m at 5 m/s. Not checked on hardware.
   Worth knowing for the estimator work and for comparing simulated with real pulse logs.
4. The "about ±1.7 kHz" passband in the contract is the decimator's −5 dB point (my model of
   its three filters: −3.45 dB at 1,648 Hz, −5.0 dB at 1,700 Hz). Near the edge the filters cut
   the tag and the noise alike, so the SNR barely changes and the tag is still heard (run B);
   the injector refuses beyond 1.7 kHz at start-up all the same.
5. Truth log comments: I added comment lines after the five required ones (mode, the IQ scale,
   sample rate, packet size, and how `emit_wall_unix_s` and `emit_px4_boot_s` are made). The
   wall time is the stream start plus the pulse's stream time (the paced time, not a clock read
   at send); PX4's time is the latest pose's boot time plus the pose's age, which assumes PX4's
   clock runs at wall rate over those few milliseconds (it ran at 0.89).
6. The pulse index counts from 0 at the start assumed from the scenario when the injector starts,
   and again at each start of detection seen on the stream. Pulses before the first pose (one
   per run) are not sent and not logged; the log says how many.
7. Random streams for several tags. With one tag the per-pulse draws (`tag_timing`,
   `carrier_phase`) are taken in pulse order. The contract does not say how several tags share
   those streams; the fast simulator will need that decided.
8. A take-off point for scenarios. PX4's home is the site's reference point here, which at
   Graythwaite is the take-off point. A site with several launch points would need a scenario key.
9. The detector's reported frequency is the tag's channel center plus its measured offset
   (`CommandHandler.cpp:185`), not the radio center. They were equal in every run; if a ground
   station ever sets them differently, reported frequencies will be off by the difference.
10. Packages added to `pyproject.toml`: `pyzmq>=25`, `pymavlink>=2.4.40` (pre-approved).
    Installed in the VM in `~/uavrt-rig/repos/uavrt_sim/.venv`.
11. Hub files: I changed `tools/sim/sim_rig_vm.sh` as well as `tools/sim/sim_rig.sh`, with
    Michael's approval. The hub's `CLAUDE.md` asks every task to append to its
    `docs/TASK_COMMS.md`; this brief limits me to the rig, so I did not.
12. Scenario value: tag B's `frequency_offset_hz` (−648 Hz) is what the Airspy Mini measured,
    its own error included (probably about −100 Hz).

## For Michael

1. Open the pull request to Don with the updated text above (title and quoted body). The
   branch `external-iq-source` is still local only, as task w1-6 left it: from
   `~/Developer/uavrt/MavlinkTagController2`, `git push -u fork external-iq-source`, then
   `gh pr create --repo DonLakeFlyer/MavlinkTagController2 --base main --head mwshafer:external-iq-source`.
2. The rig is back on Don's main, as you asked: `~/uavrt-rig/repos/MavlinkTagController2` is
   at `37082ff` again and rebuilt, so `sim_rig.sh start external` now refuses and says how to
   build the branch. To use it before Don merges: in the VM,
   `cd ~/uavrt-rig/repos/MavlinkTagController2 && git fetch ~/uavrt-w16/repos/MavlinkTagController2 external-iq-source && git checkout FETCH_HEAD && make controller decimator`.
   The injector is installed in the VM at `~/uavrt-rig/repos/uavrt_sim` (this branch, with its
   own `.venv`) and the elevation tiles it needs in `~/uavrt_sim_data` (110 MB).
3. Optional run with TagTracker: rebuild as in item 2, then on the Mac
   `tools/sim/sim_rig.sh start external` from the hub branch. In TagTracker, add a tag at
   173.874 MHz, 30 ms pulse, 1,505 ms interval; take off to 60 m and fly toward 54.327254,
   −2.966997 (tag B) and past it; start detection with the Python detector. Pulses should rise
   to about 50 dB near the tag. Afterwards, in the VM:
   `cd ~/uavrt-rig/repos/uavrt_sim && L=$(readlink -f ~/uavrt-rig/logs/latest) && .venv/bin/python -m uavrt_sim.sitl check $L/injector --controller-log $L/controller.log --detector-dir $(ls -1d ~/uavrt-rig/Logs/Logs-Detectors-* | tail -1)`.
4. Your VM session: with your OK I stopped PX4, the controller and the Gazebo server in your
   tmux session `uavrt` (PX4 with its `shutdown` command) at about 21:20 local time on
   2026-12-08, and left them off. TagTracker on the Mac was left alone; it connected to my PX4
   during the runs, as it does to the rig.
5. VM disk: `~/uavrt-w31` (1.3 MB: the go/no-go logs and every run's logs) and task w1-6's
   `~/uavrt-w16` (251 MB) can go once the pull request to Don is merged. 16 GB free now.
6. Merge the two pull requests (uavrt_sim and hub) when the coordinator is satisfied.
