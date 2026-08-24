from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..schemas.contracts import OUTPUT_SCHEMA_VERSION, StandardizedOutputData, load_output_json
from .common import (
    ValidationError,
    ValidationReport,
    add_issue,
    check_required_fields,
    require_list,
    require_mapping,
    require_number,
    require_str,
)

_SUMMARY_FIELDS = (
    "mode",
    "coarse_solver_status",
    "refined_total_steps",
    "refined_final_soc",
    "refined_total_net_grid_energy_cost",
    "run_status",
)
_COARSE_FIELDS = (
    "solver_status",
    "objective_value",
    "soc",
    "target_soc_15min",
    "buy_price_15min",
    "sell_price_15min",
    "pv_15min_avg_kw",
    "load_15min_avg_kw",
)
_REFINED_FIELDS = (
    "dt_hours",
    "buy_price",
    "sell_price",
    "pv_kw",
    "load_kw",
    "charge_current_a",
    "discharge_current_a",
    "net_battery_current_a",
    "charge_power_kw",
    "discharge_power_kw",
    "net_battery_power_kw",
    "grid_import_kw",
    "grid_export_kw",
    "soc",
    "step_net_grid_energy_costs",
    "solver_statuses",
    "block_index_by_step",
    "idx_in_block_by_step",
)
_BLOCK_FIELDS = (
    "coarse_target_soc_15min",
    "applied_target_soc_15min",
    "block_end_soc_15min",
    "block_statuses",
)
_VALID_SOLVER_STATUSES = {"optimal", "optimal_inaccurate", "solver_error", "user_limit"}
_VALID_RUN_STATUSES = {"succeeded", "failed"}


def validate_output_payload(payload: Any) -> ValidationReport:
    report = ValidationReport(target="output_json")
    root = require_mapping(payload, "$", report)
    if root is None:
        return report

    check_required_fields(root, ("schema_version", "input_schema_version", "source_day", "summary", "coarse_plan", "refined_plan", "block_summary"), "$", report)
    schema_version = require_str(root.get("schema_version"), "$.schema_version", report)
    if schema_version is not None and schema_version != OUTPUT_SCHEMA_VERSION:
        add_issue(report, "error", "$.schema_version", f"Unsupported schema version {schema_version!r}.", "schema_version")
    require_str(root.get("input_schema_version"), "$.input_schema_version", report)
    require_str(root.get("source_day"), "$.source_day", report)

    summary = require_mapping(root.get("summary"), "$.summary", report)
    coarse = require_mapping(root.get("coarse_plan"), "$.coarse_plan", report)
    refined = require_mapping(root.get("refined_plan"), "$.refined_plan", report)
    block = require_mapping(root.get("block_summary"), "$.block_summary", report)

    coarse_horizon: int | None = None
    refined_steps: int | None = None
    block_count: int | None = None
    run_status: str | None = None

    if summary is not None:
        run_status = _validate_summary(summary, report)
    if coarse is not None:
        coarse_horizon = _validate_coarse_plan(coarse, report)
    if refined is not None:
        refined_steps = _validate_refined_plan(refined, report)
    if block is not None:
        block_count = _validate_block_summary(block, report)

    if summary is not None and refined_steps is not None:
        value = require_number(summary.get("refined_total_steps"), "$.summary.refined_total_steps", report)
        if value is not None and int(value) == value and int(value) != refined_steps:
            add_issue(report, "error", "$.summary.refined_total_steps", "Summary refined_total_steps does not match refined trajectory length.", "summary_mismatch")

    if summary is not None and refined is not None:
        final_soc = require_number(summary.get("refined_final_soc"), "$.summary.refined_final_soc", report)
        soc = _read_number_array(refined.get("soc"))
        if final_soc is not None and soc is not None and soc and abs(soc[-1] - final_soc) > 1e-6:
            add_issue(report, "error", "$.summary.refined_final_soc", "Summary final SOC does not match refined_plan.soc[-1].", "summary_mismatch")
        total_cost = require_number(summary.get("refined_total_net_grid_energy_cost"), "$.summary.refined_total_net_grid_energy_cost", report)
        costs = _read_number_array(refined.get("step_net_grid_energy_costs"))
        if total_cost is not None and costs is not None and abs(sum(costs) - total_cost) > 1e-6:
            add_issue(report, "error", "$.summary.refined_total_net_grid_energy_cost", "Summary total cost does not match summed step costs.", "summary_mismatch")

    if coarse is not None:
        _validate_coarse_nested_consistency(coarse, report)
    if refined is not None:
        _validate_refined_nested_consistency(refined, report)

    if (
        coarse_horizon is not None
        and block_count is not None
        and run_status == "succeeded"
        and coarse_horizon != block_count
    ):
        add_issue(report, "error", "$.block_summary", "Block summary length must match coarse horizon length.", "length")

    if block is not None and summary is not None:
        coarse_solver_status = require_str(summary.get("coarse_solver_status"), "$.summary.coarse_solver_status", report)
        coarse_plan_status = require_str(coarse.get("solver_status") if coarse is not None else None, "$.coarse_plan.solver_status", report)
        if coarse_solver_status is not None and coarse_plan_status is not None and coarse_solver_status != coarse_plan_status:
            add_issue(report, "error", "$.summary.coarse_solver_status", "Summary coarse solver status must match coarse_plan.solver_status.", "summary_mismatch")

    return report


