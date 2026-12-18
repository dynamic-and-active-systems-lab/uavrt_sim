"""The detection model: which pulses a detector reports, and with what SNR (INTERFACES section 13).

Measured, not guessed. Every number comes from task w4-2's tables in validation/detection/, read at
run time and never copied into code; the per-detector READMEs there
(validation/detection/uavrt_detection/README.md, validation/detection/pulse_detector/README.md) and
w4-2's report ("For the coordinator", item 1) are the specification. Their words, used below:

- **P/N0**, dB-Hz: a pulse's power while on over the noise density at the detector's input.
- **linear mean** of levels in dB: 10 log10(mean(10^(x/10))).

uavrt_detection (`UavrtGroupDetector`). The detector decides on segments that hold three pulses and
start every `step_pulses` = 2.878 pulse intervals (grouping/model_vs_mixed_summary.csv), laid at a
random phase. A segment is found with the probability in grouping/found_by_level_and_mode.csv at
the linear mean of its three pulses' P/N0, using the search-mode (D) rows after a segment that found
nothing and the C, I and T rows otherwise; the shares are pooled over every setting with the same
detector settings and pulse width, made nondecreasing, and interpolated linearly (0 below the table,
1 above), exactly as w4-2's group model (validation/detection/grouping.py, model_found_prob). A found
segment after a found one is confirmed with the measured steady share at its level
(grouping/confirmation_steady.csv: 97.1% below 26 dB-Hz, 99.94% to 29, 99.97% above; INTERFACES
section 13 as decided 2026-12-18 after task w5-2), and never after a miss; a
confirmed segment reports its three pulses, none twice. This is w4-2's model with two differences:
the segment grid starts at a random phase here and at 0 in w4-2's check, and w4-2's model
confirmed every found segment after a found one (confirm_share=1 here gives that back exactly).

The confirmation reuses the segment's one uniform draw u: found is u < p, confirmed is u < p s
(s the share). Given found, u/p is uniform on [0, 1), so a found segment is confirmed with
probability s exactly, whatever p, and the draws per segment stay as task w5-1 made them.

pulse_detector (`PulseFoldDetector`). One decision per cycle of K pulse intervals at a random phase:
reported with `share_reported` and confirmed with `share_confirmed` from curve.csv at the linear
mean of the cycle's P/N0 (one uniform draw decides both, so a confirmed cycle is always a reported
one); one report per confirmed cycle, stamped with the cycle's start. The constant-level confirmed
curve is an upper bound under fading (validation/detection/pulse_detector/README.md, item 3).

Reported values, both detectors, from the setting's reported.csv, interpolated in P/N0 (clamped at
the table's ends):

- reported noise density = true density + `noise_error_median_db` + `noise_sd_db` x z1 (z1 standard
  normal; 0 where the table has no `noise_sd_db`, as for pulse_detector);
- uavrt_detection: reported level (SNR + noise density) = P/N0 + true density - `pn0_minus_snr_median_db`
  + `noise_error_median_db` + `level_sd_db` x z2, and reported SNR = reported level - reported noise.
  So the median SNR is P/N0 - `pn0_minus_snr_median_db` (16.4 dB for 30 ms pulses at strong signals;
  smaller near the threshold, where only pulses lifted by noise are reported) and the reported
  level scatters by `level_sd_db`, the detector's share of the pulse-to-pulse scatter (w4-2, item 4).
  The SNR's own spread is then sqrt(level_sd^2 + noise_sd^2), within 0.05 dB of the table's
  `snr_sd_db` above 30 dB-Hz;
- pulse_detector: SNR = mean P/N0 - `pn0_minus_snr_median_db` + `snr_sd_db` x z; the truth log gets
  each pulse's fold SNR, P/N0 - `pn0_minus_fold_snr_median_db` + `fold_snr_sd_db` x z.

False reports: a Poisson process at the measured rate of confirmed false reports on noise alone
(validation/detection/false_reports.csv: uavrt_detection, "confirmed, sent", 0.12 per hour;
pulse_detector, "confirmed (status 1)", 0 per hour). A false report's SNR is drawn from the SNRs of
every detection uavrt_detection printed on noise alone (data/uavrt_unmatched.csv, the noise runs,
repeats left out): the 205 of its 206 detections that carry an SNR (median 9.0 dB, 5 to 95% 1.7 to
12.8 dB); the two that were confirmed reported 4.2 and 8.2 dB.

Random draws: one generator per tag (stream "detection/<tag id>", INTERFACES section 8), in time
order: the grid's phase first, then per segment (or cycle) a fixed number of draws whatever the
outcome, with any false report due before the segment's decision drawn just before it.
"""

