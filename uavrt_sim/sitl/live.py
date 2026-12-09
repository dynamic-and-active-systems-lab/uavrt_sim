"""Live mode: the drone's pose and the operator's detection commands from PX4, packets out on
ZeroMQ, paced by the wall clock.

The injector reads its own PX4 MAVLink stream (docs/INTERFACES.md section 7, "HF+ IQ stream"),
not the controller's link. On it the injector identifies as the controller's component (system
1, component 191). It never sends as the controller: the only thing it sends is the reply to
PX4's own PING requests, which PX4 consumes and does not forward. That reply is what makes PX4
count component 191 as present on this link, and PX4 forwards a message addressed to a component
only to links where it has seen that component (PX4-Autopilot src/modules/mavlink/
mavlink_main.cpp, Mavlink::forward_message, and mavlink_receiver.cpp,
MavlinkReceiver::component_was_seen). So TagTracker's tunnel commands to the controller (tag
upload, start and stop of detection) reach the injector as well. See uavrt_sim/sitl/README.md
for how this was tested.
"""

from __future__ import annotations

import logging
import math
import queue
import signal
import threading
import time
from pathlib import Path

from ..models.link import Link
from ..models.scenario import ScenarioSpec
from . import hfplus, tunnel
from .injector import Injector, Pose, RunFiles, check_scenario, truth_comments

logger = logging.getLogger(__name__)

DEFAULT_MAVLINK = "udpin:127.0.0.1:14591"


class MavlinkInput:
    """Reads the injector's PX4 MAVLink stream on a thread: the latest pose, and tunnel commands
    addressed to the controller, turned into detection events by tunnel.DetectionWatcher."""

    def __init__(self, url: str = DEFAULT_MAVLINK, system_id: int = 1,
                 component_id: int = tunnel.CONTROLLER_COMPONENT_ID):
        from pymavlink import mavutil  # imported here so offline use needs no pymavlink

        self._mavutil = mavutil
        self.conn = mavutil.mavlink_connection(url, source_system=system_id, source_component=component_id)
        self.component_id = component_id
        self._lock = threading.Lock()
        self._position = None  # (lat, lon, amsl, boot_s, wall_s)
        self._attitude = None  # (roll, pitch, yaw) degrees
        self.events: queue.Queue = queue.Queue()
        self.watcher = tunnel.DetectionWatcher()
        self.counts: dict[str, int] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="mavlink-in", daemon=True)

    def start(self) -> "MavlinkInput":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    def latest(self, now_wall_s: float) -> Pose | None:
        with self._lock:
            if self._position is None or self._attitude is None:
                return None
            lat, lon, amsl, boot_s, wall_s = self._position
            roll, pitch, yaw = self._attitude
        return Pose(lat, lon, amsl, roll, pitch, yaw, wall_s, boot_s)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self.conn.recv_match(blocking=True, timeout=0.5)
            except OSError as e:
                logger.warning("MAVLink receive failed: %s", e)
                time.sleep(0.5)
                continue
            if msg is None:
                continue
            now = time.time()
            t = msg.get_type()
            self.counts[t] = self.counts.get(t, 0) + 1
            if t == "GLOBAL_POSITION_INT":
                # lat and lon in 1e-7 degrees, alt in mm above mean sea level (MAVLink common.xml).
                with self._lock:
                    self._position = (msg.lat * 1e-7, msg.lon * 1e-7, msg.alt * 1e-3, msg.time_boot_ms * 1e-3, now)
            elif t == "ATTITUDE":
                # Radians, PX4's convention (docs/INTERFACES.md section 2); yaw to 0..360.
                with self._lock:
                    self._attitude = (math.degrees(msg.roll), math.degrees(msg.pitch), math.degrees(msg.yaw) % 360.0)
            elif t == "PING":
                if msg.target_system == 0 and msg.target_component == 0:
                    # A ping request from PX4: answer it, addressed back to PX4 (MAVLink ping
                    # protocol), which keeps this link's component id known to PX4.
                    self.conn.mav.ping_send(msg.time_usec, msg.seq, msg.get_srcSystem(), msg.get_srcComponent())
            elif t == "TUNNEL" and msg.target_component == self.component_id:
                payload = bytes(msg.payload[: msg.payload_length])
                try:
                    ev = self.watcher.feed(payload)
                except Exception as e:  # a malformed command must not stop the pose reader
                    logger.warning("could not read a tunnel command: %s", e)
                    continue
                if ev is not None:
                    ev["wall_unix_s"] = now
                    self.events.put(ev)


