"""The batch runner: many trials of the fast simulator over seeds and the ranges of uncertain
parameters (DESIGN.md decisions 8 and 9, section 12's phase 3). Task w5-2.

    uavrt-sim fast sweep SWEEP.yaml [--out FOLDER] [--processes N]

**The sweep file** (YAML; paths relative to the sweep file):

    name: phase3-graythwaite          # names the default sweep folder
    scenario: base.yaml               # the base scenario
    set:                              # optional: fixed changes to the base scenario
      receiver.report_loss_fraction: 0.00165
    algorithm:                        # who flies: a search algorithm (sim.py) ...
      class: lawnmower.py:Lawnmower   #   module:Class, or path/file.py:Class
      settings: {spacing_m: 61}       #   its keyword arguments
    # poses: track.csv                # ... or a pose table to replay (instead of algorithm)
    flight:                           # optional, with an algorithm: sim.fly's keywords
      duration_s: 1500                #   the longest a trial flies (required with an algorithm)
      step_s: 1.0                     #   the algorithm's step (default 1 s)
      pose_rate_hz: 10                #   pose-table rows a second (default 10)
      limits: {min_agl_m: 10}         #   kinematic.Limits to change
    vary:                             # the parameters swept, every combination
      fading.shadowing_sigma_db: {from: 2.9, to: 4.4, count: 4}   # count values, ends included
      fading.k_factor_db: [-3, -0.5, 2]                            # or a list
      algorithm.settings.above_takeoff_m: [61, 122]                # an algorithm setting
    seeds: 20                         # 0 to 19; or a list, such as [3, 7, 11]
    processes: 8                      # optional; --processes overrides; default: CPUs - 1

A dotted path names a key in the scenario file (`fading.k_factor_db`, `receiver.noise_floor_dbm_per_hz`),
with [i] for a list item (`tags[0].eirp_dbm`) or [id] for the tag with that id (`tags[B].eirp_dbm`);
`algorithm.settings.<key>` names an algorithm setting. The seed is the scenario's `seed`, set per
trial, so every combination of parameters is run with the same seeds (the same random draws where
the parameters allow, which makes the combinations' differences cleaner).

**The sweep folder** (default <data folder>/sweeps/<name>/): `sweep.yaml`, a copy of the sweep
file; `index.csv`, one row per trial; `trials/t00000/`, ... one run folder per trial (run.py, sim.py)
plus `trial.json` (the trial's number, seed, parameters, status, error if any, run time). Trials are
numbered over the parameter combinations in the file's order, the last varying fastest, then the
seeds. Each trial's scenario.yaml is the base scenario with its changes made, written out by PyYAML
(so its comments are gone), with `site: site.yaml`.

**Rerunning a sweep** skips every trial whose trial.json says done with the same seed and
parameters (a different one is an error: write to a new folder), runs the rest (failed ones too),
and writes the index again from every trial folder. A trial that fails is recorded and the sweep
goes on. **Any trial reproduces from its folder alone**: `uavrt-sim fast verify FOLDER` reruns it
(run.rerun) into a temporary folder and compares every file (run.compare_folders); given a sweep
folder, `--random N` checks N trials picked at random.

**index.csv** columns: trial, seed, the varied paths, status, run_time_s (wall clock), flight_s (the
pose table's length), min_agl_m and below_min_agl_s (kinematic runs: kinematic.py), then per tag `<id>_sent`, `<id>_detected`
(confirmed on the drone), `<id>_reported` (in the pulse log), `<id>_lost` (radio link) and
`<id>_false`, then the algorithm's summary flattened as `alg_<key>_<key>`; where the summary has
`estimates: {tag id: {lat_deg, lon_deg}}`, `<id>_estimate_error_m` is the horizontal distance from
the estimate to the tag's true position (rf_prop geometry.ground_distance_m).

Worker processes keep one rf_prop Link per scenario that differs only in seed, fading, name and
the receiver's noise floor, loss and detector (none enters the median link); verify checks that a
fresh Link gives the same files.
"""

from __future__ import annotations

import copy
import csv
import itertools
import json
import os
import re
import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import yaml

from ..models.scenario import data_dir

