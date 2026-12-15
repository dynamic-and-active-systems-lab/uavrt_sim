"""Tests for models/tag_signal.py (task w3-1): pulse times, envelope, the tag's IQ, receiver noise.

Each test states its tolerance and why. scipy is a project dependency; its Tukey window and
Welch's method are the independent references here.
"""

import math

import numpy as np
import pytest
from scipy import signal

from rf_prop import rng
from uavrt_sim.models import tag_signal
from uavrt_sim.models.scenario import PulseSpec, TagSpec, TimingSpec
from rf_prop.types import GeoPoint

FS = 768_000


def tag(timing):
    return TagSpec(id="t", position=GeoPoint(0, 0), height_agl_m=0.1, frequency_hz=150e6, eirp_dbm=-20,
                   pulse=PulseSpec(0.02, 0.002, 0.0), timing=timing)


# --- envelope ----------------------------------------------------------------------------------

@pytest.mark.parametrize("width_s,rise_s", [(0.017, 0.001), (0.030, 0.002), (0.020, 0.010), (0.015, 0.0)])
def test_envelope_is_scipy_tukey(width_s, rise_s):
    # The envelope over [0, width] at N points must equal scipy's Tukey window with taper
    # 2 rise / width (Harris 1978), to rounding.
    n = 2001
    t = np.linspace(0.0, width_s, n)
    expect = signal.windows.tukey(n, alpha=2 * rise_s / width_s, sym=True) if rise_s > 0 else np.ones(n)
    got = tag_signal.pulse_envelope(t, width_s, rise_s)
    assert np.allclose(got, expect, atol=1e-12)


def test_envelope_zero_outside_and_flat_inside():
    t = np.array([-1e-6, 0.0, 0.005, 0.012, 0.017, 0.017 + 1e-6])
    e = tag_signal.pulse_envelope(t, 0.017, 0.001)
    assert e[0] == 0 and e[-1] == 0
    assert e[1] == 0.0 and e[4] == pytest.approx(0.0, abs=1e-12)  # raised cosine starts and ends at 0
    assert e[2] == 1.0 and e[3] == 1.0


def test_envelope_rejects_bad_rise():
    with pytest.raises(ValueError):
        tag_signal.pulse_envelope(0.0, 0.01, 0.006)
    with pytest.raises(ValueError):
        tag_signal.pulse_envelope(0.0, 0.0, 0.0)


# --- pulse times -------------------------------------------------------------------------------

def test_tag_phase_uniform_in_interval_one_draw_per_tag():
    tm = TimingSpec(2.0, 0.003)
    tags = [tag(tm), tag(None), tag(TimingSpec(1.0))]
    p = tag_signal.tag_phases_s(tags, rng.stream(5, "tag_phase"))
    assert 0 <= p[0] < 2.003 and math.isnan(p[1]) and 0 <= p[2] < 1.0
    # The second tag's missing timing does not shift the third tag's draw.
    u = rng.stream(5, "tag_phase").random(3)
    assert p[2] == pytest.approx(u[2] * 1.0)


def test_pulse_starts_follow_interval_error_and_jitter():
    tm = TimingSpec(interval_s=2.0, interval_error_s=0.003, jitter_low_s=0.0, jitter_high_s=0.12)
    phase = 0.7
    train = tag_signal.PulseTrain(tm, phase, rng.stream(1, "tag_timing"), rng.stream(1, "carrier_phase"))
    pulses = [train.next() for _ in range(2000)]
    k = np.array([p.index for p in pulses])
    start = np.array([p.start_s for p in pulses])
    assert np.array_equal(k, np.arange(2000))
    jitter = start - (phase + k * 2.003)
    # Every jitter inside [low, high]; with 2000 uniform draws the extremes come within 1% of the
    # bounds and the mean within 5 standard errors (0.12 / sqrt(12 * 2000) = 0.00078 s).
    assert jitter.min() >= 0.0 and jitter.max() <= 0.12
    assert jitter.min() < 0.0012 and jitter.max() > 0.1188
    assert abs(jitter.mean() - 0.06) < 5 * 0.12 / math.sqrt(12 * 2000)
    # Jitter does not accumulate: the mean interval is the true interval to within the jitter's
    # spread divided by the span.
    assert np.mean(np.diff(start)) == pytest.approx(2.003, abs=0.12 / 1999)
    phases = np.array([p.carrier_phase_rad for p in pulses])
    assert phases.min() >= 0 and phases.max() < 2 * math.pi and len(set(phases)) == 2000


