"""Figures for the fading fit (task w4-1). Re-created by every run of fit_fading.py, not compared by
--check (PNG bytes depend on the matplotlib version and fonts)."""

from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import fading_stats as fst  # noqa: E402

# The validation report's inks and its first three categorical slots (build_report.py), which pass
# the color-vision checks of the dataviz reference palette.
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
MEASURED = "#3d3d3d"
SIM = "#257de0"
SECOND = "#f47230"
THIRD = "#00b894"

plt.rcParams.update({
    "font.size": 8.5, "font.family": "DejaVu Sans", "axes.edgecolor": INK_2, "axes.labelcolor": INK,
    "xtick.color": INK_2, "ytick.color": INK_2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "axes.titlesize": 9,
    "axes.titleweight": "bold", "axes.titlecolor": INK, "figure.dpi": 100, "savefig.dpi": 160, "axes.axisbelow": True,
})

K_NEG, K_POS = -12.0, 38.0  # where -inf and +inf are drawn on a K axis


def kpos(k):
    return K_NEG if k == -math.inf else K_POS if k == math.inf else k


def k_axis(ax, which="x"):
    ticks = [K_NEG, 0, 10, 20, 30, K_POS]
    labels = ["Rayleigh", "0", "10", "20", "30", "none"]
    (ax.set_xticks if which == "x" else ax.set_yticks)(ticks)
    (ax.set_xticklabels if which == "x" else ax.set_yticklabels)(labels)


def _rows(R, set_name, group="pooled"):
    return {r["statistic"]: r for r in R["stat_rows"] if r["set"] == set_name and r["group"] == group}


def _lag_mid():
    e = fst.LAG_EDGES_M
    return np.array([0.5 if e[i] == 0 else math.sqrt(e[i] * e[i + 1]) for i in range(fst.N_LAGS)])


