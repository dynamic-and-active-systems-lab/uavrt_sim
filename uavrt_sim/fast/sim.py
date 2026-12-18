"""The interface a search algorithm calls (DESIGN.md section 5; task w5-2).

A search algorithm flies the kinematic drone (kinematic.py) one step at a time and hears only what
the ground station would hear: the drone's own state and the reports that reached the ground. It
never sees the truth (no pulse index, no P/N0, no false-report flag, no tag position).

**An algorithm** is any Python object with one method,

    step(update: Update) -> command or None

called at the start and after every step. It returns a command (kinematic.GoTo, Hold, Velocity, or
End to finish early), or None to keep the last one. Optional: attributes `name`, `version` and
`settings` (a dict that can be written as JSON), and a method `summary() -> dict` called at the end,
whose values (its estimate, say) go into run.json and a sweep's index. The examples are in
examples/fast/.

**Stepping.** Sim.start() gives the first Update at time 0 (the drone at the take-off point, on the
ground unless start_above_takeoff_m says otherwise, holding). Sim.command(cmd) sets the command;
Sim.advance(step_s) flies the drone step_s seconds on, a whole number of pose rows, stepping the
chain (chain.py) once per row, and returns the Update at the new time: the drone's state and the
reports that reached the ground station during the step. Sim.finish() ends the run and writes the
run folder. fly(scenario, algorithm, ...) does the whole loop.

**Reports arrive late**, as from the real detector: uavrt_detection decides on segments of three
pulses, so a pulse's report reaches the algorithm when the segment holding it has been decided, at
the start of the step after that segment's third pulse. GroundReport.received_s says when; the
delay received_s - t_s is between 0 and about 2 pulse intervals plus one step (tests/test_fast_sim.py
measures it). Gap 8's receiver clock lag (about 0.25 s) is not added: t_s is the pulse's start.

**The run folder** is run.py's, written from the flight itself: scenario.yaml, site.yaml,
poses.csv (the realized poses), run.json, truth.csv and the pulse log, plus commands.csv (the
command log: one row each time the command changes, kinematic.COMMAND_LOG_COLUMNS) and run.json's
`algorithm` (spec, name, version, settings, summary) and `drone` (kinematic.KinematicDrone.describe).
run.rerun(folder, out) replays the pose table and gives every file again, byte for byte apart from
created_utc (tests/test_fast_sim.py).
"""

from __future__ import annotations

import csv
import hashlib
import importlib
import importlib.util
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from rf_prop import link as rf_link

from ..models.scenario import load_scenario
from . import logs
from .chain import FastChain, tag_carrier_hz
from .drone import read_pose_table, write_pose_table, ReplayDrone
from .kinematic import (COMMAND_LOG_COLUMNS, DroneState, End, KinematicDrone, Limits, check_start_utc,
                        command_row)
from .run import RunResult, default_out_dir, prepare_folder, simulation_of, tag_numbers, takeoff_point, write_outputs


@dataclass(frozen=True)
class GroundReport:
    """One pulse report as the ground station receives it, in the contract's units.

    t_s: the pulse's start on the run's time axis (s from the pose table's start_utc); received_s:
    when it reached the algorithm; tag_id and tag_number: the scenario's id and TagTracker's number;
    frequency_hz: the reported frequency; snr_db and noise_dbm_per_hz: as reported; the drone's pose
    at the report as the pulse log records it (height above take-off as altitude_rel)."""

    t_s: float
    received_s: float
    tag_id: str
    tag_number: int
    frequency_hz: int
    snr_db: float
    noise_dbm_per_hz: float
    lat_deg: float
    lon_deg: float
    amsl_m: float
    above_takeoff_m: float
    roll_deg: float
    pitch_deg: float
    yaw_deg: float


@dataclass(frozen=True)
class Update:
    """What the algorithm gets after each step: the time, the drone's state and the new reports."""

    t_s: float
    state: DroneState
    reports: tuple[GroundReport, ...]


