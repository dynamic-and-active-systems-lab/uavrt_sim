"""Were the short real misses lost on the radio link, or missed by the detector? (task w5-1)

The replay found real misses of 1 to 3 pulses that the simulator never makes (replay.py, runs.csv).
For every such hole in a primary detector's train in validation/cumbria/pulses.csv (drone at least
6 m above take-off on both sides), this looks in the drone's own detector log (detector_<id>.log in
the flight's Pi log folder, flights.yaml) for a row within 0.1 s of the missing pulse's time on the
Pi's clock. A row with confirmed_status 1 means the detector confirmed the pulse and the ground station
never logged it: lost between the drone and the ground. A row that is not confirmed means the detector
found the pulse but did not confirm its group.

Needs the raw logs (Michael's OneDrive, FLIGHT_TESTING_DATA, or $UAVRT_FLIGHT_DATA), so it is not part of
replay.py --check. Writes results/radio_drops.txt.

    python validation/fast_replay/radio_drops.py
"""

from __future__ import annotations

import csv
import os
import re
import sys
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
CUMBRIA = HERE.parents[0].parent / "validation" / "cumbria"
sys.path.insert(0, str(CUMBRIA / "scripts"))
import config  # noqa: E402  validation/cumbria/scripts/config.py: where the raw logs are

MAX_HOLE = 3
NEAR_S = 0.1
DETECTOR_ROW = re.compile(r"^\s*(\d+),\s*\d+,")


def read_detector_log(path, tag_id):
    """As validation/cumbria/scripts/build_dataset.py, read_detector_log (copied, since that module
    imports pyulog): the twelve fields of every pulse row the detector printed, tag_id, frequency_hz,
    start_time_seconds, predict_next_start_seconds, snr, stft_score, group_seq_counter, group_ind,
    group_snr, noise_psd, detection_status, confirmed_status."""
    out = []
    with open(path, errors="replace") as f:
        for line in f:
            m = DETECTOR_ROW.match(line)
            if not m or int(m.group(1)) != tag_id:
                continue
            fields = [x.strip() for x in line.split(",")]
            if len(fields) != 12:
                raise ValueError(f"unexpected detector row in {path}: {line!r}")
            out.append([float(x) for x in fields])
    return np.array(out, float).reshape(-1, 12)


def main() -> int:
    text = (CUMBRIA / "flights.yaml").read_text()
    flights = {f["flight_id"]: f for f in yaml.safe_load(text[text.index("\nflights:"):])["flights"]}
    with open(CUMBRIA / "pulses.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    with open(HERE / "inputs.csv", newline="") as f:
        interval = {(r["flight_id"], r["tag"]): float(r["interval_s"]) for r in csv.DictReader(f)}
    lines = ["Short holes in the real primary detectors' trains (1 to 3 pulses, drone at least 6 m up), and what the",
             "drone's own detector log holds within 0.1 s of each missing pulse. Written by validation/fast_replay/radio_drops.py.", ""]
    counts = {"confirmed on the drone, not in the ground log": 0, "found on the drone, not confirmed": 0, "nothing on the drone": 0}
    for fid, fl in flights.items():
        for tag in ("A", "B"):
            rs = sorted((r for r in rows if r["flight_id"] == fid and r["tag_name"] == tag), key=lambda r: float(r["pi_clock_s"]))
            if not rs:
                continue
            tid = int(rs[0]["tag_id"])
            T = interval[(fid, tag)]
            pi = np.array([float(r["pi_clock_s"]) for r in rs])
            h = np.array([float(r["drone_above_takeoff_m"]) for r in rs])
            d = read_detector_log(os.path.join(config.DATA_ROOT, fl["files"]["pi_log_dir"], f"detector_{tid}.log"), tid)
            for i in range(len(pi) - 1):
                k = int(round((pi[i + 1] - pi[i]) / T))
                if not (2 <= k <= MAX_HOLE + 1 and h[i] >= 6 and h[i + 1] >= 6):
                    continue
                for j in range(1, k):
                    t = pi[i] + j * (pi[i + 1] - pi[i]) / k
                    near = d[np.abs(d[:, 2] - t) < NEAR_S]
                    conf = near[near[:, 11] == 1]
                    if len(conf):
                        what = "confirmed on the drone, not in the ground log"
                        extra = f"SNR {conf[0, 4]:.1f} dB, group {int(conf[0, 6])}, place {int(conf[0, 7])}"
                    elif len(near):
                        what = "found on the drone, not confirmed"
                        extra = f"SNR {near[0, 4]:.1f} dB"
                    else:
                        what, extra = "nothing on the drone", ""
                    counts[what] += 1
                    lines.append(f"  {fid[19:]:11s} tag {tag} (detector {tid}), hole of {k - 1}, pulse {j}: {what}"
                                 + (f" ({extra})" if extra else ""))
    lines += ["", "Totals:"] + [f"  {k}: {v}" for k, v in counts.items()]
    (HERE / "results" / "radio_drops.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