def fig_detection(path, R):
    xs, iso = R["iso"]
    rows = [r for r in R["det_rows"] if r["group"] == "pooled"]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    x = np.array([(r["psnr_lo_db"] + r["psnr_hi_db"]) / 2 for r in rows])
    y = np.array([r["share_heard"] for r in rows])
    n = np.array([r["expected"] for r in rows])
    ax.scatter(x, y, s=10 + 40 * np.sqrt(n / n.max()), color=MEASURED, zorder=3, label="share heard, 2 dB bins (area: pulses)")
    ax.step(xs, iso, where="post", color=SIM, lw=2, label="isotonic fit")
    L = R["level"]
    ax.axvline(L, color=SECOND, lw=1.5, ls=(0, (4, 2)))
    ax.text(L + 0.8, 0.12, f"level {L:.1f} dB", color=INK)
    ax.set_xlabel("predicted SNR (dB): predicted power + offset - the flight's median noise")
    ax.set_ylabel("share of pulses heard")
    ax.set_ylim(-0.03, 1.05)
    ax.set_title("Pulses heard against predicted SNR, Graythwaite", loc="left")
    ax.legend(loc="center right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_fit(path, R):
    main, pairs = R["main"], R["fs_pairs"]
    rows, rows_all = _rows(R, main.name), _rows(R, pairs.name)
    fig, axes = plt.subplots(1, 2, figsize=(9.0, 3.4))
    ax = axes[0]
    q = np.array(fst.QUANTILES_PCT)
    m = np.array([rows[f"q{p:02d}"]["measured"] for p in q])
    mu = np.array([rows[f"q{p:02d}"]["simulated_mean"] for p in q])
    sd = np.array([rows[f"q{p:02d}"]["simulated_sd"] for p in q])
    ax.fill_between(q, mu - sd, mu + sd, color=SIM, alpha=0.25, lw=0, label="simulated, seed-to-seed ±1 sd")
    ax.plot(q, mu, color=SIM, lw=2, label="simulated, mean over seeds")
    ax.scatter(q, m, color=MEASURED, s=18, zorder=3, label="measured")
    b = rows["below10"]
    ax.text(0.98, 0.04, f"more than 10 dB below the median:\nmeasured {b['measured']:.1%}, simulated {b['simulated_mean']:.1%}",
            transform=ax.transAxes, ha="right", va="bottom", color=INK)
    ax.set_xlabel("quantile (%)")
    ax.set_ylabel("residual (dB)")
    ax.set_title("Distribution of the residual, both tags", loc="left")
    ax.legend(loc="upper left")
    ax = axes[1]
    x = _lag_mid()
    names = [f"gamma_{fst.LAG_EDGES_M[i]:g}_{fst.LAG_EDGES_M[i + 1]:g}" for i in range(fst.N_LAGS)]
    mu = np.array([rows[n]["simulated_mean"] for n in names])
    sd = np.array([rows[n]["simulated_sd"] for n in names])
    ax.fill_between(x, mu - sd, mu + sd, color=SIM, alpha=0.25, lw=0)
    ax.plot(x, mu, color=SIM, lw=2, label="simulated (pairs < 5 m apart in height)")
    ax.scatter(x, [rows[n]["measured"] for n in names], color=MEASURED, s=18, zorder=3, label="measured, same pairs")
    ax.scatter(x, [rows_all[n]["measured"] for n in names], facecolor="white", edgecolor=INK_2, s=18, zorder=3,
               label="measured, all pairs")
    an = R["analytic"][0]
    ax.plot(x, an, color=SECOND, lw=1.5, ls=(0, (4, 2)), label="shadowing alone (rf_prop's covariance)")
    ax.set_xscale("log")
    ax.set_xticks([0.5, 1, 2, 5, 10, 20, 40, 80, 160])
    ax.set_xticklabels(["0-1", "1", "2", "5", "10", "20", "40", "80", "160"])
    ax.set_xlabel("horizontal separation of the two pulses (m)")
    ax.set_ylabel("semivariogram (dB²)")
    ax.set_ylim(0, None)
    ax.set_title("Semivariogram, both tags", loc="left")
    ax.legend(loc="lower right", fontsize=7.5)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def fig_surface(path, R):
    fit = R["fit"]
    keys, D = fit.distances(fit.fs.measured, fit.sd)
    coarse = set(fit.coarse)
    pts = np.array([[kpos(k[0]), k[1], k[2], d] for k, d in zip(keys, D) if k in coarse])
    best = R["best"]
    fig, axes = plt.subplots(2, 3, figsize=(10.0, 6.0))
    labels = ("K-factor (dB)", "shadowing sigma (dB)", "correlation distance (m)")
    for j in range(3):
        ax = axes[0, j]
        vals = np.unique(pts[:, j])
        prof = [pts[pts[:, j] == v, 3].min() for v in vals]
        ax.plot(vals, prof, color=SIM, lw=2, marker="o", ms=4)
        ax.axvline(kpos(best[0]) if j == 0 else best[j], color=SECOND, lw=1.2, ls=(0, (4, 2)))
        ax.set_xlabel(labels[j])
        ax.set_ylabel("smallest distance")
        if j == 0:
            k_axis(ax)
        if j == 2:
            ax.set_xscale("log")
    axes[0, 0].set_title("Smallest distance at each value (coarse grid)", loc="left")
    combos = ((0, 1), (2, 1), (0, 2))
    vmin = pts[:, 3].min()
    for ax, (a, b) in zip(axes[1], combos):
        va, vb = np.unique(pts[:, a]), np.unique(pts[:, b])
        Z = np.full((len(vb), len(va)), np.nan)
        for i, x in enumerate(va):
            for k, y in enumerate(vb):
                s = (pts[:, a] == x) & (pts[:, b] == y)
                Z[k, i] = pts[s, 3].min() - vmin
        im = ax.pcolormesh(np.arange(len(va) + 1) - 0.5, np.arange(len(vb) + 1) - 0.5, np.log10(1 + Z),
                           cmap="Blues_r", shading="flat")
        ax.set_xticks(range(len(va)))
        ax.set_yticks(range(len(vb)))
        fmt = lambda v, ax_i: ("Ray" if v == K_NEG else "none" if v == K_POS else f"{v:g}") if ax_i == 0 else f"{v:g}"  # noqa: E731
        ax.set_xticklabels([fmt(v, a) for v in va], rotation=90, fontsize=6.5)
        ax.set_yticklabels([fmt(v, b) for v in vb], fontsize=6.5)
        ax.set_xlabel(labels[a])
        ax.set_ylabel(labels[b])
        ax.grid(False)
        bx = list(va).index(min(va, key=lambda v: abs(v - (kpos(best[a]) if a == 0 else best[a]))))
        by = list(vb).index(min(vb, key=lambda v: abs(v - (kpos(best[b]) if b == 0 else best[b]))))
        ax.scatter([bx], [by], marker="x", color=SECOND, s=30)
    axes[1, 0].set_title("Distance above the minimum, the third value at its best", loc="left")
    fig.subplots_adjust(left=0.07, right=0.88, top=0.94, bottom=0.12, hspace=0.55, wspace=0.38)
    cax = fig.add_axes([0.905, 0.12, 0.015, 0.31])
    cb = fig.colorbar(im, cax=cax)
    cb.set_label("log10(1 + distance above the minimum)")
    fig.savefig(path)
    plt.close(fig)


def fig_heldout(path, R):
    sets = [(name, fs) for (name, cut), fs in R["held"].items() if cut == "above level"]
    fig, axes = plt.subplots(1, len(sets), figsize=(2.6 * len(sets), 3.0), sharey=True)
    q = np.array(fst.QUANTILES_PCT)
    for ax, (name, fs) in zip(axes, sets):
        rows = _rows(R, fs.name)
        m = np.array([rows[f"q{p:02d}"]["measured"] for p in q])
        mu = np.array([rows[f"q{p:02d}"]["simulated_mean"] for p in q])
        sd = np.array([rows[f"q{p:02d}"]["simulated_sd"] for p in q])
        ax.fill_between(q, mu - sd, mu + sd, color=SIM, alpha=0.25, lw=0)
        ax.plot(q, mu, color=SIM, lw=2, label="simulated")
        ax.scatter(q, m, color=MEASURED, s=14, zorder=3, label="measured")
        b = rows["below10"]
        ax.set_title(f"{name} ({rows['q50']['pulses']} pulses)", loc="left")
        ax.text(0.97, 0.04, f"r < -10 dB: {b['measured']:.0%} / {b['simulated_mean']:.0%}", transform=ax.transAxes,
                ha="right", color=INK, fontsize=7.5)
        ax.set_xlabel("quantile (%)")
    axes[0].set_ylabel("residual (dB)")
    axes[0].legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def write_all(folder, R):
    fig_detection(folder / "detection.png", R)
    fig_fit(folder / "fit.png", R)
    fig_surface(folder / "surface.png", R)
    fig_heldout(folder / "heldout.png", R)
