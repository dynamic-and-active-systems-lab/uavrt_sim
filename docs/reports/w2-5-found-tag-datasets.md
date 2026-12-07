# w2-5-found-tag-datasets: validation datasets from three found tags

**Status:** Done. **Date:** 2026-12-07. **Branch:** w2-5-found-tag-datasets.
**Commit:** 78d3ba7 (datasets), then this report. **Pull request:** see the branch's draft pull
request.

## What was built

Two validation datasets in the Cumbria format, each re-created byte for byte by its build with
`--check`:

- **`validation/ponui/`**: 1,782 confirmed pulses from six kiwi searches on Ponui Island, three on
  2025-03-20 over a bird with the CH19 tag, later found under a bush, and three on 2025-03-23 over
  Mauri, later found in a burrow (local dates). The first 2025-03-20 flight is marked
  `tag_position_known: false`, as the brief asked; its peak was 144 m from where the bird was
  found.
- **`validation/cumbria-dropped-tag/`**: 868 confirmed pulses from one search on 2025-11-20 over
  Hazel's shed collar, found on a slope about 27° steep. No PX4 log exists for this flight, so its
  clock comes from the file names and `drone_amsl_m` is empty.

Each folder has `pulses.csv`, `secondary_detector_pulses.csv`, `unconfirmed_pulses.csv`,
`tracks.csv` (1 Hz), `flights.yaml`, a hand-written `tags.yaml`, `checks_output.txt`,
`SHA256SUMS`, `requirements.txt`, a README and `scripts/`. The columns and units are Cumbria's,
with no column added. `flights.yaml` adds `kind: search`, `tag_position_known`, each flight's
receiver command and serial, and its detector settings, read from the flight's own logs.

The build and checks code is shared between the two folders. It lives in
`validation/ponui/scripts/foundtag.py` and `foundtag_checks.py`, adapted from the Cumbria build,
and each folder's `config.py` holds its hand-entered facts with sources.

Three findings matter beyond the datasets:

1. **The Ponui radio setup differs from Cumbria's in the antenna pattern, not only the level.**
   The whip was untrimmed (resonant near 144 MHz, flown at 160 MHz), and the receiver hung
   outside the RF shield with no choke, at gain 20. The noise in flight was 13 dB higher.
2. **Ponui's GPS heights above sea level are off by up to 12 m, and the height above take-off
   drifted up to 6.8 m by landing.** The contract's terrain method avoids the first but not the
   second.
3. **The 1.000 s pulse rate is the tags' mortality mode.** The Cumbria notebook of 2025-11-17
   says so. That explains why the test tags switched to 1.007 s on 2025-11-21's last flight, which
   task w2-4 could not. Hazel's collar pulsed at the same 1.007 s.

## Answers to the brief's questions

