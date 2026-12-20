# Interface contract

The rules every part of `uavrt_sim` follows where it meets another part: units, frames,
signs, function signatures and file formats. Tasks build their own module to this contract
without seeing anyone else's code, so a disagreement here becomes a bug at integration.

**Since 2026-12-15 the propagation model is a separate package, rf_prop**
(github.com/dynamic-and-active-systems-lab/rf_prop, public), with its own contract in its
`docs/INTERFACES.md`. That contract governs frames, the link, terrain, antennas, site files,
signal files and the viewer; this one governs uavrt_sim's own parts (the tag scenario format,
tag signals, the SITL injector and its files, validation) and how uavrt_sim uses rf_prop
(section 12). rf_prop's words: the **transmitter** is the tag, the **platform** is the drone, the
**receiver** is the drone's radio.

**Owner:** the coordinator. Tasks read it and do not edit it. A task that thinks something
here is wrong or missing says so under "For the coordinator" in its report and works around it
until the coordinator answers. The function signatures are also enforced by `tests/test_contract.py`,
which every task must keep passing.

Started 2026-12-05. The design behind it is `DESIGN.md`.

---

## 1. Units and names

Every numeric argument, field and file key carries its unit as a suffix. A name with no suffix
is dimensionless. This is the rule that prevents most integration bugs, so it has no exceptions.

| Suffix | Unit | Notes |
|---|---|---|
| `_m` | meters | Never kilometers, even where a model's own code wants km. Convert inside the wrapper. |
| `_deg` | degrees | Never radians in an interface. Convert inside the function. |
| `_hz` | hertz | 150 MHz is `150e6`, never `150`. |
| `_s` | seconds | |
| `_db` | decibels, a ratio | Losses are positive. A loss of 100 dB means the signal is 100 dB weaker. |
| `_dbi` | decibels relative to an isotropic antenna | Antenna gain. Never dBd. |
| `_dbm` | decibels relative to 1 milliwatt | Powers. Never dBW. |
| `_dbm_per_hz` | dBm in 1 Hz of bandwidth | Noise density. |
| `_pct` | percent, 0 to 100 | Never a 0-to-1 fraction. |
| `_iq2_per_hz` | receiver digital units: IQ sample units squared per hertz | Raw detector noise levels, before conversion to dBm/Hz. |
| `_iq2` | receiver digital units: IQ sample units squared | A power in receiver units (task w3-1). |
| `_rad` | radians | Only for the phase of a complex signal (`carrier_phase_rad`); angles in space stay in degrees. |
| `_s_per_m` | siemens per meter | Ground conductivity. |
| `_m_per_s`, `_m_per_s2`, `_deg_per_s` | meters per second, per second squared; degrees per second | Speeds, accelerations, turn rates (added 2026-12-18, task w5-2). |

Heights add a reference before the unit: `_amsl_m` (above mean sea level), `_agl_m` (above
ground level) or `_above_takeoff_m` (above the take-off point, as flight logs record it). A bare `height_m` is allowed only where the reference is defined right beside it
(clutter height, for example, is always above ground).

## 2. Frames, positions and angles

rf_prop's contract, section 2. Unchanged by the split.

## 3. Quantities and how they combine

rf_prop's contract, section 3, with the tag as the transmitter:

```
received_power_dbm = eirp_dbm - polarization_loss_db - link_loss_db - tag_cover_loss_db - cable_loss_db
```

rf_prop names the cover term `LinkResult.tx_cover_loss_db`; uavrt_sim's files keep the column
name `tag_cover_loss_db` (section 6).

## 4. Arrays, errors and logging

rf_prop's contract, section 4.

## 5. Modules and owners

The signatures in each module are part of this contract; `tests/test_contract.py` checks them,
and also checks the parts of rf_prop that uavrt_sim relies on.

