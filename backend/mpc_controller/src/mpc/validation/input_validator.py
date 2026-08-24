from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ..schemas.contracts import INPUT_SCHEMA_VERSION, StandardizedInputData, load_input_json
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

_INPUT_FIELDS = (
    "schema_version",
    "source_day",
    "battery",
    "weights",
    "pipeline",
    "buy_price_15min",
    "sell_price_15min",
    "pv_15min_avg_kw",
    "load_15min_avg_kw",
    "pv_by_block_kw",
    "load_by_block_kw",
)

_UNIT_EXPECTATIONS = {
    "buy_price_15min": "currency_per_kwh",
    "sell_price_15min": "currency_per_kwh",
    "pv_15min_avg_kw": "kW",
    "load_15min_avg_kw": "kW",
    "pv_by_block_kw": "kW",
    "load_by_block_kw": "kW",
}


def validate_input_payload(payload: Any) -> ValidationReport:
    report = ValidationReport(target="input_json")
    root = require_mapping(payload, "$", report)
    if root is None:
        return report

    check_required_fields(root, _INPUT_FIELDS, "$", report)
    schema_version = require_str(root.get("schema_version"), "$.schema_version", report)
    if schema_version is not None and schema_version != INPUT_SCHEMA_VERSION:
        add_issue(report, "error", "$.schema_version", f"Unsupported schema version {schema_version!r}.", "schema_version")

    source_day = require_str(root.get("source_day"), "$.source_day", report)
    if source_day is not None:
        try:
            datetime.strptime(source_day, "%Y-%m-%d")
        except ValueError:
            add_issue(report, "error", "$.source_day", "Expected YYYY-MM-DD.", "date_format")

    battery = require_mapping(root.get("battery"), "$.battery", report)
    if battery is not None:
        _validate_battery(battery, report)

    weights = require_mapping(root.get("weights"), "$.weights", report)
    if weights is not None:
        _validate_weights(weights, report)

    pipeline = require_mapping(root.get("pipeline"), "$.pipeline", report)
    horizon: int | None = None
    if pipeline is not None:
        horizon = _validate_pipeline(pipeline, report)

    buy = _validate_number_array(root.get("buy_price_15min"), "$.buy_price_15min", report)
    sell = _validate_number_array(root.get("sell_price_15min"), "$.sell_price_15min", report)
    pv_avg = _validate_number_array(root.get("pv_15min_avg_kw"), "$.pv_15min_avg_kw", report)
    load_avg = _validate_number_array(root.get("load_15min_avg_kw"), "$.load_15min_avg_kw", report)
    pv_blocks = _validate_nested_number_array(root.get("pv_by_block_kw"), "$.pv_by_block_kw", report)
    load_blocks = _validate_nested_number_array(root.get("load_by_block_kw"), "$.load_by_block_kw", report)

    if horizon is not None:
        _check_length(buy, horizon, "$.buy_price_15min", report)
        _check_length(sell, horizon, "$.sell_price_15min", report)
        _check_length(pv_avg, horizon, "$.pv_15min_avg_kw", report)
        _check_length(load_avg, horizon, "$.load_15min_avg_kw", report)
        _check_length(pv_blocks, horizon, "$.pv_by_block_kw", report)
        _check_length(load_blocks, horizon, "$.load_by_block_kw", report)

    if buy is not None and sell is not None:
        for index, (buy_value, sell_value) in enumerate(zip(buy, sell)):
            if sell_value > buy_value + 1e-12:
                add_issue(
                    report,
                    "error",
                    f"$.sell_price_15min[{index}]",
                    "Sell price cannot exceed buy price in this model.",
                    "price_order",
                )

    if pv_blocks is not None and load_blocks is not None:
        for block_index, (pv_block, load_block) in enumerate(zip(pv_blocks, load_blocks)):
            if len(pv_block) != len(load_block):
                add_issue(
                    report,
                    "error",
                    f"$.pv_by_block_kw[{block_index}]",
                    "PV and load blocks must have the same length.",
                    "block_length",
                )
            if len(pv_block) < 1:
                add_issue(
                    report,
                    "error",
                    f"$.pv_by_block_kw[{block_index}]",
                    "Each block must contain at least one sample.",
                    "empty_block",
                )

    metadata = root.get("metadata")
    if metadata is not None:
        _validate_input_metadata(metadata, pipeline_horizon=horizon, report=report)

    return report


def validate_input_data(data: StandardizedInputData) -> StandardizedInputData:
    report = validate_input_payload(data.to_dict())
    if not report.is_valid:
        raise ValidationError(report)
    return data


def validate_input_json(path: str | Path) -> StandardizedInputData:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    report = validate_input_payload(payload)
    if not report.is_valid:
        raise ValidationError(report)
    return load_input_json(path)


