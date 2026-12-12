# Interface contract

The rules every part of `uavrt_sim` follows where it meets another part: units, frames,
signs, function signatures and file formats. Tasks build their own module to this contract
without seeing anyone else's code, so a disagreement here becomes a bug at integration.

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

Heights add a reference before the unit: `_amsl_m` (above mean sea level), `_agl_m` (above
ground level) or `_above_takeoff_m` (above the take-off point, as flight logs record it). A bare `height_m` is allowed only where the reference is defined right beside it
(clutter height, for example, is always above ground).

## 2. Frames, positions and angles

**Horizontal position:** WGS84 latitude and longitude in degrees, north and east positive.

**Height above mean sea level** is relative to the EGM2008 geoid, which is the datum of the
default elevation data (Copernicus GLO-30). PX4 reports altitude above mean sea level too. If a
data source uses another datum (a national lidar model, for example), the terrain module
converts it and says how in its report.

**Height above ground** is measured from the ground directly below the point, from the
elevation data, unless a function says otherwise. One exception matters: in the two-ray model the
ground is a plane through the tag's ground point, tilted to the terrain's slope along the path
(section 6, rule 6), so the heights in a two-ray call are measured perpendicular to that plane, not
above the ground under the drone. The link module (section 6) does that conversion; the two-ray
module never sees terrain.

**Local frame:** east-north-up (ENU), meters, with its origin at a `GeoPoint`, normally the
site's reference point.

**Azimuth:** degrees clockwise from true north, 0 to 360.

**Elevation angle:** degrees above the observer's local horizontal, -90 to 90, along the
straight line between the points. No atmospheric refraction in interfaces; a terrain model
applies its own internally.

**Ground distance:** the geodesic on the WGS84 ellipsoid between the two points' horizontal
positions. The blend and the two-ray model both use this distance.

**Vehicle attitude** (`types.Attitude`) is PX4's: body frame forward-right-down, rotations
applied yaw then pitch then roll, yaw clockwise from true north, pitch positive nose up, roll
positive right wing down.

**Antenna frame** (`types.AntennaPattern`): +z runs along the antenna's main axis from the feed
point toward the tip of the element. theta is measured from +z, 0 to 180 degrees. phi is
measured from the antenna's +x reference direction toward +y, right-handed, 0 to 360 degrees.
For the hanging monopole, +z points down the whip and +x is the drone's forward direction
projected onto the horizontal. A hanging antenna is not tilted by the drone's roll or pitch; only
swing (a later phase) tilts it.

## 3. Quantities and how they combine

The tag is an isotropic radiator described by its **EIRP** (effective isotropic radiated power,
`eirp_dbm`): transmit power plus antenna gain. Never ERP, which is relative to a dipole and
differs by 2.15 dB.

**The quantity that gets blended** is the *link loss*: the loss from an isotropic transmitter to
the terminals of the drone's receiving antenna, including that antenna's gain. Both models
produce it:

- Two-ray, called with the drone antenna's amplitude gain: `link_loss_db = transmission_loss_db`.
  Each ray gets the antenna gain in its own direction.
- The terrain model, which only knows isotropic antennas:
  `link_loss_db = basic_loss_db - rx_gain_dbi`, with the gain taken toward the direct
  line-of-sight direction from the drone to the tag. This is an approximation (section 9).

Then:

```
received_power_dbm = eirp_dbm - polarization_loss_db - link_loss_db - tag_cover_loss_db - cable_loss_db
snr_db (in 1 Hz)   = received_power_dbm - noise_floor_dbm_per_hz
```

`tag_cover_loss_db` is the loss in the vegetation over the tag along the direct path (section 6,
rule 9); 0 for a tag in the open. Shadowing and fading (a later phase) are added to
`link_loss_db` after the blend.

## 4. Arrays, errors and logging

- Model functions accept scalars or numpy arrays and broadcast them against each other. They
  return numpy float64 arrays (0-dimensional for scalar input). Callers use `np.asarray` on the
  result if they need a plain float.
