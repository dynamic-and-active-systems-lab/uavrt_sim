"""The SITL injector's core: from a scenario and the drone's pose, the receiver's samples and the
truth log. No sockets here; live.py publishes the packets, offline mode writes them to a file.

Each pulse's power comes from Link.received_power with the latest pose received and the
antenna's mount (docs/INTERFACES.md sections 2 and 6), with no shadowing or fading yet. Pulse
times, the pulse's waveform and the noise come from models/tag_signal.py, and the scale from dBm
to IQ units from hfplus.py. The truth log and detection events follow docs/INTERFACES.md
section 7 exactly.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import logging
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

from rf_prop import rng
from ..models import tag_signal
from rf_prop.link import Link, LinkResult
from ..models.scenario import ScenarioSpec, TagSpec, data_dir
from rf_prop.types import Attitude, GeoPoint
from . import hfplus

logger = logging.getLogger(__name__)

TRUTH_COLUMNS = (
    "tag_id", "pulse_index", "emit_wall_unix_s", "emit_px4_boot_s", "emit_stream_s",
    "drone_lat_deg", "drone_lon_deg", "drone_amsl_m", "roll_deg", "pitch_deg", "yaw_deg",
    "pose_age_s", "tag_carrier_hz", "tuned_frequency_hz", "stream_offset_hz", "slant_range_m",
    "elevation_at_drone_deg", "near_loss_db", "far_loss_db", "blend_weight", "rx_gain_direct_dbi",
    "polarization_loss_db", "tag_cover_loss_db", "cable_loss_db", "shadowing_db", "fading_db",
    "received_power_dbm", "noise_dbm_per_hz",
)
EVENT_KEYS = ("wall_unix_s", "event", "source", "tuned_frequency_hz", "uploaded_tags")
# A tone further from zero than this is outside the sampled band (the band edge is +-384 kHz);
# such a pulse is logged but adds nothing to the samples.
IN_BAND_FRACTION = 0.45


class InjectorError(ValueError):
    """A scenario the injector cannot run. The message says why and what to change."""


def check_scenario(scenario: ScenarioSpec) -> TagSpec:
    """The scenario's one tag, or InjectorError: more than one tag, no pulse or timing, or the
    tag outside the decimator's passband at the scenario's tuning (docs/INTERFACES.md section 7)."""
    if len(scenario.tags) != 1:
        raise InjectorError(
            f"{scenario.path}: the SITL injector takes exactly one tag, this scenario has "
            f"{len(scenario.tags)} ({', '.join(t.id for t in scenario.tags)}). The controller serves one tag on "
            "the HF+ and simulator path (UDP ports 10000 and 10001); run several tags in the fast simulator."
        )
    tag = scenario.tags[0]
    missing = [k for k in ("pulse", "timing") if getattr(tag, k) is None]
    if missing:
        raise InjectorError(
            f"{scenario.path}: tag {tag.id!r} has no {' or '.join(missing)}; the injector needs both to make "
            "pulses (docs/INTERFACES.md section 7, 'Pulses and timing')."
        )
    offset = tag_carrier_hz(tag) - default_tuned_frequency_hz(scenario)
    if abs(offset) > hfplus.MAX_STREAM_OFFSET_HZ:
        raise InjectorError(
            f"{scenario.path}: tag {tag.id!r}'s true carrier is {offset:+.0f} Hz from the scenario's tuned "
            f"frequency {default_tuned_frequency_hz(scenario):.0f} Hz, beyond the decimator's "
            f"+-{hfplus.MAX_STREAM_OFFSET_HZ:.0f} Hz passband, so it would never be heard. Set "
            "receiver.tuned_frequency_hz (or the tag's frequency_hz and pulse.frequency_offset_hz) to put it closer."
        )
    return tag


def tag_carrier_hz(tag: TagSpec) -> float:
    """The true carrier: the stamped frequency plus the pulse's frequency offset."""
    return tag.frequency_hz + (tag.pulse.frequency_offset_hz if tag.pulse else 0.0)