| Module | Owner | Status |
|---|---|---|
| `models/scenario.py` | coordinator | done: UAV-RT scenario files on top of rf_prop's (section 7) |
| `models/link_fields.py` | coordinator | done: uavrt_sim's column names for rf_prop's `LinkResult` fields (section 6) |
| `models/tag_signal.py` | task w3-1 | done: pulse times, envelope, the tag's IQ and receiver noise as IQ, shared with the fast simulator; signatures below |
| `sitl/` | task w3-1 | done: the SITL injector (section 7, "HF+ IQ stream", "Truth log", "Detection events") |
| `cli.py` | coordinator | done: `uavrt-sim`, rf_prop's commands with UAV-RT's scenario loader |
| `fast/` | task w5-1 (core: detection, chain, replay drone, logs, `uavrt-sim fast`), task w5-2 (kinematic drone, algorithm interface, batch runner, short misses) | done (2026-12-18, section 13) |

The propagation modules (geometry, terrain, two-ray, terrain model, antennas, blend, cover, rng,
link), maps, the signal file format and the viewer moved to rf_prop with their history; import
them from `rf_prop` (`from rf_prop import geometry, link`).

### `models/tag_signal.py` (task w3-1)

Times are seconds on the caller's axis. Random generators come from `rng.stream` with the names
in section 8.

```python
true_interval_s(timing: TimingSpec) -> float                    # interval_s + interval_error_s
tag_phases_s(tags: Sequence[TagSpec], rng) -> np.ndarray         # stream "tag_phase", one draw per tag
class PulseTrain(timing: TimingSpec, phase_s: float, timing_rng, phase_rng)  # "tag_timing", "carrier_phase"
    .peek() -> Pulse; .next() -> Pulse; .until(end_s: float) -> list[Pulse]
Pulse(index: int, start_s: float, carrier_phase_rad: float)      # frozen dataclass
pulse_envelope(t_s, width_s: float, rise_s: float = 0.0) -> np.ndarray
pulse_iq(t_s, pulse: PulseSpec, stream_offset_hz: float, power_iq2: float, carrier_phase_rad: float) -> np.ndarray
noise_iq(n_samples: int, noise_iq2_per_hz: float, sample_rate_hz: float, rng) -> np.ndarray  # complex64, stream "noise"
dbm_to_iq2(power_dbm, scale_db: float) -> np.ndarray             # 10^((power_dbm + scale_db) / 10)
```

## 6. The link module

rf_prop's contract, section 6, with its nine rules. Call it as
`rf_prop.link.Link(scenario).received_power(tag, drone, attitude)`: a UAV-RT `ScenarioSpec`,
`TagSpec` and `ReceiverSpec` are subclasses of rf_prop's, so rf_prop takes them directly. Five
`LinkResult` fields were renamed in rf_prop; uavrt_sim's files (validation predictions, truth
log) keep their old column names, mapped by `models/link_fields.py`:

| uavrt_sim column | rf_prop `LinkResult` field |
|---|---|
| `elevation_at_drone_deg` | `elevation_at_rx_deg` |
| `azimuth_drone_to_tag_deg` | `azimuth_rx_to_tx_deg` |
| `tag_ground_amsl_m` | `tx_ground_amsl_m` |
| `rx_height_above_tag_ground_m` | `rx_height_above_tx_ground_m` |
| `tag_cover_loss_db` | `tx_cover_loss_db` |

## 7. File formats

### Scenario and site files

YAML. Site files are rf_prop's, unchanged (its contract, section 7). A UAV-RT scenario file is
an rf_prop scenario with three differences, all handled by `models/scenario.py`'s
`load_scenario`, which rejects unknown keys as rf_prop does:

- the transmitters are a list called `tags`, and each may carry `pulse` and `timing` (below);
- the receiver may carry `tuned_frequency_hz` (below);
- the antenna's drop below the drone is `height_below_drone_m` (rf_prop: `height_below_platform_m`).

It returns `ScenarioSpec` (with `.tags`, the same as `.transmitters`), `TagSpec` and
`ReceiverSpec`, subclasses of rf_prop's. `scenarios/example-ponui.yaml` shows every key.

**Large data** lives in rf_prop's data folder: `$RF_PROP_DATA`, else `$UAVRT_SIM_DATA`, else
`~/rf_prop_data` unless only `~/uavrt_sim_data` exists, so existing setups keep working.

**Pulses and timing** (only tools that make pulses read these; a scenario for maps can leave them
out). `frequency_hz` is the tag's stamped (nominal) frequency.

```yaml
pulse:  {width_s: 0.017, rise_s: 0.001, frequency_offset_hz: 600}
timing: {interval_s: 2.0, interval_error_s: 0.003, jitter: {type: uniform, low_s: 0, high_s: 0.12}}
```

