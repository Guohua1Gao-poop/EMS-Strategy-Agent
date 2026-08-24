from __future__ import annotations

from pathlib import Path

from ..controller import BESSMPCController
from ..schemas.contracts import OUTPUT_SCHEMA_VERSION, StandardizedInputData, StandardizedOutputData, load_input_json
from ..types import ForecastHorizon, MPCConfig
from ..validation import validate_input_data

_SUCCESS_STATUSES = {"optimal", "optimal_inaccurate"}
_INFEASIBLE_STATUSES = {"infeasible", "infeasible_inaccurate"}


def solve_validated_input_json(path: str | Path) -> StandardizedOutputData:
    """Load validated standardized input JSON and run the solver module."""

    input_data = validate_input_data(load_input_json(path))
    return solve_validated_input_data(input_data)


def solve_validated_input_data(data: StandardizedInputData) -> StandardizedOutputData:
    """Run the multiscale MPC solver from validated standardized input data."""

    validate_input_data(data)
    pipeline = data.pipeline
    coarse_horizon = pipeline.coarse_horizon
    coarse_forecast = ForecastHorizon(
        buy_price=data.buy_price_15min,
        sell_price=data.sell_price_15min,
        pv_kw=data.pv_15min_avg_kw,
        load_kw=data.load_15min_avg_kw,
    )
    coarse_controller = BESSMPCController(
        MPCConfig(
            horizon=coarse_horizon,
            dt_hours=pipeline.coarse_dt_hours,
            battery=data.battery,
            grid_import_limit_kw=pipeline.grid_import_limit_kw,
            grid_export_limit_kw=pipeline.grid_export_limit_kw,
            terminal_soc_target=pipeline.coarse_terminal_soc_target,
            terminal_soc_hard_constraint=True,
            demand_charge_rate=pipeline.demand_charge_rate,
            demand_charge_weight=pipeline.demand_charge_weight,
            export_penalty_weight=pipeline.export_penalty_weight,
            pv_curtailment_penalty=pipeline.pv_curtailment_penalty,
            negative_price_target_soc=pipeline.negative_price_target_soc,
            negative_price_target_weight=pipeline.negative_price_target_weight,
            block_discharge_during_negative_price=pipeline.block_discharge_during_negative_price,
            solver=pipeline.coarse_solver,
            weights=data.weights,
        )
    )
    fine_controllers: dict[int, BESSMPCController] = {}

    coarse_step_result = coarse_controller.solve_horizon(
        forecast=coarse_forecast,
        initial_soc=pipeline.initial_soc,
        terminal_soc_target_override=pipeline.coarse_terminal_soc_target,
        terminal_soc_target_step_override=(pipeline.coarse_terminal_soc_target_step or coarse_horizon),
        minimum_soc_from_step_override=pipeline.coarse_minimum_soc_from_step,
        minimum_soc_value_override=pipeline.coarse_minimum_soc_value,
        terminal_soc_hard_constraint=True,
    )
    if coarse_step_result.solver_status not in _SUCCESS_STATUSES:
        return _build_solver_output(
            data=data,
            coarse_step_result=coarse_step_result,
            target_soc_15min=coarse_step_result.soc[1:],
            refined=_empty_refined_plan(dt_hours=pipeline.fine_dt_hours, initial_soc=pipeline.initial_soc),
            block_summary=_empty_block_summary(),
            run_status="failed",
            failure_stage="coarse_plan",
            message=f"Coarse MPC plan failed with status {coarse_step_result.solver_status}.",
            processed_blocks=0,
        )

    target_soc_15min = coarse_step_result.soc[1:]
    expanded = _expand_fine_inputs(data)
    required_start_soc_by_block = _required_start_soc_by_block(data)

    charge_current_fine: list[float] = []
    discharge_current_fine: list[float] = []
    net_current_fine: list[float] = []
    charge_power_fine: list[float] = []
    discharge_power_fine: list[float] = []
    net_power_fine: list[float] = []
    pv_curtail_fine: list[float] = []
    grid_import_fine: list[float] = []
    grid_export_fine: list[float] = []
    step_cost_fine: list[float] = []
    objective_values_fine: list[float] = []
    soc_fine: list[float] = [pipeline.initial_soc]
    block_end_soc_15min: list[float] = []
    block_statuses: list[str] = []
    applied_target_soc_15min: list[float] = []
    processed_blocks = 0

    battery = data.battery
    for block_idx in range(coarse_horizon):
        start = expanded["block_starts"][block_idx]
        end = expanded["block_starts"][block_idx + 1]
        block_count = end - start
        if block_count < 1:
            return _build_solver_output(
                data=data,
                coarse_step_result=coarse_step_result,
                target_soc_15min=target_soc_15min,
                refined=_build_refined_plan(
                    expanded=expanded,
                    dt_hours=pipeline.fine_dt_hours,
                    charge_current_fine=charge_current_fine,
                    discharge_current_fine=discharge_current_fine,
                    net_current_fine=net_current_fine,
                    charge_power_fine=charge_power_fine,
                    discharge_power_fine=discharge_power_fine,
                    net_power_fine=net_power_fine,
                    pv_curtail_fine=pv_curtail_fine,
                    grid_import_fine=grid_import_fine,
                    grid_export_fine=grid_export_fine,
                    soc_fine=soc_fine,
                    step_cost_fine=step_cost_fine,
                    objective_values_fine=objective_values_fine,
                    block_statuses=block_statuses,
                    processed_steps=len(charge_current_fine),
                ),
                block_summary=_build_block_summary(
                    coarse_target_soc_15min=target_soc_15min[:processed_blocks],
                    applied_target_soc_15min=applied_target_soc_15min,
                    block_end_soc_15min=block_end_soc_15min,
                    block_statuses=block_statuses,
                ),
                run_status="failed",
                failure_stage="fine_plan",
                message=f"Coarse block {block_idx} has no fine-resolution PV/load samples.",
                processed_blocks=processed_blocks,
            )

        fine_controller = fine_controllers.get(block_count)
        if fine_controller is None:
            fine_controller = BESSMPCController(
                MPCConfig(
                    horizon=block_count,
                    dt_hours=pipeline.fine_dt_hours,
                    battery=battery,
                    grid_import_limit_kw=pipeline.grid_import_limit_kw,
                    grid_export_limit_kw=pipeline.grid_export_limit_kw,
                    terminal_soc_target=None,
                    terminal_soc_hard_constraint=False,
                    demand_charge_rate=0.0,
                    demand_charge_weight=0.0,
                    export_penalty_weight=pipeline.export_penalty_weight,
                    pv_curtailment_penalty=pipeline.pv_curtailment_penalty,
                    negative_price_target_soc=pipeline.negative_price_target_soc,
                    negative_price_target_weight=pipeline.negative_price_target_weight,
                    block_discharge_during_negative_price=pipeline.block_discharge_during_negative_price,
                    solver=pipeline.fine_solver,
                    weights=data.weights,
                )
            )
            fine_controllers[block_count] = fine_controller

        forecast_fine = ForecastHorizon(
            buy_price=expanded["buy_fine"][start:end],
            sell_price=expanded["sell_fine"][start:end],
            pv_kw=expanded["pv_fine"][start:end],
            load_kw=expanded["load_fine"][start:end],
        )
        block_initial_soc = min(battery.soc_max, max(battery.soc_min, soc_fine[-1]))
        coarse_block_target_soc = target_soc_15min[block_idx]
        max_up = battery.eta_charge * battery.charge_current_max_a * pipeline.fine_dt_hours * block_count / battery.nominal_capacity_ah
        max_down = battery.discharge_current_max_a * pipeline.fine_dt_hours * block_count / (battery.eta_discharge * battery.nominal_capacity_ah)
        min_reachable_soc = max(battery.soc_min, block_initial_soc - max_down)
        max_reachable_soc = min(battery.soc_max, block_initial_soc + max_up)
        if block_idx + 1 < coarse_horizon:
            coarse_block_target_soc = max(
                coarse_block_target_soc,
                required_start_soc_by_block[block_idx + 1],
            )
        block_target_soc = min(max(coarse_block_target_soc, min_reachable_soc), max_reachable_soc)
        applied_target_soc_15min.append(block_target_soc)

        block_result = _solve_fine_block(
            controller=fine_controller,
            forecast=forecast_fine,
            initial_soc=block_initial_soc,
            block_target_soc=block_target_soc,
            block_count=block_count,
        )
        if block_result.solver_status not in _SUCCESS_STATUSES:
            return _build_solver_output(
                data=data,
                coarse_step_result=coarse_step_result,
                target_soc_15min=target_soc_15min,
                refined=_build_refined_plan(
                    expanded=expanded,
                    dt_hours=pipeline.fine_dt_hours,
                    charge_current_fine=charge_current_fine,
                    discharge_current_fine=discharge_current_fine,
                    net_current_fine=net_current_fine,
                    charge_power_fine=charge_power_fine,
                    discharge_power_fine=discharge_power_fine,
                    net_power_fine=net_power_fine,
                    pv_curtail_fine=pv_curtail_fine,
                    grid_import_fine=grid_import_fine,
                    grid_export_fine=grid_export_fine,
                    soc_fine=soc_fine,
                    step_cost_fine=step_cost_fine,
                    objective_values_fine=objective_values_fine,
                    block_statuses=block_statuses,
                    processed_steps=len(charge_current_fine),
                ),
                block_summary=_build_block_summary(
                    coarse_target_soc_15min=target_soc_15min[:processed_blocks],
                    applied_target_soc_15min=applied_target_soc_15min[:processed_blocks],
                    block_end_soc_15min=block_end_soc_15min,
                    block_statuses=block_statuses,
                ),
                run_status="failed",
                failure_stage="fine_plan",
                message=f"Fine MPC refinement failed at coarse step {block_idx} with status {block_result.solver_status}.",
                processed_blocks=processed_blocks,
            )

        block_statuses.append(block_result.solver_status)
        charge_current_fine.extend(block_result.charge_current_a)
        discharge_current_fine.extend(block_result.discharge_current_a)
        net_current_fine.extend(block_result.net_battery_current_a)
        charge_power_fine.extend(block_result.charge_power_kw)
        discharge_power_fine.extend(block_result.discharge_power_kw)
        net_power_fine.extend(block_result.net_battery_power_kw)
        pv_curtail_fine.extend(block_result.pv_curtail_kw)
        grid_import_fine.extend(block_result.grid_import_kw)
        grid_export_fine.extend(block_result.grid_export_kw)
        objective_values_fine.extend([block_result.objective_value] * block_count)
        soc_fine.extend(block_result.soc[1:])
        block_end_soc_15min.append(block_result.soc[-1])
        step_cost_fine.extend(
            [
                buy * grid_in * pipeline.fine_dt_hours - sell * grid_out * pipeline.fine_dt_hours
                for buy, sell, grid_in, grid_out in zip(
                    forecast_fine.buy_price,
                    forecast_fine.sell_price,
                    block_result.grid_import_kw,
                    block_result.grid_export_kw,
                )
            ]
        )
        processed_blocks += 1

    return _build_solver_output(
        data=data,
        coarse_step_result=coarse_step_result,
        target_soc_15min=target_soc_15min,
        refined=_build_refined_plan(
            expanded=expanded,
            dt_hours=pipeline.fine_dt_hours,
            charge_current_fine=charge_current_fine,
            discharge_current_fine=discharge_current_fine,
            net_current_fine=net_current_fine,
            charge_power_fine=charge_power_fine,
            discharge_power_fine=discharge_power_fine,
            net_power_fine=net_power_fine,
            pv_curtail_fine=pv_curtail_fine,
            grid_import_fine=grid_import_fine,
            grid_export_fine=grid_export_fine,
            soc_fine=soc_fine,
            step_cost_fine=step_cost_fine,
            objective_values_fine=objective_values_fine,
            block_statuses=block_statuses,
            processed_steps=len(charge_current_fine),
        ),
        block_summary=_build_block_summary(
            coarse_target_soc_15min=target_soc_15min,
            applied_target_soc_15min=applied_target_soc_15min,
            block_end_soc_15min=block_end_soc_15min,
            block_statuses=block_statuses,
        ),
        run_status="succeeded",
        failure_stage=None,
        message="Solver completed successfully.",
        processed_blocks=processed_blocks,
    )