class Sim:
    """One flight of the kinematic drone over a scenario (module docstring).

    scenario_path: the scenario file; it and its site are copied into out_dir first and the flight
    is made from the copies. out_dir: the run folder (default <data folder>/runs/<name>/<UTC time>/).
    limits: kinematic.Limits or a dict of them. pose_rate_hz: pose-table rows a second. start_utc:
    the pose table's time 0 (fixed by default, so a run does not depend on when it was made).
    link: a Link to reuse (same site, tags, receiver; see run.simulate)."""

    def __init__(self, scenario_path, out_dir=None, *, limits: Limits | dict | None = None, pose_rate_hz: float = 10.0,
                 tick_s: float = 0.02, start_above_takeoff_m: float = 0.0, start_yaw_deg: float = 0.0,
                 start_utc: str = "2026-01-01T00:00:00.000Z", link: rf_link.Link | None = None, tables_root=None):
        out = Path(out_dir) if out_dir is not None else default_out_dir(load_scenario(scenario_path))
        self.out_dir = out
        self.scenario = prepare_folder(scenario_path, out)
        self.chain = FastChain(self.scenario, link=link, tables_root=tables_root, start_s=0.0)
        lat, lon = takeoff_point(self.scenario)
        ground = float(self.chain.link.dem.elevation_amsl_m(lat, lon))
        self.base_amsl_m = ground + logs.GPS_ANTENNA_ON_LANDED_DRONE_M
        if not isinstance(limits, Limits):
            limits = Limits.from_dict(limits)
        self.drone = KinematicDrone(lat, lon, self.base_amsl_m, self.chain.link.dem.elevation_amsl_m, limits,
                                    pose_rate_hz, tick_s, start_above_takeoff_m, start_yaw_deg,
                                    check_start_utc(start_utc))
        self._numbers = tag_numbers(self.scenario)
        self._freq = {t.id: int(round(tag_carrier_hz(t))) for t in self.scenario.tags}
        self.commands: list[tuple[float, object]] = []
        self._finished = False
        self._started = False

    @property
    def t_s(self) -> float:
        return self.drone.t_s

    def start(self) -> Update:
        """The first Update, at time 0; steps the chain at the first row (as run.simulate does)."""
        if self._started:
            raise RuntimeError("Sim.start() was already called")
        self._started = True
        self.chain.step(self.drone.t_s, self.drone.replay())
        self.commands.append((self.t_s, self.drone.cmd))
        return Update(self.t_s, self.drone.state(), ())

    def command(self, cmd) -> None:
        """Set the drone's command (kinematic.GoTo, Hold or Velocity)."""
        if self._finished:
            raise RuntimeError("the run is finished")
        if isinstance(cmd, End):
            raise ValueError("End finishes the run: call finish()")
        self.drone.command(cmd)
        if not self.commands or cmd != self.commands[-1][1]:
            self.commands.append((self.t_s, cmd))

    def advance(self, step_s: float) -> Update:
        """Fly step_s seconds on (a whole number of pose rows) and return the Update."""
        if not self._started:
            raise RuntimeError("call start() first")
        if self._finished:
            raise RuntimeError("the run is finished")
        n = step_s * self.drone.pose_rate_hz
        if abs(n - round(n)) > 1e-6 or round(n) < 1:
            raise ValueError(f"step_s {step_s} is not a whole number (>= 1) of pose rows at {self.drone.pose_rate_hz:g} a second")
        times = self.drone.advance_rows(int(round(n)))
        replay = self.drone.replay()
        out = []
        for t in times:
            _, reps = self.chain.step(t, replay)
            out += [self._ground_report(r, t, replay) for r in reps if r.logged and not r.lost]
        out.sort(key=lambda r: (r.t_s, r.tag_number))
        return Update(self.t_s, self.drone.state(), tuple(out))

    def _ground_report(self, r, received_s: float, replay: ReplayDrone) -> GroundReport:
        if r.pulse_index is not None:
            p = self.chain.records[(r.tag_id, r.pulse_index)]
            pose = (p.lat_deg, p.lon_deg, p.amsl_m, p.roll_deg, p.pitch_deg, p.yaw_deg)
        else:  # a false report or a pulse_detector fold: the drone at the report's time (run.pulse_log_lines)
            q = replay.poses_at(np.array([min(max(r.t_s, replay.start_s), replay.end_s)]))
            pose = tuple(float(q[k][0]) for k in ("lat_deg", "lon_deg", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg"))
        return GroundReport(r.t_s, received_s, r.tag_id, self._numbers[r.tag_id], self._freq[r.tag_id], r.snr_db,
                            r.noise_dbm_per_hz, pose[0], pose[1], pose[2], pose[2] - self.base_amsl_m, *pose[3:])

    def finish(self, algorithm: dict | None = None) -> RunResult:
        """End the run at the present time and write the run folder. algorithm: run.json's
        `algorithm` block (algorithm_info gives it)."""
        if self._finished:
            raise RuntimeError("the run is finished")
        self._finished = True
        end = self.t_s
        self.chain.finish(end)
        out = self.out_dir
        write_pose_table(out / "poses.csv", self.drone.table())
        write_command_log(out / "commands.csv", self.commands)
        drone = ReplayDrone(read_pose_table(out / "poses.csv"))
        sim = simulation_of(self.chain, drone)
        meta = {"drone": self.drone.describe()}
        if algorithm is not None:
            meta["algorithm"] = algorithm
        return write_outputs(out, sim, meta)


def write_command_log(path: Path, commands: list[tuple[float, object]]) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COMMAND_LOG_COLUMNS)
        for t, c in commands:
            row = command_row(t, c)
            w.writerow([logs.fmt(row.get(k)) for k in COMMAND_LOG_COLUMNS])


# --- algorithms -------------------------------------------------------------------------------------


def load_algorithm(spec: str, base_dir: str | Path | None = None):
    """The class named by spec, "module:Class" (an importable module) or "path/to/file.py:Class"
    (a file, relative to base_dir if not absolute). Returns (class, source file or None)."""
    if ":" not in spec:
        raise ValueError(f"algorithm {spec!r}: give module:Class or path/file.py:Class")
    mod, cls = spec.rsplit(":", 1)
    if mod.endswith(".py"):
        path = Path(mod)
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"algorithm file {path} not found")
        name = "uavrt_sim_algorithm_" + hashlib.sha1(str(path).encode()).hexdigest()[:12]
        m = sys.modules.get(name)
        if m is None:
            s = importlib.util.spec_from_file_location(name, path)
            m = importlib.util.module_from_spec(s)
            sys.modules[name] = m
            s.loader.exec_module(m)
        source = path
    else:
        m = importlib.import_module(mod)
        source = Path(m.__file__) if getattr(m, "__file__", None) else None
    try:
        return getattr(m, cls), source
    except AttributeError:
        raise AttributeError(f"algorithm {spec!r}: no {cls} in {mod}") from None


