"""The check after each SITL run (task w3-1, step 5): did the chain receive what the injector sent?

1. Tuning. Every start of detection the controller logged (radio_center_frequency_hz) must
   equal the tuning in the injector's detection events and truth log, and every decimator the
   controller started must have run with --shift-khz 0 and no iq_simulator.py. Any mismatch
   fails the run.
2. Pulses. The Python detector reports one detection per cycle, timed at the start of the
   segment it searched (detector/pulse_detector.py:2622), and logs the K pulses it folded as
   STFT window indices ("fold_windows" in detector_<id>.jsonl). A pulse's time is then
   segment start + window index x window step / 3,840. The decimator stamps its stream from
   the wall clock read once, at its first output frame (decimator/src/main.cpp:312-315,
   351-353), so every detector time runs late by a constant, about 1,023 / 3,840 = 0.266 s plus
   delivery delay. The check estimates that constant as the median difference to the nearest
   truth pulse, then requires every confirmed pulse to fall within the detector's own timing
   tolerance of exactly one truth pulse. The logged fold windows are the comb's nominal
   positions, and each fold's power is the maximum over FOLD_LOCAL_RADIUS = 1 window either
   side (detector/pulse_detector.py:67, _pooled_power), so the detector accepts a pulse up to
   1.5 window steps from where it logs it (1 for the pooling, a half for the window grid). An
   unmatched pulse fails the run.
3. SNR. Per pulse, the detector's fold SNR is on-window power over noise power in one STFT
   window of n_w samples (detector/pulse_detector.py:1757-1759, fold_snrs_db). For a tone of power
   P in noise of density N0 that is 10 log10(P T_w / N0 + 1), T_w = n_w / 3,840. The check
   removes the +1 and compares with the truth log's P - N0 + 10 log10(T_w): measured minus true.
4. Noise. The detector's noise density (noise_psd, IQ units squared per hertz) in dBm/Hz with
   the HF+ calibration, against the truth log's noise_dbm_per_hz.
5. Position. From the scripted ground station's pulse reports (if given): the position the
   controller attached to each report (it looks the drone's position up at the report's start
   time, the segment start: TunnelProtocol.h, PythonPulseInfo_t), against (a) the truth log's
   pose for the report's first folded pulse, which the drone reaches up to a second later;
   (b) the truth log's track, interpolated linearly between pulses, at the report's start time
   as the controller read it (the detector's clock), which isolates the controller's own lookup;
   and (c) the same track at the true time the segment began (the detector's time minus the
   offset of step 2), which adds the decimator's clock lag: the error a user of the pulse log
   actually sees.
"""

from __future__ import annotations

import csv
import json
import logging
import math
import re
from pathlib import Path

import numpy as np

from ..models import geometry
from . import hfplus

logger = logging.getLogger(__name__)

# detector/pulse_detector.py:67, and half a window step for the window grid.
DETECTOR_FOLD_LOCAL_RADIUS = 1
TOLERANCE_STEPS = DETECTOR_FOLD_LOCAL_RADIUS + 0.5

CONTROLLER_START = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\|.\]\s+START_DETECTION received: .*radio_center_frequency_hz:(\d+)")
DECIMATOR_START = re.compile(r"Process start: airspyhf_decimator '([^']*)'")
SIMULATOR_START = re.compile(r"Process start: iq_simulator")


def read_truth(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(line for line in f if not line.startswith("#")))