**Radio and antenna setup.** Every flight in both datasets used the same Airspy Mini (serial
0x10A862DC344C5563, read from each flight's `airspy_rx.log`). The same PHW150C antenna hung on
15 ft of RG-316 at both sites, so the hang length was the same as far as anything records. Within
each dataset nothing recorded changed between flights (`checks_output.txt` section 5 of each).
The setups compare as follows:

| | Ponui, March 2025 | Cumbria dropped tag, 2025-11-20 | Cumbria test tags, 2025-11-21 |
|---|---|---|---|
| Whip | untrimmed, resonant near 144 MHz | trimmed to about 173 MHz | the same |
| Receiver | outside the shield on a USB extension with two ferrites; no choke | inside the shield; choke | the same |
| Gain preset | 20 | 21 | 21 |
| Detector pulse width | 20 ms | 30 ms | 30 ms |
| Frequency | 160.17 and 160.31 MHz | 173.40 MHz | 173.71 and 173.87 MHz |
| Noise in flight, dBm/Hz | -145.3 to -146.3 | -160.1 | -156.6 to -162.2 |

The Ponui facts come from the hub's `testing/2025-03-ponui-usb-ferrites/README.md` and the whip
history in `aircraft/NAU_VHF_DRONE.md`. The gain, frequency and pulse width come from each
flight's logs. The dropped-tag flight matches the 2025-11-21 setup in every recorded respect, so
it can share that setup's offset. Ponui needs its own. The untrimmed whip should be expected to
change the pattern: the hub's notes put its extra noise down to current on the coax, which would
make the coax radiate too. That was not measured.

Michael expected a much weaker signal at Ponui. The noise is 13 dB higher, so SNR is lower. The
signal density at the strongest CH19 pulses, -91.2 dBm/Hz, is close to Cumbria tag B's -90.8, but
it came from 24 to 32 m away against tag B's 63 m or more. At equal distance, free space would put
CH19 about 7 dB lower.

**Whether each tag could have moved.**
- *CH19 (Ponui, 2025-03-20)* is a live bird. On flight 2 it was probably elsewhere. That flight's
  strongest pulses centered 144 m north of the found position. In 29 s within 50 to 100 m of the
  found spot with a clear bare-earth line of sight, it heard nothing, where flights 3 and 4 heard
  the tag at that range. The team searched on foot for an hour in between. Vegetation could also
  explain the silence; that was not checked. Flights 3 and 4 peaked 40 m and 14 m from the found
  position. When it was found is not recorded, only that it was after the last flight.
- *Mauri (Ponui, 2025-03-23)* was in a burrow by day, found about 10 minutes after the last flight
  landed. Flights 2 and 3 peaked 47 m and 19 m away. Unlikely to have moved.
- *Hazel's collar* is a shed collar. It pulsed at its mortality rate all flight and had been
  recorded 12.9 m away the day before. Not moved during the flight, very probably.

**TagTracker version and log format.** The March 2025 logs are in the same format as the Cumbria
logs: the `# 7` header with 21 fields per record, and 12-field detector rows. So the pinned reader
and the build read them unchanged. Three differences were handled:
- The drone's controller log is `MavLinkController.txt`, not `MavlinkTagController.log`. The
  build reads the receiver command from either.
- The session-start lag is 4.0 to 6.9 s at Ponui against 0.65 to 1.78 s in November. It is not
  used at Ponui, but it means the November value is the right one for the dropped-tag flight.
- The PX4 log file names are not UTC, so they were paired by GPS time.

No log records either program's version.

**Pulses heard against distance** (`checks_output.txt` section 7 of each):
- *Hazel's collar* was heard on 95 to 103% of expected pulses in every band to 400 m, and 81% at
  400 to 500 m.
- *Ponui* heard far less and patchily: 44 to 103% per band within 100 m on the flights that
  came close, and 3 to 69% at 200 to 300 m.
- *CH19, flight 2* heard 0 of 25 expected pulses at 50 to 100 m.

The Ponui flights were low, about 30 m above ground, and often behind terrain.

**Receiver saturation.** None seen.
- *Ponui's strongest pulses* reached about -74 dBm at the receiver input (130 pulses above
  -90 dBm), all on 2025-03-20's flight 4.
- *The collar's strongest* reached about -78 dBm (119 pulses above -90).

In both, the ten strongest fall off smoothly without a ceiling, and the noise logged with the
strongest pulses is the flight's median. The receiver was never bench-tested above -90 dBm, and
at Ponui it ran at gain 20.

**Elevation coverage.**
- *Ponui:* every flight lies inside `sites/ponui/site.yaml`'s placeholder bounds. Every line from
  a found position to the drone lies in LINZ tiles `BA33_10000_0503` and `0504`, both already in
  the data folder. Proposed bounds and reference are under "For the coordinator".
- *Cumbria dropped tag:* the collar, the launch point, the track and every line between them lie
  in Environment Agency tile **SD38ne**, which is not in the data folder. The spot is in no
  existing site: 4.2 km south of `cumbria-graythwaite`'s south edge. Bounding boxes per flight
  are in each README.

**The slope at the collar.** About 27.5°, falling to the southeast (129°), from Copernicus
GLO-30 by Horn's method. That is the slope over 27 m by 31 m cells of a surface model that
includes trees, not the ground at the collar. SD38ne is not in the data folder, and the notebook
says nothing about slope. GLO-30 puts the collar 20 m below the launch point, 95 m west of it.
The collar's ten strongest pulses centered 42 m downhill from it.

## How it was checked

- **Byte-for-byte rebuild.** `python scripts/build_dataset.py --check` re-created all five files
  of each dataset from the raw logs.
- **Cross-checks.** `scripts/checks.py` in each folder printed the numbers above; the output is in
  `checks_output.txt`. Its sections:
  - **Clock.** Logged positions against the PX4 track, a median 0.28 to 0.60 m. The fit on each
    half of a flight agrees within 0.19 s. Two pairs of flights shared one boot of the drone
    computer, and their separately fitted offsets agree to 0.01 s and 0.25 s.
  - **Heights and attitude against PX4.** Medians 0.03 m and under 0.1°.
  - **The detector's own formula.** It holds on every pulse with a 75-sample window at Ponui and
    113 at Cumbria.
  - **The rest.** Pulse intervals per detector; receiver commands, serials and detector settings
    from the raw files; distances and bearings by the WGS84 geodesic (pyproj); lidar and GLO-30
    look-ups (rasterio); line of sight over the LINZ lidar; tile names; site bounds read from
    `sites/*.yaml`.
