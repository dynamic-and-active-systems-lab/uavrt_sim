# w5-3-direction-and-replay: the Cumbria replay regenerated, and its far-range bracket

**Status:** Done, without item 1 (the tag's direction term), which the coordinator moved to rf_prop
during the task. **Date:** 2026-12-21. **Branch:** w5-3-direction-and-replay.
**Commit:** d854533 (the work; this report added after). **Pull request:** draft, opened from this branch.

The fast simulator's replay of the five Cumbria flights now gets the short misses right. Over all
flights and both tags it gives 7 single missed pulses [5, 10] where the field had 7, against 0 in
task w5-1's replay. Pulses heard moved by 0 to 2 per flight and tag, and the reported SNR's
quantiles by at most 0.1 dB. The far-range bracket does not bracket the field. Within 500 m of a tag,
rf_prop's default model and two-ray alone agree with each other and with the field. Beyond 500 m the
field heard more than both wherever the band was not already saturated. On the range line at 500 to
1,000 m from tag A the field heard 104 pulses; the default model gives 27 and two-ray alone 69. On the
long-range flight, 1.5 to 2.2 km from tag B, the field heard 646; the default gives 470 and two-ray
alone 44. So results beyond 500 m are pessimistic under either model. The two runs do not bound the
answer, as the contract's section 13 says they do.

**Words used below.** The **blend** is rf_prop's default propagation: two-ray (direct plus
ground-reflected ray) to 250 m from the tag, ITU-R P.1812 (the terrain model) from 500 m, a weighted
mix between. **Two-ray alone** is the same scenario with the blend moved to 50 to 60 km, beyond the
site. The **bracket** is the second set of replay runs with two-ray alone. A **short miss** is a run
of 1 to 3 missed pulses between heard ones. **Compared pulses** are those inside a flight's drone
track with the drone at least 6 m above take-off. Simulated values are the median over 50 seeds,
with the 5 to 95% range in brackets.

## What was built

1. **The replay regenerated** under the current rules: task w5-2's two kinds of short miss (the
   confirmation share steady by level, and reports lost on the radio link at Cumbria's measured
   fraction, 0.00165). The input script now writes `report_loss_fraction` into the five scenarios,
   which the coordinator had added to it; nothing else in the inputs changed. New and updated
   results in `validation/fast_replay/results/` and `figures/`. The replay's summary gained a table
   of short-miss totals (`results/short_misses.csv`), counted the way w5-2 counted them.
2. **The far-range bracket.** `make_inputs.py` writes a second set of scenarios,
   `scenarios_two_ray/`, with the blend at 50,000 to 60,000 m and the transmit power refitted (below).
   `replay.py` runs both sets and writes the second into `results_two_ray/` and `figures_two_ray/`.
   It also writes `results_two_ray/bracket.csv`, `bracket.txt` and `figures_two_ray/bracket.png`:
   both sets against the field by distance band (0 to 500, 500 to 1,000, 1,000 to 1,500 and beyond
   1,500 m), per flight and pooled, for pulses heard and median reported SNR. `replay.py --check`
   now rebuilds and compares both results folders and both sets' run folders.
3. **The README** of `validation/fast_replay/` states the contract's rule that results beyond 500 m
   are pessimistic and unvalidated, says how to read the bracket, and gives Cumbria's outcome.

### What was removed (item 1)

I had built the direction term before the coordinator moved it to rf_prop (its task rp3-1). As
asked, all of it is gone: the module `uavrt_sim/fast/direction.py`, its 12 tests in
`tests/test_fast_direction.py`, and the changes to the chain (`chain.py`: the term per pulse, added
to P/N0), the logs (`logs.py`: a `direction_db` truth-log column), the run folder (`run.py`: the
drawn terms in run.json) and the truth-log column list in `tests/test_fast_run.py`. `git diff main --
uavrt_sim tests` is empty on this branch, so the fast simulator is exactly `main`'s and there is no
`direction_db` column. The scenario reader and the contract were not touched.

