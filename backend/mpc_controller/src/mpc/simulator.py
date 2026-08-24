from __future__ import annotations

from typing import Sequence

from .controller import BESSMPCController
from .types import ForecastHorizon, MPCConfig, SimulationResult, UserIntent


def simulate_receding_horizon(
    controller: BESSMPCController,
    config: MPCConfig,
    initial_soc: float,
    buy_price: Sequence[float],
    sell_price: Sequence[float],
    pv_kw: Sequence[float],
    load_kw: Sequence[float],
    intent: UserIntent | None = None,
    control_steps: int | None = None,
    allow_padding: bool = True,
    terminal_soc_deadline_step: int | None = None,
) -> SimulationResult:
    """Run a closed-loop receding-horizon simulation over a full time series."""

    length = len(buy_price)
    if not all(len(series) == length for series in (sell_price, pv_kw, load_kw)):
        raise ValueError("All time series must have the same length.")
    if length < config.horizon:
        raise ValueError("Time series length must be at least as long as the MPC horizon.")
    total_steps = length if control_steps is None else control_steps
    if total_steps < 1 or total_steps > length:
        raise ValueError(f"control_steps must be within [1, {length}]")
    if terminal_soc_deadline_step is not None:
        if terminal_soc_deadline_step < 1 or terminal_soc_deadline_step > total_steps:
            raise ValueError(f"terminal_soc_deadline_step must be within [1, {total_steps}]")
        if config.terminal_soc_target is None:
            raise ValueError(
                "terminal_soc_deadline_step requires config.terminal_soc_target to be configured."
            )
    if not config.battery.soc_min <= initial_soc <= config.battery.soc_max:
        raise ValueError(
            f"initial_soc {initial_soc} must be within "
            f"[{config.battery.soc_min}, {config.battery.soc_max}]"
        )

    battery = config.battery
    dt = config.dt_hours

    soc = [initial_soc]
    charge_current = []
    discharge_current = []
    net_current = []
    charge_power = []
    discharge_power = []
    net_power = []
    pv_curtail = []
    grid_import = []
    grid_export = []
    step_net_grid_energy_costs = []
    objective_values = []
    solver_statuses = []
    step_results = []

    previous_net_current = 0.0
    for t in range(total_steps):
        remaining_steps = length - t
        terminal_soc_target, terminal_soc_hard_constraint = _effective_terminal_soc_target(
            current_soc=soc[-1],
            configured_target=config.terminal_soc_target,
            hard_constraint_enabled=config.terminal_soc_hard_constraint,
            remaining_steps=remaining_steps,
            horizon=config.horizon,
        )
        terminal_soc_target_step = None
        if terminal_soc_deadline_step is not None:
            steps_to_deadline = terminal_soc_deadline_step - t
            if 1 <= steps_to_deadline <= config.horizon:
                terminal_soc_target = config.terminal_soc_target
                terminal_soc_hard_constraint = config.terminal_soc_hard_constraint
                terminal_soc_target_step = steps_to_deadline
            else:
                terminal_soc_target = None
                terminal_soc_hard_constraint = False
        horizon = ForecastHorizon(
            buy_price=_window(buy_price, t, config.horizon, allow_padding=allow_padding),
            sell_price=_window(sell_price, t, config.horizon, allow_padding=allow_padding),
            pv_kw=_window(pv_kw, t, config.horizon, allow_padding=allow_padding),
            load_kw=_window(load_kw, t, config.horizon, allow_padding=allow_padding),
        )
        step = controller.solve_horizon(
            forecast=horizon,
            initial_soc=soc[-1],
            intent=intent,
            previous_net_battery_current_a=previous_net_current,
            terminal_soc_target_override=terminal_soc_target,
            terminal_soc_target_step_override=terminal_soc_target_step,
            terminal_soc_hard_constraint=terminal_soc_hard_constraint,
        )
        step_results.append(step)
        charge_current.append(step.applied_charge_current_a)
        discharge_current.append(step.applied_discharge_current_a)
        net_current.append(step.applied_net_battery_current_a)
        charge_power.append(step.applied_charge_power_kw)
        discharge_power.append(step.applied_discharge_power_kw)
        net_power.append(step.applied_net_battery_power_kw)
        pv_curtail.append(step.pv_curtail_kw[0])
        grid_import.append(step.grid_import_kw[0])
        grid_export.append(step.grid_export_kw[0])
        step_net_grid_energy_costs.append(
            float(buy_price[t]) * step.grid_import_kw[0] * dt
            - float(sell_price[t]) * step.grid_export_kw[0] * dt
        )
        objective_values.append(step.objective_value)
        solver_statuses.append(step.solver_status)

        delta_soc = (
            battery.eta_charge * step.applied_charge_current_a * dt / battery.nominal_capacity_ah
            - step.applied_discharge_current_a * dt / (battery.eta_discharge * battery.nominal_capacity_ah)
        )
        next_soc = soc[-1] + delta_soc
        next_soc = max(battery.soc_min, min(battery.soc_max, next_soc))
        soc.append(next_soc)
        previous_net_current = step.applied_net_battery_current_a

    return SimulationResult(
        soc=soc,
        charge_current_a=charge_current,
        discharge_current_a=discharge_current,
        net_battery_current_a=net_current,
        charge_power_kw=charge_power,
        discharge_power_kw=discharge_power,
        net_battery_power_kw=net_power,
        pv_curtail_kw=pv_curtail,
        grid_import_kw=grid_import,
        grid_export_kw=grid_export,
        step_net_grid_energy_costs=step_net_grid_energy_costs,
        total_net_grid_energy_cost=sum(step_net_grid_energy_costs),
        objective_values=objective_values,
        solver_statuses=solver_statuses,
        step_results=step_results,
    )


def _window(values: Sequence[float], start: int, horizon: int, allow_padding: bool) -> list[float]:
    window = [float(value) for value in values[start : start + horizon]]
    if not window:
        raise ValueError("Cannot build a prediction window from an empty series.")
    if len(window) < horizon:
        if not allow_padding:
            raise ValueError(
                f"Insufficient data for an unpadded horizon at step {start}: "
                f"need {horizon}, got {len(window)}."
            )
        window.extend([window[-1]] * (horizon - len(window)))
    return window


def _effective_terminal_soc_target(
    current_soc: float,
    configured_target: float | None,
    hard_constraint_enabled: bool,
    remaining_steps: int,
    horizon: int,
) -> tuple[float | None, bool]:
    if configured_target is None:
        return None, False
    if remaining_steps <= horizon:
        return configured_target, hard_constraint_enabled
    ramp_start_steps = 3 * horizon
    if remaining_steps >= ramp_start_steps:
        return current_soc, False
    progress = (ramp_start_steps - remaining_steps) / float(ramp_start_steps - horizon)
    return current_soc + progress * (configured_target - current_soc), hard_constraint_enabled