- An input that is physically impossible (negative distance, a height below zero for a tag)
  raises `ValueError` with a message naming the argument.
- An input that is possible but outside a model's validated range is **evaluated anyway and
  flagged**, never silently clamped. `TerrainLossResult.in_validity_range` is the pattern.
- No `print`. Use `logging.getLogger(__name__)`.
- No hidden state: no module-level caches that change results, no random numbers except from
  `rng.stream` (section 8).

## 5. Modules and owners

The signatures in each module's stub are part of this contract. The docstrings in the stubs give
the meaning of each argument; this section adds only what a docstring cannot hold.

| Module | Owner | Status |
|---|---|---|
| `models/types.py` | coordinator | done |
| `models/rng.py` | coordinator | done |
| `models/scenario.py` | coordinator | done |
| `models/blend.py` | coordinator | done |
| `models/geometry.py` | task w1-1 | done |
| `models/terrain.py` | task w1-1 | done |
| `models/tworay.py` | task w1-2 | done |
| `models/terrain_model.py` | task w1-3 | done |
| `models/antenna.py` | task w1-4 | stub |
| `models/link.py` | coordinator | done; real antenna patterns once task w1-4 merges |
| `models/tag_signal.py` | task w3-1 | done: pulse times, envelope, the tag's IQ and receiver noise as IQ, shared with the fast simulator; signatures below, checked by `tests/test_contract.py` |
| `sitl/` | task w3-1 | done: the SITL injector (section 7, "HF+ IQ stream", "Truth log", "Detection events") |

### `terrain.terrain_profile`

The profile runs from the tag (index 0) to the point on the ground below the drone (last index).
That order matters: the terrain model treats index 0 as the transmitter. Points are evenly
spaced: the path is cut into ceil(length / spacing_m) equal steps, so a step is never longer
than requested. A profile needs two distinct end points, so the caller must not ask for one when
the drone is straight above the tag.

### `tworay.two_ray`

Ray geometry uses the image method over a flat plane at the tag's ground height. The amplitude
gain callables take **the elevation angle of the ray's direction as seen from that antenna**:

- At the tag, the direct ray points toward the drone (positive elevation) and the reflected ray
  points toward the reflection point (negative, equal to minus the grazing angle).
- At the drone, the direct ray points back toward the tag and the reflected ray toward the
  reflection point. Both are negative when the drone is above the tag.

They return field amplitude gain (the square root of the power gain), linear. None means
isotropic. The loss can be +inf (a gain of zero on both rays, or exact cancellation); callers must
accept that rather than treat it as an error.

### `antenna.antenna_axes_enu` and `antenna.gain_toward`

`antenna_axes_enu` returns the antenna frame's x, y and z axes as the columns of a 3x3 matrix in
ENU. `gain_toward` turns an ENU direction into theta and phi with that matrix and looks up the
pattern. For a vertical hanging antenna (+z straight down), a direction at elevation `e` has
theta = 90 + e degrees: the null of a dipole is straight below the drone.

### `terrain_model.terrain_loss`

One profile per call. Pass the site's `refractivity_lapse_n_units_per_km` and
`sea_level_refractivity_n_units` from `SiteSpec`; None uses the ITU's global reference values.
Values outside the range of the ITU maps (dN 24.5 to 79.9 N-units/km, N0 294.2 to 389.2 N-units)
raise `ValueError`. Always pass `location_pct=50` from simulator code, so the model's own
location variability is not added on top of the simulator's shadowing. `notes` must record the
inputs exactly as passed to the underlying implementation (after any unit conversion), so a
strange value can be reproduced against the reference code directly.

The reference implementation refuses some inputs, and the wrapper raises `ValueError` for them
rather than altering the reference: a terminal height below 1 m, a time percentage outside 1 to
50, and a profile with fewer than 5 points. Section 6 says how the link module avoids each.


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

