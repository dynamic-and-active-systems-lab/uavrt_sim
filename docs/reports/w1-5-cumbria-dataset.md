# w1-5-cumbria-dataset: Cumbria validation dataset

**Status:** Done. **Date:** 2026-12-06. **Branch:** w1-5-cumbria-dataset.
**Commit:** d1260f0 (the dataset; this report is the commit after it). **Pull request:**
https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/13 (draft).

## What was built

A clean dataset of 3,247 confirmed tag pulses from the 2025-11-21 survey near Graythwaite,
Cumbria, flown three times from one launch point at 200, 300 and 400 ft over two test tags
hidden under burrows. Field notebook entries 3 to 5 name these flights; they match Michael's
description. Each pulse has:

- **Time:** UTC to the millisecond, and the drone's own clock as logged.
- **Position:** the drone's position and its height above the take-off point, both as logged,
  plus a derived height above mean sea level.
- **Attitude:** roll, pitch and yaw as logged.
- **Signal:** the detector's SNR and noise level, with the noise also converted to dBm/Hz.

Everything is in `validation/cumbria/`:

- `pulses.csv` holds the primary detectors' pulses, one row per pulse.
- `secondary_detector_pulses.csv` and `unconfirmed_pulses.csv` keep the rest apart.
- `tags.yaml` and `flights.yaml` give the tags and flights, each value with its source.
- `scripts/` holds the build and check scripts.
- `README.md` covers provenance, assumptions and what is missing.

A **primary detector** is the detector instance set for the tag's real 1.505 s pulse interval
(ids 40 and 42). Each tag also had a **secondary detector** set for 1.000 s (ids 41 and 43),
whose extra detections turned out to be noise.

Findings:

1. **Height above sea level.** It is the PX4 home position's GPS height plus the logged height
   above take-off. That sum equals the PX4 log's own altitude to a median 0.00 m. The datum is
   the GPS receiver's mean sea level, not the ellipsoid. The GPS reads 4.7 to 6.5 m above the
   Environment Agency lidar ground at the take-off point, and 1.8 m differently from flight to
   flight at the same spot.
2. **Receiver saturation.** None seen. The receiver was the Airspy Mini at sensitivity gain 21,
   its maximum. Tag B's peaks fall with height (SNR 69.7, 67.3, 64.3 dB). At the same angle,
   the signal drops from 200 to 400 ft by at least what range alone predicts. The noise did not
   rise on the strongest pulses. The caveat: those pulses, roughly -76 dBm at the receiver
   input, are 14 dB beyond anything the Mini was bench-tested at.
3. **Clock.** The drone computer's clock was about 1.6 days wrong and reset at every boot. One
   offset per flight, fitted by matching tracks, lines the logged positions up with the PX4
   track to a median 0.6 m.
4. **The pulse-log reader.** It is `uavrt_postflight` commit `4844f61` (`readpulsetable.py`).
   That reader keeps only the first 16 fields, so roll, pitch and yaw were read separately and
   joined on tag and time.

## How it was checked

`scripts/checks.py` computes every number in the README from the dataset and the raw PX4
logs; its output is committed as `checks_output.txt`. The checks are:

- **Position and time.** Logged positions against the PX4 track at the fitted UTC time: median
  0.56 to 0.67 m, 95% within 2.3 m. Fitting each half of a flight separately moves the clock
  offset by at most 0.25 s.
- **Height.** The derived height against the PX4 global altitude: median 0.00 m, with 90% of
  pulses between -0.31 and +0.24 m.
- **Datum.** The lidar ground at take-off and the geoid separations from PROJ's grids (EGM2008
  53.25 m, ODN's geoid 52.67 m, EGM96 52.82 m). This check is optional and needs internet access
  for the grids.
- **Attitude.** Logged roll, pitch and yaw against the PX4 quaternion: median 0.00°, 90% within
  1°.
