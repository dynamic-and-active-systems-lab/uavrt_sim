# Fast-simulator replay of the Cumbria flights

Task w5-1. The five Cumbria flights of 2025-11-21 replayed in the fast simulator
(`uavrt_sim/fast/`, `python -m uavrt_sim.fast`): the drone flies each flight's logged track, the two
test tags sit at their recorded positions, and the simulated pulse logs are compared with the real
ones over 50 seeds. Everything the replay uses was fitted or measured before: rf_prop's median link
model, w4-1's fading (`validation/cumbria/fading_fit/fading.yaml`), w4-2's detection model
(`validation/detection/`) and its 1.4 dB of pulse-to-pulse level jitter. The only values chosen here
are each tag's transmit power (fitted on the three surveys, so the range line and the long-range
flight are out of sample) and each flight's noise floor. The findings are in the task report,
`docs/reports/w5-1-fast-replay.md`.

## Rebuilding

From the repository root, with the project installed and the Graythwaite lidar in the shared data
folder:

```bash
python validation/fast_replay/make_inputs.py            # poses/, scenarios/, inputs.csv (3 s)
python validation/fast_replay/make_inputs.py --check    # re-create them in a temporary folder, compare
python validation/fast_replay/replay.py                 # results/ and figures/ (about 70 s, 5 processes)
python validation/fast_replay/replay.py --check         # re-create results/ in a temporary folder and
                                                        # compare byte for byte; run the 200 ft flight
                                                        # through python -m uavrt_sim.fast and check that
                                                        # its run folder regenerates byte for byte
```

One flight on its own, into a run folder:

```bash
python -m uavrt_sim.fast validation/fast_replay/scenarios/200ft.yaml validation/fast_replay/poses/200ft.csv --out /tmp/run
python -m uavrt_sim.fast --rerun /tmp/run --out /tmp/run-again
```

## Files

| File | What it holds |
|---|---|
| `make_inputs.py` | Builds the pose tables, the scenarios and `inputs.csv`; its docstring gives every source. |
| `replay.py` | Runs the 5 flights x 2 variants x 50 seeds, writes `results/` and `figures/`; its docstring defines every quantity compared. |
| `poses/<flight>.csv` | The pose table of each flight (contract section 13), from `validation/cumbria/tracks.csv`, heights per gap 3. |
| `scenarios/<flight>.yaml` | The replay scenario of each flight. |
| `inputs.csv` | Per flight and tag: heard pulses, measured interval, carrier offset, survey offset, the strong-signal P/N0 minus SNR, EIRP, the flight's noise floor, the tag's own median noise, the take-off ground. |
| `results/heard.csv` | Pulses heard, real and simulated (median, 5% and 95% over seeds), in total, by horizontal distance and by height above take-off, with the simulated pulses sent. |
| `results/snr_quantiles.csv` | The reported SNR's 5, 10, 25, 50, 75, 90 and 95% points, real and simulated. |
| `results/runs.csv` | Runs of consecutive heard pulses and runs of missed pulses between heard ones, by length; run count and mean length. |
| `results/false_reports.csv` | Real off-train pulses and simulated false reports. |
| `results/summary.txt` | All of the above as text. |
| `radio_drops.py`, `results/radio_drops.txt` | For each real hole of 1 to 3 pulses, what the drone's own detector log holds at the missing pulse: confirmed there (lost on the radio link) or found but not confirmed. Needs the raw logs; not part of `--check`. |
| `figures/` | `heard_by_distance.png`, `snr.png`, `runs.png` and `map_<flight>.png` (share heard along the track). Re-drawn by every run, not compared by `--check`. |

## How the inputs were made

- **Pose tables.** One row per second from `tracks.csv`; drone height above sea level = the
  elevation model's ground at the flight's take-off point + 0.3 m + the logged height above take-off
  (contract gap 3). The range line has no PX4 log: its track is interpolated from the positions logged
  with its confirmed pulses (all four detectors). A row is kept only if a logged position lies within
  1 s of it, and the table's `max_gap_s: 2` comment makes the simulator leave out any hole between
  logged positions longer than 2 s. That loses nothing: the logged positions are never more than
  1.52 s apart (`validation/cumbria/flights.yaml`), and no row was left out (`rows_left_out: 0`).
- **Intervals** per flight and tag from the tag's own heard pulses: 1.5057 to 1.5060 s on four flights,
  1.0069 s (tag B) and 1.0050 s (tag A, from 72 pulses) on the long-range flight, when the tags were in
  their 1 s mortality mode.
- **Transmit power**, one per tag: the median of measured minus predicted density over the three
  surveys' heard pulses at least 6 m up (`compare.fit_offset_db`, as w4-1), -47.94 dB (A) and -39.20 dB
  (B), plus 16.4 dB (P/N0 minus reported SNR at strong signals, w4-2), giving EIRP -31.53 and -22.80 dBm.
  The predictions behind it equal w4-1's (made with rf_prop 0.2.0) to within 1e-12 dB at all 3,136
  survey pulses with rf_prop 0.4.0.
- **Noise floor**, one per flight: the median `noise_dbm_per_hz` of the flight's heard pulses, both
  tags (10 log10(noise_psd) - 59.81, the Airspy Mini's calibration). A scenario has one noise floor;
  the tags' own medians differ from it by -2.66 to +0.85 dB (`inputs.csv`), tag A lower on every
  flight, being at the channel's edge (w4-2, item 6).

## Limits of this comparison

- The simulated pulse times start at a random phase in each seed, so pulses are compared as counts,
  distributions and shares, never one by one.
- Every flight uses seeds 0 to 49 with the same stream names, so a tag's draws that do not depend on
  the flight (the detector's grid phase, its first false-report time) repeat from flight to flight in
  the same seed. Within a flight the seeds are independent. Across flights the false reports are
  therefore not 500 independent runs but 100 (50 seeds x 2 tags).
- Real false reports cannot be told apart from real pulses for certain; the off-train count is a
  stand-in.
- The UTC times of the real pulses are good to about 0.3 s (1 s on the range line); that only shifts
  which pulses fall at a pose table's ends.
