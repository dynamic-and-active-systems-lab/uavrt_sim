# w2-4-cumbria-range-flights: the range line and long-range flight added to the Cumbria dataset

**Status:** Done. **Date:** 2026-12-07. **Branch:** w2-4-cumbria-range-flights.
**Commit:** 5602c1b (the dataset; this report is the commit after it). **Pull request:** draft,
opened from this branch.

## What was built

The Cumbria dataset now holds five flights. The two added here are the day's first flight, a
**range line** flown at 200 and 400 ft out to 1.1 km from the two test tags, and its last, a
**long-range flight** 1.6 to 2.2 km from them. That adds 1,785 confirmed pulses to the surveys'
3,247 and the only measurements of these tags beyond 650 m. A new file, `tracks.csv`, gives all
five flights' position, heights and attitude once a second, so the pulses not heard can be
counted.

Every earlier row of `pulses.csv`, `secondary_detector_pulses.csv` and
`unconfirmed_pulses.csv` comes out byte for byte the same, with the new rows after them, and
no column was added to those files. `flights.yaml` now parses as YAML.

Files, all in `validation/cumbria/`:

- `scripts/config.py`: the two flights, with their sources.
- `scripts/build_dataset.py`: builds them and `tracks.csv`.
- `scripts/checks_range.py` (new): checks sections 9 to 15, run by `scripts/checks.py`.
- The regenerated outputs: `pulses.csv`, `secondary_detector_pulses.csv`,
  `unconfirmed_pulses.csv`, `tracks.csv`, `flights.yaml`, `SHA256SUMS` and `checks_output.txt`.
- `tags.yaml`, `README.md` and `requirements.txt`, updated by hand.

Two findings shape how the new flights can be used:

1. **The range line has no PX4 flight log.** None is in the archive or anywhere else in
   `FLIGHT_TESTING_DATA`. The only other morning log, PX4 log 177, is a 90 s hop to 7 m at
   09:56 UTC from the same launch point, ending in a low-battery failsafe: the photo flight
   (notebook entry 2). So for the range line:
   - UTC comes from the two programs' session-start file names, good to about ±1 s rather than
     ±0.3 s;
   - the take-off height above sea level is log 177's home height (118.03 m, 1.1 m away);
   - the track and the unconfirmed pulses' positions are interpolated from the positions logged
     with its own pulses.
2. **On the long-range flight both tags pulsed every 1.007 s instead of 1.505 s.** The detectors
   set for 1.000 s heard an unbroken train on each tag's own frequency (tag B: 646 pulses, 642 of
   645 spacings 0.97 to 1.05 s), heard only above 83 m, as a source 2 km behind terrain would be.
   The detectors set for 1.505 s heard 9 and 44 pulses, half of them noise. The README's rule is
   that the primary detector is the one set for the tag's real interval. On this flight that is
   ids 41 and 43, so `pulses.csv` holds those for this flight. The change came between 14:27 and
   15:33 UTC. Why is not recorded.

## Answers to the brief's questions

### What each flight did

Notebook quotes are from the scan `Scan from 2025-11-25 08_42_21 AM.pdf`, pages 9 and 10, read
by eye. Track numbers are from `checks_output.txt` section 12.

**Range line**, 09:35 to 09:49 UTC. The day opens "Launching from Graythwaite @ 54.323921,
-2.970614" and entry 1 reads "Scan over test tags 173.705, 173.874 / Jess has positions". The
notebook does not call it a range test. It was not flown at one height: from a launch point
331 m south-southwest of tag A and 439 m from tag B:

- at 200 ft, a leg north past tag A's west side (31 m at the closest, 123 m from tag B) to 412 m
  beyond tag A, and straight back;
- then at 400 ft, a leg southwest away from the tags to 1.0 km (A) and 1.1 km (B), and one
  straight 1.4 km leg northeast on course 43°. That leg runs toward and past both tags (75 m from
  A and 92 m from B at the closest) and ends 0.3 to 0.4 km beyond them.

That last leg is the straight distance test: one height, one line, toward both tags.

