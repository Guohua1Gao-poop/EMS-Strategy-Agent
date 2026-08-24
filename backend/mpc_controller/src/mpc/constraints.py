from __future__ import annotations

from typing import Dict, List

import cvxpy as cp

from .types import ForecastHorizon, MPCConfig


def build_constraints(
    variables: Dict[str, cp.Variable],
    config: MPCConfig,
    forecast: ForecastHorizon,
    initial_soc: float,
    terminal_soc_target_override: float | None = None,
    terminal_soc_target_step_override: int | None = None,
    minimum_soc_from_step_override: int | None = None,
    minimum_soc_value_override: float | None = None,
    terminal_soc_hard_constraint: bool = False,
) -> List[cp.Constraint]:
    """Build convex MPC constraints for one horizon."""

    n = config.horizon
    b = config.battery
    dt = config.dt_hours

    charge_current = variables["charge_current_a"]
    discharge_current = variables["discharge_current_a"]
    charge_power = variables["charge_power_kw"]
    discharge_power = variables["discharge_power_kw"]
    soc = variables["soc"]
    grid_import = variables["grid_import_kw"]
    grid_export = variables["grid_export_kw"]
    pv_curtail = variables["pv_curtail_kw"]
    peak_slack = variables["peak_shaving_slack_kw"]

    constraints: List[cp.Constraint] = [soc[0] == initial_soc]

    for k in range(n):
        charge_delta_soc = b.eta_charge * charge_current[k] * dt / b.nominal_capacity_ah
        discharge_delta_soc = discharge_current[k] * dt / (b.eta_discharge * b.nominal_capacity_ah)
        constraints.append(soc[k + 1] == soc[k] + charge_delta_soc - discharge_delta_soc)
        constraints.append(charge_current[k] >= 0.0)
        constraints.append(discharge_current[k] >= 0.0)
        constraints.append(charge_power[k] == b.current_to_power_kw(1.0) * charge_current[k])
        constraints.append(discharge_power[k] == b.current_to_power_kw(1.0) * discharge_current[k])
        constraints.append(grid_import[k] >= 0.0)
        constraints.append(grid_export[k] >= 0.0)
        constraints.append(pv_curtail[k] >= 0.0)
        constraints.append(pv_curtail[k] <= forecast.pv_kw[k])
        constraints.append(peak_slack[k] >= 0.0)
        constraints.append(
            grid_import[k] - grid_export[k]
            == forecast.load_kw[k] - forecast.pv_kw[k] + pv_curtail[k] + charge_power[k] - discharge_power[k]
        )
        if forecast.buy_price[k] < 0.0 and config.block_discharge_during_negative_price:
            constraints.append(discharge_current[k] == 0.0)

    constraints.append(soc >= b.soc_min)
    constraints.append(soc <= b.soc_max)
    constraints.append(charge_current <= b.charge_current_max_a)
    constraints.append(discharge_current <= b.discharge_current_max_a)
    constraints.append(grid_import <= config.grid_import_limit_kw)
    constraints.append(grid_export <= config.grid_export_limit_kw)
    constraints.append(peak_slack == 0.0)
    if terminal_soc_hard_constraint and terminal_soc_target_override is not None:
        target_step = n if terminal_soc_target_step_override is None else terminal_soc_target_step_override
        if target_step < 1 or target_step > n:
            raise ValueError(f"terminal SOC target step {target_step} must be in [1, {n}]")
        constraints.append(soc[target_step] == terminal_soc_target_override)
    if minimum_soc_from_step_override is not None and minimum_soc_value_override is not None:
        start_step = minimum_soc_from_step_override
        min_soc = minimum_soc_value_override
        if start_step < 1 or start_step > n:
            raise ValueError(f"minimum SOC start step {start_step} must be in [1, {n}]")
        if min_soc < b.soc_min or min_soc > b.soc_max:
            raise ValueError(
                f"minimum SOC value {min_soc} must be within battery SOC bounds [{b.soc_min}, {b.soc_max}]"
            )
        constraints.append(soc[start_step : n + 1] >= min_soc)

    return constraints
