"""The fast simulator's chain, per pulse (INTERFACES section 13, "The chain, per pulse").

For each tag and each pulse it sends (models/tag_signal.PulseTrain, with the tag's timing):

1. the drone's pose at the pulse's start, from the drone source;
2. the link: the median received power from rf_prop's batched call (Link.received_power_batch, one
   tag position against the pulses' drone positions), minus shadowing and fast fading from rf_prop's
   FadingField at the drone's reported position. That is what Link.faded_power gives pulse by pulse
   (rf_prop contract sections 13 and 14: the batch equals received_power to within 1e-6 dB, and
   faded_power builds the same FadingField from the scenario); tests/test_fast_chain.py checks it;
3. the pulse's level jitter, a normal draw with standard deviation pulse.level_jitter_db from stream
   "tag_level/<tag id>", one per pulse whether or not the pulse is simulated, none when it is 0;
4. P/N0 = received power + jitter - receiver.noise_floor_dbm_per_hz, dB-Hz;
5. the detection model (detection.py), one detector per tag, fed every pulse in order (a pulse
   outside the pose table as carrying no signal, P/N0 = -inf);
6. the radio link to the ground station: each report the detector sends (Report.logged) is lost
   with probability receiver.report_loss_fraction, one uniform draw per sent report from stream
   "report_link/<tag id>" in the order the detector sends them, none when the fraction is 0. A lost
   report comes back with lost=True; its pulse stays in the truth log with reported False and
   report_lost True. A lost pulse_detector fold report loses the fold's pulses with it.

Random streams (INTERFACES section 8): "tag_phase" (shared, one draw per tag in the scenario's
order), and per tag "tag_timing/<id>", "carrier_phase/<id>", "tag_level/<id>", "detection/<id>"
and "report_link/<id>".
rf_prop's fields use "shadowing" and "fast_fading".

The chain runs forward in steps: step(until_s, drone) simulates every pulse that starts before
until_s and has not been simulated yet. A replay calls it once; a drone that a search algorithm
steers (task w5-2) calls it as the drone moves, with a drone source whose poses up to until_s are
known. A pulse's `reported` flag is final once the detector has decided every segment holding it,
at most two segments (about 6 pulse intervals) after the pulse. A run folder steps the chain once
per row of its pose table (run.py), which makes the result independent of how a live run was
stepped: each step's batch holds at most one pulse per tag whenever rows are closer than the
pulse interval.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass, field

import numpy as np

from rf_prop import fading as rf_fading
from rf_prop import link as rf_link
from rf_prop import rng
from rf_prop.types import Attitude

from ..models import link_fields, tag_signal
from ..models.scenario import ScenarioSpec, TagSpec
from . import detection

# Truth-log columns taken from rf_prop's link result (INTERFACES section 7, "Truth log").
LINK_COLUMNS = ("slant_range_m", "elevation_at_drone_deg", "near_loss_db", "far_loss_db", "blend_weight",
                "rx_gain_direct_dbi", "polarization_loss_db", "tag_cover_loss_db", "cable_loss_db")


@dataclass
class PulseRecord:
    """One pulse a tag sent, as the truth log records it. covered False: outside the pose table,
    not simulated (no pose, no link; it is counted, not logged)."""

    tag_id: str
    index: int
    t_s: float
    covered: bool
    lat_deg: float = math.nan
    lon_deg: float = math.nan
    amsl_m: float = math.nan
    roll_deg: float = math.nan
    pitch_deg: float = math.nan
    yaw_deg: float = math.nan
    link: dict = field(default_factory=dict)
    median_power_dbm: float = math.nan
    shadowing_db: float = math.nan
    fading_db: float = math.nan
    received_power_dbm: float = math.nan
    noise_dbm_per_hz: float = math.nan
    level_jitter_db: float = 0.0
    p_over_n0_db_hz: float = -math.inf
    reported: bool = False  # in the ground station's pulse log
    reported_snr_db: float = math.nan  # the detector's SNR, whenever it reported the pulse (lost or not)
    report_lost: bool = False  # confirmed on the drone, lost on the radio link


def tag_carrier_hz(tag: TagSpec) -> float:
    """The true carrier: the stamped frequency plus the crystal's offset (INTERFACES section 7)."""
    return tag.frequency_hz + (tag.pulse.frequency_offset_hz if tag.pulse else 0.0)


def tuned_frequency_hz(scenario: ScenarioSpec) -> float:
    """receiver.tuned_frequency_hz, else the first tag's stamped frequency (INTERFACES section 7)."""
    r = scenario.receiver.tuned_frequency_hz
    return float(r) if r is not None else float(scenario.tags[0].frequency_hz)