## 6. The link module (wave 2)

`link.received_power` is where the pieces meet: it reads the scenario, builds the terrain
profile, calls both models, converts the drone antenna's pattern into the amplitude-gain
callables for two-ray, blends, and applies EIRP, polarization loss and cable loss. It returns a
`LinkResult` with every component, for the maps and the truth log. For many evaluations at one
site, build one `link.Link(scenario)` and call its `received_power(tag, drone, attitude)`: the
elevation data is opened once. `drone` is the drone's reported position, with `amsl_m`; the
antenna sits `receiver.antenna.height_below_drone_m` below it.

Rules it follows (decided 2026-12-06, from the wave 1 reports):

1. **A tag below 1 m.** The terrain model is evaluated with the tag at 1 m, then corrected to the
   real height with the two-ray model's height gain at the same drone position and ground:
   `L_far(h_tag) = L_far(1 m) + L_tworay(h_tag) - L_tworay(1 m)`. The same approach as ITU-R
   P.1546-6 Annex 5 section 9, extended below its 1 m limit. Known limitation, to be stated in
   the paper: the two-ray model leaves out the surface wave, which holds the field up very close
   to the ground, so this probably overstates the loss of a tag a few centimeters up.
2. **Polarization at the tag** for the ground reflection comes from the tag's `polarization` in
   the scenario. Tags lying on the ground, as at Cumbria, are `horizontal`. The mismatch with the
   drone's vertical antenna is the separate `polarization_loss_max_db`. This is a simplification
   (section 9, gap 5).
3. **Clutter on the path is off by default** (decided 2026-12-07, from the validation report).
   The site's `clutter` goes on the terrain model's profile only with
   `propagation.path_clutter: true`. With it on, a 15 m forest layer at Graythwaite made P.1812
   predict 20 to 40 dB too little signal; the drone above mostly sees the tag over a clear path,
   and the cover at the tag is rule 9's. When it is on, a profile point whose height comes from a
   source with `surface: surface` (GLO-30) gets clutter height 0, because the surface already
   includes the trees and buildings (ITU-R P.1812-8 section 3.2.2).
4. **When not to call the terrain model.** Not where the blend weight is 0 (inside
   `blend_start_m`), and never with the drone straight above the tag. Where it is called, the
   profile spacing is 10 m (`link.PROFILE_SPACING_M`), whatever the elevation source, reduced if
   needed to give at least 5 points. (Until December 2026 it was the coarsest source's
   resolution, which undersampled 1 m lidar; report of task w2-1.)
5. **Infinite loss** from the two-ray model passes through as a received power of -inf dBm.
6. **The near model's ground plane follows the slope.** The plane passes through the tag's ground
   point and is tilted, along the path, to the least-squares slope of the terrain profile between
   tag and drone (a line through the tag's ground point fitted to the profile, profile spacing as
   in rule 4). Tag and drone heights and their separation are measured in that plane's frame, and
   each ray's elevation angle is converted back to a world angle for the drone antenna's gain.
   The slope used is in `notes["near_plane_slope_deg"]`, positive uphill toward the drone. Within
   1 m of straight overhead the plane is level. If the drone is still below the tilted plane (a
   ridge or hollow the fit misses), it is placed at height 0 and `notes` says so. Before
   December 2026 the plane was level, which put up to 60% of drone positions within 250 m below
   it on sloping ground at 10 m above the ground (report of task w2-1).
7. **Polarization loss** is `polarization_loss_max_db`, applied in full, until the path-dependent
   version in phase 5.
8. **Ideal patterns have exact nulls.** With the half-wave dipole hanging straight down, the gain
   straight below the drone is -inf dBi, so the received power with the drone directly over the
   tag is -inf dBm. Maps and viewers must show such points as blank, not as an error. A real
   antenna on its coax fills the null in; the NEC model (phase 5) will show how much.