def test_pulse_train_without_jitter_is_exact_and_until_stops_before_end():
    tm = TimingSpec(1.505, -0.0002)
    train = tag_signal.PulseTrain(tm, 0.25, rng.stream(1, "tag_timing"), rng.stream(1, "carrier_phase"))
    got = train.until(10.0)
    assert [p.index for p in got] == list(range(len(got)))
    assert np.allclose([p.start_s for p in got], 0.25 + np.arange(len(got)) * 1.5048, atol=1e-12)
    assert got[-1].start_s < 10.0 <= train.peek().start_s


def test_pulse_train_same_streams_same_pulses():
    tm = TimingSpec(2.0, 0.0, 0.0, 0.1)
    a = tag_signal.PulseTrain(tm, 0.1, rng.stream(9, "tag_timing"), rng.stream(9, "carrier_phase")).until(50)
    b = tag_signal.PulseTrain(tm, 0.1, rng.stream(9, "tag_timing"), rng.stream(9, "carrier_phase")).until(50)
    c = tag_signal.PulseTrain(tm, 0.1, rng.stream(10, "tag_timing"), rng.stream(10, "carrier_phase")).until(50)
    assert a == b and a != c


# --- the tag's IQ --------------------------------------------------------------------------------

def test_pulse_iq_power_and_offset():
    pulse = PulseSpec(width_s=0.030, rise_s=0.002)
    t = np.arange(int(0.030 * FS)) / FS
    x = tag_signal.pulse_iq(t, pulse, -648.0, 2.5e-7, 1.0)
    flat = x[int(0.003 * FS):int(0.027 * FS)]
    # Flat-top power equals power_iq2 to rounding.
    assert np.mean(np.abs(flat) ** 2) == pytest.approx(2.5e-7, rel=1e-9)
    # The tone's frequency: peak of a zero-padded FFT, within half a bin (768000 / 2^22 = 0.18 Hz).
    nfft = 1 << 22
    f = np.fft.fftfreq(nfft, 1 / FS)
    peak = f[np.argmax(np.abs(np.fft.fft(flat, nfft)))]
    assert peak == pytest.approx(-648.0, abs=FS / nfft)
    # Carrier phase at the pulse start (envelope 0 there, so look where it is flat).
    i = int(0.005 * FS)
    assert np.angle(x[i] * np.exp(-1j * 2 * np.pi * -648.0 * t[i])) == pytest.approx(1.0, abs=1e-9)


def test_pulse_iq_zero_power_is_silent_and_negative_is_refused():
    pulse = PulseSpec(0.02)
    assert not np.any(tag_signal.pulse_iq(np.arange(100) / FS, pulse, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError):
        tag_signal.pulse_iq(0.0, pulse, 0.0, -1.0, 0.0)


# --- noise -----------------------------------------------------------------------------------

def test_noise_density_by_welch():
    density = tag_signal.dbm_to_iq2(-163.5, 24.1)  # the SITL scenario's floor on the HF+ scale
    x = tag_signal.noise_iq(FS * 4, float(density), FS, rng.stream(3, "noise"))
    assert x.dtype == np.complex64
    f, pxx = signal.welch(x.astype(np.complex128), fs=FS, nperseg=4096, return_onesided=False)
    # Two-sided PSD of complex noise; 4 s of samples in 1500 segments of 4096 give each bin an
    # estimate good to about 1/sqrt(1500 x 0.95), and averaging 4096 bins makes the mean tight:
    # 0.05 dB is many standard errors.
    assert 10 * np.log10(np.mean(pxx)) == pytest.approx(10 * np.log10(density), abs=0.05)
    # White: the outer and inner halves of the band agree to 0.1 dB.
    inner = np.abs(f) < FS / 4
    assert 10 * np.log10(np.mean(pxx[inner]) / np.mean(pxx[~inner])) == pytest.approx(0.0, abs=0.1)
    # I and Q independent with equal power (circular): correlation and power ratio near 0 and 1.
    assert abs(np.corrcoef(x.real, x.imag)[0, 1]) < 0.01
    assert np.var(x.real) / np.var(x.imag) == pytest.approx(1.0, abs=0.01)


def test_noise_same_stream_same_samples():
    a = tag_signal.noise_iq(1000, 1e-12, FS, rng.stream(1, "noise"))
    b = tag_signal.noise_iq(1000, 1e-12, FS, rng.stream(1, "noise"))
    c = tag_signal.noise_iq(1000, 1e-12, FS, rng.stream(2, "noise"))
    assert np.array_equal(a, b) and not np.array_equal(a, c)


def test_dbm_to_iq2():
    assert tag_signal.dbm_to_iq2(-24.1, 24.1) == pytest.approx(1.0)
    assert tag_signal.dbm_to_iq2(-100.0, 24.1) == pytest.approx(10 ** (-7.59))
    assert tag_signal.dbm_to_iq2(-math.inf, 24.1) == 0.0
