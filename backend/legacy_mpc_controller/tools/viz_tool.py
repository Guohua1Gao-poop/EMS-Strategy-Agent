"""Visualization helpers for normalized MPC input/output JSON files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


DEFAULT_INPUT_PATH = Path("data/processed/input.json")
DEFAULT_OUTPUT_PATH = Path("data/processed/output.json")
DEFAULT_PLOT_DIR = Path("data/processed/plots")


def load_json_records(json_path: str | Path) -> pd.DataFrame:
    """Load a payload with top-level 'records' into a dataframe."""

    path = Path(json_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload.get("records", [])
    if not records:
        raise ValueError(f"No records found in JSON: {path}")

    df = pd.DataFrame(records)
    if "time" not in df.columns:
        raise ValueError(f"Missing 'time' field in JSON: {path}")
    df["time"] = pd.to_datetime(df["time"])
    return df.sort_values("time").reset_index(drop=True)


def merge_input_output(
    input_json_path: str | Path = DEFAULT_INPUT_PATH,
    output_json_path: str | Path = DEFAULT_OUTPUT_PATH,
) -> pd.DataFrame:
    """Merge normalized input records with MPC output records on time."""

    input_df = load_json_records(input_json_path)
    output_df = load_json_records(output_json_path)
    merged = output_df.merge(input_df, on="time", how="left", suffixes=("", "_input"))
    return merged.sort_values("time").reset_index(drop=True)


def build_summary_metrics(df: pd.DataFrame) -> Dict[str, float]:
    """Compute baseline-vs-MPC comparison metrics for plotting and reports."""

    if len(df) < 2:
        raise ValueError("At least two timesteps are required to compute summary metrics.")

    dt_h = (df["time"].iloc[1] - df["time"].iloc[0]).total_seconds() / 3600.0
    if dt_h <= 0:
        raise ValueError("Time interval must be positive.")

    net = df["load_kw"] - df["pv_kw"]
    base_buy = net.clip(lower=0.0)
    base_sell = (-net).clip(lower=0.0)
    base_energy = float(((df["price_buy"] * base_buy - df["price_sell"] * base_sell) * dt_h).sum())

    mpc_total = float(df["total_actual_cost"].iloc[0])
    mpc_energy = float(df["energy_cost"].iloc[0])
    mpc_demand = float(df["demand_cost"].iloc[0])
    mpc_deg = float(df["degradation_cost"].iloc[0])

    peak_buy_mpc = float(df["P_buy_kw"].max())
    peak_buy_base = float(base_buy.max())
    c_demand = mpc_demand / peak_buy_mpc if peak_buy_mpc > 1e-9 else 0.0
    base_demand = c_demand * peak_buy_base
    base_total = base_energy + base_demand

    saving_abs = base_total - mpc_total
    saving_pct = (saving_abs / base_total * 100.0) if base_total > 1e-9 else 0.0

    return {
        "dt_h": dt_h,
        "base_energy": base_energy,
        "base_demand": base_demand,
        "base_total": base_total,
        "base_buy_peak": peak_buy_base,
        "mpc_total": mpc_total,
        "mpc_energy": mpc_energy,
        "mpc_demand": mpc_demand,
        "mpc_deg": mpc_deg,
        "mpc_buy_peak": peak_buy_mpc,
        "saving_abs": saving_abs,
        "saving_pct": saving_pct,
    }


def generate_charts(
    input_json_path: str | Path = DEFAULT_INPUT_PATH,
    output_json_path: str | Path = DEFAULT_OUTPUT_PATH,
    output_dir: str | Path = DEFAULT_PLOT_DIR,
) -> Path:
    """Generate analysis charts from normalized input and MPC output JSON."""

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    df = merge_input_output(input_json_path=input_json_path, output_json_path=output_json_path)
    summary = build_summary_metrics(df)

    net = df["load_kw"] - df["pv_kw"]
    base_buy = net.clip(lower=0.0)

    fig, ax1 = plt.subplots(figsize=(15, 5))
    ax1.plot(df["time"], df["load_kw"], label="Load", color="#1f77b4", linewidth=1.6)
    ax1.plot(df["time"], df["pv_kw"], label="PV", color="#2ca02c", linewidth=1.6)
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

    fig, ax = plt.subplots(figsize=(15, 5))
    ax.plot(df["time"], base_buy, label="Grid Buy (No Battery)", color="#e15759", linewidth=1.4)
    ax.plot(df["time"], df["P_buy_kw"], label="Grid Buy (MPC)", color="#4e79a7", linewidth=1.4)
    ax.axhline(summary["base_buy_peak"], color="#e15759", linestyle="--", alpha=0.5, label=f"Peak No Battery={summary['base_buy_peak']:.1f}")
    ax.axhline(summary["mpc_buy_peak"], color="#4e79a7", linestyle="--", alpha=0.5, label=f"Peak MPC={summary['mpc_buy_peak']:.1f}")
    ax.set_title("Grid Purchase Reduction Effect")
    ax.set_ylabel("kW")
    ax.grid(alpha=0.25)
    ax.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(out_dir / "03_grid_buy_compare.png", dpi=180)
    plt.close(fig)

    labels = ["Energy", "Demand", "Degradation", "Total"]
    mpc_vals = [summary["mpc_energy"], summary["mpc_demand"], summary["mpc_deg"], summary["mpc_total"]]
    base_vals = [summary["base_energy"], summary["base_demand"], 0.0, summary["base_total"]]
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

    fig, axs = plt.subplots(2, 2, figsize=(16, 10), constrained_layout=True)
    axs[0, 0].plot(df["time"], df["load_kw"], color="#1f77b4", label="Load")
    axs[0, 0].plot(df["time"], df["pv_kw"], color="#2ca02c", label="PV")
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

    axs[1, 1].bar(["Base Total", "MPC Total"], [summary["base_total"], summary["mpc_total"]], color=["#b0b0b0", "#4e79a7"])
    axs[1, 1].set_title("Total Cost")
    axs[1, 1].grid(axis="y", alpha=0.25)
    for idx, value in enumerate([summary["base_total"], summary["mpc_total"]]):
        axs[1, 1].text(idx, value, f"{value:.1f}", ha="center", va="bottom", fontsize=10)

    fig.suptitle(
        f"MPC Controller Effectiveness | Savings={summary['saving_abs']:.2f} ({summary['saving_pct']:.2f}%) | Peak Buy: {summary['base_buy_peak']:.1f}->{summary['mpc_buy_peak']:.1f}",
        fontsize=14,
    )
    fig.savefig(out_dir / "05_promo_onepage.png", dpi=200)
    plt.close(fig)

    comparison = pd.DataFrame(
        [
            {
                "scenario": "no_battery",
                "energy_cost": summary["base_energy"],
                "demand_cost": summary["base_demand"],
                "degradation_cost": 0.0,
                "total_cost": summary["base_total"],
                "peak_buy_kw": summary["base_buy_peak"],
            },
            {
                "scenario": "mpc",
                "energy_cost": summary["mpc_energy"],
                "demand_cost": summary["mpc_demand"],
                "degradation_cost": summary["mpc_deg"],
                "total_cost": summary["mpc_total"],
                "peak_buy_kw": summary["mpc_buy_peak"],
            },
        ]
    )
    comparison["savings_vs_base"] = [0.0, summary["saving_abs"]]
    comparison["savings_pct_vs_base"] = [0.0, summary["saving_pct"]]
    comparison.to_csv(out_dir / "summary_comparison.csv", index=False)

    return out_dir


__all__ = [
    "DEFAULT_INPUT_PATH",
    "DEFAULT_OUTPUT_PATH",
    "DEFAULT_PLOT_DIR",
    "build_summary_metrics",
    "generate_charts",
    "load_json_records",
    "merge_input_output",
]
