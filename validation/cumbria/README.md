# Cumbria validation dataset

5,032 confirmed tag pulses from five flights over two radio tags hidden under pine marten burrow
sites, near Graythwaite in Cumbria, on the west side of Windermere about 12 km south of
Ambleside, on 2025-11-21. Three of the flights are the same survey flown at 200, 300 and 400 ft
within 650 m of the tags (3,247 pulses). The other two reach further: a **range line** flown at
200 and 400 ft out to 1.1 km from the tags (1,067 pulses), and a **long-range flight** 1.6 to
2.2 km from them (718 pulses). Each pulse carries the drone's position, height above mean sea
level and attitude at the time it arrived, the detector's signal to noise ratio and noise level,
and a UTC time stamp. `tracks.csv` gives each flight's position once a second as well, so the
pulses that were not heard can be counted too. This is the measured side of the simulator's
first check against reality (`DESIGN.md` section 13). The tags' positions are known, but only to
an unknown accuracy, and their transmit power is unknown; see "What is missing".

Two things set the new flights apart. The range line has no PX4 flight log, so its clock and
take-off height come from elsewhere ("The range line has no PX4 log"). On the long-range flight
both tags pulsed every 1.007 s instead of 1.505 s ("The tags changed their pulse interval").

Everything here was built from the raw logs by the two scripts in `scripts/`. The raw logs were
read where they are, in Michael Shafer's OneDrive under `FLIGHT_TESTING_DATA/`, and were not
copied into this repository.

## Files

| File | What it holds |
|---|---|
| `pulses.csv` | Confirmed pulses from the two primary detectors, one row per pulse the tag sent and the drone heard. Use this one. |
| `secondary_detector_pulses.csv` | Confirmed pulses from the two secondary detectors. Mostly noise; see below. |
| `unconfirmed_pulses.csv` | Every unconfirmed detection the drone's detectors logged, with the drone's position from the PX4 log (from the pulse log for the range line). |
| `tags.yaml` | The two tags: frequency, position, burrow notes, and what is not known. Hand-written, each value sourced. |
| `tracks.csv` | Each flight's position, heights and attitude once a second, from the PX4 log (from the pulse log for the range line). |
| `flights.yaml` | Each flight's files, times, take-off point, receiver, antenna and detector settings. Written by the build script. |
| `checks_output.txt` | Output of `scripts/checks.py`: every number this README quotes. |
| `SHA256SUMS` | Hashes of the five generated data files. |
| `scripts/config.py` | Every hand-entered fact the build uses, each with its source. |
| `scripts/build_dataset.py` | Builds the four CSV files and `flights.yaml` from the raw logs. |
| `scripts/checks.py` | The cross-checks on the three survey flights (sections 1 to 8). It runs `scripts/checks_range.py` for the two later flights (sections 9 to 15). |
| `requirements.txt` | Packages the scripts need beyond the project's own. |

A **detector** here is one instance of the drone's pulse-detection program (`uavrt_detection`),
listening on one frequency for one pulse interval. Each tag had two: one set for 1.505 s (id 40
for tag A, id 42 for tag B) and one set for 1.000 s (id 41 for tag A, id 43 for tag B). The
**primary detector** is the one set for the tag's real pulse interval on that flight; the other
is the **secondary detector**. On four flights the tags pulsed every 1.505 s, so ids 40 and 42
are primary. On the long-range flight they pulsed every 1.007 s, so ids 41 and 43 are.
`flights.yaml` names each flight's primary detectors. "Tag id" in the files is the detector id,
as the ground station logged it.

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

`build_dataset.py --check` re-created all five files byte for byte on 2026-12-07, with Python
3.12, numpy 2.5.5 and pyulog 1.4.0. A different numpy could change the last printed digit of an
interpolated value in `unconfirmed_pulses.csv` or `tracks.csv`; that has not been tried.
`checks.py` also needs pyproj (a project dependency) for sections 9 to 15.

Adding the two later flights (task w2-4) left every earlier row unchanged: the first 3,247 rows
of `pulses.csv`, 335 of `secondary_detector_pulses.csv` and 4,941 of `unconfirmed_pulses.csv` are
byte for byte the files of 2026-12-06, and the new flights' rows follow them. No column was
added to those three files. `flights.yaml` changed: two flights, a few new keys, and a quoting fix
so that it now parses as YAML.

## Which flights, and why