def _expand_fine_inputs(data: StandardizedInputData) -> dict[str, list[float] | list[int]]:
    pipeline = data.pipeline
    pv_fine: list[float] = []
    load_fine: list[float] = []
    buy_fine: list[float] = []
    sell_fine: list[float] = []
    block_index_by_step: list[int] = []
    idx_in_block_by_step: list[int] = []
    block_starts: list[int] = [0]
    for block_idx in range(pipeline.coarse_horizon):
        block_count = len(data.pv_by_block_kw[block_idx])
        pv_fine.extend(data.pv_by_block_kw[block_idx])
        load_fine.extend(data.load_by_block_kw[block_idx])
        buy_fine.extend([data.buy_price_15min[block_idx]] * block_count)
        sell_fine.extend([data.sell_price_15min[block_idx]] * block_count)
        block_index_by_step.extend([block_idx] * block_count)
        idx_in_block_by_step.extend(list(range(block_count)))
        block_starts.append(block_starts[-1] + block_count)
    return {
        "pv_fine": pv_fine,
        "load_fine": load_fine,
        "buy_fine": buy_fine,
        "sell_fine": sell_fine,
        "block_index_by_step": block_index_by_step,
        "idx_in_block_by_step": idx_in_block_by_step,
        "block_starts": block_starts,
    }


