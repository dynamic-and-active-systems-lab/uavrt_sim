"""The replay's inputs: one pose table and one scenario per Cumbria flight (task w5-1, items 4 and 5).

Run from the repository root, with the Graythwaite lidar in the shared data folder:

    python validation/fast_replay/make_inputs.py           # write poses/, scenarios/, scenarios_two_ray/, inputs.csv
    python validation/fast_replay/make_inputs.py --check   # write into a temporary folder, compare

What it does, and the sources:

- **Pose tables** (`poses/<flight>.csv`), from validation/cumbria/tracks.csv, one row per second.
  time_s counts from the track's first row, which is `start_utc`. Heights follow the contract's gap 3:
  drone_amsl_m = the elevation model's ground at the flight's take-off point (flights.yaml,
  takeoff_point; sampled from the same Link the simulator uses) + 0.3 m (the GPS antenna on the
  landed drone, compare.GPS_ANTENNA_ON_LANDED_DRONE_M) + drone_above_takeoff_m. Attitude as logged.
  The four PX4 flights' tracks come from the PX4 log, from arming to the end of the log. The range
  line's comes from the positions logged with its confirmed pulses (all four detectors), interpolated
  to whole seconds by task w1-5; a row is kept only if a logged position lies within
  RANGE_LINE_MAX_SOURCE_GAP_S of it, and the table says max_gap_s = 2 x that, so the simulator
  interpolates across a hole between logged positions of at most 2 s and leaves longer ones out.
- **Pulse interval** per flight and tag, from the tag's own heard pulses in pulses.csv: the gaps
  between consecutive pulses, each divided by the median gap and rounded to a whole number of
  intervals k (gaps of more than 20 intervals left out); interval = sum of gaps / sum of k. The
  stamped interval is 1.505 s, or 1.000 s on the long-range flight, when the tags were in their
  mortality mode (validation/cumbria/README.md, "The tags changed their pulse interval"; notebook of
  2025-11-17: "1505 ms/pulse normal and 1000 ms/pulse"); interval_error_s is the difference.
- **Carrier**: frequency_offset_hz = the median of the tag's logged frequencies over all five
  flights minus its stamped frequency (tags.yaml). The detector's estimate is the true carrier
  (contract gap 11), so the median is the carrier to the hertz or so.
- **Transmit power**, one per tag: eirp_dbm = offset_db + strong_db. offset_db is
  compare.fit_offset_db (median of measured minus predicted) over the tag's heard pulses of the three
  surveys with the drone at least 6 m above take-off, predicted with this scenario at EIRP 0, as w4-1
  fitted it (fit_fading.py, Context: "over every heard pulse of its kind of flight with the drone at
  least 6 m up"). The measured value is a signal density on the detector's reported scale (SNR +
  noise density), so strong_db, P/N0 minus reported SNR at strong signals for the tag's detector
  setting (detection.strong_signal_offset_db: 16.4 dB), turns it into a pulse power: the simulated
  median reported level then equals the measured one on the surveys. The range line and the
  long-range flight are out of sample.
- **Noise floor** per flight: the median of noise_dbm_per_hz over the flight's heard pulses, both
  tags, in pulses.csv. That column is the logged noise_psd converted as the validation dataset and
  report do: 10 log10(noise_psd) - 59.81 dB (the Airspy Mini's bench calibration at gain 21,
  validation/cumbria/README.md, "Noise and signal level"). The per-tag medians are in inputs.csv too.
- Everything else as w4-1's median model: validation/cumbria/comparison/scenario.yaml with no
  clutter on the path and no cover (fading_data.scenario_for), w4-1's fading block
  (validation/cumbria/fading_fit/fading.yaml), level_jitter_db 1.4 (w4-2, item 4), 30 ms pulses,
  uavrt_detection with each tag's Cumbria setting.

- **The far-range bracket** (task w5-3), `scenarios_two_ray/<flight>.yaml`: the same scenarios with
  propagation.blend_start_m and blend_end_m at TWO_RAY_BLEND_M (50 and 60 km, beyond the site), so
  rf_prop uses two-ray alone, as INTERFACES section 13 ("Where the results can be trusted") says to
  bracket a far-range result. The transmit power is refitted the same way with two-ray alone
  (survey_offset_two_ray_db and eirp_two_ray_dbm in inputs.csv): the blend's P.1812 already acts on
  the surveys beyond 250 m, and two-ray alone moves the surveys' offset by about -1.3 dB (A) and
  -0.9 dB (B), so keeping the blend's power would put the bracket off on the surveys as well.

The script also checks the predictions against w4-1's (fading_fit/predictions.csv.gz, made with
rf_prop 0.2.0) at the same pulses, and prints the largest difference.
"""