from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import yaml

TABLES_ENV = "UAVRT_DETECTION_TABLES"
MODELS = ("uavrt_detection", "pulse_detector")
PULSES_PER_SEGMENT = 3  # uavrt_detection's K at every measured setting (settings.yaml, detector_settings.K)


class DetectionError(ValueError):
    """A detector or setting the model has no measurement for. The message lists what there is."""


def tables_dir() -> Path:
    """Task w4-2's tables: $UAVRT_DETECTION_TABLES, else validation/detection/ in this checkout."""
    env = os.environ.get(TABLES_ENV)
    if env:
        return Path(env).expanduser()
    return Path(__file__).resolve().parents[2] / "validation" / "detection"


def _read_csv(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _num(v: str) -> float:
    return float(v) if v not in ("", None) else math.nan


def _column(rows: list[dict], key: str) -> np.ndarray:
    return np.array([_num(r.get(key, "")) for r in rows], dtype=float)


def lin_mean_db(levels_db) -> float:
    """10 log10 of the mean of 10^(x/10); -inf if every level is -inf (no signal at all)."""
    x = np.asarray(levels_db, dtype=float)
    with np.errstate(divide="ignore"):
        return float(10.0 * np.log10(np.mean(10.0 ** (x / 10.0))))


class _Interp:
    """One column of a table against P/N0, linear, clamped at the ends, NaN rows left out."""

    def __init__(self, x: np.ndarray, y: np.ndarray):
        ok = np.isfinite(x) & np.isfinite(y)
        self.x, self.y = x[ok], y[ok]
        if self.x.size == 0:
            raise DetectionError("empty table column")

    def __call__(self, v):
        return np.interp(v, self.x, self.y)


def _curve(x: np.ndarray, share: np.ndarray):
    """A share against P/N0, made nondecreasing, interpolated linearly, 0 below the table and 1
    above (w4-2's grouping.model_found_prob and pulse_detector's mixed-fold check do the same)."""
    order = np.argsort(x, kind="stable")
    x, y = x[order], np.maximum.accumulate(share[order])

    def f(level_db):
        return np.interp(level_db, x, y, left=0.0, right=1.0)

    return f


@dataclass(frozen=True)
class Setting:
    """One measured setting: validation/detection/<model>/<name>/."""

    model: str
    name: str
    folder: Path
    settings: dict

    @property
    def detector_settings(self) -> dict:
        return self.settings["detector_settings"]

    @property
    def settings_name(self) -> str:
        return self.settings["settings_name"]

    @property
    def fed_width_s(self) -> tuple[float, ...]:
        return tuple(float(w) for w in self.settings["fed"]["pulse_width_s"])


def settings_available(model: str, root: Path | None = None) -> list[str]:
    root = root or tables_dir()
    d = root / model
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.iterdir() if (p / "settings.yaml").is_file())


def load_setting(model: str, name: str, root: Path | None = None) -> Setting:
    root = root or tables_dir()
    if model not in MODELS:
        raise DetectionError(f"detector model {model!r}: the measured models are {list(MODELS)}")
    have = settings_available(model, root)
    if name not in have:
        raise DetectionError(f"detector setting {model}/{name!r} was not measured; {root / model} holds {have}")
    folder = root / model / name
    with open(folder / "settings.yaml") as f:
        settings = yaml.safe_load(f)
    return Setting(model, name, folder, settings)