def _required_start_soc_by_block(data: StandardizedInputData) -> list[float]:
    battery = data.battery
    fine_dt_hours = data.pipeline.fine_dt_hours
    grid_import_limit_kw = data.pipeline.grid_import_limit_kw
    required_start_soc: list[float] = []
    for pv_block, load_block in zip(data.pv_by_block_kw, data.load_by_block_kw):
        overload_delta_soc = sum(
            max(load_kw - pv_kw - grid_import_limit_kw, 0.0)
            * 1000.0
            / battery.nominal_voltage_v
            * fine_dt_hours
            / (battery.eta_discharge * battery.nominal_capacity_ah)
            for pv_kw, load_kw in zip(pv_block, load_block)
        )
        required_start_soc.append(min(battery.soc_max, battery.soc_min + overload_delta_soc))
    return required_start_soc


def _build_refined_plan(
    expanded: dict[str, list[float] | list[int]],
    dt_hours: float,
    charge_current_fine: list[float],
    discharge_current_fine: list[float],
    net_current_fine: list[float],
    charge_power_fine: list[float],
    discharge_power_fine: list[float],
    net_power_fine: list[float],
    pv_curtail_fine: list[float],
    grid_import_fine: list[float],
    grid_export_fine: list[float],
    soc_fine: list[float],
    step_cost_fine: list[float],
    objective_values_fine: list[float],
    block_statuses: list[str],
    processed_steps: int,
) -> dict[str, object]:
    time_index = list(range(processed_steps))
    return {
        "dt_hours": dt_hours,
        "time_index": time_index,
        "forecast_inputs": {
            "buy_price": expanded["buy_fine"][:processed_steps],
            "sell_price": expanded["sell_fine"][:processed_steps],
            "pv_kw": expanded["pv_fine"][:processed_steps],
            "load_kw": expanded["load_fine"][:processed_steps],
        },
        "strategy": {
            "charge_current_a": charge_current_fine,
            "discharge_current_a": discharge_current_fine,
            "net_battery_current_a": net_current_fine,
            "charge_power_kw": charge_power_fine,
            "discharge_power_kw": discharge_power_fine,
            "net_battery_power_kw": net_power_fine,
            "pv_curtail_kw": pv_curtail_fine,
        },
        "battery_trajectory": {
            "soc": soc_fine,
        },
        "grid_interaction": {
            "grid_import_kw": grid_import_fine,
            "grid_export_kw": grid_export_fine,
        },
        "cost_breakdown": {
            "step_net_grid_energy_costs": step_cost_fine,
            "total_net_grid_energy_cost": sum(step_cost_fine),
            "objective_values": objective_values_fine,
        },
        "status": {
            "solver_statuses": block_statuses,
        },
        "buy_price": expanded["buy_fine"][:processed_steps],
        "sell_price": expanded["sell_fine"][:processed_steps],
        "pv_kw": expanded["pv_fine"][:processed_steps],
        "load_kw": expanded["load_fine"][:processed_steps],
        "charge_current_a": charge_current_fine,
        "discharge_current_a": discharge_current_fine,
        "net_battery_current_a": net_current_fine,
        "charge_power_kw": charge_power_fine,
        "discharge_power_kw": discharge_power_fine,
        "net_battery_power_kw": net_power_fine,
        "pv_curtail_kw": pv_curtail_fine,
        "grid_import_kw": grid_import_fine,
        "grid_export_kw": grid_export_fine,
        "soc": soc_fine,
        "step_net_grid_energy_costs": step_cost_fine,
        "objective_values": objective_values_fine,
        "solver_statuses": block_statuses,
        "block_index_by_step": expanded["block_index_by_step"][:processed_steps],
        "idx_in_block_by_step": expanded["idx_in_block_by_step"][:processed_steps],
    }