**Long-range flight**, 15:33 to 15:46 UTC. "Drove to 54.312693, -2.9847120 to do popup. Charged
batteries but rain started / Rain let off enough", then entry 6: "Popup to 400 ft. Got sig. Did
a few circles and then flew away to check range. Could lose sig from stronger tag @ 2.17 km. Got
weaker tag but intermittently." "Things I learned" adds "2) Range of system is at least 2.18 km
under test conditions today". The drone climbed to 125 m (410 ft) above a take-off point 1.88 km
from tag A and 1.99 km from tag B, flew circles within 0.5 km of it, and reached 2.14 km from A
and 2.25 km from B.

**The surveys** (entries 3 to 5) are as before: 61, 91 and 122 m, 14 to 615 m from the tags.

### Receiver and antenna settings

**No setting changed across the five flights, as far as anything recorded shows.** Every flight
used:

- the same Airspy Mini (serial 0x10A862DC344C5563);
- the same command, `airspy_rx -f 173.705000 -a 3000000 -h 21` (gain preset 21, the maximum);
- detector configuration files identical apart from folder paths.

The script reads all three from each flight's drone log folder (section 11). The notebook records
no change of antenna, cable or receiver, and the hub's choke note says the choke was on every
flight that week. A swap nobody wrote down cannot be ruled out.

What did differ is the **noise floor**:

| Flight | Median noise density, tag A / tag B detector (dBm/Hz) |
|---|---|
| 200 ft survey | -158.4 / -157.0 |
| 300 ft survey | -158.3 / -157.0 |
| 400 ft survey | -160.0 / -158.3 |
| Range line | -162.2 / -160.7 |
| Long-range flight | -159.9 / -156.6 |

The range line's is 2 to 4 dB lower than the others' at the same setting. If that is quieter
surroundings, the signal density (SNR plus noise) is unaffected. If it is the receiver's gain, the
range line's signal densities are off by the same amount. The logs cannot tell which. My advice
for the comparison: fit the range line's offset separately at first, and merge it with the others
only if the two agree. Fit the long-range flight's separately too, because of the interval change.

### Pulses heard against distance

From section 13. Expected pulses are the seconds the drone spent in a band while airborne (more
than 5 m above take-off), from `tracks.csv`, divided by the tag's pulse interval on that flight.
That interval comes from the primary detector's whole train. Heard pulses are binned by their
own position. Distances are WGS84 geodesic ground distances to the recorded tag position.

| Flight, tag | Farthest pulse | Share heard by ground distance |
|---|---|---|
| Surveys, A | 615 m | 89 to 101% in every band to 750 m |
| Surveys, B | 500 m | 99 to 100% to 500 m |
| Range line, A | 998 m, SNR 14.9 dB | 100 to 101% in every 250 m band to 1 km |
| Range line, B | 1,112 m, SNR 33.0 dB | 98 to 101% to 1.5 km |
| Long-range, A | 1,937 m, SNR 9.8 dB | 12% at 1.5 to 2 km (70 of 582); 0 of 157 at 2 to 2.5 km |
| Long-range, B | 2,245 m, SNR 17.2 dB | 84% at 1.5 to 2 km (448 of 533); 97% at 2 to 2.5 km (198 of 205) |

Tag B's lower share nearer in is the climb and descent over the launch point. With the drone at
least 100 m up it was heard on 427 of 428 expected pulses at 1.5 to 2 km. It was heard at the
farthest point flown, which suggests the notebook's "Could lose" means "couldn't lose" (see "For
Michael"). Tag A at long range is the biased case the brief anticipated: 15% heard even at 100 m
and above, so its logged pulses are the strong tail of what arrived.

### Elevation coverage

The bounding boxes and tile names are under "For the coordinator", item 3. In short: every
straight line from either tag to any track position of any flight stays inside the one lidar tile
SD39se. The long-range flight's south end lies outside the site's bounds.

### Receiver saturation on the range line's closest points

**None seen, and the range line adds nothing stronger than the surveys** (section 15). It came no
closer than 31 m (tag A) and 92 m (tag B) in ground distance. Its strongest pulses:

- tag B: SNR 59.0 dB, -100.6 dBm/Hz, roughly -85 dBm at the receiver input, 131 m away at 123 m
  height;
- tag A: -108.9 dBm/Hz, roughly -94 dBm, 33 m away at 61 m.

The surveys' tag B peak was -90.8 dBm/Hz. Seven of the range line's tag B pulses exceed -90 dBm
at the input, the top of the bench-tested range. The noise logged with each tag's five strongest
pulses was within 1.1 dB of the flight's median, or below it. The surveys' test (the same depression angle at two heights) does
not work here: the two heights were flown on different legs over different ground, and gave drops
of -1.8 to 13.9 dB against 4 to 8 dB in free space.

## How it was checked

- **Earlier rows unchanged.** The first 3,247, 335 and 4,941 lines after the header of the three
  CSV files were compared byte for byte (`cmp`) against the committed files of 2026-12-06.
  `build_dataset.py --check` re-creates all five generated files byte for byte.
- **checks.py sections 1 to 8** read only the three surveys and print exactly what they printed
  before. Compared with `diff`: the only change is the blank line before the new section 9.
- **`flights.yaml` parses** with `yaml.safe_load`. The fix: the detector's `software` value,
  which contains "ros2enable: false", is now quoted.
- **Long-range flight against its PX4 log** (section 9). Logged positions sit a median 0.26 m from
  the PX4 track (95% within 1.96 m), and the two halves' clock offsets agree to 0.06 s. Height
  minus PX4 altitude is a median 0.00 m. Roll, pitch and yaw agree to a median 0.0°.
- **Range line clock** (section 9). The session-start lag the range line's UTC relies on was
  measured on the four flights with a PX4 log: 0.65, 0.68, 1.78 and 1.14 s. The range line uses
  their median, 0.91 s, so its UTC is good to about ±1 s.
- **Interval change** (section 10). Pulse spacings of every detector on every flight were checked
  for both trains.
- **Tile naming** (section 14). The function reproduces the site file's tile for the survey
  take-off point (SD39se). From the site's current bounds plus 1 km, it gives exactly the site's
  six tiles.
- **Tests.** `python -m pytest -m "not network"`: 523 passed, 2 failed. Both failures are in the
  comparison's tests; see "For the coordinator", item 1.

Not checked:

- The range line's positions, attitude and take-off height against any PX4 log, because none
  exists.
- The notebook, read by eye.
- Whether the long-range pulses come from the same physical tags. They match in frequency to
  within 100 Hz and in behavior; nothing else ties them.
- The terrain between the tags and the long-range legs.
- The new take-off points against the lidar.

## For the coordinator