# --- the measured inputs, read once per process ---------------------------------------------------


@lru_cache(maxsize=None)
def _runs(root: Path) -> tuple[dict, ...]:
    return tuple(_read_csv(root / "data" / "runs.csv"))


def _run_prefixes(root: Path, setting: Setting, kind: str) -> set[str]:
    """The run-id prefixes (such as "ca-") of w4-2's runs of one setting: same detector, settings
    name, fed offset and fed width; kind "const" (steady levels), "noise" or "uniform" (mixed)."""
    offsets = {float(o) for o in setting.settings["fed"]["offset_hz"]}
    widths = set(setting.fed_width_s)
    out = set()
    for r in _runs(root):
        if r["detector"] != setting.model or r["settings"] != setting.settings_name or not r["levels"].startswith(kind):
            continue
        if kind == "noise" or (float(r["offset_hz"]) in offsets and float(r["tp_fed_s"]) in widths):
            out.add(r["run_id"].split("-")[0] + "-")
    return out


@lru_cache(maxsize=None)
def _uavrt_tables(root: Path, model: str, name: str):
    """Found curves by mode, the segment step and the setting's group of pooled settings."""
    setting = load_setting(model, name, root)
    group = [s for s in (load_setting(model, n, root) for n in settings_available(model, root))
             if s.settings_name == setting.settings_name and s.fed_width_s == setting.fed_width_s]
    prefixes = set().union(*(_run_prefixes(root, s, "const") for s in group))
    found = [r for r in _read_csv(root / model / "grouping" / "found_by_level_and_mode.csv") if r["setting"] in prefixes]
    if not found:
        measured = sorted({s.name for s in (load_setting(model, n, root) for n in settings_available(model, root))
                           if _run_prefixes(root, s, "const") & {r["setting"] for r in
                                                                  _read_csv(root / model / "grouping" / "found_by_level_and_mode.csv")}})
        raise DetectionError(f"uavrt_detection/{name}: w4-2 measured how segments are found only for {measured} "
                             "(grouping/found_by_level_and_mode.csv); the group model needs that table")
    curves = {}
    for key, modes in (("D", {"D"}), ("T", {"C", "I", "T"})):
        sums: dict[float, list[int]] = {}
        for r in found:
            if r["mode"] in modes:
                s = sums.setdefault(float(r["pn0_dbhz"]), [0, 0])
                s[0] += int(r["segments"])
                s[1] += int(r["found"])
        x = np.array(sorted(sums), dtype=float)
        curves[key] = _curve(x, np.array([sums[v][1] / sums[v][0] for v in x]))
    mixed = _run_prefixes(root, setting, "uniform")
    mixed_names = {r["settings"] for r in _runs(root) if r["detector"] == model and r["levels"].startswith("uniform")}
    if setting.settings_name not in mixed_names or not mixed:
        raise DetectionError(f"uavrt_detection/{name}: the segment step was measured on {sorted(mixed_names)} "
                             "settings only (grouping/model_vs_mixed_summary.csv)")
    step = float(_read_csv(root / model / "grouping" / "model_vs_mixed_summary.csv")[0]["step_pulses"])
    return setting, curves, step, tuple(s.name for s in group)


