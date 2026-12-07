# Ponui found-tag validation dataset

1,782 confirmed pulses from six drone flights over two radio-tagged kiwi on Ponui Island, New
Zealand, in March 2025. Each bird was searched for with the drone and then found on the ground,
so its position is known afterwards: one under a bush (three flights on 2025-03-20, local date)
and one in a burrow (three flights on 2025-03-23). On the first of the 2025-03-20 flights the
bird was probably somewhere else, so that flight is marked as one where the tag's position is
not known. The files, columns and units are those of `validation/cumbria/`, whose README explains
the method in full; this one says where these flights differ.

Three things matter most for a comparison:
- **The radio setup differs from Cumbria's.** The receiver ran one gain step lower, hung outside
  the drone's RF shield without a choke, and fed an antenna whip that had not been trimmed for
  these frequencies. The noise floor in flight was about 13 dB higher ("Radio and antenna setup").
- **The flights followed the terrain.** They flew about 30 m above the ground into a gully and a
  swamp, often below their own take-off point, so the height above take-off goes negative
  ("Heights").
- **The GPS heights above sea level are poor here.** Three take-offs from one spot read 11.5 m
  apart. Use the elevation model's ground at take-off instead, as the contract says.

The raw logs were read where they are, in Michael Shafer's OneDrive under `FLIGHT_TESTING_DATA/`,
and were not copied into this repository.

## Files

| File | What it holds |
|---|---|
| `pulses.csv` | Confirmed pulses from each flight's primary detector, one row per pulse the tag sent and the drone heard. Use this one. |
| `secondary_detector_pulses.csv` | Confirmed pulses from the secondary detectors. Mostly noise. |
| `unconfirmed_pulses.csv` | Every unconfirmed detection in the drone's detector logs, positioned from the PX4 log. |
| `tracks.csv` | Each flight's position, heights and attitude once a second, from the PX4 log. |
| `flights.yaml` | Each flight's files, times, take-off point, receiver command and detector settings, and whether the tag's position is known during it. Written by the build. |
| `tags.yaml` | The two tags: frequency, measured pulse interval, found position, its source, what the bird was under, and whether it could have moved. Hand-written, each value sourced. |
| `checks_output.txt` | Output of `scripts/checks.py`: every number this README quotes. |
| `SHA256SUMS` | Hashes of the five generated files. |
| `scripts/config.py` | Every hand-entered fact the build uses, each with its source. |
| `scripts/foundtag.py` | The build itself, shared with `validation/cumbria-dropped-tag/`. |
| `scripts/build_dataset.py` | Runs the build for this dataset; `--check` rebuilds and compares. |
| `scripts/foundtag_checks.py`, `scripts/checks.py` | The cross-checks: shared sections 1 to 10, and Ponui's elevation coverage in section 11. |
| `requirements.txt` | The packages, the same as Cumbria's. |

A **detector** is one instance of the drone's pulse-detection program, listening on one
frequency for one pulse interval. Each tag had two: one set for 1.333 s between pulses and one
for 2.000 s. The tags actually pulsed every 1.29 s, inside the 1.333 s detector's ±0.06 s
allowance, so that one is the **primary detector** (ids 12 and 24) and the 2.000 s one the
**secondary** (13 and 25). The primary detector heard 86 to 380 pulses per flight at a median
SNR of 14 to 33 dB; the secondary 2 to 20, at -0.2 to 4.1 dB (`checks_output.txt` section 4).
A **confirmed** pulse is one the detector found in a group of three that lined up with the
group before; only those reach the ground station's log. "Tag id" in the files is the detector
id.

## Rebuilding it

```bash
cd validation/ponui
source ../../.venv/bin/activate          # or any Python 3.10+ with requirements.txt installed
python scripts/build_dataset.py --check  # rebuilds in a temporary folder and compares
python scripts/build_dataset.py          # or overwrite the files
python scripts/checks.py > checks_output.txt
```

