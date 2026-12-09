"""The injector's packets against packets recorded from Don's iq_simulator.py (task w3-1).

tests/data/sitl/SOURCE.md says how the packets were recorded.
"""

import struct
from pathlib import Path

import numpy as np
import pytest

from uavrt_sim.sitl import hfplus

DATA = Path(__file__).parent / "data" / "sitl" / "iq_simulator_2packets.bin"


def recorded():
    return hfplus.read_packets(DATA)


def test_recorded_packets_split_and_decode():
    pk = recorded()
    assert [len(p) for p in pk] == [32808, 32808]
    h = [hfplus.decode_header(p) for p in pk]
    assert [x["sequence"] for x in h] == [0, 1]
    for x in h:
        assert (x["magic"], x["version"], x["header_size"]) == (0x5A514941, 1, 40)
        assert (x["sample_rate"], x["sample_count"], x["payload_bytes"], x["flags"]) == (768000, 4096, 32768, 0)


def test_header_bytes_match_dons_simulator():
    # Given the recorded packet's sequence, timestamp and sample count, our encoder must produce
    # its 40 header bytes exactly.
    for p in recorded():
        h = hfplus.decode_header(p)
        ours = hfplus.encode_header(h["sequence"], h["timestamp_us"], h["sample_count"], h["flags"])
        assert ours == p[:40]


def test_packet_payload_round_trip_matches_dons_layout():
    # Re-encoding the recorded samples with the recorded header fields gives the recorded bytes:
    # interleaved little-endian float32 I then Q.
    for p in recorded():
        h = hfplus.decode_header(p)
        x = hfplus.decode_samples(p)
        assert x.dtype == np.complex64 and len(x) == 4096
        assert hfplus.encode_packet(h["sequence"], h["timestamp_us"], x) == p
        i0, q0 = struct.unpack_from("<ff", p, 40)
        assert (i0, q0) == (x[0].real, x[0].imag)


def test_decoder_refuses_what_the_controller_refuses():
    good = hfplus.encode_packet(3, 10, np.zeros(16, np.complex64))
    with pytest.raises(ValueError, match="magic"):
        hfplus.decode_header(b"\0" * 4 + good[4:])
    with pytest.raises(ValueError, match="version"):
        hfplus.decode_header(good[:4] + struct.pack("<H", 2) + good[6:])
    with pytest.raises(ValueError, match="payload_bytes"):
        hfplus.decode_header(good[:-8])
    with pytest.raises(ValueError, match="shorter"):
        hfplus.decode_header(good[:20])