@lru_cache(maxsize=None)
def confirmation_shares(root: Path | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The share of uavrt_detection's found segments after a found one that it confirmed, by the
    segment's level, at steady levels (INTERFACES section 13, decided 2026-12-18 after task w5-2):
    grouping/confirmation_steady.csv, counted from w4-2's Cumbria-setting runs
    (data/uavrt_segments.csv.gz, runs ca- and cb-): 612 of 630 below 26 dB-Hz, 3,415 of 3,417 from
    26 to 29, 7,983 of 7,985 from 29 up. Returns (upper bin edges, shares); the last edge is +inf.

    Not grouping/confirmation_rule.csv's pooled 0.9793: that comes from runs with every pulse's level
    drawn independently over a wide range, and with it the replay gave 8 double and 22 triple misses
    where Cumbria had 1 and 1 (w5-2 report, item 1). Never confirmed after a miss (0 of 534)."""
    root = Path(root or tables_dir())
    rows = _read_csv(root / "uavrt_detection" / "grouping" / "confirmation_steady.csv")
    edges = np.array([_num(r["level_to_db_hz"]) for r in rows], dtype=float)
    edges[~np.isfinite(edges)] = np.inf
    shares = np.array([int(r["confirmed"]) / int(r["found_after_found"]) for r in rows], dtype=float)
    if not (np.all(np.diff(edges) > 0) and np.isinf(edges[-1])):
        raise DetectionError(f"{root}/uavrt_detection/grouping/confirmation_steady.csv: bins must rise and end open")
    return edges, shares


def confirmation_share_at(level_db_hz: float, root: Path | None = None) -> float:
    """The steady confirmation share at a segment's level (linear mean of its pulses' P/N0)."""
    edges, shares = confirmation_shares(Path(root or tables_dir()))
    return float(shares[int(np.searchsorted(edges, level_db_hz, side="right"))])


@lru_cache(maxsize=None)
def _reported(root: Path, model: str, name: str) -> dict:
    rows = _read_csv(root / model / name / "reported.csv")
    x = _column(rows, "pn0_dbhz")
    out = {}
    for k in ("pn0_minus_snr_median_db", "noise_error_median_db", "noise_sd_db", "level_sd_db", "snr_sd_db",
              "pn0_minus_fold_snr_median_db", "fold_snr_sd_db"):
        y = _column(rows, k)
        out[k] = _Interp(x, y) if np.isfinite(y).any() else None
    return out


@lru_cache(maxsize=None)
def _false(root: Path, model: str, name: str) -> tuple[float, np.ndarray]:
    """Confirmed false reports per hour on noise alone, and the SNRs to draw them from."""
    setting = load_setting(model, name, root)
    what = "confirmed, sent" if setting.model == "uavrt_detection" else "confirmed (status 1)"
    rows = [r for r in _read_csv(root / "false_reports.csv")
            if r["detector"] == setting.model and r["what"] == what and r["setting"] in (setting.settings_name, setting.name)]
    if not rows:
        raise DetectionError(f"{setting.model}/{setting.name}: no false-report rate measured for its settings "
                             f"({setting.settings_name!r}) in false_reports.csv")
    rate = float(rows[0]["per_hour"])
    snrs = np.array([], dtype=float)
    if rate > 0:
        noise_runs = {r["run_id"] for r in _runs(root) if r["detector"] == setting.model
                      and r["settings"] == setting.settings_name and r["levels"].startswith("noise")}
        snrs = np.array([float(r["snr_db"]) for r in _read_csv(root / "data" / "uavrt_unmatched.csv")
                         if r["run_id"] in noise_runs and r["repeat"] == "0" and r["snr_db"] != ""], dtype=float)
        if snrs.size == 0:
            raise DetectionError(f"{setting.model}/{setting.name}: no noise-only detections to draw false SNRs from")
    return rate, snrs


@lru_cache(maxsize=None)
def _fold_curves(root: Path, model: str, name: str):
    rows = _read_csv(root / model / name / "curve.csv")
    x = _column(rows, "pn0_dbhz")
    return _curve(x, _column(rows, "share_reported")), _curve(x, _column(rows, "share_confirmed"))


# --- reports -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Report:
    """One thing the detector sends, or (logged False) one pulse's part in a pulse_detector fold.

    t_s: the report's time stamp on the run's axis (a pulse's start; a fold's start for
    pulse_detector). pulse_index: the tag's pulse it reports; None for a fold or a false report.
    snr_db, noise_dbm_per_hz: as reported. group_seq, group_ind, group_snr_db: the detector's group
    counter (1, 2, ... per tag), the pulse's place in its segment (1 to 3) and the group's SNR.
    predict_next_s: when the detector expects the next pulse. false: a false report on noise.
    logged: True for what the detector sends to the ground station (what goes in the pulse log).
    lost: set by the chain (chain.py, step 6) when the radio link lost it; a lost report is not in
    the pulse log.
    """

    tag_id: str
    t_s: float
    snr_db: float
    noise_dbm_per_hz: float
    group_seq: int
    group_ind: int
    group_snr_db: float
    predict_next_s: float
    pulse_index: int | None = None
    false: bool = False
    logged: bool = True
    lost: bool = False


class _Detector:
    """What both detectors share: the buffer of pulses and the false-report process."""

    def __init__(self, setting: Setting, root: Path, tag_id: str, interval_s: float, noise_dbm_per_hz: float,
                 gen: np.random.Generator, start_s: float):
        self.setting = setting
        self.tag_id = tag_id
        self.interval_s = float(interval_s)
        self.noise_dbm_per_hz = float(noise_dbm_per_hz)
        self.gen = gen
        self.rep = _reported(root, setting.model, setting.name)
        self.false_rate_per_h, self.false_snrs = _false(root, setting.model, setting.name)
        self.group_seq = 0
        self.false_count = 0
        self._buf: dict[int, tuple[float, float]] = {}  # index -> (start_s, P/N0 dB-Hz, -inf when absent)
        self._last_index = -1
        self._next_false_s = math.inf
        self._t_false = float(start_s)

    def _start_false(self) -> None:
        if self.false_rate_per_h > 0:
            self._next_false_s = self._t_false + float(self.gen.exponential(3600.0 / self.false_rate_per_h))

    def _falses_before(self, t_s: float) -> list[Report]:
        out = []
        while self._next_false_s < t_s:
            t = self._next_false_s
            snr = float(self.false_snrs[int(self.gen.integers(self.false_snrs.size))])
            z = float(self.gen.standard_normal())
            lo = float(self.rep["noise_error_median_db"].x[0])
            sd = self.rep["noise_sd_db"]
            noise = self.noise_dbm_per_hz + float(self.rep["noise_error_median_db"](lo)) + (float(sd(lo)) if sd else 0.0) * z
            self.group_seq += 1
            self.false_count += 1
            out.append(Report(self.tag_id, t, snr, noise, self.group_seq, 1, snr, t + self._predict_s(),
                              None, True, True))
            self._next_false_s = t + float(self.gen.exponential(3600.0 / self.false_rate_per_h))
        return out

    def _predict_s(self) -> float:
        return self.interval_s

    def add(self, index: int, start_s: float, pn0_dbhz: float) -> list[Report]:
        """One pulse of the tag, in index order with none left out: its start time and P/N0 (-inf
        for a pulse that was not simulated, or that carries no power). Returns what the detector
        sends because of it, which may be nothing until later pulses arrive."""
        if index != self._last_index + 1:
            raise ValueError(f"tag {self.tag_id}: pulse {index} after {self._last_index}; give every pulse, in order")
        self._last_index = index
        self._buf[index] = (float(start_s), float(pn0_dbhz))
        return self._decide_ready()

    def finish(self, end_s: float) -> list[Report]:
        """The end of the run: false reports up to end_s. Segments not yet complete are not decided."""
        return self._falses_before(float(end_s))

    def _decide_ready(self) -> list[Report]:  # pragma: no cover - overridden
        raise NotImplementedError


class UavrtGroupDetector(_Detector):
    """uavrt_detection's group model (module docstring)."""

    def __init__(self, setting: Setting, root: Path, tag_id: str, interval_s: float, noise_dbm_per_hz: float,
                 gen: np.random.Generator, start_s: float = 0.0, confirm_share: float | None = None):
        # The group tables first: a setting without them is the more useful error.
        _, self.curves, self.step_pulses, self.pooled = _uavrt_tables(root, setting.model, setting.name)
        # confirm_share: the share of found segments after a found one that are confirmed; None uses
        # the measured steady shares by level (confirmation_shares), a number holds it constant (1.0
        # gives w4-2's and w5-1's always-confirm rule).
        self.confirm_share = None if confirm_share is None else float(confirm_share)
        self._root = root
        super().__init__(setting, root, tag_id, interval_s, noise_dbm_per_hz, gen, start_s)
        ds = setting.detector_settings
        # The detector's guess at the next pulse: start + tip - tipu - tipj, as the Cumbria logs show
        # (validation/cumbria pulse log: predict_next - start = 1.425 s = 1.505 - 0.060 - 0.020).
        self._predict = self.interval_s - float(ds["tipu"]) - float(ds["tipj"])
        self.phase = float(gen.uniform(0.0, self.step_pulses))
        self._start_false()
        self._seg = 0
        self._prev_found = False
        self._reported_upto = -1
        self.segments = 0
        self.segments_found = 0

    def _predict_s(self) -> float:
        return self._predict

    def _first(self, k: int) -> int:
        return int(math.floor(self.phase + k * self.step_pulses))

    def _decide_ready(self) -> list[Report]:
        out: list[Report] = []
        while self._first(self._seg) + PULSES_PER_SEGMENT - 1 <= self._last_index:
            out += self._decide(self._first(self._seg))
            self._seg += 1
            for i in [i for i in self._buf if i < self._first(self._seg)]:
                del self._buf[i]
        return out

    def _decide(self, first: int) -> list[Report]:
        idx = range(first, first + PULSES_PER_SEGMENT)
        t = np.array([self._buf[i][0] for i in idx])
        pn0 = np.array([self._buf[i][1] for i in idx])
        out = self._falses_before(float(t[-1]))
        u = float(self.gen.random())
        z_noise = self.gen.standard_normal(PULSES_PER_SEGMENT)
        z_level = self.gen.standard_normal(PULSES_PER_SEGMENT)
        level = lin_mean_db(pn0)
        p = float(self.curves["T" if self._prev_found else "D"](level)) if np.isfinite(level) else 0.0
        found = u < p
        share = self.confirm_share if self.confirm_share is not None else (
            confirmation_share_at(level, self._root) if np.isfinite(level) else 1.0)
        confirmed = found and self._prev_found and u < p * share
        self._prev_found = found
        self.segments += 1
        self.segments_found += int(found)
        if not confirmed:
            return out
        self.group_seq += 1
        ok = np.isfinite(pn0)
        x = np.where(ok, pn0, 0.0)
        r = self.rep
        noise_err = r["noise_error_median_db"](x)
        noise_sd = r["noise_sd_db"](x) if r["noise_sd_db"] else 0.0
        noise = self.noise_dbm_per_hz + noise_err + noise_sd * z_noise
        level_rep = x + self.noise_dbm_per_hz - r["pn0_minus_snr_median_db"](x) + noise_err + r["level_sd_db"](x) * z_level
        snr = level_rep - noise
        group_snr = lin_mean_db(snr[ok]) if ok.any() else -math.inf
        for j, i in enumerate(idx):
            if i <= self._reported_upto or not ok[j]:
                continue
            out.append(Report(self.tag_id, float(t[j]), float(snr[j]), float(noise[j]), self.group_seq, j + 1,
                              float(group_snr), float(t[j]) + self._predict, i, False, True))
        self._reported_upto = max(self._reported_upto, first + PULSES_PER_SEGMENT - 1)
        return out