The notebook entries for 2025-11-21 settle it. The notebook is the scan `Scan from 2025-11-25
08_42_21 AM.pdf` in `2025-11-25-Cumbria-Processing/`, pages 9 and 10, read by eye.

**The three surveys.** Entry 3: "Moved another location to get better vantage. Did scan flight.
Launch @ 54.327917, -2.970628. Flight @ 200 ft." Entry 4: "Same scan as last but @ 300 ft."
Entry 5: "Same scan as last but @ 400 ft." The same page records the two tags, "Tag 173.874 @
54.327254, -2.966997" under rocks and "Tag 173.705 @ 54.326601, 2.9684094" under a tree root
ball. That matches Michael's description of two tags under burrows with one flight flown at
three heights.

**The range line** (added by task w2-4) is the day's first flight. The notebook opens the day
with "Launching from Graythwaite @ 54.323921, -2.970614" and entry 1, "Scan over test tags
173.705, 173.874 / Jess has positions". Michael describes it as a straight distance against
signal strength test, and says it can be used. The track (`checks_output.txt` section 12) shows
two heights, not one, from a launch point 331 m south-southwest of tag A and 439 m from tag B:

1. At 200 ft (61 m), a leg north-northeast and then due north along longitude -2.9689, passing
   31 m west of tag A and 123 m west of tag B, to 412 m beyond tag A; then straight back south to
   the launch point, 94 m from tag A at the closest.
2. A climb to 400 ft (123 m) over the launch point, a leg southwest away from the tags to
   1.0 km from tag A and 1.1 km from tag B, then one straight leg of 1.4 km northeast (course 43°)
   toward and past both tags, 75 m from tag A and 92 m from tag B at the closest, ending 0.3 to
   0.4 km beyond them. Then back to the launch point.

The 400 ft northeast leg is the straight distance test: one height, one line, toward both tags.

**The long-range flight** (added by task w2-4) is the day's last. Notebook: "Drove to
54.312693, -2.9847120 to do popup. Charged batteries but rain started / Rain let off enough"
and entry 6, "Popup to 400 ft. Got sig. Did a few circles and then flew away to check range.
Could lose sig from stronger tag @ 2.17 km. Got weaker tag but intermittently." The word read
as "lose" is hard to make out; the data say the stronger tag (B) was heard to the farthest point
flown (below), so it may be "couldn't lose". The same day's "Things I learned" adds "2) Range of
system is at least 2.18 km under test conditions today". The drone climbed to 125 m (410 ft)
above a launch point 1.88 km from tag A and 1.99 km from tag B, flew circles within 0.5 km of
it, and went as far as 2.14 km from tag A and 2.25 km from tag B.

| Flight id | Pulse log (ground station) | PX4 log | Drone's log folder | Logged height above take-off |
|---|---|---|---|---|
| `cumbria-2025-11-21-200ft` | `Pulse-2025-11-21-11-08-41-149.csv` | `log_178_2025-11-21-04-22-18.ulg` | `Logs-Detectors-2025-11-19_20-37-58` | 61.0 m |
| `cumbria-2025-11-21-300ft` | `Pulse-2025-11-21-13-05-56-134.csv` | `log_179_2025-11-21-06-21-06.ulg` | `Logs-Detectors-2025-11-19_21-08-15` | 91.4 m |
| `cumbria-2025-11-21-400ft` | `Pulse-2025-11-21-14-12-30-177.csv` | `log_180_2025-11-21-07-27-06.ulg` | `Logs-Detectors-2025-11-19_21-33-39` | 121.9 m |
| `cumbria-2025-11-21-range-line` | `Pulse-2025-11-21-09-35-00-804.csv` | none (missing) | `Logs-Detectors-2025-11-19_19-46-19` | 60.9 m, then 122.9 m |
| `cumbria-2025-11-21-long-range` | `Pulse-2025-11-21-15-32-45-768.csv` | `log_181_2025-11-21-08-45-50.ulg` | `Logs-Detectors-2025-11-19_21-57-02` | 125.0 m |

The rows of every file follow this order. The pulse logs are in
`2025-11-21-Cumbria-Day5-Fri/HERELINK_LOGS/`, the drone's log folders in
`2025-11-21-Cumbria-Day5-Fri/DRONE_LOGS/`, and the PX4 logs in `2026-11-29-PX4_LOG_ARCHIVE/`.
The sets were matched by time. The drone armed at 11:09:02, 13:06:30, 14:12:47 and 15:32:57 UTC
by the PX4 logs (`flights.yaml`), 11 to 35 s after the times in the ground station's file names,
which are local time (UTC in England in November). The drone's folder names follow its own
clock, which was wrong (below), but in the same order and spacing as the pulse logs; the range
line's folder name is 4.2 s before its pulse log's first time stamp.

