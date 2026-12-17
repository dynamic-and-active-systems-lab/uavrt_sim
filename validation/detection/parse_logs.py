"""Read the saved detector runs (task w4-2): the truth each run was fed, and what the detector reported.

A run folder (run_detector.py) holds run.json, truth.csv, detector.log.gz and, for
pulse_detector.py, detector_40.jsonl. This module turns one run into tables:

uavrt_detection (console log, uavrt_detection.m at commit 766a385):
- every segment it processed: its mode ("BEGINNING PROCESSING IN <D|C|T|I> MODE"), its length
  ("Samples in waveform"), whether it found a pulse group, and where it starts in the stream. The
  start comes from the first five real parts of the segment's samples, which the detector prints
  with 8 decimals ("First 5 entries of the real data block"): the stream is rebuilt from the run's
  seed (rebuild_stream, the same steps as feed.py) and the five values looked up in it.
- every pulse it printed ("EXPECTED GCS ENTRY", printpulseinfostruc.m: tag id, frequency, start
  time, predicted next start, SNR, STFT score, group counter, index in group, group SNR, noise PSD,
  detection status, confirmation status), and whether it was held back as a repeat ("This likely a
  repeat of a previously detected pulse. Will not be transmitted", uavrt_detection.m line 497).
- health: buffer resets ("STALE DATA FLAG") after the first segment, zero-filled gaps ("Missing
  samples"), skipped segments ("Significant time differences") and processing-lag resets
  ("WARNING!!! PROCESSING TIME"). A run with any of these after its first segment lost samples.

pulse_detector.py (detector_40.jsonl, shared/log_schema.py at commit 37082ff): every cycle's
"detection" or "no_detection" record, its "folds" record (the SNR of each of the K folds) and its
"cycle_threshold" record; gaps ("gap" records) and receive-ring drops ("session_end").

A reported pulse is matched to the true pulse whose start is nearest its start time, if within
MATCH_S and its frequency is within MATCH_HZ of the tag's; otherwise it is a false report.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

MATCH_S = 0.10   # a report within 0.1 s of a true pulse's start is that pulse (pulses are >= 1 s apart)
MATCH_HZ = 100.0  # the detector's own frequency tolerance between segments (confirmpulses.m, +-100 Hz)
PAYLOAD = 1023


def read_truth(run_dir):
    meta = {}
    with open(Path(run_dir) / "truth.csv") as fh:
        for line in fh:
            if not line.startswith("#"):
                break
            if ":" in line:
                k, v = line[1:].split(":", 1)
                meta[k.strip()] = v.strip()
    df = pd.read_csv(Path(run_dir) / "truth.csv", comment="#")
    return meta, df


def rebuild_stream(meta, n_samples=None):
    """The real parts of the samples feed.py sent (float32), rebuilt from the truth file's settings.

    Mirrors feed.py's loop step for step: the same random streams drawn in the same order."""
    from rf_prop.rng import stream
    from uavrt_sim.models import tag_signal as ts
    from uavrt_sim.models.scenario import PulseSpec, TimingSpec
    import feed

    fs, tp, tip = float(meta["fs"]), float(meta["tp"]), float(meta["tip"])
    seed, n = int(meta["seed"]), int(meta["n_pulses"])
    n0 = 10.0 ** (float(meta["noise_db"]) / 10.0)
    pulse = PulseSpec(width_s=tp, rise_s=float(meta["rise"]), frequency_offset_hz=0.0)
    phase_s = float(meta["pre_s"]) + float(stream(seed, "tag_phase").uniform(0.0, tip))
    train = ts.PulseTrain(TimingSpec(interval_s=tip), phase_s, stream(seed, "tag_timing"), stream(seed, "carrier_phase"))
    pulses = [train.next() for _ in range(n)]
    lv = feed.levels_for(meta["levels"], n, seed)
    rng = stream(seed, "noise")
    n_packets = int(meta["n_packets"])
    if n_samples is not None:
        n_packets = min(n_packets, int(math.ceil(n_samples / PAYLOAD)))
    off = float(meta["offset_hz"])
    out = np.empty(n_packets * PAYLOAD, dtype=np.float32)
    t = np.arange(PAYLOAD) / fs
    j = 0
    for i in range(n_packets):
        t0 = i * PAYLOAD / fs
        x = ts.noise_iq(PAYLOAD, n0, fs, rng).astype(np.complex128)
        while j < len(pulses) and pulses[j].start_s + tp < t0:
            j += 1
        k = j
        t1 = t0 + PAYLOAD / fs
        while k < len(pulses) and pulses[k].start_s < t1:
            p = pulses[k]
            if np.isfinite(lv[k]):
                tt = t0 + t - p.start_s
                on = (tt >= 0) & (tt <= tp)
                if on.any():
                    x[on] += ts.pulse_iq(tt[on], pulse, off, n0 * 10.0 ** (lv[k] / 10.0), p.carrier_phase_rad)
            k += 1
        out[i * PAYLOAD:(i + 1) * PAYLOAD] = x.astype(np.complex64).real
    return out


