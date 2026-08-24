from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import cvxpy as cp

from .constraints import build_constraints
from .objective import build_objective
from .types import ForecastHorizon, MPCConfig, UserIntent


@dataclass(frozen=True)
class MPCModel:
    """Container for a cvxpy MPC problem and its variables."""

    problem: cp.Problem
    variables: Dict[str, cp.Variable]


def build_mpc_model(
    config: MPCConfig,
    forecast: ForecastHorizon,
    initial_soc: float,
    intent: UserIntent,
    previous_net_battery_current_a: float = 0.0,
    terminal_soc_target_override: float | None = None,
    terminal_soc_target_step_override: int | None = None,
    minimum_soc_from_step_override: int | None = None,
    minimum_soc_value_override: float | None = None,
    terminal_soc_hard_constraint: bool = False,
) -> MPCModel:
    """Create a convex MPC optimization problem for one horizon."""

    forecast.validate(config.horizon)
    variables: Dict[str, cp.Variable] = {
        "charge_current_a": cp.Variable(config.horizon, nonneg=True),
        "discharge_current_a": cp.Variable(config.horizon, nonneg=True),
        "charge_power_kw": cp.Variable(config.horizon, nonneg=True),
        "discharge_power_kw": cp.Variable(config.horizon, nonneg=True),
        "soc": cp.Variable(config.horizon + 1),
        "grid_import_kw": cp.Variable(config.horizon, nonneg=True),
        "grid_export_kw": cp.Variable(config.horizon, nonneg=True),
        "pv_curtail_kw": cp.Variable(config.horizon, nonneg=True),
        "peak_shaving_slack_kw": cp.Variable(config.horizon, nonneg=True),
    }

    objective = cp.Minimize(
        build_objective(
            variables=variables,
            config=config,
            forecast=forecast,
            initial_soc=initial_soc,
            previous_net_battery_current_a=previous_net_battery_current_a,
            terminal_soc_target_override=terminal_soc_target_override,
            terminal_soc_target_step_override=terminal_soc_target_step_override,
        )
    )
    constraints = build_constraints(
        variables=variables,
        config=config,
        forecast=forecast,
        initial_soc=initial_soc,
        terminal_soc_target_override=terminal_soc_target_override,
        terminal_soc_target_step_override=terminal_soc_target_step_override,
        minimum_soc_from_step_override=minimum_soc_from_step_override,
        minimum_soc_value_override=minimum_soc_value_override,
        terminal_soc_hard_constraint=terminal_soc_hard_constraint,
    )
    return MPCModel(problem=cp.Problem(objective, constraints), variables=variables)
