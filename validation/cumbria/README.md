# Cumbria validation dataset

3,247 confirmed tag pulses from the same survey flown at 200, 300 and 400 ft over two radio tags
hidden under pine marten burrow sites, near Graythwaite in Cumbria, on the west side of
Windermere about 12 km south of Ambleside, on 2025-11-21. Each pulse carries the drone's
position, height above mean sea level and attitude at the time it arrived, the detector's signal
to noise ratio and noise level, and a UTC time stamp. This is the measured side of the
simulator's first check against reality (`DESIGN.md` section 13). The tags' positions are
known, but only to an unknown accuracy, and their transmit power is unknown; see "What is
missing".

Everything here was built from the raw logs by the two scripts in `scripts/`. The raw logs were
read where they are, in Michael Shafer's OneDrive under `FLIGHT_TESTING_DATA/`, and were not
copied into this repository.

## Files

| File | What it holds |
|---|---|
| `pulses.csv` | Confirmed pulses from the two primary detectors, one row per pulse the tag sent and the drone heard. Use this one. |
| `secondary_detector_pulses.csv` | Confirmed pulses from the two secondary detectors. Mostly noise; see below. |
| `unconfirmed_pulses.csv` | Every unconfirmed detection the drone's detectors logged, with the drone's position from the PX4 log. |
| `tags.yaml` | The two tags: frequency, position, burrow notes, and what is not known. Hand-written, each value sourced. |
| `flights.yaml` | Each flight's files, times, take-off point, receiver, antenna and detector settings. Written by the build script. |
| `checks_output.txt` | Output of `scripts/checks.py`: every number this README quotes. |
| `SHA256SUMS` | Hashes of the four generated data files. |
| `scripts/config.py` | Every hand-entered fact the build uses, each with its source. |
| `scripts/build_dataset.py` | Builds the three CSV files and `flights.yaml` from the raw logs. |
| `scripts/checks.py` | The cross-checks. |
| `requirements.txt` | Packages the scripts need beyond the project's own. |

A **detector** here is one instance of the drone's pulse-detection program (`uavrt_detection`),
listening on one frequency for one pulse interval. Each tag had two. The **primary detector** is
the one set for the tag's real pulse interval, 1.505 s: id 40 for tag A, id 42 for tag B. The
**secondary detector** listened on the same frequency for a 1.000 s interval: id 41 for tag A,
id 43 for tag B. "Tag id" in the files is the detector id, as the ground station logged it.

A **confirmed** pulse is one the detector found in a group of three that lined up with the
group before it. An unconfirmed one did not. The ground station (TagTracker) logs only confirmed
pulses; the unconfirmed ones survive only in the drone's detector logs.

## Rebuilding it

```bash
cd validation/cumbria
python3.12 -m venv .venv && source .venv/bin/activate   # or the repository's .venv
pip install -r requirements.txt
python scripts/build_dataset.py --check   # rebuilds in a temporary folder and compares
python scripts/build_dataset.py           # or overwrite the files
python scripts/checks.py > checks_output.txt
```

The scripts need the raw logs and the pulse-log reader from `uavrt_postflight`. They look for
them at their usual places on Michael's Mac. Set `UAVRT_FLIGHT_DATA` to the
`FLIGHT_TESTING_DATA` folder, and `UAVRT_POSTFLIGHT_PY` to the folder holding
`readpulsetable.py`, if either is elsewhere. The reader used was `uavrt_postflight` commit
`4844f61`. The build script warns if the reader on disk has a different hash.

`build_dataset.py --check` re-created all four files byte for byte on 2026-12-06, with Python
3.12, numpy 2.5.5 and pyulog 1.4.0. A different numpy could change the last printed digit of an
interpolated value in `unconfirmed_pulses.csv`; that has not been tried.

## Which flights, and why

The notebook entries for 2025-11-21 settle it. Entry 3: "Moved another location to get better
vantage. Did scan flight. Launch @ 54.327917, -2.970628. Flight @ 200 ft." Entry 4: "Same scan as
last but @ 300 ft." Entry 5: "Same scan as last but @ 400 ft." The same page records the two
tags, "Tag 173.874 @ 54.327254, -2.966997" under rocks and "Tag 173.705 @ 54.326601, 2.9684094"
under a tree root ball. That matches Michael's description of two tags under burrows with one
flight flown at three heights. The notebook is the scan `Scan from 2025-11-25 08_42_21 AM.pdf` in
`2025-11-25-Cumbria-Processing/`, pages 9 and 10.