def validate_output_data(data: StandardizedOutputData) -> StandardizedOutputData:
    report = validate_output_payload(data.to_dict())
    if not report.is_valid:
        raise ValidationError(report)
    return data


def validate_output_json(path: str | Path) -> StandardizedOutputData:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    report = validate_output_payload(payload)
    if not report.is_valid:
        raise ValidationError(report)
    return load_output_json(path)


def output_validation_report_from_json(path: str | Path) -> ValidationReport:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_output_payload(payload)


def _validate_summary(payload: dict[str, Any], report: ValidationReport) -> str | None:
    check_required_fields(payload, _SUMMARY_FIELDS, "$.summary", report)
    require_str(payload.get("mode"), "$.summary.mode", report)
    run_status = require_str(payload.get("run_status"), "$.summary.run_status", report)
    if run_status is not None and run_status not in _VALID_RUN_STATUSES:
        add_issue(report, "error", "$.summary.run_status", "Unexpected run status.", "run_status")
    status = require_str(payload.get("coarse_solver_status"), "$.summary.coarse_solver_status", report)
    if status is not None and status not in _VALID_SOLVER_STATUSES:
        add_issue(report, "error", "$.summary.coarse_solver_status", "Unexpected solver status.", "solver_status")
    steps = require_number(payload.get("refined_total_steps"), "$.summary.refined_total_steps", report)
    if steps is not None and (steps < 0 or int(steps) != steps):
        add_issue(report, "error", "$.summary.refined_total_steps", "Value must be a non-negative integer.", "range")
    final_soc = require_number(payload.get("refined_final_soc"), "$.summary.refined_final_soc", report)
    if final_soc is not None and not 0.0 <= final_soc <= 1.0:
        add_issue(report, "error", "$.summary.refined_final_soc", "SOC must be within [0, 1].", "range")
    require_number(payload.get("refined_total_net_grid_energy_cost"), "$.summary.refined_total_net_grid_energy_cost", report)
    if payload.get("failure_stage") is not None:
        require_str(payload.get("failure_stage"), "$.summary.failure_stage", report)
    if payload.get("message") is not None:
        require_str(payload.get("message"), "$.summary.message", report)
    if payload.get("processed_coarse_blocks") is not None:
        require_number(payload.get("processed_coarse_blocks"), "$.summary.processed_coarse_blocks", report)
    if payload.get("coarse_horizon") is not None:
        require_number(payload.get("coarse_horizon"), "$.summary.coarse_horizon", report)
    return run_status


