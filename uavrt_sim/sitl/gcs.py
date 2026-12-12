"""A scripted ground station: upload one tag, fly a straight line over it, start and stop
detection, and record every pulse report. For automated SITL runs, since TagTracker cannot be
scripted. Adopted from task w1-6's throwaway mini_gcs.py.

It speaks to the controller the way TagTracker does, with tunnel commands through PX4
(tunnel.py), and flies the drone with standard MAVLink commands to PX4: takeoff, arm, then
DO_REPOSITION to each end of the line. It plays the operator, so what it uploads is the
operator's belief; --upload-offset-hz makes that belief wrong on purpose.
"""

from __future__ import annotations

import csv
import logging
import math
import struct
import threading
import time
from pathlib import Path

from ..models import geometry
from ..models.scenario import ScenarioSpec
from ..models.types import GeoPoint
from . import tunnel

logger = logging.getLogger(__name__)

GCS_SYSTEM_ID = 255
GCS_COMPONENT_ID = 190  # MAV_COMP_ID_MISSIONPLANNER, as TagTracker's QGroundControl base uses

PULSE_COLUMNS = ("received_wall_unix_s",) + tuple(
    ("collection_id", "slice_id", "tag_id", "frequency_hz", "cycle_counter", "start_time_seconds",
     "predict_next_start_seconds", "snr", "score_ratio", "signal_psd", "noise_psd", "detection_status",
     "confirmed_status", "rate_state", "candidate_id", "latitude", "longitude", "altitude_rel", "roll_deg",
     "pitch_deg", "yaw_deg"))