from __future__ import annotations

import argparse
import csv
import filecmp
import gzip
import math
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
CUMBRIA = REPO / "validation" / "cumbria"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(CUMBRIA / "comparison"))

import compare  # noqa: E402  validation/cumbria/comparison/compare.py
from rf_prop import link  # noqa: E402
from rf_prop.types import Attitude  # noqa: E402
from uavrt_sim.fast import detection  # noqa: E402
from uavrt_sim.fast.drone import PoseTable, format_utc, write_pose_table  # noqa: E402
from uavrt_sim.models.scenario import load_scenario  # noqa: E402

RANGE_LINE_MAX_SOURCE_GAP_S = 1.0
# The far-range bracket's blend (task w5-3): beyond the site, so the far model is never used.
TWO_RAY_BLEND_M = (50000, 60000)
LEVEL_JITTER_DB = 1.4
PULSE_WIDTH_S = 0.030
STAMPED_INTERVAL_S = {"long_range": 1.000}  # every other flight: 1.505
SETTINGS = {"A": "cumbria_tag_a", "B": "cumbria_tag_b"}
SHORT = {"cumbria-2025-11-21-200ft": "200ft", "cumbria-2025-11-21-300ft": "300ft", "cumbria-2025-11-21-400ft": "400ft",
         "cumbria-2025-11-21-range-line": "range-line", "cumbria-2025-11-21-long-range": "long-range"}


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def measured_interval_s(t: np.ndarray) -> float:
    g = np.diff(np.sort(t))
    k = np.round(g / np.median(g))
    ok = (k >= 1) & (k <= 20)
    return float(g[ok].sum() / k[ok].sum())


def base_scenario_dict(tags_yaml: dict, fading: dict) -> dict:
    """The comparison's scenario as a dict, with the changes w4-1 made (no path clutter, no cover)."""
    sc = yaml.safe_load((CUMBRIA / "comparison" / "scenario.yaml").read_text())
    sc["propagation"]["path_clutter"] = False
    sc["fading"] = fading
    return sc