- `pulse.width_s`: from the start of the rise to the end of the fall. `rise_s`: each
  raised-cosine edge, inside the width, at most half of it; 0 (the default) is rectangular.
  `frequency_offset_hz`: the true carrier minus the stamped frequency (default 0).
- `timing.interval_s`: the stamped interval, start to start. `interval_error_s`: the true interval
  minus the stamped one, fixed for the tag (default 0). `jitter`: a further delay for each pulse,
  uniform between `low_s` and `high_s`, drawn independently per pulse from stream `tag_timing`
  (only `uniform` is defined). Two-rate and mortality-mode tags are not defined yet.
- `receiver.tuned_frequency_hz` (optional): what the receiver is tuned to, used only when the
  operator's start of detection has not been seen ("HF+ IQ stream" below). Left out, the first
  tag's stamped frequency, which is how the operator tunes.

The `fading` section is carried through unread for now; phase 3 defines its keys here first.

### Antenna pattern CSV, signal volume and section files

rf_prop's contract, section 7. The signal file format is unchanged (schema version 1), so files
made before the split still open.

### HF+ IQ stream (SITL injector)

What `MavlinkTagController2` expects from a program that replaces Don's `iq_simulator.py` under
`--simulator external`. Every rule comes from the code, with file and line, in
`docs/reports/w1-6-external-source-pr.md`.

- **Socket:** a ZeroMQ publisher that **binds** `tcp://127.0.0.1:5555`; the decimator connects.
- **Packet:** Don's 40-byte little-endian header (`shared/tagtracker_wireformat/zmq_iq_packet.h`:
  magic `0x5a514941`, version 1, sequence, timestamp in microseconds, sample rate, sample count,
  payload bytes, flags) then interleaved float32 I and Q. Take the layout from that header, not
  from this summary. Packet size is free; Don's simulator sends 4,096 samples.
- **Rate and pacing:** 768,000 samples per second, paced by the wall clock, never by PX4's clock.
  The sequence number rises by exactly one per packet; a jump is read as lost samples. The
  decimator times every frame from its own sample count, so pacing is what keeps a pulse's
  stream time near the wall-clock time at which the controller attaches the drone's position.
- **Frequency:** the decimator runs with no shift in simulator mode, so a tag appears at (true
  carrier − tuned frequency) hertz in the stream, and must lie within about ±1.7 kHz of zero to
  pass its filters (their −5 dB point, by task w3-1's model of the three filters: −3.45 dB at
  1,648 Hz, −5.0 dB at 1,700 Hz; near the edge they cut tag and noise alike, so the SNR barely
  changes). The injector refuses an offset beyond 1.7 kHz. The true carrier is the scenario's `frequency_hz + pulse.frequency_offset_hz`.
  The **tuned frequency** comes from the operator's start of detection as seen on the injector's
  own PX4 MAVLink stream; until one is seen, from `receiver.tuned_frequency_hz`. The scenario is
  the truth about the tag; what the operator uploaded is only logged (DESIGN.md section 2,
  decision 5).
- **One tag.** The controller serves one tag on this path (UDP ports 10000 and 10001); the
  injector refuses a scenario with more than one.
- **Pose:** from a separate PX4 MAVLink stream (position and attitude, about 50 Hz), not the
  controller's link on UDP 14540. Each pulse uses the latest pose received.
- **Seeing the operator's commands (decided 2026-12-12).** PX4 forwards messages addressed to
  the controller only to links where it has seen the controller's component, so the injector
  listens on its own stream (UDP 14591) as component 191, the controller's. It sends nothing as
  that component except replies to PX4's pings, which PX4 consumes; the controller was
  unaffected in every run of task w3-1. Simulation only: the injector must never be pointed at a
  real vehicle (a check that refuses unless PX4 is the simulator is a follow-up). Its option
  `--component-id` switches this off.
- **Receiver scale:** dBm at the receiver input to IQ units squared, `IQ2_DB_ABOVE_DBM = 24.1`
  in `uavrt_sim/sitl/hfplus.py`, from the hub's HF+ bench calibration of 2026-11-18. It holds on
  the 768,000 samples/s stream because the decimator's filters have unity gain at zero frequency.