def _lines(run_dir):
    with gzip.open(Path(run_dir) / "detector.log.gz", "rt", errors="replace") as fh:
        yield from fh


RE_MODE = re.compile(r"BEGINNING PROCESSING IN (\w) MODE")
RE_NSAMP = re.compile(r"Samples in waveform: (\d+)")
RE_GCS = re.compile(r"^\s*(\d+), (\d+), ([\d.]+), ([-\d.e+]+), ([-\w.e+]+), ([-\w.e+]+), (\d+), (\d+), ([-\w.e+]+), ([-\w.e+]+), (\d+), (\d+)\s*$")


def parse_uavrt(run_dir, locate_segments=False):
    """Segments and printed pulses of one uavrt_detection run, and its health counts."""
    segs, reps = [], []
    health = {"stale_after_start": 0, "missing_samples": 0, "skipped_segments": 0, "lag_resets": 0,
              "segments": 0}
    seg = None
    want_first5 = False
    expect_gcs = False
    pending_repeat = []
    in_pulse_list = False
    for line in _lines(run_dir):
        # The detector prints some messages without a newline, so one line can hold two of them.
        if "Missing samples detected" in line:
            health["missing_samples"] += 1
        if "BUFFER FULL, PROCESSING SEGMENT" in line:
            seg = {"seg": len(segs), "mode": None, "n_samples": None, "first5": None, "found": False}
            segs.append(seg)
            health["segments"] += 1
            pending_repeat = []
            continue
        if "STALE DATA FLAG" in line and segs:
            health["stale_after_start"] += 1
        elif "Significant time differences" in line:
            health["skipped_segments"] += 1
        elif "WARNING!!! PROCESSING TIME" in line:
            health["lag_resets"] += 1
        if seg is None:
            continue
        m = RE_MODE.search(line)
        if m:
            seg["mode"] = m.group(1)
            continue
        m = RE_NSAMP.search(line)
        if m:
            seg["n_samples"] = int(m.group(1))
            continue
        if line.startswith("First 5 entries of the real data block"):
            want_first5 = True
            continue
        if want_first5:
            seg["first5"] = [v for v in line.strip().split(",") if v]
            want_first5 = False
            continue
        if line.startswith("Pulse at "):
            pending_repeat.append(False)
            continue
        if "^---This likely a repeat" in line and pending_repeat:
            pending_repeat[-1] = True
            continue
        if "EXPECTED GCS ENTRY" in line:
            expect_gcs = True
            continue
        if expect_gcs:
            expect_gcs = False
            m = RE_GCS.match(line)
            if not m:
                raise ValueError(f"{run_dir}: cannot read GCS entry {line!r}")
            g = m.groups()
            j = sum(1 for r in reps if r["seg"] == seg["seg"])
            reps.append({"seg": seg["seg"], "mode": seg["mode"], "freq_hz": int(g[1]), "t0_s": float(g[2]),
                         "snr_db": float(g[4]), "stft_score": float(g[5]), "group_seq": int(g[6]),
                         "group_ind": int(g[7]), "group_snr_db": float(g[8]), "noise_psd": float(g[9]),
                         "det": int(g[10]), "con": int(g[11]),
                         "repeat": bool(pending_repeat[j]) if j < len(pending_repeat) else False})
            seg["found"] = True
    segs = pd.DataFrame(segs)
    reps = pd.DataFrame(reps, columns=["seg", "mode", "freq_hz", "t0_s", "snr_db", "stft_score", "group_seq",
                                       "group_ind", "group_snr_db", "noise_psd", "det", "con", "repeat"])
    if locate_segments and len(segs):
        segs["start_sample"] = locate(run_dir, segs)
    return segs, reps, health