- **Detector formula.** The logged SNR, noise and score columns satisfy uavrt_detection's
  formula on every pulse and imply a 113-sample window. That confirms SNR + noise in dBm/Hz is
  the signal density.
- **Secondary detectors and repeats.** Their non-matching pulses (median SNR 0.6 and 2.3 dB)
  sit about 0.5 s off the real pulse train. The confirmed pulses missing from the ground
  station's log are, all but 1 to 3 per detector and flight, repeats 2 to 5 ms from a logged
  pulse.
- **Saturation.** Medians compared at the same depression angle across the three heights.
- **Re-creation.** `build_dataset.py --check` re-creates all four generated files byte for byte.
- **Tests.** `python -m pytest -m "not network"` passes (304 tests); this task adds none.

Not checked by a script:

- The field notebook was read by eye from the scan.
- The phone-photo heights (124 to 128 m at take-off) were read by hand.
- Which geoid model the GPS receiver uses.
- That the receiver stays linear above -90 dBm.
- Re-creation with a different numpy or pyulog version.

## For the coordinator

1. **The site file covers the wrong area.** `sites/cumbria-ambleside/site.yaml` sets the
   reference point to 54.43, -2.96 and bounds of 54.40 to 54.46 N. Every pulse, both tags and
   the take-off point lie at 54.3268 to 54.3307 N, -2.9707 to -2.9618 E, about 12 km further
   south, outside those bounds. Its lidar tiles (NY30, NY40) do not cover them either. In
   British National Grid everything falls in E 336,966 to 337,552, N 492,768 to 493,223: the
   Environment Agency tile SD39se. Task w1-1b fetched tiles for the wrong place. Suggested fix:
   - reference point at the take-off point (54.327978, -2.970650) or between the tags;
   - bounds a few kilometers around it;
   - tile SD39se plus its neighbors as far as the bounds reach;
   - perhaps renaming the site after Graythwaite.
2. **GPS height bias: anchor the heights to the lidar for this comparison.** The GPS heights
   are 4.7 to 6.5 m above the lidar ground at take-off (127.70, 125.89, 127.15 m against
   121.19 m on EGM2008). The GPS antenna is perhaps 0.3 m up on the landed drone, so the rest is
   GPS error. With lidar terrain, every pulse would then sit about 5 m too high above the
   ground. I recommend computing drone height as the lidar ground at the take-off point, plus
   the antenna's height on the landed drone, plus `drone_above_takeoff_m`. That height is
   relative to the take-off point, so it is unaffected by the GPS's absolute error, and it puts
   drone and terrain on one datum.
   - The case against: it uses an elevation model, which this task's brief ruled out for the
     dataset, and it trusts the lidar at one point.
   - Why it is your call: it decides contract section 9, gap 3.

   `pulses.csv` keeps the GPS-based height as briefed, and `drone_above_takeoff_m` makes the
   alternative a one-line change.
3. **The contract has no suffix for two quantities here.** I named them:
   - `noise_psd_iq2_per_hz`: the receiver's digital units, IQ sample units squared per hertz;
   - `drone_above_takeoff_m`: height above the take-off point, a third height reference besides
     `_amsl_m` and `_agl_m`.

   Section 1 could adopt or replace both names.
4. **What to compare.** The measured quantity is signal density in dBm/Hz, equal to `snr_db`
   plus `noise_dbm_per_hz`. Received pulse power is that plus about 15.2 dB for one 33.2 Hz
   frequency bin. That conversion is approximate, but a constant per-tag offset absorbs it.
5. **One constant offset per tag may not be enough.** At the same angle and height, tag B
   arrives 19 to 22 dB stronger than tag A with the drone steeply above (60 to 90°), but only
   7 to 13 dB stronger at shallower angles. Tag A's signal also falls only 2.0 to 3.7 dB from
   200 to 400 ft at angles below 60°, against 4.6 to 6.1 dB in free space. Either the burrows
   change the signal differently with angle, or tag A's position is off. DESIGN.md section 13's
   plan assumes the burrow loss is a constant; this data says to check that.
