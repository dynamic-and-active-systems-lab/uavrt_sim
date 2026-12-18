"""uavrt-sim fast (python -m uavrt_sim.fast): the fast simulator.

    uavrt-sim fast SCENARIO POSES [--out FOLDER]          replay a pose table (run.py)
    uavrt-sim fast --rerun RUN_FOLDER --out FOLDER        run a run folder's own copies again
    uavrt-sim fast fly SCENARIO ALGORITHM [options]       fly a search algorithm (sim.py)
    uavrt-sim fast sweep SWEEP.yaml [--out] [--processes] run a sweep of trials (sweep.py)
    uavrt-sim fast verify FOLDER... [--random N]          rerun run folders and compare every file

ALGORITHM is module:Class or path/to/file.py:Class; --settings takes YAML or JSON (a mapping).
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import yaml

SUBCOMMANDS = ("fly", "sweep", "verify")


def _print_counts(res, t0) -> None:
    c = res.simulation.counts
    for tid, n in c.items():
        if tid == "all":
            continue
        print(f"tag {tid}: {n['pulses_sent']} pulses sent, {n['simulated']} simulated, "
              f"{n['out_of_pose_table']} outside the pose table, {n['detected']} detected, {n['reported']} reported, "
              f"{n['report_lost']} lost on the radio link, {n['false_reports']} false reports")
    print(f"run folder: {res.out_dir}\npulse log: {res.pulse_log.name}\n{time.time() - t0:.1f} s")


def _replay(argv, prog) -> int:
    from .run import rerun, run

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
            ap.error("give SCENARIO and POSES, or --rerun RUN_FOLDER --out FOLDER, or a subcommand: "
                     + ", ".join(SUBCOMMANDS))
        res = run(a.scenario, a.poses, a.out)
    _print_counts(res, t0)
    return 0


def _fly(argv, prog) -> int:
    from .sim import fly, load_algorithm

    ap = argparse.ArgumentParser(prog=f"{prog} fly", description="fly a search algorithm over a scenario (sim.py)")
    ap.add_argument("scenario")
    ap.add_argument("algorithm", help="module:Class or path/file.py:Class")
    ap.add_argument("--settings", default="{}", help="the algorithm's keyword arguments, YAML or JSON")
    ap.add_argument("--duration-s", type=float, required=True, help="the longest the flight lasts")
    ap.add_argument("--step-s", type=float, default=1.0, help="the algorithm's step (default 1 s)")
    ap.add_argument("--pose-rate-hz", type=float, default=10.0)
    ap.add_argument("--limits", default="{}", help="kinematic.Limits to change, YAML or JSON")
    ap.add_argument("--out", help="run folder to write")
    a = ap.parse_args(argv)
    settings = yaml.safe_load(a.settings) or {}
    cls, source = load_algorithm(a.algorithm, ".")
    t0 = time.time()
    res = fly(a.scenario, cls(**settings), a.out, duration_s=a.duration_s, step_s=a.step_s, spec=a.algorithm,
              source=source, pose_rate_hz=a.pose_rate_hz, limits=yaml.safe_load(a.limits) or {})
    _print_counts(res, t0)
    print("algorithm summary:", json.dumps(json.loads((res.out_dir / "run.json").read_text())["algorithm"]["summary"]))
    return 0


def _sweep(argv, prog) -> int:
    from .sweep import run_sweep

    ap = argparse.ArgumentParser(prog=f"{prog} sweep", description="run a sweep of trials (sweep.py)")
    ap.add_argument("sweep", help="sweep file (YAML)")
    ap.add_argument("--out", help="sweep folder (default <data folder>/sweeps/<name>/)")
    ap.add_argument("--processes", type=int, help="worker processes (default: the sweep file's, else CPUs - 1)")
    a = ap.parse_args(argv)
    run_sweep(a.sweep, a.out, a.processes)
    return 0


def _verify(argv, prog) -> int:
    from .sweep import verify

    ap = argparse.ArgumentParser(prog=f"{prog} verify",
                                 description="rerun run folders from themselves and compare every file")
    ap.add_argument("folders", nargs="+", help="run folders, or sweep folders")
    ap.add_argument("--random", type=int, metavar="N", help="in a sweep folder, check N trials picked at random")
    ap.add_argument("--seed", type=int, default=0, help="seed for --random's pick (default 0)")
    a = ap.parse_args(argv)
    return 0 if verify(a.folders, a.random, a.seed) else 1


def main(argv=None, prog: str = "python -m uavrt_sim.fast") -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in SUBCOMMANDS:
        return {"fly": _fly, "sweep": _sweep, "verify": _verify}[argv[0]](argv[1:], prog)
    return _replay(argv, prog)


if __name__ == "__main__":
    sys.exit(main())
