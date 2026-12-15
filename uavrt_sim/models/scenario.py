"""UAV-RT scenario files: rf_prop's scenario format with tags, pulses and receiver tuning.

A UAV-RT scenario is an rf_prop scenario (docs/INTERFACES.md, "Scenario and site files", and
rf_prop's own contract) with three differences, kept so existing files and code work unchanged:

- the transmitters are called `tags`, and each may carry `pulse` and `timing`;
- the receiver may carry `tuned_frequency_hz` (for the SITL injector);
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
    """

    width_s: float
    rise_s: float = 0.0
    frequency_offset_hz: float = 0.0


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
class TagSpec(_core.TransmitterSpec):
    """One tag as it really is (the truth), not as the operator configured it.

    An rf_prop transmitter (position, height, stamped frequency_hz, EIRP, polarization, cover)
    plus its pulses. pulse and timing are needed only by tools that make pulses (the SITL
    injector, the fast simulator); None where a scenario only computes maps.
    """

    pulse: PulseSpec | None = None
    timing: TimingSpec | None = None


@dataclass(frozen=True)
class ReceiverSpec(_core.ReceiverSpec):
    """The drone's receiver.

    tuned_frequency_hz: the frequency the receiver is tuned to, used by the SITL injector only
      when it has not seen the operator's start of detection (INTERFACES section 7, "HF+ IQ
      stream"). None means the first tag's stamped frequency, which is how the operator tunes.
    """

    tuned_frequency_hz: float | None = None


@dataclass(frozen=True)
class ScenarioSpec(_core.ScenarioSpec):
    """A UAV-RT scenario: rf_prop's, with TagSpec transmitters and a ReceiverSpec with tuning."""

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
    _take(d, where, ("width_s",), ("rise_s", "frequency_offset_hz"))
    width = _num(d, "width_s", where)
    rise = _num(d, "rise_s", where) if "rise_s" in d else 0.0
    if width <= 0:
        raise ScenarioError(f"{where}.width_s: must be > 0")
    if not (0 <= 2 * rise <= width):
        raise ScenarioError(f"{where}.rise_s: must be >= 0 and at most half of width_s")
    return PulseSpec(width, rise, _num(d, "frequency_offset_hz", where) if "frequency_offset_hz" in d else 0.0)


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
    _take(d, w, ("name", "seed", "site", "tags", "receiver"), ("propagation", "fading"))
    if not isinstance(d["tags"], list) or not d["tags"]:
        raise ScenarioError(f"{w}.tags: must be a non-empty list")
    extras = []
    for i, t in enumerate(d["tags"]):
        where = f"{w}.tags[{i}]"
        if not isinstance(t, dict):
            raise ScenarioError(f"{where}: expected a mapping, got {type(t).__name__}")
        extras.append((_pulse(t.pop("pulse", None), f"{where}.pulse"), _timing(t.pop("timing", None), f"{where}.timing")))
    d["transmitters"] = d.pop("tags")
    r = d["receiver"]
    tuned = None
    if isinstance(r, dict):
        if r.get("tuned_frequency_hz") is not None:
            tuned = _num(r, "tuned_frequency_hz", f"{w}.receiver")
        r.pop("tuned_frequency_hz", None)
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
    tags = tuple(TagSpec(**_shallow(t), pulse=p, timing=tm) for t, (p, tm) in zip(core.transmitters, extras))
    receiver = ReceiverSpec(**_shallow(core.receiver), tuned_frequency_hz=tuned)
    out = _shallow(core)
    out.update(transmitters=tags, receiver=receiver)
    return ScenarioSpec(**out)