def detector_setting(scenario: ScenarioSpec, tag: TagSpec) -> tuple[str, str]:
    """(model, setting) for a tag: receiver.detector, with the tag's own detector_setting if it has one."""
    d = scenario.receiver.detector
    if d is None:
        raise detection.DetectionError("the fast simulator needs receiver.detector: {model, setting} in the scenario")
    return d.model, tag.detector_setting or d.setting


def check_scenario(scenario: ScenarioSpec) -> None:
    for t in scenario.tags:
        if t.pulse is None or t.timing is None:
            raise ValueError(f"tag {t.id!r}: the fast simulator needs its pulse and timing")
    detector_setting(scenario, scenario.tags[0])


class FastChain:
    """The chain for one scenario and seed. Build one per run; step it forward in time."""

    def __init__(self, scenario: ScenarioSpec, link: rf_link.Link | None = None, tables_root=None, start_s: float = 0.0,
                 confirm_share: float | None = None):
        check_scenario(scenario)
        self.scenario = scenario
        self.link = link if link is not None else rf_link.Link(scenario)
        self.fading = rf_fading.FadingField(scenario)
        self.noise_dbm_per_hz = float(scenario.receiver.noise_floor_dbm_per_hz)
        self.tuned_frequency_hz = tuned_frequency_hz(scenario)
        seed = scenario.seed
        phases = tag_signal.tag_phases_s(scenario.tags, rng.stream(seed, "tag_phase"))
        self.trains = {}
        self.level_rngs = {}
        self.detectors = {}
        for tag, ph in zip(scenario.tags, phases):
            tid = tag.id
            self.trains[tid] = tag_signal.PulseTrain(tag.timing, float(start_s + ph), rng.stream(seed, f"tag_timing/{tid}"),
                                                     rng.stream(seed, f"carrier_phase/{tid}"))
            self.level_rngs[tid] = rng.stream(seed, f"tag_level/{tid}")
            model, setting = detector_setting(scenario, tag)
            self.detectors[tid] = detection.detector_for(
                model, setting, tid, tag_signal.true_interval_s(tag.timing), self.noise_dbm_per_hz,
                rng.stream(seed, f"detection/{tid}"), start_s, tables_root, confirm_share)
        self.report_loss_fraction = float(scenario.receiver.report_loss_fraction)
        if not 0.0 <= self.report_loss_fraction <= 1.0:
            raise ValueError(f"receiver.report_loss_fraction must be in [0, 1], got {self.report_loss_fraction}")
        self.link_rngs = {t.id: rng.stream(seed, f"report_link/{t.id}") for t in scenario.tags}
        self.records: dict[tuple[str, int], PulseRecord] = {}
        self.reports: list[detection.Report] = []
        self.now_s = float(start_s)

    # --- the chain ---------------------------------------------------------------------------

    def step(self, until_s: float, drone) -> tuple[list[PulseRecord], list[detection.Report]]:
        """Simulate every pulse starting before until_s; returns the new pulses and the new reports."""
        new_records, new_reports = [], []
        for tag in self.scenario.tags:
            pulses = self.trains[tag.id].until(until_s)
            recs, reps = self._tag_pulses(tag, pulses, drone)
            new_records += recs
            new_reports += self._radio_link(tag.id, reps)
        self.now_s = max(self.now_s, float(until_s))
        self._apply(new_reports)
        return new_records, new_reports

    def finish(self, end_s: float) -> list[detection.Report]:
        """End the run at end_s: the false reports still due."""
        out = []
        for tag in self.scenario.tags:
            out += self._radio_link(tag.id, self.detectors[tag.id].finish(end_s))
        self._apply(out)
        return out

    def _radio_link(self, tag_id: str, reports: list[detection.Report]) -> list[detection.Report]:
        """Step 6: each sent report lost with receiver.report_loss_fraction (module docstring)."""
        f = self.report_loss_fraction
        if f <= 0.0 or not reports:
            return reports
        g = self.link_rngs[tag_id]
        out, lost_folds = [], set()
        for r in reports:
            if r.logged and float(g.random()) < f:
                r = dataclasses.replace(r, lost=True)
                if r.pulse_index is None and not r.false:
                    lost_folds.add(r.group_seq)
            out.append(r)
        if lost_folds:  # a pulse_detector fold's own pulses go with its one report
            out = [dataclasses.replace(r, lost=True) if not r.logged and r.group_seq in lost_folds else r for r in out]
        return out

    def _apply(self, reports: list[detection.Report]) -> None:
        for r in reports:
            if r.pulse_index is not None:
                rec = self.records[(r.tag_id, r.pulse_index)]
                rec.reported = not r.lost
                rec.report_lost = r.lost
                rec.reported_snr_db = r.snr_db
        self.reports += reports

    def _tag_pulses(self, tag: TagSpec, pulses: list, drone) -> tuple[list[PulseRecord], list[detection.Report]]:
        if not pulses:
            return [], []
        t = np.array([p.start_s for p in pulses])
        pose = poses_at(drone, t)
        cov = pose["covered"]
        sd = tag.pulse.level_jitter_db
        g = self.level_rngs[tag.id]
        jitter = np.array([float(g.normal(0.0, sd)) if sd > 0 else 0.0 for _ in pulses])
        recs = [PulseRecord(tag.id, p.index, float(p.start_s), bool(c)) for p, c in zip(pulses, cov)]
        if cov.any():
            lk = self.link_at(tag, pose["lat_deg"][cov], pose["lon_deg"][cov], pose["amsl_m"][cov],
                              pose["roll_deg"][cov], pose["pitch_deg"][cov], pose["yaw_deg"][cov])
            for j, i in enumerate(np.flatnonzero(cov)):
                r = recs[i]
                r.lat_deg, r.lon_deg, r.amsl_m = (float(pose[k][i]) for k in ("lat_deg", "lon_deg", "amsl_m"))
                r.roll_deg, r.pitch_deg, r.yaw_deg = (float(pose[k][i]) for k in ("roll_deg", "pitch_deg", "yaw_deg"))
                r.link = {c: float(lk[c][j]) for c in LINK_COLUMNS}
                r.median_power_dbm = float(lk["median_power_dbm"][j])
                r.shadowing_db = float(lk["shadowing_db"][j])
                r.fading_db = float(lk["fading_db"][j])
                r.received_power_dbm = float(lk["received_power_dbm"][j])
                r.noise_dbm_per_hz = self.noise_dbm_per_hz
                r.level_jitter_db = float(jitter[i])
                r.p_over_n0_db_hz = r.received_power_dbm + r.level_jitter_db - self.noise_dbm_per_hz
        for r, j in zip(recs, jitter):
            if not r.covered:
                r.level_jitter_db = float(j)
            self.records[(r.tag_id, r.index)] = r
        det = self.detectors[tag.id]
        reports = []
        for r in recs:
            reports += det.add(r.index, r.t_s, r.p_over_n0_db_hz if r.covered else -math.inf)
        return recs, reports

    def link_at(self, tag: TagSpec, lat_deg, lon_deg, amsl_m, roll_deg, pitch_deg, yaw_deg) -> dict[str, np.ndarray]:
        """Steps 2 of the chain at many drone poses for one tag: the median link (batched), shadowing,
        fast fading and the faded received power, each an array over the poses."""
        att = [Attitude(float(a), float(b), float(c)) for a, b, c in zip(roll_deg, pitch_deg, yaw_deg)]
        b = self.link.received_power_batch(tag, np.array([tag.position.lat_deg]), np.array([tag.position.lon_deg]),
                                           np.asarray(lat_deg, float), np.asarray(lon_deg, float),
                                           np.asarray(amsl_m, float), att)
        out = {c: np.asarray(getattr(b, link_fields.COLUMN_TO_FIELD.get(c, c)))[0] for c in LINK_COLUMNS}
        out["median_power_dbm"] = b.received_power_dbm[0]
        out["shadowing_db"] = np.asarray(self.fading.shadowing_db(tag.id, lat_deg, lon_deg), float)
        out["fading_db"] = np.asarray(self.fading.fast_fading_db(tag.id, lat_deg, lon_deg, amsl_m), float)
        # LinkResult.faded_power_dbm: received_power_dbm - shadowing_db - fading_db (rf_prop contract section 13).
        out["received_power_dbm"] = out["median_power_dbm"] - out["shadowing_db"] - out["fading_db"]
        return out


def poses_at(drone, t_s: np.ndarray) -> dict[str, np.ndarray]:
    """The drone source's poses at times t_s: its poses_at if it has one, else pose_at one by one
    (a pose_at that raises ValueError means no pose there)."""
    if hasattr(drone, "poses_at"):
        return drone.poses_at(t_s)
    keys = ("lat_deg", "lon_deg", "amsl_m", "roll_deg", "pitch_deg", "yaw_deg")
    out = {k: np.full(len(t_s), np.nan) for k in keys}
    out["covered"] = np.zeros(len(t_s), dtype=bool)
    for i, t in enumerate(t_s):
        try:
            p, a = drone.pose_at(float(t))
        except ValueError:
            continue
        out["covered"][i] = True
        for k, v in zip(keys, (p.lat_deg, p.lon_deg, p.amsl_m, a.roll_deg, a.pitch_deg, a.yaw_deg)):
            out[k][i] = v
    return out
