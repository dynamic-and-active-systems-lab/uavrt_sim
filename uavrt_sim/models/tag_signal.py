"""A tag's pulses as receiver samples (IQ): pulse times, the pulse envelope, the tag's complex
baseband signal at a frequency offset, and receiver noise. Task w3-1.

Shared by the SITL injector (uavrt_sim/sitl/) and, later, the fast simulator, so it holds no
sockets, files or clocks: callers pass times, powers and random generators in.

Conventions (docs/INTERFACES.md):

- Times are seconds on the caller's own time axis (for the SITL injector, samples since the
  stream began divided by the sample rate).
- Complex baseband: a tone at +f hertz is exp(+j 2 pi f t). The tag sits at
  (true carrier - tuned frequency) hertz in the stream.
- Power in receiver units: the mean of |x|^2, written `_iq2` (IQ units squared); a noise density
  is `_iq2_per_hz`. The scale from dBm at the receiver input to these units belongs to the
  receiver (for the HF+, uavrt_sim/sitl/hfplus.py) and is passed in as `scale_db`, defined by
  power_iq2 = 10^((power_dbm + scale_db) / 10).
- Random draws come only from the generators passed in, which callers make with
  models/rng.stream: "tag_phase" for each tag's starting point, "tag_timing" for jitter,
  "carrier_phase" for each pulse's carrier phase, "noise" for receiver noise
  (docs/INTERFACES.md section 8).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .scenario import PulseSpec, TagSpec, TimingSpec


def true_interval_s(timing: TimingSpec) -> float:
    """The tag's real pulse interval, start to start: the stamped interval plus the fixed error.

    docs/INTERFACES.md section 7, "Pulses and timing" (interval_s, interval_error_s).
    """
    return timing.interval_s + timing.interval_error_s


def tag_phases_s(tags: Sequence[TagSpec], rng: np.random.Generator) -> np.ndarray:
    """Each tag's first pulse start, uniform in [0, true interval), one draw per tag in the
    scenario's order (pass rng.stream(seed, "tag_phase")).

    DESIGN.md section 10, timing layer 5 ("a random starting phase per tag, from the seed").
    A tag without timing gets NaN, and still takes its draw so later tags do not shift.
    """
    u = rng.random(len(tags))
    out = np.full(len(tags), np.nan)
    for i, tag in enumerate(tags):
        if tag.timing is not None:
            out[i] = u[i] * true_interval_s(tag.timing)
    return out


@dataclass(frozen=True)
class Pulse:
    """One pulse of one tag. index counts from 0 at the train's first pulse."""

    index: int
    start_s: float
    carrier_phase_rad: float


class PulseTrain:
    """One tag's pulses, in order, without end.

    Pulse k starts at phase_s + k * (interval_s + interval_error_s) + jitter_k, with jitter_k
    uniform in [jitter_low_s, jitter_high_s], drawn independently for each pulse in order from
    timing_rng (stream "tag_timing"); the jitter does not accumulate from pulse to pulse
    (docs/INTERFACES.md section 7, "Pulses and timing"; DESIGN.md section 10, timing layers 1
    and 3). Each pulse's carrier phase is uniform in [0, 2 pi), drawn in order from phase_rng
    (stream "carrier_phase").

    With jitter wider than the interval, pulses can come out of order; they are returned in
    index order regardless.
    """

    def __init__(self, timing: TimingSpec, phase_s: float, timing_rng: np.random.Generator,
                 phase_rng: np.random.Generator):
        if not math.isfinite(phase_s):
            raise ValueError("phase_s must be finite")
        self.timing = timing
        self.phase_s = float(phase_s)
        self.interval_s = true_interval_s(timing)
        self._timing_rng = timing_rng
        self._phase_rng = phase_rng
        self._next_index = 0
        self._peeked: Pulse | None = None

    def _draw(self) -> Pulse:
        k = self._next_index
        self._next_index += 1
        t = self.timing
        jitter_s = float(self._timing_rng.uniform(t.jitter_low_s, t.jitter_high_s)) if t.jitter_high_s > t.jitter_low_s else t.jitter_low_s
        phase = float(self._phase_rng.uniform(0.0, 2.0 * math.pi))
        return Pulse(k, self.phase_s + k * self.interval_s + jitter_s, phase)

    def peek(self) -> Pulse:
        """The next pulse, without taking it."""
        if self._peeked is None:
            self._peeked = self._draw()
        return self._peeked

    def next(self) -> Pulse:
        """Take the next pulse."""
        p = self.peek()
        self._peeked = None
        return p

    def until(self, end_s: float) -> list[Pulse]:
        """Take every remaining pulse that starts before end_s."""
        out = []
        while self.peek().start_s < end_s:
            out.append(self.next())
        return out