class Gcs:
    def __init__(self, url: str, out_dir: Path):
        from pymavlink import mavutil

        self.mavutil = mavutil
        self.m = mavutil.mavlink_connection(url, source_system=GCS_SYSTEM_ID, source_component=GCS_COMPONENT_ID)
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._pulses = open(self.out_dir / "gcs_pulses.csv", "w", newline="")
        self._pw = csv.writer(self._pulses)
        self._pw.writerow(PULSE_COLUMNS)
        self._log = open(self.out_dir / "gcs.log", "a")
        self.request_id = int(time.time()) & 0xFFFFFF
        self.position = None
        self.home = None
        self.pulse_count = self.confirmed = 0
        self._stop = threading.Event()
        threading.Thread(target=self._heartbeats, daemon=True).start()

    def note(self, text: str) -> None:
        line = f"{time.time():.3f} {text}"
        logger.info(text)
        self._log.write(line + "\n")
        self._log.flush()

    def _heartbeats(self):
        mav = self.mavutil.mavlink
        while not self._stop.is_set():
            self.m.mav.heartbeat_send(mav.MAV_TYPE_GCS, mav.MAV_AUTOPILOT_INVALID, 0, 0, 0)
            time.sleep(1)

    def close(self):
        self._stop.set()
        self._pulses.close()
        self._log.close()

    # --- receiving ---------------------------------------------------------------------------

    def handle(self, msg):
        t = msg.get_type()
        if t == "GLOBAL_POSITION_INT":
            self.position = (msg.lat * 1e-7, msg.lon * 1e-7, msg.alt * 1e-3, msg.relative_alt * 1e-3)
        elif t == "HOME_POSITION":
            self.home = (msg.latitude * 1e-7, msg.longitude * 1e-7, msg.altitude * 1e-3)
        elif t == "STATUSTEXT":
            self.note(f"STATUSTEXT [{msg.get_srcSystem()}/{msg.get_srcComponent()}] {msg.text}")
        elif t == "COMMAND_ACK":
            return ("command_ack", msg.command, msg.result)
        elif t == "TUNNEL" and msg.get_srcComponent() == tunnel.CONTROLLER_COMPONENT_ID:
            payload = bytes(msg.payload[: msg.payload_length])
            cmd, _rid, body = tunnel.command(payload)
            if cmd == tunnel.CMD_ACK:
                acked, acked_rid, result = tunnel.ACK.unpack_from(body)
                text = body[tunnel.ACK.size:].split(b"\0")[0].decode(errors="replace")
                self.note(f"ACK command={acked} request_id={acked_rid} result={result} {text!r}")
                return ("ack", acked, acked_rid, result)
            if cmd == tunnel.CMD_PYTHON_PULSE:
                p = tunnel.decode_python_pulse(body)
                self._pw.writerow([f"{time.time():.6f}"] + [p[c] for c in PULSE_COLUMNS[1:]])
                self._pulses.flush()
                self.pulse_count += 1
                self.confirmed += p["confirmed_status"]
                self.note(f"PYTHON_PULSE cycle={p['cycle_counter']} status={p['detection_status']} "
                          f"confirmed={p['confirmed_status']} snr={p['snr']:.1f} t={p['start_time_seconds']:.3f} "
                          f"freq={p['frequency_hz']}")
            return ("tunnel", cmd)
        return None

    def pump(self, seconds: float, until=None):
        end = time.time() + seconds
        while time.time() < end:
            msg = self.m.recv_match(blocking=True, timeout=0.2)
            if msg is not None:
                r = self.handle(msg)
                if until is not None and until(r):
                    return r
        return None

    # --- the controller ----------------------------------------------------------------------

    def wait_for_controller(self, timeout_s: float = 60.0):
        r = self.pump(timeout_s, until=lambda r: r is not None and r[0] == "tunnel")
        if r is None:
            raise SystemExit("the controller sent no tunnel message: is it running, and is this the right PX4 port?")
        self.note("controller is talking")

    def send_tunnel(self, cmd: int, body: bytes, timeout_s: float = 15.0) -> int:
        self.request_id += 1
        rid = self.request_id
        payload = struct.pack("<II", cmd, rid) + body
        if len(payload) > 128:
            raise ValueError(f"tunnel payload {len(payload)} bytes > 128")
        r = None
        for _attempt in range(3):  # resend with the same request id, as TagTracker does
            self.m.mav.tunnel_send(1, tunnel.CONTROLLER_COMPONENT_ID, 0, len(payload), payload.ljust(128, b"\0"))
            r = self.pump(timeout_s / 3, until=lambda r: r is not None and r[0] == "ack" and r[1] == cmd and r[2] == rid)
            if r is not None:
                return r[3]
        raise SystemExit(f"no ACK for tunnel command {cmd}")

    def upload(self, tag: tunnel.UploadedTag):
        upload_id = self.request_id
        assert self.send_tunnel(tunnel.CMD_START_TAGS, tunnel.TAGS_BRACKET.pack(upload_id, 1)) == 1
        assert self.send_tunnel(tunnel.CMD_TAG, tunnel.encode_tag(upload_id, 0, tag)) == 1
        assert self.send_tunnel(tunnel.CMD_END_TAGS, tunnel.TAGS_BRACKET.pack(upload_id, 1)) == 1
        self.note(f"uploaded {tag}")

    def start_detection(self, radio_center_frequency_hz: int, mode: int):
        result = self.send_tunnel(tunnel.CMD_START_DETECTION, tunnel.encode_start_detection(radio_center_frequency_hz, mode))
        self.note(f"START_DETECTION radio_center_frequency_hz={radio_center_frequency_hz} result={result}")
        if result != 1:
            raise SystemExit("the controller refused START_DETECTION")

    def stop_detection(self):
        self.note(f"STOP_DETECTION result={self.send_tunnel(tunnel.CMD_STOP_DETECTION, b'')}")

    # --- flying ------------------------------------------------------------------------------

    def command_long(self, command: int, params, timeout_s: float = 5.0):
        p = list(params) + [0.0] * (7 - len(params))
        for _ in range(3):
            self.m.mav.command_long_send(1, 1, command, 0, *p)
            r = self.pump(timeout_s, until=lambda r: r is not None and r[0] == "command_ack" and r[1] == command)
            if r is not None:
                return r[2]
        return None

    def wait_ready(self, timeout_s: float = 120.0):
        mav = self.mavutil.mavlink
        self.m.mav.command_long_send(1, 1, mav.MAV_CMD_REQUEST_MESSAGE, 0, mav.MAVLINK_MSG_ID_HOME_POSITION, 0, 0, 0, 0, 0, 0)
        end = time.time() + timeout_s
        while time.time() < end and (self.home is None or self.position is None):
            self.pump(1.0)
        if self.home is None:
            raise SystemExit("PX4 reported no home position")
        self.note(f"home {self.home}")

    def takeoff(self, above_takeoff_m: float, timeout_s: float = 120.0):
        mav = self.mavutil.mavlink
        amsl = self.home[2] + above_takeoff_m
        end = time.time() + timeout_s
        while time.time() < end:
            r1 = self.command_long(mav.MAV_CMD_NAV_TAKEOFF, [-1, 0, 0, math.nan, math.nan, math.nan, amsl])
            r2 = self.command_long(mav.MAV_CMD_COMPONENT_ARM_DISARM, [1])
            self.note(f"takeoff to {amsl:.1f} m AMSL: takeoff ack {r1}, arm ack {r2}")
            if r2 == mav.MAV_RESULT_ACCEPTED:
                break
            self.pump(5)
        else:
            raise SystemExit("PX4 would not arm")
        while time.time() < end:
            self.pump(1.0)
            if self.position and self.position[3] > above_takeoff_m - 2:
                self.note(f"at {self.position[3]:.1f} m above take-off")
                return
        raise SystemExit("did not reach take-off altitude")

    def goto(self, lat: float, lon: float, amsl_m: float, speed_m_s: float, timeout_s: float = 900.0,
             arrive_m: float = 5.0):
        mav = self.mavutil.mavlink
        if speed_m_s > 0:
            self.command_long(mav.MAV_CMD_DO_CHANGE_SPEED, [1, speed_m_s, -1])
        self.m.mav.command_int_send(1, 1, mav.MAV_FRAME_GLOBAL, mav.MAV_CMD_DO_REPOSITION, 0, 0,
                                    -1, mav.MAV_DO_REPOSITION_FLAGS_CHANGE_MODE, 0, math.nan,
                                    int(round(lat * 1e7)), int(round(lon * 1e7)), amsl_m)
        self.note(f"goto {lat:.7f} {lon:.7f} {amsl_m:.1f} m AMSL at {speed_m_s} m/s")
        end = time.time() + timeout_s
        while time.time() < end:
            self.pump(1.0)
            if self.position:
                d = float(geometry.ground_distance_m(self.position[0], self.position[1], lat, lon))
                if d < arrive_m:
                    self.note(f"arrived within {d:.1f} m")
                    return
        raise SystemExit("did not arrive")

    def return_to_launch(self):
        self.note(f"RTL ack {self.command_long(self.mavutil.mavlink.MAV_CMD_NAV_RETURN_TO_LAUNCH, [])}")


