"""TagTracker's tunnel protocol, the part the injector and the scripted ground station use.

TagTracker and MavlinkTagController2 exchange C structs inside MAVLink TUNNEL messages (payload
up to 128 bytes). The layouts are TunnelProtocol.h version 11, DonLakeFlyer/
TagTrackerTunnelProtocol at 66f6d24e, the commit both TagTracker and the controller pin (hub
CLAUDE.md, rule 5). Line numbers below are in that file. The structs are not packed, so a double
starts on a multiple of 8 bytes; the format strings below spell the padding out with "x".
"""

from __future__ import annotations

import math
import struct
from dataclasses import asdict, dataclass

# TunnelProtocol.h:20-44
CMD_ACK = 1
CMD_START_TAGS = 2
CMD_END_TAGS = 3
CMD_TAG = 4
CMD_START_DETECTION = 5
CMD_STOP_DETECTION = 6
CMD_HEARTBEAT = 9
CMD_START_COLLECTION = 15
CMD_FINISH_COLLECTION = 17
CMD_PYTHON_PULSE = 20
CMD_OPERATION_PROGRESS = 21
CMD_SET_LOG_LEVEL = 22
CMD_DETECTOR_HEARTBEAT = 23

DETECTION_MODE_UAVRT = 0  # TunnelProtocol.h:85-86
DETECTION_MODE_PYTHON = 1

# The controller's MAVLink component, MAV_COMP_ID_ONBOARD_COMPUTER. TagTracker addresses every
# tunnel command to (vehicle system id, this component).
CONTROLLER_COMPONENT_ID = 191

HEADER = struct.Struct("<II")  # HeaderInfo_t (:102-109): command, request_id
# TagInfo_t (:136-175) after the header: upload_id, tag_index, id, frequency_hz,
# pulse_width_msecs, intra_pulse1_msecs, intra_pulse2_msecs, intra_pulse_uncertainty_msecs,
# intra_pulse_jitter_msecs, k; false_alarm_probability; channelizer_channel_number,
# channelizer_channel_center_frequency_hz; ip1_mu, ip1_sigma, ip2_mu, ip2_sigma; name[16],
# rate1_name[8], rate2_name[8]. 120 bytes, 128 with the header.
TAG = struct.Struct("<10Id2I4d16s8s8s")
# StartDetectionInfo_t (:177-199): radio_center_frequency_hz, gain, detection_mode, (pad),
# detection_margin, confidence_ratio, debug_detector, dump_spectrogram.
START_DETECTION = struct.Struct("<III4xddII")
# StartTagsInfo_t and EndTagsInfo_t (:223-235): upload_id, tag_count.
TAGS_BRACKET = struct.Struct("<II")
# StartCollection_t (:288-299): collection_id, radio_center_frequency_hz, n_slices, (pad),
# detection_margin, confidence_ratio, debug_detector, dump_spectrogram, antenna_id.
START_COLLECTION = struct.Struct("<III4xddIII")
# AckInfo_t (:111-118): command, request_id, result, then a message.
ACK = struct.Struct("<III")
# PythonPulseInfo_t (:422-453): collection_id, slice_id, tag_id, frequency_hz, cycle_counter,
# (pad), start_time_seconds, predict_next_start_seconds, snr, score_ratio, signal_psd, noise_psd,
# detection_status, confirmed_status, rate_state, candidate_id, (pad), latitude, longitude,
# altitude_rel, roll_deg, pitch_deg, yaw_deg.
PYTHON_PULSE = struct.Struct("<5I4x6d4B4x3d3f")


@dataclass(frozen=True)
class UploadedTag:
    """One tag as the operator uploaded it (TagInfo_t), in this package's units.

    This is the operator's belief about the tag, logged in the detection events; it never makes
    the signal (DESIGN.md section 2, decision 5).
    """

    id: int
    frequency_hz: int
    pulse_width_s: float
    interval1_s: float
    interval2_s: float
    interval_uncertainty_s: float
    interval_jitter_s: float
    k: int
    false_alarm_probability: float
    channel_number: int
    channel_center_frequency_hz: int
    name: str

    def to_json(self) -> dict:
        return asdict(self)


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("utf-8", errors="replace")


def decode_tag(body: bytes) -> tuple[int, int, UploadedTag]:
    """A TAG command's body (after the header): (upload_id, tag_index, tag)."""
    v = TAG.unpack_from(body)
    (upload_id, tag_index, tag_id, freq, width_ms, ip1_ms, ip2_ms, unc_ms, jit_ms, k, pf,
     ch_num, ch_center, _m1, _s1, _m2, _s2, name, _r1, _r2) = v
    return upload_id, tag_index, UploadedTag(
        id=tag_id, frequency_hz=freq, pulse_width_s=width_ms / 1000.0, interval1_s=ip1_ms / 1000.0,
        interval2_s=ip2_ms / 1000.0, interval_uncertainty_s=unc_ms / 1000.0,
        interval_jitter_s=jit_ms / 1000.0, k=k, false_alarm_probability=pf, channel_number=ch_num,
        channel_center_frequency_hz=ch_center, name=_cstr(name),
    )