def algorithm_info(algorithm, spec: str | None = None, source: Path | None = None) -> dict:
    """run.json's `algorithm` block: spec, name, version, settings, summary and the source file's
    SHA-256 (so a run says which code flew it, though a rerun never runs the algorithm again)."""
    summary = algorithm.summary() if hasattr(algorithm, "summary") else {}
    info = {"spec": spec, "name": getattr(algorithm, "name", type(algorithm).__name__),
            "version": str(getattr(algorithm, "version", "")), "settings": getattr(algorithm, "settings", {}),
            "summary": summary or {}}
    if source is not None:
        info["source_sha256"] = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    json.dumps(info)  # it must be JSON
    return info


def fly(scenario_path, algorithm, out_dir=None, *, duration_s: float, step_s: float = 1.0, spec: str | None = None,
        source: Path | None = None, **sim_kw) -> RunResult:
    """Fly algorithm over the scenario for duration_s (or until it returns End), stepping step_s at
    a time, and write the run folder. sim_kw: Sim's keywords."""
    sim = Sim(scenario_path, out_dir, **sim_kw)
    upd = sim.start()
    while upd.t_s < duration_s - 1e-9:
        cmd = algorithm.step(upd)
        if isinstance(cmd, End):
            break
        if cmd is not None:
            sim.command(cmd)
        upd = sim.advance(min(step_s, round((duration_s - upd.t_s) * sim.drone.pose_rate_hz) / sim.drone.pose_rate_hz))
    return sim.finish(algorithm_info(algorithm, spec, source))


__all__ = ["GroundReport", "Sim", "Update", "algorithm_info", "fly", "load_algorithm", "write_command_log"]