def line_through_tag(home: tuple, tag: GeoPoint, before_m: float, after_m: float):
    """The ends of a straight line through the tag, along the bearing from home to the tag:
    before_m short of the tag and after_m past it."""
    az = float(geometry.azimuth_deg(home[0], home[1], tag.lat_deg, tag.lon_deg))
    origin = GeoPoint(tag.lat_deg, tag.lon_deg, 0.0)

    def at(dist_m):
        lat, lon, _ = geometry.enu_to_geodetic(dist_m * math.sin(math.radians(az)), dist_m * math.cos(math.radians(az)),
                                              0.0, origin)
        return float(lat), float(lon)

    return at(-before_m), at(after_m), az


def uploaded_tag_from_scenario(scenario: ScenarioSpec, upload_offset_hz: float, k: int,
                               uncertainty_s: float, false_alarm_probability: float) -> tunnel.UploadedTag:
    """What an operator who knows the tag would upload: its stamped frequency (plus a deliberate
    error), pulse width and stamped interval, and jitter covering the scenario's jitter."""
    tag = scenario.tags[0]
    f = int(round(tag.frequency_hz + upload_offset_hz))
    return tunnel.UploadedTag(
        id=2, frequency_hz=f, pulse_width_s=tag.pulse.width_s, interval1_s=tag.timing.interval_s, interval2_s=0.0,
        interval_uncertainty_s=uncertainty_s, interval_jitter_s=tag.timing.jitter_high_s, k=k,
        false_alarm_probability=false_alarm_probability, channel_number=1, channel_center_frequency_hz=f,
        name=tag.id[:15],
    )


def run(scenario: ScenarioSpec, url: str, out_dir: Path, upload_offset_hz: float = 0.0, k: int = 3,
        uncertainty_s: float = 0.06, false_alarm_probability: float = 0.01, mode: str = "python",
        fly: bool = True, above_takeoff_m: float = 60.0, before_m: float = 450.0, after_m: float = 900.0,
        speed_m_s: float = 8.0, listen_s: float = 60.0) -> dict:
    """Upload, (fly to the line's start,) start detection, (fly the line or) listen, stop."""
    g = Gcs(url, out_dir)
    try:
        g.wait_for_controller()
        tag = uploaded_tag_from_scenario(scenario, upload_offset_hz, k, uncertainty_s, false_alarm_probability)
        g.upload(tag)
        mode_id = tunnel.DETECTION_MODE_PYTHON if mode == "python" else tunnel.DETECTION_MODE_UAVRT
        if fly:
            g.wait_ready()
            truth_tag = scenario.tags[0].position
            (lat0, lon0), (lat1, lon1), az = line_through_tag(g.home, truth_tag, before_m, after_m)
            g.note(f"line on bearing {az:.1f} deg: start {lat0:.7f} {lon0:.7f}, end {lat1:.7f} {lon1:.7f}, "
                   f"{above_takeoff_m} m above take-off")
            g.takeoff(above_takeoff_m)
            amsl = g.home[2] + above_takeoff_m
            g.goto(lat0, lon0, amsl, speed_m_s)
            g.start_detection(tag.frequency_hz, mode_id)
            g.goto(lat1, lon1, amsl, speed_m_s)
            g.stop_detection()
            g.return_to_launch()
            g.pump(3)
        else:
            g.start_detection(tag.frequency_hz, mode_id)
            g.pump(listen_s)
            g.stop_detection()
            g.pump(3)
        summary = {"pulse_reports": g.pulse_count, "confirmed": g.confirmed}
        g.note(f"SUMMARY {summary}")
        return summary
    finally:
        g.close()
