#!/usr/bin/env python3
"""Make a tag's pulses in white noise as receiver samples (IQ) and send them to a detector over UDP,
in the wire format both UAV-RT detectors read (task w4-2).

Wire format (both detectors): datagrams of 1024 complex float32 samples. The first is a time stamp,
not signal: the raw bytes of uint32 seconds and uint32 nanoseconds written into its two float32
slots; the other 1,023 are IQ. Sources: uavrt_detection.m lines 197-210 at commit 766a385
(typecast of dataReceived(1)), the hub's tools/sim/replay_iq_udp.py, and MavlinkTagController2's
detector/pulse_detector.py, decode_timestamp (commit 37082ff).

The signal is this project's own tag model, uavrt_sim/models/tag_signal.py: PulseTrain for the pulse
times and carrier phases, pulse_iq for each pulse (a tone at the stream offset with a rectangular or
raised-cosine envelope) and noise_iq for the white noise. Random draws come from rf_prop.rng.stream:
"tag_phase" (first pulse time), "carrier_phase", "noise", as docs/INTERFACES.md section 8 names
them, and "w4-2_levels" for the per-pulse levels of a mixed-level run, a name local to this script.

Levels. P/N0 is the pulse's power while on (IQ units squared) over the noise density (IQ units
squared per hertz), in dB-Hz. The noise density is fixed (--noise-db, dB re 1 IQ unit^2/Hz); each
pulse's power is N0 * 10^(P/N0 / 10).

Time stamps are a virtual clock: epoch + sample index / sample rate, so the stream can be sent faster
than real time. Neither detector compares packet time stamps with its own clock: uavrt_detection
compares each packet's stamp with the previous packet's (uavrt_detection.m lines 215-235), and
pulse_detector.py does the same in IqStream.append (detector/iq_stream.py). What limits the speed is
packet loss while a detector is busy, so --flow makes the sender wait for the detector (below).

Flow control, from the detector's own console log:
  uavrt:<log>    wait for "Starting processing", then never send while a segment is being processed
                 (between "BUFFER FULL, PROCESSING SEGMENT" and "TOTAL SEGMENT PROCESSING TIME").
                 Run the detector under `stdbuf -oL` so the log is written line by line.
  pydet:<log>    wait for "Waiting for data", then keep at most --lead-cycles cycles of samples ahead
                 of the cycles the detector has finished ("DETECTED" or "no detection" lines).
  none           pace at --speed times real time.
Every run's log is checked afterwards for gaps and drops (parse_logs.py), so a run that lost
samples is found rather than trusted.

Writes a truth file (CSV, with the settings in '#' comment lines): one row per pulse with its index,
start time on the stream clock, P/N0 and carrier phase.
"""

from __future__ import annotations

import argparse
import math
import os
import re
import socket
import struct
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
for p in (os.environ.get("W42_SRC"), str(HERE.parents[1])):
    if p and p not in sys.path:
        sys.path.insert(0, p)

from rf_prop.rng import stream  # noqa: E402
from uavrt_sim.models.scenario import PulseSpec, TimingSpec  # noqa: E402
from uavrt_sim.models import tag_signal as ts  # noqa: E402

FRAME_COMPLEX = 1024
PAYLOAD = FRAME_COMPLEX - 1


def stamp(ns: int) -> bytes:
    """The leading 8 bytes: uint32 seconds and uint32 nanoseconds (replay_iq_udp.py, timestamp_sample)."""
    sec, nsec = divmod(int(ns), 1_000_000_000)
    return struct.pack("<II", sec & 0xFFFFFFFF, nsec)


def levels_for(spec: str, n: int, seed: int) -> np.ndarray:
    """P/N0 of each pulse, dB-Hz; NaN for no pulse. spec: const:X, uniform:A:B, noise."""
    kind, *vals = spec.split(":")
    if kind == "const":
        return np.full(n, float(vals[0]))
    if kind == "uniform":
        a, b = float(vals[0]), float(vals[1])
        return stream(seed, "w4-2_levels").uniform(a, b, n)
    if kind == "noise":
        return np.full(n, np.nan)
    raise ValueError(f"unknown level spec {spec!r}")