### Truth log

CSV, one row per pulse the simulator sends, heard or not, written by the SITL injector now and by
the fast simulator later. It is what detection, search and estimation are scored against. First,
comment lines starting `#`: `tool` (`sitl` or `fast`), `scenario` (its name), `seed`,
`code_version` (git commit), `created_utc`, then any further `#` lines the tool needs (the
injector adds its mode, the IQ scale, the sample rate, the packet size and how its two clock
columns are made); readers skip comment lines they do not know. The scenario and site files used
are copied beside it.
Then one header row and these columns, in order:

| Column | Meaning |
|---|---|
| `tag_id` | the scenario's tag id |
| `pulse_index` | counts from 0 per tag at each start of detection, including the start the injector assumes from the scenario when it begins; a pulse due before the first pose is neither sent nor logged, and the log says how many |
| `emit_wall_unix_s` | wall-clock time of the pulse's start |
| `emit_px4_boot_s` | PX4's time since boot at the same moment, from the latest pose; empty in the fast simulator |
| `emit_stream_s` | the pulse's start in samples since the stream began, over 768,000; empty in the fast simulator |
| `drone_lat_deg`, `drone_lon_deg`, `drone_amsl_m` | the pose used |
| `roll_deg`, `pitch_deg`, `yaw_deg` | the attitude used (section 2) |
| `pose_age_s` | wall time from receiving that pose to the pulse's start |
| `tag_carrier_hz`, `tuned_frequency_hz`, `stream_offset_hz` | true carrier, tuning in effect, and their difference |
| `slant_range_m`, `elevation_at_drone_deg` | from `LinkResult` |
| `near_loss_db`, `far_loss_db`, `blend_weight`, `rx_gain_direct_dbi`, `polarization_loss_db`, `tag_cover_loss_db`, `cable_loss_db` | from `LinkResult` |
| `shadowing_db`, `fading_db` | rf_prop's (its contract, section 13); 0 when the scenario's fading is off |
| `received_power_dbm` | at the receiver input, after shadowing and fading, before the pulse's level jitter |
| `noise_dbm_per_hz` | the noise density put into the samples |