9. **Cover at the tag** (decided 2026-12-07). A tag's `cover` in the scenario describes the
   vegetation over it: `canopy_height_m`, and optionally `extent_m` (how far it reaches from the
   tag; none for extensive woodland), `specific_attenuation_db_per_m` and `max_attenuation_db`.
   The loss is ITU-R P.833-10 equation (1), `A_m [1 - exp(-d gamma / A_m)]`, with d the length of
   the direct path from the tag to the drone antenna inside the cover: it leaves through the top
   after `(canopy_height_m - height_agl_m) / sin(e)` or the side after `extent_m / cos(e)`, e
   being the elevation of the drone seen from the tag. So the loss is largest at low angles and
   saturates at `A_m`. Defaults: gamma 0.04 dB/m (P.833-10 Table 1, 105.9 MHz, horizontal) and
   `A_m = 1.37 f^0.42` dB, f in MHz (P.833-10 equation (2), St. Petersburg forest-parks,
   105.9 to 2117.5 MHz). Fitted on the Cumbria surveys (task w2-6, 2026-12-07), no cover improved
   the fit or survived the test on the range line, and the defaults made it worse. So a tag gets a
   `cover` only where a measurement at that site supports one; otherwise none, and the level of
   any cover loss is treated as part of the uncertainty in the tag's EIRP. The
   loss applies to the whole received signal, both rays and both models alike
   (`models/cover.py`, `LinkResult.tag_cover_loss_db`). The older per-tag `clutter` key is read
   but used by no model.

## 7. File formats

### Scenario and site files

YAML. Loaded by `scenario.load_scenario` and `scenario.load_site`, which reject unknown keys.
`scenarios/example-ponui.yaml` and the files in `sites/` show every key. A scenario names its site
file by a path relative to itself.

**Large data lives outside the repository**, in one shared data folder: `$UAVRT_SIM_DATA` if set,
else `~/uavrt_sim_data` (`scenario.data_dir()`). Each site has `data_dir()/<site name>/`
(`SiteSpec.data_folder`) for its lidar files and cached downloads, so every checkout and worktree
uses one copy. A `file` elevation source's `path` is relative to that folder and may be a glob
pattern (`ea_lidar_dtm_1m/*.tif`), because national lidar comes as tiles. Files are taken in
order of path; files on one grid are mosaicked, the first file's posts winning where they
overlap; files off that grid are looked up in turn. Match the extension exactly (`*.tif`, not
`*.tif*`, which would also match sidecar files). A site may also give its
median refractivity from the ITU-R P.1812 maps (`refractivity:` in the site file); without it the
ITU's global reference values apply.

**Elevation data is chosen per run.** A site lists every elevation dataset available for it
(`elevation_sources`: Copernicus GLO-30, national lidar files and so on, each with its height
datum and whether it is a surface or bare-earth model) and a `default_elevation` priority order.
A scenario may choose its own order with `propagation.elevation`, and code can do the same with
`scenario.with_elevation(scenario, names)`, for example to compare GLO-30 (what TagTracker shows
the operator) against lidar. `scenario.elevation_order(scenario)` gives the order in effect. Each
point takes its height from the first chosen source that covers it, and terrain profiles record
which source each point came from.

A tag may have a `cover` (section 6, rule 9), for example
`cover: {canopy_height_m: 15, extent_m: 30}`; `propagation.path_clutter` (true or false, default
false) puts the site's clutter on the terrain model's path (rule 3).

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

### Antenna pattern CSV

For tabulated patterns, including NEC output in a later wave:

```
# frequency_hz: 173.3e6
# source: NEC-2 model of the PHW 150C on 4.6 m of RG-316, file phw150c.nec, 2027-01-10
theta_deg,phi_deg,gain_dbi
0,0,-40.1
0,5,-40.1
...
```

- Lines starting with `#` are metadata or comments. `frequency_hz` and `source` are required.
- One header row, then a full grid: every theta from 0 to 180 inclusive with every phi from 0 up
  to but not including 360, both evenly spaced. Any order.