def _validate_coarse_plan(payload: dict[str, Any], report: ValidationReport) -> int | None:
    check_required_fields(payload, _COARSE_FIELDS, "$.coarse_plan", report)
    status = require_str(payload.get("solver_status"), "$.coarse_plan.solver_status", report)
    if status is not None and status not in _VALID_SOLVER_STATUSES:
        add_issue(report, "error", "$.coarse_plan.solver_status", "Unexpected solver status.", "solver_status")
    require_number(payload.get("objective_value"), "$.coarse_plan.objective_value", report)
    soc = _validate_number_array(payload.get("soc"), "$.coarse_plan.soc", report)
    target = _validate_number_array(payload.get("target_soc_15min"), "$.coarse_plan.target_soc_15min", report)
    buy = _validate_number_array(payload.get("buy_price_15min"), "$.coarse_plan.buy_price_15min", report)
    sell = _validate_number_array(payload.get("sell_price_15min"), "$.coarse_plan.sell_price_15min", report)
    pv = _validate_number_array(payload.get("pv_15min_avg_kw"), "$.coarse_plan.pv_15min_avg_kw", report)
    load = _validate_number_array(payload.get("load_15min_avg_kw"), "$.coarse_plan.load_15min_avg_kw", report)
    if payload.get("forecast_inputs") is not None:
        forecast_inputs = require_mapping(payload.get("forecast_inputs"), "$.coarse_plan.forecast_inputs", report)
        if forecast_inputs is not None:
            for field in ("buy_price_15min", "sell_price_15min", "pv_15min_avg_kw", "load_15min_avg_kw"):
                _validate_number_array(forecast_inputs.get(field), f"$.coarse_plan.forecast_inputs.{field}", report)
    horizon = len(target) if target is not None else None
    if horizon is not None:
        for path, array in (
            ("$.coarse_plan.buy_price_15min", buy),
            ("$.coarse_plan.sell_price_15min", sell),
            ("$.coarse_plan.pv_15min_avg_kw", pv),
            ("$.coarse_plan.load_15min_avg_kw", load),
        ):
            if array is not None and len(array) != horizon:
                add_issue(report, "error", path, f"Expected length {horizon}.", "length")
        if soc is not None and len(soc) != horizon + 1:
            add_issue(report, "error", "$.coarse_plan.soc", f"Expected length {horizon + 1}.", "length")
    return horizon


def _validate_coarse_nested_consistency(payload: dict[str, Any], report: ValidationReport) -> None:
    forecast_inputs = payload.get("forecast_inputs")
    if not isinstance(forecast_inputs, dict):
        return
    for field in ("buy_price_15min", "sell_price_15min", "pv_15min_avg_kw", "load_15min_avg_kw"):
        nested = _read_number_array(forecast_inputs.get(field))
        flat = _read_number_array(payload.get(field))
        if nested is not None and flat is not None and nested != flat:
            add_issue(
                report,
                "error",
                f"$.coarse_plan.forecast_inputs.{field}",
                f"Nested field {field} must match the flat field.",
                "contract_mismatch",
            )


