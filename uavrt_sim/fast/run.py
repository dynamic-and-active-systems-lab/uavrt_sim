"""One fast-simulator run: a scenario and a pose table in, a run folder out (INTERFACES section 13,
"Outputs of one run").

The run folder holds:

- `scenario.yaml`: the scenario file, byte for byte except that its top-level `site:` line reads
  `site: site.yaml`, so the folder runs on its own; `site.yaml`, the site file; `poses.csv`, the
  pose table, byte for byte;
- `run.json`: tool, seed, code and rf_prop versions, the detector per tag, the tag id map, the
  take-off ground and the counts (below), and `created_utc`, the only value that changes from one
  run of the same folder to the next; a run flown by a search algorithm (sim.py, task w5-2) adds
  `algorithm` and `drone`, which a rerun carries over;
- `truth.csv` and `Pulse-<start>.csv` (logs.py); `commands.csv` for a flown run (sim.py).

Counts per tag and for all tags: pulses_sent; simulated (inside the pose table); out_of_pose_table;
detected (pulses the detector confirmed, before the radio link); reported (pulses in the pulse
log); report_lost (pulses the radio link lost); pulse_log_records (records in the pulse log, false
reports included); false_reports (false reports the detector sent, lost or not); reports_lost
(records the radio link lost, false reports included).

The chain is stepped once per row of the pose table (chain.py's docstring says why), so a flown run
and its rerun from the folder give the same numbers to the last bit.

rerun(run folder, out folder) runs the folder's own copies again; the files it writes are the same,
byte for byte, apart from created_utc in run.json and truth.csv (tests/test_fast_run.py and
tests/test_fast_sim.py check it). Elevation data and antenna pattern files are not copied: they are
found as the site and scenario name them, in the shared data folder.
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
        """What reached the ground station's pulse log, in time order."""
        return sorted((r for r in self.reports if r.logged and not r.lost), key=lambda r: (r.t_s, r.tag_id))


def simulate(scenario: ScenarioSpec, drone: ReplayDrone, link: rf_link.Link | None = None, tables_root=None,
             confirm_share: float | None = None) -> Simulation:
    """Run the chain over the whole pose table, one step per row. link: a Link to reuse (built for a
    scenario with the same site, tags and receiver; the seed, fading and noise floor may differ, as
    none of them enters the median link). confirm_share: as detection.detector_for (None: measured)."""
    chain = FastChain(scenario, link=link, tables_root=tables_root, start_s=0.0, confirm_share=confirm_share)
    for t in drone.table.time_s:
        chain.step(float(t), drone)
    chain.finish(drone.end_s)
    return simulation_of(chain, drone)


def simulation_of(chain: FastChain, drone) -> Simulation:
    """The Simulation of a chain that has been stepped to the end of the drone's table and finished."""
    scenario = chain.scenario
    records = list(chain.records.values())
    reports = chain.reports
    lat, lon = takeoff_point(scenario)
    ground = float(chain.link.dem.elevation_amsl_m(lat, lon))
    counts = {}
    for t in scenario.tags:
        rs = [r for r in records if r.tag_id == t.id]
        xs = [x for x in reports if x.tag_id == t.id and x.logged]
        counts[t.id] = {
            "pulses_sent": len(rs),
            "simulated": sum(r.covered for r in rs),
            "out_of_pose_table": sum(not r.covered for r in rs),
            "detected": sum(r.reported or r.report_lost for r in rs),
            "reported": sum(r.reported for r in rs),
            "report_lost": sum(r.report_lost for r in rs),
            "pulse_log_records": sum(1 for x in xs if not x.lost),
            "false_reports": sum(1 for x in xs if x.false),
            "reports_lost": sum(1 for x in xs if x.lost),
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


def prepare_folder(scenario_path: str | Path, out: Path) -> ScenarioSpec:
    """Copy the scenario (its site line pointing at the copy) and its site file into the run folder,
    and load the scenario from the folder's copy, so that the run is made from the folder alone."""
    scenario_path = Path(scenario_path).resolve()
    out.mkdir(parents=True, exist_ok=True)
    text = _scenario_copy_text(scenario_path)
    site_rel = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))["site"]
    site_src = (scenario_path.parent / site_rel).resolve()
    (out / "scenario.yaml").write_text(text, encoding="utf-8")
    if site_src != (out / "site.yaml").resolve():
        shutil.copyfile(site_src, out / "site.yaml")
    return load_scenario(out / "scenario.yaml")


