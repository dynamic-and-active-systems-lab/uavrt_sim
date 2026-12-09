"""The Airspy HF+ stream as MavlinkTagController2 reads it: packet format, rate and scale.

Every rule here comes from Don Gagne's MavlinkTagController2 (read at commit 808e270 on branch
external-iq-source, which is Don's main 37082ff plus the --simulator external change) or from the
hub's bench calibration. docs/INTERFACES.md section 7, "HF+ IQ stream", is the contract.
"""

from __future__ import annotations

import struct

import numpy as np

# shared/tagtracker_wireformat/zmq_iq_packet.h:11-15 and :34-44: a packed little-endian header of
# magic (uint32), version (uint16), header_size (uint16), sequence (uint64), timestamp_us
# (uint64), sample_rate, sample_count, payload_bytes, flags (uint32 each), 40 bytes, then
# interleaved float32 I and Q. One ZeroMQ message holds header and payload
# (simulator/iq_simulator.py:690-691; ttwf_validate_zmq_iq_frame, zmq_iq_packet.h:156-197, checks
# payload_bytes == message size - header_size == sample_count * 8).
HEADER_FORMAT = "<IHHQQIIII"
MAGIC = 0x5A514941
VERSION = 1
HEADER_SIZE = 40
BYTES_PER_SAMPLE = 8
FLAG_FINAL_CHUNK = 0x1
assert struct.calcsize(HEADER_FORMAT) == HEADER_SIZE

# The decimator subscribes to this endpoint (decimator/src/main.cpp:63) and Don's simulator binds
# it (simulator/iq_simulator.py:605-610), so the injector binds it too.
ENDPOINT = "tcp://127.0.0.1:5555"
# controller/CommandHandler.cpp:386 on 808e270 (:376 on Don's main): airspyhf_decimator --input-rate 768000.
SAMPLE_RATE_HZ = 768_000
# Don's simulator's packet size (simulator/iq_simulator.py:146); nothing requires it.
SAMPLES_PER_PACKET = 4096
# The decimator's last stage cuts off at 0.45/5 of its 19,200 samples/s input, about 1,730 Hz
# (decimator/src/main.cpp:864). A tag further than this from the tuned frequency is not heard
# (docs/reports/w1-6-external-source-pr.md, answer 2).
MAX_STREAM_OFFSET_HZ = 1700.0
# The detector reads 3,840 samples/s (8 x 5 x 5 = 200 times fewer, decimator/src/main.cpp:862-864).
DECIMATED_RATE_HZ = SAMPLE_RATE_HZ / 200

# HF+ calibration, hub testing/2026-11-18-bench-mini-vs-hf/README.md, "Results": "dBm at input =
# reading in dB - 24.1 dB" for the HF+, where the reading is a tone's power in the receiver's IQ
# units squared, measured on the decimated stream the detector records
# (tools/analysis/bench_calibration.py). The decimator's filters have unity gain at zero
# frequency (taps normalized to sum to 1, decimator/src/main.cpp:203-209) and it runs with no
# shift in simulator mode, so the same scale holds on the 768,000 samples/s stream:
# power_iq2 = 10^((power_dbm + IQ2_DB_ABOVE_DBM) / 10).
IQ2_DB_ABOVE_DBM = 24.1


def encode_header(sequence: int, timestamp_us: int, sample_count: int, flags: int = 0,
                  sample_rate_hz: int = SAMPLE_RATE_HZ) -> bytes:
    """The 40-byte packet header (zmq_iq_packet.h, ttwf_encode_zmq_iq_header)."""
    return struct.pack(
        HEADER_FORMAT, MAGIC, VERSION, HEADER_SIZE, sequence, timestamp_us, sample_rate_hz,
        sample_count, sample_count * BYTES_PER_SAMPLE, flags,
    )


def encode_packet(sequence: int, timestamp_us: int, samples: np.ndarray, flags: int = 0) -> bytes:
    """Header plus interleaved little-endian float32 I and Q."""
    payload = np.ascontiguousarray(samples, dtype=np.complex64).astype("<c8", copy=False).tobytes()
    return encode_header(sequence, timestamp_us, len(samples), flags) + payload


def decode_header(message: bytes) -> dict:
    """The header's fields, checked as ttwf_validate_zmq_iq_frame checks them."""
    if len(message) < HEADER_SIZE:
        raise ValueError(f"message is {len(message)} bytes, shorter than the {HEADER_SIZE}-byte header")
    names = ("magic", "version", "header_size", "sequence", "timestamp_us", "sample_rate",
             "sample_count", "payload_bytes", "flags")
    h = dict(zip(names, struct.unpack_from(HEADER_FORMAT, message)))
    if h["magic"] != MAGIC:
        raise ValueError(f"bad magic 0x{h['magic']:08x}")
    if h["version"] != VERSION:
        raise ValueError(f"bad version {h['version']}")
    if h["header_size"] < HEADER_SIZE or h["header_size"] > len(message):
        raise ValueError(f"bad header_size {h['header_size']}")
    if h["payload_bytes"] != len(message) - h["header_size"] or h["payload_bytes"] != h["sample_count"] * BYTES_PER_SAMPLE:
        raise ValueError("payload_bytes does not match the message size and sample_count")
    return h


def decode_samples(message: bytes) -> np.ndarray:
    """The IQ samples of one packet, complex64."""
    h = decode_header(message)
    return np.frombuffer(message, dtype="<c8", offset=h["header_size"]).astype(np.complex64)


def read_packets(path) -> list[bytes]:
    """Split a file of packets written back to back (the injector's offline output) into packets."""
    data = open(path, "rb").read()
    out, pos = [], 0
    while pos < len(data):
        h = decode_header(data[pos:pos + HEADER_SIZE + struct.unpack_from("<I", data, pos + 32)[0]])
        n = h["header_size"] + h["payload_bytes"]
        out.append(data[pos:pos + n])
        pos += n
    return out