6. **Packages.** None added to `pyproject.toml`. `validation/cumbria/requirements.txt` lists
   `numpy`, `pyulog` 1.4.0 (pre-approved) and `pyyaml` (already a project dependency, used by
   `checks.py`). `pandas` was pre-approved but not needed. To read source documents during the
   task I also installed `openpyxl` (the field spreadsheets) and `pymupdf` (the scanned
   notebook) in this worktree's virtual environment only. No script uses them and no
   requirements file lists them.
7. **Network.** The optional lidar and geoid check in `checks.py` lets PROJ download geoid grids
   from its public server, cdn.proj.org, and skips itself without them.

## For Michael

1. **The flights.** Please confirm that notebook entries 3 to 5 of 2025-11-21 (the scans at 200,
   300 and 400 ft from the launch point at 54.327917, -2.970628) are the flights you meant.
2. **Tag positions.** How did Jess measure the tag positions (phone app, handheld GPS,
   something else), and how accurately? The notebook says only "Jess has positions". For tag B
   the notebook and MapLog.xlsx differ by 2.2 m (latitude 54.327254 against 54.327234); I used
   the notebook.
3. **The tags themselves.** What make and model were the two test tags, and what transmit
   power? Which way did their antennas point, and were the tags in a hollow below the
   surrounding ground?
4. **Antenna and cable.** Do you have the whip's resonant frequency, the SWR on the 15 ft
   RG-316, or that cable's loss at 173 MHz from Cumbria? Could any of it be re-measured on the
   same parts?
5. **Your elevation notes.** Where did the elevations in `Tag42_Above_60m_PROCESS.m` come from:
   388 ft at both tags, 415 to 416 ft at launch, so tags 8.5 m below the launch? The
   Environment Agency lidar puts tag A 0.7 m below the launch ground and tag B 1.5 m above it.
6. **Optional bench test.** Feed the Mini at gain 21 a tone of -80, -70 and -60 dBm. Tag B's
   strongest pulses reached roughly -76 dBm, and the bench test stopped at -90 dBm, so nothing
   has measured whether it stays linear up there.

## Coordinator's response

2026-12-06. Michael's answers to "For Michael", for the comparison task (w2-2) to use:

1. **Flights:** confirmed. Michael checked the launch point (54.327917, -2.970628) in Google
   Earth: it is where the three altitude surveys were flown from. Source: the scan
   `Scan from 2025-11-25 08_42_21 AM.pdf`, pages 9 and 10, in
   `FLIGHT_TESTING_DATA/2025-11-25-Cumbria-Processing/`.
2. **Tag positions:** probably measured by Jess with her phone's GPS. Michael's own positions came
   from his Garmin Instinct 1 watch. A 2.2 m disagreement is within the error he expects. Treat
   tag positions as good to a few meters, not better.
3. **The tags:** make, model and transmit power unknown. They were tucked under logs and rocks.
   Antenna direction unknown; the scenario uses horizontal polarization (contract section 6,
   rule 2), and transmit power is part of the per-tag offset the comparison fits.
4. **Antenna and cable:** no calibrated measurements at 173 MHz. Possible later.
5. **Elevations in `Tag42_Above_60m_PROCESS.m`:** likely picked from Google Earth at the tags'
   positions. The Environment Agency lidar supersedes them.
6. **Bench test of the Mini above -90 dBm:** not now; Michael is away from the bench. Until it is
   done, the comparison should flag pulses stronger than -90 dBm at the receiver input as outside
   the tested range rather than drop them.

Decisions on "For the coordinator": item 1 fixed by the new `sites/cumbria-graythwaite/` site
(#14); item 2 adopted, contract section 9 gap 3 closed; item 3's suffixes adopted; items 4 and 5
go into the comparison task's brief, including a check of whether the burrow loss varies with
angle.