1. **Appending the new flights to `pulses.csv`, as briefed, breaks one test that runs on GitHub.**
   `tests/test_cumbria_comparison.py::test_pulses_load_with_signal_density_as_snr_plus_noise`
   asserts exactly 3,247 pulses; there are now 5,032. I own neither the test nor `compare.py`, so
   I left them alone. Suggested fix: have `compare.load_pulses` keep the three survey flights
   (`flights.yaml` now marks each flight's `kind`: `survey`, `range_line` or `long_range`), or
   count only those. Until something like that is done, rerunning `compare.py` would mix the new
   flights into the comparison's fit.

   The second failure, `test_committed_baseline_predictions_reproduce`, already failed on a clean
   `origin/main` before any change of mine (predictions differ from `pulses_baseline.csv` by up
   to 12.8 dB). It now fails earlier, with an index error, because there are more pulses than
   baseline rows. It skips on GitHub, which has no lidar.
2. **Decisions I made that other work can see:**
   - **The primary detector is now per flight.** On the long-range flight it is ids 41 and 43.
     `flights.yaml` gives `primary_detector_ids`, and `tags.yaml` gives `pulse_interval_changed`.
     Code that picks tag pulses by detector id 40 or 42 will miss that flight; code that uses
     `tag_name`, as `compare.py` does, will not.
   - **`unconfirmed_pulses.csv` has a third `position_source` value**, `pulse_log`, for the range
     line.
   - **The range line's `drone_amsl_m` uses log 177's take-off height.** Contract section 9,
     gap 3 (lidar ground at take-off plus `drone_above_takeoff_m`) does not use it, so a
     comparison is unaffected.
   - **`tracks.csv` columns:** the same names as `pulses.csv` where they overlap, plus `in_air`
     (true or false, from PX4's land detector), `track_source` and `source_gap_s`.
3. **Elevation coverage** (section 14; WGS84 to British National Grid through PROJ's OSGB36
   Helmert transformation, stated accuracy 1 m). Bounding boxes, each covering the track, the
   take-off point and both tags:

   | Flight | Latitude | Longitude |
   |---|---|---|
   | 200 ft survey | 54.32660 to 54.33067 | -2.97073 to -2.96180 |
   | 300 ft survey | 54.32660 to 54.33067 | -2.97072 to -2.96181 |
   | 400 ft survey | 54.32660 to 54.33067 | -2.97073 to -2.96180 |
   | Range line | 54.31963 to 54.33032 | -2.97966 to -2.96337 |
   | Long-range flight | 54.30876 to 54.32725 | -2.98523 to -2.96700 |
   | All five | 54.30876 to 54.33067 | -2.98523 to -2.96180 |

   All five in British National Grid: E 336,001 to 337,549, N 490,794 to 493,221.
   - **Tiles crossed** by the straight lines from each tag to every track position, on every
     flight: **SD39se only**. Every track point is at least 790 m from a tile edge, more than the
     transformation's error.
   - **The all-flight box plus a 1 km margin** needs SD38ne as well.
   - **The site's bounds** (south edge 54.312) do not cover the long-range flight, which reaches
     54.30876 N. Moving the south edge to 54.300, with the 1 km margin the elevation code reads,
     needs three new tiles: **SD38ne, SD38nw and SD48nw**, besides the six the site has.
   - **Take-off points:**
     - range line: 54.3239115, -2.9705800;
     - long-range flight: 54.3126640, -2.9846346;
     - surveys: 54.3279781, -2.9706530 (the 200 ft flight's).
4. **Fit separate offsets** for the range line (its noise floor is 2 to 4 dB lower, unexplained)
   and for the long-range flight (the tags were in another pulse mode, perhaps at another power).
   See "Receiver and antenna settings" above.
5. **Packages:** none added to `pyproject.toml`. `validation/cumbria/requirements.txt` now lists
   pyproj, already a project dependency, which `checks.py` needs for its new sections. To render
   the notebook scan I ran PyMuPDF from task w1-5's existing environment, read only. No script
   uses it.
6. **Network:** none needed. Section 14 turns PROJ's network access off so its answer does not
   depend on it.

## For Michael

1. **The range line's PX4 log.** Is there a flight-controller log of the 09:35 flight anywhere?
   The archive starts at log 177 (the photo flight at 09:56), so it would be log 176 or earlier
   on the Cube's SD card, or a ground-station `.tlog` on the Herelink. With it, the range line's
   clock, take-off height and track could be checked like the others.
2. **The tags' pulse rate.** By the long-range flight (15:33) both tags pulsed every 1.007 s
   instead of 1.505 s; the last 1.505 s pulse was at 14:27. Do you know why: a mortality or
   inactivity mode, a timer, or someone handling the tags? Were they moved or picked up before
   the long-range flight? If you know the tags' make, its manual would say whether transmit power
   changes with the rate.
3. **Notebook entry 6.** Does it say "Could lose sig from stronger tag @ 2.17 km" or "Couldn't
   lose"? Tag B was heard to the farthest point flown, 2.25 km, on 97% of its pulses beyond 2 km.
4. **The range line.** Is the 400 ft northeast leg (1.4 km on course 43°, passing about 80 m from
   both tags) the straight distance test you meant? The flight also had a 200 ft leg north past
   tag A and back.
5. **The range line's quieter noise floor**, 2 to 4 dB below the other four flights at the same
   gain setting. Was anything different that morning: a different battery, the shield, the
   antenna or cable, the Pi?