| Flight id | Pulse log (ground station) | PX4 log | Drone's log folder | Logged height above take-off |
|---|---|---|---|---|
| `cumbria-2025-11-21-200ft` | `Pulse-2025-11-21-11-08-41-149.csv` | `log_178_2025-11-21-04-22-18.ulg` | `Logs-Detectors-2025-11-19_20-37-58` | 61.0 m |
| `cumbria-2025-11-21-300ft` | `Pulse-2025-11-21-13-05-56-134.csv` | `log_179_2025-11-21-06-21-06.ulg` | `Logs-Detectors-2025-11-19_21-08-15` | 91.4 m |
| `cumbria-2025-11-21-400ft` | `Pulse-2025-11-21-14-12-30-177.csv` | `log_180_2025-11-21-07-27-06.ulg` | `Logs-Detectors-2025-11-19_21-33-39` | 121.9 m |

The pulse logs are in `2025-11-21-Cumbria-Day5-Fri/HERELINK_LOGS/`, the drone's log folders in
`2025-11-21-Cumbria-Day5-Fri/DRONE_LOGS/`, and the PX4 logs in `2026-11-29-PX4_LOG_ARCHIVE/`.
The three sets were matched by time. The drone armed at 11:09:02, 13:06:30 and 14:12:47 UTC by
the PX4 logs (`flights.yaml`), 17 to 35 s after the times in the ground station's file names,
which are local time (UTC in England in November). The drone's folder names follow its own
clock, which was wrong (below), but in the same order and spacing as the pulse logs.

Not used: the day's first flight (09:35, from a different launch point, with no single survey
height), the photo flight that followed it (no receiver), and the last flight (15:32, a pop-up
from a third launch point to test range). 2025-11-23 flew the same two tags at 65 m and 121 m
only, so it does not give three heights.

## Columns

`pulses.csv` and `secondary_detector_pulses.csv`, one row per confirmed pulse, in time order
within each flight:

| Column | Meaning |
|---|---|
| `flight_id` | One of the three flights above. |
| `utc_time`, `utc_unix_s` | UTC time of the pulse, as ISO 8601 and as POSIX seconds, both to the millisecond. Derived; see "Time". |
| `pi_clock_s` | The pulse's start time on the drone computer's clock, as logged. Wrong by about 1.6 days. |
| `tag_id`, `tag_name` | Detector id (40 to 43) and the tag it listened for (A or B). |
| `frequency_hz` | The detector's estimate of the pulse's frequency. |
| `drone_lat_deg`, `drone_lon_deg` | WGS84 position logged with the pulse. |
| `drone_amsl_m` | Drone height above mean sea level. Derived; see "Height". |
| `drone_above_takeoff_m` | Height above the take-off point, as logged. |
| `roll_deg`, `pitch_deg`, `yaw_deg` | Attitude logged with the pulse, in PX4's convention (contract section 2). Yaw runs -180 to 180, clockwise from north. |
| `snr_db` | Signal to noise ratio of the pulse, from the detector. |
| `group_snr_db` | The detector's average SNR over the group of three pulses this one belongs to. |
| `noise_psd_iq2_per_hz` | Noise power density at the pulse's frequency, as logged, in the receiver's digital units (IQ sample units squared per hertz). |
| `noise_dbm_per_hz` | The same converted to dBm/Hz at the receiver input. Derived; see "Noise and signal level". |
| `stft_score` | The detector's raw peak score. The ground station logged it to six decimal places, so small scores carry one or two significant digits. |
| `group_seq_counter`, `group_ind` | The detector's group number and the pulse's place in its group (1 to 3). |

`secondary_detector_pulses.csv` adds `detector_interpulse_s`, the interval the detector was set
for, and `same_pulse_as_primary`, true when the primary detector logged a pulse within 0.1 s, so
the row is the same pulse heard twice.

`unconfirmed_pulses.csv` has the same columns, read from the drone's detector logs
(`detector_<id>.log`) instead of the ground station's log. The drone's clock was logged only to
the millisecond there. It adds:

- `position_source`: `px4_log` when position, heights and attitude were interpolated from the PX4
  log at the pulse's UTC time, `none` (and those columns empty) when the pulse came before the
  PX4 log started at arming;
- `repeat_of_earlier_row`: true when the same detector logged a row less than 0.02 s earlier.
  The detector processes overlapping segments and can report one pulse twice;
- `same_pulse_as_confirmed`: true when the same detector also logged a confirmed pulse within
  0.02 s.

`snr_db` is `-inf` in 1,848 of the 4,941 unconfirmed rows. The detector writes minus infinity when
the power it measured at the pulse was no higher than the noise around it (`waveform.m` clamps the
signal estimate to zero). There are none in the confirmed files.

## How the derived values were made

### Time

The drone's computer has no battery-backed clock and had no network in the field, so its clock
was about 1.6 days off and was set differently at each boot. Each flight's offset to UTC was
found by sliding the pulse log's track along the PX4 log's track until they matched: the shift
that minimizes the median horizontal distance between them over the airborne pulses, searched in
1 s steps within 15 minutes and then in 0.01 s steps. This works because the drone's controller
stamps each pulse with the vehicle position nearest the pulse's own time stamp
(`TelemetryCache::telemetryForTime` in MavlinkTagController2, sampled every 0.5 s), so the
logged track is the real track on the wrong clock. The PX4 log's own times were converted to UTC
with the GPS receiver's UTC stamps.

Results (`checks_output.txt`, section 1): offsets of 138,642.50, 143,860.45 and 146,329.40 s. After
the shift, logged positions sit a median 0.56 to 0.67 m from the PX4 track, 95% within 2.3 m.
That spread is what the 0.5 s sampling gives at the drone's survey speed. Fitting the first and
second halves of each flight separately moves the offset by at most 0.25 s, so the drone's clock
did not drift measurably within a flight.

How accurate the UTC times are: about ±0.3 s, not measured directly. The fit carries the
0.5 s sampling, and the conversion carries the GPS message's delay to PX4, which PX4 does not
log for this GPS. This does not affect the dataset's positions, which come with the pulses.

### Height

`drone_amsl_m` = the PX4 home position's height + `drone_above_takeoff_m`. The home position is
set from the GPS around arming and take-off and stays fixed in flight (`COM_HOME_IN_AIR` is 0).
The relative height logged with each pulse is measured from it, so the sum is the PX4 estimate's
own height above mean sea level. The check confirms it: the sum minus the PX4 log's global
altitude at each pulse's time is a median 0.00 m, with 90% of pulses between -0.31 and
+0.24 m (`checks_output.txt`, section 2). No elevation model was used.

Take-off heights: 127.70, 125.89 and 127.15 m for the three flights, from take-off points within
0.42 m of each other. The same spot reads 1.8 m differently from flight to flight, which is the
GPS's vertical error showing.

**Datum.** These are GPS heights above mean sea level as the receiver (a CubePilot Here3+, a
u-blox design) computes them, with its own built-in geoid model. PX4 logged the receiver's
"altitude above mean sea level" and "altitude above the ellipsoid" fields as the same number on
every sample, so the receiver's output alone does not say which it is. Three things show it is
mean sea level and not ellipsoidal:

1. The geoid here is 53.25 m above the WGS84 ellipsoid (EGM2008, from the PROJ grids via pyproj;
   `checks_output.txt` section 8). Ellipsoidal heights would put the take-off at 72.6 to 74.5 m,
   47 to 49 m below the ground.
2. The Environment Agency's 1 m lidar terrain model puts the ground at the take-off point at
   121.77 m on Ordnance Datum Newlyn (ODN), which is 121.19 m on EGM2008. The lidar raster is
   the one `uavrt_postflight` cached in September 2026.
3. Michael's own note in `Tag42_Above_60m_PROCESS.m` gives the launch elevation as 416 ft
   (126.8 m), and his phone's photos taken within a few meters of the take-off point that day
   carry 124 to 128 m. The photo heights were read by hand (macOS metadata), not by a script.

Which geoid model the receiver uses was not checked. u-blox receivers have used EGM96, which
differs from EGM2008 by 0.43 m here, small next to the next problem.

**The GPS heights are 4.7 to 6.5 m above the lidar ground at the take-off point.** The GPS
antenna sits perhaps 0.3 m above the ground on the landed drone, so most of that, about 4 to
6 m, is GPS error. If the simulator uses these heights with the lidar terrain, the drone will be
about 5 m too high above the ground on every pulse. Whether to correct for it is for the
coordinator; see the report.

