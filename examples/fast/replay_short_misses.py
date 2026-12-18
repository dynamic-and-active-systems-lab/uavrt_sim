"""Task w5-1's replay of the five Cumbria flights, run again with the two measured kinds of short
miss (task w5-2, item 1). Not an example of the interface: it lives here because task w5-2 may not
change validation/fast_replay/, whose replay.py it drives unchanged.

    python examples/fast/replay_short_misses.py [--workers 5]

It runs replay.py's flights, seeds (0 to 49), noise variants ("fitted", "noise-8.2") and tables with
three settings of the fast simulator, each into replay_short_misses/<setting>/results/ in
replay.py's own format, so each table can be compared line by line with
validation/fast_replay/results/ (task w5-1's, made before either change):

- `stepping-only`: w5-1's rules (every found segment after a found one confirmed, no reports lost),
  with the one change of this task that is not a rule: the chain is stepped once per pose-table row
  (run.simulate). Shows how much that alone moves the results.
- `contract`: INTERFACES section 13 as of 2026-12-18: confirmed with the measured share
  (grouping/confirmation_rule.csv, 4,350 / 4,442 = 0.9793) and each report lost with probability
  8 / 4,861 = 0.00165: the 8 pulses the drone confirmed that never reached the ground station
  (validation/fast_replay/results/radio_drops.txt) over the 4,853 compared pulses heard in the five
  flights (results/summary.txt, item 1) plus those 8. Only holes of 1 to 3 pulses were searched for
  drops, so this is a lower bound.
- `steady-share`: as `contract`, but with the share w4-2's steady-level runs show at 29 dB-Hz and
  above (7,983 of 7,985 found segments after a found one confirmed, counted by task w5-2 from
  validation/detection/data/uavrt_segments.csv.gz), to show what a level-steady share would give.

It also writes replay_short_misses/short_misses.txt: the real and simulated counts of missed runs of
1, 2, 3 and 4 to 6 pulses over all five flights and both tags (compared pulses, fitted noise floor),
simulated as the median and 5 to 95% range over 50 totals. replay.py runs seeds 0 to 49 on every
flight, and a seed draws the same random streams on every flight (the same report_link/<tag> draws,
for one), so one seed's five flights are not independent; total k (0 to 49) therefore adds flight
number f's (0 to 4) seed (k + 10 f) mod 50. And replay_short_misses/moved.txt: for each setting, how
far the pulses heard and the median reported SNR moved from task w5-1's results (fitted noise floor).
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "validation" / "fast_replay"))
import replay  # noqa: E402  validation/fast_replay/replay.py, unchanged

OUT = HERE / "replay_short_misses"
LOSS = 8 / (4853 + 8)
STEADY_SHARE = 7983 / 7985
SETTINGS = {
    "stepping-only": {"confirm_share": 1.0, "loss": 0.0},
    "contract": {"confirm_share": None, "loss": LOSS},
    "steady-share": {"confirm_share": STEADY_SHARE, "loss": LOSS},
}
ENV = "W52_REPLAY_SETTING"
MISS_LENGTHS = ("1-1", "2-2", "3-3", "4-6")


def simulate_flight(args):
    """replay.simulate_flight with this setting's confirmation share and report loss (a worker)."""
    flight, variant = args
    from rf_prop import link
    from uavrt_sim.fast.run import simulate

    cfg = SETTINGS[os.environ[ENV]]
    sc, drone, inp, base = replay.context(flight)
    rx = sc.receiver
    sc = replace(sc, receiver=replace(rx, noise_floor_dbm_per_hz=rx.noise_floor_dbm_per_hz + replay.VARIANTS[variant],
                                      report_loss_fraction=cfg["loss"]))
    lk = link.Link(sc)
    out = [replay.sim_stats(simulate(replace(sc, seed=seed), drone, link=lk, confirm_share=cfg["confirm_share"]), base)
           for seed in replay.SEEDS]
    return flight, variant, out