The scripts need the raw logs and `uavrt_postflight`'s pulse-log reader (commit `4844f61`), found
as for Cumbria; set `UAVRT_FLIGHT_DATA` and `UAVRT_POSTFLIGHT_PY` if they are elsewhere.
`checks.py` reads the LINZ lidar and GLO-30 tiles from `~/uavrt_sim_data/ponui/` (or
`UAVRT_SIM_DATA`) with rasterio, and skips those lines if they are missing.
`build_dataset.py --check` re-created all five files byte for byte on 2026-12-07, with Python
3.12, numpy 2.5.5 and pyulog 1.4.0.

## The flights

Dates are local (NZDT, UTC+13). The ground station names its logs in UTC, so a morning flight on
2025-03-20 has a UTC date of 2025-03-19. The notebook is `2025-03-NZ-Notebook Record/New Zealand
Field Notebook Record.pdf`, read by eye; "p9R" is the right-hand page of PDF page 9.

**2025-03-20, the bird with the CH19 tag (160.310 MHz).** The day's list (p9L) has "19 Hakopa
160.31". Four pulse logs exist. The first, `Pulse-2025-03-19-20-43-41-207` ("Flying to find
Hakopa ... RTL because launch site was closer"), is left out on Michael's instruction. Then:

- Flight 2: "Second flight @ 36.885781, 175.183456. Flew both sides PKG + Red Stony Gully. Got
  strongest pulses just on west side of ridge (PKG side) @ top. Will track manually." Then "Search
  for ~1 hr. Couldn't locate. Came to other side of gully to launch + see drone w/ more refined +
  slower scan. Launch 36.888374, 175.185119".
- Flight 3: "One flight scanning east side PKG. Pulses strongest @ bottom in swampy area."
- Flight 4: "Reset + flew refined mission to map swamp."
- Found (p8R, bracketed with "Wrong page - move 2 pgs up", matching the bracket on p9R after
  flight 4): "Tracked w/ Stephen but bird @ 36.887851 175.184943 wasn't Hakopa. It was a
  different bird w/ CH 19 tag -> bird Meriam". The bird's name is hard to read. So the tag the
  drone heard was CH19's frequency, worn by a bird other than the one on the day's list. Michael
  (2026-12-07): the individuals were mixed up that day, but the frequency was right, so the radio
  data belong to the bird that was found.

**2025-03-23, Mauri (160.1716 MHz).** p12R: "Come to Kauri to get broader scan. Found Mauri @
160.171 (CH 5 is @ 160.170). Launch @ 36.888781, 175.179775." Then flight 1, "Planned big scan.
Got pulses but plan was too far east. RTL to replan."; flight 2, "Got good map. Flew 4 batts.
Returned after 17:16 + 8:00 min (previous flight)", which matches the PX4 logs' 17.2 and 7.7
minutes in the air; flight 3 (p13L), "Planned refined plan, got good map". Found: "Walking to try
to localize 11:32 pm. Tracked Mauri to 36.886383 175.178570".

| Flight id | Pulse log | PX4 log | Drone's log folder | Tag position known | Closest to the found position | Ten strongest pulses centered |
|---|---|---|---|---|---|---|
| `ponui-2025-03-20-flight-2` | `Pulse-2025-03-19-21-11-08-338` | `log_90` | `Logs-Detectors-2025-03-19_03-13-23` | no | 66 m | 144 m N of it |
| `ponui-2025-03-20-flight-3` | `Pulse-2025-03-19-23-13-47-865` | `log_91` | `Logs-Detectors-2025-03-19_03-44-48` | yes | 40 m | 40 m NE |
| `ponui-2025-03-20-flight-4` | `Pulse-2025-03-19-23-34-26-893` | `log_93` | `Logs-Detectors-2025-03-19_04-05-27` | yes | 2 m | 14 m NNE |
| `ponui-2025-03-23-flight-1` | `Pulse-2025-03-22-21-22-49-155` | `log_106` | `Logs-Detectors-2025-03-22_04-17-55` | yes | 108 m | 147 m ESE |
| `ponui-2025-03-23-flight-2` | `Pulse-2025-03-22-21-39-27-783` | `log_107` | `Logs-Detectors-2025-03-22_04-34-33` | yes | 6 m | 47 m SSE |
| `ponui-2025-03-23-flight-3` | `Pulse-2025-03-22-22-09-11-170` | `log_108` | `Logs-Detectors-2025-03-22_05-02-04` | yes | 22 m | 19 m SSE |