def run_live(scenario: ScenarioSpec, out_dir: Path, mavlink_url: str = DEFAULT_MAVLINK,
             component_id: int = tunnel.CONTROLLER_COMPONENT_ID, duration_s: float | None = None,
             endpoint: str = hfplus.ENDPOINT) -> Path:
    """Publish the stream until stopped (Ctrl-C or SIGTERM) or for duration_s."""
    import zmq

    check_scenario(scenario)
    link = Link(scenario)  # opens the elevation data before the stream starts
    mav = MavlinkInput(mavlink_url, component_id=component_id).start()
    files = RunFiles(out_dir, scenario, "sitl",
                     truth_comments(hfplus.IQ2_DB_ABOVE_DBM, hfplus.SAMPLE_RATE_HZ, hfplus.SAMPLES_PER_PACKET, "live"))
    ctx = zmq.Context()
    pub = ctx.socket(zmq.PUB)
    # As Don's simulator (simulator/iq_simulator.py:607-610): a short send queue, no linger.
    pub.setsockopt(zmq.SNDHWM, 32)
    pub.setsockopt(zmq.LINGER, 0)
    pub.bind(endpoint)
    logger.info("publishing on %s; reading PX4 on %s as component %d; run files in %s", endpoint, mavlink_url,
                component_id, out_dir)

    stopping = threading.Event()

    def _stop(signum, frame):
        stopping.set()

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    time.sleep(0.5)  # let a subscriber that is already waiting connect, as Don's simulator does

    start_mono = time.monotonic()
    start_wall = time.time()
    inj = Injector(scenario, link, files, mav, start_wall)
    behind_warned_s = 0.0
    last_report = start_mono
    try:
        while not stopping.is_set():
            while True:
                try:
                    ev = mav.events.get_nowait()
                except queue.Empty:
                    break
                inj.apply_event(ev, source="mavlink", wall_s=ev["wall_unix_s"])
            seq, n0, x = inj.make_packet()
            pub.send(hfplus.encode_packet(seq, int(time.monotonic() * 1e6), x), copy=False)
            target = start_mono + inj.sample_offset / inj.fs
            lag = time.monotonic() - target
            if lag > 0.5 and lag > 2 * behind_warned_s:
                logger.warning("%.2f s behind the wall clock; catching up", lag)
                behind_warned_s = lag
            elif lag < 0:
                time.sleep(-lag)
                behind_warned_s = 0.0
            if duration_s is not None and inj.sample_offset / inj.fs >= duration_s:
                break
            if time.monotonic() - last_report > 30:
                last_report = time.monotonic()
                logger.info("stream %.0f s, %d pulses logged (%d before the first pose), pose %s",
                            inj.sample_offset / inj.fs, inj.pulses_logged, inj.pulses_without_pose,
                            "received" if mav.latest(time.time()) else "NOT received")
    finally:
        logger.info("stopped after %.1f s of stream: %d packets, %d pulses logged, %d before the first pose; "
                    "MAVLink messages seen: %s", inj.sample_offset / inj.fs, inj.sequence, inj.pulses_logged,
                    inj.pulses_without_pose, dict(sorted(mav.counts.items())))
        mav.stop()
        pub.close()
        ctx.term()
        files.close()
    return Path(out_dir)
