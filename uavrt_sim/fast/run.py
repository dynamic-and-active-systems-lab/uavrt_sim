"""One fast-simulator run: a scenario and a pose table in, a run folder out (INTERFACES section 13,
"Outputs of one run").

The run folder holds:

- `scenario.yaml`: the scenario file, byte for byte except that its top-level `site:` line reads
  `site: site.yaml`, so the folder runs on its own; `site.yaml`, the site file; `poses.csv`, the
  pose table, byte for byte;
- `run.json`: tool, seed, code and rf_prop versions, the detector per tag, the tag id map, the
  take-off ground and the counts (pulses sent, simulated, outside the pose table, reported, false
  reports), and `created_utc`, the only value that changes from one run of the same folder to the next;
- `truth.csv` and `Pulse-<start>.csv` (logs.py).

rerun(run folder, out folder) runs the folder's own copies again; the files it writes are the same,
byte for byte, apart from created_utc in run.json and truth.csv (tests/test_fast_run.py checks it).
Elevation data and antenna pattern files are not copied: they are found as the site and scenario
name them, in the shared data folder.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

import rf_prop
from rf_prop import link as rf_link

from ..models.scenario import ScenarioSpec, data_dir, load_scenario
from . import detection, logs
from .chain import FastChain, PulseRecord, detector_setting, tag_carrier_hz
from .drone import ReplayDrone

TOOL = "fast"


def code_version() -> str:
    """The git commit of this checkout, with "-dirty" if tracked files have uncommitted changes."""
    here = Path(__file__).resolve().parent
    try:
        commit = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True, text=True,
                                check=True, timeout=5).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(here), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=5).stdout.strip()
        return commit + ("-dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def takeoff_point(scenario: ScenarioSpec) -> tuple[float, float]:
    """The scenario's take-off point, else the site's reference point (gap 10)."""
    t = scenario.takeoff
    if t is not None:
        return t.lat_deg, t.lon_deg
    r = scenario.site.reference
    return r.lat_deg, r.lon_deg


@dataclass
class Simulation:
    """What one run simulated, before anything is written."""

    scenario: ScenarioSpec
    drone: ReplayDrone
    records: list[PulseRecord]
    reports: list[detection.Report]
    chain: FastChain
    takeoff_ground_amsl_m: float
    counts: dict = field(default_factory=dict)

    def logged_reports(self) -> list[detection.Report]:
        return sorted((r for r in self.reports if r.logged), key=lambda r: (r.t_s, r.tag_id))


def simulate(scenario: ScenarioSpec, drone: ReplayDrone, link: rf_link.Link | None = None, tables_root=None) -> Simulation:
    """Run the chain over the whole pose table. link: a Link to reuse (built for a scenario with the
    same site, tags and receiver; the seed and the noise floor may differ, as neither enters the median link)."""
    chain = FastChain(scenario, link=link, tables_root=tables_root, start_s=0.0)
    records, reports = chain.step(drone.end_s, drone)
    reports += chain.finish(drone.end_s)
    lat, lon = takeoff_point(scenario)
    ground = float(chain.link.dem.elevation_amsl_m(lat, lon))
    counts = {}
    for t in scenario.tags:
        rs = [r for r in records if r.tag_id == t.id]
        counts[t.id] = {
            "pulses_sent": len(rs),
            "simulated": sum(r.covered for r in rs),
            "out_of_pose_table": sum(not r.covered for r in rs),
            "reported": sum(r.reported for r in rs),
            "pulse_log_records": sum(1 for x in reports if x.tag_id == t.id and x.logged),
            "false_reports": sum(1 for x in reports if x.tag_id == t.id and x.false),
        }
    counts["all"] = {k: sum(c[k] for c in counts.values()) for k in next(iter(counts.values()))}
    return Simulation(scenario, drone, records, reports, chain, ground, counts)


def tag_numbers(scenario: ScenarioSpec) -> dict[str, int]:
    """TagTracker's tag_id for each tag: 1, 2, ... in the scenario's order (INTERFACES section 13)."""
    return {t.id: i + 1 for i, t in enumerate(scenario.tags)}


def pulse_log_lines(sim: Simulation) -> list[str]:
    sc = sim.scenario
    numbers = tag_numbers(sc)
    tags = {t.id: t for t in sc.tags}
    cal = logs.NOISE_CAL_DB.get(sc.receiver.type)
    if cal is None:
        raise ValueError(f"no noise calibration for receiver type {sc.receiver.type!r} (logs.NOISE_CAL_DB has "
                         f"{sorted(logs.NOISE_CAL_DB)}); the pulse log's noise_psd needs one")
    base = sim.takeoff_ground_amsl_m + logs.GPS_ANTENNA_ON_LANDED_DRONE_M
    start_utc = sim.drone.start_utc_unix_s
    by_pulse = {(r.tag_id, r.index): r for r in sim.records}
    covered = sorted((r for r in sim.records if r.covered), key=lambda r: r.t_s)
    cov_t = np.array([r.t_s for r in covered])
    out = [logs.pulse_log_header()]
    for rep in sim.logged_reports():
        tag = tags[rep.tag_id]
        ds = sim.chain.detectors[rep.tag_id].setting.detector_settings
        if rep.pulse_index is not None:
            p = by_pulse[(rep.tag_id, rep.pulse_index)]
            pose = (p.lat_deg, p.lon_deg, p.amsl_m, p.roll_deg, p.pitch_deg, p.yaw_deg)
        else:
            q = sim.drone.poses_at(np.array([min(max(rep.t_s, sim.drone.start_s), sim.drone.end_s)]))
            if q["covered"][0]:
                pose = tuple(float(q[k][0]) for k in ("lat_deg", "lon_deg", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg"))
            else:  # in a gap of the pose table: the last pose simulated before it
                j = max(int(np.searchsorted(cov_t, rep.t_s)) - 1, 0)
                p = covered[j]
                pose = (p.lat_deg, p.lon_deg, p.amsl_m, p.roll_deg, p.pitch_deg, p.yaw_deg)
        psd = 10.0 ** ((rep.noise_dbm_per_hz + cal) / 10.0)
        out.append(logs.pulse_log_record({
            "tag_id": numbers[rep.tag_id], "frequency_hz": int(round(tag_carrier_hz(tag))),
            "start_time_seconds": start_utc + rep.t_s, "predict_next_start_seconds": start_utc + rep.predict_next_s,
            "snr": rep.snr_db, "stft_score": logs.stft_score(psd, rep.snr_db, float(ds["fs"]), float(ds["tp"])),
            "group_seq_counter": rep.group_seq, "group_ind": rep.group_ind, "group_snr": rep.group_snr_db,
            "noise_psd": psd, "latitude": pose[0], "longitude": pose[1], "altitude_rel": pose[2] - base,
            "roll_deg": pose[3], "pitch_deg": pose[4], "yaw_deg": pose[5],
        }))
    return out


def _scenario_copy_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(r"^site:.*$", "site: site.yaml", text, count=1, flags=re.M)
    if n != 1:
        raise ValueError(f"{path}: no top-level 'site:' line to point at the run folder's copy")
    return new


def default_out_dir(scenario: ScenarioSpec) -> Path:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    return data_dir() / "runs" / scenario.name / stamp


@dataclass
class RunResult:
    out_dir: Path
    simulation: Simulation
    pulse_log: Path


def run(scenario_path: str | Path, poses_path: str | Path, out_dir: str | Path | None = None,
        link: rf_link.Link | None = None, tables_root=None) -> RunResult:
    """Simulate a scenario along a pose table and write the run folder (module docstring)."""
    scenario_path, poses_path = Path(scenario_path).resolve(), Path(poses_path).resolve()
    scenario = load_scenario(scenario_path)
    out = Path(out_dir) if out_dir is not None else default_out_dir(scenario)
    out.mkdir(parents=True, exist_ok=True)
    # The inputs first, so that the run is made from the folder's own copies.
    (out / "scenario.yaml").write_text(_scenario_copy_text(scenario_path), encoding="utf-8")
    site_rel = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))["site"]
    site_src = (scenario_path.parent / site_rel).resolve()
    if site_src != (out / "site.yaml").resolve():
        shutil.copyfile(site_src, out / "site.yaml")
    if poses_path != (out / "poses.csv").resolve():
        shutil.copyfile(poses_path, out / "poses.csv")
    scenario = load_scenario(out / "scenario.yaml")
    drone = ReplayDrone(out / "poses.csv")
    sim = simulate(scenario, drone, link=link, tables_root=tables_root)
    created = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    version = code_version()
    numbers = tag_numbers(scenario)
    meta = {
        "tool": TOOL, "scenario": scenario.name, "seed": scenario.seed, "code_version": version,
        "rf_prop_version": rf_prop.__version__, "created_utc": created,
        "inputs": {"scenario": "scenario.yaml", "site": "site.yaml", "poses": "poses.csv"},
        "pose_table": {"start_utc": drone.table.comments["start_utc"], "source": drone.table.comments["source"],
                       "start_s": drone.start_s, "end_s": drone.end_s, "max_gap_s": drone.table.max_gap_s},
        "detector": {t.id: dict(zip(("model", "setting"), detector_setting(scenario, t))) for t in scenario.tags},
        "tag_id_map": {t.id: numbers[t.id] for t in scenario.tags},
        "noise_floor_dbm_per_hz": scenario.receiver.noise_floor_dbm_per_hz,
        "takeoff": dict(zip(("lat_deg", "lon_deg"), takeoff_point(scenario)),
                        ground_amsl_m=sim.takeoff_ground_amsl_m,
                        gps_antenna_on_landed_drone_m=logs.GPS_ANTENNA_ON_LANDED_DRONE_M),
        "counts": sim.counts,
    }
    (out / "run.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    comments = {"tool": TOOL, "scenario": scenario.name, "seed": scenario.seed, "code_version": version,
                "created_utc": created, "pose_table": "poses.csv", "start_utc": drone.table.comments["start_utc"],
                "pulses_out_of_pose_table": sim.counts["all"]["out_of_pose_table"]}
    logs.write_truth(out / "truth.csv", comments, sim.records, scenario, drone.start_utc_unix_s,
                     sim.chain.tuned_frequency_hz)
    for old in out.glob("Pulse-*.csv"):
        old.unlink()
    plog = out / logs.pulse_log_name(drone.start_utc_unix_s)
    plog.write_text("\n".join(pulse_log_lines(sim)) + "\n", encoding="utf-8")
    return RunResult(out, sim, plog)


def rerun(run_dir: str | Path, out_dir: str | Path, tables_root=None) -> RunResult:
    """Run a run folder's own scenario, site and pose table again into out_dir."""
    run_dir = Path(run_dir)
    return run(run_dir / "scenario.yaml", run_dir / "poses.csv", out_dir, tables_root=tables_root)


__all__ = ["RunResult", "Simulation", "rerun", "run", "simulate", "tag_numbers"]