def locate(run_dir, segs):
    """Each segment's first sample's index in the stream, from its five printed real parts (-1 if not
    found). Values are compared as integers in units of 1e-8, the printed precision, within one unit."""
    meta, _ = read_truth(run_dir)
    x = np.rint(rebuild_stream(meta).astype(np.float64) * 1e8).astype(np.int64)
    order = np.argsort(x, kind="stable")
    xs = x[order]
    starts = []
    for f5 in segs["first5"]:
        found = -1
        if f5 and len(f5) >= 5:
            v = np.rint(np.array([float(s) for s in f5[:5]]) * 1e8).astype(np.int64)
            lo, hi = np.searchsorted(xs, v[0] - 1, "left"), np.searchsorted(xs, v[0] + 1, "right")
            for i in sorted(order[lo:hi]):
                if i + 5 <= x.size and np.all(np.abs(x[i:i + 5] - v) <= 1):
                    found = int(i)
                    break
        starts.append(found)
    return starts


def match(truth, t0_s, freq_hz, tag_hz):
    """Index of the true pulse each report is, or -1 (false report)."""
    st = truth["start_s"].to_numpy()
    out = np.full(len(t0_s), -1)
    if len(st) == 0:
        return out
    for i, (t, f) in enumerate(zip(t0_s, freq_hz)):
        j = int(np.argmin(np.abs(st - t)))
        if abs(st[j] - t) <= MATCH_S and abs(f - tag_hz) <= MATCH_HZ and np.isfinite(truth["pn0_dbhz"].iat[j]):
            out[i] = j
    return out


def parse_pydet(run_dir):
    """Cycles of one pulse_detector.py run (one row each) and its health counts."""
    cyc = {}
    health = {"gaps": 0, "ring_dropped": None, "unanalysed": None, "n_perm_min": None}
    startup = None
    nperm = []
    for line in open(Path(run_dir) / "detector_40.jsonl"):
        d = json.loads(line)
        t = d.get("type")
        if t == "startup":
            startup = d
        elif t in ("detection", "no_detection"):
            c = cyc.setdefault(d["cycle"], {"cycle": d["cycle"]})
            c["timestamp_ns"] = d["timestamp_ns"]
            c["detected"] = t == "detection"
            c["noise_psd"] = d["noise_psd"]
            if t == "detection":
                c.update(freq_hz=d["freq_hz"], snr_db=d["snr_db"], score_ratio=d["score_ratio"],
                         confidence=d["confidence"], status=d["detection_status"])
            else:
                b = d.get("best_candidate") or {}
                c.update(best_score_ratio=b.get("score_ratio"), best_freq_hz=b.get("freq_hz"))
        elif t == "folds":
            c = cyc.setdefault(d["cycle"], {"cycle": d["cycle"]})
            c["fold_snrs"] = d["fold_snrs"]
            c["fold_windows"] = d["fold_windows"]
            c["max_fold_fraction"] = d["max_fold_fraction"]
        elif t == "cycle_threshold":
            nperm.append(d["n_perm"])
        elif t == "gap_event":
            health["gaps"] += 1
        elif t == "session_end":
            health["ring_dropped"] = d["rx_ring_dropped"]
            health["unanalysed"] = d["unanalysed_segments"]
            health["gaps_zerofill"] = d["gap_zerofill_count"]
            health["gaps_reset"] = d["gap_reset_count"]
    health["n_perm_min"] = min(nperm) if nperm else None
    df = pd.DataFrame(sorted(cyc.values(), key=lambda c: c["cycle"]))
    return df, startup, health