def write_outputs(out: Path, sim: Simulation, extra_meta: dict | None = None) -> RunResult:
    """Write run.json, truth.csv and the pulse log of a finished Simulation into the run folder,
    which already holds scenario.yaml, site.yaml and poses.csv. extra_meta: more run.json keys."""
    scenario, drone = sim.scenario, sim.drone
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
        # A number when held constant; "steady by level" for the measured shares (detection.confirmation_shares).
        "confirm_share": {t.id: (lambda d: "steady by level" if hasattr(d, "confirm_share") and d.confirm_share is None
                                 else getattr(d, "confirm_share", None))(sim.chain.detectors[t.id]) for t in scenario.tags},
        "report_loss_fraction": sim.chain.report_loss_fraction,
        "tag_id_map": {t.id: numbers[t.id] for t in scenario.tags},
        "noise_floor_dbm_per_hz": scenario.receiver.noise_floor_dbm_per_hz,
        "takeoff": dict(zip(("lat_deg", "lon_deg"), takeoff_point(scenario)),
                        ground_amsl_m=sim.takeoff_ground_amsl_m,
                        gps_antenna_on_landed_drone_m=logs.GPS_ANTENNA_ON_LANDED_DRONE_M),
        "counts": sim.counts,
    }
    meta.update(extra_meta or {})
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


# run.json keys a flown run adds, which a rerun carries over; files beside the pose table it copies.
CARRIED_META = ("algorithm", "drone")
CARRIED_FILES = ("commands.csv",)


def run(scenario_path: str | Path, poses_path: str | Path, out_dir: str | Path | None = None,
        link: rf_link.Link | None = None, tables_root=None, extra_meta: dict | None = None,
        extra_files: tuple = ()) -> RunResult:
    """Simulate a scenario along a pose table and write the run folder (module docstring).
    extra_meta: more run.json keys; extra_files: files to copy into the folder as they are."""
    scenario_path, poses_path = Path(scenario_path).resolve(), Path(poses_path).resolve()
    out = Path(out_dir) if out_dir is not None else default_out_dir(load_scenario(scenario_path))
    # The inputs first, so that the run is made from the folder's own copies.
    scenario = prepare_folder(scenario_path, out)
    if poses_path != (out / "poses.csv").resolve():
        shutil.copyfile(poses_path, out / "poses.csv")
    for f in extra_files:
        f = Path(f).resolve()
        if f != (out / f.name).resolve():
            shutil.copyfile(f, out / f.name)
    drone = ReplayDrone(out / "poses.csv")
    sim = simulate(scenario, drone, link=link, tables_root=tables_root)
    return write_outputs(out, sim, extra_meta)


def rerun(run_dir: str | Path, out_dir: str | Path, tables_root=None, link: rf_link.Link | None = None) -> RunResult:
    """Run a run folder's own scenario, site and pose table again into out_dir, carrying over a
    flown run's algorithm and drone description (run.json) and its command log."""
    run_dir = Path(run_dir)
    extra, files = {}, []
    meta_path = run_dir / "run.json"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        extra = {k: meta[k] for k in CARRIED_META if k in meta}
    files = [run_dir / n for n in CARRIED_FILES if (run_dir / n).is_file()]
    return run(run_dir / "scenario.yaml", run_dir / "poses.csv", out_dir, tables_root=tables_root, link=link,
               extra_meta=extra, extra_files=tuple(files))


def compare_folders(a: str | Path, b: str | Path, ignore: tuple = ()) -> dict[str, bool]:
    """File by file, whether two run folders hold the same bytes, apart from lines holding
    created_utc (run.json and truth.csv). A file in only one folder counts as different. ignore:
    file names left out (a sweep's trial.json)."""
    a, b = Path(a), Path(b)
    names = sorted(({p.name for p in a.iterdir() if p.is_file()} | {p.name for p in b.iterdir() if p.is_file()})
                   - set(ignore))
    out = {}
    for n in names:
        pa, pb = a / n, b / n
        if not (pa.is_file() and pb.is_file()):
            out[n] = False
            continue
        ta, tb = pa.read_bytes(), pb.read_bytes()
        if n in ("run.json", "truth.csv"):
            ta = b"\n".join(x for x in ta.split(b"\n") if b"created_utc" not in x)
            tb = b"\n".join(x for x in tb.split(b"\n") if b"created_utc" not in x)
        out[n] = ta == tb
    return out


__all__ = ["RunResult", "Simulation", "compare_folders", "prepare_folder", "rerun", "run", "simulate",
           "simulation_of", "tag_numbers", "write_outputs"]
