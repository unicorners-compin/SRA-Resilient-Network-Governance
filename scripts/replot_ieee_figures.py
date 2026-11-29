#!/usr/bin/env python3
"""Generate IEEE-compliant 1:1 physical-scale vector PDFs from frozen revision data."""

from __future__ import annotations

import json
import math
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
import networkx as nx
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from run_revision_campaign import run_control_plane_diagnostic  # noqa: E402


DATA_DIR = ROOT / "results" / "cncomm-revision"
SYNC_DIRS = [
    DATA_DIR,
    ROOT / "paper" / "sra_CC" / "figures",
    ROOT / "paper" / "sra_CC",
    ROOT / "paper",
]

# ccjnl.cls exact widths: single column ~3.31 in, double column ~6.89 in
IEEE_SINGLE_IN = 3.31
IEEE_DOUBLE_IN = 6.88


def configure_ieee_style() -> None:
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "Nimbus Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 8.0,
        "axes.titlesize": 8.5,
        "axes.titleweight": "bold",
        "axes.titlepad": 4.0,
        "axes.labelsize": 8.2,
        "axes.labelpad": 2.5,
        "xtick.labelsize": 7.4,
        "ytick.labelsize": 7.4,
        "legend.fontsize": 7.3,
        "legend.title_fontsize": 7.6,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": True,
        "axes.linewidth": 0.72,
        "grid.linewidth": 0.48,
        "grid.alpha": 0.35,
        "grid.linestyle": "--",
        "lines.linewidth": 1.45,
        "lines.markersize": 4.0,
    })


def ci95_series(std_s: pd.Series, cnt_s: pd.Series) -> np.ndarray:
    return 1.96 * std_s.fillna(0.0).to_numpy() / np.sqrt(np.maximum(cnt_s.to_numpy(), 1))


def sync_figure(src_pdf: Path) -> None:
    for d in SYNC_DIRS:
        if d.resolve() == src_pdf.parent.resolve():
            continue
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_pdf, d / src_pdf.name)


