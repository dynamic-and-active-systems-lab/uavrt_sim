# Fast-simulator examples (task w5-2)

Examples of the interface a search algorithm calls (`uavrt_sim/fast/sim.py`) and of the batch
runner (`uavrt_sim/fast/sweep.py`). The two algorithms show how the interface is used. They are
not search methods and not research results.

| File | What it is |
|---|---|
| `lawnmower.py` | `Lawnmower`: climbs over take-off, flies east-west lines across a box, returns and ends, the way the Cumbria surveys were flown. Its estimate of each tag's position is the drone's position at the strongest report. |
| `toward_strongest.py` | `TowardStrongest`: flies one leg out, goes to where the strongest report of one tag was heard, circles it once, and ends there. |
| `phase3_graythwaite.yaml` | Phase 3's sweep (DESIGN.md section 12): the lawnmower at Graythwaite with both Cumbria tags, at 61 and 122 m, over the shadowing sigma (2.9 to 4.4 dB) and the K-factor (-3 to +2 dB), 20 seeds: 360 trials. Its index is in `phase3/`. |
| `replay_short_misses.py` | Task w5-1's Cumbria replay run again with the two measured kinds of short miss (not an example; it lives here because `validation/` was outside task w5-2's files). Results in `replay_short_misses/`. Made before the coordinator's decision of 2026-12-18: its `contract` setting is the flat 97.9% that section 13 then asked for, and its `steady-share` setting the 99.97% above 29 dB-Hz; the fast simulator now uses the steady shares by level (`validation/detection/uavrt_detection/grouping/confirmation_steady.csv`), and `validation/fast_replay/` is the current replay. |

## Flying an algorithm

```bash
uavrt-sim fast fly SCENARIO examples/fast/toward_strongest.py:TowardStrongest \
    --settings '{tag_id: A, heading_deg: 90, distance_m: 600}' --duration-s 1500 --out RUN_FOLDER
```

In Python:

```python
from uavrt_sim.fast.sim import fly
from uavrt_sim.fast.kinematic import GoTo, Hold, End

class Circle:            # any object with step(update) -> command or None
    name, version, settings = "mine", "1", {}
    def step(self, update):
        # update.t_s, update.state (DroneState), update.reports (GroundReports that reached the ground)
        return None      # keep the last command

fly("scenario.yaml", Circle(), "run_folder", duration_s=600, step_s=1.0)
```

## Running a sweep and checking trials

```bash
uavrt-sim fast sweep examples/fast/phase3_graythwaite.yaml --processes 12
uavrt-sim fast verify <data folder>/sweeps/phase3-graythwaite --random 8 --seed 1
```

A rerun of `sweep` skips the trials already done. `verify` reruns each run folder from itself and
compares every file.