def build(name: str, workers: int):
    os.environ[ENV] = name
    jobs = [(f, v) for f in replay.FLIGHTS for v in replay.VARIANTS]
    t0 = time.time()
    sims = {}
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for fl, var, res in ex.map(simulate_flight, jobs):
            sims[(fl, var)] = res
    print(f"{name}: {len(jobs)} flight-variants x {len(replay.SEEDS)} seeds in {time.time() - t0:.0f} s")
    real = {}
    for fl in replay.FLIGHTS:
        sc, drone, inp, _ = replay.context(fl)
        real[fl] = replay.real_stats(fl, sc, drone, inp)
    tabs = replay.tables(real, sims)
    d = OUT / name / "results"
    d.mkdir(parents=True, exist_ok=True)
    for t, rows in tabs.items():
        replay.write_table(d / f"{t}.csv", rows)
    (d / "summary.txt").write_text(replay.summary_text(tabs, replay.read_csv(replay.HERE / "inputs.csv")))
    return real, sims


def short_miss_lines(real, results) -> list[str]:
    L = ["Missed runs of 1, 2, 3 and 4 to 6 pulses, all five flights and both tags, compared pulses, fitted noise",
         "floor. Real: the pulse logs. Simulated: median [5%, 95%] over 50 totals, each adding the five flights at different seeds.",
         "Written by examples/fast/replay_short_misses.py (task w5-2).", "",
         f"  {'':16s}" + "".join(f"{x + ' pulses':>20s}" for x in ("1", "2", "3", "4-6"))]
    r = [sum(real[fl][t][("missed", k)] for fl in replay.FLIGHTS for t in real[fl]) for k in MISS_LENGTHS]
    L.append(f"  {'real':16s}" + "".join(f"{v:>20d}" for v in r))
    n = len(replay.SEEDS)
    for name, sims in results.items():
        cells = []
        for k in MISS_LENGTHS:
            per_seed = np.array([sum(sims[(fl, "fitted")][(s + 10 * f) % n][t][("missed", k)]
                                     for f, fl in enumerate(replay.FLIGHTS) for t in sims[(fl, "fitted")][0])
                                 for s in range(n)])
            lo, med, hi = np.percentile(per_seed, [5, 50, 95])
            cells.append(f"{med:5.0f} [{lo:4.0f}, {hi:4.0f}]")
        L.append(f"  {name:16s}" + "".join(f"{c:>20s}" for c in cells))
    return L


def moved_lines() -> list[str]:
    """Pulses heard (median over seeds) and median reported SNR, w5-1's results against each setting's."""
    def table(folder, name, key, val):
        return {(r["flight"], r["tag"]): float(r[val]) for r in replay.read_csv(folder / f"{name}.csv")
                if r["variant"] == "fitted" and all(r[k] == v for k, v in key.items())}

    old = replay.HERE / "results"
    heard0 = table(old, "heard", {"group": "total"}, "sim_median")
    snr0 = table(old, "snr_quantiles", {"quantile": "p50"}, "sim_median")
    L = ["Pulses heard (median over seeds) and median reported SNR (median over seeds), fitted noise floor:",
         "task w5-1's results (validation/fast_replay/results/) and each setting's change from them.",
         "Written by examples/fast/replay_short_misses.py (task w5-2).", "",
         f"  {'flight, tag':16s}{'w5-1 heard':>11s}{'w5-1 SNR':>10s}" + "".join(f"{s + ' heard':>22s}{'SNR':>7s}" for s in SETTINGS)]
    for key in heard0:
        row = f"  {key[0] + ', ' + key[1]:16s}{heard0[key]:11.1f}{snr0[key]:10.2f}"
        for s in SETTINGS:
            d = OUT / s / "results"
            h = table(d, "heard", {"group": "total"}, "sim_median")[key]
            q = table(d, "snr_quantiles", {"quantile": "p50"}, "sim_median")[key]
            row += f"{h - heard0[key]:+22.1f}{q - snr0[key]:+7.2f}"
        L.append(row)
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args(argv)
    results = {}
    real = None
    for name in SETTINGS:
        real, results[name] = build(name, a.workers)
    (OUT / "short_misses.txt").write_text("\n".join(short_miss_lines(real, results)) + "\n")
    (OUT / "moved.txt").write_text("\n".join(moved_lines()) + "\n")
    print((OUT / "short_misses.txt").read_text())
    print((OUT / "moved.txt").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
