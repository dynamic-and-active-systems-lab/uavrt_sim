# uavrt_sim: a radio propagation simulator for UAV-RT

**Status** (2026-12-18): phases 1 to 3 done (the fast simulator with its drone, detection model and
batch runner, tasks w5-1 and w5-2), phase 4's SITL injector built. Written 2026-12-04 and revised
2026-12-05 from a design conversation with Michael Shafer (PI); the phase table below says where
each part stands, `docs/PLAN.md` holds the details. The propagation model moved to its own
package, rf_prop, on 2026-12-15.

`uavrt_sim` generates the radio signal a drone would receive from tagged animals placed on a
real site, and feeds it into the existing UAV-RT software in place of a real receiver. Its
purpose is to give known ground truth: you place a tag, set its transmit power and the
propagation conditions, fly the simulated drone, and then check whether the detector, a path
planner or a tag estimator recovers what you set.

It is two tools built on one shared model library, so that both always use the same physics:

- The **fast simulator** is for developing search algorithms: path planning and the tag
  estimator. It has no flight controller and no receiver software. A simple drone model flies
  where the algorithm tells it, and the simulator returns the pulses that would have been heard,
  in TagTracker's pulse-log format. It runs anywhere Python runs (the Mac, a lab server, a
  cluster) and can run thousands of trials quickly.
- The **SITL injector** is for checking out the software that will actually fly those
  algorithms. It produces raw receiver samples (IQ, the complex in-phase and quadrature samples
  an SDR outputs) and feeds them through the real tool chain: PX4 SITL (the PX4 flight
  controller running in software on a computer, "software in the loop"), the onboard controller
  `MavlinkTagController2`, the pulse detector and TagTracker. It runs inside the Parallels VM
  at the speed of a real flight.

The intended workflow: develop and sweep an algorithm in the fast simulator, then run it through
the SITL injector to confirm the deployed software behaves the same way.

---

## 1. Why build it

`MavlinkTagController2` already has a simulator (`simulator/iq_simulator.py`, written by Don
Gagne). It is built for proof testing: it checks that the pipeline runs and that a pulse at a
given level is detected. It has no terrain, no realistic path loss and no fading. That is the
right scope for what Don built it for, and the wrong scope for the work below.

The long-term goal is a **tag estimator**: an algorithm that takes the drone's positions and
the tens to hundreds of pulses received during a survey, and estimates the tag's position along
with link parameters such as its transmit power and the Rician K-factor (defined in section 9).
Developing that needs a source of data where the true answers are known. Closed-loop path
planning (the drone choosing where to fly next based on what it has heard) needs the same
thing, tested through the real software.

Exact physical accuracy of every parameter matters less than it would for a coverage-prediction
tool, because the estimator is meant to estimate those parameters. What matters is that the
simulated signal behaves the way real signals do (how it changes with distance, height, terrain
and clutter, and how much it scatters), so that an estimator that works in simulation has a fair
chance of working in the field.

## 2. Decisions already made

These were settled in the design conversation. Do not reopen them without asking Michael.

1. **A separate program, plugged into the existing simulation chain.** It does not replace or
   rewrite Don's simulator or controller. The one change to Don's code is the small pull request
   in section 6.
2. **Airspy HF+ only, to start.** Michael expects to move to the HF+. The Airspy Mini path is a
   later addition, if ever. The propagation code stays separate from the HF+ output code so a
   second receiver can be added without rewriting it.
3. **Two tools, one model library** (decided 2026-12-04). The fast simulator and the SITL
   injector import the same propagation, fading, antenna, tag and receiver code; neither has its
   own copy of any model. The SITL injector runs inside the Parallels VM, beside PX4 SITL and the
   controller, started and stopped by the hub's `tools/sim_rig.sh` (the script that starts the
   whole simulated aircraft). The fast simulator does not need the VM.
4. **One scenario file describes a trial**: the site, the tags, the receiver and the random seed.
   It points to reusable site definitions rather than copying them.