**The removal does not change the replay.** I ran `replay.py` to the end with the direction code in
place (no replay scenario has a `direction` block), kept those results, removed the code, and ran
`replay.py --check`, which rebuilds both sets' tables in a temporary folder and compares them byte
for byte with the kept ones. All 6 tables of the blend set and all 8 of the bracket matched, and a
`diff -r` of the kept folders against the committed ones is empty.

## Results

### The regenerated replay against w5-1's

From `results/summary.txt` before and after, fitted noise floor.

- **Short misses.** Over all five flights and both tags:

  | Missed runs of | 1 pulse | 2 pulses | 3 pulses | 4 to 6 |
  |---|---|---|---|---|
  | Field | 7 | 1 | 1 | 4 |
  | w5-1's replay | 0 | 0 | 0 | 8 |
  | Now | 7 [5, 10] | 0 [0, 1] | 0 [0, 1] | 8 [3, 13] |

  This repeats w5-2's "steady-share" setting to the pulse. The field's one double and one triple
  miss are each at the edge of the simulated range; 4 to 6 pulse misses stay twice the field's.
- **Runs of heard pulses** follow from it. On the surveys the simulator now breaks each flight into
  2 or 3 runs, as the field did (200 ft tag A: field 3 runs, simulated 3 [1, 6]; w5-1 gave 2). The
  range line's tag A gives 4 runs [2, 6] where the field had 1, as w5-1 already showed (3): those
  breaks are the far legs, where the simulator hears too little.
- **Pulses heard** fell by 0 to 2 per flight and tag (each lost report removes one), for example 300 ft
  tag A 517 to 516 (field 535) and range line tag A 422 to 420 (field 502). Long-range tag A still 0
  (field 70) and tag B still 470 (field 646).
- **Reported SNR.** Every quantile moved by at most 0.1 dB.
- **False reports**: the table is byte for byte w5-1's.

### The bracket by distance band

From `results_two_ray/bracket.txt`; "all" pools the five flights.

| Tag, band | Heard: field / blend / two-ray, of sent | Median SNR, dB: field / blend / two-ray |
|---|---|---|
| A, 0 to 500 m | 1,798 / 1,756 [1,720, 1,790] / 1,760 [1,736, 1,786] of 1,815 | 26.9 / 28.0 / 27.8 |
| A, 500 to 1,000 m | 266 / 184 [162, 211] / 228 [202, 258] of 266 | 19.5 / 17.1 / 17.6 |
| A, beyond 1,500 m | 70 / 0 / 0 of 735 | 11.4 / 10.1 / 9.9 |
| B, 0 to 500 m | 1,954 / 1,956 / 1,956 of 1,963 | 37.9 / 37.6 / 37.4 |
| B, 500 to 1,000 m | 68 / 68 / 68 of 68 | 34.6 / 27.1 / 25.9 |
| B, 1,000 to 1,500 m | 51 / 51 / 51 of 51 | 30.5 / 23.0 / 16.6 |
| B, beyond 1,500 m | 646 / 470 [364, 569] / 44 [7, 120] of 733 | 19.4 / 14.6 / 10.8 |

- **Within 500 m** the two sets differ by at most 4 pulses and 0.2 dB of median SNR pooled, and by at
  most 6 pulses on any one flight. The refit did what it should: the validated range is unchanged.
  Two flags there are the simulator's, the same under both models and already in w5-1. The surveys
  hear tag A about 15 pulses short (300 ft: 481 against 462 and 456, outside both ranges). On the
  range line the simulated median SNR is 3.2 dB above the field's for tag A and 4.6 dB below it for
  tag B; that flight's noise floor was 2 to 4 dB below the other flights' for reasons not known
  (`validation/cumbria/README.md`, "What is missing for a fair comparison", item 9).
- **Where the two bracket the field:** tag A's median SNR at 500 to 1,000 m (field 19.5 dB, sets 17.1
  and 17.6 dB, inside both ranges), and the surveys' tag A pulses at 500 to 750 m, which both sets
  hear nearly all of. Tag B at 500 to 1,500 m on the range line is heard in full by the field and by
  both sets, so its count says nothing.