def pulse_envelope(t_s, width_s: float, rise_s: float = 0.0) -> np.ndarray:
    """Amplitude envelope of one pulse, 0 to 1, at times t_s measured from the pulse's start.

    A rectangle width_s long whose edges are raised-cosine ramps rise_s long, inside the width
    (docs/INTERFACES.md section 7): 0.5 (1 - cos(pi t / rise_s)) on the way up and the mirror
    image on the way down. This is the tapered-cosine (Tukey) window with taper fraction
    2 rise_s / width_s (F. J. Harris, "On the use of windows for harmonic analysis with the
    discrete Fourier transform", Proc. IEEE 66(1), 1978, the Tukey window), as
    scipy.signal.windows.tukey defines it; tests/test_tag_signal.py checks the two agree.
    Zero outside [0, width_s].
    """
    if width_s <= 0:
        raise ValueError("width_s must be > 0")
    if not (0 <= 2 * rise_s <= width_s):
        raise ValueError("rise_s must be >= 0 and at most half of width_s")
    t = np.asarray(t_s, dtype=float)
    env = np.where((t >= 0) & (t <= width_s), 1.0, 0.0)
    if rise_s > 0:
        up = (t >= 0) & (t < rise_s)
        down = (t > width_s - rise_s) & (t <= width_s)
        env = np.where(up, 0.5 * (1.0 - np.cos(np.pi * t / rise_s)), env)
        env = np.where(down, 0.5 * (1.0 - np.cos(np.pi * (width_s - t) / rise_s)), env)
    return env


def pulse_iq(t_s, pulse: PulseSpec, stream_offset_hz: float, power_iq2: float,
             carrier_phase_rad: float) -> np.ndarray:
    """The tag's complex baseband signal for one pulse, at times t_s from the pulse's start.

    s(t) = sqrt(power_iq2) e(t) exp(j (2 pi f t + phi)), with e the envelope (pulse_envelope),
    f the stream offset (true carrier - tuned frequency) and phi the pulse's carrier phase. A
    constant-envelope tone A exp(j w t) has mean power |A|^2, so power_iq2 is the received power
    during the pulse's flat top, in IQ units squared. A pulsed carrier with no modulation is how
    the tags transmit (DESIGN.md section 10, "Waveform").
    """
    if power_iq2 < 0 or not np.isfinite(power_iq2):
        raise ValueError("power_iq2 must be finite and >= 0")
    t = np.asarray(t_s, dtype=float)
    env = pulse_envelope(t, pulse.width_s, pulse.rise_s)
    return math.sqrt(power_iq2) * env * np.exp(1j * (2.0 * np.pi * stream_offset_hz * t + carrier_phase_rad))


def noise_iq(n_samples: int, noise_iq2_per_hz: float, sample_rate_hz: float,
             rng: np.random.Generator) -> np.ndarray:
    """Receiver noise: n_samples of circularly symmetric complex Gaussian noise (complex64).

    White over the sampled band, so its power is density x sample rate, split equally between
    I and Q: each is normal with variance noise_iq2_per_hz * sample_rate_hz / 2 (the standard
    complex baseband model of thermal noise, e.g. J. G. Proakis and M. Salehi, Digital
    Communications, 5th ed., 2008, section 2.9). Draws 2 n_samples values from rng (stream
    "noise"), I then Q, in float32 for speed.
    """
    if noise_iq2_per_hz < 0 or sample_rate_hz <= 0:
        raise ValueError("noise_iq2_per_hz must be >= 0 and sample_rate_hz > 0")
    sigma = np.float32(math.sqrt(noise_iq2_per_hz * sample_rate_hz / 2.0))
    iq = rng.standard_normal(2 * n_samples, dtype=np.float32)
    iq *= sigma
    return iq.view(np.complex64)


def dbm_to_iq2(power_dbm, scale_db: float) -> np.ndarray:
    """A power in dBm (or a density in dBm/Hz) to IQ units squared (per hertz).

    power_iq2 = 10^((power_dbm + scale_db) / 10); -inf dBm gives 0. scale_db is the receiver's
    calibration (IQ units squared, in dB, minus dBm).
    """
    p = np.asarray(power_dbm, dtype=float)
    with np.errstate(over="ignore"):
        return np.where(np.isneginf(p), 0.0, 10.0 ** ((p + scale_db) / 10.0))