"Ten strongest pulses centered" is the mean position of the ten pulses with the highest signal
density (`checks_output.txt` section 6): a rough check that the flight heard the tag where it was
found. Day 8's flight 1 never came closer than 108 m, so its peak is just the nearest edge of its
coverage.

The pulse logs are in each day's `HERELINK LOGS/TagTracker Daily/Logs/` (day 5) or
`HERELINK_LOGS/TagTracker Daily/Logs/` (day 8), the drone's folders in `DRONE LOGS/` or
`DRONE_LOGS/`, and the PX4 logs in `Flight Controller Logs/2025-03-34-Offload/`. The PX4 logs'
file names are not UTC (they carry the controller's clock at boot, and say 2025-03-20 09:52 for a
flight at 20:43 UTC on the 19th), so each was matched by its GPS time: it arms 5 to 46 s after
its pulse log's file name. `log_92`, between flights 3 and 4, was armed for 11 s and never left
the ground (`checks_output.txt` section 1). `log_89` is the left-out first flight.

## How the derived values were made

As for Cumbria: the drone computer's clock was set wrongly at each boot (here 17 to 20 hours
off), and each flight's offset to UTC is the shift that lays the track logged with the pulses
onto the PX4 log's track. The logged positions then sit a median 0.28 to 0.60 m from the PX4
track. Fitting each half of a flight separately moves the offset by at most 0.19 s. Two pairs of
flights ran on one boot of the drone computer: the gap between their folder names equals the gap
between their pulse logs' names, to the second. So they share one clock, and their separately
fitted offsets agree to 0.01 s (day 5, flights 3 and 4) and 0.25 s (day 8, flights 1 and 2),
which checks the fit independently (`checks_output.txt` section 1). UTC times are good to about ±0.3 s, as for
Cumbria.

`drone_amsl_m` is the PX4 home height plus the logged height above take-off. It equals PX4's own
altitude at each pulse to a median of 0.03 m or better (section 2). Logged roll, pitch and yaw
match PX4's to a median under 0.1°.

`noise_dbm_per_hz` uses Cumbria's conversion, `10·log10(noise_psd) − 59.81`. That calibration was
made at gain 21; these flights ran at gain 20, and the hub's notes
(`testing/2025-03-ponui-usb-ferrites/README.md`, result 5) put the Ponui values 1 to 2 dB low as
a result. The column was kept on the same conversion so it means the same thing in every dataset.

