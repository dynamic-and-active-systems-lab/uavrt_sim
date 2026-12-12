"""python -m uavrt_sim.sitl: the SITL injector and its tools. Run with --help for the commands."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from ..models.scenario import ScenarioError, load_scenario
from .injector import InjectorError, check_scenario, default_out_dir


def _out(args, scenario) -> Path:
    return Path(args.out) if args.out else default_out_dir(scenario)


def _logging(out_dir: Path | None, verbose: bool) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(out_dir / "injector.log"))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m uavrt_sim.sitl", description=__doc__)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="live: read PX4, publish IQ on tcp://127.0.0.1:5555, paced by the wall clock")
    r.add_argument("scenario")
    r.add_argument("--mavlink", default="udpin:127.0.0.1:14591", help="the injector's own PX4 MAVLink stream")
    r.add_argument("--component-id", type=int, default=191,
                   help="MAVLink component to listen as; 191 (the controller's) lets PX4 forward the tag upload "
                        "and start of detection to the injector (README.md)")
    r.add_argument("--out", help="folder for the truth log and events (default: data folder/runs/...)")
    r.add_argument("--duration-s", type=float)

    o = sub.add_parser("offline", help="poses from a file, IQ packets to a file")
    o.add_argument("scenario")
    o.add_argument("--pose-track", required=True, help="CSV: stream_s, lat_deg, lon_deg, amsl_m, roll_deg, pitch_deg, yaw_deg[, px4_boot_s]")
    o.add_argument("--iq-out", required=True)
    o.add_argument("--out")
    o.add_argument("--duration-s", type=float)
    o.add_argument("--start-wall-s", type=float, default=0.0, help="wall time given to the stream's first sample")

    h = sub.add_parser("home", help="print PX4 home for the scenario: site reference point, ground height (lat lon amsl)")
    h.add_argument("scenario")

    g = sub.add_parser("gcs", help="scripted ground station: upload the tag, fly a line over it, detect")
    g.add_argument("scenario")
    g.add_argument("--mavlink", default="udpout:127.0.0.1:18570", help="PX4's ground-station port")
    g.add_argument("--out", required=True)
    g.add_argument("--upload-offset-hz", type=float, default=0.0, help="upload the tag this far off its stamped frequency")
    g.add_argument("--k", type=int, default=3)
    g.add_argument("--uncertainty-s", type=float, default=0.06)
    g.add_argument("--mode", choices=["python", "uavrt"], default="python")
    g.add_argument("--no-fly", action="store_true", help="do not fly; listen for --listen-s")
    g.add_argument("--listen-s", type=float, default=60.0)
    g.add_argument("--above-takeoff-m", type=float, default=60.0)
    g.add_argument("--before-m", type=float, default=450.0)
    g.add_argument("--after-m", type=float, default=900.0)
    g.add_argument("--speed-m-s", type=float, default=8.0)

    c = sub.add_parser("check", help="after a run: tuning, pulse matching and SNR against the truth log")
    c.add_argument("run_dir", help="the injector's run folder (truth.csv, detection_events.jsonl)")
    c.add_argument("--controller-log", required=True)
    c.add_argument("--detector-dir", required=True, help="the controller's Logs-Detectors-<time> folder")
    c.add_argument("--gcs-pulses", help="gcs_pulses.csv from the scripted ground station")
    c.add_argument("--home-amsl-m", type=float, help="PX4's home height, to compare the attached altitude")
    c.add_argument("--json-out")

    args = p.parse_args(argv)
    try:
        if args.cmd == "check":
            from . import check
            _logging(None, args.verbose)
            return check.main(args)
        scenario = load_scenario(args.scenario)
        if args.cmd == "home":
            from ..models.link import Link
            check_scenario(scenario)
            ref = scenario.site.reference
            ground = float(Link(scenario).dem.elevation_amsl_m(ref.lat_deg, ref.lon_deg))
            print(f"{ref.lat_deg:.7f} {ref.lon_deg:.7f} {ground:.2f}")
            return 0
        if args.cmd == "gcs":
            from . import gcs
            out = Path(args.out)
            _logging(None, args.verbose)
            gcs.run(scenario, args.mavlink, out, upload_offset_hz=args.upload_offset_hz, k=args.k,
                    uncertainty_s=args.uncertainty_s, mode=args.mode, fly=not args.no_fly, listen_s=args.listen_s,
                    above_takeoff_m=args.above_takeoff_m, before_m=args.before_m, after_m=args.after_m,
                    speed_m_s=args.speed_m_s)
            return 0
        check_scenario(scenario)
        out = _out(args, scenario)
        _logging(out, args.verbose)
        if args.cmd == "run":
            from .live import run_live
            run_live(scenario, out, args.mavlink, args.component_id, args.duration_s)
        else:
            from .injector import run_offline
            run_offline(scenario, Path(args.pose_track), Path(args.iq_out), out, args.duration_s, args.start_wall_s)
        print(out)
        return 0
    except (InjectorError, ScenarioError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