Not used: the photo flight after the range line (entry 2, "Photo flight no antenna or
detectors for Jess"; PX4 `log_177`, a 90 s hop to 7 m from the range line's launch point that
ended in a low-battery failsafe). 2025-11-23 flew the same two tags at 65 m and 121 m only.

## Columns

`pulses.csv` and `secondary_detector_pulses.csv`, one row per confirmed pulse, in time order
within each flight:

| Column | Meaning |
|---|---|
| `flight_id` | One of the five flights above. |
| `utc_time`, `utc_unix_s` | UTC time of the pulse, as ISO 8601 and as POSIX seconds, both to the millisecond. Derived; see "Time". |
| `pi_clock_s` | The pulse's start time on the drone computer's clock, as logged. Wrong by 1.6 to 1.7 days. |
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
  log at the pulse's UTC time; `pulse_log` (range line only) when they were interpolated from the
  positions logged with that flight's confirmed pulses, as for its track; `none` (and those
  columns empty) when the pulse came before the PX4 log started at arming, or, on the range line,
  outside the logged track or more than 2 s from a logged position;
- `repeat_of_earlier_row`: true when the same detector logged a row less than 0.02 s earlier.
  The detector processes overlapping segments and can report one pulse twice;
- `same_pulse_as_confirmed`: true when the same detector also logged a confirmed pulse within
  0.02 s.

`snr_db` is `-inf` in 1,848 of the 4,941 unconfirmed rows of the three surveys, and in 669 of the
2,298 of the two later flights. The detector writes minus infinity when
the power it measured at the pulse was no higher than the noise around it (`waveform.m` clamps the
signal estimate to zero). There are none in the confirmed files.

`tracks.csv`, one row per second of each flight, on whole UTC seconds:

| Column | Meaning |
|---|---|
| `flight_id`, `utc_time`, `utc_unix_s` | As in `pulses.csv`. |
| `drone_lat_deg`, `drone_lon_deg`, `drone_amsl_m`, `drone_above_takeoff_m`, `roll_deg`, `pitch_deg`, `yaw_deg` | As in `pulses.csv`, interpolated linearly in time (yaw unwrapped first). From the PX4 log: its global position, its altitude, the altitude minus the take-off height, and its attitude, exactly as for the unconfirmed pulses. For the range line: from the positions, heights and attitude logged with its confirmed pulses. |
| `in_air` | `true` or `false` from PX4's land detector. Empty for the range line. |
| `track_source` | `px4_log`, `pulse_log` (range line) or `none` (no position, columns empty). |
| `source_gap_s` | Time from the row to the nearest sample it was interpolated from. From the PX4 log, under 0.1 s on 97% of rows and at most 1.27 s, across the log's own dropouts. On the range line at most 0.74 s; its logged positions are at most 1.51 s apart while airborne. |

The PX4 tracks run from arming to the end of the log; the range line's from its pulse log's first
record to its last. `checks.py` section 13 uses the track to count the pulses a tag sent while
the drone was in each distance band.

## How the derived values were made

### Time

The drone's computer has no battery-backed clock and had no network in the field, so its clock
was 1.6 to 1.7 days off and was set differently at each boot. Each flight's offset to UTC was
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

The long-range flight was aligned the same way: offset 149,742.63 s, positions a median 0.26 m
from the PX4 track, 95% within 1.96 m, and the two halves' offsets 0.06 s apart
(`checks_output.txt` section 9).

How accurate the UTC times are: about ±0.3 s, not measured directly. The fit carries the
0.5 s sampling, and the conversion carries the GPS message's delay to PX4, which PX4 does not
log for this GPS. This does not affect the dataset's positions, which come with the pulses.

### The range line has no PX4 log

The PX4 log archive has no log for the range line, and no other `.ulg` or `.tlog` file in
`FLIGHT_TESTING_DATA` covers it. The only other morning log, `log_177`, starts at 09:56:28 UTC,
after the range line's pulse log ends at 09:48:51. It is the photo flight. Three things stand in for the missing log:

- **UTC.** At the start of each session the ground station names its pulse log after its clock
  (UTC) and the drone computer names its log folder after its own. On the four flights with a
  PX4 log, the difference between the two names exceeds the fitted offset by 0.65, 0.68, 1.78 and
  1.14 s (`checks_output.txt` section 9). The range line's offset is its name difference minus
  the median, 0.91 s: 136,120.89 s. Its UTC times are therefore good to about ±1 s, against
  ±0.3 s for the other flights. The positions do not depend on it; they come with the pulses.
- **Take-off height.** `drone_amsl_m` adds the PX4 home height of `log_177`, 118.03 m, whose home
  point is 1.1 m from the range line's take-off point (the median logged position before
  take-off), set about 8 minutes after the range line landed. On the surveys the same spot read
  up to 1.8 m differently from flight to flight, so expect an error of that size, on top of the
  GPS bias below. Comparisons use the elevation model's ground at take-off instead (contract
  section 9, gap 3), which this does not affect.
- **Track.** `tracks.csv` and the unconfirmed pulses' positions are interpolated from the
  positions logged with the confirmed pulses of all four detectors: 1,213 time stamps over 827 s,
  a median 0.38 s apart while airborne and never more than 1.51 s. On the surveys those logged
  positions sit a median 0.6 m from the PX4 track (section 1). Between them the interpolation
  cuts corners on turns. Neither the positions nor the attitude could be checked against a PX4
  log for this flight.

### Height

`drone_amsl_m` = the PX4 home position's height + `drone_above_takeoff_m`. The home position is
set from the GPS around arming and take-off and stays fixed in flight (`COM_HOME_IN_AIR` is 0).
The relative height logged with each pulse is measured from it, so the sum is the PX4 estimate's
own height above mean sea level. The check confirms it: the sum minus the PX4 log's global
altitude at each pulse's time is a median 0.00 m, with 90% of pulses between -0.31 and
+0.24 m (`checks_output.txt`, section 2). No elevation model was used.

Take-off heights: 127.70, 125.89 and 127.15 m for the three surveys, from take-off points within
0.42 m of each other. The same spot reads 1.8 m differently from flight to flight, which is the
GPS's vertical error showing. The long-range flight took off at 150.40 m, from a point 1.93 km
southwest of the survey take-off; on it, too, `drone_amsl_m` minus the PX4 altitude is a median
0.00 m (`checks_output.txt` section 9). The range line's take-off, 453 m south of the survey's,
is 118.03 m, borrowed from `log_177` as above.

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

**On the surveys, the GPS heights are 4.7 to 6.5 m above the lidar ground at the take-off
point.** The two later take-off points were not checked against the lidar. The GPS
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
a 113-sample window (30.1 ms, 33.2 Hz bins; `checks_output.txt` section 4, and section 15 for
the range line), which confirms the reading of the code against the data. Pulse power at the receiver input is roughly signal density
plus 15.2 dB (one bin). That is approximate: the calibration was made with a continuous tone and
a different window, and the pulse does not fill the window exactly. It is used below only to
judge saturation.

## The tags changed their pulse interval

**On the long-range flight both tags pulsed every 1.007 s, not 1.505 s.** The evidence
(`checks_output.txt` section 10):

- Detector 43, set for 1.000 s on tag B's frequency, logged 646 confirmed pulses at a median
  SNR of 19.4 dB. 642 of the 645 spacings between consecutive pulses lie between 0.973 and
  1.049 s, and the whole train averages 1.0069 s. Its frequency estimates, 173.873285 to
  173.873385 MHz, are tag B's on the other flights. Detector 42, set for 1.505 s, logged 44: 22
  of them the same pulses detector 43 heard, the other 22 noise (median SNR 0.8 dB).
- Tag A did the same, more weakly: detector 41 logged 72 pulses at a median SNR of 11.3 dB, 80% of
  them spaced 1.003 s; detector 40 logged 9.
- On the other four flights the 1.000 s detectors show no such train: 10 to 46% of their
  spacings near 1 s, at a median SNR of 2.7 to 4.6 dB.
- The source is not something near the third launch point. Tag B's 1.007 s pulses were heard
  only with the drone more than 83 m above take-off, on the climb and on the descent, as a
  transmitter 2 km away behind terrain would be.

The change came after 14:26:43 UTC, the last 1.505 s pulse of the 400 ft survey, and before
15:33:34, the first pulse of the long-range flight. It is the tags' mortality mode. The
notebook of 2025-11-17 (p3R: "Should be 1505 ms/pulse normal and 1000 ms/pulse"; p3L:
"Mortality"; found by task w2-5) gives the two rates, and Michael recalls that the tags switch to
the 1 s rate after lying still for some time; these had lain still since before
09:35. The tags' make is not known.