### Attitude

The ground station's pulse log header (the `# 7` variant) names these fields
`orientation_x, _y, _z, _w`. In this build they hold roll, pitch and yaw in degrees, and `_w` is
always 0. The PX4 log confirms it: logged minus PX4 attitude (from its quaternion, yaw-pitch-roll
order) is a median 0.00° for all three angles. 90% of pulses agree within 1°. The largest
differences, up to 21° in yaw, come in turns, where the 0.5 s sampling lags.

### Noise and signal level

`noise_dbm_per_hz = 10·log10(noise_psd_iq2_per_hz) − 59.81`. This is the Airspy Mini's bench
calibration of 2026-11-18 at gain 21, the setting flown here, from the hub's
`tools/analysis/pulse_log_noise.py` and `testing/2026-11-18-bench-mini-vs-hf/README.md`. The
calibration was at 160 MHz and these flights at 173.7 to 173.9 MHz; the Mini's gain may differ
slightly between the two.

The detector defines its numbers this way (`uavrt_detection`, `waveform.m` lines 852 to 868 and
`uavrt_detection.m` around line 567, unchanged since commit `57668745` of 2025-03-18, which is
older than these flights):

- `snr_db` = 10·log10(signal density / noise density), both in the same frequency bin;
- `noise_psd` = `stft_score` · dt²/T / (1 + 10^(snr/10)), with dt = 1/3750 s and T the window.

So **signal density in dBm/Hz = `snr_db` + `noise_dbm_per_hz`**. This is the measured quantity
to compare with a prediction. The logged columns obey the second formula on every pulse and give
a 113-sample window (30.1 ms, 33.2 Hz bins; `checks_output.txt` section 4), which confirms the
reading of the code against the data. Pulse power at the receiver input is roughly signal density
plus 15.2 dB (one bin). That is approximate: the calibration was made with a continuous tone and
a different window, and the pulse does not fill the window exactly. It is used below only to
judge saturation.

## Receiver saturation

**No sign of clipping or compression in these flights.** The receiver was an Airspy Mini at its
maximum sensitivity preset (`airspy_rx -h 21`, of 0 to 21), tuned to 173.705 MHz, 3 million
samples per second. `checks_output.txt` section 6 has the numbers.

- **Tag B is the strong one.** Its strongest pulses reached SNR 69.7, 67.3 and 64.3 dB at 200,
  300 and 400 ft, signal densities of -90.8, -91.5 and -96.8 dBm/Hz, roughly -76, -76 and -82 dBm
  at the receiver input. The five strongest on each flight came 16 to 52 m sideways from the
  tag; no pulse came closer than 14 m sideways, so nothing was heard from directly overhead.
  Tag A peaked 14 to 20 dB lower, at -94 to -96 dBm.
- **No common ceiling.** A clipping receiver would cap all three flights at one level. Tag B's
  peaks fall with height instead.
- **The drop with height is at least what range alone predicts.** Comparing pulses at the same
  angle below the drone, so the antenna pattern is the same, tag B's median signal falls
  7.3, 7.6 and 6.7 dB from 200 to 400 ft in the three steepest bands (60-90°, 45-60°, 30-45°),
  where free space predicts 5.9 to 6.0 dB. Compression at 200 ft would make the drop smaller than
  that, not larger.
- **The noise does not rise with the signal.** On the bench the Mini's noise floor rose 5 dB
  near a -100 dBm tone and 14 dB near a -90 dBm one. Here the noise logged with tag B's five
  strongest pulses was -158.8 to -161.1 dBm/Hz on every flight, at or below each flight's median
  noise of -157.1 to -158.5. One caveat: the detector measures noise across its own 3.75 kHz
  channel, and the bench rise was measured near the tone, so this test may miss a narrow rise.

The caveat: tag B's strongest pulses, about -76 dBm, are some 14 dB stronger than the strongest
signal the Mini was ever bench-tested with (-90 dBm, where it was still linear). That it stayed
linear up to -76 dBm rests on the flight data above, not on a measurement of the receiver.

