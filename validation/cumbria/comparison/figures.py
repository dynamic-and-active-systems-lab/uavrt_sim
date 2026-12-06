"""Figures for the Graythwaite comparison (task w2-2). Called by compare.py; needs matplotlib.

Colors: the three flights take the first three slots of a categorical palette validated for
color-vision deficiency with all pairs on screen at once (blue, orange, aqua). Identity is never
color alone: each figure also has a legend, and flagged pulses change marker shape.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

FLIGHT_COLORS = {"200ft": "#257de0", "300ft": "#f47230", "400ft": "#00b894"}
INK = "#191919"
INK_2 = "#666666"
GRID = "#e6e6e6"
EXCLUDED = "#b0b0b0"
# Diverging: blue (model too strong) through gray to red (model too weak).
DIVERGING = LinearSegmentedColormap.from_list("resid", ["#1f5fae", "#d9d9d9", "#c0362c"])

plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": INK_2, "axes.labelcolor": INK, "xtick.color": INK_2,
    "ytick.color": INK_2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "savefig.dpi": 110,
})


def _flight_short(fid: str) -> str:
    return fid.rsplit("-", 1)[-1]


def _scatter_by_flight(ax, x, y, flights, mask, flag=None, size=6):
    for fl, c in FLIGHT_COLORS.items():
        sel = mask & (flights == fl)
        if flag is not None:
            ax.scatter(x[sel & ~flag], y[sel & ~flag], s=size, color=c, lw=0, alpha=0.6, label=fl)
            if (sel & flag).any():
                ax.scatter(x[sel & flag], y[sel & flag], s=size * 4, facecolor="none", edgecolor=c, lw=0.9,
                           marker="D", label=f"{fl}, above -90 dBm")
        else:
            ax.scatter(x[sel], y[sel], s=size, color=c, lw=0, alpha=0.6, label=fl)


def _running_median(ax, x, y, mask, edges):
    xs, ys = [], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = mask & (x >= lo) & (x < hi) & np.isfinite(y)
        if sel.sum() >= 10:
            xs.append(0.5 * (lo + hi))
            ys.append(np.median(y[sel]))
    ax.plot(xs, ys, color=INK, lw=1.6, label="median")


def _residual_figure(path, what, run, pulses, fit_mask, flights):
    p = run.pred
    resid = run.residual_db
    dep = -p["elevation_at_drone_deg"]
    xs = [
        ("slant range (m)", p["slant_range_m"], np.arange(0, 800, 25)),
        ("depression angle at the drone (deg)", dep, np.arange(-5, 91, 5)),
        ("drone antenna above tag ground (m)", p["rx_height_above_tag_ground_m"], np.arange(-10, 140, 5)),
        ("ground distance (m)", p["ground_distance_m"], np.arange(0, 800, 25)),
    ]
    fig, axes = plt.subplots(2, 4, figsize=(13, 6), sharey=True)
    for row, t in enumerate(("A", "B")):
        sel = fit_mask & (pulses.tag == t) & np.isfinite(resid)
        for col, (label, x, edges) in enumerate(xs):
            ax = axes[row, col]
            if col == 3:
                ax.axvspan(250, 500, color="#f2f2f2", zorder=0, label="near-far blend")
            _scatter_by_flight(ax, x, resid, flights, sel, size=4)
            _running_median(ax, x, resid, sel, edges)
            ax.axhline(0, color=INK_2, lw=0.8)
            ax.set_xlabel(label)
            if col == 0:
                ax.set_ylabel(f"tag {t}: residual (dB)\nmeasured - predicted - offset")
    axes[0, 3].legend(loc="lower right", fontsize=7, markerscale=2)
    fig.suptitle(f"{what}. Positive: the receiver heard more than the model predicts.\n"
                 "Shaded: 250 to 500 m ground distance, where the baseline blends the two-ray and terrain models.",
                 color=INK, fontsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def make_all(folder, pulses, fit_mask, baseline, runs, pos_rows, bin_db, bench_dbm, angle_bins, scenario):
    flights = np.array([_flight_short(f) for f in pulses.flight_id])
    p = baseline.pred
    offset = np.array([baseline.offset_db[t] for t in pulses.tag])
    pred_meas = p["received_power_dbm"] + offset
    flag = (pred_meas + bin_db) > bench_dbm
    resid = baseline.residual_db
    meas = pulses.measured_dbm_per_hz

    # 1. Predicted against measured.
    fig, axes = plt.subplots(1, 2, figsize=(9, 4.4), sharex=False, sharey=False)
    for ax, t in zip(axes, ("A", "B")):
        sel = fit_mask & (pulses.tag == t) & np.isfinite(pred_meas)
        _scatter_by_flight(ax, pred_meas, meas, flights, sel, flag)
        ex = ~fit_mask & (pulses.tag == t) & np.isfinite(pred_meas)
        ax.scatter(pred_meas[ex], meas[ex], s=10, marker="x", color=EXCLUDED, lw=0.8, label="drone < 6 m up")
        lo = np.nanmin(np.r_[meas[sel], pred_meas[sel]]) - 2
        hi = np.nanmax(np.r_[meas[sel], pred_meas[sel]]) + 2
        ax.plot([lo, hi], [lo, hi], color=INK, lw=1, label="1:1")
        ax.set_xlim(lo, hi)
        ax.set_ylim(lo, hi)
        ax.set_aspect("equal")
        ax.set_title(f"Tag {t}: offset {baseline.offset_db[t]:+.1f} dB, MAD "
                     f"{np.median(np.abs(resid[sel] - np.median(resid[sel]))):.1f} dB", color=INK)
        ax.set_xlabel("predicted + offset (dBm/Hz)")
        ax.set_ylabel("measured signal density (dBm/Hz)")
    axes[1].legend(loc="upper left", fontsize=7, markerscale=1.5)
    fig.suptitle("Baseline prediction against measurement, every pulse", color=INK)
    fig.tight_layout()
    fig.savefig(folder / "predicted_vs_measured.png")
    plt.close(fig)

    # 2. Residuals against geometry, for the baseline and for the two-ray model alone.
    dep = -p["elevation_at_drone_deg"]
    for run, fname, what in ((baseline, "residuals_vs_geometry.png", "Baseline residuals"),
                             (next(r for r in runs if r.name == "extra_near_only"), "residuals_two_ray_alone.png",
                              "Residuals with the two-ray model alone (extra diagnostic)")):
        _residual_figure(folder / fname, what, run, pulses, fit_mask, flights)

    # 3. Offsets by angle, and tag B minus tag A for every variant.
    centers = [0.5 * (a + b) for a, b in zip(angle_bins[:-1], angle_bins[1:])]
    import compare  # noqa: PLC0415

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.2))
    ax = axes[0]
    for t, c, mk in (("A", "#257de0", "o"), ("B", "#f47230", "s")):
        sel = fit_mask & (pulses.tag == t)
        bins = compare.angle_bin_offsets(dep[sel], meas[sel], p["received_power_dbm"][sel], angle_bins)
        ok = [b for b, x in zip(bins, centers) if b["n"] >= 10]
        cx = [x for b, x in zip(bins, centers) if b["n"] >= 10]
        ax.errorbar(cx, [b["offset_db"] for b in ok], yerr=[b["se_db"] for b in ok], color=c, marker=mk,
                    ms=6, lw=1.6, capsize=3, label=f"tag {t}")
        ax.axhline(baseline.offset_db[t], color=c, lw=0.8, ls=":")
        near = next(r for r in runs if r.name == "extra_near_only")
        nb = compare.angle_bin_offsets(-near.pred["elevation_at_drone_deg"][sel], meas[sel],
                                       near.pred["received_power_dbm"][sel], angle_bins)
        ok = [b for b in nb if b["n"] >= 10]
        ax.errorbar(cx, [b["offset_db"] for b in ok], yerr=[b["se_db"] for b in ok], color=c, marker=mk,
                    mfc="none", ms=6, lw=1.0, ls="--", capsize=3, label=f"tag {t}, two-ray alone")
    ax.set_xlabel("depression angle at the drone (deg), bin centers")
    ax.set_ylabel("offset fitted in the bin (dB)")
    ax.set_title("Offset per angle bin (dotted: baseline's one offset per tag)", color=INK, fontsize=9)
    ax.legend(fontsize=8)
    ax = axes[1]
    for run in runs:
        rows = compare.b_minus_a_by_angle(run, pulses, fit_mask)
        ok = [r for r in rows if r["n_A"] >= 10 and r["n_B"] >= 10]
        cx = [0.5 * (r["bin_lo_deg"] + r["bin_hi_deg"]) for r in ok]
        y = [r["B_minus_A_db"] for r in ok]
        if run.name == "baseline":
            ax.errorbar(cx, y, yerr=[r["se_B_minus_A_db"] for r in ok], color=INK, lw=2, marker="o", ms=5,
                        capsize=3, zorder=5, label="baseline model")
        elif run.name == "extra_near_only":
            ax.errorbar(cx, y, yerr=[r["se_B_minus_A_db"] for r in ok], color="#6a4ce2", lw=1.6, ls="-",
                        marker="s", ms=4, capsize=3, zorder=4, label="two-ray alone (extra diagnostic)")
        else:
            ax.plot(cx, y, color=EXCLUDED, lw=1, zorder=2,
                    label="other variants" if run.name == "glo30_only" else None)
    # The same difference with no model at all: medians of measured signal only.
    raw = []
    for lo, hi in zip(angle_bins[:-1], angle_bins[1:]):
        med = {}
        for t in ("A", "B"):
            sel = fit_mask & (pulses.tag == t) & (dep >= lo) & (dep < hi)
            med[t] = np.median(meas[sel]) if sel.sum() >= 10 else np.nan
        raw.append(med["B"] - med["A"])
    ax.plot(centers, raw, color="#00b894", lw=1.4, ls="--", marker="^", ms=5, label="measured medians only (no model)")
    ax.set_xlabel("depression angle at the drone (deg), bin centers")
    ax.set_ylabel("tag B offset - tag A offset (dB)")
    ax.set_title("Tag B's advantage over tag A, by angle", color=INK, fontsize=9)
    ax.set_xlim(0, 85)
    ax.legend(fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(folder / "offset_by_angle.png")
    plt.close(fig)

    # 4. Measured and predicted along each flight.
    t_s = pulses.utc_unix_s
    fig, axes = plt.subplots(3, 2, figsize=(12, 8.5), sharey="col")
    for row, fl in enumerate(FLIGHT_COLORS):
        for col, t in enumerate(("A", "B")):
            ax = axes[row, col]
            sel = (flights == fl) & (pulses.tag == t)
            t0 = t_s[flights == fl].min()
            x = (t_s - t0) / 60.0
            ax.scatter(x[sel], meas[sel], s=4, color=FLIGHT_COLORS[fl], lw=0, label="measured")
            ax.plot(x[sel], pred_meas[sel], color=INK, lw=0.8, label="predicted + offset")
            ex = sel & ~fit_mask
            ax.scatter(x[ex], meas[ex], s=10, marker="x", color=EXCLUDED, lw=0.8, label="drone < 6 m up")
            ax.set_title(f"{fl}, tag {t}", color=INK, fontsize=9)
            if row == 2:
                ax.set_xlabel("minutes from the first pulse")
            if col == 0:
                ax.set_ylabel("dBm/Hz")
    axes[0, 1].legend(fontsize=7, loc="lower right", markerscale=2)
    fig.suptitle("Measured and predicted signal along each flight (baseline)", color=INK)
    fig.tight_layout()
    fig.savefig(folder / "along_track.png")
    plt.close(fig)

    # 5. Residuals in plan view.
    from uavrt_sim.models import geometry  # noqa: PLC0415

    ref = scenario.site.reference
    origin = type(ref)(ref.lat_deg, ref.lon_deg, 0.0)
    e, n, _ = geometry.geodetic_to_enu(pulses.lat_deg, pulses.lon_deg, np.zeros(len(pulses)), origin)
    fig, axes = plt.subplots(1, 2, figsize=(11, 5), sharex=True, sharey=True)
    for ax, t in zip(axes, ("A", "B")):
        sel = fit_mask & (pulses.tag == t) & np.isfinite(resid)
        sc = ax.scatter(e[sel], n[sel], c=resid[sel], cmap=DIVERGING, vmin=-20, vmax=20, s=6, lw=0)
        for tag in scenario.tags:
            te, tn, _ = geometry.geodetic_to_enu(tag.position.lat_deg, tag.position.lon_deg, 0.0, origin)
            ax.scatter([te], [tn], marker="*", s=160 if tag.id == t else 60, color=INK if tag.id == t else INK_2,
                       zorder=5)
            ax.annotate(f"tag {tag.id}", (float(te), float(tn)), xytext=(6, -10), textcoords="offset points",
                        fontsize=8, color=INK)
        ax.scatter([0], [0], marker="^", s=50, color=INK_2)
        ax.annotate("take-off", (0, 0), xytext=(6, 4), textcoords="offset points", fontsize=8, color=INK_2)
        ax.set_aspect("equal")
        ax.set_title(f"Tag {t}: residual at each pulse, all three flights", color=INK)
        ax.set_xlabel("east of take-off (m)")
    axes[0].set_ylabel("north of take-off (m)")
    cb = fig.colorbar(sc, ax=axes, shrink=0.8)
    cb.set_label("residual (dB): red, heard more than predicted")
    fig.savefig(folder / "residual_map.png", bbox_inches="tight")
    plt.close(fig)

    # 6. Tag-position search.
    if pos_rows:
        fig, axes = plt.subplots(2, 2, figsize=(9, 8.4))
        for ax, (t, suffix) in zip(axes.flat, (("A", ""), ("B", ""), ("A", "_close"), ("B", "_close"))):
            rows = [r for r in pos_rows if r["tag"] == t]
            ee = np.array([r["east_m"] for r in rows])
            nn = np.array([r["north_m"] for r in rows])
            mad = np.array([r[f"mad{suffix}_db"] for r in rows])
            # One fixed 3 dB color span from each panel's best value, so a small change looks small.
            lo = float(np.nanmin(mad))
            sc = ax.scatter(ee, nn, c=mad, cmap="Blues_r", vmin=lo, vmax=lo + 3.0, s=170, marker="s", lw=0)
            for x, y, v in zip(ee, nn, mad):
                ax.text(x, y, f"{v:.1f}", ha="center", va="center", fontsize=5.5,
                        color="white" if v < lo + 1.2 else INK)
            ax.scatter([0], [0], marker="+", s=200, color="#c0362c", lw=1.5)
            ax.set_aspect("equal")
            which = "pulses within 150 m" if suffix else "all pulses"
            ax.set_title(f"Tag {t}, {which}: residual MAD (dB)\n(color spans 3 dB from the best)", color=INK,
                         fontsize=9)
            ax.set_xlabel("move east (m)")
            ax.set_ylabel("move north (m)")
            ax.grid(False)
        fig.tight_layout()
        fig.savefig(folder / "position_search.png")
        plt.close(fig)

    # 7. Spread by variant.
    names = [r.name for r in runs]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    width = 0.38
    for k, (t, c) in enumerate((("A", "#257de0"), ("B", "#f47230"))):
        vals = []
        for run in runs:
            sel = fit_mask & (pulses.tag == t)
            r = run.residual_db[sel]
            r = r[np.isfinite(r)]
            vals.append(np.percentile(r, 90) - np.percentile(r, 10))
        xpos = np.arange(len(names)) + (k - 0.5) * width
        ax.bar(xpos, vals, width=width - 0.04, color=c, label=f"tag {t}")
        for x, v in zip(xpos, vals):
            ax.text(x, v + 0.3, f"{v:.1f}", ha="center", fontsize=6.5, color=INK)
    ax.set_xticks(np.arange(len(names)))
    ax.set_xticklabels(names, rotation=25, ha="right")
    ax.set_ylabel("10th to 90th percentile\nof residuals (dB)")
    ax.set_title("Residual spread by variant (lower is better)", color=INK)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(folder / "variant_spread.png")
    plt.close(fig)