def scenario_text(flight: dict, tags: list[dict], noise: float, fading_comment: str, fading: dict, sc: dict,
                  two_ray: bool = False) -> str:
    """The scenario file for one flight, with comments giving each value's source. two_ray: the
    far-range bracket's (task w5-3): blend beyond the site, transmit power refitted with two-ray."""
    fid = flight["flight_id"]
    tp = flight["takeoff_point"]
    lines = [
        f"# Replay of {fid} (task w5-1, validation/fast_replay/make_inputs.py; do not edit by hand).",
        "# The two Cumbria test tags where they really were (validation/cumbria/tags.yaml), w4-1's median model",
        "# (validation/cumbria/comparison/scenario.yaml without path clutter or cover), w4-1's fading, w4-2's",
        "# detection model. Transmit power fitted per tag on the three surveys; noise floor from this flight's pulses.",
    ]
    if two_ray:
        lines += [
            "# The far-range bracket (task w5-3; INTERFACES section 13, \"Where the results can be trusted\"): the",
            f"# blend starts at {TWO_RAY_BLEND_M[0]} m, beyond the site, so rf_prop uses two-ray alone, and the transmit",
            "# power is refitted on the surveys with two-ray alone. Neither this nor the default blend is validated",
            "# beyond 500 m; the two bound the answer there.",
        ]
    lines += [
        f"name: cumbria-replay-{SHORT[fid]}{'-two-ray' if two_ray else ''}",
        "seed: 0                                # the replay runs seeds 0 to 49",
        "site: ../../../sites/cumbria-graythwaite/site.yaml",
        f"takeoff: {{lat_deg: {tp['lat_deg']}, lon_deg: {tp['lon_deg']}}}   # flights.yaml, takeoff_point",
        "tags:",
    ]
    for t in tags:
        lines += [
            f"  - id: {t['id']}",
            f"    lat_deg: {t['lat_deg']}              # tags.yaml",
            f"    lon_deg: {t['lon_deg']}",
            "    height_agl_m: 0.05                 # as the comparison's scenario (not measured)",
            f"    frequency_hz: {t['frequency_hz']}            # stamped; tags.yaml",
            (f"    eirp_dbm: {t['eirp_two_ray_dbm']:.2f}               # survey offset with two-ray alone "
             f"{t['offset_two_ray_db']:.2f} dB + {t['strong_db']:.2f} dB (inputs.csv)") if two_ray else
            f"    eirp_dbm: {t['eirp_dbm']:.2f}               # survey offset {t['offset_db']:.2f} dB + {t['strong_db']:.2f} dB (inputs.csv)",
            "    polarization: horizontal",
            "    polarization_loss_max_db: 0",
            f"    pulse: {{width_s: {PULSE_WIDTH_S}, frequency_offset_hz: {t['frequency_offset_hz']:.0f}, level_jitter_db: {LEVEL_JITTER_DB}}}",
            f"    timing: {{interval_s: {t['stamped_s']}, interval_error_s: {t['interval_error_s']:.5f}}}   # measured {t['interval_s']:.5f} s",
            f"    detector_setting: {SETTINGS[t['id']]}",
        ]
    rx = sc["receiver"]
    lines += [
        "receiver:",
        f"  type: {rx['type']}",
        f"  noise_floor_dbm_per_hz: {noise:.2f}   # median of this flight's heard pulses, both tags",
        f"  cable_loss_db: {rx['cable_loss_db']}",
        "  detector: {model: uavrt_detection, setting: cumbria_tag_a}",
        "  report_loss_fraction: 0.00165   # 8 of 4,861 detected pulses lost on the radio link (results/radio_drops.txt; task w5-2)",
        "  antenna:",
        f"    pattern: {rx['antenna']['pattern']}",
        f"    mount: {rx['antenna']['mount']}",
        f"    height_below_drone_m: {rx['antenna']['height_below_drone_m']}",
        "propagation:",
    ]
    for k, v in sc["propagation"].items():
        if two_ray and k in ("blend_start_m", "blend_end_m"):
            v = f"{TWO_RAY_BLEND_M[k == 'blend_end_m']}   # beyond the site: two-ray alone (the bracket; default {v})"
        lines.append(f"  {k}: {str(v).lower() if isinstance(v, bool) else v}")
    lines.append(fading_comment.rstrip())
    lines.append("fading:")
    for k, v in fading.items():
        lines.append(f"  {k}: {str(v).lower() if isinstance(v, bool) else v}")
    return "\n".join(lines) + "\n"