def audit_figure_geometry(fig: plt.Figure, name: str) -> None:
    """Verify via Text.get_window_extent that no visible text clips outside the canvas or collides."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_bbox = fig.bbox

    # Collect visible non-empty text artists grouped by owner
    text_items = []
    for ax in fig.axes:
        if not ax.get_visible():
            continue
        candidates = (
            [ax.title, ax.xaxis.label, ax.yaxis.label]
            + list(ax.get_xticklabels())
            + list(ax.get_yticklabels())
            + list(ax.texts)
        )
        for t in candidates:
            if not t.get_visible() or not t.get_text().strip():
                continue
            bb = t.get_window_extent(renderer=renderer)
            if bb.width <= 0 or bb.height <= 0:
                continue
            text_items.append((ax, t.get_text().strip().replace("\n", " "), bb))

    # Also check figure-level legends
    for leg in fig.legends:
        if not leg.get_visible():
            continue
        bb = leg.get_window_extent(renderer=renderer)
        text_items.append((None, "[fig-legend]", bb))

    clips = []
    overlaps = []
    for _, lbl, bb in text_items:
        if bb.x0 < fig_bbox.x0 - 1.5 or bb.x1 > fig_bbox.x1 + 1.5 or bb.y0 < fig_bbox.y0 - 1.5 or bb.y1 > fig_bbox.y1 + 1.5:
            clips.append((lbl, (round(bb.x0, 1), round(bb.y0, 1), round(bb.x1, 1), round(bb.y1, 1))))

    # Check pairwise overlap across distinct text elements (with 1px shrink tolerance)
    for i in range(len(text_items)):
        ax_i, lbl_i, bi = text_items[i]
        for j in range(i + 1, len(text_items)):
            ax_j, lbl_j, bj = text_items[j]
            # Compute intersection area
            ix0 = max(bi.x0, bj.x0)
            iy0 = max(bi.y0, bj.y0)
            ix1 = min(bi.x1, bj.x1)
            iy1 = min(bi.y1, bj.y1)
            if ix1 - ix0 > 2.0 and iy1 - iy0 > 2.0:
                overlaps.append((lbl_i, lbl_j, round(ix1 - ix0, 1), round(iy1 - iy0, 1)))

    print(
        f"[GEO] {name}: size=({fig.get_figwidth():.2f}x{fig.get_figheight():.2f} in), "
        f"clips={len(clips)}, overlaps={len(overlaps)}"
    )
    for c in clips[:5]:
        print(f"   CLIP: {c}")
    for ov in overlaps[:5]:
        print(f"   OVERLAP: {ov}")


def plot_fig6_lyapunov(out_pdf: Path, res_td1: dict, g: nx.Graph) -> None:
    """Single-column IEEE 1:1 Lyapunov Dissipation-Injection dynamics (Theorem 2)."""
    res = res_td1
    v_arr = np.array(res["v_trace"], dtype=float)
    sw_arr = np.array(res["switch_history"], dtype=int)
    trace = res["trace"]
    # Compute worst-case switching shock \bar{\Delta} = max ||q^{(k+1)} - q^{(k)}||_2
    nodes = sorted(g.nodes())
    max_shock = 0.0
    for idx in range(1, len(trace)):
        q_prev = np.array([trace[idx - 1]["q"][u] for u in nodes])
        q_curr = np.array([trace[idx]["q"][u] for u in nodes])
        shock = float(np.linalg.norm(q_curr - q_prev))
        if shock > max_shock:
            max_shock = shock
    v_lim = (max_shock ** 2) / (0.1 ** 2)

    iters = np.arange(len(v_arr))
    sw_idx = np.where(sw_arr == 1)[0]

    fig = plt.figure(figsize=(IEEE_SINGLE_IN, 3.12))
    gs = GridSpec(
        2, 1, figure=fig,
        left=0.185, right=0.975, top=0.925, bottom=0.125,
        hspace=0.44,
    )
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[1, 0])

    # Panel (a): Macroscopic log-scale decay & Theorem 2 bound
    ax_a.semilogy(iters, np.maximum(v_arr, 1e-6), color="#1f77b4", linewidth=1.25, label=r"$V(S^{(k)})$ (Empirical)")
    ax_a.scatter(sw_idx, np.maximum(v_arr[sw_idx], 1e-6), marker="^", s=11,
                 color="#d62728", edgecolor="#600000", linewidths=0.35, zorder=4, label="Path Switch")
    ax_a.axhline(v_lim, color="#222222", linestyle="--", linewidth=1.05,
                 label=rf"Bound $\bar{{\Delta}}^2/\alpha^2$ ({v_lim:.1f})")
    ax_a.set_xlim(-3, 203)
    ax_a.set_ylim(max(1e-4, float(np.min(v_arr[v_arr > 0])) * 0.4), v_lim * 3.2)
    ax_a.set_ylabel(r"$V(S^{(k)})$ (log)")
    ax_a.set_title("(a) Global Decay & Theoretical Bound", fontsize=8.3, pad=3.5)
    ax_a.legend(loc="upper right", frameon=True, framealpha=0.92, fontsize=6.7,
                borderpad=0.3, labelspacing=0.22, handlelength=1.7)
    ax_a.grid(True)

    # Panel (b): Local linear zoom (iterations 20-50)
    z_mask = (iters >= 20) & (iters <= 50)
    z_it = iters[z_mask]
    z_v = v_arr[z_mask]
    z_sw = sw_idx[(sw_idx >= 20) & (sw_idx <= 50)]
    ax_b.plot(z_it, z_v, color="#1f77b4", linewidth=1.25, marker="o", markersize=2.6, label=r"$V(S^{(k)})$")
    ax_b.scatter(z_sw, v_arr[z_sw], marker="^", s=18,
                 color="#d62728", edgecolor="#600000", linewidths=0.4, zorder=4, label="Switch Jump")
    ax_b.set_xlim(19.5, 50.5)
    ax_b.set_ylim(0.0, float(np.max(z_v)) * 1.18)
    ax_b.set_xlabel(r"Iteration ($k$)")
    ax_b.set_ylabel(r"$V(S^{(k)})$ (linear)")
    ax_b.set_title(r"(b) Local Drop-Jump Dynamics ($k = 20$–$50$)", fontsize=8.3, pad=3.5)
    ax_b.legend(loc="upper right", frameon=True, framealpha=0.92, fontsize=6.7,
                borderpad=0.3, labelspacing=0.22, handlelength=1.7)
    ax_b.grid(True)

    audit_figure_geometry(fig, out_pdf.name)
    fig.savefig(out_pdf)
    plt.close(fig)


def plot_fig7_dwell_cooling(out_pdf: Path, res_td1: dict, g: nx.Graph) -> None:
    """Single-column IEEE 1:1 Dwell-time cooling dynamics (Proposition 2 & Theorem 4)."""
    res_td5 = run_control_plane_diagnostic(
        g.copy(), variant="Full_SRA", alpha=0.1, beta_I=10.0,
        dwell_time=5, max_iters=200, seed=42,
    )
    v5 = np.array(res_td5["v_trace"], dtype=float)
    v1 = np.array(res_td1["v_trace"], dtype=float)
    k_win = np.arange(100, 200)

    fig = plt.figure(figsize=(IEEE_SINGLE_IN, 3.12))
    gs = GridSpec(
        2, 1, figure=fig,
        left=0.185, right=0.975, top=0.925, bottom=0.125,
        hspace=0.42,
    )
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[1, 0])

    # Panel (a): Stabilized SRA (T_d = 5)
    ax_a.plot(k_win, v5[100:200], color="#1e8449", linewidth=1.25, label=r"Stabilized SRA ($T_d=5$)")
    ax_a.set_xlim(99, 200)
    ax_a.set_ylim(max(0.0, float(np.min(v5[100:200])) * 0.85), float(np.max(v5[100:200])) * 1.18)
    ax_a.set_ylabel(r"$V(S)$ ($T_d=5$)")
    ax_a.set_title("(a) Stabilized SRA: Block-Wise Cooling", fontsize=8.3, pad=3.5)
    ax_a.legend(loc="upper right", frameon=True, framealpha=0.92, fontsize=6.8,
                borderpad=0.3, handlelength=1.7)
    ax_a.grid(True)

    # Panel (b): Base SRA (T_d = 1)
    ax_b.plot(k_win, v1[100:200], color="#2980b9", linewidth=1.2, label=r"Base SRA ($T_d=1$)")
    ax_b.set_xlim(99, 200)
    ax_b.set_ylim(0.0, float(np.max(v1[100:200])) * 1.22)
    ax_b.set_xlabel(r"Iteration ($k$)")
    ax_b.set_ylabel(r"$V(S)$ ($T_d=1$)")
    ax_b.set_title("(b) Base SRA: High-Frequency Chattering", fontsize=8.3, pad=3.5)
    ax_b.legend(loc="upper right", frameon=True, framealpha=0.92, fontsize=6.8,
                borderpad=0.3, handlelength=1.7)
    ax_b.grid(True)

    audit_figure_geometry(fig, out_pdf.name)
    fig.savefig(out_pdf)
    plt.close(fig)


def plot_fig10_ablation(df_exp1: pd.DataFrame, out_pdf: Path) -> None:
    """Standard IEEE 1x3 double-column figure with top frameless horizontal shared legend."""
    fig = plt.figure(figsize=(IEEE_DOUBLE_IN, 2.52))
    gs = GridSpec(
        1, 3, figure=fig,
        left=0.068, right=0.992, top=0.765, bottom=0.240,
        wspace=0.27, width_ratios=[0.96, 1.48, 0.96],
    )
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[0, 2])

    order = [
        "Dijkstra",
        "Reactive_BC_alpha1",
        "LIRP-D",
        "Static_BC",
        "IGP_Weight_Tuning",
        "IGP_Damped_FT",
        "Unnormalized_SRA",
        "SRA_NoDwell_Td1",
        "Full_SRA_Td5",
    ]
    legend_lbl = {
        "Dijkstra": "Dijkstra*",
        "Reactive_BC_alpha1": r"Reactive BC ($\alpha=1$)*",
        "LIRP-D": "LIRP-D",
        "Static_BC": "Static BC*",
        "IGP_Weight_Tuning": "FT-Inspired IGP*",
        "IGP_Damped_FT": "FT-Damped IGP*",
        "Unnormalized_SRA": "Unnorm. SRA",
        "SRA_NoDwell_Td1": r"SRA w/o $T_d$ ($T_d=1$)",
        "Full_SRA_Td5": r"Full SRA ($T_d=5$)*",
    }
    tick_lbl_b = {
        "Dijkstra": "Dijkstra",
        "Reactive_BC_alpha1": r"React. BC",
        "LIRP-D": "LIRP-D",
        "Static_BC": "Static BC",
        "IGP_Weight_Tuning": "FT-IGP",
        "IGP_Damped_FT": "FT-Damp.",
        "Unnormalized_SRA": "Unnorm.",
        "SRA_NoDwell_Td1": r"No-$T_d$",
        "Full_SRA_Td5": "Full SRA",
    }
    colors = {
        "Dijkstra": "#7f8c8d",
        "Reactive_BC_alpha1": "#c0392b",
        "LIRP-D": "#e67e22",
        "Static_BC": "#95a5a6",
        "IGP_Weight_Tuning": "#d35400",
        "IGP_Damped_FT": "#a67c00",
        "Unnormalized_SRA": "#8e44ad",
        "SRA_NoDwell_Td1": "#2980b9",
        "Full_SRA_Td5": "#1e8449",
    }
    markers = {
        "Dijkstra": "d",
        "Reactive_BC_alpha1": "^",
        "LIRP-D": "v",
        "Static_BC": "P",
        "IGP_Weight_Tuning": "X",
        "IGP_Damped_FT": "*",
        "Unnormalized_SRA": "p",
        "SRA_NoDwell_Td1": "s",
        "Full_SRA_Td5": "o",
    }

    # Panel (a): BA Throughput vs Offered Load
    ba_df = df_exp1[df_exp1["topology"] == "BA"]
    handles_a, labels_a = [], []
    for m in order:
        sub = ba_df[ba_df["method"] == m].groupby("load")["throughput"].agg(["mean", "std", "count"]).reset_index()
        ci = ci95_series(sub["std"], sub["count"])
        lw = 1.9 if m == "Full_SRA_Td5" else 1.25
        ls = "-" if m in ("Full_SRA_Td5", "SRA_NoDwell_Td1", "IGP_Weight_Tuning") else "--"
        h, = ax_a.plot(
            sub["load"], sub["mean"],
            marker=markers[m], linestyle=ls, linewidth=lw, markersize=3.6,
            color=colors[m], label=legend_lbl[m],
        )
        ax_a.fill_between(sub["load"], sub["mean"] - ci, sub["mean"] + ci, color=colors[m], alpha=0.12)
        handles_a.append(h)
        labels_a.append(legend_lbl[m])
    ax_a.set_xticks([0.50, 0.90, 1.20])
    ax_a.set_xlabel(r"Offered Load $\rho$")
    ax_a.set_ylabel("Throughput (pkts/step)")
    ax_a.set_title("(a) BA Throughput vs. Load")
    ax_a.grid(True)

    # Panel (b): Loss Rate vs Route Switch Rate at rho=0.9
    ba_high = ba_df[np.isclose(ba_df["load"], 0.90)]
    loss_m = [ba_high[ba_high["method"] == m]["drop_rate"].mean() * 100.0 for m in order]
    loss_ci = [
        1.96 * ba_high[ba_high["method"] == m]["drop_rate"].std() * 100.0
        / math.sqrt(max(1, len(ba_high[ba_high["method"] == m])))
        for m in order
    ]
    sw_m = [ba_high[ba_high["method"] == m]["switch_rate"].mean() * 100.0 for m in order]
    sw_ci = [
        1.96 * ba_high[ba_high["method"] == m]["switch_rate"].std() * 100.0
        / math.sqrt(max(1, len(ba_high[ba_high["method"] == m])))
        for m in order
    ]
    x = np.arange(len(order))
    w = 0.38
    ax_b.bar(x - w / 2, loss_m, width=w, yerr=loss_ci, capsize=1.6,
             label="Packet Loss (%)", color="#e74c3c", edgecolor="black", linewidth=0.45)
    ax_b.bar(x + w / 2, sw_m, width=w, yerr=sw_ci, capsize=1.6,
             label="Route Switch (%)", color="#3498db", edgecolor="black", linewidth=0.45)
    ax_b.set_xticks(x)
    ax_b.set_xticklabels([tick_lbl_b[m] for m in order], rotation=32, ha="right", fontsize=7.0)
    ax_b.set_ylabel("Percentage (%)")
    ax_b.set_ylim(0, 128)
    ax_b.set_yticks([0, 25, 50, 75, 100])
    ax_b.set_title(r"(b) Loss vs. Switch Rate ($\rho=0.9$)")
    ax_b.legend(loc="upper left", ncol=2, frameon=True, framealpha=0.94, fontsize=6.8,
                columnspacing=0.8, handlelength=1.3, borderpad=0.3)
    ax_b.grid(axis="y")

    # Panel (c): Cross-Topology Throughput at rho=0.9
    topo_list = ["BA", "WS", "ER"]
    key_methods = [
        ("Dijkstra", colors["Dijkstra"]),
        ("Reactive_BC_alpha1", colors["Reactive_BC_alpha1"]),
        ("IGP_Weight_Tuning", colors["IGP_Weight_Tuning"]),
        ("IGP_Damped_FT", colors["IGP_Damped_FT"]),
        ("Static_BC", colors["Static_BC"]),
        ("Full_SRA_Td5", colors["Full_SRA_Td5"]),
    ]
    xt = np.arange(len(topo_list))
    bw = 0.13
    for idx_m, (m_key, col_m) in enumerate(key_methods):
        offset = (idx_m - (len(key_methods) - 1) / 2.0) * bw
        sub_t = df_exp1[(df_exp1["method"] == m_key) & (np.isclose(df_exp1["load"], 0.90))]
        vals, errs = [], []
        for tp_name in topo_list:
            s_tp = sub_t[sub_t["topology"] == tp_name]["throughput"]
            vals.append(s_tp.mean())
            errs.append(1.96 * s_tp.std() / math.sqrt(max(1, len(s_tp))))
        ax_c.bar(xt + offset, vals, width=bw, yerr=errs, capsize=1.4,
                 color=col_m, edgecolor="black", linewidth=0.45)
    ax_c.set_xticks(xt)
    ax_c.set_xticklabels(["BA", "WS", "ER"])
    ax_c.set_xlabel("Topology Class")
    ax_c.set_ylabel("Throughput (pkts/step)")
    ax_c.set_ylim(0, 106)
    ax_c.set_title(r"(c) Cross-Topology ($\rho=0.9$)")
    ax_c.grid(axis="y")

    # Top frameless horizontal shared legend bar (2 compact rows)
    fig.legend(
        handles_a, labels_a,
        loc="upper center", bbox_to_anchor=(0.51, 0.995),
        ncol=5, frameon=False, fontsize=7.2,
        columnspacing=1.05, handletextpad=0.45, handlelength=1.8,
    )

    audit_figure_geometry(fig, out_pdf.name)
    fig.savefig(out_pdf)
    plt.close(fig)


def plot_fig11_hetero(df_exp2: pd.DataFrame, tv_stats: dict, out_pdf: Path) -> None:
    """Standard IEEE 1x3 double-column figure with top frameless horizontal shared legend."""
    fig = plt.figure(figsize=(IEEE_DOUBLE_IN, 2.58))
    gs = GridSpec(
        1, 3, figure=fig,
        left=0.068, right=0.992, top=0.738, bottom=0.232,
        wspace=0.45, width_ratios=[1.05, 1.08, 0.96],
    )
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[0, 2])

    # Panel (a): Skewed Pareto W_st & Heterogeneous bimodal mu_i (Noise = 0)
    df_h0 = df_exp2[np.isclose(df_exp2["noise_std"], 0.0)]
    m_order = [
        "Dijkstra",
        "Static_BC",
        "IGP_Weight_Tuning",
        "Reactive_BC_alpha1",
        "Topology_Only_SRA",
        "Generalized_Weighted_SRA",
    ]
    m_labels = ["Dijkstra", "Static BC", "FT-IGP", "React. BC", "Topo. SRA", "Wgt. SRA"]
    tp_h = [df_h0[df_h0["method"] == m]["throughput"].mean() for m in m_order]
    tp_ci = [
        1.96 * df_h0[df_h0["method"] == m]["throughput"].std()
        / math.sqrt(max(1, len(df_h0[df_h0["method"] == m])))
        for m in m_order
    ]
    pdr_h = [df_h0[df_h0["method"] == m]["pdr"].mean() * 100.0 for m in m_order]
    pdr_ci = [
        1.96 * df_h0[df_h0["method"] == m]["pdr"].std() * 100.0
        / math.sqrt(max(1, len(df_h0[df_h0["method"] == m])))
        for m in m_order
    ]

    ax_a_twin = ax_a.twinx()
    ax_a.yaxis.set_tick_params(right=False, direction="in")
    ax_a_twin.yaxis.set_tick_params(left=False, direction="in")
    x = np.arange(len(m_order))
    b1 = ax_a.bar(x - 0.18, tp_h, width=0.35, yerr=tp_ci, capsize=1.8,
                  color="#2980b9", edgecolor="black", linewidth=0.45)
    b2 = ax_a_twin.bar(x + 0.18, pdr_h, width=0.35, yerr=pdr_ci, capsize=1.8,
                       color="#27ae60", edgecolor="black", linewidth=0.45)
    ax_a.set_xticks(x)
    ax_a.set_xticklabels(m_labels, rotation=32, ha="right", fontsize=7.0)
    ax_a.set_ylabel("Throughput (pkts/step)", color="#1f618d")
    ax_a.set_ylim(0, 96)
    ax_a_twin.set_ylabel("PDR (%)", color="#1e8449", labelpad=2.0)
    ax_a_twin.set_ylim(0, 114)
    ax_a.set_title(r"(a) Skewed $W_{st}$ & Hetero. $\mu_i$")
    ax_a.legend([b1, b2], ["Throughput", "PDR (%)"], loc="upper left", ncol=2,
                frameon=True, framealpha=0.94, fontsize=6.7, columnspacing=0.65,
                handlelength=1.2, borderpad=0.28)
    ax_a.grid(axis="y")

    # Panel (b): Time-Varying Traffic Surge + Hotspot Shift
    n_pts = len(tv_stats["Weighted_SRA"]["tp_mean"])
    tv_steps = [(i + 1) * 25 for i in range(n_pts)]
    offered_curve = [60.0 if t_step <= 350 else (110.0 if t_step <= 700 else 70.0) for t_step in tv_steps]
    h_off, = ax_b.plot(tv_steps, offered_curve, color="#34495e", linestyle=":", linewidth=1.25,
                       label=r"Offered Rate ($N\rho$) [(b)]")

    curve_specs = [
        ("Weighted_SRA", "Generalized_Weighted_SRA", r"Weighted SRA ($\widetilde{\kappa}_i$, $\alpha=0.1$)", "#1e8449", "-", "o"),
        ("Topology_SRA", "Topology_Only_SRA", r"Topology SRA ($\kappa_i$, $\alpha=0.1$)", "#2980b9", "-.", "s"),
        ("Reactive_BC", "Reactive_BC_alpha1", r"Memoryless BC ($\alpha=1$)", "#c0392b", "--", "^"),
        ("Static_BC", "Static_BC", "Static BC (Open-Loop)", "#a67c00", ":", "P"),
        ("Dijkstra", "Dijkstra", "Static Dijkstra", "#7f8c8d", (0, (3, 1, 1, 1)), "d"),
    ]
    for tv_key, _, lbl, col, ls, _mk in curve_specs:
        mean_arr = np.array(tv_stats[tv_key]["tp_mean"])
        ci_arr = np.array(tv_stats[tv_key]["tp_ci"])
        ax_b.plot(tv_steps, mean_arr, label=lbl, color=col, linestyle=ls, linewidth=1.5)
        ax_b.fill_between(tv_steps, mean_arr - ci_arr, mean_arr + ci_arr, color=col, alpha=0.14)

    ax_b.axvspan(350, 700, color="#f39c12", alpha=0.09)
    ax_b.axvline(350, color="black", linestyle="-.", linewidth=0.85, alpha=0.75)
    ax_b.axvline(700, color="purple", linestyle=":", linewidth=1.0, alpha=0.75)
    ax_b.text(525, 113, "Surge+shift\n" + r"($\rho:0.6\to 1.1$)", ha="center", va="bottom",
              fontsize=6.8, color="#7e5109")
    ax_b.text(855, 113, "Recovery\n" + r"($\rho\to 0.7$)", ha="center", va="bottom",
              fontsize=6.8, color="purple")
    ax_b.set_xlabel("Simulation Timestep")
    ax_b.set_ylabel("Throughput (pkts/step)")
    ax_b.set_ylim(0, 142)
    ax_b.set_yticks([0, 40, 80, 120])
    ax_b.set_title("(b) Surge + Hotspot Shift")
    ax_b.grid(True)

    # Panel (c): Sensing Noise Injection
    handles_leg = [h_off]
    labels_leg = [r"Offered Rate ($N\rho$) [(b)]"]
    for _, exp2_key, lbl, col, ls, mk in curve_specs:
        sub = df_exp2[df_exp2["method"] == exp2_key].groupby("noise_std")["pdr"].agg(["mean", "std", "count"]).reset_index()
        ci = ci95_series(sub["std"], sub["count"])
        h_c, = ax_c.plot(sub["noise_std"] * 100.0, sub["mean"] * 100.0,
                         marker=mk, linestyle=ls, color=col, linewidth=1.5, markersize=3.8, label=lbl)
        ax_c.fill_between(
            sub["noise_std"] * 100.0,
            np.clip((sub["mean"] - ci) * 100.0, 0.0, 100.0),
            np.clip((sub["mean"] + ci) * 100.0, 0.0, 100.0),
            color=col, alpha=0.15,
        )
        handles_leg.append(h_c)
        labels_leg.append(lbl)
    ax_c.set_xlabel(r"Sensing Noise $\sigma$ (%)")
    ax_c.set_ylabel("PDR (%)")
    ax_c.set_title("(c) Telemetry Noise Robustness")
    ax_c.grid(True)

    # Top frameless horizontal shared legend bar (2 clean 3-column rows for (b) and (c))
    fig.legend(
        handles_leg, labels_leg,
        loc="upper center", bbox_to_anchor=(0.51, 0.995),
        ncol=3, frameon=False, fontsize=7.3,
        columnspacing=1.35, handletextpad=0.45, handlelength=2.0,
    )

    audit_figure_geometry(fig, out_pdf.name)
    fig.savefig(out_pdf)
    plt.close(fig)


def plot_fig13_scalability(df_exp3: pd.DataFrame, df_exp4: pd.DataFrame, out_pdf: Path) -> None:
    """Standard IEEE 1x2 double-column figure (slightly sleeker height)."""
    fig = plt.figure(figsize=(IEEE_DOUBLE_IN, 2.55))
    gs = GridSpec(
        1, 2, figure=fig,
        left=0.075, right=0.988, top=0.885, bottom=0.175,
        wspace=0.40,
    )
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])

    td_sub = (
        df_exp3[np.isclose(df_exp3["alpha"], 0.1) & np.isclose(df_exp3["beta_I"], 10.0)]
        .groupby("T_d")
        .agg(
            pdr_mean=("pdr", "mean"),
            pdr_std=("pdr", "std"),
            pdr_cnt=("pdr", "count"),
            sw_mean=("switch_rate", "mean"),
            sw_std=("switch_rate", "std"),
            sw_cnt=("switch_rate", "count"),
        )
        .reset_index()
    )
    pdr_ci = ci95_series(td_sub["pdr_std"], td_sub["pdr_cnt"])
    sw_ci = ci95_series(td_sub["sw_std"], td_sub["sw_cnt"])

    ax_a_twin = ax_a.twinx()
    ax_a.yaxis.set_tick_params(right=False, direction="in")
    ax_a_twin.yaxis.set_tick_params(left=False, direction="in")
    l1, = ax_a.plot(td_sub["T_d"], np.clip(td_sub["pdr_mean"] * 100.0, 0.0, 100.0),
                    "o-", color="#1e8449", linewidth=1.6, label="PDR (%) [95% CI]")
    ax_a.fill_between(
        td_sub["T_d"],
        np.clip((td_sub["pdr_mean"] - pdr_ci) * 100.0, 0.0, 100.0),
        np.clip((td_sub["pdr_mean"] + pdr_ci) * 100.0, 0.0, 100.0),
        color="#1e8449", alpha=0.18,
    )
    l2, = ax_a_twin.plot(td_sub["T_d"], np.clip(td_sub["sw_mean"] * 100.0, 0.0, 105.0),
                         "s--", color="#c0392b", linewidth=1.6, label="Switch Freq. (%)")
    ax_a_twin.fill_between(
        td_sub["T_d"],
        np.clip((td_sub["sw_mean"] - sw_ci) * 100.0, 0.0, 105.0),
        np.clip((td_sub["sw_mean"] + sw_ci) * 100.0, 0.0, 105.0),
        color="#c0392b", alpha=0.16,
    )
    ax_a.set_xticks([1, 2, 3, 5, 8, 10])
    ax_a.set_xlabel(r"Minimum Dwell Time $T_d$ (epochs)")
    ax_a.set_ylabel("PDR (%)", color="#1e8449")
    ax_a_twin.set_ylabel("Switch Freq. (% steps)", color="#c0392b", labelpad=2.5)
    ax_a.set_ylim(min(50.0, float((td_sub["pdr_mean"] - pdr_ci).min() * 100.0) - 5.0), 104)
    ax_a_twin.set_ylim(0, 105)
    ax_a.set_title(r"(a) Sensitivity to Dwell Time $T_d$")
    ax_a.legend([l1, l2], ["PDR (%) [95% CI]", "Switch Freq. (%)"],
                loc="center right", frameon=True, framealpha=0.95)
    ax_a.grid(True)

    sc_ba = df_exp4[(df_exp4["topology"] == "BA") & (df_exp4["method"] == "Full_SRA")].groupby("N").agg(
        E=("E", "mean"), mean=("eval_ms", "mean"), std=("eval_ms", "std"), cnt=("eval_ms", "count")
    ).reset_index()
    sc_ws = df_exp4[(df_exp4["topology"] == "WS") & (df_exp4["method"] == "Full_SRA")].groupby("N").agg(
        E=("E", "mean"), mean=("eval_ms", "mean"), std=("eval_ms", "std"), cnt=("eval_ms", "count")
    ).reset_index()
    ba_ci = ci95_series(sc_ba["std"], sc_ba["cnt"])
    ws_ci = ci95_series(sc_ws["std"], sc_ws["cnt"])

    ax_b.errorbar(sc_ba["N"], sc_ba["mean"], yerr=ba_ci, fmt="o-", capsize=2.2,
                  color="#2980b9", linewidth=1.6, label=r"BA Scale-Free ($m=4$)")
    ax_b.fill_between(sc_ba["N"], sc_ba["mean"] - ba_ci, sc_ba["mean"] + ba_ci, color="#2980b9", alpha=0.14)
    ax_b.errorbar(sc_ws["N"], sc_ws["mean"], yerr=ws_ci, fmt="s--", capsize=2.2,
                  color="#8e44ad", linewidth=1.6, label=r"WS Small-World ($k=8$)")
    ax_b.fill_between(sc_ws["N"], sc_ws["mean"] - ws_ci, sc_ws["mean"] + ws_ci, color="#8e44ad", alpha=0.14)

    basis_ba = sc_ba["N"] * (sc_ba["E"] + sc_ba["N"] * np.log2(sc_ba["N"]))
    coef = float(np.dot(basis_ba, sc_ba["mean"]) / np.dot(basis_ba, basis_ba))
    n_dense = np.linspace(50, 500, 100)
    e_dense = 4.0 * n_dense - 16.0
    theo_ms = coef * n_dense * (e_dense + n_dense * np.log2(n_dense))
    ax_b.plot(n_dense, theo_ms, "k:", linewidth=1.35, label=r"Fit $O(N(E+N\log N))$")

    ax_b.set_xlabel(r"Network Size $N$ (nodes)")
    ax_b.set_ylabel("Eval. Time (ms)")
    ax_b.set_title(r"(b) Runtime vs. Network Scale $N$ (95% CI)")
    ax_b.legend(loc="upper left", frameon=True, framealpha=0.95)
    ax_b.grid(True)

    audit_figure_geometry(fig, out_pdf.name)
    fig.savefig(out_pdf)
    plt.close(fig)


def main() -> None:
    configure_ieee_style()
    df_exp1 = pd.read_csv(DATA_DIR / "exp1_ablation_baselines.csv")
    df_exp2 = pd.read_csv(DATA_DIR / "exp2_hetero_noise.csv")
    df_exp3 = pd.read_csv(DATA_DIR / "exp3_dwell_sensitivity.csv")
    df_exp4 = pd.read_csv(DATA_DIR / "exp4_scalability_realworld.csv")
    summary = json.loads((DATA_DIR / "summary_metrics.json").read_text(encoding="utf-8"))
    tv_stats = summary["exp2_tv_surge"]

    f6 = DATA_DIR / "ren_fig2_lyapunov.pdf"
    f7 = DATA_DIR / "ren_fig3_dwell_time.pdf"
    f10 = DATA_DIR / "fig_revision_ablation_baselines.pdf"
    f11 = DATA_DIR / "fig_revision_hetero_timevarying_noise.pdf"
    f13 = DATA_DIR / "fig_revision_dwell_scalability.pdf"

    g_diag = nx.barabasi_albert_graph(100, 4, seed=42)
    res_td1 = run_control_plane_diagnostic(
        g_diag.copy(), variant="Full_SRA", alpha=0.1, beta_I=10.0,
        dwell_time=1, max_iters=200, seed=42, record_trace=True,
    )
    plot_fig6_lyapunov(f6, res_td1, g_diag)
    plot_fig7_dwell_cooling(f7, res_td1, g_diag)
    plot_fig10_ablation(df_exp1, f10)
    plot_fig11_hetero(df_exp2, tv_stats, f11)
    plot_fig13_scalability(df_exp3, df_exp4, f13)

    for f in (f6, f7, f10, f11, f13):
        sync_figure(f)
        print(f"Generated and synced: {f.name}")


if __name__ == "__main__":
    main()