class PulseFoldDetector(_Detector):
    """pulse_detector.py's fold model (module docstring)."""

    def __init__(self, setting: Setting, root: Path, tag_id: str, interval_s: float, noise_dbm_per_hz: float,
                 gen: np.random.Generator, start_s: float = 0.0):
        super().__init__(setting, root, tag_id, interval_s, noise_dbm_per_hz, gen, start_s)
        self.k = int(setting.detector_settings["K"])
        self.p_reported, self.p_confirmed = _fold_curves(root, setting.model, setting.name)
        self.phase = float(gen.uniform(0.0, self.k))
        self._start_false()
        self._cycle = 0
        self.cycles = 0
        self.cycles_reported = 0

    def _range(self, c: int) -> range:
        a = math.ceil(self.phase + c * self.k)
        return range(a, math.ceil(self.phase + (c + 1) * self.k))

    def _decide_ready(self) -> list[Report]:
        out: list[Report] = []
        while self._range(self._cycle)[-1] <= self._last_index:
            out += self._decide(self._cycle)
            self._cycle += 1
            for i in [i for i in self._buf if i < self._range(self._cycle)[0]]:
                del self._buf[i]
        return out

    def _decide(self, c: int) -> list[Report]:
        idx = self._range(c)
        t = np.array([self._buf[i][0] for i in idx])
        pn0 = np.array([self._buf[i][1] for i in idx])
        # The cycle starts phase + c K intervals after pulse 0, so a fraction of an interval before its first pulse.
        t0 = float(t[0] - (idx[0] - (self.phase + c * self.k)) * self.interval_s)
        out = self._falses_before(float(t[-1]))
        u = float(self.gen.random())
        z = float(self.gen.standard_normal())
        z_fold = self.gen.standard_normal(len(idx))
        level = lin_mean_db(pn0)
        self.cycles += 1
        p_conf = float(self.p_confirmed(level)) if np.isfinite(level) else 0.0
        self.cycles_reported += int(np.isfinite(level) and u < float(self.p_reported(level)))
        if not u < p_conf:
            return out
        self.group_seq += 1
        r = self.rep
        noise = self.noise_dbm_per_hz + float(r["noise_error_median_db"](level))
        snr = level - float(r["pn0_minus_snr_median_db"](level)) + float(r["snr_sd_db"](level)) * z
        for j, i in enumerate(idx):
            if np.isfinite(pn0[j]):
                fold = pn0[j] - float(r["pn0_minus_fold_snr_median_db"](pn0[j])) + float(r["fold_snr_sd_db"](pn0[j])) * z_fold[j]
                out.append(Report(self.tag_id, float(t[j]), float(fold), noise, self.group_seq, j + 1, snr,
                                  float(t[j]) + self.interval_s, i, False, False))
        out.append(Report(self.tag_id, t0, snr, noise, self.group_seq, 1, snr, t0 + self.interval_s, None, False, True))
        return out