TRIAL_DIGITS = 5
_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[([^\]]+)\]")


# --- the sweep file ---------------------------------------------------------------------------------


class SweepError(ValueError):
    pass


def parse_path(path: str) -> list:
    """'tags[0].eirp_dbm' -> ['tags', 0, 'eirp_dbm']; '[B]' stays a string, looked up by tag id."""
    out = []
    pos = 0
    for m in _PATH_TOKEN.finditer(path):
        if m.start() != pos and path[pos] != ".":
            raise SweepError(f"cannot read the path {path!r}")
        key, idx = m.group(1), m.group(2)
        if key is not None:
            out.append(key)
        else:
            out.append(int(idx) if re.fullmatch(r"-?\d+", idx) else ("id", idx))
        pos = m.end()
        if pos < len(path) and path[pos] == ".":
            pos += 1
    if not out:
        raise SweepError(f"empty path {path!r}")
    return out


def set_path(doc, path: str, value) -> None:
    """Set a dotted path in a loaded YAML document (dicts and lists)."""
    keys = parse_path(path)
    cur = doc
    for i, k in enumerate(keys):
        last = i == len(keys) - 1
        if isinstance(k, tuple):  # [id]: the list item whose 'id' is this
            if not isinstance(cur, list):
                raise SweepError(f"{path}: [{k[1]}] needs a list")
            hits = [x for x in cur if isinstance(x, dict) and str(x.get("id")) == k[1]]
            if len(hits) != 1:
                raise SweepError(f"{path}: no single item with id {k[1]!r}")
            if last:
                raise SweepError(f"{path}: cannot replace a whole item")
            cur = hits[0]
        elif isinstance(k, int):
            if not isinstance(cur, list) or not -len(cur) <= k < len(cur):
                raise SweepError(f"{path}: no item [{k}]")
            if last:
                cur[k] = value
            else:
                cur = cur[k]
        else:
            if not isinstance(cur, dict):
                raise SweepError(f"{path}: {k!r} is inside something that is not a mapping")
            if last:
                cur[k] = value
            else:
                if k not in cur:
                    cur[k] = {}
                cur = cur[k]


def values_of(spec, path: str) -> list:
    """A vary entry: a list of values, or {from, to, count} (count values from `from` to `to`, ends
    included, rounded to 10 decimals so that 2.9 + 0.5 is written 3.4)."""
    if isinstance(spec, list):
        if not spec:
            raise SweepError(f"vary.{path}: empty list")
        return list(spec)
    if isinstance(spec, dict) and set(spec) == {"from", "to", "count"}:
        n = int(spec["count"])
        if n < 1:
            raise SweepError(f"vary.{path}: count must be >= 1")
        if n == 1:
            return [float(spec["from"])]
        return [round(float(v), 10) for v in np.linspace(float(spec["from"]), float(spec["to"]), n)]
    raise SweepError(f"vary.{path}: give a list of values or {{from, to, count}}")