- Gain is total power gain (both polarizations) in dBi, in the antenna frame of section 2.
  `-inf` marks an exact null and is allowed; NaN and +inf are not.
- **Converting from NEC.** NEC models are usually drawn with +z up. A whip hanging along NEC's -z,
  with NEC's +x toward the drone's nose, converts to this frame with theta -> 180 - theta and
  phi -> 360 - phi (for the hanging mount, phi runs clockwise seen from above, like a compass
  azimuth). A pattern that varies with phi comes out mirrored without the second step.

### Signal volume and section files

The hand-off between computing signal (task w2-1, `uavrt_sim/maps/`) and viewing it (task w2-3,
`uavrt_sim/viz/`). Defined in code by `uavrt_sim/io/signal_files.py`, whose `validate_volume`
and `validate_section` are the authority; `synthetic_volume` and `synthetic_section` make files
with made-up values for building a viewer before real ones exist.

- **Format:** NetCDF-4, CF-1.8 conventions, written with xarray's `h5netcdf` engine. ParaView,
  QGIS and Panoply open these directly.
- **Volume:** `received_power_dbm(tag, height_agl, north, east)`, the median received power at
  the receiver input, on levels of constant drone-antenna height above the ground below it
  (`height_agl_m`; terrain following, as surveys fly). Grid positions are `east_m` and `north_m`
  from the site reference point, with `lat_deg` and `lon_deg` for each. `ground_amsl_m` is stored,
  so views above the tag or above sea level are derived by interpolating each column within the
  computed band, never extrapolated. Optional per-point components: `near_loss_db`,
  `far_loss_db`, `blend_weight`, `rx_gain_direct_dbi`.
- **Section:** the same quantities along one line, `(height_agl, along)`, plus the terrain profile
  under it (`ground_amsl_m`, `clutter_height_m`, `elevation_source_index`), for cross-sections
  that show why a curve looks as it does.
- **Attributes on both:** the scenario and site files' full text, the code version, the creation
  time, the elevation sources used, the noise floor, the site reference point. A file alone is
  enough to tell what made it.
- **Where runs go:** `data_dir()/runs/<scenario name>/<UTC time>/`, outside the repository.
- **Attitude:** volumes and sections are computed with the drone level, heading north, unless the
  file's attributes say otherwise.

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
| `shadowing_db`, `fading_db` | 0 until phase 3 defines them |
| `received_power_dbm` | at the receiver input, after shadowing and fading |
| `noise_dbm_per_hz` | the noise density put into the samples |

### Detection events (SITL injector)

