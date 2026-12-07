# Field tests for the propagation model

**Purpose:** settle what the existing data cannot. Six open questions, five tests. They can be
run together in two days at one site, before or during the March 2027 New Zealand trip.

## What the existing data leave open

From the Graythwaite validation report (`validation/cumbria/report/`) and tasks w2-4 and w2-5:

1. **The loss in the cover at the tag.** It is modeled with ITU-R P.833-10 (contract section 6, rule
   9) and fitted on the Cumbria surveys (task w2-6). Those tags were never seen in the open, so the
   cover's effect and everything else that depends on angle cannot be told apart.
2. **Power in mortality mode.** By the long-range flight both tags had switched to their 1 s
   mortality rate. Whether the power also changed is unknown, so the 2 km comparison holds only on
   that assumption.
3. **Direction at the tag.** Task w2-6 found Cumbria tag B 11 dB stronger with the drone north
   of it than south, at the same steep angles. A cover that depends only on elevation cannot do
   that; the whip's orientation (contract section 9, gap 5) or shielding on one side could.
4. **The drone antenna's real pattern.** The model's hanging dipole has an exact null straight down.
   Over tag B the receiver heard the tag near its strongest there. The cause could be the antenna
   swinging, current on the coax, or the tag's surroundings.
5. **Distance beyond 1 km in one mode, with the drone's track logged.** The range line has no
   flight-controller log; the long-range flight was in mortality mode.
6. **Steep ground.** The sloped ground plane (contract section 6, rule 6) has one test so far, Hazel's
   dropped collar, from a single search flight.

## Before going

- **Tags:** at least two of the same make, on distinct frequencies. Before the trip, find out from the
  maker or by bench test how long each must lie still before switching to mortality mode, and how to
  wake it (on 2025-11-20 a bump changed Hazel's collar back).
- **Receiver and antenna exactly as flown at Cumbria:** the whip trimmed to the tag frequency, the
  receiver inside the shield with the choke, 15 ft of RG-316, gain preset 21, 30 ms detector pulse
  width. Write down any change. Set detectors for both pulse rates on every tag (1.505 s and 1.000 s).
- **Logs:** the flight-controller (PX4) log of every flight must be kept; two of the Cumbria data sets
  have none. Check the SD card has room.
- **Recording sheet** per tag placement: watch GPS position (as at Cumbria), photos of the spot in four
  directions and straight up, the whip's compass direction, what covers it and the canopy's height (a range
  finder or an estimate), time placed, time moved, and the pulse rate heard at placement.

## Test 1: bench, power in each mode (no drone)

Settles question 2.

1. Put a tag on a non-metal stand in the open, 20 to 50 m from the receiver's antenna on a mast. Note
   both positions. Do not move anything during the test.
2. Record at least 10 minutes in normal mode.
3. Leave the tag untouched until it switches to mortality mode, still recording.
4. Record at least 10 minutes in mortality mode, then wake it and record 10 more minutes.
5. **Result:** the median signal in each mode. A difference above about 1 dB is a power change; less
   means the long-range comparison's assumption holds. Repeat with a second tag.

## Test 2: the same spot, open and covered

Settles question 1. The drone flies the same pattern twice over the same spot. Only the cover changes,
so the difference is the cover's loss against angle, with everything else the same.

1. **Spot:** level open ground with a clear sky view, next to cover you can move a tag into within
   2 m (a dense bush or the edge of woodland). Or put the tag first on open ground and then under a
   pile of cut branches or a box of foliage at the same point.
2. **Pattern, flown twice:** circles centered on the tag at 50, 100, 200 and 400 m radius, at 30, 60 and
   120 m above take-off, plus three straight passes over the tag at 60 m. About 25 minutes in all at 10 m/s (14 km of circles);
   split over batteries as needed, keeping the order the same both times.
3. **Run 1:** tag on the open ground, whip lying flat, its direction noted with a compass.
   **Run 2:** the same, with the whip turned 90 degrees. **Run 3:** the same tag, in run 1's
   direction, under the cover. Check the pulse rate before each run.
4. **Result:** at each angle and direction around the tag, run 2 minus run 1 is the whip's own
   pattern and run 3 minus run 1 the cover's loss, with no model involved. Settles questions 1 and
   3. Compare with P.833 and with task w2-6, which found no elevation-dependent cover loss at
   Cumbria.

## Test 3: overhead passes in the open

Settles question 4. Part of test 2's run 1, with more passes.

1. With the tag in the open, fly ten straight passes over it at 30, 60 and 120 m, in four headings, at
   two speeds (slow, about 3 m/s, and survey speed).
2. **Result:** the signal against angle near straight down, by heading and speed. A null that fills in
   more at speed or into the wind points to the antenna swinging; a null that is always shallow points
   to current on the coax. Either way it gives the depth to use in the model until the NEC model
   (phase 5).

## Test 4: a long straight line

Settles question 5.

1. Tag in the open, in normal mode (check the rate just before take-off; wake it if needed).
2. One straight line at 120 m from 50 m to as far as allowed, 2 to 3 km, out and back, past the tag
   on a line that crosses open ground and, if possible, a ridge, so the terrain model's diffraction is
   tested.
3. Confirm the pulse rate again on landing.
4. **Result:** signal against distance from 50 m to 3 km with one offset and a known mode, the drone's
   track at 1 Hz (so missed pulses can be counted), and a check of P.1812 over a ridge.

## Test 5: a steep slope

Settles question 6.

1. A tag on a slope of 20 to 30 degrees, in the open if possible.
2. Circles at 100 and 200 m radius and 60 m above take-off, plus passes up and down the fall line.
3. **Result:** a direct test of the sloped ground plane, with the uphill and downhill sides compared at
   the same distance.

## After each day

- Copy all logs, the recording sheets and the photos to the flight-test data folder, one folder per
  day, as for Cumbria.
- Write down anything that changed: hardware, settings, which tag was where, and when.
- A dataset task in this repository can then build them in the Cumbria format (as tasks w1-5, w2-4
  and w2-5 did), and the validation report adds them.