Not saturation, but worth knowing for the comparison: tag A's signal falls only 2.0 to 3.7 dB
from 200 to 400 ft at angles below 60°, against 4.6 to 6.1 dB in free space. Its signal is weak
(peak near -94 dBm), so this is not the receiver; it is something about the tag under its root
ball, or the ground around it, that the simulator should reproduce or explain.

## Secondary detectors and unconfirmed pulses

The secondary detectors' extra pulses are noise, not tag pulses. Of id 41's 237 confirmed
pulses, 69 are the primary detector's pulses heard again (within 0.1 s, median SNR 23.3 dB) and
168 are not (median SNR 0.6 dB, about half a second away from the nearest real pulse). Id 43:
27 and 71, median SNR 20.0 and 2.3 dB (`checks_output.txt` section 5). A detector looking for a
1.000 s interval on a tag that pulses every 1.505 s can confirm a group with one real pulse and
two noise picks. That is why `pulses.csv` holds the primary detectors only.

Most unconfirmed rows (4,854 of 4,941) are from the secondary detectors. The primary detectors
logged 87 unconfirmed pulses in all, 28 of them before the PX4 log started at arming.

Not carried over: the drone's detector logs also hold 20 to 27 confirmed pulses per primary
detector per flight that the ground station never logged. All but one to three of each lie 2 to
5 ms from a pulse the ground station did log: the same pulse found again in the overlap between
two processing segments, which the detector deliberately does not resend
(`pulsesToSkip` in `uavrt_detection.m`). The remaining 1 to 3 were probably lost on the radio
link to the ground; that was not checked.

## Assumptions

1. Tag positions are the notebook's (tags.yaml says how they compare with the other records).
2. Both tags sit at 0 m above the ground. Not measured; both were tucked under something, so
   they may be below the surrounding surface.
3. The noise calibration from 160 MHz holds at 173.7 to 173.9 MHz.
4. The GPS height above mean sea level is on the receiver's geoid model, taken as equivalent to
   EGM2008 (the contract's datum) to within 0.43 m.
5. The ground station's position for each pulse is the drone's position at the pulse, within the
   0.5 s sampling (from the controller's code, and consistent with the 0.6 m match above).
6. The flights were flown with `uavrt_detection` at commit `57668745` or a build with the same
   SNR and noise formulas. The exact build on the drone was not recorded.

## What is missing for a fair comparison

1. **Tag position accuracy.** How the positions were measured is not recorded ("Jess has
   positions"). With an unknown instrument under trees, a few meters of error is plausible and
   would matter on the closest passes. The field-review prototype put the strongest signal from
   tag B 22 to 41 m from the recorded position on these flights, though terrain and the antenna
   confound that.
2. **Tag transmit power, make and model.** Not recorded anywhere in the files. The comparison
   plan fits one constant offset per tag, which absorbs it, but the absolute level cannot be
   checked without it. At the same angle below the drone and the same height, tag B arrives 7 to
   22 dB stronger than tag A, most (19 to 22 dB) when the drone is steeply above
   (`checks_output.txt` section 6). That could be the burrows (rocks against a root ball), the
   tags themselves, or the direction of their antennas, which is also not recorded.
3. **Antenna and cable.** The PHW150C whip was trimmed to "about 173 MHz" with a NanoVNA; the
   exact resonance, the SWR on the 15 ft RG-316 and the cable's loss at 173 MHz were not
   recorded. The choke's loss was not measured either.
4. **Absolute height.** The GPS heights carry a 4 to 6 m bias against the lidar (above).
5. **Receiver linearity above -90 dBm.** Never bench-tested.
6. **Tag A lies just outside the flown area,** 25 m south of the southernmost pulse, so it was
   always heard from one side. The closest any pulse came, sideways, was 26 m from tag A and
   14 m from tag B.

## How this was verified

`scripts/checks.py` computes every number above from the dataset and the raw PX4 logs. Its
output, `checks_output.txt`, is what the numbers were copied from. It checks:

- logged positions against the PX4 track (section 1);
- the height sum against the PX4 altitude, and the datum against the lidar and the geoid grids
  (sections 2 and 8);
- logged attitude against PX4's (section 3);
- the detector's columns against its own formula (section 4).

`build_dataset.py --check` confirms the files re-create byte for byte. Not checked by any
script: that the notebook was read correctly (by eye, from the scan), and which geoid model the
GPS receiver uses.