So on this flight the primary detectors, the ones set for the tag's real interval, are 41 and
43, and `pulses.csv` holds their pulses with `tag_id` 41 and 43. The 7 ms difference between
their 1.000 s setting and the tags' 1.007 s is inside the detector's ±60 ms allowance ('tipu' in
the detector configs). Whether the tags' transmit power changed with their interval is unknown;
see "What is missing".

## Receiver and antenna settings, flight to flight

**Nothing recorded changed between the five flights.** All used the same Airspy Mini (serial
0x10A862DC344C5563), started with the same command, `airspy_rx -f 173.705000 -a 3000000 -h 21`
(gain preset 21), and the same detector configuration files apart from their folder paths
(`checks_output.txt` section 11). The notebook records no change of antenna, cable or receiver
that day, and the hub's note on the choke (`testing/2025-11-24-cumbria-mini-choke/README.md`)
says it was fitted on every flight from 2025-11-18 to 2025-11-24. Not checked by any log: whether
an antenna or cable was swapped without being written down.

One difference: the noise floor. The median noise density of the primary detectors' airborne
pulses was -157.0 to -160.0 dBm/Hz on the surveys and -156.6 to -159.9 on the long-range flight,
but -160.7 (tag B) and -162.2 (tag A) on the range line, 2 to 4 dB lower. The receiver setting was
the same. If the difference is in the noise around the drone, signal density (SNR plus noise) is
unaffected. If it is a change in the receiver's gain, the noise calibration no longer fits and the
range line's signal densities are off by the same 2 to 4 dB. The logs cannot tell which. The
range line's channelizer also logged two buffer resets at the start of its session, before take-off,
which no other flight did.

## How far the tags were heard

From `checks_output.txt` section 13. A tag's **expected pulses** in a distance band are the
seconds the drone spent in that band while airborne (more than 5 m above take-off), from
`tracks.csv`, divided by the tag's pulse interval on that flight (the primary detector's whole
train: its span over the number of intervals in it, 1.5057 to 1.5060 s, or 1.0069 s for tag B
on the long-range flight). Heard pulses are the primary
detector's, binned by their own logged position. Ground distance from the tag's recorded
position.

| Flight, tag | Farthest pulse heard | Share heard, by ground distance |
|---|---|---|
| Surveys, A | 615 m | 89 to 101% in every band to 750 m |
| Surveys, B | 500 m | 99 to 100% in every band to 500 m |
| Range line, A | 998 m (SNR 14.9 dB) | 100 to 101% in every band to 1,000 m |
| Range line, B | 1,112 m (SNR 33.0 dB) | 98 to 101% in every band to 1,500 m |
| Long-range, A | 1,937 m (SNR 9.8 dB) | 12% at 1.5 to 2 km (70 of 582), 0% at 2 to 2.5 km (0 of 157) |
| Long-range, B | 2,245 m (SNR 17.2 dB) | 84% at 1.5 to 2 km (448 of 533), 97% at 2 to 2.5 km (198 of 205) |

Shares slightly above 100% come from binning the track and the pulses separately. Tag B was
heard at the farthest point flown. Its lower share nearer in is the climb and descent over the
launch point, which lie in the 1.5 to 2 km band: with the drone at least 100 m above take-off,
tag B was heard on 427 of 428 expected pulses there. Tag A on the long-range flight is the case
the track was added for: 15% of its pulses heard even at 100 m and above, so the pulses in
`pulses.csv` are the strong tail of what arrived, and a comparison that uses only them will read
the signal too high.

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

**The range line came no closer than 31 m (tag A) and 92 m (tag B) in ground distance, so it adds
nothing stronger** (`checks_output.txt` section 15). Its strongest pulses reached -108.9 dBm/Hz
from tag A (about -94 dBm at the receiver input, 33 m away at 61 m height) and -100.6 dBm/Hz from
tag B (about -85 dBm, 131 m away at 123 m), against the surveys' -90.8 for tag B. Seven of tag
B's pulses exceed -90 dBm at the input, the top of the bench-tested range. The noise logged with
each tag's five strongest pulses was within 1.1 dB of that tag's median on the flight, or below
it. Comparing the 200 ft and 400 ft legs at the same angle below the drone does not test
compression here, as it did on the surveys: the two heights were flown on different legs, in
different directions from the tags, over different ground, and the drops range from -1.8 to
13.9 dB against 4 to 8 dB in free space. The long-range flight's strongest pulse was about
-111 dBm at the input.

