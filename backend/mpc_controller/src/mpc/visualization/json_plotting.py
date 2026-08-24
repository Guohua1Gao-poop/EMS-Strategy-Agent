from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import matplotlib.pyplot as plt

from ..schemas.contracts import (
    StandardizedInputData,
    StandardizedOutputData,
    load_input_json,
    load_output_json,
)


def plot_input_json(
    input_data: StandardizedInputData,
    output_path: str | Path,
) -> Path:
    """Visualize a standardized input JSON contract."""

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    coarse_time = [index * input_data.pipeline.coarse_dt_hours for index in range(input_data.pipeline.coarse_horizon)]
    total_samples = sum(len(block) for block in input_data.pv_by_block_kw)
    fine_time = [index * input_data.pipeline.fine_dt_hours for index in range(total_samples)]
    fine_pv = [value for block in input_data.pv_by_block_kw for value in block]
    fine_load = [value for block in input_data.load_by_block_kw for value in block]

    fig, axes = plt.subplots(
        4,
        1,
        figsize=(15, 14),
        gridspec_kw={"height_ratios": [1.0, 1.2, 1.3, 1.1]},
    )
    _apply_chart_style(fig)

    axes[0].plot(coarse_time, input_data.buy_price_15min, color="#d64541", linewidth=2.4, label="Buy")
    axes[0].plot(coarse_time, input_data.sell_price_15min, color="#2e86ab", linewidth=2.2, label="Sell")
    axes[0].fill_between(coarse_time, input_data.sell_price_15min, input_data.buy_price_15min, color="#f7c59f", alpha=0.35)
    axes[0].set_title("Electricity Price Forecast")
    axes[0].set_ylabel("Currency / kWh")
    axes[0].legend(frameon=False, ncol=2)

    axes[1].plot(coarse_time, input_data.load_15min_avg_kw, color="#1f2d3d", linewidth=2.5, label="Load Avg")
    axes[1].plot(coarse_time, input_data.pv_15min_avg_kw, color="#f0a202", linewidth=2.5, label="PV Avg")
    axes[1].fill_between(coarse_time, input_data.pv_15min_avg_kw, color="#ffe7a3", alpha=0.35)
    axes[1].set_title("Coarse Forecast Inputs")
    axes[1].set_ylabel("kW")
    axes[1].legend(frameon=False, ncol=2)

    axes[2].plot(fine_time, fine_load, color="#2f4858", linewidth=1.8, label="Load Fine")
    axes[2].plot(fine_time, fine_pv, color="#f18805", linewidth=1.8, label="PV Fine")
    axes[2].set_title("Fine-Resolution PV/Load Sequences")
    axes[2].set_ylabel("kW")
    axes[2].legend(frameon=False, ncol=2)

    block_sizes = [len(block) for block in input_data.pv_by_block_kw]
    axes[3].bar(range(len(block_sizes)), block_sizes, color="#5c80bc", width=0.8)
    axes[3].set_title("Fine Samples Per Coarse Block")
    axes[3].set_ylabel("Samples")
    axes[3].set_xlabel("Coarse Block Index")

    for axis in axes[:3]:
        axis.set_xlabel("Time (hours)")
        axis.set_xlim(left=0.0)
    axes[3].set_xlim(-0.5, len(block_sizes) - 0.5)

    fig.suptitle(f"Standardized Input Overview | Source Day {input_data.source_day}", fontsize=16, fontweight="bold", y=0.995)
    fig.tight_layout()
    fig.savefig(output, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return output


def plot_output_json(
    output_data: StandardizedOutputData,
    output_path: str | Path,
) -> Path:
    """Visualize a standardized output JSON contract."""

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    refined = output_data.refined_plan
    forecast_inputs = _section(refined, "forecast_inputs")
    strategy = _section(refined, "strategy")
    battery = _section(refined, "battery_trajectory")
    grid = _section(refined, "grid_interaction")
    cost_breakdown = _section(refined, "cost_breakdown")

    time_index = _number_array(refined.get("time_index", []))
    dt_hours = float(refined["dt_hours"])
    charge_power = _series(strategy, refined, "charge_power_kw")
    discharge_power = _series(strategy, refined, "discharge_power_kw")
    net_power = _series(strategy, refined, "net_battery_power_kw")
    buy_price = _series(forecast_inputs, refined, "buy_price")
    sell_price = _series(forecast_inputs, refined, "sell_price")
    pv_kw = _series(forecast_inputs, refined, "pv_kw")
    load_kw = _series(forecast_inputs, refined, "load_kw")
    grid_import = _series(grid, refined, "grid_import_kw")
    grid_export = _series(grid, refined, "grid_export_kw")
    step_costs = _series(cost_breakdown, refined, "step_net_grid_energy_costs")
    soc = _series(battery, refined, "soc")
    time_hours = [step * dt_hours for step in time_index] if time_index else [index * dt_hours for index in range(len(charge_power))]
    soc_time = [index * dt_hours for index in range(len(soc))]

    fig, axes = plt.subplots(
        5,
        1,
        figsize=(16, 16),
        gridspec_kw={"height_ratios": [1.0, 1.2, 1.2, 1.0, 1.1]},
    )
    _apply_chart_style(fig)

    axes[0].plot(time_hours, buy_price, color="#c44536", linewidth=2.3, label="Buy")
    axes[0].plot(time_hours, sell_price, color="#1b4965", linewidth=2.3, label="Sell")
    axes[0].set_title("Electricity Price Used By Solver")
    axes[0].set_ylabel("Currency / kWh")
    axes[0].legend(frameon=False, ncol=2)

    axes[1].plot(time_hours, load_kw, color="#233d4d", linewidth=2.2, label="Load")
    axes[1].plot(time_hours, pv_kw, color="#fe7f2d", linewidth=2.2, label="PV")
    axes[1].fill_between(time_hours, pv_kw, color="#ffd166", alpha=0.3)
    axes[1].set_title("Forecast Inputs Used By Solver")
    axes[1].set_ylabel("kW")
    axes[1].legend(frameon=False, ncol=2)

    axes[2].bar(time_hours, charge_power, width=max(dt_hours * 0.8, 0.03), color="#2a9d8f", alpha=0.8, label="Charge")
    axes[2].bar(time_hours, [-value for value in discharge_power], width=max(dt_hours * 0.8, 0.03), color="#9c6644", alpha=0.8, label="Discharge")
    axes[2].plot(time_hours, net_power, color="#3d405b", linewidth=1.8, linestyle="--", label="Net Battery")
    axes[2].axhline(0.0, color="#6c757d", linewidth=1.0)
    axes[2].set_title("Battery Power Strategy")
    axes[2].set_ylabel("kW")
    axes[2].legend(frameon=False, ncol=3)

    axes[3].plot(soc_time, soc, color="#006d77", linewidth=2.6, label="SOC")
    axes[3].fill_between(soc_time, soc, color="#83c5be", alpha=0.3)
    axes[3].set_ylim(0.0, 1.0)
    axes[3].set_title("State of Charge Trajectory")
    axes[3].set_ylabel("SOC")
    axes[3].legend(frameon=False)

    axes[4].plot(time_hours, grid_import, color="#d62828", linewidth=2.0, label="Grid Import")
    axes[4].plot(time_hours, grid_export, color="#577590", linewidth=2.0, label="Grid Export")
    axes[4].bar(time_hours, step_costs, width=max(dt_hours * 0.75, 0.03), color="#adb5bd", alpha=0.35, label="Step Cost")
    axes[4].set_title("Grid Interaction And Cost")
    axes[4].set_ylabel("kW / Cost")
    axes[4].set_xlabel("Time (hours)")
    axes[4].legend(frameon=False, ncol=3)

    for axis in axes:
        axis.set_xlim(left=0.0)

    total_cost = float(output_data.summary.get("refined_total_net_grid_energy_cost", 0.0))
    run_status = str(output_data.summary.get("run_status", "unknown")).upper()
    fig.suptitle(
        f"MPC Strategy Overview | {run_status} | Total Net Grid Energy Cost = {total_cost:.3f}",
        fontsize=16,
        fontweight="bold",
        y=0.995,
    )
    fig.tight_layout()
    fig.savefig(output, dpi=180, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return output


def plot_json_results(
    input_data: StandardizedInputData,
    output_data: StandardizedOutputData,
    output_path: str | Path,
) -> Path:
    """Backward-compatible combined output plot entrypoint."""

    _ = input_data
    return plot_output_json(output_data=output_data, output_path=output_path)


def plot_input_json_file(input_json_path: str | Path, output_path: str | Path) -> Path:
    """Load and visualize standardized input JSON from disk."""

    return plot_input_json(load_input_json(input_json_path), output_path)


def plot_output_json_file(output_json_path: str | Path, output_path: str | Path) -> Path:
    """Load and visualize standardized output JSON from disk."""

    return plot_output_json(load_output_json(output_json_path), output_path)


def _apply_chart_style(fig: plt.Figure) -> None:
    plt.style.use("seaborn-v0_8-whitegrid")
    fig.patch.set_facecolor("#f8f6f1")


def _section(refined: dict[str, Any], name: str) -> dict[str, Any]:
    value = refined.get(name)
    if isinstance(value, dict):
        return value
    return {}


def _series(section: dict[str, Any], refined: dict[str, Any], key: str) -> list[float]:
    if key in section:
        return _number_array(section[key])
    return _number_array(refined[key])


def _number_array(values: Sequence[Any]) -> list[float]:
    return [float(value) for value in values]
