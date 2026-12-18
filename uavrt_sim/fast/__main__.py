"""python -m uavrt_sim.fast: one fast-simulator run (uavrt_sim/fast/run.py).

    python -m uavrt_sim.fast SCENARIO POSES [--out FOLDER]
    python -m uavrt_sim.fast --rerun RUN_FOLDER --out FOLDER

The first runs a scenario along a pose table into a run folder (default
<data folder>/runs/<scenario name>/<UTC time>/); the second runs a run folder's own copies again.
"""

from __future__ import annotations

import argparse
import sys
import time

from .run import rerun, run


def main(argv=None, prog: str = "python -m uavrt_sim.fast") -> int:
    ap = argparse.ArgumentParser(prog=prog, description=__doc__.split("\n\n")[0])
    ap.add_argument("scenario", nargs="?", help="UAV-RT scenario file")
    ap.add_argument("poses", nargs="?", help="pose table (CSV, INTERFACES section 13)")
    ap.add_argument("--out", help="run folder to write")
    ap.add_argument("--rerun", metavar="RUN_FOLDER", help="run this folder's scenario, site and pose table again")
    a = ap.parse_args(argv)
    t0 = time.time()
    if a.rerun:
        if not a.out:
            ap.error("--rerun needs --out")
        res = rerun(a.rerun, a.out)
    else:
        if not (a.scenario and a.poses):
            ap.error("give SCENARIO and POSES, or --rerun RUN_FOLDER --out FOLDER")
        res = run(a.scenario, a.poses, a.out)
    c = res.simulation.counts
    for tid, n in c.items():
        if tid == "all":
            continue
        print(f"tag {tid}: {n['pulses_sent']} pulses sent, {n['simulated']} simulated, "
              f"{n['out_of_pose_table']} outside the pose table, {n['reported']} reported, "
              f"{n['false_reports']} false reports")
    print(f"run folder: {res.out_dir}\npulse log: {res.pulse_log.name}\n{time.time() - t0:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