Not saturation, but worth knowing for the comparison: tag A's signal falls only 2.0 to 3.7 dB
from 200 to 400 ft at angles below 60°, against 4.6 to 6.1 dB in free space. Its signal is weak
(peak near -94 dBm), so this is not the receiver; it is something about the tag under its root
ball, or the ground around it, that the simulator should reproduce or explain.

## Secondary detectors and unconfirmed pulses

The secondary detectors' extra pulses are noise, not tag pulses. The numbers in this paragraph
are the three surveys'. Of id 41's 237 confirmed pulses, 69 are the primary detector's pulses heard again (within 0.1 s, median SNR 23.3 dB) and
168 are not (median SNR 0.6 dB, about half a second away from the nearest real pulse). Id 43:
27 and 71, median SNR 20.0 and 2.3 dB (`checks_output.txt` section 5). A detector looking for a
1.000 s interval on a tag that pulses every 1.505 s can confirm a group with one real pulse and
two noise picks. That is why `pulses.csv` holds the primary detectors only.

On the range line the pattern is the same: id 41 logged 99 (32 the primary's pulses, median SNR
21.7 dB; 67 not, 0.8 dB), id 43 logged 48 (16 and 32, 22.7 and 2.3 dB). On the long-range flight
the secondary detectors are 40 and 42, and their extra pulses are noise too (median SNR 2.2 and
0.8 dB).

Most unconfirmed rows of the surveys (4,854 of 4,941) are from the secondary detectors. The primary detectors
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
7. The tags stayed where they were placed all day. Nothing in the notebook says they were moved
   before the long-range flight.
8. For the range line: the lag between the two session-start names is the median of the other
   four flights' (0.91 s), and the take-off height is `log_177`'s home height.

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
6. **Tag A lies just outside the surveys' area,** 25 m south of their southernmost pulse, so
   the surveys always heard it from one side. The closest any survey pulse came, sideways, was
   26 m from tag A and 14 m from tag B. The range line passed tag A on its west side at 31 m.
7. **The range line's PX4 log.** Without it the range line's UTC is good to about ±1 s, its
   take-off height is another flight's, and its track is interpolated from the pulse log.
   `log_176`, if it ever existed on the flight controller's card, would be the place to look.
8. **Why the tags changed their pulse interval, and whether their power changed with it.** If
   the tags transmit at another power in their 1.007 s mode, the long-range flight needs its own
   offset per tag. It needs its own offset anyway if anything else about the tags changed.
9. **The range line's lower noise floor,** 2 to 4 dB below the other flights' at the same
   receiver setting, unexplained ("Receiver and antenna settings, flight to flight").
10. **Pulses not heard.** At long range only the strong pulses are heard (tag A: 15% at 1.5 to
    2 km). `tracks.csv` makes the missing ones countable; the detector's threshold, which decides
    which are missed, is not in this dataset.
11. **Lidar coverage.** The long-range flight's launch point and southern legs lie south of the
    Graythwaite site's bounds (54.312 N): its track reaches 54.3088 N.

## How this was verified

`scripts/checks.py` computes every number above from the dataset and the raw PX4 logs. Its
output, `checks_output.txt`, is what the numbers were copied from. It checks:

- logged positions against the PX4 track (section 1);
- the height sum against the PX4 altitude, and the datum against the lidar and the geoid grids
  (sections 2 and 8);
- logged attitude against PX4's (section 3);
- the detector's columns against its own formula (section 4);
- for the two later flights (sections 9 to 15, `scripts/checks_range.py`): the long-range
  flight's positions, heights and attitude against its PX4 log; the session-start lag the range
  line's clock relies on; the pulse intervals of every detector on every flight; the receiver
  command, serial and detector settings of every flight; legs and distances; pulses heard
  against distance; the lidar tiles the tag-to-drone lines cross; and the range line's strongest
  pulses.

Sections 1 to 8 print what they printed on 2026-12-06: they read only the three surveys.
`build_dataset.py --check` confirms the files re-create byte for byte. Not checked by any
script: that the notebook was read correctly (by eye, from the scan), which geoid model the GPS
receiver uses, and anything about the range line that only a PX4 log could show.
