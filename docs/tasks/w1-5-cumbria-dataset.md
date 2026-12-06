---
description: "Task w1-5: build a clean validation dataset from the Cumbria flights over tags at known positions"
---

You are task w1-5 (task id `w1-5-cumbria-dataset`) in `~/Developer/uavrt_sim`. Before anything else, make
your own worktree and branch, `w1-5-cumbria-dataset`, as `CLAUDE.md` describes under "Your branch and
folder", and work only there. Then read these, in order:

1. `CLAUDE.md`: how this repository is worked on, and the rules every task follows.
2. `docs/INTERFACES.md` sections 1, 2 and 9 (gap 3, drone height).
3. `DESIGN.md` section 13, "Validation against the Cumbria flights".
4. `~/Developer/uavrt/uavrt_postflight/CLAUDE.md`: the hazards in TagTracker's pulse logs (four
   header variants, interleaved rotation records, rows with infinite signal strength). Read it
   before parsing anything.
5. `~/Developer/uavrt/docs/FIELD_REVIEW.md` sections 6a and 6b, which already used the Cumbria
   flights with a known tag position, and `~/Developer/uavrt/docs/SOFTWARE_CONTEXT.md` section 9
   (the pulse log columns).
6. `~/Developer/uavrt/docs/WRITING_RULES.md`, for your report and README.

## What this task is

Michael flew the same survey at three altitudes over tags placed on the ground at known
positions, tucked under representative pine marten burrows, near Ambleside in November 2025, with
the PHW 150C antenna hung below the drone and the Airspy Mini receiver. That data will be the
first check of the simulator's predicted signal strength against real measurements. This task
turns the raw logs into one clean, documented dataset. It builds no models.

**You own** (besides your report, `docs/reports/w1-5-cumbria-dataset.md`): everything under
`validation/cumbria/`. Nothing else. Do not copy raw flight logs into the repository; read them
where they are and write only the derived dataset, the scripts that made it, and the
documentation.

**Pre-approved packages:** `pandas` (for these scripts only), and `pyulog` or `pymavlink` if you
need the flight telemetry. These are for your scripts only: list them in
`validation/cumbria/requirements.txt`, not in `pyproject.toml`.

## Where the data is

Raw data is in Michael's OneDrive under `FLIGHT_TESTING_DATA/`. The hub's documents name
`2025-11-21-Cumbria-Day5-Fri` (four tags, at least one at a known position, "tag 42", surveyed
three times) as a known-good case, and `2025-11-24-Cumbria-Day8-Mon` as the day the receiver
configuration is documented (`~/Developer/uavrt/hardware/noise-reduction/tests/2025-11-24-cumbria-mini-choke/README.md`).
Michael's own description is two tags under burrows with the same flight flown at three
altitudes. Find which day and which flights that is. If the files do not make it clear, stop and
ask Michael through your report rather than guessing.

`uavrt_postflight/python/` has a pulse-log reader that already handles the format hazards. Use
it rather than writing a new parser, and say which commit you used.

## Build, in `validation/cumbria/`

1. `pulses.csv`: one row per confirmed pulse from the chosen flights, with flight id, UTC time,
   tag id, frequency in Hz, drone latitude and longitude, drone height above mean sea level and
   the logged relative altitude, roll, pitch and yaw, logged SNR, logged noise level, and the
   column names carrying units as in the contract. Unconfirmed pulses go in a separate file, not
   mixed in.
2. `tags.yaml`: each tag's id, frequency, position, height above ground if known, how the
   position was measured and its likely accuracy, and the burrow notes, with the source of each
   value.
3. `flights.yaml`: each flight's files, date, survey altitude, receiver and gain setting, antenna
   and cable, and the take-off point.
4. `scripts/`: the code that produced the above from the raw files, re-runnable.
5. `README.md`: provenance, every assumption, and what is missing.

## Things to find out and report

- **Drone height above sea level.** Pulse logs record height relative to take-off. Get the
  take-off point's height from the flight telemetry (GPS height above mean sea level) and say
  which datum that is. Do not use any elevation model for this.
- **Receiver saturation.** For each tag and altitude, look at the strongest pulses on the closest
  passes. If signal strength flattens at the top, the receiver may have been clipping, which
  would look like a modeling error later. Report what you see and the receiver gain setting.
- **What is missing** for a fair comparison: tag position accuracy, tag transmit power, exact
  antenna and cable configuration.

## Tests

`tests` are not required here, but the scripts must re-create the dataset byte for byte from the
raw files, and the README must say how to run them.

## Done when

The dataset, scripts and README exist, and you have written your report.

## Report

Write `docs/reports/w1-5-cumbria-dataset.md` in the format in `docs/reports/README.md`, then commit, push
and open a draft pull request as `CLAUDE.md` describes under "Finishing". Put
anything only Michael can answer (which flights, tag positions, transmit power) under "For
Michael".

## Out of scope

Any comparison with predictions, any model code, any file outside `validation/cumbria/`.