def _empty_refined_plan(dt_hours: float, initial_soc: float) -> dict[str, object]:
    return _build_refined_plan(
        expanded={
            "buy_fine": [],
            "sell_fine": [],
            "pv_fine": [],
            "load_fine": [],
            "block_index_by_step": [],
            "idx_in_block_by_step": [],
        },
        dt_hours=dt_hours,
        charge_current_fine=[],
        discharge_current_fine=[],
        net_current_fine=[],
        charge_power_fine=[],
        discharge_power_fine=[],
        net_power_fine=[],
        pv_curtail_fine=[],
        grid_import_fine=[],
        grid_export_fine=[],
        soc_fine=[initial_soc],
        step_cost_fine=[],
        objective_values_fine=[],
        block_statuses=[],
        processed_steps=0,
    )


def _build_block_summary(
    coarse_target_soc_15min: list[float],
    applied_target_soc_15min: list[float],
    block_end_soc_15min: list[float],
    block_statuses: list[str],
) -> dict[str, object]:
    return {
        "coarse_target_soc_15min": coarse_target_soc_15min,
        "applied_target_soc_15min": applied_target_soc_15min,
        "block_end_soc_15min": block_end_soc_15min,
        "block_statuses": block_statuses,
    }


def _empty_block_summary() -> dict[str, object]:
    return _build_block_summary([], [], [], [])