def default_tuned_frequency_hz(scenario: ScenarioSpec) -> float:
    """receiver.tuned_frequency_hz, else the first tag's stamped frequency (INTERFACES section 7)."""
    t = scenario.receiver.tuned_frequency_hz
    return float(t) if t is not None else float(scenario.tags[0].frequency_hz)


@dataclass(frozen=True)
class Pose:
    """The drone's pose as PX4 reports it. received_wall_s is when the injector received it, on
    the same clock as the pulses' emit_wall_unix_s; px4_boot_s is PX4's time since boot then."""

    lat_deg: float
    lon_deg: float
    amsl_m: float
    roll_deg: float
    pitch_deg: float
    yaw_deg: float
    received_wall_s: float
    px4_boot_s: float | None = None


class TrackPoses:
    """Poses from a file, for offline runs: CSV with columns stream_s, lat_deg, lon_deg, amsl_m,
    roll_deg, pitch_deg, yaw_deg and optionally px4_boot_s; rows in order of stream_s. The pose in
    effect at a time is the last row at or before it (as "the latest pose received" live)."""

    def __init__(self, path: Path, start_wall_s: float = 0.0):
        with open(path, newline="") as f:
            rows = list(csv.DictReader(r for r in f if not r.startswith("#")))
        if not rows:
            raise InjectorError(f"{path}: no poses")
        need = ("stream_s", "lat_deg", "lon_deg", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg")
        missing = [c for c in need if c not in rows[0]]
        if missing:
            raise InjectorError(f"{path}: missing column(s) {missing}; need {list(need)} and optionally px4_boot_s")
        self.t_s = np.array([float(r["stream_s"]) for r in rows])
        if np.any(np.diff(self.t_s) < 0):
            raise InjectorError(f"{path}: stream_s must not decrease")
        self.start_wall_s = start_wall_s
        self._poses = [
            Pose(float(r["lat_deg"]), float(r["lon_deg"]), float(r["amsl_m"]), float(r["roll_deg"]),
                 float(r["pitch_deg"]), float(r["yaw_deg"]), start_wall_s + float(r["stream_s"]),
                 float(r["px4_boot_s"]) if r.get("px4_boot_s") not in (None, "") else None)
            for r in rows
        ]

    @property
    def end_stream_s(self) -> float:
        return float(self.t_s[-1])

    def latest(self, now_wall_s: float) -> Pose | None:
        i = int(np.searchsorted(self.t_s, now_wall_s - self.start_wall_s, side="right")) - 1
        return self._poses[i] if i >= 0 else None


def code_version() -> str:
    """The git commit of this checkout, with "-dirty" if it has uncommitted changes; "unknown"
    outside a git checkout."""
    here = Path(__file__).resolve().parent
    try:
        commit = subprocess.run(["git", "-C", str(here), "rev-parse", "HEAD"], capture_output=True,
                                text=True, check=True, timeout=5).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(here), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=5).stdout.strip()
        return commit + ("-dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def default_out_dir(scenario: ScenarioSpec) -> Path:
    """data_dir()/runs/<scenario name>/<UTC time>-sitl, as other runs are filed (INTERFACES section 7)."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H-%M-%SZ")
    return data_dir() / "runs" / scenario.name / f"{stamp}-sitl"


class RunFiles:
    """The truth log, the detection events and the copies of the scenario and site files."""

    def __init__(self, out_dir: Path, scenario: ScenarioSpec, tool: str, extra_comments: dict):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._copy_inputs(scenario)
        self._truth = open(self.out_dir / "truth.csv", "w", newline="")
        comments = {
            "tool": tool, "scenario": scenario.name, "seed": scenario.seed, "code_version": code_version(),
            "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        }
        comments.update(extra_comments)
        for k, v in comments.items():
            self._truth.write(f"# {k}: {v}\n")
        self._writer = csv.writer(self._truth)
        self._writer.writerow(TRUTH_COLUMNS)
        self._truth.flush()
        self._events = open(self.out_dir / "detection_events.jsonl", "w")

    def _copy_inputs(self, scenario: ScenarioSpec) -> None:
        if not scenario.path.is_file():
            return  # a scenario built in code (tests) has no file to copy
        shutil.copy2(scenario.path, self.out_dir / scenario.path.name)
        try:
            site_rel = yaml.safe_load(scenario.path.read_text())["site"]
            site_path = (scenario.path.parent / site_rel).resolve()
            shutil.copy2(site_path, self.out_dir / f"site-{site_path.parent.name}-{site_path.name}")
        except (OSError, KeyError, TypeError) as e:
            logger.warning("could not copy the site file beside the truth log: %s", e)

    def truth_row(self, row: dict) -> None:
        self._writer.writerow([_fmt(row[c]) for c in TRUTH_COLUMNS])
        self._truth.flush()

    def event(self, ev: dict) -> None:
        self._events.write(json.dumps({k: ev[k] for k in EVENT_KEYS}) + "\n")
        self._events.flush()

    def close(self) -> None:
        self._truth.close()
        self._events.close()


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (np.floating, np.ndarray)):
        v = float(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return repr(round(v, 9)) if abs(v) < 1e6 else f"{v:.6f}"
    return str(v)


@dataclass
class _ActivePulse:
    start_sample: float  # pulse start, in samples since the stream began (fractional)
    end_sample: float
    stream_offset_hz: float
    power_iq2: float
    carrier_phase_rad: float


class Injector:
    """Makes the stream packet by packet. Not thread-safe: one loop calls make_packet and
    apply_event.

    stream_start_wall_s is the wall-clock time of the stream's first sample; a sample's wall time
    is that plus its index over the sample rate (the stream is paced by the wall clock).
    """

    def __init__(self, scenario: ScenarioSpec, link: Link, files: RunFiles, poses, stream_start_wall_s: float,
                 sample_rate_hz: int = hfplus.SAMPLE_RATE_HZ, samples_per_packet: int = hfplus.SAMPLES_PER_PACKET,
                 scale_db: float = hfplus.IQ2_DB_ABOVE_DBM):
        self.tag = check_scenario(scenario)
        self.scenario = scenario
        self.link = link
        self.files = files
        self.poses = poses
        self.start_wall_s = stream_start_wall_s
        self.fs = sample_rate_hz
        self.n = samples_per_packet
        self.scale_db = scale_db
        seed = scenario.seed
        phase_s = tag_signal.tag_phases_s(scenario.tags, rng.stream(seed, "tag_phase"))[0]
        self.train = tag_signal.PulseTrain(self.tag.timing, phase_s, rng.stream(seed, "tag_timing"),
                                           rng.stream(seed, "carrier_phase"))
        self.noise_rng = rng.stream(seed, "noise")
        self.noise_dbm_per_hz = scenario.receiver.noise_floor_dbm_per_hz
        self.noise_iq2_per_hz = float(tag_signal.dbm_to_iq2(self.noise_dbm_per_hz, scale_db))
        self.carrier_hz = tag_carrier_hz(self.tag)
        self.sample_offset = 0
        self.sequence = 0
        self.active: list[_ActivePulse] = []
        self.pulse_index = 0
        self.pulses_logged = 0
        self.pulses_without_pose = 0
        self.tuned_frequency_hz = default_tuned_frequency_hz(scenario)
        self.uploaded_tags: list = []
        self._warned_out_of_band = False
        self.apply_event({"event": "start", "tuned_frequency_hz": self.tuned_frequency_hz, "uploaded_tags": []},
                         source="scenario", wall_s=stream_start_wall_s)

    # --- detection events ------------------------------------------------------------------

    def apply_event(self, ev: dict, source: str, wall_s: float) -> None:
        """A start or stop of detection: log it; a start sets the tuning and restarts pulse_index."""
        if ev["event"] == "start":
            self.tuned_frequency_hz = float(ev["tuned_frequency_hz"])
            self.uploaded_tags = ev.get("uploaded_tags", [])
            self.pulse_index = 0
            self._warned_out_of_band = False
            offset = self.carrier_hz - self.tuned_frequency_hz
            if abs(offset) > hfplus.MAX_STREAM_OFFSET_HZ:
                logger.warning(
                    "start of detection (%s) tunes to %.0f Hz: tag %s's true carrier %.0f Hz is %+.0f Hz away, "
                    "outside the decimator's +-%.0f Hz passband, so the detector will not hear it",
                    source, self.tuned_frequency_hz, self.tag.id, self.carrier_hz, offset, hfplus.MAX_STREAM_OFFSET_HZ)
            else:
                logger.info("start of detection (%s): tuned to %.0f Hz; tag %s sits at %+.0f Hz in the stream",
                            source, self.tuned_frequency_hz, self.tag.id, offset)
            for t in self.uploaded_tags:
                logger.info("operator's uploaded tag (belief, not used for the signal): %s", t)
        else:
            logger.info("stop of detection (%s)", source)
        self.files.event({"wall_unix_s": wall_s, "event": ev["event"], "source": source,
                          "tuned_frequency_hz": self.tuned_frequency_hz, "uploaded_tags": self.uploaded_tags})

    # --- samples ------------------------------------------------------------------------------

    def make_packet(self) -> tuple[int, int, np.ndarray]:
        """The next packet: (sequence, first sample index, complex64 samples)."""
        n0, n1 = self.sample_offset, self.sample_offset + self.n
        for pulse in self.train.until(n1 / self.fs):
            self._start_pulse(pulse)
        x = tag_signal.noise_iq(self.n, self.noise_iq2_per_hz, self.fs, self.noise_rng)
        keep = []
        for p in self.active:
            a = max(n0, math.ceil(p.start_sample))
            b = min(n1, math.floor(p.end_sample) + 1)
            if a < b and p.power_iq2 > 0:
                t = (np.arange(a, b) - p.start_sample) / self.fs
                x[a - n0:b - n0] += tag_signal.pulse_iq(t, self.tag.pulse, p.stream_offset_hz, p.power_iq2,
                                                         p.carrier_phase_rad).astype(np.complex64)
            if p.end_sample >= n1:
                keep.append(p)
        self.active = keep
        seq = self.sequence
        self.sequence += 1
        self.sample_offset = n1
        return seq, n0, x

    def _start_pulse(self, pulse: tag_signal.Pulse) -> None:
        emit_stream_s = pulse.start_s
        emit_wall_s = self.start_wall_s + emit_stream_s
        pose = self.poses.latest(emit_wall_s)
        if pose is None:
            self.pulses_without_pose += 1
            if self.pulses_without_pose == 1:
                logger.warning("no pose from PX4 yet: pulses are not sent until one arrives")
            return
        drone = GeoPoint(pose.lat_deg, pose.lon_deg, pose.amsl_m)
        attitude = Attitude(pose.roll_deg, pose.pitch_deg, pose.yaw_deg)
        r: LinkResult = self.link.received_power(self.tag, drone, attitude)
        # Phase 3 adds these after the blend (docs/INTERFACES.md section 3); 0 until then.
        shadowing_db = fading_db = 0.0
        power_dbm = r.received_power_dbm - shadowing_db - fading_db
        offset_hz = self.carrier_hz - self.tuned_frequency_hz
        power_iq2 = float(tag_signal.dbm_to_iq2(power_dbm, self.scale_db))
        if abs(offset_hz) > IN_BAND_FRACTION * self.fs:
            if not self._warned_out_of_band:
                logger.warning("tag at %+.0f Hz is outside the sampled band: its pulses are logged but not sent", offset_hz)
                self._warned_out_of_band = True
            power_iq2 = 0.0
        start_sample = emit_stream_s * self.fs
        self.active.append(_ActivePulse(start_sample, start_sample + self.tag.pulse.width_s * self.fs, offset_hz,
                                        power_iq2, pulse.carrier_phase_rad))
        pose_age_s = emit_wall_s - pose.received_wall_s
        self.files.truth_row({
            "tag_id": self.tag.id, "pulse_index": self.pulse_index, "emit_wall_unix_s": emit_wall_s,
            "emit_px4_boot_s": (pose.px4_boot_s + pose_age_s) if pose.px4_boot_s is not None else None,
            "emit_stream_s": emit_stream_s, "drone_lat_deg": pose.lat_deg, "drone_lon_deg": pose.lon_deg,
            "drone_amsl_m": pose.amsl_m, "roll_deg": pose.roll_deg, "pitch_deg": pose.pitch_deg,
            "yaw_deg": pose.yaw_deg, "pose_age_s": pose_age_s, "tag_carrier_hz": self.carrier_hz,
            "tuned_frequency_hz": self.tuned_frequency_hz, "stream_offset_hz": offset_hz,
            "slant_range_m": r.slant_range_m, "elevation_at_drone_deg": r.elevation_at_rx_deg,
            "near_loss_db": r.near_loss_db, "far_loss_db": r.far_loss_db, "blend_weight": r.blend_weight,
            "rx_gain_direct_dbi": r.rx_gain_direct_dbi, "polarization_loss_db": r.polarization_loss_db,
            "tag_cover_loss_db": r.tx_cover_loss_db, "cable_loss_db": r.cable_loss_db,
            "shadowing_db": shadowing_db, "fading_db": fading_db, "received_power_dbm": power_dbm,
            "noise_dbm_per_hz": self.noise_dbm_per_hz,
        })
        self.pulse_index += 1
        self.pulses_logged += 1


def truth_comments(scale_db: float, sample_rate_hz: int, samples_per_packet: int, mode: str) -> dict:
    """The comment lines the injector adds to the truth log after the contract's five."""
    return {
        "mode": mode,
        "iq_scale": (f"power in IQ units squared = 10^((power_dbm + {scale_db}) / 10); HF+ calibration of "
                     "2026-11-18, hub testing/2026-11-18-bench-mini-vs-hf/README.md"),
        "sample_rate_hz": sample_rate_hz,
        "samples_per_packet": samples_per_packet,
        "emit_wall_unix_s": "stream start (wall clock) + emit_stream_s: the paced wall time of the pulse's first sample",
        "emit_px4_boot_s": "PX4's time_boot_ms of the latest GLOBAL_POSITION_INT + pose_age_s",
        "received_power_dbm": "pulse's flat-top power at the receiver input; shadowing and fading are 0 until phase 3",
    }


def run_offline(scenario: ScenarioSpec, pose_track: Path, iq_out: Path, out_dir: Path,
                duration_s: float | None = None, start_wall_s: float = 0.0, link: Link | None = None) -> Path:
    """Offline mode: poses from a file, packets to a file (back to back, exactly as they would be
    published), and the truth log and detection events in out_dir. Same seed and pose track,
    same bytes. Packet timestamps are the stream time in microseconds, not a clock.

    Runs until duration_s of stream, or the end of the pose track.
    """
    check_scenario(scenario)
    poses = TrackPoses(Path(pose_track), start_wall_s)
    end_s = duration_s if duration_s is not None else poses.end_stream_s
    files = RunFiles(out_dir, scenario, "sitl",
                     truth_comments(hfplus.IQ2_DB_ABOVE_DBM, hfplus.SAMPLE_RATE_HZ, hfplus.SAMPLES_PER_PACKET, "offline"))
    try:
        inj = Injector(scenario, link if link is not None else Link(scenario), files, poses, start_wall_s)
        with open(iq_out, "wb") as f:
            while inj.sample_offset / inj.fs < end_s:
                seq, n0, x = inj.make_packet()
                f.write(hfplus.encode_packet(seq, round(n0 * 1e6 / inj.fs), x))
        logger.info("offline: %d packets, %d pulses logged, %d without a pose", inj.sequence, inj.pulses_logged,
                    inj.pulses_without_pose)
    finally:
        files.close()
    return Path(out_dir)