class Sweep:
    """A parsed sweep file (module docstring)."""

    KEYS = {"name", "scenario", "set", "algorithm", "poses", "flight", "vary", "seeds", "processes"}

    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.base_dir = self.path.parent
        self.text = self.path.read_text(encoding="utf-8")
        d = yaml.safe_load(self.text) or {}
        if not isinstance(d, dict):
            raise SweepError(f"{self.path}: a sweep file is a mapping")
        bad = set(d) - self.KEYS
        if bad:
            raise SweepError(f"{self.path}: unknown key(s) {sorted(bad)}; known: {sorted(self.KEYS)}")
        for k in ("name", "scenario", "seeds"):
            if k not in d:
                raise SweepError(f"{self.path}: missing {k!r}")
        self.name = str(d["name"])
        self.scenario = (self.base_dir / d["scenario"]).resolve()
        self.set = dict(d.get("set") or {})
        if ("algorithm" in d) == ("poses" in d):
            raise SweepError(f"{self.path}: give either algorithm or poses")
        self.algorithm = d.get("algorithm")
        if self.algorithm is not None:
            if not isinstance(self.algorithm, dict) or "class" not in self.algorithm:
                raise SweepError(f"{self.path}: algorithm needs class (module:Class or file.py:Class)")
            self.algorithm = {"class": str(self.algorithm["class"]), "settings": dict(self.algorithm.get("settings") or {})}
            self.flight = dict(d.get("flight") or {})
            if "duration_s" not in self.flight:
                raise SweepError(f"{self.path}: flight.duration_s is needed with an algorithm")
        else:
            self.flight = {}
        self.poses = (self.base_dir / d["poses"]).resolve() if "poses" in d else None
        self.vary = {str(k): values_of(v, str(k)) for k, v in (d.get("vary") or {}).items()}
        for k in self.vary:
            if k.startswith("algorithm.") and not k.startswith("algorithm.settings."):
                raise SweepError(f"vary.{k}: only algorithm.settings.<key> can be varied")
            if k.startswith("algorithm.") and self.algorithm is None:
                raise SweepError(f"vary.{k}: there is no algorithm")
            if k == "seed":
                raise SweepError("vary.seed: use seeds")
            parse_path(k)
        s = d["seeds"]
        self.seeds = list(range(int(s))) if isinstance(s, int) else [int(x) for x in s]
        if not self.seeds or any(x < 0 for x in self.seeds):
            raise SweepError(f"{self.path}: seeds must be a count >= 1 or a list of seeds >= 0")
        self.processes = d.get("processes")

    def trials(self) -> list[dict]:
        """Every trial: its number, seed and parameter values, in the order of the module docstring."""
        keys = list(self.vary)
        out = []
        for combo in itertools.product(*(self.vary[k] for k in keys)):
            for seed in self.seeds:
                out.append({"trial": len(out), "seed": seed, "params": dict(zip(keys, combo))})
        return out


def trial_name(n: int) -> str:
    return f"t{n:0{TRIAL_DIGITS}d}"


# --- one trial ----------------------------------------------------------------------------------------


_LINKS: dict = {}


def _link_key(doc: dict) -> str:
    d = copy.deepcopy(doc)
    for k in ("seed", "fading", "name"):
        d.pop(k, None)
    for k in ("noise_floor_dbm_per_hz", "report_loss_fraction", "detector"):
        d.get("receiver", {}).pop(k, None)
    for t in d.get("tags", []):
        for k in ("pulse", "timing", "detector_setting"):
            t.pop(k, None)
    return json.dumps(d, sort_keys=True, default=str)


def _link_for(doc: dict, scenario):
    from rf_prop import link as rf_link

    key = _link_key(doc)
    if key not in _LINKS:
        _LINKS.clear()
        _LINKS[key] = rf_link.Link(scenario)
    return _LINKS[key]