def _build_solver_output(
    data: StandardizedInputData,
    coarse_step_result: object,
    target_soc_15min: list[float],
    refined: dict[str, object],
    block_summary: dict[str, object],
    run_status: str,
    failure_stage: str | None,
    message: str,
    processed_blocks: int,
) -> StandardizedOutputData:
    refined_soc = refined["soc"]
    refined_costs = refined["step_net_grid_energy_costs"]
    refined_steps = len(refined["charge_current_a"])
    final_soc = refined_soc[-1] if refined_soc else data.pipeline.initial_soc
    coarse_status = getattr(coarse_step_result, "solver_status")
    summary = {
        "mode": "multiscale_refinement",
        "run_status": run_status,
        "failure_stage": failure_stage,
        "message": message,
        "coarse_solver_status": coarse_status,
        "coarse_soc_terminal": getattr(coarse_step_result, "soc")[-1],
        "processed_coarse_blocks": processed_blocks,
        "coarse_horizon": data.pipeline.coarse_horizon,
        "refined_total_steps": refined_steps,
        "refined_final_soc": final_soc,
        "refined_total_net_grid_energy_cost": sum(refined_costs),
        "max_coarse_to_applied_target_adjustment": _max_abs_difference(
            block_summary["coarse_target_soc_15min"], block_summary["applied_target_soc_15min"]
        ),
        "block_soc_target_max_abs_error": _max_abs_difference(
            block_summary["applied_target_soc_15min"], block_summary["block_end_soc_15min"]
        ),
    }
    return StandardizedOutputData(
        schema_version=OUTPUT_SCHEMA_VERSION,
        input_schema_version=data.schema_version,
        source_day=data.source_day,
        summary=summary,
        coarse_plan={
            "solver_status": coarse_status,
            "objective_value": getattr(coarse_step_result, "objective_value"),
            "soc": getattr(coarse_step_result, "soc"),
            "target_soc_15min": target_soc_15min,
            "forecast_inputs": {
                "buy_price_15min": data.buy_price_15min,
                "sell_price_15min": data.sell_price_15min,
                "pv_15min_avg_kw": data.pv_15min_avg_kw,
                "load_15min_avg_kw": data.load_15min_avg_kw,
            },
            "buy_price_15min": data.buy_price_15min,
            "sell_price_15min": data.sell_price_15min,
            "pv_15min_avg_kw": data.pv_15min_avg_kw,
            "load_15min_avg_kw": data.load_15min_avg_kw,
        },
        refined_plan=refined,
        block_summary=block_summary,
        metadata={
            "pipeline": {
                "coarse_horizon": data.pipeline.coarse_horizon,
                "coarse_dt_hours": data.pipeline.coarse_dt_hours,
                "fine_dt_hours": data.pipeline.fine_dt_hours,
                "grid_import_limit_kw": data.pipeline.grid_import_limit_kw,
                "grid_export_limit_kw": data.pipeline.grid_export_limit_kw,
                "coarse_solver": data.pipeline.coarse_solver,
                "fine_solver": data.pipeline.fine_solver,
            },
            "assumptions": [
                "Input data has already passed standardized input validation.",
                "Coarse prices are aligned by coarse step index.",
                "Fine PV/load samples are grouped into coarse blocks in source timestamp order.",
                "Fine block terminal SOC targets may be clipped to reachable bounds to preserve feasibility.",
                "Fine refinement reserves enough terminal SOC to cover the next block's grid-cap overload energy.",
                "If a fine block is infeasible under a hard terminal SOC target, the same target is retried as a soft objective.",
                "Grid import and export are enforced as hard power limits for every step.",
            ],
        },
    )


def _solve_fine_block(
    controller: BESSMPCController,
    forecast: ForecastHorizon,
    initial_soc: float,
    block_target_soc: float,
    block_count: int,
):
    block_result = controller.solve_horizon(
        forecast=forecast,
        initial_soc=initial_soc,
        terminal_soc_target_override=block_target_soc,
        terminal_soc_target_step_override=block_count,
        terminal_soc_hard_constraint=True,
    )
    if block_result.solver_status in _SUCCESS_STATUSES:
        return block_result
    if block_result.solver_status not in _INFEASIBLE_STATUSES:
        return block_result
    relaxed_result = controller.solve_horizon(
        forecast=forecast,
        initial_soc=initial_soc,
        terminal_soc_target_override=block_target_soc,
        terminal_soc_target_step_override=block_count,
        terminal_soc_hard_constraint=False,
    )
    return relaxed_result


def _max_abs_difference(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    return max(abs(a - b) for a, b in zip(left, right))