The fast simulator adds, after these, `direction_db` (the tag's direction term, section 13; 0 without
one), `level_jitter_db` (this pulse's draw, section 13),
`p_over_n0_db_hz` (the pulse's power over the noise density, with the jitter), `reported` (1 if
it reached the ground station's log, else 0), `reported_snr_db` (the detector's SNR when it was
reported or lost; empty otherwise) and `report_lost` (1 if the detector sent it and the radio link
lost it). The SITL
injector leaves them out; readers find columns by name.

### Detection events (SITL injector)

JSON Lines beside the truth log, one object per start or stop of detection the injector sees or
assumes: `wall_unix_s`, `event` (`start` or `stop`), `source` (`mavlink` when read off the PX4
stream, `scenario` when assumed from the scenario), `tuned_frequency_hz`, and `uploaded_tags`, the
tags as the operator sent them (the operator's belief, not the truth), in a form the task
documents in its report.

### Pulse logs

Output pulse logs use TagTracker's CSV format exactly, as described in the hub's
`docs/SOFTWARE_CONTEXT.md` section 9, so existing tools read them. Section 13 says how the fast
simulator fills each column.

## 8. Random numbers

Every random draw comes from `rng.stream(seed, name)` with the scenario's seed. Names in use:

| Name | Used for |
|---|---|
| `noise` | Receiver noise samples |
| `shadowing` | Slow, position-correlated variation |
| `fast_fading` | Rician fading |
| `tag_timing` | Per-pulse jitter, drift, rate switching |
| `tag_phase` | Each tag's random starting point in its cycle |
| `carrier_phase` | Each pulse's carrier phase |
| `tag_level` | Each pulse's level jitter (section 13) |
| `detection/<tag id>` | The fast simulator's detection model, per tag: group phases, found or not, confirmed or not, reported-SNR errors, false reports |
| `report_link/<tag id>` | Which reports are lost on the radio link to the ground station (section 13) |
| `tag_direction/<tag id>` | The shape of the tag's direction term, drawn once per tag (section 13) |
| `drone` | The fast simulator's drone model, if it draws anything (w5-2) |

`shadowing` and `fast_fading` are rf_prop's (its section 13). Add a name here before using it.
Per-tag, per-pulse draws in the fast simulator use one stream per tag, named
`"<name>/<tag id>"` (`tag_timing/kiwi-1`), so adding a tag never changes another tag's
draws (gap 9). Draws made once per tag (`tag_phase`) still come from the shared stream in the
scenario's tag order.

## 9. Known gaps in this contract

These are open. A task that runs into one says so in its report rather than deciding it.

1, 2. Moved to rf_prop's contract (section 9, gaps 1 and 2).
3. **Drone height in real pulse logs** is relative to the take-off point. Decided 2026-12-06 for
   comparisons with the simulator: drone height above sea level = the elevation model's ground at
   the take-off point (the same model the simulation uses) + the antenna's height on the landed
   drone + `drone_above_takeoff_m`. That keeps drone and terrain on one datum and avoids the GPS's
   absolute height error (4.7 to 6.5 m at Graythwaite, task w1-5). Closed.
4 to 7. Moved to rf_prop's contract (section 9, gaps 4 to 7).
8. **The decimator's clock lag** (task w3-1). The decimator reads the wall clock once, when its
   first output frame (1,023 samples, 0.266 s) is complete, and counts samples from there
   (`decimator/src/main.cpp:312-315` in MavlinkTagController2). Every pulse time downstream,
   and the drone position the controller attaches, is about 0.25 s late, on the real HF+ chain
   as well (plus any USB delay): about 1.3 m at 5 m/s. The Python detector also reports the
   start of the segment it searched, up to one pulse interval before the pulse. Not checked on
   hardware. Comparisons of simulated and real pulse logs, and the tag estimator, must allow
   for both; the truth log's own times are exact.
9. **Random streams for several tags.** Decided 2026-12-18 for the fast simulator: one stream
   per tag for per-pulse draws (section 8). The SITL injector still uses the shared streams with
   one tag; it moves to the per-tag names the next time a task changes `sitl/`, and says that its
   draws change. Closed for the fast simulator.
10. **A take-off point.** Decided 2026-12-18: the scenario key `takeoff: {lat_deg, lon_deg}`,
    default the site's reference point. The SITL run still sets PX4's home to the site's
    reference point; using `takeoff` there is for the next task that changes `sitl/`.
11. **The frequency the detector reports** is the tag's channel center plus its measured offset
    (`CommandHandler.cpp:185`), not the radio center. They were equal in every run so far; a
    ground station that sets them differently would shift reported frequencies by the difference.
12. **One noise floor per receiver.** The fast simulator uses `noise_floor_dbm_per_hz` for every
    tag, but the Cumbria channelizer's noise was up to 2.5 dB lower toward the channel's edges
    (w4-2 item 6), so a tag near the edge reports up to 2.7 dB less SNR in simulation than in the
    field (w5-1). The likely fix is the channel filter's shape as a receiver property (DESIGN.md
    section 11). Open.
13. **pulse_detector's pulse log.** TagTracker writes pulse_detector's reports in its own
    23-field record, not the 20 columns of section 7; the fast simulator writes the 20 columns for
    both detectors (w5-1 item 7). Open until a pulse_detector log is needed.
14. **Constants in code.** The GPS antenna's 0.3 m on the landed drone (gap 3) and the noise
    calibration per receiver type (Airspy Mini 59.81 dB, measured; HF+ 95.51 dB, unchecked) are in
    `uavrt_sim/fast/logs.py`, not in scenario or site files. Open.

## 10. Dependencies

rf_prop, pinned (section 12), brings numpy, pyyaml, pyproj, rasterio, xarray, Py1812, plotly and
matplotlib. Allowed for everyone: `numpy`, `pyyaml`, `pytest`. A task may add only the packages its brief
pre-approves, and lists them in its report so the coordinator adds them to `pyproject.toml`. Any
other package: ask first.

## 11. Tests

- Each module's tests live in `tests/test_<module>.py`, written by the module's owner.
- Tests that need the internet are marked `@pytest.mark.network`. Tests against published
  reference data are marked `@pytest.mark.reference`.
- Reference data goes in `tests/data/<module>/`, with a `SOURCE.md` saying where it came from,
  its license, and the date it was downloaded.
- `python -m pytest -m "not network"` must pass offline, on a fresh checkout, at all times.

## 12. rf_prop

uavrt_sim depends on rf_prop through `pyproject.toml`, pinned to a release tag or a commit on
rf_prop's `main` (now the tag `v0.4.0`). rf_prop has its own coordinator since 2026-12-18. Rules:

- **Only the coordinator changes the pin,** after running this repository's tests and rerunning
  the validation report (`validation/cumbria/report/build_report.py --rerun`), saying whether any
  prediction changed, by how much and why.
- **A change uavrt_sim needs in rf_prop** goes to rf_prop's coordinator first, through Michael, as
  a self-contained note; a task here says so under "For the coordinator".
- **Working on both at once:** `pip install -e ~/Developer/rf_prop` after installing uavrt_sim
  uses a local checkout instead of the pin. Say so in a report if results depend on it.
- **Access:** rf_prop is public, so pip installs it from GitHub with no credentials, on the Mac,
  in the VM and in the tests on GitHub.

## 13. The fast simulator

Added 2026-12-18 (DESIGN.md section 5). It turns a scenario and a drone's path into the pulses the
drone would have heard, with no flight controller, radio or detector, writing a truth log and a
TagTracker pulse log. It lives in `uavrt_sim/fast/` and imports rf_prop and `models/`; it has no
copy of any model.

### The chain, per pulse

For each tag and each pulse it sends (`models/tag_signal.PulseTrain`, with the tag's `timing`):

1. **The drone's pose at the pulse's start**, from the drone source (below).
2. **The link:** `rf_prop.link.Link(scenario).faded_power(tag, drone, attitude)` gives
   `received_power_dbm` with shadowing and fading from the scenario's `fading` section (off: both
   0). The same `Link` serves the whole run.
3. **The tag's direction term** (below), when the tag has one, added to the received power.
4. **The pulse's level jitter:** a normal draw in dB with standard deviation
   `pulse.level_jitter_db`, from stream `tag_level/<tag id>`, added to the received power. It
   stands for what the tag and its antenna do from pulse to pulse (task w4-2, item 4: about 1.4 dB
   at Cumbria). It is not drawn when the standard deviation is 0.
5. **P/N0** in dB-Hz: the pulse's power with the direction term and the jitter, minus `receiver.noise_floor_dbm_per_hz`.
6. **The detection model** (below) decides which pulses are reported and with what SNR.

Fitted values the scenario should use for Cumbria (not defaults; a scenario sets them): w4-1's
`fading` block (`validation/cumbria/fading_fit/fading.yaml`, which already assumes 1.7 dB of
pulse-to-pulse scatter on top of fading) and `level_jitter_db: 1.4`; the detection model supplies
the other 1.0 dB (w4-2's report, "For the coordinator" item 2). Do not add a further 1.7 dB.

### Where the results can be trusted

rf_prop's contract (section 9, gap 8, recorded 2026-12-18) validates its model to 500 m of ground
distance from the tag: there the median matches the field to about 2 dB with the drone 30 to 120 m
up. Beyond 500 m it predicts too little signal (9 to 10 dB for Cumbria tag A at 0.5 to 1 km, more
at 2 km) and falls off too steeply, though the direction of increasing signal is right. So in the
fast simulator, beyond 500 m:

- path planning, which needs only the direction toward stronger signal, can be tested;
- pulses heard, detection ranges, and any estimate of range or tag power are **pessimistic and
  unvalidated**, and a report or result that uses them says so.

To bracket a far-range result, run the same scenario a second time with `propagation.blend_start_m`
and `blend_end_m` set beyond the site (thousands of meters): rf_prop then uses two-ray alone, which
was within about 3 dB for tag A at 0.5 to 1 km but has no terrain. The two runs bound the answer;
neither is validated. rf_prop's coordinator will say before the far model changes.

### The tag's direction term

A tag's own direction-dependent loss: its antenna's orientation and what lies next to it, which
the link model does not see. Cumbria tag B showed about 10 dB, repeating from flight to flight, at
elevations above 60 degrees (rf_prop task rp2-1, step 5), and rf_prop's coordinator asked
(2026-12-19) that the simulated tags carry one. Scenario key `direction: {peak_to_peak_db,
above_elevation_deg}` on a tag (default: none):

- In dB, a function of the azimuth from the tag to the drone:
  `a1 cos(az - phi1) + a2 cos(2 (az - phi2))`, with phi1 and phi2 uniform on 0 to 360 degrees and
  `a2 / a1` uniform on 0 to 1, drawn once per tag from stream `tag_direction/<tag id>`, then scaled
  so that its range over azimuth is exactly `peak_to_peak_db` and shifted so that its median over
  azimuth is 0 (the per-tag offsets of the validation stay valid).
- It applies where the drone's elevation above the tag's horizon is at least
  `above_elevation_deg`, and is 0 below (0 applies it everywhere).
- It is added to the received power before the level jitter, logged in the truth log as
  `direction_db`, and is the same for every pulse from the same direction (no time variation).
- It is a gain: positive means stronger signal (unlike the contract's losses, which are positive
  when the signal is weaker).

Not known: how the term varies between tags. Tag A showed no term the data could fit (too few
directions). Sweep `peak_to_peak_db` (0 to about 10 dB) rather than choosing one value.

### The detection model (`fast/detection.py`)

Measured, not guessed: the tables are those of task w4-2 in `validation/detection/<model>/`, read
at run time, never copied into code. The scenario chooses with `receiver.detector: {model,
setting}`; `setting` names a folder there (for example `uavrt_detection/cumbria_tag_a`); an unknown
one is an error that lists the folders. A tag may name its own `detector_setting` (one detector
runs per tag, and the Cumbria settings differ by the tag's frequency offset). How each detector's groups work is in w4-2's report, "For
the coordinator" item 1, and in `validation/detection/<model>/README.md`, which are the
specification:

- **uavrt_detection** decides on segments of three pulse intervals; a segment is found with the
  measured chance at the linear mean of its pulses' P/N0, by mode (search after a miss, otherwise
  the other rows). A found segment after a found one is confirmed with the measured steady share at
  that level (`validation/detection/uavrt_detection/grouping/confirmation_steady.csv`, from w4-2's
  Cumbria-setting runs: 97.1% below 26 dB-Hz, 99.94% to 29, 99.97% above), and never after a miss; a
  confirmed segment reports its pulses, none twice. Decided 2026-12-18 after w5-2: the pooled 97.9%
  of w4-2's mixed-level runs gave 8 double and 22 triple misses in the replay where Cumbria had 1
  and 1, and failed the steady-level curves; the field shows about 99.9%.
- **pulse_detector** decides once per fold of K pulse intervals; one report per fold, stamped
  with the fold's start.
- **Reports lost on the way to the ground station:** after the detection model, each report is
  dropped with probability `receiver.report_loss_fraction` (default 0; Cumbria measured 8 in about
  5,000, w5-1), from stream `report_link/<tag id>`. Dropped reports stay in the truth log, with
  `reported` 0 and `report_lost` 1. A lost pulse_detector report takes its fold's pulses with it.
- **Reported SNR** = P/N0 minus the setting's offset (by pulse width, from `reported.csv`) plus a
  normal error with the measured spread at that level. **False reports** come at the measured
  rate, as a Poisson process.
- All its draws come from stream `detection/<tag id>`, in time order (per-tag rule, section 8). The detector is configured with the
  tag's true interval and width; testing a wrong operator setting (DESIGN.md decision 5) is later.

A per-pulse curve alone is not the model: the grouping is what makes faded pulses come out right
(w4-2, item 3).

### The drone

Two sources, one interface (`pose_at(t_s) -> (GeoPoint of the drone, Attitude)`):

- **Replay** (task w5-1): a pose table, CSV with `#` comment lines (`start_utc`, `source`), then
  `time_s, drone_lat_deg, drone_lon_deg, drone_amsl_m, roll_deg, pitch_deg, yaw_deg`, `time_s` from
  the start. Interpolated linearly between rows (yaw on the circle); a pulse outside the table's
  time span is not simulated and the run says how many. An optional `# max_gap_s` comment (added
  2026-12-18, w5-1) makes the time inside any longer gap between rows count as outside the table.
  For real flights, heights follow gap 3.
- **Kinematic** (task w5-2, `fast/kinematic.py`): a point mass in the take-off point's
  east-north plane, holding height above take-off as PX4 does, commanded by `GoTo(lat_deg,
  lon_deg, above_takeoff_m or amsl_m, speed_m_per_s, yaw_deg)`, `Hold(yaw_deg)`,
  `Velocity(east_m_per_s, north_m_per_s, up_m_per_s, yaw_deg)` and `End()`, within `Limits` whose
  defaults are PX4 v1.14.3's multicopter mission parameters, and never below 10 m above the ground
  under it (the simulator's own floor). Roll and pitch follow from its acceleration. It draws no
  random numbers. Its poses (10 a second by default) are rounded as the pose table holds them
  before the chain sees them, and written as the run's pose table, so the run folder replays it
  exactly. A run folder steps the chain once per pose-table row.

### The search algorithm (`fast/sim.py`)

An object with `step(update) -> command or None` (optional `name`, `version`, `settings`,
`summary()`), driven by `fly(scenario, algorithm, out_dir, duration_s, step_s)` or by `Sim` step by
step. An Update holds `t_s`, `state` (time, position, heights above sea level, take-off and ground,
velocity, attitude, `at_target`) and `reports`: the pulse-log records that reached the ground
station during the step (pulse time, tag id and number, frequency, SNR, noise density, the drone's
pose) with `received_s`. It never sees the truth log. A report arrives once its segment is decided:
1.55 s after the pulse's start at the median in w5-2's test (5 to 95%: 0.01 to 3.10 s); the real
detector's delay is not measured. The run folder adds `commands.csv` (one row each time the command
changes) and run.json's `algorithm` block (spec, name, version, settings, summary, the source
file's SHA-256) and `drone` block (limits, rates, `below_min_agl_s`).

### Sweeps (`fast/sweep.py`, `uavrt-sim fast sweep`)

A sweep file has `name`, `scenario`, optional `set` (fixed changes to the scenario), `algorithm:
{class: module:Class, settings}` or `poses`, `flight: {duration_s, step_s, pose_rate_hz, limits}`,
`vary` (dotted paths into the scenario, with `tags[i]` or `tags[<id>]`, or
`algorithm.settings.<key>`, each a list of values or `{from, to, count}`), `seeds` (a count or a
list) and optional `processes`. Trials run over every combination in file order, seeds varying
fastest. The sweep folder holds a copy of the sweep file, `index.csv` (each trial's values, seed
and counts, and the algorithm's summary) and `trials/tNNNNN/`, a run folder plus `trial.json`.
Finished trials are skipped on a rerun. `uavrt-sim fast verify FOLDER [--random N]` reruns run
folders from themselves and compares every file but the `created_utc` lines. The full text is
`sweep.py`'s docstring.

### Outputs of one run

A run folder (default `data_dir()/runs/<scenario name>/<UTC time>/`, or one given) holding:

- copies of the scenario and site files and the pose table, and `run.json`: tool `fast`, seed,
  code version, rf_prop version, detector model and setting, `confirm_share` ("steady by level"
  or a number), `report_loss_fraction`, the tag id map (below), counts (pulses sent, simulated,
  out of the pose table, detected, reported, lost on the link, false reports), and for a flown run
  the `algorithm` and `drone` blocks;
- `truth.csv`: section 7's truth log with `tool` `fast`, `emit_px4_boot_s` and `emit_stream_s`
  empty, `pose_age_s` 0, `emit_wall_unix_s` = the pose table's `start_utc` plus the pulse's time,
  and the fast simulator's added columns;
- `Pulse-<start time>.csv`: TagTracker's 20-column pulse log (section 7, "Pulse logs"), confirmed
  pulses only, in time order, false reports included. TagTracker's `tag_id` is a number: tags are
  numbered 1, 2, ... in the scenario's order unless the task finds a better rule, and `run.json`
  records the map. `altitude_rel` inverts gap 3, so reading the log back gives the same heights.
  Where the model has no value for a column (`stft_score`, say), the task chooses one that the
  hub's readers accept and says which. No rotation records.

A run is reproducible from its folder alone: the same folder and code give the same files, byte
for byte except the creation time.

### What stays out

The SITL injector, rotations, the directional antenna, a wrong operator setting, receiver clock
lag (gap 8: the truth log's times are exact and the pulse log's are the pulse's start), and any
change to the link or fading, which are rf_prop's.
