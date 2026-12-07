# Cumbria dropped-tag validation dataset

868 confirmed pulses from one drone flight on 2025-11-20 over a pine marten's collar that had
fallen off (Hazel's), lying on a steep slope south of Graythwaite, west of Windermere. The drone
searched for it at 200 ft (61 m) above its take-off point, and the collar was found on the ground
afterwards, so its position is known. The collar pulsed every 1.007 s throughout, its mortality
rate, and was heard on nearly every pulse to 400 m. The radio setup is the one used for the
Cumbria test tags the next day (`validation/cumbria/`), whose files, columns and units this
dataset shares and whose README explains the method.

Two things set this flight apart:
- **No PX4 flight log exists for it.** Its UTC clock comes from the session-start file names
  (good to about ±1 s), its track from the positions logged with the pulses, and
  `drone_amsl_m` is empty because nothing records the take-off height above sea level ("No PX4
  log").
- **The collar's spot is outside every site and every lidar tile in the data folder.** It lies
  in Environment Agency tile SD38ne, 4.2 km south of the Graythwaite site ("Elevation coverage").

The raw logs were read where they are, in Michael Shafer's OneDrive under `FLIGHT_TESTING_DATA/`,
and were not copied into this repository.

## Files

| File | What it holds |
|---|---|
| `pulses.csv` | Confirmed pulses from the primary detector (id 15), one row per pulse the collar sent and the drone heard. Use this one. |
| `secondary_detector_pulses.csv` | Confirmed pulses from the secondary detector (id 14). |
| `unconfirmed_pulses.csv` | Every unconfirmed detection in the drone's logs for ids 14 and 15, positioned from the pulse log's track. |
| `tracks.csv` | The drone's position, height above take-off and attitude once a second, from the pulse log. |
| `flights.yaml` | The flight's files, times, take-off point, receiver command and detector settings. Written by the build. |
| `tags.yaml` | The collar: frequency, pulse rates, found position and its other records, the slope, and whether it could have moved. Hand-written, each value sourced. |
| `checks_output.txt` | Output of `scripts/checks.py`: every number this README quotes. |
| `SHA256SUMS` | Hashes of the five generated files. |
| `scripts/config.py` | Every hand-entered fact the build uses, each with its source. |
| `scripts/build_dataset.py` | Runs the build, which is shared with the Ponui dataset (`validation/ponui/scripts/foundtag.py`); `--check` rebuilds and compares. |
| `scripts/checks.py` | The cross-checks: shared sections 1 to 10 (`validation/ponui/scripts/foundtag_checks.py`) and this dataset's section 11. |
| `requirements.txt` | The packages, the same as Cumbria's. |

A **detector** is one instance of the drone's pulse-detection program, listening on one
frequency for one pulse interval. The collar had two, both on 173.398 MHz: id 14 set for 1.505 s,
the tags' normal rate that week, and id 15 set for 1.000 s, their mortality rate. The notebook
gives both (2025-11-17, p3R: "Should be 1505 ms/pulse normal and 1000 ms/pulse"; p3L calls the
second "Mortality"). The collar pulsed at the mortality rate, so id 15 is the **primary
detector**: 868 confirmed pulses, 99% of them spaced within 0.1 s of 1.000 s, median SNR 44.2 dB.
Id 14, the **secondary**, logged 10, 5 of them the same pulses heard again
(`checks_output.txt` section 4). A **confirmed** pulse is one found in a group of three that lined
up with the group before; only those reach the ground station's log.

The same flight also listened for Doris, another marten (ids 16 and 17, 173.567 MHz). She was not
found that day, so her 7 confirmed pulses are left out; `flights.yaml` counts them.

## Rebuilding it

```bash
cd validation/cumbria-dropped-tag
source ../../.venv/bin/activate          # or any Python 3.10+ with requirements.txt installed
python scripts/build_dataset.py --check  # rebuilds in a temporary folder and compares
python scripts/build_dataset.py          # or overwrite the files
python scripts/checks.py > checks_output.txt
```

The build imports the shared code from `../ponui/scripts/`. It needs the raw logs and
`uavrt_postflight`'s pulse-log reader (commit `4844f61`), as for Cumbria. `checks.py` reads
Copernicus GLO-30 from `~/uavrt_sim_data/cumbria-graythwaite/glo30/` with rasterio for the slope,
and skips it if either is missing. `build_dataset.py --check` re-created all five files byte for
byte on 2026-12-07, with Python 3.12, numpy 2.5.5 and pyulog 1.4.0.

## The flight

The notebook is `2025-11-25-Cumbria-Processing/Scan from 2025-11-25 08_42_21 AM.pdf`, the one
`validation/cumbria/README.md` uses, read by eye. The entry for 2025-11-20 (p7R):

> Tracking Hazel's shed collar / Launch @ 54.274550, -2.965251 / Hazel Bearing @ 60 / Can't pick
> up Henry / 1) Planned Scan for Hazel. Will also listen to Doris. / 11:06am / Found tag @
> 54.274651 -2.963797 / found after rate change when ...

The rest of the last line is too faint to read. The flight is the day's first, entry "1)". Its
pulse log is `HERELINK_LOGS/01-Pulse-2025-11-20-11-19-23-114.csv` and its drone log folder
`DRONE_LOGS/01-Logs-Detectors-2025-11-19_16-29-29`, both in `2025-11-20-Cumbria-Day4-Thur/`, both
numbered "01-" by Michael. The folder's name, the drone computer's clock at the session start, is
35.7 s before the pulse log's first time stamp.

The drone climbed over the launch point, 95 m west of the collar, to 60 m above take-off and flew
a survey there: a median 59.9 m above take-off, never higher than 61.3 m (section 6). It was in
the air from 11:19:58 to 11:34:45 UTC, which is local time in England in November. It passed
within 2 m of the collar, horizontally, and went as far as 441 m.

Not included: the day's later flights (pulse logs 04, 06 and 07), which searched for Doris, whose
position is not known; and pulse log 03, which is empty.

## No PX4 log

The PX4 log archive (`2026-11-29-PX4_LOG_ARCHIVE/`) starts with `log_177` on 2025-11-21, and no
`.ulg` or `.tlog` file of 2025-11-20 exists anywhere in `FLIGHT_TESTING_DATA`. So, as for
Cumbria's range line:

- **UTC.** At the start of each session the ground station names its pulse log after its clock
  (UTC) and the drone computer names its log folder after its own. Their difference is the
  clock offset plus a short lag between the two programs starting. The lag is the median of the
  four measured on the 2025-11-21 flights that have PX4 logs, the next day with the same
  software: 0.65, 0.68, 1.78 and 1.14 s, median 0.91 s (`validation/cumbria/checks_output.txt`
  section 9). The offset is then 67,793.20 s and the UTC times are good to about ±1 s. The Ponui
  flights of March 2025 show lags of 4 to 7 s, so the lag depends on the software version and only
  the November values apply here. The positions do not depend on the clock; they come with the
  pulses.
- **Track.** `tracks.csv` and the unconfirmed pulses' positions are interpolated from the
  positions logged with the confirmed pulses of all four detectors on the flight (Doris's
  included, since the drone's position does not depend on which tag was heard). A position is
  given only within 2 s of a logged one; the logged positions are at most 6.73 s apart while
  airborne, so a few track rows have no position (`track_source` is `none`).
- **Take-off point.** Nothing was heard on the ground before take-off, so the take-off point in
  `flights.yaml` is the median of the two positions logged on the vertical climb below 5 m. It
  is 2.2 m from the notebook's launch point (section 2).
- **Height above sea level.** None: there is no PX4 home height and no other flight from this
  spot. `drone_amsl_m` is empty in every file. The comparison uses the elevation model's ground
  at take-off plus 0.3 m plus `drone_above_takeoff_m` (contract section 9, gap 3), which does not
  need it.
- **Attitude** is as logged with the pulses; no PX4 log to check it against. On the 2025-11-21
  flights the same fields matched PX4's to a median 0.00°.

## Radio and antenna setup

**The same as the 2025-11-21 Cumbria flights in every recorded respect.** The same Airspy Mini
(serial 0x10A862DC344C5563), started with `airspy_rx -f 173.398000 -a 3000000 -h 21`, the same
detector settings apart from frequency (30 ms pulses, 3 per group, ±0.06 s, false-alarm
probability 0.01), the receiver inside the drone's RF shield with the common-mode choke (fitted on
every flight from 2025-11-18 to 2025-11-24), and the PHW150C whip trimmed to about 173 MHz on 15 ft
of RG-316 (`checks_output.txt` section 5; `flights.yaml`). The noise in flight was a median -160.1
dBm/Hz, inside the 2025-11-21 flights' range of -156.6 to -162.2. The receiver was tuned to
173.398 MHz here, against 173.705 MHz the next day. The channelizer logged 3 buffer resets during
the session; the 2025-11-21 flights logged none except two on the range line before take-off.

So this flight can share the Cumbria setup's offset in the comparison. The collar is another
transmitter, of unrecorded make and power, so it needs its own per-tag offset like every tag.

The pulse log has the `# 7` header and 21 fields per record, as on 2025-11-21, and the drone's
controller log is `MavlinkTagController.log`, as there. The detector's own formula holds on every
pulse with a 113-sample window (section 3), as for the 2025-11-21 flights.

## How far the collar was heard

From `checks_output.txt` section 7, by the Cumbria method: the seconds the drone spent in each
ground-distance band more than 5 m above take-off, from `tracks.csv`, over the collar's train
period of 1.0071 s, against the primary detector's pulses binned by their own position.

| Ground distance from the collar | 0-25 m | 25-50 | 50-75 | 75-100 | 100-150 | 150-200 | 200-300 | 300-400 | 400-500 |
|---|---|---|---|---|---|---|---|---|---|
| Heard / expected | 11/11 | 48/47 | 84/86 | 160/169 | 174/175 | 148/147 | 184/185 | 36/36 | 16/20 |

Shares slightly above 100% come from binning the track and the pulses separately. The farthest
pulse came from 441 m, the edge of the flight. The ten strongest pulses centered 42 m southeast
of the collar, the downhill side (section 6 and below).

## Receiver saturation

**No sign of clipping.** The strongest pulse reached SNR 66.2 dB and -93.0 dBm/Hz, about -78 dBm at
the receiver input (signal density plus 15.2 dB for one bin; section 8). 119 pulses exceed -90
dBm, the top of the receiver's bench-tested range. The ten strongest fall off without piling up
at one level (-93.0, -93.0, -94.4, -94.6, -94.8 ...), and the noise logged with the five
strongest, -159.4 to -159.1 dBm/Hz, is within 1 dB of the flight's median, so the noise did not
rise with the signal. That matches the 2025-11-21 surveys, whose tag B reached about -76 dBm with
the same receiver and setting.

## Could the collar have moved?

Not during the flight, very probably. A shed collar has no animal to move it. It pulsed at its
mortality rate the whole flight, which wildlife collars typically switch to after lying still for
some hours (this collar's trigger time is not recorded). The day before, the notebook already
listed "Hazel's dropped collar 54.27464, -2.9636", 12.9 m from where it was found. The time it was
found is not written: "11:06am" comes before the flight in the entry, so it is probably when the
scan was planned, and the finding was after the flight landed at about 11:35. Michael (2026-12-07): he
found it with a handheld receiver under leaf litter, where he could not see it, and the line
"found after rate change when ..." notes that he found it when he bumped it and its pulse rate
changed.

## The found position

Three records, all within 13 m (`checks_output.txt` section 11):

| Source | Latitude | Longitude | From the notebook's found position |
|---|---|---|---|
| Notebook p7R, 2025-11-20, "Found tag @" | 54.274651 | -2.963797 | (used) |
| MapLog.xlsx, sheet Record, 2025-11-20, "Hazel Position" | 54.274651 | -2.963847 | 3.3 m west |
| Notebook p7R, 2025-11-19, "For tomorrow ... Hazel's dropped collar" | 54.27464 | -2.9636 | 12.9 m east |

The notebook's found position is used. The MapLog row differs only in the fifth decimal of
longitude, which looks like a transcription difference; which is right was not checked. The position
was measured with the GPS on Michael's watch (Michael, 2026-12-07). Where the 2025-11-19 position
came from is not recorded.

## The slope

**About 27°, falling to the southeast, from Copernicus GLO-30** (section 11). The 1 m lidar tile
for the spot, SD38ne, is not in the data folder, and the notebook says nothing about the slope, so
the 30 m surface model is all there is. The slope is Horn's 3 by 3 finite difference over GLO-30's
27 m by 31 m cells, so it is the average over roughly 60 by 90 m, and GLO-30 is a surface model
that includes trees. GLO-30 puts the collar 20 m below the launch point, 95 m west of it. With
the drone at 60 m above take-off, it was about 80 m above the collar. The 1 m lidar would give the
slope at the collar itself.

## Elevation coverage

From `checks_output.txt` sections 10 and 11. The bounding box of the collar, the launch point and
the whole track is latitude 54.272796 to 54.276336, longitude -2.969775 to -2.961124, 564 m
east-west by 394 m north-south; in British National Grid, E 336945 to 337514, N 486783 to 487169.
Every straight line from the collar to the airborne drone lies in one Environment Agency 1 m
lidar tile, **SD38ne**, and so does the box plus 1 km on every side. The spot is inside no
existing site: 4.2 km south of `cumbria-graythwaite`'s south edge (54.312) and 14.0 km south of
`cumbria-ambleside`'s. A new site, or the Graythwaite site extended south to about 54.26, would
need SD38ne; the data folder has the six SD39 and SD49 tiles only.

## Assumptions

1. The collar lay at the notebook's found position throughout the flight.
2. It lay at 0 m above the ground.
3. The session-start lag was 0.91 s, the median of the next day's four.
4. The position is WGS84; the notebook does not say.

## What is missing for a fair comparison

1. **The PX4 log.** Without it the UTC is good to about ±1 s, there is no height above sea level,
   and the track is interpolated from the pulse log. `log_176` or earlier, if still on the flight
   controller's card, would be the place to look.
2. **The 1 m lidar tile SD38ne**, for the slope at the collar and the terrain between it and the
   drone.
3. **How the found position was measured**, and the collar's make and transmit power.
4. **How the collar lay.** A collar on a slope has its antenna in some direction that nobody
   recorded.

## How this was verified

`scripts/checks.py` computes every number above from the dataset, the raw logs and, for the slope,
GLO-30. Sections 1 to 10 are the shared checks: the clock (from the names, since there is no PX4
log to fit), the detector formula, the pulse intervals, the receiver and detector settings and log
format, the flight against the found position, pulses heard against distance, the strongest
pulses, the flight times and the bounding box. Section 11 compares the position records, names
the lidar tiles, tests the site bounds and computes the slope. `build_dataset.py --check`
confirms the files re-create byte for byte. Not checked by any script: the reading of the
notebook, the setup facts from the hub's documents, and anything only a PX4 log could show.