JSON Lines beside the truth log, one object per start or stop of detection the injector sees or
assumes: `wall_unix_s`, `event` (`start` or `stop`), `source` (`mavlink` when read off the PX4
stream, `scenario` when assumed from the scenario), `tuned_frequency_hz`, and `uploaded_tags`, the
tags as the operator sent them (the operator's belief, not the truth), in a form the task
documents in its report.

### Pulse logs

Output pulse logs use TagTracker's CSV format exactly, as described in the hub's
`docs/SOFTWARE_CONTEXT.md` section 9, so existing tools read them. Not needed in wave 1.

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

Add a name here before using it. A stream is shared by all tags; components that need one draw
per tag take them in the scenario's tag order.

## 9. Known gaps in this contract

These are open. A task that runs into one says so in its report rather than deciding it.

1. **Tag height below the terrain models' range.** Decided 2026-12-06: section 6, rule 1.
   Remaining gap: no surface wave, so very low tags are probably predicted too weak.
2. **The far model's antenna gain** uses only the direct line-of-sight direction, although the
   real signal arrives from several directions. Probably small with a broad pattern; to be
   checked once `link.py` exists.
3. **Drone height in real pulse logs** is relative to the take-off point. Decided 2026-12-06 for
   comparisons with the simulator: drone height above sea level = the elevation model's ground at
   the take-off point (the same model the simulation uses) + the antenna's height on the landed
   drone + `drone_above_takeoff_m`. That keeps drone and terrain on one datum and avoids the GPS's
   absolute height error (4.7 to 6.5 m at Graythwaite, task w1-5). Closed.
4. **Surface or bare-earth elevation.** Copernicus GLO-30 is a surface model, which reports the
   canopy top in forest. Profiles built from it put a forest tag on top of the trees and
   double-count clutter. Sites list bare-earth lidar first where it exists; elsewhere, task w1-1
   reports the size of the effect and the alternatives, and until the coordinator decides, results
   for forested sites without lidar should be treated with suspicion. Measured by task w1-1: at
   Ponui, GLO-30 is more than 10 m above the lidar ground on 12% of land points. Ponui has LINZ
   lidar for the whole island; Cumbria's Environment Agency lidar is being fetched.
5. **Polarization is a per-tag label, not a vector.** A horizontal whip radiates differently
   polarized fields in different directions (along its axis and across it), and the drone's
   antenna picks up only part of each. Section 6 rule 2 is the first-order version. A vector
   treatment (the tag's dipole direction, the ray directions and the drone antenna's axis) is the
   proper one, for a later phase. Evidence (task w2-6): at 60 to 83 degrees above Cumbria tag B,
   the drone heard it 11 dB more strongly from the north than from the south, which no
   elevation-only model can give; the whip's orientation or shielding on one side are the
   candidates.
6. **Clutter right at the tag** does not reach ITU-R P.1812 (its equation 1d adds clutter only
   at intermediate points). Decided 2026-12-07: a loss of its own, ITU-R P.833-10's terminal in
   vegetation, along the direct path (section 6, rule 9). Closed; the values are open until
   fitted.
7. **Refractivity** (the air's bending of radio waves) uses the ITU's global reference values
   everywhere. Per-site values change the loss by up to 2 dB on deeply shadowed paths at Ponui and
   much less elsewhere (task w1-3). Decided 2026-12-06: site settings, passed by the link module
   (task w1-3b). Closed.
8. **The decimator's clock lag** (task w3-1). The decimator reads the wall clock once, when its
   first output frame (1,023 samples, 0.266 s) is complete, and counts samples from there
   (`decimator/src/main.cpp:312-315` in MavlinkTagController2). Every pulse time downstream,
   and the drone position the controller attaches, is about 0.25 s late, on the real HF+ chain
   as well (plus any USB delay): about 1.3 m at 5 m/s. The Python detector also reports the
   start of the segment it searched, up to one pulse interval before the pulse. Not checked on
   hardware. Comparisons of simulated and real pulse logs, and the tag estimator, must allow
   for both; the truth log's own times are exact.
9. **Random streams for several tags.** With one tag the per-pulse draws (`tag_timing`,
   `carrier_phase`) come in pulse order. How several tags share those streams is not defined;
   the fast simulator needs it decided first.
10. **A take-off point.** The SITL run sets PX4's home to the site's reference point (at
    Graythwaite, the take-off point). A site with several launch points needs a scenario key.
11. **The frequency the detector reports** is the tag's channel center plus its measured offset
    (`CommandHandler.cpp:185`), not the radio center. They were equal in every run so far; a
    ground station that sets them differently would shift reported frequencies by the difference.

## 10. Dependencies

Allowed for everyone: `numpy`, `pyyaml`, `pytest`. A task may add only the packages its brief
pre-approves, and lists them in its report so the coordinator adds them to `pyproject.toml`. Any
other package: ask first.

## 11. Tests

- Each module's tests live in `tests/test_<module>.py`, written by the module's owner.
- Tests that need the internet are marked `@pytest.mark.network`. Tests against published
  reference data are marked `@pytest.mark.reference`.
- Reference data goes in `tests/data/<module>/`, with a `SOURCE.md` saying where it came from,
  its license, and the date it was downloaded.
- `python -m pytest -m "not network"` must pass offline, on a fresh checkout, at all times.