def build(out: Path) -> dict:
    flights = compare.load_flights(CUMBRIA / "flights.yaml")
    tags_yaml = {t["name"]: t for t in yaml.safe_load((CUMBRIA / "tags.yaml").read_text())["tags"]}
    fading_text = (CUMBRIA / "fading_fit" / "fading.yaml").read_text()
    fading = yaml.safe_load(fading_text)["fading"]
    fading_comment = "\n".join(x for x in fading_text.splitlines() if x.startswith("#"))
    sc0 = base_scenario_dict(tags_yaml, fading)
    pulses = read_csv(CUMBRIA / "pulses.csv")
    tracks = read_csv(CUMBRIA / "tracks.csv")

    # The median model at EIRP 0, one Link for every flight (the site and receiver are the same).
    tmp = Path(tempfile.mkdtemp())
    d0 = dict(sc0, site=str((CUMBRIA / "comparison" / sc0["site"]).resolve()))
    (tmp / "s.yaml").write_text(yaml.safe_dump(d0))
    sc_eirp0 = load_scenario(tmp / "s.yaml")
    sc_eirp0 = replace(sc_eirp0, transmitters=tuple(replace(t, cover=None) for t in sc_eirp0.tags))
    lk = link.Link(sc_eirp0)
    lk2 = link.Link(replace(sc_eirp0, propagation=replace(sc_eirp0.propagation, blend_start_m=float(TWO_RAY_BLEND_M[0]),
                                                                     blend_end_m=float(TWO_RAY_BLEND_M[1]))))
    tag_spec = {t.id: t for t in sc_eirp0.tags}
    ground = {fid: float(lk.dem.elevation_amsl_m(fl["takeoff_point"]["lat_deg"], fl["takeoff_point"]["lon_deg"]))
              for fid, fl in flights.items()}

    # Offsets on the surveys, and the check against w4-1's predictions.
    with gzip.open(CUMBRIA / "fading_fit" / "predictions.csv.gz", "rt", newline="") as f:
        w41 = {(r["flight_id"], r["tag"], round(float(r["utc_unix_s"]), 3)): float(r["power_dbm"])
               for r in csv.DictReader(f) if r["dataset"] == "cumbria" and r["heard"] == "1"}
    offsets, offsets2, strong, diffs = {}, {}, {}, []
    for tid in ("A", "B"):
        sel = [r for r in pulses if r["tag_name"] == tid and flights[r["flight_id"]].get("kind") == "survey"
               and float(r["drone_above_takeoff_m"]) >= compare.MIN_ABOVE_TAKEOFF_FOR_FIT_M]
        lat = np.array([float(r["drone_lat_deg"]) for r in sel])
        lon = np.array([float(r["drone_lon_deg"]) for r in sel])
        amsl = np.array([ground[r["flight_id"]] + compare.GPS_ANTENNA_ON_LANDED_DRONE_M + float(r["drone_above_takeoff_m"])
                         for r in sel])
        att = [Attitude(float(r["roll_deg"]), float(r["pitch_deg"]), float(r["yaw_deg"])) for r in sel]
        t = tag_spec[tid]
        pred = lk.received_power_batch(t, np.array([t.position.lat_deg]), np.array([t.position.lon_deg]),
                                       lat, lon, amsl, att).received_power_dbm[0]
        meas = np.array([float(r["snr_db"]) + float(r["noise_dbm_per_hz"]) for r in sel])
        offsets[tid] = compare.fit_offset_db(meas, pred)
        pred2 = lk2.received_power_batch(t, np.array([t.position.lat_deg]), np.array([t.position.lon_deg]),
                                         lat, lon, amsl, att).received_power_dbm[0]
        offsets2[tid] = compare.fit_offset_db(meas, pred2)
        strong[tid] = detection.strong_signal_offset_db("uavrt_detection", SETTINGS[tid])
        for r, p in zip(sel, pred):
            k = (r["flight_id"], tid, round(float(r["utc_unix_s"]), 3))
            if k in w41 and math.isfinite(p):
                diffs.append(abs(p - w41[k]))
    carrier_off = {tid: float(np.median([float(r["frequency_hz"]) for r in pulses if r["tag_name"] == tid]))
                   - float(tags_yaml[tid]["nominal_frequency_hz"]) for tid in ("A", "B")}

    (out / "poses").mkdir(parents=True, exist_ok=True)
    (out / "scenarios").mkdir(parents=True, exist_ok=True)
    (out / "scenarios_two_ray").mkdir(parents=True, exist_ok=True)
    rows = []
    for fid, fl in flights.items():
        kind = fl["kind"]
        fp = [r for r in pulses if r["flight_id"] == fid]
        noise = float(np.median([float(r["noise_dbm_per_hz"]) for r in fp]))
        tags = []
        for tid in ("A", "B"):
            tp = np.array([float(r["utc_unix_s"]) for r in fp if r["tag_name"] == tid])
            interval = measured_interval_s(tp)
            stamped = STAMPED_INTERVAL_S.get(kind, 1.505)
            ty = tags_yaml[tid]
            tags.append({"id": tid, "lat_deg": ty["position"]["lat_deg"], "lon_deg": ty["position"]["lon_deg"],
                         "frequency_hz": int(ty["nominal_frequency_hz"]), "offset_db": offsets[tid],
                         "strong_db": strong[tid], "eirp_dbm": round(offsets[tid] + strong[tid], 2),
                         "offset_two_ray_db": offsets2[tid], "eirp_two_ray_dbm": round(offsets2[tid] + strong[tid], 2),
                         "frequency_offset_hz": round(carrier_off[tid]), "interval_s": interval, "stamped_s": stamped,
                         "interval_error_s": round(interval - stamped, 5)})
            rows.append({"flight_id": fid, "tag": tid, "heard_pulses": len(tp), "interval_s": f"{interval:.5f}",
                         "stamped_interval_s": f"{stamped:.3f}", "frequency_offset_hz": f"{round(carrier_off[tid])}",
                         "survey_offset_db": f"{offsets[tid]:.3f}", "strong_signal_db": f"{strong[tid]:.3f}",
                         "eirp_dbm": f"{offsets[tid] + strong[tid]:.2f}",
                         "survey_offset_two_ray_db": f"{offsets2[tid]:.3f}",
                         "eirp_two_ray_dbm": f"{offsets2[tid] + strong[tid]:.2f}",
                         "noise_floor_dbm_per_hz": f"{noise:.2f}",
                         "tag_noise_median_dbm_per_hz": f"{np.median([float(r['noise_dbm_per_hz']) for r in fp if r['tag_name'] == tid]):.2f}",
                         "takeoff_ground_amsl_m": f"{ground[fid]:.2f}"})
        (out / "scenarios" / f"{SHORT[fid]}.yaml").write_text(scenario_text(fl, tags, noise, fading_comment, fading, sc0))
        (out / "scenarios_two_ray" / f"{SHORT[fid]}.yaml").write_text(
            scenario_text(fl, tags, noise, fading_comment, fading, sc0, two_ray=True))
        # The pose table.
        tr = [r for r in tracks if r["flight_id"] == fid and r["track_source"] != "none"]
        if kind == "range_line":
            n_all = len(tr)
            tr = [r for r in tr if float(r["source_gap_s"]) <= RANGE_LINE_MAX_SOURCE_GAP_S]
            dropped = n_all - len(tr)
        else:
            dropped = 0
        t = np.array([float(r["utc_unix_s"]) for r in tr])
        col = lambda k: np.array([float(r[k]) for r in tr])  # noqa: E731
        base = ground[fid] + compare.GPS_ANTENNA_ON_LANDED_DRONE_M
        comments = {"start_utc": format_utc(t[0]),
                    "source": (f"validation/cumbria/tracks.csv, {fid} ({tr[0]['track_source']}); heights: ground at "
                               f"take-off {ground[fid]:.2f} m (elevation model) + 0.3 m + drone_above_takeoff_m (gap 3)")}
        if kind == "range_line":
            comments["max_gap_s"] = 2 * RANGE_LINE_MAX_SOURCE_GAP_S
            comments["rows_left_out"] = dropped
        write_pose_table(out / "poses" / f"{SHORT[fid]}.csv",
                         PoseTable(comments, t - t[0], col("drone_lat_deg"), col("drone_lon_deg"),
                                   base + col("drone_above_takeoff_m"), col("roll_deg"), col("pitch_deg"), col("yaw_deg")))
    with open(out / "inputs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return {"w41_max_diff_db": max(diffs), "w41_matched": len(diffs), "offsets": offsets, "offsets_two_ray": offsets2,
            "strong": strong}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="build into a temporary folder and compare byte for byte")
    a = ap.parse_args(argv)
    if a.check:
        with tempfile.TemporaryDirectory() as d:
            info = build(Path(d))
            names = ["inputs.csv"] + [f"poses/{p.name}" for p in sorted((Path(d) / "poses").iterdir())] + \
                    [f"scenarios/{p.name}" for p in sorted((Path(d) / "scenarios").iterdir())] + \
                    [f"scenarios_two_ray/{p.name}" for p in sorted((Path(d) / "scenarios_two_ray").iterdir())]
            bad = [n for n in names if not filecmp.cmp(Path(d) / n, HERE / n, shallow=False)]
            print("differ:" if bad else f"all {len(names)} files match", *bad)
            ok = not bad
    else:
        info = build(HERE)
        ok = True
    print(f"survey offsets (dB): {info['offsets']}; with two-ray alone: {info['offsets_two_ray']}; "
          f"strong-signal P/N0 - SNR (dB): {info['strong']}")
    print(f"against w4-1's predictions at {info['w41_matched']} survey pulses: largest difference {info['w41_max_diff_db']:.2e} dB")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