def input_validation_report_from_json(path: str | Path) -> ValidationReport:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_input_payload(payload)


def _validate_battery(payload: dict[str, Any], report: ValidationReport) -> None:
    required = (
        "nominal_capacity_ah",
        "nominal_voltage_v",
        "soc_min",
        "soc_max",
        "charge_current_max_a",
        "discharge_current_max_a",
    )
    check_required_fields(payload, required, "$.battery", report)
    capacity = require_number(payload.get("nominal_capacity_ah"), "$.battery.nominal_capacity_ah", report)
    voltage = require_number(payload.get("nominal_voltage_v"), "$.battery.nominal_voltage_v", report)
    soc_min = require_number(payload.get("soc_min"), "$.battery.soc_min", report)
    soc_max = require_number(payload.get("soc_max"), "$.battery.soc_max", report)
    charge_max = require_number(payload.get("charge_current_max_a"), "$.battery.charge_current_max_a", report)
    discharge_max = require_number(payload.get("discharge_current_max_a"), "$.battery.discharge_current_max_a", report)
    for path, value in (
        ("$.battery.nominal_capacity_ah", capacity),
        ("$.battery.nominal_voltage_v", voltage),
    ):
        if value is not None and value <= 0.0:
            add_issue(report, "error", path, "Value must be positive.", "range")
    for path, value in (
        ("$.battery.charge_current_max_a", charge_max),
        ("$.battery.discharge_current_max_a", discharge_max),
    ):
        if value is not None and value < 0.0:
            add_issue(report, "error", path, "Value must be non-negative.", "range")
    if soc_min is not None and not 0.0 <= soc_min <= 1.0:
        add_issue(report, "error", "$.battery.soc_min", "SOC must be within [0, 1].", "range")
    if soc_max is not None and not 0.0 <= soc_max <= 1.0:
        add_issue(report, "error", "$.battery.soc_max", "SOC must be within [0, 1].", "range")
    if soc_min is not None and soc_max is not None and soc_min > soc_max:
        add_issue(report, "error", "$.battery", "soc_min cannot exceed soc_max.", "soc_bounds")


def _validate_weights(payload: dict[str, Any], report: ValidationReport) -> None:
    required = ("grid_energy_cost", "throughput", "smoothness", "terminal_soc", "slack")
    check_required_fields(payload, required, "$.weights", report)
    for field in required:
        value = require_number(payload.get(field), f"$.weights.{field}", report)
        if value is not None and value < 0.0:
            add_issue(report, "error", f"$.weights.{field}", "Weight must be non-negative.", "range")