- **Offline tests.** `python -m pytest -m "not network"`: 526 passed. No test reads these
  datasets yet.
- **Not checked by any script:**
  - the reading of the notebooks, by eye from the scans;
  - the setup facts taken from the hub's documents;
  - what the birds were under, from the brief;
  - the LINZ tile-naming rule, derived from the four tiles held rather than LINZ's index;
  - the GLO-30 slope against the ground, since no 1 m tile is held.

## For the coordinator

1. **Shared code was copied, not imported.** `validation/ponui/scripts/foundtag.py` reuses the
   reading, clock-fit and writing functions of `validation/cumbria/scripts/build_dataset.py`
   (commit 5602c1b), and `cumbria-dropped-tag/scripts/checks.py` copies `os_tile` from
   `checks_range.py`. Importing them was not practical: every folder's scripts import a module
   named `config`, so importing the Cumbria build would load the wrong one. Two small changes
   were needed for these flights:
   - the clock fit selects airborne pulses by |height above take-off| > 5 m, since the Ponui
     flights went below their take-off points;
   - confirmed pulses from detectors listening for another animal are left out.

   A `validation/common/` module that takes its config as an argument would let all three
   datasets share one copy; the dropped-tag scripts already import from `../ponui/scripts/`.
2. **Ponui site.** The placeholder bounds reach 1.5 km past the east edge of the four LINZ tiles
   held. I propose:
   - bounds: south -36.895, north -36.875, west 175.170, east 175.195;
   - reference point: -36.8850, 175.1825.

   Those bounds plus a 1 km margin stay inside `BA33_10000_0403`, `0404`, `0503` and `0504`, and
   all lines used here lie in `0503` and `0504`. The clutter class (scrub, 4 m) is still a guess;
   CH19 was under bush in a swamp.
3. **Cumbria dropped tag.** It needs EA tile **SD38ne** and a site: a new one, or Graythwaite
   extended south to about 54.26. SD38ne also covers the long-range flight's southern legs that
   task w2-4 flagged.
4. **For the comparison:**
   - Fit one setup offset for Ponui, separate from Cumbria's, and expect its pattern to differ.
   - The dropped-tag flight can share the 2025-11-21 setup's offset.
   - Skip flights with `tag_position_known: false`.
   - Use contract section 9, gap 3, for heights everywhere. `drone_amsl_m` is empty for the
     dropped tag and up to 12 m off at Ponui.
   - At Ponui even the gap 3 method carries the height estimate's drift, up to 6.8 m by landing
     on 2025-03-23's flight 2.
5. **The Cumbria README's open question is answered.** "The tags changed their pulse interval"
   guessed at a mortality mode. The notebook confirms it (2025-11-17, p3R: "Should be 1505
   ms/pulse normal and 1000 ms/pulse"; p3L: "Mortality"). If `validation/cumbria/` is edited
   again, that can replace the guess.
6. **Packages:** none added. Both folders' `requirements.txt` list Cumbria's.

## For Michael

1. **How and when were the three found positions measured** (phone, handheld GPS, watch)? None of
   the entries says, and the closest passes were 2 to 40 m away.
2. **CH19.** The notebook says the bird found at -36.887851, 175.184943 "wasn't Hakopa. It was a
   different bird w/ CH 19 tag -> bird M…", and the name is hard to read. Is that the bird under
   the bush? The brief says the later flights "showed the bird further west", but their peaks lie
   140 m south of flight 2's peak and only 14 to 40 m from the found spot. Do you mean something
   else by west?
3. **Mauri's time.** Is "11:32 pm" on p13L 11:32 am?
4. **Hazel's collar.** Where did the 2025-11-19 position (54.27464, -2.9636) come from? What does
   the faint line after "found after rate change when" say? And is there a PX4 log of 2025-11-20
   anywhere, perhaps `log_176` or earlier on the Cube's SD card?
5. **The transmitters' makes and powers:** the kiwi tags, and Hazel's collar (Lotek?).
6. **A gain-20 bench run of the Mini** would remove the 1 to 2 dB doubt in the Ponui noise
   values.