def read_jsonl(path: Path) -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def check_tuning(events: list[dict], truth: list[dict], controller_log: Path) -> dict:
    """Step 1. Returns a dict with ok, and the details."""
    problems = []
    text = controller_log.read_text(errors="replace").splitlines()
    starts = [(f"{m.group(1)}:{m.group(2)}:{m.group(3)}", int(m.group(4))) for m in (CONTROLLER_START.search(l) for l in text) if m]
    decimators = [m.group(1) for m in (DECIMATOR_START.search(l) for l in text) if m]
    simulators = sum(1 for l in text if SIMULATOR_START.search(l))
    mav_starts = [e for e in events if e["event"] == "start" and e["source"] == "mavlink"]
    # The controller log may hold earlier sessions; the injector's starts are its last ones.
    ctl = starts[-len(mav_starts):] if mav_starts else []
    if len(starts) < len(mav_starts):
        problems.append(f"the injector saw {len(mav_starts)} starts of detection, the controller logged {len(starts)}")
    for ev, (stamp, center) in zip(mav_starts, ctl):
        if abs(ev["tuned_frequency_hz"] - center) > 0.5:
            problems.append(f"start at {stamp}: controller tuned to {center} Hz, injector used {ev['tuned_frequency_hz']:.0f} Hz")
    if not mav_starts and starts:
        problems.append("the controller started detection but the injector saw no start on its MAVLink stream; "
                        "it used the scenario's tuning")
    for cmdline in decimators[-max(len(mav_starts), 1):] if decimators else []:
        if "--shift-khz 0" not in cmdline:
            problems.append(f"decimator ran with a frequency shift: {cmdline.strip()}")
    if simulators:
        problems.append(f"iq_simulator.py was started {simulators} time(s): not --simulator external")
    # The truth log's tuning after each start must be that start's.
    times = [float(r["emit_wall_unix_s"]) for r in truth]
    for ev in events:
        if ev["event"] != "start":
            continue
        later = [e for e in events if e["event"] == "start" and e["wall_unix_s"] > ev["wall_unix_s"]]
        until = later[0]["wall_unix_s"] if later else math.inf
        rows = [r for r, t in zip(truth, times) if ev["wall_unix_s"] <= t < until]
        bad = [r for r in rows if abs(float(r["tuned_frequency_hz"]) - ev["tuned_frequency_hz"]) > 0.5]
        if bad:
            problems.append(f"{len(bad)} truth-log rows after the start at {ev['wall_unix_s']:.3f} carry another tuning")
    return {"ok": not problems, "problems": problems,
            "controller_starts": [{"time_utc": s, "radio_center_frequency_hz": c} for s, c in ctl],
            "injector_starts": [{"wall_unix_s": e["wall_unix_s"], "tuned_frequency_hz": e["tuned_frequency_hz"]} for e in mav_starts],
            "decimator_command_lines": decimators[-max(len(mav_starts), 1):] if decimators else []}


def detected_pulses(detector_log: Path, confirmed_only: bool = True) -> tuple[list[dict], dict]:
    """Each folded pulse of each (confirmed) detection: its detector time and fold SNR."""
    recs = read_jsonl(detector_log)
    startup = next(r for r in recs if r["type"] == "startup")
    step_s = startup["n_ws"] / startup["fs"]
    det = {r["cycle"]: r for r in recs if r["type"] == "detection"}
    out = []
    for f in (r for r in recs if r["type"] == "folds"):
        d = det.get(f["cycle"])
        if d is None or d["detection_status"] != 1:
            continue
        confirmed = d.get("confidence", "") == ""
        if confirmed_only and not confirmed:
            continue
        t0 = d["timestamp_ns"] / 1e9
        for k, (w, snr) in enumerate(zip(f["fold_windows"], f["fold_snrs"])):
            out.append({"cycle": f["cycle"], "fold": k, "detector_s": t0 + w * step_s, "fold_snr_db": snr,
                        "report_snr_db": d["snr_db"], "noise_psd": d["noise_psd"], "freq_hz": d["freq_hz"],
                        "segment_start_s": t0, "confirmed": confirmed})
    return out, startup


def match_pulses(pulses: list[dict], truth: list[dict], step_s: float) -> dict:
    """Step 2: a constant offset, then each detected pulse to the nearest truth pulse."""
    t_truth = np.array([float(r["emit_wall_unix_s"]) for r in truth])
    if not pulses or not len(t_truth):
        return {"ok": not pulses, "n_detected": len(pulses), "n_matched": 0, "offset_s": None, "matches": []}
    t_det = np.array([p["detector_s"] for p in pulses])
    nearest = np.abs(t_det[:, None] - t_truth[None, :]).argmin(axis=1)
    offset = float(np.median(t_det - t_truth[nearest]))
    t_adj = t_det - offset
    idx = np.abs(t_adj[:, None] - t_truth[None, :]).argmin(axis=1)
    resid = t_adj - t_truth[idx]
    tol = TOLERANCE_STEPS * step_s
    matches, used = [], {}
    for p, i, r in zip(pulses, idx, resid):
        ok = abs(r) <= tol
        matches.append({**p, "truth_row": int(i), "residual_s": float(r), "within_tolerance": ok})
        if ok:
            used.setdefault(int(i), []).append(p["cycle"])
    shared = {i: c for i, c in used.items() if len(c) > 1}
    n_ok = sum(m["within_tolerance"] for m in matches)
    return {"ok": n_ok == len(matches) and not shared, "n_detected": len(matches), "n_matched": n_ok,
            "offset_s": offset, "tolerance_s": tol, "truth_pulses_matched_twice": shared,
            "residual_s": _stats([m["residual_s"] for m in matches]), "matches": matches}