def _validate_pipeline(payload: dict[str, Any], report: ValidationReport) -> int | None:
    required = ("initial_soc", "coarse_horizon", "coarse_dt_hours", "fine_dt_hours", "coarse_solver", "fine_solver")
    check_required_fields(payload, required, "$.pipeline", report)
    initial_soc = require_number(payload.get("initial_soc"), "$.pipeline.initial_soc", report)
    if initial_soc is not None and not 0.0 <= initial_soc <= 1.0:
        add_issue(report, "error", "$.pipeline.initial_soc", "Initial SOC must be within [0, 1].", "range")
    coarse_horizon_value = require_number(payload.get("coarse_horizon"), "$.pipeline.coarse_horizon", report)
    horizon: int | None = None
    if coarse_horizon_value is not None:
        if coarse_horizon_value < 1 or int(coarse_horizon_value) != coarse_horizon_value:
            add_issue(report, "error", "$.pipeline.coarse_horizon", "coarse_horizon must be a positive integer.", "range")
        else:
            horizon = int(coarse_horizon_value)
    for field in ("coarse_dt_hours", "fine_dt_hours"):
        value = require_number(payload.get(field), f"$.pipeline.{field}", report)
        if value is not None and value <= 0.0:
            add_issue(report, "error", f"$.pipeline.{field}", "Time step must be positive.", "range")
    for field in ("grid_import_limit_kw", "grid_export_limit_kw"):
        if field not in payload:
            continue
        value = require_number(payload.get(field), f"$.pipeline.{field}", report)
        if value is not None and value < 0.0:
            add_issue(report, "error", f"$.pipeline.{field}", "Grid power limit must be non-negative.", "range")
    for field in ("coarse_solver", "fine_solver"):
        require_str(payload.get(field), f"$.pipeline.{field}", report)
    target_step = payload.get("coarse_terminal_soc_target_step")
    if target_step is not None:
        value = require_number(target_step, "$.pipeline.coarse_terminal_soc_target_step", report)
        if value is not None and (int(value) != value or value < 1):
            add_issue(report, "error", "$.pipeline.coarse_terminal_soc_target_step", "Target step must be a positive integer or null.", "range")
    min_from = payload.get("coarse_minimum_soc_from_step")
    min_value = payload.get("coarse_minimum_soc_value")
    if (min_from is None) != (min_value is None):
        add_issue(
            report,
            "error",
            "$.pipeline",
            "coarse_minimum_soc_from_step and coarse_minimum_soc_value must be set together.",
            "paired_fields",
        )
    if min_from is not None:
        value = require_number(min_from, "$.pipeline.coarse_minimum_soc_from_step", report)
        if value is not None and (int(value) != value or value < 1):
            add_issue(report, "error", "$.pipeline.coarse_minimum_soc_from_step", "Value must be a positive integer.", "range")
    if min_value is not None:
        value = require_number(min_value, "$.pipeline.coarse_minimum_soc_value", report)
        if value is not None and not 0.0 <= value <= 1.0:
            add_issue(report, "error", "$.pipeline.coarse_minimum_soc_value", "SOC must be within [0, 1].", "range")
    for field in (
        "demand_charge_rate",
        "demand_charge_weight",
        "export_penalty_weight",
        "pv_curtailment_penalty",
        "negative_price_target_weight",
    ):
        if field in payload:
            value = require_number(payload.get(field), f"$.pipeline.{field}", report)
            if value is not None and value < 0.0:
                add_issue(report, "error", f"$.pipeline.{field}", "Value must be non-negative.", "range")
    negative_target = payload.get("negative_price_target_soc")
    if negative_target is not None:
        value = require_number(negative_target, "$.pipeline.negative_price_target_soc", report)
        if value is not None and not 0.0 <= value <= 1.0:
            add_issue(report, "error", "$.pipeline.negative_price_target_soc", "SOC must be within [0, 1].", "range")
    if "block_discharge_during_negative_price" in payload and not isinstance(
        payload.get("block_discharge_during_negative_price"), bool
    ):
        add_issue(
            report,
            "error",
            "$.pipeline.block_discharge_during_negative_price",
            "Value must be boolean.",
            "type_error",
        )
    if horizon is not None:
        if target_step is not None and isinstance(target_step, (int, float)) and target_step > horizon:
            add_issue(report, "error", "$.pipeline.coarse_terminal_soc_target_step", "Value must be within the coarse horizon.", "range")
        if min_from is not None and isinstance(min_from, (int, float)) and min_from > horizon:
            add_issue(report, "error", "$.pipeline.coarse_minimum_soc_from_step", "Value must be within the coarse horizon.", "range")
    return horizon


def _validate_input_metadata(metadata: Any, pipeline_horizon: int | None, report: ValidationReport) -> None:
    payload = require_mapping(metadata, "$.metadata", report)
    if payload is None:
        return
    units = payload.get("units")
    if units is not None:
        units_map = require_mapping(units, "$.metadata.units", report)
        if units_map is not None:
            for field, expected in _UNIT_EXPECTATIONS.items():
                if field in units_map:
                    unit_value = require_str(units_map[field], f"$.metadata.units.{field}", report)
                    if unit_value is not None and unit_value != expected:
                        add_issue(
                            report,
                            "error",
                            f"$.metadata.units.{field}",
                            f"Expected unit {expected!r}.",
                            "unit_mismatch",
                        )
    alignment = payload.get("alignment")
    if alignment is not None:
        alignment_map = require_mapping(alignment, "$.metadata.alignment", report)
        if alignment_map is not None:
            if "coarse_step_count" in alignment_map:
                coarse_step_count = require_number(
                    alignment_map.get("coarse_step_count"),
                    "$.metadata.alignment.coarse_step_count",
                    report,
                )
                if (
                    coarse_step_count is not None
                    and pipeline_horizon is not None
                    and int(coarse_step_count) == coarse_step_count
                    and int(coarse_step_count) != pipeline_horizon
                ):
                    add_issue(
                        report,
                        "error",
                        "$.metadata.alignment.coarse_step_count",
                        "Alignment coarse_step_count must match pipeline.coarse_horizon.",
                        "alignment_mismatch",
                    )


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


def _validate_nested_number_array(value: Any, path: str, report: ValidationReport) -> list[list[float]] | None:
    outer = require_list(value, path, report)
    if outer is None:
        return None
    result: list[list[float]] = []
    for index, item in enumerate(outer):
        nested = _validate_number_array(item, f"{path}[{index}]", report)
        if nested is not None:
            result.append(nested)
    return result


def _check_length(value: list[Any] | None, expected: int, path: str, report: ValidationReport) -> None:
    if value is not None and len(value) != expected:
        add_issue(report, "error", path, f"Expected length {expected}, got {len(value)}.", "length")
