#!/usr/bin/env python3
"""Write the run plans (plans/vm.yaml for uavrt_detection, plans/mac.yaml for pulse_detector.py) that
run_detector.py executes. Task w4-2. Every setting is stated here with its source.

    python make_plans.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent

# uavrt_detection as it flew at Cumbria on 2025-11-21: detector_40.config and detector_42.config in
# FLIGHT_TESTING_DATA/2025-11-21-Cumbria-Day5-Fri/DRONE_LOGS/Logs-Detectors-*/ (identical on all five
# flights apart from folder paths, validation/cumbria/checks_output.txt section 11).
CUMBRIA = dict(detector="uavrt_detection", exe="/home/parallels/repos/uavrt_detection/uavrt_detection",
               threshold_cache="/home/parallels/w4-2/cache", id=40, center_mhz=173.705, tag_mhz=173.705,
               fs=3750, tp=0.030, tip=1.505, tipu=0.060, tipj=0.020, K=3, pf=0.01, port_base=21000)
# The bench test of 2026-11-27 (detector_2.config in FLIGHT_TESTING_DATA/2026-11-27-Bench_Leakage_and_Levels/
# 03_DETECTION_THRESHOLD/DRONE_LOGS/Logs/Logs-Detectors-*): 15 ms pulses every 1.000 s, false-alarm
# probability 0.05, HF+ at 3,840 samples/s (sessions 01-00-00 to 01-12-01) and Mini at 3,750 (01-14-06 on).
BENCH_HF = dict(CUMBRIA, id=2, center_mhz=160.172, tag_mhz=160.172, fs=3840, tp=0.015, tip=1.000, pf=0.05,
                port_base=21100)
BENCH_MINI = dict(BENCH_HF, fs=3750, port_base=21200)
# pulse_detector.py as MavlinkTagController2 would start it for the Cumbria tag
# (controller/CommandHandler.cpp, _startPythonDetector, commit 37082ff), with TagTracker's defaults for
# Python mode (TagTracker 3087d20, custom/src/Settings/Custom.SettingsGroup.json: pythonK 20,
# pythonFalseAlarmMode Normal = 5e-2 (CustomSettings.h NormalPf), detectionMargin 1.0,
# confidenceRatio 1.3), on the HF+ chain (3,840 samples/s, the rate the controller passes in HF mode).
PYDET = dict(detector="pulse_detector.py", repo="/Users/mws22/Developer/uavrt/MavlinkTagController2", id=40,
             center_mhz=173.705, tag_mhz=173.705, fs=3840, tp=0.030, tip=1.505, K=20, pf=0.05, margin=1.0,
             confidence=1.3, port_base=22000)

# Stream offsets (tag carrier minus channel center). Cumbria: the median logged frequency of each tag's
# primary detector in validation/cumbria/pulses.csv, minus its channel center: tag A (id 40, center
# 173.705000 MHz) -1809 Hz; tag B (id 42, center 173.873750 MHz) -398 Hz. Bench: the generator's
# offset from the channel center, +480 Hz (HF+) and +490 Hz (Mini) (threshold_analysis.py, CFG f0).
# pulse_detector.py: +480 Hz, since -1809 Hz lies outside its usable band (USABLE_BAND_FRACTION 0.9 of
# +-1920 Hz) and outside the HF+ decimator's passband (uavrt_sim/sitl/hfplus.py, MAX_STREAM_OFFSET_HZ).
OFF_A, OFF_B, OFF_BENCH_HF, OFF_BENCH_MINI, OFF_PYDET = -1809.0, -398.0, 480.0, 490.0, 480.0

# Noise density, dB re 1 IQ unit^2/Hz: -158 dBm/Hz (the surveys' noise, validation/cumbria/README.md) at
# the Mini's calibration of +59.81 dB (flights.yaml noise_calibration_db). Both detectors scale their
# thresholds with the measured noise, so the level only sets the numbers' scale; it is checked by
# comparing the reported noise density with this value.
NOISE_DB = -98.0


def levels(lo, hi, step):
    return [round(float(x), 2) for x in np.arange(lo, hi + step / 2, step)]


def vm_plan():
    runs = {}
    seed = 1000

    def add(name, settings, offset, spec, n, **kw):
        nonlocal seed
        seed += 1
        runs[name] = {"settings": settings, "feed": dict(offset_hz=offset, levels=spec, n_pulses=int(n),
                                                          seed=seed, noise_db=NOISE_DB, **kw)}

    # Warm-up runs first: each settings set's first run builds its threshold cache (run alone).
    add("bh-warm", "bench_hf", OFF_BENCH_HF, "const:40", 30)
    add("bm-warm", "bench_mini", OFF_BENCH_MINI, "const:40", 30)
    # Cumbria settings, tag A and tag B offsets: constant P/N0, 0.5 dB steps, more pulses in the transition.
    for tag, off in (("a", OFF_A), ("b", OFF_B)):
        for lv in levels(16, 36, 0.5) + [38, 40, 42, 45, 50, 55, 60]:
            n = 1000 if 20 <= lv <= 32 else 300
            add(f"c{tag}-{lv:05.1f}", "cumbria", off, f"const:{lv}", n)
    # Noise only: false reports per hour (two seeds, 8 h each).
    for i in range(2):
        add(f"cn-{i}", "cumbria", OFF_A, "noise", 19140)
    # Mixed levels: each pulse's P/N0 drawn uniformly, independently, over the transition and beyond.
    for i, off in enumerate((OFF_A, OFF_B)):
        add(f"cm-{i}", "cumbria", off, "uniform:18:38", 8000)
    # Bench settings, HF+ and Mini.
    for lv in levels(20, 34, 0.5) + [36, 38, 41.7, 45]:
        add(f"bh-{lv:05.1f}", "bench_hf", OFF_BENCH_HF, f"const:{lv}", 600 if lv <= 34 else 300, tp=0.015)
    for lv in levels(21, 33, 1.0) + [41.7]:
        add(f"bm-{lv:05.1f}", "bench_mini", OFF_BENCH_MINI, f"const:{lv}", 400, tp=0.015)
    # The bench's 15 ms pulse under the Cumbria settings (detector set for 30 ms), and the tags' 30 ms
    # pulse under the bench settings (set for 15 ms): how much of the bench/field difference is the width.
    for lv in levels(20, 32, 1.0):
        add(f"cw-{lv:05.1f}", "cumbria", OFF_B, f"const:{lv}", 400, tp=0.015)
    return {"python": "/home/parallels/w4-2/venv/bin/python",
            "settings": {"cumbria": CUMBRIA, "bench_hf": BENCH_HF, "bench_mini": BENCH_MINI}, "runs": runs}


def mac_plan(lo=12.0, hi=27.0):
    runs = {}
    seed = 5000

    def add(name, spec, n, **kw):
        nonlocal seed
        seed += 1
        runs[name] = {"settings": "pydet", "feed": dict(offset_hz=OFF_PYDET, levels=spec, n_pulses=int(n),
                                                         seed=seed, noise_db=NOISE_DB, **kw)}

    # Constant P/N0: 200 folds of 20 pulses in the transition, 60 outside.
    for lv in levels(10, 30, 0.5) + [32, 35, 40, 45, 50]:
        add(f"pc-{lv:05.1f}", f"const:{lv}", 4000 if lo <= lv <= hi else 1200)
    # Noise only: 16 h in 8 runs.
    for i in range(8):
        add(f"pn-{i}", "noise", 4785)
    # Mixed levels, independently per pulse.
    for i in range(4):
        add(f"pm-{i}", "uniform:6:32", 4000)
    # Mixed levels whose fold means fall in the transition (uniform 12 to 24 dB-Hz: mean 19.3 dB-Hz).
    for i in range(4, 8):
        add(f"pm-{i}", "uniform:12:24", 4000)
    return {"python": "/Users/mws22/Developer/uavrt_sim_worktrees/w4-2-detection-curves/.venv/bin/python",
            "settings": {"pydet": PYDET}, "runs": runs}


def main():
    for name, plan in (("vm.yaml", vm_plan()), ("mac.yaml", mac_plan())):
        path = HERE / "plans" / name
        path.write_text("# Written by make_plans.py; edit that, not this.\n" + yaml.safe_dump(plan, sort_keys=False))
        n = sum(r["feed"]["n_pulses"] for r in plan["runs"].values())
        print(f"{path.name}: {len(plan['runs'])} runs, {n} pulse intervals")


if __name__ == "__main__":
    main()
