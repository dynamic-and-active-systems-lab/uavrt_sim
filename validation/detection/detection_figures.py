"""Figures for task w4-2 (re-drawn by every run of curves.py; not compared by --check, since PNG bytes
depend on the matplotlib version and fonts). Colours: the categorical palette of the dataviz
reference (slots in fixed order), on white."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

SLOT = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2"]
INK, INK2, GRID = "#191919", "#666666", "#e5e5e5"


def _axes(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel, color=INK)
    ax.set_ylabel(ylabel, color=INK)
    ax.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2)


def _curve(ax, cv, col, lo, hi, color, label, ls="-"):
    x = cv.pn0_dbhz.to_numpy(float)
    ax.fill_between(x, cv[lo].to_numpy(float) * 100, cv[hi].to_numpy(float) * 100, color=color, alpha=0.15, lw=0)
    ax.plot(x, cv[col].to_numpy(float) * 100, color=color, lw=2, ls=ls, label=label)


def draw(out, res, U, C):
    fig_dir = out / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    cvs = res["curves"]

    # 1. Detection curves.
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150, sharey=True)
    ax = axs[0]
    for i, (s, lab) in enumerate((("cumbria_tag_a", "Cumbria settings, tag A offset (-1809 Hz)"),
                                  ("cumbria_tag_b", "Cumbria settings, tag B offset (-398 Hz)"),
                                  ("cumbria_15ms_pulse", "Cumbria settings, 15 ms pulse fed"),
                                  ("bench_hf", "bench settings, HF+ (15 ms, pf 0.05)"),
                                  ("bench_mini", "bench settings, Mini"))):
        _curve(ax, cvs[("uavrt_detection", s)], "share_reported", "ci95_lo", "ci95_hi", SLOT[i], lab)
    bt = res["bench_field"]["bench"]
    for radio, mk, c in (("HF+", "o", SLOT[3]), ("Mini", "s", SLOT[4])):
        b = bt[bt.radio == radio]
        ax.scatter(b.pn0_dbhz, b.share_bench_of_50 * 100, marker=mk, s=40, facecolor="white", edgecolor=c, lw=2, zorder=5,
                   label=f"bench test 2026-11-27, {radio} (of ~50)")
    ax.set_xlim(18, 36)
    ax.set_title("uavrt_detection: pulses reported (confirmed)", color=INK, fontsize=10)
    _axes(ax, "P/N0, dB-Hz", "pulses reported, %")
    ax.legend(fontsize=7, frameon=False, loc="upper left")
    ax = axs[1]
    pc = cvs[("pulse_detector", "cumbria_tag")]
    _curve(ax, pc, "share_reported", "ci95_lo", "ci95_hi", SLOT[0], "reported (any status)")
    _curve(ax, pc, "share_confirmed", "conf_ci95_lo", "conf_ci95_hi", SLOT[1], "confirmed (status 1)")
    ax.set_xlim(10, 30)
    ax.set_title("pulse_detector.py, K 20, pf 0.05: folds reported", color=INK, fontsize=10)
    _axes(ax, "P/N0 of every pulse in the fold, dB-Hz", "")
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    fig.text(0.01, 0.01, "Simulated samples (white noise); shading: 95% intervals.", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(fig_dir / "curves.png")
    plt.close(fig)

    # 2. Reported SNR offset and level scatter.
    rp = res["reported"]
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    series = ((("uavrt_detection", "cumbria_tag_a"), "uavrt_detection, Cumbria A", "pn0_minus_snr_median_db", "level_sd_db"),
              (("uavrt_detection", "cumbria_tag_b"), "uavrt_detection, Cumbria B", "pn0_minus_snr_median_db", "level_sd_db"),
              (("uavrt_detection", "bench_hf"), "uavrt_detection, bench HF+ (15 ms)", "pn0_minus_snr_median_db", "level_sd_db"),
              (("pulse_detector", "cumbria_tag"), "pulse_detector.py, per pulse (fold SNR)", "pn0_minus_fold_snr_median_db", "fold_snr_sd_db"))
    for i, (k, lab, col, sd) in enumerate(series):
        r = rp[k]
        axs[0].plot(r.pn0_dbhz, r[col], color=SLOT[i], lw=2, marker="o", ms=3, label=lab)
        axs[1].plot(r.pn0_dbhz, r[sd], color=SLOT[i], lw=2, marker="o", ms=3, label=lab)
    _axes(axs[0], "P/N0, dB-Hz", "P/N0 minus reported SNR (median), dB")
    _axes(axs[1], "P/N0, dB-Hz", "s.d. of the reported level, dB")
    axs[1].axhline(1.70, color=INK2, lw=1, ls="--")
    axs[1].text(axs[1].get_xlim()[1], 1.74, "1.70 dB, hover scatter (w4-1)  ", ha="right", va="bottom", fontsize=7, color=INK2)
    axs[0].legend(fontsize=7, frameon=False)
    fig.text(0.01, 0.01, "Reported pulses only, so the weakest levels are biased upward by selection.", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(fig_dir / "reported.png")
    plt.close(fig)

    # 3. Grouping.
    g = res["grouping"]
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), dpi=150)
    nb = g["uavrt"]["neighbour"]
    bins = [b for b in sorted(set(nb.nb_bin)) if (nb[nb.nb_bin == b].pulses.sum() > 300)]
    for i, b in enumerate(bins[:5]):
        t = nb[(nb.nb_bin == b) & (nb.pulses >= 30)]
        axs[0].plot(t.own_bin + 1, t.share_reported * 100, color=SLOT[i], lw=2, marker="o", ms=4,
                    label=f"neighbours {b:.0f} to {b + 4:.0f} dB-Hz")
        axs[0].plot(t.own_bin + 1, t.model_share * 100, color=SLOT[i], lw=1, ls="--")
    _axes(axs[0], "the pulse's own P/N0, dB-Hz (2 dB bins)", "pulses reported, %")
    axs[0].set_title("uavrt_detection, mixed levels: measured (solid), group model (dashed)", color=INK, fontsize=9)
    axs[0].legend(fontsize=7, frameon=False)
    t = g["pydet"]["table"]
    t = t[t.folds >= 10]
    axs[1].plot(t.pn0_mean_lin_dbhz, t.share_reported * 100, color=SLOT[0], lw=2, marker="o", ms=4, label="mixed folds, reported")
    axs[1].plot(t.pn0_mean_lin_dbhz, t.model_reported * 100, color=SLOT[0], lw=1, ls="--", label="constant-level curve at that mean")
    axs[1].plot(t.pn0_mean_lin_dbhz, t.share_confirmed * 100, color=SLOT[1], lw=2, marker="o", ms=4, label="mixed folds, confirmed")
    axs[1].plot(t.pn0_mean_lin_dbhz, t.model_confirmed * 100, color=SLOT[1], lw=1, ls="--", label="constant-level curve, confirmed")
    _axes(axs[1], "mean (linear) P/N0 of the fold's 20 pulses, dB-Hz", "folds, %")
    axs[1].set_title("pulse_detector.py, mixed levels", color=INK, fontsize=9)
    axs[1].legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(fig_dir / "grouping.png")
    plt.close(fig)

    # 4. Field.
    f = res["bench_field"]["field"]
    p = f[(f.group == "pooled") & (f.expected >= 5)]
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    x = p.psnr_lo_db + 1
    ax.plot(x, p.share_heard * 100, color=INK, lw=2, marker="o", ms=4, label="measured, Cumbria 2025-11-21")
    ax.plot(x, p.per_pulse_model * 100, color=SLOT[0], lw=2, label="simulated curve, per pulse")
    ax.plot(x, p.group_model * 100, color=SLOT[1], lw=2, ls="--", label="simulated, group model")
    ff = res["bench_field"]["field_fit"]
    ax.plot(x, p.per_pulse_model_offset_fit * 100, color=SLOT[2], lw=1.5, ls=":",
            label=f"per pulse, offset fitted ({ff['offset_db']:+.1f} dB)")
    ax.plot(x, p.calibrated_model * 100, color=SLOT[3], lw=2, ls="-.", label="per pulse, level from each group's measured-vs-predicted line")
    _axes(ax, "predicted SNR (w4-1), dB, 2 dB bins", "pulses heard, %")
    ax.set_xlim(-12, 30)
    ax.legend(fontsize=7, frameon=False, loc="lower right")
    fig.text(0.01, 0.01, "Model: w4-1's fading (K 0 dB, 3.6 dB, 80 m) over 100 seeds plus the hover remainder.", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(fig_dir / "field.png")
    plt.close(fig)
