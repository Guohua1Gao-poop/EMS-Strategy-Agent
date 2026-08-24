from __future__ import annotations

from pathlib import Path
from typing import Sequence

import matplotlib.pyplot as plt

from .types import SimulationResult


def plot_simulation_overview(
    buy_price: Sequence[float],
    sell_price: Sequence[float],
    pv_kw: Sequence[float],
    load_kw: Sequence[float],
    result: SimulationResult,
    dt_hours: float,
    output_path: str | Path,
) -> Path:
    """Create and save an overview plot for one simulation run."""

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    input_steps = len(buy_price)
    output_steps = len(result.charge_current_a)
    input_time = [step * dt_hours for step in range(input_steps)]
    output_time = [step * dt_hours for step in range(output_steps)]
    soc_time = [step * dt_hours for step in range(len(result.soc))]

    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(5, 1, figsize=(14, 15), sharex=False)

    axes[0].plot(input_time, buy_price, label="Buy Price", color="#c0392b", linewidth=2.0)
    axes[0].plot(input_time, sell_price, label="Sell Price", color="#2980b9", linewidth=2.0)
    axes[0].set_ylabel("Price")
    axes[0].set_title("Electricity Prices")
    axes[0].legend()

    axes[1].plot(input_time, load_kw, label="Load (kW)", color="#2c3e50", linewidth=2.0)
    axes[1].plot(input_time, pv_kw, label="PV (kW)", color="#f39c12", linewidth=2.0)
    axes[1].fill_between(input_time, pv_kw, color="#f9e79f", alpha=0.35)
    axes[1].set_ylabel("kW")
    axes[1].set_title("Load and PV")
    axes[1].legend()

    axes[2].plot(output_time, result.charge_current_a, label="Charge Current", color="#27ae60", linewidth=2.0)
    axes[2].plot(
        output_time,
        result.discharge_current_a,
        label="Discharge Current",
        color="#8e44ad",
        linewidth=2.0,
    )
    axes[2].plot(
        output_time,
        result.net_battery_current_a,
        label="Net Battery Current",
        color="#34495e",
        linewidth=1.8,
        linestyle="--",
    )
    axes[2].set_ylabel("A")
    axes[2].set_title("Battery Current Schedule")
    axes[2].legend()

    axes[3].plot(soc_time, result.soc, label="SOC", color="#16a085", linewidth=2.4)
    axes[3].set_ylabel("SOC")
    axes[3].set_ylim(0.0, 1.0)
    axes[3].set_title("State of Charge")
    axes[3].legend()

    axes[4].plot(output_time, result.grid_import_kw, label="Grid Import", color="#d35400", linewidth=1.8)
    axes[4].plot(output_time, result.grid_export_kw, label="Grid Export", color="#7f8c8d", linewidth=1.8)
    axes[4].bar(
        output_time,
        result.step_net_grid_energy_costs,
        width=max(dt_hours * 0.8, 0.05),
        alpha=0.25,
        color="#95a5a6",
        label="Step Net Cost",
    )
    axes[4].set_xlabel("Time (hours)")
    axes[4].set_ylabel("kW / Cost")
    axes[4].set_title("Grid Exchange and Step Net Cost")
    axes[4].legend()

    for axis in axes:
        axis.set_xlim(left=0.0)

    fig.suptitle(
        f"BESS MPC Daily Overview | Total Net Grid Energy Cost = {result.total_net_grid_energy_cost:.3f}",
        fontsize=14,
    )
    fig.tight_layout()
    fig.savefig(output, dpi=160, bbox_inches="tight")
    plt.close(fig)
    return output