def encode_tag(upload_id: int, tag_index: int, tag: UploadedTag) -> bytes:
    """A TAG command's body, as TagTracker sends it (precomputed thresholds NaN: not available)."""
    nan = math.nan
    return TAG.pack(
        upload_id, tag_index, tag.id, tag.frequency_hz, round(tag.pulse_width_s * 1000),
        round(tag.interval1_s * 1000), round(tag.interval2_s * 1000),
        round(tag.interval_uncertainty_s * 1000), round(tag.interval_jitter_s * 1000), tag.k,
        tag.false_alarm_probability, tag.channel_number, tag.channel_center_frequency_hz,
        nan, nan, nan, nan, tag.name.encode()[:15], b"", b"",
    )


def encode_start_detection(radio_center_frequency_hz: int, detection_mode: int = DETECTION_MODE_PYTHON,
                           gain: int = 0, detection_margin: float = 0.0, confidence_ratio: float = 0.0) -> bytes:
    """A START_DETECTION body. 0 for the margin and ratio means the controller's defaults."""
    return START_DETECTION.pack(radio_center_frequency_hz, gain, detection_mode, detection_margin,
                                confidence_ratio, 0, 0)


def command(payload: bytes) -> tuple[int, int, bytes]:
    """Split a tunnel payload into (command, request_id, body)."""
    if len(payload) < HEADER.size:
        raise ValueError(f"tunnel payload of {len(payload)} bytes is shorter than its header")
    cmd, rid = HEADER.unpack_from(payload)
    return cmd, rid, payload[HEADER.size:]


def decode_python_pulse(body: bytes) -> dict:
    """A PYTHON_PULSE body as a dict with the struct's field names."""
    names = ("collection_id", "slice_id", "tag_id", "frequency_hz", "cycle_counter",
             "start_time_seconds", "predict_next_start_seconds", "snr", "score_ratio", "signal_psd",
             "noise_psd", "detection_status", "confirmed_status", "rate_state", "candidate_id",
             "latitude", "longitude", "altitude_rel", "roll_deg", "pitch_deg", "yaw_deg")
    return dict(zip(names, PYTHON_PULSE.unpack_from(body.ljust(PYTHON_PULSE.size, b"\0"))))


class DetectionWatcher:
    """Follows tag uploads and starts and stops of detection from the tunnel commands a ground
    station sends to the controller, as far as they are visible (see uavrt_sim/sitl/README.md).

    feed() takes each tunnel command (TUNNEL payload, addressed to the controller) and returns an
    event dict when it starts or stops detection, else None:
    {"event": "start", "tuned_frequency_hz": ..., "uploaded_tags": [...], "command": ...} or
    {"event": "stop", "command": ...}.

    Ground stations resend a command with the same request id until it is acknowledged, so a
    repeat of the last (command, request id) is ignored. The controller's acknowledgments are not
    visible here, so a start the controller refused (busy, two tags) still counts as a start.
    """

    def __init__(self):
        self.uploaded: list[UploadedTag] = []
        self._pending: dict[int, UploadedTag] = {}
        self._pending_upload: int | None = None
        self._seen: set[tuple[int, int]] = set()

    def feed(self, payload: bytes) -> dict | None:
        cmd, rid, body = command(payload)
        if (cmd, rid) in self._seen:
            return None
        self._seen.add((cmd, rid))
        if cmd == CMD_START_TAGS:
            self._pending_upload = TAGS_BRACKET.unpack_from(body)[0]
            self._pending = {}
        elif cmd == CMD_TAG:
            upload_id, index, tag = decode_tag(body)
            if upload_id == self._pending_upload:
                self._pending[index] = tag
        elif cmd == CMD_END_TAGS:
            upload_id = TAGS_BRACKET.unpack_from(body)[0]
            if upload_id == self._pending_upload:
                self.uploaded = [self._pending[i] for i in sorted(self._pending)]
                self._pending_upload = None
        elif cmd == CMD_START_DETECTION:
            center = START_DETECTION.unpack_from(body)[0]
            return {"event": "start", "tuned_frequency_hz": float(center),
                    "uploaded_tags": [t.to_json() for t in self.uploaded], "command": "START_DETECTION"}
        elif cmd == CMD_START_COLLECTION:
            center = START_COLLECTION.unpack_from(body)[1]
            return {"event": "start", "tuned_frequency_hz": float(center),
                    "uploaded_tags": [t.to_json() for t in self.uploaded], "command": "START_COLLECTION"}
        elif cmd in (CMD_STOP_DETECTION, CMD_FINISH_COLLECTION):
            return {"event": "stop", "command": "STOP_DETECTION" if cmd == CMD_STOP_DETECTION else "FINISH_COLLECTION"}
        return None
