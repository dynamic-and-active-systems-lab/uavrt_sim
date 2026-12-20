"""UAV-RT scenario files: rf_prop's scenario format with tags, pulses and receiver tuning.

A UAV-RT scenario is an rf_prop scenario (docs/INTERFACES.md, "Scenario and site files", and
rf_prop's own contract) with three differences, kept so existing files and code work unchanged:

- the transmitters are called `tags`, and each may carry `pulse`, `timing`, `direction` and
  `detector_setting`;
- the receiver may carry `tuned_frequency_hz` (for the SITL injector) and `detector` (for the
  fast simulator);
- the scenario may give a `takeoff` point (for heights above take-off in pulse logs);
- the antenna's drop below the drone is `height_below_drone_m`.

load_scenario takes those keys out, passes the rest to rf_prop.scenario.scenario_from_dict, and
returns subclasses of rf_prop's specs, so rf_prop's link and maps take them directly. Site files
are rf_prop's, unchanged; everything else here is re-exported from rf_prop.scenario.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml

from rf_prop import scenario as _core
from rf_prop.scenario import (  # noqa: F401  (re-exported for UAV-RT code)
    DATA_DIR_ENV,
    ELEVATION_TYPES,
    PATTERN_NAMES,
    SURFACE_KINDS,
    TERRAIN_MODELS,
    VERTICAL_DATUMS,
    AntennaSpec,
    Bounds,
    CoverSpec,
    ElevationSource,
    PropagationSpec,
    ScenarioError,
    SiteSpec,
    data_dir,
    elevation_order,
    load_site,
    with_elevation,
)

# The name before the split; uavrt_sim's code and scenarios say "cover" of a tag.
TagCoverSpec = CoverSpec


@dataclass(frozen=True)
class PulseSpec:
    """The shape of each pulse a tag sends (docs/INTERFACES.md section 7, "Scenario and site files").

    width_s: pulse length, from the start of its rise to the end of its fall.
    rise_s: the length of each raised-cosine edge, inside width_s; 0 for a rectangular pulse.
    frequency_offset_hz: the tag's true carrier minus its stamped frequency (TagSpec.frequency_hz),
      the error in the tag's crystal.
    level_jitter_db: the standard deviation of each pulse's power about the link's value, drawn
      independently per pulse, normal in dB (random stream "tag_level/<tag id>"; INTERFACES
      section 13). 0 for none. Task w4-2 put it at about 1.4 dB for the Cumbria tags.
    """

    width_s: float
    rise_s: float = 0.0
    frequency_offset_hz: float = 0.0
    level_jitter_db: float = 0.0


@dataclass(frozen=True)
class TimingSpec:
    """When a tag sends its pulses (docs/INTERFACES.md section 7).

    interval_s: the stamped time from one pulse's start to the next.
    interval_error_s: the true interval minus the stamped one, a fixed manufacturing error.
    jitter_low_s, jitter_high_s: each pulse is delayed by a further amount drawn uniformly from
      this range, independently for each pulse (random stream "tag_timing"). Both 0 for none.
    """

    interval_s: float
    interval_error_s: float = 0.0
    jitter_low_s: float = 0.0
    jitter_high_s: float = 0.0


@dataclass(frozen=True)
class DirectionSpec:
    """A tag's own direction-dependent loss, random per tag (INTERFACES section 13, "The tag's direction
    term"; asked for by rf_prop's coordinator on 2026-12-19 after its task rp2-1).

    peak_to_peak_db: the term's range over azimuth from the tag, exactly, for every tag.
    above_elevation_deg: the term applies only where the drone is at least this many degrees above the
      tag's horizon; 0 applies it everywhere. Cumbria tag B's was 60 (rp2-1, step 5).
    """

    peak_to_peak_db: float
    above_elevation_deg: float = 0.0


@dataclass(frozen=True)
class TagSpec(_core.TransmitterSpec):
    """One tag as it really is (the truth), not as the operator configured it.

    An rf_prop transmitter (position, height, stamped frequency_hz, EIRP, polarization, cover)
    plus its pulses. pulse and timing are needed only by tools that make pulses (the SITL
    injector, the fast simulator); None where a scenario only computes maps.
    """

    pulse: PulseSpec | None = None
    timing: TimingSpec | None = None
    detector_setting: str | None = None  # this tag's detector setting, overriding receiver.detector.setting
    direction: DirectionSpec | None = None  # the tag's own direction-dependent loss; None for none


@dataclass(frozen=True)
class DetectorSpec:
    """Which measured detection model the fast simulator uses (INTERFACES section 13).

    model: the detector, "uavrt_detection" or "pulse_detector".
    setting: a measured setting of it, the name of a folder in validation/detection/<model>/
      (for example "cumbria_tag_a"). Checked by the fast simulator, not here.
    """

    model: str
    setting: str


DETECTOR_MODELS = ("uavrt_detection", "pulse_detector")


@dataclass(frozen=True)
class TakeoffSpec:
    """Where the drone takes off: the origin of heights above take-off (INTERFACES section 9, gap 3)."""

    lat_deg: float
    lon_deg: float


@dataclass(frozen=True)
class ReceiverSpec(_core.ReceiverSpec):
    """The drone's receiver.

    tuned_frequency_hz: the frequency the receiver is tuned to, used by the SITL injector only
      when it has not seen the operator's start of detection (INTERFACES section 7, "HF+ IQ
      stream"). None means the first tag's stamped frequency, which is how the operator tunes.
    detector: the detection model for the fast simulator; None where a scenario does not simulate
      detection.
    report_loss_fraction: the share of the detector's reports lost on the radio link to the ground
      station, each independently (INTERFACES section 13); 0 for none. Task w5-1 measured 8 in about
      5,000 at Cumbria.
    """

    tuned_frequency_hz: float | None = None
    detector: DetectorSpec | None = None
    report_loss_fraction: float = 0.0


@dataclass(frozen=True)
class ScenarioSpec(_core.ScenarioSpec):
    """A UAV-RT scenario: rf_prop's, with TagSpec transmitters and a ReceiverSpec with tuning.

    takeoff: the take-off point; None means the site's reference point.
    """

    takeoff: TakeoffSpec | None = None

    @property
    def tags(self) -> tuple[TagSpec, ...]:
        return self.transmitters


def _num(d: dict, key: str, where: str) -> float:
    v = d[key]
    if isinstance(v, str):  # PyYAML reads 150.123e6 as a string
        try:
            return float(v)
        except ValueError:
            pass
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ScenarioError(f"{where}.{key}: expected a number, got {v!r}")
    return float(v)


def _take(d: Any, where: str, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> dict:
    if not isinstance(d, dict):
        raise ScenarioError(f"{where}: expected a mapping, got {type(d).__name__}")
    unknown = set(d) - set(required) - set(optional)
    if unknown:
        raise ScenarioError(f"{where}: unknown key(s) {sorted(unknown)}; allowed: {sorted(required + optional)}")
    missing = [k for k in required if k not in d]
    if missing:
        raise ScenarioError(f"{where}: missing key(s) {missing}")
    return d


def _pulse(d: Any, where: str) -> PulseSpec | None:
    if d is None:
        return None
    _take(d, where, ("width_s",), ("rise_s", "frequency_offset_hz", "level_jitter_db"))
    width = _num(d, "width_s", where)
    rise = _num(d, "rise_s", where) if "rise_s" in d else 0.0
    if width <= 0:
        raise ScenarioError(f"{where}.width_s: must be > 0")
    if not (0 <= 2 * rise <= width):
        raise ScenarioError(f"{where}.rise_s: must be >= 0 and at most half of width_s")
    jitter = _num(d, "level_jitter_db", where) if "level_jitter_db" in d else 0.0
    if not jitter >= 0:
        raise ScenarioError(f"{where}.level_jitter_db: must be >= 0")
    return PulseSpec(width, rise, _num(d, "frequency_offset_hz", where) if "frequency_offset_hz" in d else 0.0, jitter)


def _timing(d: Any, where: str) -> TimingSpec | None:
    if d is None:
        return None
    _take(d, where, ("interval_s",), ("interval_error_s", "jitter"))
    interval = _num(d, "interval_s", where)
    error = _num(d, "interval_error_s", where) if "interval_error_s" in d else 0.0
    low = high = 0.0
    if d.get("jitter") is not None:
        j = _take(d["jitter"], f"{where}.jitter", ("type", "low_s", "high_s"))
        if j["type"] != "uniform":
            raise ScenarioError(f"{where}.jitter.type: only 'uniform' is defined")
        low, high = _num(j, "low_s", f"{where}.jitter"), _num(j, "high_s", f"{where}.jitter")
        if not (0 <= low <= high):
            raise ScenarioError(f"{where}.jitter: need 0 <= low_s <= high_s")
    if interval + error <= 0:
        raise ScenarioError(f"{where}: interval_s + interval_error_s must be > 0")
    return TimingSpec(interval, error, low, high)


def _shallow(obj) -> dict:
    return {f.name: getattr(obj, f.name) for f in fields(obj)}


def load_scenario(path: str | Path) -> ScenarioSpec:
    """Read and check a UAV-RT scenario file. Unknown keys are errors, as in rf_prop."""
    path = Path(path).resolve()
    w = str(path)
    try:
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
    except FileNotFoundError as e:
        raise ScenarioError(f"file not found: {path}") from e
    if not isinstance(raw, dict):
        raise ScenarioError(f"{w}: top level must be a mapping")
    d = copy.deepcopy(raw)
    _take(d, w, ("name", "seed", "site", "tags", "receiver"), ("propagation", "fading", "takeoff"))
    takeoff = None
    if d.get("takeoff") is not None:
        t = _take(d["takeoff"], f"{w}.takeoff", ("lat_deg", "lon_deg"))
        takeoff = TakeoffSpec(_num(t, "lat_deg", f"{w}.takeoff"), _num(t, "lon_deg", f"{w}.takeoff"))
    d.pop("takeoff", None)
    if not isinstance(d["tags"], list) or not d["tags"]:
        raise ScenarioError(f"{w}.tags: must be a non-empty list")
    extras = []
    for i, t in enumerate(d["tags"]):
        where = f"{w}.tags[{i}]"
        if not isinstance(t, dict):
            raise ScenarioError(f"{where}: expected a mapping, got {type(t).__name__}")
        dr = t.pop("direction", None)
        if dr is not None:
            dd = _take(dr, f"{where}.direction", ("peak_to_peak_db",), ("above_elevation_deg",))
            ptp = _num(dd, "peak_to_peak_db", f"{where}.direction")
            el = _num(dd, "above_elevation_deg", f"{where}.direction") if "above_elevation_deg" in dd else 0.0
            if not ptp >= 0:
                raise ScenarioError(f"{where}.direction.peak_to_peak_db: must be >= 0")
            if not 0 <= el < 90:
                raise ScenarioError(f"{where}.direction.above_elevation_deg: must be >= 0 and < 90")
            dr = DirectionSpec(ptp, el)
        ds = t.pop("detector_setting", None)
        if ds is not None and (not isinstance(ds, str) or not ds):
            raise ScenarioError(f"{where}.detector_setting: a setting's folder name")
        extras.append((_pulse(t.pop("pulse", None), f"{where}.pulse"), _timing(t.pop("timing", None), f"{where}.timing"), ds, dr))
    d["transmitters"] = d.pop("tags")
    r = d["receiver"]
    tuned = None
    detector = None
    loss = 0.0
    if isinstance(r, dict):
        if r.get("tuned_frequency_hz") is not None:
            tuned = _num(r, "tuned_frequency_hz", f"{w}.receiver")
        r.pop("tuned_frequency_hz", None)
        if r.get("detector") is not None:
            dd = _take(r["detector"], f"{w}.receiver.detector", ("model", "setting"))
            if dd["model"] not in DETECTOR_MODELS:
                raise ScenarioError(f"{w}.receiver.detector.model: one of {list(DETECTOR_MODELS)}, got {dd['model']!r}")
            if not isinstance(dd["setting"], str) or not dd["setting"]:
                raise ScenarioError(f"{w}.receiver.detector.setting: a setting's folder name")
            detector = DetectorSpec(dd["model"], dd["setting"])
        r.pop("detector", None)
        if r.get("report_loss_fraction") is not None:
            loss = _num(r, "report_loss_fraction", f"{w}.receiver")
            if not 0 <= loss < 1:
                raise ScenarioError(f"{w}.receiver.report_loss_fraction: must be >= 0 and < 1")
        else:
            loss = 0.0
        r.pop("report_loss_fraction", None)
        a = r.get("antenna")
        if isinstance(a, dict):
            if "height_below_platform_m" in a:
                raise ScenarioError(f"{w}.receiver.antenna: unknown key(s) ['height_below_platform_m']; "
                                    "UAV-RT scenarios say height_below_drone_m")
            if "height_below_drone_m" in a:
                a["height_below_platform_m"] = a.pop("height_below_drone_m")
    try:
        core = _core.scenario_from_dict(d, path)
    except ScenarioError as e:
        # Report problems in this file's own words.
        msg = str(e).replace(".transmitters", ".tags").replace("transmitters:", "tags:")
        msg = msg.replace("height_below_platform_m", "height_below_drone_m")
        raise ScenarioError(msg) from e
    tags = tuple(TagSpec(**_shallow(t), pulse=p, timing=tm, detector_setting=ds, direction=dr)
                 for t, (p, tm, ds, dr) in zip(core.transmitters, extras))
    receiver = ReceiverSpec(**_shallow(core.receiver), tuned_frequency_hz=tuned, detector=detector,
                            report_loss_fraction=loss)
    out = _shallow(core)
    out.update(transmitters=tags, receiver=receiver, takeoff=takeoff)
    return ScenarioSpec(**out)
