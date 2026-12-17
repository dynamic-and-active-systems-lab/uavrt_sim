#!/usr/bin/env python3
"""Run one detector on one simulated stream and keep its log (task w4-2).

    python run_detector.py --plan plan.yaml --run <run id> --out <runs folder>
    python run_detector.py --plan plan.yaml --all --out <runs folder> --jobs 2 [--only <prefix>]

A plan (YAML) names each run's detector, its settings and the stream fed to it (feed.py). For each
run this writes, in <runs folder>/<run id>/: the detector's settings (for uavrt_detection the
config file it reads), run.json (everything about the run, including the detector's commit and
the binary's hash), truth.csv (feed.py), detector.log (its console), and for pulse_detector.py its
detector_<tag>.jsonl. A run whose folder holds run.json with "finished" set is skipped, so a batch
can be restarted.

uavrt_detection: started as MavlinkTagController2 starts it, `uavrt_detection <config>`
(controller/CommandHandler.cpp line 159), under `stdbuf -oL` so its console is written line by line
for the flow control. The build reads and writes its threshold cache in $HOME (main.cpp,
main_uavrt_detection, commit 766a385), so HOME is set to this task's own cache folder.
Its IQ recording and spectrogram record (data_record.<ID>.<n>.bin, spectro_segment.<ID>.<n>.csv in
logPath) are symbolic links to /dev/null, made before it starts, so long runs do not fill the disk;
the detector opens them as ordinary files (uavrt_detection.m line 75, wfmcsvwrite.m).

pulse_detector.py: started with the arguments MavlinkTagController2 gives it
(controller/CommandHandler.cpp, _startPythonDetector, commit 37082ff), except --pulse-port 0 (no
UDP reports; the reports are read from its log instead) and --log-dir the run folder.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import gzip
import hashlib
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def git_head(path):
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return None


def uavrt_config(run_id, s, port, log_dir):
    """The config file uavrt_detection reads: tab-separated 'key:\\tvalue' lines (DetectorConfig.m).

    Keys and their order follow the Cumbria configs (detector_40.config); ros2enable is left out,
    since the build has no ROS2 (commit 8225e15)."""
    rows = [
        ("ID", f"{s['id']}"),
        ("channelCenterFreqMHz", f"{s['center_mhz']:.6f}"),
        ("ipData", "127.0.0.1"),
        ("portData", f"{port}"),
        ("Fs", f"{s['fs']:g}"),
        ("tagFreqMHz", f"{s['tag_mhz']:.6f}"),
        ("tp", f"{s['tp']:.6f}"),
        ("tip", f"{s['tip']:.6f}"),
        ("tipu", f"{s['tipu']:.6f}"),
        ("tipj", f"{s['tipj']:.6f}"),
        ("K", f"{s['K']}"),
        ("opMode", s.get("opMode", "freqSearchHardLock")),
        ("excldFreqs", "[Inf, -Inf]"),
        ("falseAlarmProb", f"{s['pf']:.6f}"),
        ("dataRecordPath", f"{log_dir}/data_record_{s['id']}.bin"),
        ("logPath", f"{log_dir}"),
        ("startIndex", "1"),
        ("ipCntrl", "127.0.0.1"),
        ("portCntrl", f"{30000 + port % 1000}"),
        ("processedOuputPath", f"{log_dir}"),
        ("startInRunState", "true"),
        ("timeStamp", "1646403180.469"),
    ]
    return "#" * 50 + "\n" + "".join(f"{k}:\t{v}\n" for k, v in rows)


def pydet_command(s, port, log_dir, python):
    """pulse_detector.py's arguments as _startPythonDetector builds them (CommandHandler.cpp:191-203)."""
    return [python, "-u", str(Path(s["repo"]) / "detector" / "pulse_detector.py"),
            "--tp", f"{s['tp']:f}", "--tip", f"{s['tip']:f}", "--fs", f"{int(s['fs'])}", "--port", f"{port}",
            "--tag-id", f"{s['id']}", "--freq", f"{int(round(s['tag_mhz'] * 1e6))}", "--pulse-port", "0",
            "--center-freq", f"{s['center_mhz']:f}", "--pf", f"{s['pf']:f}",
            "--detection-margin", f"{s.get('margin', 1.0):f}", "--confidence-ratio", f"{s.get('confidence', 1.3):f}",
            "--k", f"{s['K']}", "--log-dir", str(log_dir)]