def _validate_refined_plan(payload: dict[str, Any], report: ValidationReport) -> int | None:
    check_required_fields(payload, _REFINED_FIELDS, "$.refined_plan", report)
    dt_hours = require_number(payload.get("dt_hours"), "$.refined_plan.dt_hours", report)
    if dt_hours is not None and dt_hours <= 0.0:
        add_issue(report, "error", "$.refined_plan.dt_hours", "dt_hours must be positive.", "range")
    if payload.get("time_index") is not None:
        _validate_number_array(payload.get("time_index"), "$.refined_plan.time_index", report)
    if payload.get("forecast_inputs") is not None:
        forecast_inputs = require_mapping(payload.get("forecast_inputs"), "$.refined_plan.forecast_inputs", report)
        if forecast_inputs is not None:
            for field in ("buy_price", "sell_price", "pv_kw", "load_kw"):
                _validate_number_array(forecast_inputs.get(field), f"$.refined_plan.forecast_inputs.{field}", report)
    if payload.get("strategy") is not None:
        strategy = require_mapping(payload.get("strategy"), "$.refined_plan.strategy", report)
        if strategy is not None:
            for field in (
                "charge_current_a",
                "discharge_current_a",
                "net_battery_current_a",
                "charge_power_kw",
                "discharge_power_kw",
                "net_battery_power_kw",
            ):
                _validate_number_array(strategy.get(field), f"$.refined_plan.strategy.{field}", report)
    if payload.get("battery_trajectory") is not None:
        battery_trajectory = require_mapping(payload.get("battery_trajectory"), "$.refined_plan.battery_trajectory", report)
        if battery_trajectory is not None:
            _validate_number_array(battery_trajectory.get("soc"), "$.refined_plan.battery_trajectory.soc", report)
    if payload.get("grid_interaction") is not None:
        grid = require_mapping(payload.get("grid_interaction"), "$.refined_plan.grid_interaction", report)
        if grid is not None:
            _validate_number_array(grid.get("grid_import_kw"), "$.refined_plan.grid_interaction.grid_import_kw", report)
            _validate_number_array(grid.get("grid_export_kw"), "$.refined_plan.grid_interaction.grid_export_kw", report)
    if payload.get("cost_breakdown") is not None:
        costs = require_mapping(payload.get("cost_breakdown"), "$.refined_plan.cost_breakdown", report)
        if costs is not None:
            _validate_number_array(costs.get("step_net_grid_energy_costs"), "$.refined_plan.cost_breakdown.step_net_grid_energy_costs", report)
            _validate_number_array(costs.get("objective_values"), "$.refined_plan.cost_breakdown.objective_values", report)
            require_number(costs.get("total_net_grid_energy_cost"), "$.refined_plan.cost_breakdown.total_net_grid_energy_cost", report)
    if payload.get("status") is not None:
        status_payload = require_mapping(payload.get("status"), "$.refined_plan.status", report)
        if status_payload is not None:
            _validate_string_array(status_payload.get("solver_statuses"), "$.refined_plan.status.solver_statuses", report)
    series = {}
    for field in (
        "buy_price",
        "sell_price",
        "pv_kw",
        "load_kw",
        "charge_current_a",
        "discharge_current_a",
        "net_battery_current_a",
        "charge_power_kw",
        "discharge_power_kw",
        "net_battery_power_kw",
        "grid_import_kw",
        "grid_export_kw",
        "step_net_grid_energy_costs",
        "objective_values",
        "block_index_by_step",
        "idx_in_block_by_step",
    ):
        series[field] = _validate_number_array(payload.get(field), f"$.refined_plan.{field}", report)
    solver_statuses = _validate_string_array(payload.get("solver_statuses"), "$.refined_plan.solver_statuses", report)
    soc = _validate_number_array(payload.get("soc"), "$.refined_plan.soc", report)
    steps = None
    lengths = [len(value) for value in series.values() if value is not None]
    if lengths:
        steps = lengths[0]
        for field, value in series.items():
            if value is not None and len(value) != steps:
                add_issue(report, "error", f"$.refined_plan.{field}", f"Expected length {steps}.", "length")
        if soc is not None and len(soc) != steps + 1:
            add_issue(report, "error", "$.refined_plan.soc", f"Expected length {steps + 1}.", "length")
    for field in ("grid_import_kw", "grid_export_kw", "charge_current_a", "discharge_current_a"):
        values = series.get(field)
        if values is not None:
            for index, value in enumerate(values):
                if value < -1e-9:
                    add_issue(report, "error", f"$.refined_plan.{field}[{index}]", "Value must be non-negative.", "range")
    if soc is not None:
        for index, value in enumerate(soc):
            if not 0.0 <= value <= 1.0:
                add_issue(report, "error", f"$.refined_plan.soc[{index}]", "SOC must be within [0, 1].", "range")
    if solver_statuses is not None:
        for index, value in enumerate(solver_statuses):
            if value not in _VALID_SOLVER_STATUSES:
                add_issue(report, "error", f"$.refined_plan.solver_statuses[{index}]", "Unexpected solver status.", "solver_status")
    return steps