5. **The scenario is the truth; the tags uploaded in TagTracker are the operator's belief.**
   They are kept separate on purpose, so a trial can test what happens when the detector's
   settings are wrong about the tag (as happened with the kiwi tags' variable delays at Ponui).
6. **Established propagation models, not a new one.** Michael is not an RF propagation expert
   and will not run a measurement campaign to validate a home-made model. Use published,
   standardized models with reference implementations.
7. **A generalized model**, for any species and site. Nothing kiwi-specific is built in; tag
   height, ground, clutter and timing are all scenario inputs.
8. **Deterministic or random, from one seed.** Every random draw comes from a seeded generator.
   The same seed reproduces a trial exactly; a new seed gives a fresh random trial.
9. **Uncertain parameters are swept, not chosen.** Where published values vary (fading
   K-factor, shadowing spread, ground constants), the scenario takes a range and a batch runner
   sweeps it. The claim becomes "the estimator works across the plausible range".
10. **The propagation model comes first** (decided 2026-12-05). Phase 1 builds the model library
    and produces signal-strength maps, with no plumbing and no dependence on Don's code or the VM.
    The tools that use the model come after it (section 12).
11. **Python with numpy**, in its own repository, `uavrt_sim`, in the
    `dynamic-and-active-systems-lab` GitHub organization, listed in the hub's `versions.yaml`.

## 3. Repository layout

The rules that let several sessions build these parts at once (units, frames, signatures, file
formats) are in `docs/INTERFACES.md`. The tasks and their status are in `docs/PLAN.md`.

**Revised 2026-12-15: the propagation physics is its own package, rf_prop.** Michael has other
work that needs the model, so the propagation code (geometry, terrain and elevation data,
two-ray, ITU-R P.1812, antennas, the blend, vegetation loss, the link), the maps, the signal file
format and the viewer moved with their history to github.com/dynamic-and-active-systems-lab/rf_prop
(public), with generic names: transmitter for the tag, platform for the drone. uavrt_sim depends
on it, pinned, and keeps the tag scenario format, tag signals, the SITL injector, the fast
simulator (to come) and validation. Fading and shadowing are physics and go into rf_prop. The
rule below still holds, with "rf_prop" for "`models/`" where the effect is propagation.

One repository, three parts:

| Part | What it is | Depends on |
|---|---|---|
| `uavrt_sim/models/` | The shared model library: scenario and site loading, geometry, path loss, fading, antenna patterns, tag waveform and timing, receiver noise, seeded random streams, the truth log. Plain numpy, no I/O to other programs. | numpy |
| `uavrt_sim/fast/` | The fast simulator: kinematic drone, detection model, pulse-log writer, batch runner, and the interface a search algorithm calls. | `models/` |
| `uavrt_sim/sitl/` | The SITL injector: MAVLink pose input, IQ generation, HF+ ZeroMQ output. | `models/`, pyzmq, pymavlink |

The rule that keeps the two tools in step: a physical effect is implemented once, in `models/`,
and both tools call it. A test runs the same scenario and flight path through both and checks
that the true received power for each pulse agrees.

## 4. How the SITL injector fits into the existing chain

```
  scenario file (truth) ──┐
                          ▼
  PX4 SITL ── MAVLink ──► uavrt_sim ── HF+ format IQ, ZeroMQ port 5555 ──┐
  (drone pose)            │                                             ▼
                          │                        airspyhf_decimator (shift 0)
                          │                                             ▼
                          │                                       pulse detector
                          │                                             ▼
                          │                              MavlinkTagController2
                          │                                             ▼
                          ▼                                         TagTracker
                   truth log (CSV)                                 (pulse logs)
```

The HF+ chain in `MavlinkTagController2` reads IQ from a ZeroMQ publisher on
`tcp://127.0.0.1:5555` (ZeroMQ is the messaging library the HF+ receiver program uses). Each
message has a 40-byte little-endian header followed by interleaved float32 I and Q samples. The
header is defined once, in `shared/tagtracker_wireformat/zmq_iq_packet.h` in that repository:
magic number `0x5a514941`, version 1, then sequence number, timestamp in microseconds, sample
rate, sample count, payload length in bytes, and flags (`0x1` marks the final chunk). Don's
`iq_simulator.py` already publishes in this format at 768,000 samples per second, so `uavrt_sim`
publishing the same thing on the same port leaves everything downstream unchanged.

In simulator mode the controller already runs the decimator with no frequency shift
(`--shift-khz 0`), because a simulated source has no DC spur to avoid. With real HF+ hardware the
receiver is tuned 10 kHz above the tag and the decimator shifts back by 10 kHz, so the receiver's
own spur at its center frequency lands 10 kHz away from the tag. `uavrt_sim` stays with the
unshifted setup until the receiver model in phase 5 adds the spur.

### Pose in

PX4 SITL can open an additional MAVLink stream (MAVLink is the drone telemetry protocol) for
`uavrt_sim` alone, so it does not disturb the controller's link on UDP port 14540. `uavrt_sim`
reads position and attitude from it at about 50 Hz.

### Clocks: a correction to what was said in conversation

PX4 SITL inside the Parallels VM runs about 16% slow against wall-clock time (recorded in the
hub's `docs/TASK_COMMS.md`). In the conversation I suggested running `uavrt_sim` on PX4's clock.
On reflection that is probably wrong, and this needs checking before the SITL injector (phase 4)
is built:

- The controller attaches to each pulse the most recent drone position it has received, at the
  moment the detector reports the pulse. That is a wall-clock moment.
- If `uavrt_sim` paces its samples at wall-clock rate and computes each pulse from the most
  recent pose it has received, both programs use the same pose for the same pulse (give or take
  the few tens of milliseconds of pipeline delay). The only effect of the slow PX4 clock is that
  the drone appears to fly 16% slower, which does not matter.
- Pacing samples on PX4's clock would instead stretch every tag's pulse interval by 16% as the
  detector sees it, which breaks the timing the detector depends on.

So: pace by wall clock, use the latest pose, and record both clocks (wall time and PX4's boot
time) in the truth log so a pulse can be matched to the PX4 flight log afterward. What has not
been checked is where the HF+ decimator gets the per-frame timestamp it hands the detector, and
whether the detector's check for stale data (which compares frame timestamps against its own
expectations) behaves when timestamps come from a synthetic source. Read the decimator before
writing the SITL injector.

**Answered 2026-12-06 (task w1-6) and settled 2026-12-08.** The decimator times every frame from
its own count of samples, anchored to its clock once at start, and the detectors compare frames
with each other, never with the wall clock. So wall-clock pacing with the sequence number rising
by one per packet is right. The rules are in `docs/INTERFACES.md` section 7, "HF+ IQ stream".
Decided with Michael on 2026-12-08:

- **Tuning.** The tag sits in the stream at (true carrier − tuned frequency). The injector reads
  the tuned frequency, and the tags as the operator uploaded them, from TagTracker's start of
  detection on its own PX4 MAVLink stream, and falls back to the scenario when it sees none. The
  scenario stays the truth about the tag; the uploaded tags are logged as the operator's belief.
  In simulator mode the controller does not tune off the tag (no 10 kHz shift); a check after
  each run compares the injector's tuning with the controller's log, so any change there shows.
- **Pose.** The second PX4 MAVLink stream above (it has roll and pitch; the controller's own
  pose feed on port 6001 does not, and updates at 5 Hz).
- **One tag** through this path, as the controller allows.
- **Don's code** needs only the `--simulator external` change from task w1-6. Its pull request
  goes to Don after the injector has run end to end through it, with one diagram showing his
  simulator's place in the chain and ours replacing it.

## 5. The fast simulator

Real-time IQ through PX4, the decimator and the detector runs at the speed of a real flight, so a
sweep of hundreds of seeds and parameter values would take days. The fast simulator skips the
flight controller, the receiver software and the detector. For each pulse it computes the
received power and noise directly from `models/` and writes a pulse log in TagTracker's CSV
format (the 20-column format described in the hub's `docs/SOFTWARE_CONTEXT.md`, section 9), so
existing tools such as `uavrt_postflight` and the field review code read it like any real
flight. It also writes the same truth log as the SITL injector.

It replaces the parts it skips with two simpler models:

- **A drone model.** A kinematic drone: a waypoint follower with speed, acceleration and climb
  limits, which the search algorithm commands directly, one step at a time. A replay of a real
  flight's telemetry is a second option ("what would this flight have heard if the tag had been
  there").
- **A detection model**, standing in for the detector: the probability that a pulse at a given
  true signal-to-noise ratio is confirmed, plus how the detector's reported SNR relates to the
  true SNR. This should be measured, not guessed. The fast simulator comes before the SITL
  injector (section 12), so start from the hub's bench threshold test of 2026-11-27
  (`hardware/noise-reduction/tests/2026-11-27-bench-leakage-threshold/`), which measured real
  detections against signal level on real hardware. A cheaper option than SITL for refining it:
  the detector reads IQ from a UDP port, and the hub's `tools/replay_iq_udp.py` already feeds
  recordings into it, so simulated IQ at the detector's sample rate can be fed the same way with
  no VM. The curve depends on the detector settings (pulse width, timing tolerances,
  false-alarm rate), so it is stored with them.

The search algorithm should talk to the fast simulator through a narrow interface (send a
waypoint or velocity, receive pulses and the drone's state) that mirrors what it will have on the
aircraft. Then moving an algorithm from the fast simulator to SITL changes the plumbing around it,
not the algorithm.

## 6. A small pull request to Don's controller (send early)

Today the controller's `--simulator` option starts `iq_simulator.py` itself, and that script
takes port 5555. The pull request adds an option to run the simulator receive path (decimator
with no shift, detectors, everything else as in simulator mode) without starting Don's
simulator, leaving the port for an external program.

What the pull request should do:

- One new option, for example `--simulator external`. The name is Don's call.
- In that mode, skip launching `iq_simulator.py` and change nothing else.
- If nothing is publishing, log clearly that the controller is waiting for an external IQ source
  on `tcp://127.0.0.1:5555`, rather than silently showing no detections.
- Keep it to one option and one branch in the launch code, so it is quick for Don to review and
  does not read as a redesign of his simulator.

Things to check while writing it: which side of the ZeroMQ connection binds the port (if
`iq_simulator.py` binds and the decimator connects, `uavrt_sim` must bind too), and what sample
rate the decimator is started with in simulator mode.

Done when: with the new option and no external publisher, the controller starts the decimator and
detectors, does not start `iq_simulator.py`, and logs that it is waiting; with Don's simulator
started by hand on the port, detection works exactly as it does today.

Don is an unpaid volunteer, and his repositories take pull requests, not direct pushes, so his
review is the step with the longest and least predictable wait. Send this pull request early,
in parallel with phase 1, even though nothing uses it until phase 4. The SITL injector can also be
built against a local branch carrying the change before he merges it.

## 7. The scenario file

One YAML file per trial. It points to a site definition, which can be shared by many scenarios.

```yaml
scenario: ponui-two-kiwi-test
seed: 12345
site: sites/ponui.yaml          # terrain area, cached elevation tiles, ground, clutter, noise
tags:
  - id: kiwi-1
    position: {lat: -36.85, lon: 175.18}   # height comes from the terrain
    height_m: 0.05                          # tag above local ground
    frequency_hz: 150.123e6
    frequency_offset_hz: 600                # error from nominal
    eirp_dbm: -20                           # effective isotropic radiated power, section 10
    polarization_loss_db: 10                # maximum, with clear line of sight
    pulse: {width_s: 0.017, rise_s: 0.001}
    timing:
      interval_s: 2.0
      interval_error_s: 0.003               # fixed manufacturing error
      jitter: {type: uniform, low_s: 0, high_s: 0.120}
receiver:
  type: hf_plus
  noise_floor_dbm_per_hz: -165
fading:
  k_factor_db: {min: 3, max: 12}            # swept by the batch runner
  shadowing_sigma_db: {min: 4, max: 8}
```

All numbers above are placeholders to show the shape, not recommended values.

Each trial's output folder gets a copy of the exact scenario and site files used, the code
version (git commit), and the seed, so any result can be regenerated.

Random numbers: give each component (noise, fading, shadowing, tag timing, tag phase) its own
random stream derived from the one seed (numpy's `SeedSequence.spawn` does this). Then adding or
changing one component does not reshuffle the draws in another, and a comparison between two
fading settings is not muddied by different noise.

## 8. Propagation

### Large-scale path loss

At 150 MHz the physics changes with distance and terrain. Up close, with a clear line of sight,
the direct path and one reflection off the ground dominate. Behind a ridge, diffraction over the
terrain takes over. At long range, standard models blend these effects statistically.

The plan uses two established models and blends them:

- **Two-ray** (the direct path plus one ground reflection) for short range. Textbook physics with
  no fitted constants. The reflection uses the Fresnel coefficient for the polarization in use and
  the ground's electrical properties (permittivity and conductivity), with defaults from ITU-R
  P.527, the ITU's standard values for ground types. Correction (2026-12-06, from task w1-2):
  for a tag within about 30 cm of the ground there are no peaks and nulls with drone height at
  any height the drone flies; the first null for a 5 cm tag at 100 m range is about 2 km up. The
  signal instead changes smoothly with the angle of the ground reflection, rising as the drone
  climbs or closes. Vertical moves still help separate transmit power from distance, through that
  angle and through the drone antenna's pattern (which has a null straight down), so the
  estimator depends on an accurate antenna model rather than on interference peaks. Polarization
  matters more than ground type: horizontal polarization runs 7 to 33 dB below free space in
  typical survey geometry, vertical within about 13 dB of it, and tags lying on the ground (as at
  Cumbria) are horizontal.
- **A terrain model for longer range**, either NTIA's ITM (the official implementation of the
  Longley-Rice model, open-source C++ from the agency that wrote it, with a point-to-point mode
  that takes a terrain profile) or ITU-R P.1812 (the ITU's model for terrain-specific paths from
  30 MHz to 6 GHz, which also takes clutter along the path). The ITU publishes MATLAB reference
  code for P.1812 and a Python port exists; I have not checked how well the port is tested.
  Section 15 recommends which to start with.

Neither terrain model was validated for a transmitter lying on the ground with the receiver a
hundred meters away; both were built and tested for paths of a few hundred meters or more and
antennas at least about a meter up. That is why two-ray covers the short range.

**The blend.** Switching between models at a fixed distance would cause a jump in signal
strength, and a path planner will exploit any jump. Instead, cross-fade in decibels over a
transition band (default 250 to 500 m, a scenario setting): inside it the loss is a weighted
average of the two models, with a weight that changes smoothly with distance so that neither the
level nor its slope jumps. The weight depends on distance only, never on anything random, so a
seeded trial still repeats exactly. Log both models' values and their difference for every
pulse: if they disagree by many decibels at the handoff, the blend hides it, and the log is how
you find out whether a result depends on where the transition band sits.

**Do not count variability twice.** ITM and P.1812 can report the loss exceeded at a chosen
percentage of locations. Call them at 50% (the median) and add shadowing separately (section 9);
otherwise their statistical variability and the simulator's shadowing both apply.

### Terrain and clutter data

Phase 1 downloads elevation for the site and caches it with the site definition. Copernicus
GLO-30 (30 m, global) is the usual choice, and is also what TagTracker and QGroundControl use, so
heights above ground match what the operator sees. Where national 1 m lidar of the bare ground
exists (England's Environment Agency, New Zealand's LINZ, the US Geological Survey's 3DEP, the last
still incomplete), it is better near the tag. Each site lists the elevation sources it has, and each
scenario (or the code running it) picks which to use and in what priority order, so a run can match
TagTracker or use the best ground available (decided 2026-12-06).

Clutter (vegetation and buildings) starts as one type and height set by hand per site, with an
optional override right at the tag, since a 10 to 30 m map pixel cannot say whether a tag is
under a tree or in a clearing. Filling clutter automatically from satellite data (ESA
WorldCover land cover at 10 m, canopy height maps from NASA's GEDI lidar, NLCD for US sites) is a
later feature; it fills the same fields, so the model does not change.

**Revised 2026-12-07, after the Graythwaite validation report.** Clutter along the path is off
by default: with a 15 m forest layer on every lidar point, P.1812 predicted 20 to 40 dB too little
signal, because the drone above mostly sees the tag over a clear path and every path then began
inside the layer. The vegetation over the tag is a loss of its own, ITU-R P.833-10's terminal in
woodland along the direct path to the drone, so it depends on the angle and saturates at a
maximum (docs/INTERFACES.md section 6, rules 3 and 9). Its values are to be fitted on the
Cumbria surveys and checked on the range line.

## 9. Fading

**Flat fading.** At 150 MHz the wavelength is 2 m, the pulses are narrowband, and the echoes
arrive within about a microsecond of each other, far shorter than anything that would distort a
pulse. So fading is one complex gain multiplying each pulse; there is no need to model individual
echoes.

**Tied to position, not time.** The fading pattern changes over about a meter of drone movement.
If it depends on position, a hovering drone sees a steady signal and a drone that returns to the
same spot sees the same value, which is what happens in the field. If it depended on time, a
planner would learn that hovering and waiting changes the signal, which is false.

Two layers, both functions of the drone's position for a given tag:

1. **Shadowing**: slow log-normal variation (normally distributed in decibels), correlated over
   tens of meters.
2. **Fast fading**: Rician. The K-factor is the ratio of power in the direct path to power in
   the scattered paths. It should come from the geometry: high with a clear line of sight,
   falling toward zero (Rayleigh fading, no direct path) when the path is blocked.

How to build a spatially correlated random field that is fast to evaluate and reproducible from a
seed (for example, a sum of sinusoids with seeded random directions and phases) is a phase 3
design task.

The weak point is choosing the K-factor and shadowing spread; published measurements vary rather
than agreeing on one value. They are swept over a range (decision 9), and the ranges and their
sources are stated in the scenario and the paper.

## 10. Antennas and the tag

### Drone antenna

Start with the PHW 150C monopole hung upside down below the drone. In phase 1 use the textbook
pattern of a half-wave dipole (decided 2026-12-06: the whip plus the outside of its coax act
roughly as one; a donut, strongest broadside, nulls off the ends of the wire, peak 2.15 dBi). In
phase 5, replace it with a pattern computed by NEC.

NEC (the Numerical Electromagnetics Code) is the standard open-source antenna simulator; `nec2c`
and the Python package PyNEC run it. Its input is a text file describing the antenna as wire
segments. A hanging monopole has no ground plane, so the outside of its coax acts as the other
half of the antenna, and the real pattern depends on the cable length and where the ferrite
chokes sit. The NEC model therefore includes the whip, the coax up to the drone and the chokes
(entered as an approximate impedance, since NEC cannot model ferrite directly). The dimensions
are recorded in Michael's main UAV-RT planning session. Check the setup against a case with a
known answer (a plain dipole) before trusting it.

The antenna also swings. Phase 5 adds a pendulum model: a rigid cable of known length hanging
from the drone, driven by the drone's acceleration from telemetry, damped by aerodynamic drag on
a thin cylinder (cable diameter known, drag coefficient about 1.2), with an optional wind setting
from the scenario. Its output is the antenna's two tilt angles, which rotate the pattern. Rotor
downwash on the upper cable is left out.

The Telonics two-element Yagi comes later. No 3D pattern exists for it; NEC could compute one from
its dimensions.

### Tag

The tag is an **isotropic radiator** (one that radiates equally in all directions, a sphere, not
a donut), described by its effective isotropic radiated power (EIRP: transmit power plus antenna gain,
which the estimator cannot separate anyway; not ERP, which is relative to a dipole and differs
by 2.15 dB). The reasons: the tag antennas are a few inches long
on a 2 m wavelength, so their real pattern is broad and smooth; the animal's body and the ground
nearby scramble it further; and the drone is always at least 10 to 20 m away, well into the far
field.

**Polarization loss.** A tag lying flat, received on a vertical monopole, loses signal. The
scenario gives a maximum loss in decibels per tag, applied in full with a clear line of sight and
shrinking toward zero as the path becomes cluttered (scattering mixes polarizations). It uses the
same line-of-sight measure that sets the K-factor, so it adds no new parameter beyond the maximum.

**Waveform.** Defined by hand, not fitted from recordings, because recorded pulses have already
been shaped by the receiver's filters and applying the HF+ filtering on top would count them
twice. A rectangular pulse with raised-cosine edges, with pulse width, rise time, frequency
offset from nominal, and frequency drift. Recordings are still the right source for the
values: pulse width, frequency offset and timing come through receiver filtering almost unchanged
(the 17 ms kiwi pulse width measured from the Ponui Day 3 recordings, for example).

**Timing**, in optional layers:

1. Nominal interval plus a fixed error from manufacturing tolerance.
2. Slow drift of the tag's clock with temperature, over minutes to hours.
3. Per-pulse jitter that does not accumulate: normal, or a custom distribution such as the kiwi
   tags' 0 to 120 ms added delay.
4. Rate states: switching between rates (normal and mortality, for example) at set times or by a
   simple random process.
5. A random starting phase per tag, from the seed, so two tags on the same rate do not line up.

The detector models only a fixed interval error and jitter (its `tipu` and `tipj` settings), so
layers 2 to 4 test what happens when real behavior falls outside its model.

## 11. Receiver and truth log

### Receiver (HF+)

In order along the signal path:

1. **Noise floor.** Fixed, set in the site or scenario, in phase 1. Later, external noise levels
   from ITU-R P.372 (the ITU's standard man-made and galactic noise levels by environment, which
   at 150 MHz often exceed the receiver's own noise), and drone noise that rises with motor
   throttle, as the hub's noise-reduction tests measured.
2. **Gain and clipping**, so very close passes saturate as the real receiver does.
3. **The DC spur**, a small tone at the tuned center frequency, only needed to test the 10 kHz
   offset logic.
4. **Receiver frequency error**, which shifts every tag by the same small amount.
5. **The channel filter's shape.** At Cumbria the channelizer's noise was 2.5 dB lower at the channel
   edges than at the center, and a tag near the edge reports less SNR than the detector decides on
   (task w4-2, item 6).

### Truth log

For every pulse emitted, whether or not anything detected it: tag id; emit time on both clocks;
true drone position and attitude; antenna tilt; distance and elevation angle to the tag; each
path-loss component (two-ray, terrain model, blend weight, the difference between the two models);
shadowing and fading values; antenna gains; polarization loss; true received power; noise level;
true SNR. This is what the detector, planner and estimator are scored against.

## 12. Phases

| Phase | Contents | Done when | State (2026-12-18) |
|---|---|---|---|
| 1 | The model library and signal-strength maps: two-ray on flat ground, then real terrain (elevation download and cache, a terrain model, the blend with two-ray), hand-set clutter, textbook monopole pattern, isotropic tag, fixed noise floor | See the task brief in section 15 | Done; now rf_prop |
| 2 | Comparison with the Cumbria flights (section 13) | Measured signal strength, after one offset per tag, follows the predicted shape with position and altitude, or the disagreement is understood and written down | Done (validation report); weak-signal and deep-fade gaps passed to rf_prop |
| 3 | Position-tied shadowing and Rician fading; the fast simulator with its drone model, its detection model and the batch runner that sweeps parameters and seeds | A sweep of a few hundred trials runs unattended and every trial regenerates exactly from its folder | Done 2026-12-18: fading fitted (w4-1), detection measured (w4-2), fast simulator built (w5-1, w5-2); 360 trials in 60 s, all rerun byte for byte |
| 4 | The SITL injector (brief in section 16). Needs the pull request in section 6, which goes to Don early, during phase 1 | The test in section 16 passes | Built (w3-1); Don's pull request #210 in review |
| 5 | Realism: NEC antenna pattern, pendulum swing with drag and wind, full timing layers, polarization loss, external and throttle-dependent noise, clipping, DC spur | Each feature can be switched off and the results return to phase 3's | Not started |
| Later | Satellite clutter data, the Yagi, possibly the Mini | | |

The model comes first because both tools are built on it, and plumbing built earlier would only
carry placeholder physics. The maps are useful on their own: a map of where a tag would be heard
from a given altitude over a site's terrain is a detection-range prediction for trip planning
(Ponui, March 2027, for example). And they can be checked against the Cumbria flights before
anything is built on top of them.

**Who does what.** Phase 1 is mostly careful wiring of published models to their reference test
cases, and suits Claude Code tasks running on the Mac, with Michael reviewing the results. The
SITL injector in phase 4 is glue code that also suits Claude Code, which can reach the VM over
ssh. The Cumbria comparison, the fading choices in phase 3 and the paper need judgment about
propagation physics, and suit a postdoc who may start in January 2027.

## 13. What a reviewer will ask, and the plan for each

The simulator will be published. Five objections an RF reviewer would likely raise, easiest
first:

1. **Variability counted twice.** Handled by calling the terrain models at their median and
   adding shadowing separately (section 8). A setting and one sentence in the paper.
2. **Verification.** Show each component reproduces its reference: ITM and P.1812 against the
   test cases NTIA and the ITU publish, two-ray against its closed-form formula, the NEC setup
   against a dipole. Automated tests; perhaps a day or two of task work.
3. **External noise.** Use ITU-R P.372 levels per site (section 11). The only work is converting
   the noise level into a level at the receiver, which depends on the antenna's efficiency.
4. **Ground at the tag.** Two-ray assumes smooth flat ground with known properties, which is a
   stretch under a tag on rough, vegetated ground, and very close to the ground a surface wave
   can also carry signal. Make ground constants and roughness scenario parameters and sweep
   them. A fuller surface-wave model exists (Norton's formulation) but implementing and checking
   it is real work; for an applied paper, sweeping and stating the limitation may be enough.
5. **Validation against measurement.** The hardest, because it needs data rather than code. See
   below.

Doppler shift and pipeline latency are both negligible at drone speeds. State that in the paper
so nobody asks.

### Validation against the Cumbria flights

Michael flew the same flight at three altitudes over two tags placed on the ground, tucked under
representative pine marten burrows on uneven ground, in Cumbria, with the slung PHW 150C monopole
and the Airspy Mini. That is a useful dataset: uneven ground tests more than two-ray, and three
altitudes give the height variation the estimator will rely on.

The approach: validate the propagation model alone, not the whole simulated chain. Compute the
simulator's predicted received power at each pulse's recorded position and compare it with the
measured signal strength. Fit one constant offset per tag, which absorbs the unknown burrow loss
and the Mini's gain. Then judge whether the simulator gets the shape right (how signal changes
with position and altitude) and whether the measured scatter falls inside the simulated fading
spread. No Mini IQ is generated; the pulse logs record the noise level of each pulse, which gives
the Mini's actual floor that day.

To check before relying on it: how precisely the tag positions were surveyed; whether the
Environment Agency's 1 m lidar covers the site; whether the Mini clipped on the closest passes
(which would flatten the peaks and look like a modeling error); and use confirmed pulses only,
given the Mini's false detections on the bench.

## 14. Open questions

1. Whether Don will take the pull request in section 6, and what he wants the option called.
2. The clock question in section 4: where the HF+ decimator's frame timestamps come from, and how
   the detector's stale-data check treats a synthetic source.
3. Which side binds the ZeroMQ port.
4. Whether the HF+ chain handles more than one tag at a time (as written, it feeds one primary and
   one secondary detector port). If not, multiple tags wait for that.
5. The antenna dimensions, from the main planning session.
6. The form of the detection model for the fast simulator, and how many SITL injector runs are needed to measure it.
7. Default ranges for K-factor, shadowing spread and ground constants: a literature search,
   probably the postdoc's first job.
8. Licensing: the other components are GPL-3.0; check that ITM's and the P.1812 port's licenses
   are compatible. Not checked.
9. Copernicus GLO-30 is a surface model: in forest it reports the canopy top, not the ground.
   That would put a tag in forest on top of the trees and count the clutter twice. A bare-earth
   source may be needed for forested sites (task w1-1 reports on this).

## 15. Phase 1 task brief: the model library and signal-strength maps

Superseded as a single task on 2026-12-05: phase 1 is split into parallel tasks in
`docs/PLAN.md`, with briefs in `docs/tasks/`. This section stays as the overall definition
of done for phase 1.

Plain Python on Michael's Mac; no VM, no PX4, no change to anyone else's code.

**Read first:** the hub's `docs/WRITING_RULES.md`, then sections 2, 3 and 7 to 11 of this
document.

**Recommendation on the terrain model:** start with ITU-R P.1812. It handles clutter along the
path, which the maps need, and a Python port of the ITU's reference code exists. Add NTIA's ITM as
a cross-check if the wrapping is quick. Before relying on the P.1812 port, run it against the
ITU's own test cases; if it fails them, switch to ITM and say so in the report.

**Build**, in `uavrt_sim/models/`:

1. Scenario and site loading (YAML, section 7): tag position, height, EIRP and frequency; site
   area, ground constants, one clutter type and height, noise floor.
2. Geometry: latitude and longitude to a local frame, distance and elevation angle, and the
   terrain profile between any drone position and the tag.
3. Elevation download and cache with the site (Copernicus GLO-30 by default; a finer national
   lidar model where one covers the site, such as England's Environment Agency 1 m data for
   Cumbria).
4. Two-ray path loss with the Fresnel reflection coefficient and ITU-R P.527 ground constants.
5. The terrain model, called at 50% location variability.
6. The blend between them (section 8), logging both models' values and their difference.
7. The textbook short-monopole pattern for the hanging drone antenna, hanging straight down; an
   isotropic tag.
8. A map generator: for one tag and one drone height (above ground or above sea level, a
   setting), a grid over the site of predicted median received power and SNR against the noise
   floor, plus a detection-range contour at a chosen SNR threshold. Output a GeoTIFF for analysis,
   a PNG, and a KMZ for Google Earth. For each grid point, keep the components (two-ray, terrain
   model, blend weight, antenna gain) so a strange value can be traced.
9. Tests: two-ray against its closed-form formula; the terrain model against its reference test
   cases; the blend producing no jump in level or slope across the transition band; geometry
   against known distances.

**Done when:** the tests pass and say which reference data each used; a Cumbria map exists for
one of the two tags, at each of the three altitudes flown, ready for the phase 2 comparison; a
Ponui map exists for a sample tag at two or three survey heights; and a short report in the repo
says what was built, what was checked and how, and what was not checked.

**Out of scope:** fading, timing, IQ generation, the fast simulator, the SITL injector, NEC.

## 16. SITL injector task brief (phase 4)

**Superseded 2026-12-08 by `docs/tasks/w3-1-sitl-injector.md`,** which builds the plumbing now,
with the current link model and no fading, rather than waiting for phase 3. The outline below is
kept for the record.

For a Claude Code session on Michael's Mac, with ssh access to the Parallels VM.

**Read first:** the hub's `docs/WRITING_RULES.md`, `docs/SOFTWARE_CONTEXT.md` (sections 5 and 7
for the HF+ chain and ports), the "Decisions already made" part of `docs/TASK_COMMS.md`, this
document, and `MavlinkTagController2/simulator/iq_simulator.py` for the exact output format.

**Prerequisites:** the model library from phases 1 and 3, and the pull request in section 6,
merged or on a local branch of `MavlinkTagController2` in the VM.

**Build**, in `uavrt_sim/sitl/`, calling `uavrt_sim/models/` for every physical quantity:

1. Pose input from a dedicated PX4 SITL MAVLink stream.
2. Per-pulse received power from the model library, using the latest pose, with the antenna
   oriented by its mount (a hanging antenna is not tilted by the drone's roll or pitch;
   `docs/INTERFACES.md` section 2).
3. IQ pulse generation (raised-cosine edges, frequency offset) and tag timing, with separate
   random streams per component. If these are not already in `models/` from the fast simulator,
   put them there, not here.
4. Complex Gaussian noise at the scenario's noise floor.
5. The HF+ output: 768,000 samples per second of float32 IQ with Don's 40-byte header, paced by
   wall clock, on port 5555.
6. The truth log, in the same format the fast simulator writes.
7. A start and stop hook in the hub's `tools/sim_rig.sh`.
8. Tests: header bytes against the C header; the same seed producing byte-identical IQ in an
   offline run, and a different seed producing different IQ; and the same scenario and flight
   path giving the same true received power per pulse here as in the fast simulator.

**Done when:** in SITL, the drone flies a straight line toward and past a scenario tag; the
detector confirms pulses whose SNR rises as the drone closes and falls as it leaves; every
confirmed pulse matches one truth-log pulse within the detector's timing tolerance; and the
offline determinism test passes. Write the report in `docs/reports/`, as every
task does.

**Out of scope:** the NEC pattern, swing, multiple tags, the Mini.