def feed_command(f, s, port, run_dir, flow, python):
    return [python, str(HERE / "feed.py"), "--port", str(port), "--fs", f"{s['fs']:g}",
            "--offset-hz", f"{f['offset_hz']:g}", "--tp", f"{f.get('tp', s['tp']):g}",
            "--rise", f"{f.get('rise', 0.0):g}", "--tip", f"{f.get('tip', s['tip']):g}",
            "--levels", f["levels"], "--n-pulses", str(f["n_pulses"]), "--noise-db", f"{f.get('noise_db', -98.0):g}",
            "--seed", str(f["seed"]), "--truth", str(run_dir / "truth.csv"), "--flow", flow,
            "--pre-s", f"{f.get('pre_s', 20.0):g}", "--post-s", f"{f.get('post_s', 40.0):g}"]


def run_one(plan, run_id, out, slot):
    r = plan["runs"][run_id]
    s = dict(plan["settings"][r["settings"]])
    f = r["feed"]
    run_dir = Path(out) / run_id
    meta_path = run_dir / "run.json"
    if meta_path.exists() and json.loads(meta_path.read_text()).get("finished"):
        return run_id, "skipped"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True)
    port = s.get("port_base", 21000) + slot
    python = plan.get("python", sys.executable)
    env = dict(os.environ, OPENBLAS_CORETYPE="ARMV8")  # MavlinkTagController2 detector/README.md, troubleshooting
    log = run_dir / "detector.log"
    meta = {"run_id": run_id, "settings_name": r["settings"], "settings": s, "feed": f, "port": port,
            "host": platform.node(), "machine": platform.machine(), "python": platform.python_version(),
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if s["detector"] == "uavrt_detection":
        exe = Path(s["exe"]).expanduser()
        cache = Path(s["threshold_cache"]).expanduser()
        cache.mkdir(parents=True, exist_ok=True)
        (run_dir / "detector.config").write_text(uavrt_config(run_id, s, port, run_dir))
        for name in (f"data_record.{s['id']}.1.bin", f"spectro_segment.{s['id']}.1.csv"):
            os.symlink("/dev/null", run_dir / name)
        cmd = ["stdbuf", "-oL", str(exe), str(run_dir / "detector.config")]
        env["HOME"] = str(cache)
        meta.update(exe=str(exe), exe_sha256=sha256(exe), commit=git_head(exe.parent),
                    threshold_cache_files={p.name: p.read_text().split() for p in sorted(cache.glob("*.threshold"))})
        flow = f"uavrt:{log}"
    else:
        cmd = pydet_command(s, port, run_dir, python)
        meta.update(commit=git_head(s["repo"]),
                    detector_sha256=sha256(Path(s["repo"]) / "detector" / "pulse_detector.py"))
        flow = f"pydet:{log}"
    meta["command"] = cmd
    fcmd = feed_command(f, s, port, run_dir, flow, python)
    meta["feed_command"] = fcmd
    meta_path.write_text(json.dumps(meta, indent=1))
    t0 = time.time()
    with open(log, "w") as lh:
        det = subprocess.Popen(cmd, stdout=lh, stderr=subprocess.STDOUT, cwd=run_dir, env=env,
                               start_new_session=True)
        try:
            with open(run_dir / "feed.log", "w") as fh:
                rc = subprocess.run(fcmd, stdout=fh, stderr=subprocess.STDOUT, env=env).returncode
        finally:
            os.killpg(det.pid, signal.SIGTERM)
            try:
                det.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(det.pid, signal.SIGKILL)
                det.wait()
    meta.update(feed_returncode=rc, wall_s=round(time.time() - t0, 1),
                finished=(rc == 0), finished_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if s["detector"] == "uavrt_detection":
        meta["threshold_cache_files_after"] = {p.name: p.read_text().split()
                                               for p in sorted(Path(s["threshold_cache"]).expanduser().glob("*.threshold"))}
    meta_path.write_text(json.dumps(meta, indent=1))
    with open(log, "rb") as src, gzip.open(str(log) + ".gz", "wb") as dst:
        shutil.copyfileobj(src, dst)
    log.unlink()
    return run_id, f"rc={rc} wall={meta['wall_s']} s"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--run", action="append", default=[])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--only", default="", help="with --all: only runs whose id starts with this")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=1)
    a = ap.parse_args(argv)
    plan = yaml.safe_load(open(a.plan))
    ids = list(plan["runs"]) if a.all else a.run
    ids = [i for i in ids if i.startswith(a.only)]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        slots = list(range(a.jobs))
        futs = {}
        pending = list(ids)
        while pending or futs:
            while pending and slots:
                rid = pending.pop(0)
                slot = slots.pop(0)
                futs[ex.submit(run_one, plan, rid, a.out, slot)] = slot
            done, _ = cf.wait(futs, return_when=cf.FIRST_COMPLETED)
            for fu in done:
                slots.append(futs.pop(fu))
                try:
                    print(*fu.result(), flush=True)
                except Exception as e:  # keep the batch going; the run has no "finished" mark
                    print("error", repr(e), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