def detector_for(model: str, setting: str, tag_id: str, interval_s: float, noise_dbm_per_hz: float,
                 gen: np.random.Generator, start_s: float = 0.0, root: Path | None = None,
                 confirm_share: float | None = None) -> _Detector:
    """The detection model for one tag: model and setting as the scenario names them
    (receiver.detector, or the tag's detector_setting), the tag's true interval (the detector is
    configured with it, INTERFACES section 13), the noise density and the tag's "detection/<id>"
    generator. start_s is when the detector starts, for the false-report process. confirm_share
    (uavrt_detection only): None for the measured share, 1.0 for w4-2's always-confirm rule."""
    root = Path(root or tables_dir())
    s = load_setting(model, setting, root)
    if model == "uavrt_detection":
        return UavrtGroupDetector(s, root, tag_id, interval_s, noise_dbm_per_hz, gen, start_s, confirm_share)
    return PulseFoldDetector(s, root, tag_id, interval_s, noise_dbm_per_hz, gen, start_s)


def strong_signal_offset_db(model: str, setting: str, min_pn0_dbhz: float = 29.0, root: Path | None = None) -> float:
    """P/N0 minus reported SNR at strong signals: the median of `pn0_minus_snr_median_db` over the
    rows of reported.csv at or above min_pn0_dbhz (16.4 dB for uavrt_detection's Cumbria settings,
    flat from 29 dB-Hz; w4-2 report, item 1). It turns a signal density on the reported scale into a
    pulse power."""
    root = Path(root or tables_dir())
    load_setting(model, setting, root)
    rows = _read_csv(root / model / setting / "reported.csv")
    x, y = _column(rows, "pn0_dbhz"), _column(rows, "pn0_minus_snr_median_db")
    return float(np.median(y[(x >= min_pn0_dbhz) & np.isfinite(y)]))