def trial_scenario(sweep: Sweep, trial: dict, folder: Path) -> Path:
    """Write the trial's scenario and site into its folder; returns the scenario's path."""
    doc = yaml.safe_load(sweep.scenario.read_text(encoding="utf-8"))
    for k, v in sweep.set.items():
        set_path(doc, k, v)
    for k, v in trial["params"].items():
        if not k.startswith("algorithm."):
            set_path(doc, k, v)
    doc["seed"] = int(trial["seed"])
    site_src = (sweep.scenario.parent / doc["site"]).resolve()
    doc["site"] = "site.yaml"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(site_src, folder / "site.yaml")
    head = (f"# Trial {trial_name(trial['trial'])} of sweep {sweep.name!r} (uavrt_sim.fast.sweep): the base scenario\n"
            f"# {sweep.scenario.name} with the sweep's set and vary values and seed {trial['seed']}.\n")
    p = folder / "scenario.yaml"
    p.write_text(head + yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return p


def run_trial(job: dict) -> dict:
    """Run one trial into its folder (in a worker process). Returns its trial.json."""
    from ..models.scenario import load_scenario
    from .run import run
    from .sim import fly, load_algorithm

    sweep = Sweep(job["sweep_path"])
    trial = job["trial"]
    folder = Path(job["folder"])
    t0 = time.time()
    info = {"trial": trial["trial"], "seed": trial["seed"], "params": trial["params"], "sweep": sweep.name}
    try:
        if folder.exists():
            shutil.rmtree(folder)
        sc_path = trial_scenario(sweep, trial, folder)
        doc = yaml.safe_load(sc_path.read_text(encoding="utf-8"))
        link = _link_for(doc, load_scenario(sc_path))
        if sweep.algorithm is not None:
            cls, source = load_algorithm(sweep.algorithm["class"], sweep.base_dir)
            settings = dict(sweep.algorithm["settings"])
            for k, v in trial["params"].items():
                if k.startswith("algorithm.settings."):
                    settings[k[len("algorithm.settings."):]] = v
            alg = cls(**settings)
            fl = dict(sweep.flight)
            duration, step = float(fl.pop("duration_s")), float(fl.pop("step_s", 1.0))
            fly(sc_path, alg, folder, duration_s=duration, step_s=step, spec=sweep.algorithm["class"], source=source,
                link=link, **fl)
        else:
            run(sc_path, sweep.poses, folder, link=link)
        info["status"] = "done"
    except Exception as e:  # noqa: BLE001  a failed trial is recorded and the sweep goes on
        info["status"] = "failed"
        info["error"] = f"{type(e).__name__}: {e}"
        info["traceback"] = traceback.format_exc()
    info["run_time_s"] = round(time.time() - t0, 3)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trial.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return info


# --- the sweep ----------------------------------------------------------------------------------------


def _done(folder: Path, trial: dict) -> bool:
    p = folder / "trial.json"
    if not p.is_file():
        return False
    info = json.loads(p.read_text(encoding="utf-8"))
    if info.get("seed") != trial["seed"] or info.get("params") != trial["params"]:
        raise SweepError(f"{folder} holds a trial with other parameters ({info.get('seed')}, {info.get('params')}); "
                         "the sweep file changed: write to a new folder")
    return info.get("status") == "done" and (folder / "run.json").is_file()


def default_processes() -> int:
    return max(1, (os.cpu_count() or 2) - 1)


def run_sweep(sweep_path: str | Path, out: str | Path | None = None, processes: int | None = None,
              log=print) -> Path:
    """Run every trial not yet done, in parallel, and write sweep.yaml and index.csv. Returns the folder."""
    sweep = Sweep(sweep_path)
    out = Path(out) if out is not None else data_dir() / "sweeps" / sweep.name
    out.mkdir(parents=True, exist_ok=True)
    if (out / "sweep.yaml").is_file() and (out / "sweep.yaml").read_text(encoding="utf-8") != sweep.text:
        raise SweepError(f"{out} holds another sweep file; write to a new folder")
    (out / "sweep.yaml").write_text(sweep.text, encoding="utf-8")
    trials = sweep.trials()
    todo = [t for t in trials if not _done(out / "trials" / trial_name(t["trial"]), t)]
    n_proc = int(processes or sweep.processes or default_processes())
    log(f"sweep {sweep.name}: {len(trials)} trials, {len(trials) - len(todo)} already done, {len(todo)} to run "
        f"on {n_proc} processes; folder {out}")
    jobs = [{"sweep_path": str(sweep.path), "trial": t, "folder": str(out / "trials" / trial_name(t["trial"]))}
            for t in todo]
    t0 = time.time()
    failed = 0

    def report(k, info):
        nonlocal failed
        failed += info["status"] != "done"
        el = time.time() - t0
        log(f"  {k}/{len(jobs)} {trial_name(info['trial'])} {info['status']} in {info['run_time_s']:.1f} s"
            f" ({el:.0f} s so far, about {el / k * (len(jobs) - k):.0f} s to go)"
            + (f": {info['error']}" if info["status"] != "done" else ""))

    if n_proc == 1:
        for k, j in enumerate(jobs, 1):
            report(k, run_trial(j))
    elif jobs:
        with ProcessPoolExecutor(max_workers=n_proc) as ex:
            futs = [ex.submit(run_trial, j) for j in jobs]
            for k, f in enumerate(as_completed(futs), 1):
                report(k, f.result())
    wall = time.time() - t0
    write_index(sweep, out)
    log(f"ran {len(jobs)} trials in {wall:.0f} s ({failed} failed); index: {out / 'index.csv'}")
    return out


def _flatten(prefix: str, v, out: dict) -> None:
    if isinstance(v, dict):
        for k, x in v.items():
            _flatten(f"{prefix}_{k}", x, out)
    elif isinstance(v, (list, tuple)):
        out[prefix] = json.dumps(v)
    else:
        out[prefix] = v


def index_row(sweep: Sweep, trial: dict, folder: Path) -> dict:
    from rf_prop import geometry

    row = {"trial": trial_name(trial["trial"]), "seed": trial["seed"], **trial["params"]}
    tj = folder / "trial.json"
    info = json.loads(tj.read_text(encoding="utf-8")) if tj.is_file() else {"status": "not run"}
    row["status"] = info.get("status")
    row["run_time_s"] = info.get("run_time_s")
    rj = folder / "run.json"
    if info.get("status") != "done" or not rj.is_file():
        return row
    meta = json.loads(rj.read_text(encoding="utf-8"))
    row["flight_s"] = meta["pose_table"]["end_s"] - meta["pose_table"]["start_s"]
    row["min_agl_m"] = meta.get("drone", {}).get("min_agl_m")
    row["below_min_agl_s"] = meta.get("drone", {}).get("below_min_agl_s")
    for tid, c in meta["counts"].items():
        if tid == "all":
            continue
        row[f"{tid}_sent"] = c["simulated"]
        row[f"{tid}_detected"] = c["detected"]
        row[f"{tid}_reported"] = c["reported"]
        row[f"{tid}_lost"] = c["reports_lost"]
        row[f"{tid}_false"] = c["false_reports"]
    summary = meta.get("algorithm", {}).get("summary") or {}
    if summary:
        tags = {t["id"]: t for t in yaml.safe_load((folder / "scenario.yaml").read_text(encoding="utf-8"))["tags"]}
        for tid, e in (summary.get("estimates") or {}).items():
            if tid in tags and "lat_deg" in e and "lon_deg" in e:
                row[f"{tid}_estimate_error_m"] = round(float(geometry.ground_distance_m(
                    e["lat_deg"], e["lon_deg"], tags[tid]["lat_deg"], tags[tid]["lon_deg"])), 3)
        flat: dict = {}
        _flatten("alg", summary, flat)
        row.update(flat)
    return row


def write_index(sweep: Sweep, out: Path) -> Path:
    rows = [index_row(sweep, t, out / "trials" / trial_name(t["trial"])) for t in sweep.trials()]
    cols: list = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    p = out / "index.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    return p


# --- checking trials ----------------------------------------------------------------------------------


def verify(folders, random_n: int | None = None, seed: int = 0, log=print) -> bool:
    """Rerun run folders from themselves and compare every file (module docstring). A sweep folder
    with random_n: that many of its finished trials, picked with numpy's generator from seed."""
    import tempfile

    from .run import compare_folders, rerun

    runs = []
    for f in map(Path, folders):
        if (f / "trials").is_dir() and (f / "sweep.yaml").is_file():
            done = sorted(p for p in (f / "trials").iterdir() if (p / "run.json").is_file())
            if random_n is not None:
                pick = np.random.default_rng(seed).choice(len(done), size=min(random_n, len(done)), replace=False)
                done = [done[i] for i in sorted(pick)]
            runs += done
        else:
            runs.append(f)
    ok = True
    for r in runs:
        with tempfile.TemporaryDirectory() as d:
            t0 = time.time()
            rerun(r, Path(d) / "rerun")
            res = compare_folders(r, Path(d) / "rerun", ignore=("trial.json",))
        bad = [n for n, same in res.items() if not same]
        ok &= not bad
        log(f"{r}: {len(res)} files, " + ("all the same" if not bad else "DIFFER: " + ", ".join(bad))
            + f" ({time.time() - t0:.1f} s)")
    return ok


__all__ = ["Sweep", "SweepError", "parse_path", "run_sweep", "run_trial", "set_path", "trial_name", "values_of",
           "verify", "write_index"]

if __name__ == "__main__":  # pragma: no cover
    sys.exit("use: uavrt-sim fast sweep SWEEP.yaml")
