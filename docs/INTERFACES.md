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
| `_s_per_m` | siemens per meter | Ground conductivity. |

Heights add a reference before the unit: `_amsl_m` (above mean sea level) or `_agl_m` (above
ground level). A bare `height_m` is allowed only where the reference is defined right beside it
(clutter height, for example, is always above ground).

## 2. Frames, positions and angles

**Horizontal position:** WGS84 latitude and longitude in degrees, north and east positive.

**Height above mean sea level** is relative to the EGM2008 geoid, which is the datum of the
default elevation data (Copernicus GLO-30). PX4 reports altitude above mean sea level too. If a
data source uses another datum (a national lidar model, for example), the terrain module
converts it and says how in its report.

**Height above ground** is measured from the ground directly below the point, from the
elevation data, unless a function says otherwise. One exception matters: in the two-ray model the
ground is a flat plane at the tag's ground height, so the drone's height in a two-ray call is
`drone_amsl_m - ground_amsl_m at the tag`, not its height above the ground under the drone. The
link module (section 6) does that conversion; the two-ray module never sees terrain.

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
received_power_dbm = eirp_dbm - polarization_loss_db - link_loss_db - cable_loss_db
snr_db (in 1 Hz)   = received_power_dbm - noise_floor_dbm_per_hz
```

Shadowing and fading (a later phase) are added to `link_loss_db` after the blend.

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
| `models/geometry.py` | task w1-1 | stub |
| `models/terrain.py` | task w1-1 | stub |
| `models/tworay.py` | task w1-2 | stub |
| `models/terrain_model.py` | task w1-3 | stub |
| `models/antenna.py` | task w1-4 | stub |
| `models/link.py` | coordinator, wave 2 | stub |

### `terrain.terrain_profile`

The profile runs from the tag (index 0) to the point on the ground below the drone (last index).
That order matters: the terrain model treats index 0 as the transmitter.

### `tworay.two_ray`

Ray geometry uses the image method over a flat plane at the tag's ground height. The amplitude
gain callables take **the elevation angle of the ray's direction as seen from that antenna**:

- At the tag, the direct ray points toward the drone (positive elevation) and the reflected ray
  points toward the reflection point (negative, equal to minus the grazing angle).
- At the drone, the direct ray points back toward the tag and the reflected ray toward the
  reflection point. Both are negative when the drone is above the tag.

They return field amplitude gain (the square root of the power gain), linear. None means
isotropic.

### `antenna.antenna_axes_enu` and `antenna.gain_toward`

`antenna_axes_enu` returns the antenna frame's x, y and z axes as the columns of a 3x3 matrix in
ENU. `gain_toward` turns an ENU direction into theta and phi with that matrix and looks up the
pattern. For a vertical hanging antenna (+z straight down), a direction at elevation `e` has
theta = 90 + e degrees: the null of a dipole is straight below the drone.

### `terrain_model.terrain_loss`

One profile per call. Always pass `location_pct=50` from simulator code, so the model's own
location variability is not added on top of the simulator's shadowing. `notes` must record the
inputs exactly as passed to the underlying implementation (after any unit conversion), so a
strange value can be reproduced against the reference code directly.

## 6. The link module (wave 2)

`link.received_power` is where the pieces meet: it reads the scenario, builds the terrain
profile, calls both models, converts the drone antenna's pattern into the amplitude-gain
callables for two-ray, blends, and applies EIRP, polarization loss and cable loss. It returns a
`LinkResult` with every component, for the maps and the truth log. It is written after the wave
1 modules exist.

## 7. File formats

### Scenario and site files

YAML. Loaded by `scenario.load_scenario` and `scenario.load_site`, which reject unknown keys.
`scenarios/example-ponui.yaml` and the files in `sites/` show every key. A scenario names its site
file by a path relative to itself. Downloaded elevation tiles are cached in the site's folder,
under `dem/`, which git ignores.

**Elevation data is chosen per run.** A site lists every elevation dataset available for it
(`elevation_sources`: Copernicus GLO-30, national lidar files and so on, each with its height
datum and whether it is a surface or bare-earth model) and a `default_elevation` priority order.
A scenario may choose its own order with `propagation.elevation`, and code can do the same with
`scenario.with_elevation(scenario, names)`, for example to compare GLO-30 (what TagTracker shows
the operator) against lidar. `scenario.elevation_order(scenario)` gives the order in effect. Each
point takes its height from the first chosen source that covers it, and terrain profiles record
which source each point came from.

The `pulse`, `timing` and `fading` sections are carried through unread for now; later waves
define their keys here before using them.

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

Add a name here before using it. A stream is shared by all tags; components that need one draw
per tag take them in the scenario's tag order.

## 9. Known gaps in this contract

These are open. A task that runs into one says so in its report rather than deciding it.

1. **Tag height below the terrain models' range.** ITU-R P.1812 is specified for antennas at
   least about 1 m above ground, and a tag may be 5 cm up. Task w1-3 reports how the reference
   implementation behaves below that and proposes a remedy (for example, evaluating at the
   lowest valid height and correcting with the two-ray height gain). The coordinator decides.
2. **The far model's antenna gain** uses only the direct line-of-sight direction, although the
   real signal arrives from several directions. Probably small with a broad pattern; to be
   checked once `link.py` exists.
3. **Drone height in real pulse logs** is relative to the take-off point, not above mean sea
   level. Converting needs the take-off point's elevation. Task w1-5 records how it did this for
   Cumbria.
4. **Surface or bare-earth elevation.** Copernicus GLO-30 is a surface model, which reports the
   canopy top in forest. Profiles built from it put a forest tag on top of the trees and
   double-count clutter. Sites list bare-earth lidar first where it exists; elsewhere, task w1-1
   reports the size of the effect and the alternatives, and until the coordinator decides, results
   for forested sites without lidar should be treated with suspicion.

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