- **Where neither does:** tag A's count on the range line at 500 to 1,000 m (104; 27 and 69), both tags
  on the long-range flight (above), and tag B's SNR everywhere beyond 500 m, 5 to 14 dB above both.
- **Which model is closer depends on the tag,** as rf_prop's task rp2-1 found in its step 1. For tag A
  at 0.5 to 1 km two-ray alone is closer; for tag B beyond 1.5 km the blend is, by a wide margin, and
  two-ray alone hears only 44 pulses there. So the width of the "bracket" is large where it matters
  and the field lies above it.

How it was verified: every number above is in the committed tables, which `replay.py --check`
rebuilds byte for byte. The per-band rule ("inside", "below both", "above both", against the two
sets' 5 to 95% ranges) is defined in `replay.py`'s docstring.

### The transmit power for the bracket

The bracket runs needed their own fit. Each tag's power is fitted on the three surveys as the
median of measured minus predicted signal at heard pulses with the drone at least 6 m up. The
surveys reach 500 to 615 m and 59 to 63% of their pulses are beyond 250 m, where the blend already
uses P.1812. Refitted the same way with two-ray alone (`make_inputs.py`), the offset is 1.33 dB lower
for tag A (-49.27 against -47.94 dB) and 0.91 dB lower for tag B (-40.10 against -39.20 dB), giving
EIRP -32.86 and -23.71 dBm. Keeping the blend's power would have made the bracket's surveys about
1 dB too strong. Checked by the within-500 m agreement above; `make_inputs.py --check` rebuilds all
16 input files byte for byte, and its predictions match w4-1's to 9.2e-13 dB at 3,136 survey pulses.

## How it was checked

- `python -m pytest -m "not network"`: 164 passed, the same tests as on `main`.
- `make_inputs.py --check`: all 16 files (inputs, 5 pose tables, 10 scenarios) rebuilt byte for byte.
- `replay.py --check`: both results folders rebuilt byte for byte (6 and 8 tables), and each set's
  200 ft flight run through `python -m uavrt_sim.fast` and rerun from its run folder gave every file
  again, byte for byte apart from the creation time.
- Not checked: `examples/fast/replay_short_misses.py` (task w5-2's) imports `replay.py`. Its calls
  still match the signatures (the set argument defaults to the blend), but I did not run it.

## For the coordinator

1. **Contract section 13, "Where the results can be trusted", says the two runs bound the answer.**
   At Cumbria they did not: beyond 500 m the field heard more, and on tag B reported 5 to 14 dB
   higher SNR, than either model, wherever the band was not saturated. I suggest the contract say
   the two runs are two pessimistic estimates, the field may be above both, and a result that fails
   under both is not evidence it fails in the field. I wrote the README that way.
2. **For rf_prop's task rp3-1 (the direction term).** Before the change of plan I compared the
   contract's term with rp2-1's fit for tag B above 60 degrees (`direction_fit.csv`). The fitted
   harmonics are 9.2 and 5.9 dB, a 26 dB range over azimuth, and a standard deviation over azimuth of
   sqrt((9.2² + 5.9²) / 2) = 7.7 dB; the fit removed 55 dB² of variance in-sample. A term scaled to
   10 dB peak to peak has a standard deviation over azimuth of at most 3.5 dB (a pure first
   harmonic). The fit is in-sample on 47 pulses and extrapolates over two octants with no data, so
   it is an upper bound, but on held-out flights it still removed 83% (300 ft) and 59% (400 ft) of
   the variance. So 10 dB may be low for tag B; a sweep to about 20 dB would cover it. This is
   arithmetic on rp2-1's table only; no code here checks it. A second point from building it: the
   contract does not say whether the truth log's `received_power_dbm` includes the term. I had
   kept it out (logged on its own, added in P/N0), which keeps that column equal to rf_prop's faded
   power and to the SITL injector's.
3. **The replay takes about 4.5 minutes** now (5 processes, on Michael's Mac), twice w5-1's, because
   it runs both sets; `--check` takes as long again.
4. **`docs/INTERFACES.md` gap list:** nothing new needed from this task beyond item 1.

## For Michael

Nothing.