def _validate_refined_nested_consistency(payload: dict[str, Any], report: ValidationReport) -> None:
    nested_sections = {
        "forecast_inputs": ("buy_price", "sell_price", "pv_kw", "load_kw"),
        "strategy": (
            "charge_current_a",
            "discharge_current_a",
            "net_battery_current_a",
            "charge_power_kw",
            "discharge_power_kw",
            "net_battery_power_kw",
        ),
        "battery_trajectory": ("soc",),
        "grid_interaction": ("grid_import_kw", "grid_export_kw"),
        "cost_breakdown": ("step_net_grid_energy_costs", "objective_values"),
        "status": ("solver_statuses",),
    }
    for section_name, keys in nested_sections.items():
        section = payload.get(section_name)
        if not isinstance(section, dict):
            continue
        for key in keys:
            if key == "solver_statuses":
                nested = _read_string_array(section.get(key))
                flat = _read_string_array(payload.get(key))
            else:
                nested = _read_number_array(section.get(key))
                flat = _read_number_array(payload.get(key))
            if nested is not None and flat is not None and nested != flat:
                add_issue(
                    report,
                    "error",
                    f"$.refined_plan.{section_name}.{key}",
                    f"Nested field {key} must match the flat field.",
                    "contract_mismatch",
                )


def _validate_block_summary(payload: dict[str, Any], report: ValidationReport) -> int | None:
    check_required_fields(payload, _BLOCK_FIELDS, "$.block_summary", report)
    coarse = _validate_number_array(payload.get("coarse_target_soc_15min"), "$.block_summary.coarse_target_soc_15min", report)
    applied = _validate_number_array(payload.get("applied_target_soc_15min"), "$.block_summary.applied_target_soc_15min", report)
    end = _validate_number_array(payload.get("block_end_soc_15min"), "$.block_summary.block_end_soc_15min", report)
    statuses = _validate_string_array(payload.get("block_statuses"), "$.block_summary.block_statuses", report)
    lengths = [len(value) for value in (coarse, applied, end, statuses) if value is not None]
    if lengths:
        count = lengths[0]
        for path, value in (
            ("$.block_summary.coarse_target_soc_15min", coarse),
            ("$.block_summary.applied_target_soc_15min", applied),
            ("$.block_summary.block_end_soc_15min", end),
            ("$.block_summary.block_statuses", statuses),
        ):
            if value is not None and len(value) != count:
                add_issue(report, "error", path, f"Expected length {count}.", "length")
        return count
    return None


def _validate_number_array(value: Any, path: str, report: ValidationReport) -> list[float] | None:
    array = require_list(value, path, report)
    if array is None:
        return None
    result: list[float] = []
    for index, item in enumerate(array):
        number = require_number(item, f"{path}[{index}]", report)
        if number is not None:
            result.append(number)
    return result


def _validate_string_array(value: Any, path: str, report: ValidationReport) -> list[str] | None:
    array = require_list(value, path, report)
    if array is None:
        return None
    result: list[str] = []
    for index, item in enumerate(array):
        string_value = require_str(item, f"{path}[{index}]", report)
        if string_value is not None:
            result.append(string_value)
    return result


def _read_number_array(value: Any) -> list[float] | None:
    if not isinstance(value, list):
        return None
    result: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        result.append(float(item))
    return result


def _read_string_array(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            return None
        result.append(item)
    return result