def snr_comparison(matches: list[dict], truth: list[dict], n_w: int, fs: float) -> dict:
    """Step 3 and 4."""
    t_w_db = 10 * math.log10(n_w / fs)
    diffs, noise_diffs, rows = [], [], []
    for m in matches:
        if not m["within_tolerance"]:
            continue
        r = truth[m["truth_row"]]
        true_db = float(r["received_power_dbm"]) - float(r["noise_dbm_per_hz"]) + t_w_db
        lin = 10 ** (m["fold_snr_db"] / 10) - 1
        measured_db = 10 * math.log10(lin) if lin > 0 else -math.inf
        diffs.append(measured_db - true_db)
        noise_dbm = 10 * math.log10(m["noise_psd"]) - hfplus.IQ2_DB_ABOVE_DBM
        noise_diffs.append(noise_dbm - float(r["noise_dbm_per_hz"]))
        rows.append({"cycle": m["cycle"], "fold": m["fold"], "pulse_index": int(r["pulse_index"]),
                     "slant_range_m": float(r["slant_range_m"]), "true_window_snr_db": true_db,
                     "measured_window_snr_db": measured_db, "measured_minus_true_db": measured_db - true_db})
    return {"measured_minus_true_db": _stats(diffs), "noise_measured_minus_true_db": _stats(noise_diffs),
            "window_s": n_w / fs, "per_pulse": rows}


def rise_and_fall(matches: list[dict], truth: list[dict]) -> dict:
    """Criterion 1: report SNR against time, before and after the closest pulse (Spearman's rho)."""
    per_cycle = {}
    for m in matches:
        if m["within_tolerance"]:
            r = truth[m["truth_row"]]
            per_cycle.setdefault(m["cycle"], (m["report_snr_db"], float(r["slant_range_m"]), float(r["emit_wall_unix_s"])))
    if len(per_cycle) < 4:
        return {"ok": False, "reason": "fewer than 4 confirmed reports"}
    v = sorted(per_cycle.values(), key=lambda x: x[2])
    snr = np.array([x[0] for x in v]); rng_m = np.array([x[1] for x in v]); t = np.array([x[2] for x in v])
    c = int(rng_m.argmin())
    before = _spearman(t[: c + 1], snr[: c + 1]) if c >= 2 else None
    after = _spearman(t[c:], snr[c:]) if len(t) - c >= 3 else None
    return {"ok": (before is not None and before > 0) and (after is not None and after < 0),
            "reports": len(v), "closest_report_range_m": float(rng_m[c]), "spearman_before_closest": before,
            "spearman_after_closest": after,
            "snr_first_closest_last_db": [float(snr[0]), float(snr[c]), float(snr[-1])],
            "range_first_closest_last_m": [float(rng_m[0]), float(rng_m[c]), float(rng_m[-1])]}


def positions(gcs_pulses: Path, matches: list[dict], truth: list[dict], home_amsl_m: float | None,
              offset_s: float | None) -> dict:
    """Step 5: the controller's attached position against the truth log's pose."""
    with open(gcs_pulses, newline="") as f:
        reports = [r for r in csv.DictReader(f) if r["detection_status"] in ("1", "2") and r["confirmed_status"] == "1"]
    first = {}
    for m in matches:
        if m["within_tolerance"] and m["fold"] == 0:
            first[m["cycle"]] = truth[m["truth_row"]]
    horiz, vert, dt, horiz_track, vert_track, horiz_lookup = [], [], [], [], [], []
    tt = np.array([float(t["emit_wall_unix_s"]) for t in truth])
    lat = np.array([float(t["drone_lat_deg"]) for t in truth])
    lon = np.array([float(t["drone_lon_deg"]) for t in truth])
    amsl = np.array([float(t["drone_amsl_m"]) for t in truth])
    for r in reports:
        lookup = float(r["start_time_seconds"])
        if len(tt) > 1 and tt[0] <= lookup <= tt[-1]:
            horiz_lookup.append(float(geometry.ground_distance_m(
                float(r["latitude"]), float(r["longitude"]), np.interp(lookup, tt, lat), np.interp(lookup, tt, lon))))
        if offset_s is not None and len(tt) > 1:
            when = lookup - offset_s
            if tt[0] <= when <= tt[-1]:
                horiz_track.append(float(geometry.ground_distance_m(
                    float(r["latitude"]), float(r["longitude"]), np.interp(when, tt, lat), np.interp(when, tt, lon))))
                if home_amsl_m is not None:
                    vert_track.append(home_amsl_m + float(r["altitude_rel"]) - float(np.interp(when, tt, amsl)))
        t = first.get(int(r["cycle_counter"]))
        if t is None:
            continue
        horiz.append(float(geometry.ground_distance_m(float(r["latitude"]), float(r["longitude"]),
                                                      float(t["drone_lat_deg"]), float(t["drone_lon_deg"]))))
        dt.append(float(t["emit_wall_unix_s"]) - float(r["start_time_seconds"]))
        if home_amsl_m is not None:
            vert.append(home_amsl_m + float(r["altitude_rel"]) - float(t["drone_amsl_m"]))
    return {"reports_compared": len(horiz),
            "vs_first_pulse_pose": {"horizontal_m": _stats(horiz), "vertical_m": _stats(vert) if vert else None,
                                    "pulse_time_minus_attached_time_s": _stats(dt)},
            "vs_track_at_lookup_time": {"horizontal_m": _stats(horiz_lookup)},
            "vs_track_at_true_time": {"horizontal_m": _stats(horiz_track),
                                      "vertical_m": _stats(vert_track) if vert_track else None}}


