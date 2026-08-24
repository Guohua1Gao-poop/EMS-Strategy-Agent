from __future__ import annotations

from math import isfinite
from typing import List

import cvxpy as cp

from .model import build_mpc_model
from .types import ForecastHorizon, MPCConfig, MPCStepResult, UserIntent


class BESSMPCController:
    """Receding-horizon MPC controller for battery scheduling."""

    def __init__(self, config: MPCConfig) -> None:
        self.config = config

    def solve_horizon(
        self,
        forecast: ForecastHorizon,
        initial_soc: float,
        intent: UserIntent | None = None,
        previous_net_battery_current_a: float = 0.0,
        terminal_soc_target_override: float | None = None,
        terminal_soc_target_step_override: int | None = None,
        minimum_soc_from_step_override: int | None = None,
        minimum_soc_value_override: float | None = None,
        terminal_soc_hard_constraint: bool = False,
    ) -> MPCStepResult:
        """Solve one MPC horizon and return the optimal trajectories."""

        intent = intent or UserIntent()
        self._validate_initial_soc(initial_soc)
        model = build_mpc_model(
            config=self.config,
            forecast=forecast,
            initial_soc=initial_soc,
            intent=intent,
            previous_net_battery_current_a=previous_net_battery_current_a,
            terminal_soc_target_override=terminal_soc_target_override,
            terminal_soc_target_step_override=terminal_soc_target_step_override,
            minimum_soc_from_step_override=minimum_soc_from_step_override,
            minimum_soc_value_override=minimum_soc_value_override,
            terminal_soc_hard_constraint=terminal_soc_hard_constraint,
        )

        try:
            solve_kwargs = {"solver": getattr(cp, self.config.solver), "warm_start": True}
            if self.config.solver.upper() == "OSQP":
                solve_kwargs.update(
                    {
                        "max_iter": 50000,
                        "eps_abs": 1e-5,
                        "eps_rel": 1e-5,
                        "polishing": True,
                    }
                )
            model.problem.solve(**solve_kwargs)
        except cp.SolverError:
            return self._fallback_result(initial_soc=initial_soc, forecast=forecast, status="solver_error")

        status = str(model.problem.status)
        if status not in {"optimal", "optimal_inaccurate"}:
            if self.config.fallback_to_idle_on_failure:
                return self._fallback_result(initial_soc=initial_soc, forecast=forecast, status=status)
            raise RuntimeError(f"MPC solve failed with status {status}")

        try:
            charge_current = _to_float_list(model.variables["charge_current_a"].value)
            discharge_current = _to_float_list(model.variables["discharge_current_a"].value)
            charge_power = _to_float_list(model.variables["charge_power_kw"].value)
            discharge_power = _to_float_list(model.variables["discharge_power_kw"].value)
            soc = _to_float_list(model.variables["soc"].value)
            grid_import = _to_float_list(model.variables["grid_import_kw"].value)
            grid_export = _to_float_list(model.variables["grid_export_kw"].value)
            pv_curtail = _to_float_list(model.variables["pv_curtail_kw"].value)
            peak_slack = _to_float_list(model.variables["peak_shaving_slack_kw"].value)
            objective_value = float(model.problem.value)
        except RuntimeError:
            return self._fallback_result(initial_soc=initial_soc, forecast=forecast, status="invalid_solver_output")
        if not isfinite(objective_value):
            return self._fallback_result(initial_soc=initial_soc, forecast=forecast, status="non_finite_objective")

        net_current = [d - c for c, d in zip(charge_current, discharge_current)]
        net_power = [d - c for c, d in zip(charge_power, discharge_power)]
        net_grid_energy_cost = self._net_grid_energy_cost(
            buy_price=forecast.buy_price,
            sell_price=forecast.sell_price,
            grid_import=grid_import,
            grid_export=grid_export,
        )

        return MPCStepResult(
            charge_current_a=charge_current,
            discharge_current_a=discharge_current,
            net_battery_current_a=net_current,
            charge_power_kw=charge_power,
            discharge_power_kw=discharge_power,
            net_battery_power_kw=net_power,
            pv_curtail_kw=pv_curtail,
            soc=soc,
            grid_import_kw=grid_import,
            grid_export_kw=grid_export,
            peak_shaving_slack_kw=peak_slack,
            net_grid_energy_cost=net_grid_energy_cost,
            objective_value=objective_value,
            solver_status=status,
            applied_charge_current_a=charge_current[0],
            applied_discharge_current_a=discharge_current[0],
            applied_net_battery_current_a=net_current[0],
            applied_charge_power_kw=charge_power[0],
            applied_discharge_power_kw=discharge_power[0],
            applied_net_battery_power_kw=net_power[0],
        )

    def _validate_initial_soc(self, initial_soc: float) -> None:
        if not self.config.battery.soc_min <= initial_soc <= self.config.battery.soc_max:
            raise ValueError(
                f"initial_soc {initial_soc} must be within "
                f"[{self.config.battery.soc_min}, {self.config.battery.soc_max}]"
            )

    def _fallback_result(
        self,
        initial_soc: float,
        forecast: ForecastHorizon,
        status: str,
    ) -> MPCStepResult:
        n = self.config.horizon
        residual = [max(load - pv, 0.0) for load, pv in zip(forecast.load_kw, forecast.pv_kw)]
        export = [max(pv - load, 0.0) for load, pv in zip(forecast.load_kw, forecast.pv_kw)]
        net_grid_energy_cost = self._net_grid_energy_cost(
            buy_price=forecast.buy_price,
            sell_price=forecast.sell_price,
            grid_import=residual,
            grid_export=export,
        )
        return MPCStepResult(
            charge_current_a=[0.0] * n,
            discharge_current_a=[0.0] * n,
            net_battery_current_a=[0.0] * n,
            charge_power_kw=[0.0] * n,
            discharge_power_kw=[0.0] * n,
            net_battery_power_kw=[0.0] * n,
            pv_curtail_kw=[0.0] * n,
            soc=[initial_soc] * (n + 1),
            grid_import_kw=residual,
            grid_export_kw=export,
            peak_shaving_slack_kw=[0.0] * n,
            net_grid_energy_cost=net_grid_energy_cost,
            objective_value=float("inf"),
            solver_status=status,
            applied_charge_current_a=0.0,
            applied_discharge_current_a=0.0,
            applied_net_battery_current_a=0.0,
            applied_charge_power_kw=0.0,
            applied_discharge_power_kw=0.0,
            applied_net_battery_power_kw=0.0,
        )

    def _net_grid_energy_cost(
        self,
        buy_price: object,
        sell_price: object,
        grid_import: List[float],
        grid_export: List[float],
    ) -> float:
        dt = self.config.dt_hours
        import_cost = sum(float(price) * power for price, power in zip(buy_price, grid_import)) * dt
        export_revenue = sum(float(price) * power for price, power in zip(sell_price, grid_export)) * dt
        return float(import_cost - export_revenue)


def _to_float_list(values: object) -> List[float]:
    if values is None:
        raise RuntimeError("Solver returned no values.")
    result = [float(v) for v in values]
    if any(not isfinite(v) for v in result):
        raise RuntimeError("Solver returned non-finite values.")
    return result
