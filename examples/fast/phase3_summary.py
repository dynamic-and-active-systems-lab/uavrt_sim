"""Summarize the phase-3 sweep (phase3_graythwaite.yaml) from its index (task w5-2, item 6).

    python examples/fast/phase3_summary.py [SWEEP_FOLDER]

SWEEP_FOLDER defaults to <data folder>/sweeps/phase3-graythwaite. Copies its index.csv to
examples/fast/phase3/index.csv and writes examples/fast/phase3/summary.txt: run time per trial, the
pulses reported per tag over the whole sweep and by height, shadowing sigma and K-factor (median,
5 to 95% range, minimum and maximum over trials), reports lost on the radio link, and the lawnmower's
crude estimate's error.
"""

from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "phase3"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        src = Path(argv[0])
    else:
        from uavrt_sim.models.scenario import data_dir
        src = data_dir() / "sweeps" / "phase3-graythwaite"
    OUT.mkdir(exist_ok=True)
    shutil.copyfile(src / "index.csv", OUT / "index.csv")
    with open(OUT / "index.csv") as f:
        rows = list(csv.DictReader(f))
    done = [r for r in rows if r["status"] == "done"]
    H, S, K = "algorithm.settings.above_takeoff_m", "fading.shadowing_sigma_db", "fading.k_factor_db"

    def band(v):
        v = np.asarray(v, float)
        lo, med, hi = np.percentile(v, [5, 50, 95])
        return f"{med:6.1f} [{lo:6.1f}, {hi:6.1f}]  min {v.min():5.0f}  max {v.max():5.0f}"

    L = ["Phase-3 sweep at Graythwaite (examples/fast/phase3_graythwaite.yaml), from its index.csv.",
         "Written by examples/fast/phase3_summary.py (task w5-2). Values: median [5%, 95%] over trials.", "",
         f"Trials: {len(rows)}, done {len(done)}, failed {sum(r['status'] == 'failed' for r in rows)}.",
         f"Run time per trial (wall clock, in a worker): {band([float(r['run_time_s']) for r in done])} s",
         f"Flight length: {band([float(r['flight_s']) for r in done])} s",
         f"Lowest height above ground after the climb (min_agl_m): {band([float(r['min_agl_m']) for r in done])} m; "
         f"time more than 0.5 m below 10 m: {max(float(r['below_min_agl_s']) for r in done):g} s at most", ""]
    for tag in ("A", "B"):
        L.append(f"Tag {tag}: pulses sent (inside the flight) and reported (in the pulse log)")
        L.append(f"  all trials      sent {band([float(r[f'{tag}_sent']) for r in done])}")
        L.append(f"  all trials  reported {band([float(r[f'{tag}_reported']) for r in done])}")
        for key, name in ((H, "height above take-off, m"), (S, "shadowing sigma, dB"), (K, "K-factor, dB")):
            for v in sorted({r[key] for r in done}, key=float):
                g = [r for r in done if r[key] == v]
                share = np.array([float(r[f"{tag}_reported"]) / float(r[f"{tag}_sent"]) for r in g])
                L.append(f"  {name:25s} {v:>6s}  reported {band([float(r[f'{tag}_reported']) for r in g])}"
                         f"  share {np.median(share):.3f}")
        lost = np.array([float(r[f"{tag}_lost"]) for r in done])
        L.append(f"  lost on the radio link: {lost.sum():.0f} in all, {band(lost)} per trial")
        L.append(f"  false reports: {sum(float(r[f'{tag}_false']) for r in done):.0f} in all")
        err = [float(r[f"{tag}_estimate_error_m"]) for r in done if r.get(f"{tag}_estimate_error_m")]
        L.append(f"  lawnmower's estimate (the drone at the strongest report), error: {band(err)} m")
        L.append("")
    (OUT / "summary.txt").write_text("\n".join(L) + "\n")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