class LogTail:
    """Read new whole lines of a growing text file."""

    def __init__(self, path: str):
        self.path = path
        self.pos = 0
        self.buf = ""

    def lines(self):
        try:
            with open(self.path, "r", errors="replace") as fh:
                fh.seek(self.pos)
                data = fh.read()
                self.pos = fh.tell()
        except FileNotFoundError:
            return []
        self.buf += data
        *done, self.buf = self.buf.split("\n")
        return done


class UavrtFlow:
    START = "Starting processing"
    BEGIN = "BUFFER FULL, PROCESSING SEGMENT"
    END = "TOTAL SEGMENT PROCESSING TIME"

    def __init__(self, path):
        self.tail = LogTail(path)
        self.started = False
        self.begun = 0
        self.ended = 0

    def poll(self):
        for line in self.tail.lines():
            if self.START in line:
                self.started = True
            elif self.BEGIN in line:
                self.begun += 1
            elif self.END in line:
                self.ended += 1

    def may_send(self, sent_samples):
        self.poll()
        return self.started and self.begun == self.ended

    def idle(self):
        self.poll()
        return self.begun == self.ended


class PydetFlow:
    START = "Waiting for data"
    # Lines carry a wall-clock prefix (shared/utc_log_stream.py), so the pattern is not anchored.
    CYCLE = re.compile(r"\[\s*\d+ [^\]]*\]\s+(DETECTED|no detection)")
    SEG = re.compile(r"Segment\s+(\d+) samples")
    WARM = re.compile(r"Warmup discard\s+([\d.]+) s")

    def __init__(self, path, fs, lead_cycles):
        self.tail = LogTail(path)
        self.fs = fs
        self.lead = lead_cycles
        self.started = False
        self.cycles = 0
        self.seg = None
        self.warm = 0

    def poll(self):
        for line in self.tail.lines():
            if self.START in line:
                self.started = True
            m = self.SEG.search(line)
            if m:
                self.seg = int(m.group(1))
            m = self.WARM.search(line)
            if m:
                self.warm = int(round(float(m.group(1)) * self.fs))
            if self.CYCLE.search(line):
                self.cycles += 1

    def may_send(self, sent_samples):
        self.poll()
        if not self.started or self.seg is None:
            return False
        return sent_samples < self.warm + (self.cycles + self.lead) * self.seg

    def idle(self):
        self.poll()
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip", default="127.0.0.1")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--fs", type=float, required=True, help="sample rate, Hz (the detector's Fs)")
    ap.add_argument("--offset-hz", type=float, required=True, help="tag carrier minus channel center, Hz")
    ap.add_argument("--tp", type=float, required=True, help="pulse width, s")
    ap.add_argument("--rise", type=float, default=0.0, help="raised-cosine edge, s (inside the width)")
    ap.add_argument("--tip", type=float, required=True, help="pulse interval, s")
    ap.add_argument("--levels", required=True, help="const:X | uniform:A:B | noise (dB-Hz)")
    ap.add_argument("--n-pulses", type=int, required=True)
    ap.add_argument("--noise-db", type=float, default=-98.0, help="noise density, dB re 1 IQ^2/Hz")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--pre-s", type=float, default=20.0, help="noise before the first pulse, s")
    ap.add_argument("--post-s", type=float, default=40.0, help="noise after the last pulse, s")
    ap.add_argument("--truth", required=True, help="truth CSV to write")
    ap.add_argument("--flow", default="none", help="uavrt:<log> | pydet:<log> | none")
    ap.add_argument("--lead-cycles", type=int, default=2)
    ap.add_argument("--speed", type=float, default=0.0, help="with --flow none: times real time (0 = no pacing)")
    ap.add_argument("--max-rate", type=float, default=2000.0, help="packets per second at most")
    ap.add_argument("--epoch", type=float, default=None, help="stream start, POSIX s (default: now)")
    ap.add_argument("--timeout-s", type=float, default=120.0, help="give up if the detector stalls this long")
    a = ap.parse_args(argv)

    fs = a.fs
    n0 = 10.0 ** (a.noise_db / 10.0)
    pulse = PulseSpec(width_s=a.tp, rise_s=a.rise, frequency_offset_hz=0.0)
    timing = TimingSpec(interval_s=a.tip)
    phase_s = a.pre_s + float(stream(a.seed, "tag_phase").uniform(0.0, a.tip))
    train = ts.PulseTrain(timing, phase_s, stream(a.seed, "tag_timing"), stream(a.seed, "carrier_phase"))
    pulses = [train.next() for _ in range(a.n_pulses)]
    lv = levels_for(a.levels, a.n_pulses, a.seed)
    noise_rng = stream(a.seed, "noise")
    total_s = (pulses[-1].start_s if pulses else a.pre_s) + a.tp + a.post_s
    n_packets = int(math.ceil(total_s * fs / PAYLOAD))
    epoch_ns = int(round((a.epoch if a.epoch is not None else time.time()) * 1e9))

    with open(a.truth, "w") as fh:
        for k in ("port", "fs", "offset_hz", "tp", "rise", "tip", "levels", "n_pulses", "noise_db", "seed",
                  "pre_s", "post_s"):
            fh.write(f"# {k}: {getattr(a, k)}\n")
        fh.write(f"# epoch_ns: {epoch_ns}\n# n_packets: {n_packets}\n# total_s: {n_packets * PAYLOAD / fs:.6f}\n")
        fh.write("# feed.py; levels are P/N0, dB-Hz; start_s on the stream clock (POSIX s)\n")
        fh.write("index,start_s,pn0_dbhz,carrier_phase_rad\n")
        for p, l in zip(pulses, lv):
            fh.write(f"{p.index},{epoch_ns / 1e9 + p.start_s:.6f},{l:.4f},{p.carrier_phase_rad:.6f}\n")

    if a.flow.startswith("uavrt:"):
        flow = UavrtFlow(a.flow.split(":", 1)[1])
    elif a.flow.startswith("pydet:"):
        flow = PydetFlow(a.flow.split(":", 1)[1], fs, a.lead_cycles)
    else:
        flow = None

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    t_wall0 = time.perf_counter()
    min_dt = 1.0 / a.max_rate
    last_send = 0.0
    j = 0  # first pulse that may still overlap the current packet
    t = np.arange(PAYLOAD) / fs
    for i in range(n_packets):
        n_start = i * PAYLOAD
        t0 = n_start / fs
        x = ts.noise_iq(PAYLOAD, n0, fs, noise_rng).astype(np.complex128)
        while j < len(pulses) and pulses[j].start_s + a.tp < t0:
            j += 1
        k = j
        t1 = t0 + PAYLOAD / fs
        while k < len(pulses) and pulses[k].start_s < t1:
            p = pulses[k]
            if np.isfinite(lv[k]):
                tt = t0 + t - p.start_s
                on = (tt >= 0) & (tt <= a.tp)
                if on.any():
                    x[on] += ts.pulse_iq(tt[on], pulse, a.offset_hz, n0 * 10.0 ** (lv[k] / 10.0), p.carrier_phase_rad)
            k += 1
        msg = stamp(epoch_ns + int(round(n_start * 1e9 / fs))) + x.astype("<c8").tobytes()

        stalled_since = time.monotonic()
        while flow is not None and not flow.may_send(n_start):
            if time.monotonic() - stalled_since > a.timeout_s:
                print(f"feed: detector stalled for {a.timeout_s:.0f} s at packet {i}", file=sys.stderr)
                return 2
            time.sleep(0.002)
        if flow is None and a.speed > 0:
            due = t_wall0 + t1 / a.speed
            while time.perf_counter() < due:
                time.sleep(min(0.002, max(0.0, due - time.perf_counter())))
        dt = time.perf_counter() - last_send
        if dt < min_dt:
            time.sleep(min_dt - dt)
        sock.sendto(msg, (a.ip, a.port))
        last_send = time.perf_counter()
        if i % 2000 == 0:
            el = time.perf_counter() - t_wall0
            print(f"feed: packet {i}/{n_packets}, {t1:.0f} s of stream in {el:.0f} s", flush=True)

    # Let the detector finish the last segment.
    t_end = time.monotonic()
    while flow is not None and not flow.idle() and time.monotonic() - t_end < a.timeout_s:
        time.sleep(0.05)
    time.sleep(1.0)
    el = time.perf_counter() - t_wall0
    print(f"feed: done, {n_packets} packets, {n_packets * PAYLOAD / fs:.0f} s of stream in {el:.0f} s "
          f"({n_packets * PAYLOAD / fs / max(el, 1e-9):.1f} x real time)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
