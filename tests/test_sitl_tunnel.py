"""The tunnel-protocol layouts and the detection watcher (task w3-1).

The struct sizes are TunnelProtocol.h version 11's (66f6d24e): every payload fits the 128-byte
MAVLink TUNNEL payload, and TagInfo_t fills it exactly, as task w1-6's mini_gcs.py asserted when
it uploaded a tag the controller accepted.
"""

import math
import struct

from uavrt_sim.sitl import tunnel


def tag(freq=173_874_000):
    return tunnel.UploadedTag(id=2, frequency_hz=freq, pulse_width_s=0.03, interval1_s=1.505, interval2_s=0.0,
                              interval_uncertainty_s=0.06, interval_jitter_s=0.0, k=3,
                              false_alarm_probability=0.01, channel_number=1,
                              channel_center_frequency_hz=freq, name="tag-b")


def payload(cmd, rid, body=b""):
    return struct.pack("<II", cmd, rid) + body


def test_struct_sizes():
    assert tunnel.HEADER.size + tunnel.TAG.size == 128           # TagInfo_t
    assert tunnel.HEADER.size + tunnel.START_DETECTION.size == 48  # StartDetectionInfo_t
    assert tunnel.HEADER.size + tunnel.START_COLLECTION.size == 52  # StartCollection_t (sizeof 56: tail padding)
    assert tunnel.HEADER.size + tunnel.PYTHON_PULSE.size == 124    # PythonPulseInfo_t (sizeof 128: tail padding)


def test_tag_round_trip():
    up, idx, t = tunnel.decode_tag(tunnel.encode_tag(7, 0, tag()))
    assert (up, idx) == (7, 0) and t == tag()


def test_watcher_upload_start_stop_and_resends():
    w = tunnel.DetectionWatcher()
    assert w.feed(payload(tunnel.CMD_START_TAGS, 1, tunnel.TAGS_BRACKET.pack(1, 1))) is None
    assert w.feed(payload(tunnel.CMD_TAG, 2, tunnel.encode_tag(1, 0, tag(173_875_000)))) is None
    assert w.feed(payload(tunnel.CMD_END_TAGS, 3, tunnel.TAGS_BRACKET.pack(1, 1))) is None
    ev = w.feed(payload(tunnel.CMD_START_DETECTION, 4, tunnel.encode_start_detection(173_875_000)))
    assert ev["event"] == "start" and ev["tuned_frequency_hz"] == 173_875_000.0
    assert ev["uploaded_tags"] == [tag(173_875_000).to_json()]
    # A ground station resends with the same request id until acknowledged: not a second start.
    assert w.feed(payload(tunnel.CMD_START_DETECTION, 4, tunnel.encode_start_detection(173_875_000))) is None
    assert w.feed(payload(tunnel.CMD_STOP_DETECTION, 5))["event"] == "stop"
    # Something the watcher does not follow.
    assert w.feed(payload(tunnel.CMD_SET_LOG_LEVEL, 6, struct.pack("<I", 0))) is None


def test_watcher_ignores_a_tag_outside_its_upload_and_reads_collections():
    w = tunnel.DetectionWatcher()
    w.feed(payload(tunnel.CMD_START_TAGS, 1, tunnel.TAGS_BRACKET.pack(5, 1)))
    w.feed(payload(tunnel.CMD_TAG, 2, tunnel.encode_tag(4, 0, tag())))  # wrong upload id
    w.feed(payload(tunnel.CMD_END_TAGS, 3, tunnel.TAGS_BRACKET.pack(5, 1)))
    assert w.uploaded == []
    body = tunnel.START_COLLECTION.pack(9, 150_123_000, 8, 0.0, 0.0, 0, 0, 0)
    ev = w.feed(payload(tunnel.CMD_START_COLLECTION, 4, body))
    assert ev["event"] == "start" and ev["tuned_frequency_hz"] == 150_123_000.0 and ev["command"] == "START_COLLECTION"
    assert w.feed(payload(tunnel.CMD_FINISH_COLLECTION, 5, struct.pack("<II", 9, 0)))["event"] == "stop"


def test_python_pulse_decode():
    body = tunnel.PYTHON_PULSE.pack(0, 0, 2, 173873354, 12, 1.5e9, 1.5e9 + 1.505, 54.7, 60.0, 1e-9, 1e-14,
                                    1, 1, 0, 0, 54.3, -2.97, 60.0, 1.0, -2.0, 108.0)
    p = tunnel.decode_python_pulse(body)
    assert p["cycle_counter"] == 12 and p["snr"] == 54.7 and p["confirmed_status"] == 1
    assert math.isclose(p["yaw_deg"], 108.0) and p["altitude_rel"] == 60.0