The detector's own formula holds on every pulse and gives a 75-sample window, as its 20 ms pulse
setting implies (Cumbria's 30 ms gives 113). So one frequency bin here is 50 Hz wide, 17.0 dB
above a density, against Cumbria's 33.2 Hz and 15.2 dB (section 3). Signal density, `snr_db +
noise_dbm_per_hz`, does not depend on the bin; SNR does, which is one reason SNR is not
comparable between the datasets.

## Heights

**The flights followed the terrain at about 30 m above the ground.** The mission plans in the
ground station's `Missions/` folder (for example `PKG_swamp_scan.plan`) are QGroundControl surveys
with "distance to surface" 30.48 m (100 ft), written as waypoints in absolute height. Which plan
each flight flew was not matched. By the contract's method (section 9, gap 3: lidar ground at
take-off + 0.3 m + height above take-off), the drone flew a median 27 to 33 m above the LINZ lidar
ground on the 100 ft flights and 44 to 49 m on day 8's first two (`checks_output.txt` section
11). The launch points sat on ridges, so the drone spent much of each flight below its take-off
point: height above take-off ran from -48 m to +75 m.

**The GPS heights above sea level are off by up to 12 m.** Day 8's three flights took off from
points within 1 m of each other and read 78.89, 75.82 and 67.42 m. Against the LINZ lidar ground
(NZVD2016) at the take-off points, the GPS heights read 0.7 to 12.1 m high (section 2). The
difference between the receiver's geoid model and NZVD2016 was not computed; it would be one
number for all six flights, so it cannot explain an 11.5 m spread at one spot. GPS vertical error
can. So `drone_amsl_m` should not be used with the lidar terrain
here. The contract's method avoids it.

**The height above take-off drifts too.** Day 8's flight 2 landed back on its take-off point
reading -6.79 m; three other flights read -0.04 to -1.72 m at landing (section 2). Over a 17
minute flight, then, the drone's height above the ground can be several meters off, and the
contract's method inherits that. The lowest point of that flight comes out 6.5 m below the lidar
ground for this reason.

## Radio and antenna setup

Every flight used the same Airspy Mini (serial 0x10A862DC344C5563, the same unit as in Cumbria),
the command `airspy_rx -f <tag frequency> -a 3000000 -h 20`, and the same detector settings apart
from frequency (`checks_output.txt` section 5). Nothing recorded changed between the six flights.
The setup differs from Cumbria's in five ways. The first two change the antenna pattern, not
just the level, so they matter most:

| | Ponui, March 2025 | Cumbria, November 2025 | Source |
|---|---|---|---|
| Antenna whip | PHW150C, **untrimmed**: resonant near 144 MHz, flown at 160.2 to 160.3 MHz | the same model, trimmed with a NanoVNA to about 173 MHz, flown at 173.4 to 173.9 MHz | hub `aircraft/NAU_VHF_DRONE.md`, whip history |
| Receiver mounting | outside the RF shield on a USB extension with two snap-on ferrites, USB bulkhead not bonded, **no choke** | inside the shield, bonded SMA bulkhead, common-mode choke | hub `testing/2025-03-ponui-usb-ferrites/` and `2025-11-24-cumbria-mini-choke/` |
| Gain | preset 20 | preset 21 | each flight's controller log |
| Detector pulse width | 20 ms (75-sample window) | 30 ms (113) | `detector_<id>.config` |
| Noise in flight | -145.3 to -146.3 dBm/Hz | -156.6 to -162.2 | section 5; `validation/cumbria/README.md` |
| Unchanged | PHW150C on 15 ft of RG-316, hanging below the drone; same receiver unit, same PX4 build and GPS | | notebook p6R; PX4 log headers |

The hub's notes (`aircraft/emi-design.md`, item 8) explain the untrimmed whip's extra noise as
current driven onto the outside of the mismatched coax. If so, the coax radiates too, and the
antenna's pattern is not the whip's alone; that was not measured. The hub's same-day test (`testing/2025-10-17-antenna-tuning/`) measured 9.4 dB more
in-flight noise with an untrimmed whip and a weaker tag. The hang length, the coax below the
drone, was the same 15 ft at both sites as far as the records say. Whether it hung straight is
not recorded; at Cumbria Michael saw it trail 10 to 20° in wind (notebook, 2025-11-19).

Michael expected the Ponui signal to be much weaker. The noise is about 13 dB higher, so SNR is
lower. The signal itself is weaker, though less than the noise suggests. The strongest CH19
pulses reached -91.2 dBm/Hz, against -90.8 for Cumbria's strong tag B, but from 24 to 32 m away
(the drone 16 to 23 m above the bird's ground; `checks_output.txt` section 11) where tag B's
were 63 m or more (61 m up, 16 m or more sideways; `validation/cumbria/README.md`); at equal distance
free space would put CH19 about 7 dB lower. Mauri, in a burrow, peaked at -105.3 dBm/Hz from 44
to 54 m. The tags and frequencies differ too, so this is not a like-for-like comparison.

For the comparison: fit one offset for the Ponui setup, separate from Cumbria's. Expect the
pattern to differ as well, not only the level.

## TagTracker version and log format

**The March 2025 logs are in the same format as Cumbria's,** so the same reader and build read
them unchanged. Every pulse log has the `# 7` header and 21 fields per record (section 5), the
variant `uavrt_postflight` lists for builds from 2024 to 2026-04. The drone's detector logs have
the same 12-field rows. Three differences, all handled:

1. The drone's controller log is called `MavLinkController.txt`, not `MavlinkTagController.log`.
   Its content is the same; the build reads the receiver command from either.
2. The two programs start further apart: the session-start lag (the ground station's file-name
   time minus the drone's folder-name time minus the clock offset) is 4.0 to 6.9 s here, against
   0.65 to 1.78 s in Cumbria. It is not used here, since every flight has a PX4 log.
3. The folder names differ (`HERELINK LOGS` with a space on day 5).

Neither the ground station's nor the detector's software version is written in any log.

## How far the tags were heard

From `checks_output.txt` section 7. As for Cumbria: expected pulses in a distance band are the
seconds the drone spent in it in the air (by PX4's land detector) over the tag's interval;
heard pulses are the primary detector's, binned by their own position. Ground distance from the
found position.

| Flight | Farthest heard | Share heard |
|---|---|---|
| Day 5, flight 2 (position not known) | 326 m | 0 of 25 expected at 50 to 100 m; 30 to 86% at 150 to 400 m |
| Day 5, flight 3 | 245 m | 97% at 25 to 50 m; 44 to 90% at 50 to 200 m |
| Day 5, flight 4 | 108 m | 74 to 88% to 100 m; 51% at 100 to 150 m |
| Day 8, flight 1 | 253 m | 98% at 100 to 150 m, falling to 3% at 250 to 300 m |
| Day 8, flight 2 | 267 m | 56 to 95% to 75 m; 15 to 51% at 75 to 300 m |
| Day 8, flight 3 | 281 m | 86 to 103% to 100 m; 11 to 65% beyond |

Much less is heard here than in Cumbria, where the tags were heard on nearly every pulse to
1 km. These flights were low and behind terrain; section 11 counts, for day 5, how often the
ground blocked the line from the bird to the drone.

## Receiver saturation

**No sign of clipping.** The strongest pulses came on day 5's flight 4: -91.2 dBm/Hz, about -74
dBm at the receiver input (signal density plus 17.0 dB for one bin), with 130 pulses above -90
dBm, the top of the receiver's bench-tested range (section 8). The ten strongest fall away
smoothly (-91.2, -91.7, -92.0, -92.2, -92.3, -93.6 ...) rather than piling up at a ceiling. The
noise logged with the five strongest, -145.9 to -145.2 dBm/Hz, is the flight's median, so the
noise floor did not rise with the signal, as it did on the bench near a strong tone. Same caveat as
Cumbria: the receiver was never bench-tested above -90 dBm, and here it ran at gain 20. Day 8
peaked at about -88 dBm.

## Could the tags have moved?

- **CH19, day 5.** Flight 2's strongest pulses centered 144 m north of where the bird was later
  found. It flew within 50 to 100 m of that spot for 29 s with a clear line of sight over the
  bare-earth lidar and heard nothing there, where flights 3 and 4 heard the tag at that range on
  most pulses (section 11). Between flight 2 and flight 3 the team searched on foot for about an
  hour. Together these support Michael's view that the bird moved before flight 3, so flight 2 is
  marked `tag_position_known: false`. Vegetation, which bare-earth lidar leaves out, could also
  have blocked flight 2's view; that was not checked. Flights 3 and 4 peaked 40 m and 14 m from
  the found position. The time the bird was found is not written, only that it was after flight
  4, which landed at 12:44 local.
- **Mauri, day 8.** In a burrow by day, found about an hour after the first flight took off and
  about 10 minutes after the last landed ("11:32 pm" as written; Michael confirmed on 2026-12-07 that it is 11:32 am).
  Flights 2 and 3 peaked 47 m and 19 m from the found position. Unlikely to have moved.

## Elevation coverage

From `checks_output.txt` sections 10 and 11.

| Flight | Latitude | Longitude |
|---|---|---|
| Day 5, flight 2 | -36.888064 to -36.885213 | 175.183435 to 175.187865 |
| Day 5, flight 3 | -36.888391 to -36.886321 | 175.184551 to 175.187636 |
| Day 5, flight 4 | -36.888374 to -36.886876 | 175.184045 to 175.186130 |
| Day 8, flight 1 | -36.888781 to -36.881895 | 175.178570 to 175.182907 |
| Day 8, flight 2 | -36.888781 to -36.883918 | 175.178034 to 175.181432 |
| Day 8, flight 3 | -36.888781 to -36.885898 | 175.177686 to 175.180184 |

Each box covers the found position, the notebook's launch point and the whole track. All six lie
inside `sites/ponui/site.yaml`'s placeholder bounds. Every straight line from a found position to
the drone stays inside two LINZ tiles, `BA33_10000_0503` and `0504`, both already in the data
folder. The placeholder bounds are too big for the tiles held: their east edge, 175.25, lies
1.5 km east of the tiles.

Proposed instead: bounds south -36.895, north -36.875, west 175.170, east 175.195 (the flights'
box plus about 500 m), reference point -36.8850, 175.1825 (the box's center). Those bounds plus the
1 km margin the elevation code reads stay inside the four tiles in the data folder. The LINZ tile
names were computed from the sheet BA33 grid, read off the four tiles held; that rule was not
checked against LINZ's own index.

## Assumptions

1. The found positions are where the tags were during the flights marked as known. Neither how
   they were measured nor when is recorded.
2. Each tag sits at 0 m above the ground. Mauri was in a burrow, so somewhere below the surface;
   the depth is not recorded.
3. The gain-21 noise calibration is used at gain 20 (1 to 2 dB low, per the hub).
4. The positions are WGS84; the notebook does not say.

## What is missing for a fair comparison

1. **How and when the found positions were measured.** Not written. With a phone under bush, a
   few meters of error is plausible, and it matters on the closest passes (2 to 40 m).
2. **The tags' make, transmit power and pulse width.** Not recorded. The comparison's per-tag
   offset absorbs the power, but the absolute level cannot be checked.
3. **Vegetation.** The bird under a bush and the bush on the slopes around it are not in the
   bare-earth lidar. The site's clutter class is a guess.
4. **The antenna's real pattern with an untrimmed whip** on 15 ft of coax, and the coax's loss.
   Not measured.
5. **Absolute heights.** The GPS heights are off by up to 12 m, and the height above take-off
   drifts by up to 7 m by landing.
6. **A gain-20 noise calibration.** One bench run at gain 20 would remove the 1 to 2 dB doubt.

## How this was verified

`scripts/checks.py` computes every number above from the dataset, the raw PX4 logs and, where
present, the LINZ and GLO-30 rasters. It checks the file pairings and the clock (section 1),
heights and attitude against PX4 (2), the detector's formula (3), the pulse intervals and the
secondary detectors (4), the receiver and detector settings and the log format (5), each flight
against the found position (6), pulses heard against distance (7), the strongest pulses (8), the
flight times (9), the bounding boxes (10), and the site, tiles, terrain heights and lines of sight
(11). `build_dataset.py --check` confirms the files re-create byte for byte. Not checked by any
script: the reading of the notebook (by eye), the setup facts taken from the hub's documents,
and what the birds were under, which comes from Michael.

## Answers from Michael, 2026-12-07

- All found positions (CH19's and Mauri's here, and Hazel's collar in `validation/cumbria-dropped-tag/`)
  were measured with the GPS on Michael's watch, the same watch that gave the Cumbria test tags'
  positions.
- CH19: the individuals were mixed up that day, but the frequency was right, so the radio data
  belong to the bird that was found.
- Mauri: the notebook's "11:32 pm" is a typo for 11:32 am.
- The transmitters' makes and powers are not known.
