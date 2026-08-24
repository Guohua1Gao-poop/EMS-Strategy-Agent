from __future__ import annotations

from typing import Dict

import cvxpy as cp

from .types import ForecastHorizon, MPCConfig


def build_objective(
    variables: Dict[str, cp.Variable],
    config: MPCConfig,
    forecast: ForecastHorizon,
    initial_soc: float,
    previous_net_battery_current_a: float = 0.0,
    terminal_soc_target_override: float | None = None,
    terminal_soc_target_step_override: int | None = None,
) -> cp.Expression:
    """Build the convex objective for one horizon."""

    n = config.horizon
    w = config.weights
    charge_current = variables["charge_current_a"]
    discharge_current = variables["discharge_current_a"]
    charge_power = variables["charge_power_kw"]
    discharge_power = variables["discharge_power_kw"]
    soc = variables["soc"]
    grid_import = variables["grid_import_kw"]
    grid_export = variables["grid_export_kw"]
    pv_curtail = variables["pv_curtail_kw"]
    peak_slack = variables["peak_shaving_slack_kw"]

    net_battery_current = discharge_current - charge_current
    electricity_cost = cp.sum(
        cp.multiply(list(forecast.buy_price), grid_import)
        - cp.multiply(list(forecast.sell_price), grid_export)
    ) * config.dt_hours
    weighted_electricity_cost = w.grid_energy_cost * electricity_cost
    grid_flow_tie_breaker = 1e-4 * cp.sum(grid_import + grid_export) * config.dt_hours
    battery_flow_tie_breaker = 1e-6 * cp.sum(charge_power + discharge_power) * config.dt_hours
    demand_charge = (
        config.demand_charge_weight
        * config.demand_charge_rate
        * cp.max(grid_import)
    )
    export_penalty = config.export_penalty_weight * cp.sum(grid_export) * config.dt_hours
    pv_curtailment_penalty = config.pv_curtailment_penalty * cp.sum(pv_curtail) * config.dt_hours
    slack_penalty = w.slack * cp.sum(peak_slack) * config.dt_hours

    throughput_penalty = w.throughput * cp.sum(charge_current + discharge_current) * config.dt_hours

    smoothness_terms = [cp.square(net_battery_current[0] - previous_net_battery_current_a)]
    smoothness_terms.extend(
        cp.square(net_battery_current[k] - net_battery_current[k - 1]) for k in range(1, n)
    )
    smoothness_penalty = w.smoothness * cp.sum(smoothness_terms)
    terminal_soc_reference = (
        config.terminal_soc_target
        if terminal_soc_target_override is None
        else terminal_soc_target_override
    )
    target_step = n if terminal_soc_target_step_override is None else terminal_soc_target_step_override
    if target_step < 1 or target_step > n:
        raise ValueError(f"terminal SOC target step {target_step} must be in [1, {n}]")
    if terminal_soc_reference is None:
        terminal_soc_reference = initial_soc
    terminal_soc_penalty = (
        w.terminal_soc
        * config.battery.nominal_capacity_ah
        * cp.square(soc[target_step] - terminal_soc_reference)
    )
    negative_price_soc_penalty = 0.0
    if config.negative_price_target_soc is not None and config.negative_price_target_weight > 0.0:
        negative_indices = [idx + 1 for idx, price in enumerate(forecast.buy_price) if float(price) < 0.0]
        if negative_indices:
            negative_price_soc_penalty = (
                config.negative_price_target_weight
                * config.battery.nominal_capacity_ah
                * cp.sum_squares(soc[negative_indices] - config.negative_price_target_soc)
            )

    return (
        weighted_electricity_cost
        + grid_flow_tie_breaker
        + battery_flow_tie_breaker
        + demand_charge
        + export_penalty
        + pv_curtailment_penalty
        + slack_penalty
        + throughput_penalty
        + smoothness_penalty
        + terminal_soc_penalty
        + negative_price_soc_penalty
    )
