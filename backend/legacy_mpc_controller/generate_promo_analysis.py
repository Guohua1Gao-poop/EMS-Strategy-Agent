#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Generate presentation-ready analysis plots for MPC results.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def main() -> None:
    base = Path(__file__).resolve().parent
    result_path = base / "mpc_output_hierarchical_day30s_soc_hard.xlsx"
    input_path = base / "mpc_output_hierarchical_day30s_soc_hard_aligned_input_30s.xlsx"
    out_dir = base / "promo_analysis_day30s"
    out_dir.mkdir(exist_ok=True)

    res = pd.read_excel(result_path)
    inp = pd.read_excel(input_path)
    res["time"] = pd.to_datetime(res["time"])
    inp["time"] = pd.to_datetime(inp["time"])
    df = res.merge(inp, on="time", how="left").sort_values("time").reset_index(drop=True)

    dt_h = 30.0 / 3600.0
    # MPC realized costs (from output)
    mpc_total = float(df["total_actual_cost"].iloc[0])
    mpc_energy = float(df["energy_cost"].iloc[0])
    mpc_demand = float(df["demand_cost"].iloc[0])
    mpc_deg = float(df["degradation_cost"].iloc[0])

    # Baseline: no battery
    net = df["load(kW)"] - df["pv(kW)"]
    base_buy = net.clip(lower=0.0)
    base_sell = (-net).clip(lower=0.0)
    base_energy = float(((df["price_buy"] * base_buy - df["price_sell"] * base_sell) * dt_h).sum())

    peak_buy_mpc = float(df["P_buy_kw"].max())
    peak_buy_base = float(base_buy.max())
    # infer demand tariff from MPC output to ensure same accounting
    c_demand = mpc_demand / peak_buy_mpc if peak_buy_mpc > 1e-9 else 0.0
    base_demand = c_demand * peak_buy_base
    base_total = base_energy + base_demand

    saving_abs = base_total - mpc_total
    saving_pct = (saving_abs / base_total * 100.0) if base_total > 1e-9 else 0.0

    # 1 Inputs
    fig, ax1 = plt.subplots(figsize=(15, 5))
    ax1.plot(df["time"], df["load(kW)"], label="Load", color="#1f77b4", linewidth=1.6)
    ax1.plot(df["time"], df["pv(kW)"], label="PV", color="#2ca02c", linewidth=1.6)
    ax1.set_ylabel("Power (kW)")
    ax1.grid(alpha=0.25)
    ax2 = ax1.twinx()
    ax2.plot(df["time"], df["price_buy"], label="Buy Price", color="#d62728", linewidth=1.1, alpha=0.85)
    ax2.plot(df["time"], df["price_sell"], label="Sell Price", color="#ff7f0e", linewidth=1.1, alpha=0.85)
    ax2.set_ylabel("Price")
    l1, b1 = ax1.get_legend_handles_labels()
    l2, b2 = ax2.get_legend_handles_labels()
    ax1.legend(l1 + l2, b1 + b2, loc="upper left")
    ax1.set_title("Input Signals: Load / PV / Price")
    fig.tight_layout()
    fig.savefig(out_dir / "01_inputs.png", dpi=180)
    plt.close(fig)

    # 2 Actions + SOC
    state_code = df["state"].map({"charge": 1, "idle": 0, "discharge": -1}).fillna(0)
    fig, axs = plt.subplots(2, 1, figsize=(15, 8), sharex=True)
    axs[0].plot(df["time"], df["P_ch_kw"], label="Charge Power", color="#1f77b4")
    axs[0].plot(df["time"], df["P_dis_kw"], label="Discharge Power", color="#d62728")
    axs[0].plot(df["time"], df["P_grid_kw"], label="Grid Exchange", color="#7f7f7f", alpha=0.85)
    axs[0].set_ylabel("kW")
    axs[0].set_title("Control Actions and Grid Impact")
    axs[0].grid(alpha=0.25)
    axs[0].legend(loc="upper left")
    axs[1].plot(df["time"], df["SOC"], color="#2ca02c", linewidth=2, label="SOC")
    axs[1].step(df["time"], state_code * 0.05 + 0.5, where="post", color="#9467bd", alpha=0.45, label="Action Marker")
    axs[1].axhline(0.2, color="#2ca02c", linestyle="--", alpha=0.5)
    axs[1].axhline(0.9, color="#2ca02c", linestyle=":", alpha=0.5)
    axs[1].set_ylabel("SOC (pu)")
    axs[1].set_title("SOC under MPC Actions")
    axs[1].grid(alpha=0.25)
    axs[1].legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out_dir / "02_actions_soc.png", dpi=180)
    plt.close(fig)

    # 3 Grid buy comparison (impact)
    fig, ax = plt.subplots(figsize=(15, 5))
    ax.plot(df["time"], base_buy, label="Grid Buy (No Battery)", color="#e15759", linewidth=1.4)
    ax.plot(df["time"], df["P_buy_kw"], label="Grid Buy (MPC)", color="#4e79a7", linewidth=1.4)
    ax.axhline(peak_buy_base, color="#e15759", linestyle="--", alpha=0.5, label=f"Peak No Battery={peak_buy_base:.1f}")
    ax.axhline(peak_buy_mpc, color="#4e79a7", linestyle="--", alpha=0.5, label=f"Peak MPC={peak_buy_mpc:.1f}")
    ax.set_title("Grid Purchase Reduction Effect")
    ax.set_ylabel("kW")
    ax.grid(alpha=0.25)
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out_dir / "03_grid_buy_compare.png", dpi=180)
    plt.close(fig)

    # 4 Cost comparison bars
    labels = ["Energy", "Demand", "Degradation", "Total"]
    mpc_vals = [mpc_energy, mpc_demand, mpc_deg, mpc_total]
    base_vals = [base_energy, base_demand, 0.0, base_total]
    x = np.arange(len(labels))
    width = 0.35
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(x - width / 2, base_vals, width, label="No Battery", color="#b0b0b0")
    ax.bar(x + width / 2, mpc_vals, width, label="MPC", color="#4e79a7")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Cost")
    ax.set_title("Economic Benefit Comparison")
    ax.grid(axis="y", alpha=0.25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "04_cost_compare.png", dpi=180)
    plt.close(fig)

    # 5 One-page presentation board
    fig, axs = plt.subplots(2, 2, figsize=(16, 10), constrained_layout=True)
    axs[0, 0].plot(df["time"], df["load(kW)"], color="#1f77b4", label="Load")
    axs[0, 0].plot(df["time"], df["pv(kW)"], color="#2ca02c", label="PV")
    axs[0, 0].set_title("Inputs")
    axs[0, 0].grid(alpha=0.25)
    axs[0, 0].legend(loc="upper left")

    axs[0, 1].plot(df["time"], df["P_ch_kw"], color="#1f77b4", label="Charge")
    axs[0, 1].plot(df["time"], df["P_dis_kw"], color="#d62728", label="Discharge")
    axs[0, 1].plot(df["time"], df["SOC"] * max(df["P_dis_kw"].max(), 1.0), color="#2ca02c", alpha=0.6, label="SOC (scaled)")
    axs[0, 1].set_title("Actions + SOC")
    axs[0, 1].grid(alpha=0.25)
    axs[0, 1].legend(loc="upper left")

    axs[1, 0].plot(df["time"], base_buy, color="#e15759", label="No Battery Buy")
    axs[1, 0].plot(df["time"], df["P_buy_kw"], color="#4e79a7", label="MPC Buy")
    axs[1, 0].set_title("Grid Impact")
    axs[1, 0].grid(alpha=0.25)
    axs[1, 0].legend(loc="upper left")

    axs[1, 1].bar(["Base Total", "MPC Total"], [base_total, mpc_total], color=["#b0b0b0", "#4e79a7"])
    axs[1, 1].set_title("Total Cost")
    axs[1, 1].grid(axis="y", alpha=0.25)
    for i, v in enumerate([base_total, mpc_total]):
        axs[1, 1].text(i, v, f"{v:.1f}", ha="center", va="bottom", fontsize=10)

    fig.suptitle(
        f"MPC Controller Effectiveness | Savings={saving_abs:.2f} ({saving_pct:.2f}%) | Peak Buy: {peak_buy_base:.1f}->{peak_buy_mpc:.1f}",
        fontsize=14,
    )
    fig.savefig(out_dir / "05_promo_onepage.png", dpi=200)
    plt.close(fig)

    # Save KPI table
    summary = pd.DataFrame(
        [
            {
                "scenario": "no_battery",
                "energy_cost": base_energy,
                "demand_cost": base_demand,
                "degradation_cost": 0.0,
                "total_cost": base_total,
                "peak_buy_kw": peak_buy_base,
            },
            {
                "scenario": "mpc",
                "energy_cost": mpc_energy,
                "demand_cost": mpc_demand,
                "degradation_cost": mpc_deg,
                "total_cost": mpc_total,
                "peak_buy_kw": peak_buy_mpc,
            },
        ]
    )
    summary["savings_vs_base"] = [0.0, saving_abs]
    summary["savings_pct_vs_base"] = [0.0, saving_pct]
    summary.to_csv(out_dir / "summary_comparison.csv", index=False)
    summary.to_excel(out_dir / "summary_comparison.xlsx", index=False)

    print("Done.")
    print(f"Output: {out_dir}")
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