def _stats(x) -> dict | None:
    a = np.asarray([v for v in x if v is not None and np.isfinite(v)], dtype=float)
    if not len(a):
        return None
    return {"n": int(len(a)), "median": float(np.median(a)), "p5": float(np.percentile(a, 5)),
            "p95": float(np.percentile(a, 95)), "min": float(a.min()), "max": float(a.max()), "std": float(a.std())}


def _spearman(x, y) -> float:
    rx = np.argsort(np.argsort(x)); ry = np.argsort(np.argsort(y))
    return float(np.corrcoef(rx, ry)[0, 1])


def run_check(run_dir: Path, controller_log: Path, detector_dir: Path, gcs_pulses: Path | None = None,
              home_amsl_m: float | None = None) -> dict:
    run_dir, detector_dir = Path(run_dir), Path(detector_dir)
    truth = read_truth(run_dir / "truth.csv")
    events = read_jsonl(run_dir / "detection_events.jsonl")
    logs = sorted(detector_dir.glob("detector_*.jsonl"))
    if len(logs) != 1:
        raise SystemExit(f"{detector_dir}: expected one detector_<id>.jsonl, found {len(logs)}")
    pulses, startup = detected_pulses(logs[0])
    step_s = startup["n_ws"] / startup["fs"]
    result = {"tuning": check_tuning(events, truth, Path(controller_log))}
    m = match_pulses(pulses, truth, step_s)
    result["pulses"] = {k: v for k, v in m.items() if k != "matches"}
    result["snr"] = snr_comparison(m["matches"], truth, startup["n_w"], startup["fs"])
    result["rise_and_fall"] = rise_and_fall(m["matches"], truth)
    if gcs_pulses is not None:
        result["position"] = positions(Path(gcs_pulses), m["matches"], truth, home_amsl_m, m["offset_s"])
    result["ok"] = result["tuning"]["ok"] and result["pulses"]["ok"]
    return result


def main(args) -> int:
    home = getattr(args, "home_amsl_m", None)
    r = run_check(Path(args.run_dir), Path(args.controller_log), Path(args.detector_dir),
                  Path(args.gcs_pulses) if args.gcs_pulses else None, home)
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(r, indent=1, default=float))
    t, p, s = r["tuning"], r["pulses"], r["snr"]
    print(f"tuning: {'PASS' if t['ok'] else 'FAIL'}  controller {t['controller_starts']}  injector {t['injector_starts']}")
    for prob in t["problems"]:
        print(f"  problem: {prob}")
    print(f"pulses: {'PASS' if p['ok'] else 'FAIL'}  {p['n_matched']} of {p['n_detected']} confirmed pulses within "
          f"{(p.get('tolerance_s') or 0) * 1000:.1f} ms of one truth pulse; detector time minus truth "
          f"{p['offset_s'] if p['offset_s'] is None else round(p['offset_s'], 4)} s; residuals {p.get('residual_s')}")
    print(f"SNR measured minus true (per pulse, {s['window_s'] * 1000:.1f} ms window): {s['measured_minus_true_db']}")
    print(f"noise measured minus true: {s['noise_measured_minus_true_db']}")
    print(f"rise and fall: {r['rise_and_fall']}")
    if "position" in r:
        print(f"position: {r['position']}")
    print("RESULT", "PASS" if r["ok"] else "FAIL")
    return 0 if r["ok"] else 1
