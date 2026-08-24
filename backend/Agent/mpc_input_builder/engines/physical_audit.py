from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
from typing import Any


def audit_mpc_schedule(
    *,
    input_json_path: str | Path,
    output_json_path: str | Path,
    mpc_config_path: str | Path,
    controller: str,
    tolerance_kw: float = 1e-3,
    tolerance_soc: float = 1e-3,
) -> dict[str, Any]:
    input_payload = _read_json(Path(input_json_path))
    output_payload = _read_json(Path(output_json_path))
    config = _read_json(Path(mpc_config_path))

    input_records = _records_by_time(input_payload.get("records"))
    output_records = output_payload.get("records")
    if not isinstance(output_records, list) or not output_records:
        return {
            "controller": controller,
            "status": "fail",
            "errors": ["output.records is missing or empty."],
            "warnings": [],
        }

    capacity_kwh = _positive_float(config.get("battery_capacity_kwh")) or 100.0
    eta_charge = _bounded_float(config.get("eta_charge"), default=0.95)
    eta_discharge = _bounded_float(config.get("eta_discharge"), default=0.95)
    dt_hours = _infer_dt_hours(input_payload.get("records"), output_records)
    soc_min = _float_or_none(config.get("soc_min_default"))
    soc_max = _float_or_none(config.get("soc_max_default"))
    p_ch_max = _positive_float(config.get("p_ch_max_kw"))
    p_dis_max = _positive_float(config.get("p_dis_max_kw"))
    p_buy_max = _positive_float(config.get("p_grid_buy_max_kw"))
    p_sell_max = _positive_float(config.get("p_grid_sell_max_kw"))

    max_power_balance_error = 0.0
    max_soc_recurrence_error = 0.0
    max_pv_split_error = 0.0
    simultaneous_charge_discharge_count = 0
    simultaneous_buy_sell_count = 0
    soc_min_observed = float("inf")
    soc_max_observed = float("-inf")
    errors: list[str] = []
    warnings: list[str] = []

    for index, record in enumerate(output_records):
        if not isinstance(record, dict):
            errors.append(f"records[{index}] is not an object.")
            continue

        time_key = str(record.get("time") or "")
        input_record = input_records.get(time_key, {})
        load_kw = _number(record.get("load_kw"), input_record.get("load_kw"), 0.0)
        pv_forecast_kw = _number(record.get("P_pv_forecast_kw"), input_record.get("pv_kw"), 0.0)
        pv_used_kw = _number(record.get("P_pv_used_kw"), min(load_kw + _number(record.get("P_ch_kw"), 0.0), pv_forecast_kw), 0.0)
        pv_curt_kw = _number(record.get("P_pv_curt_kw"), max(pv_forecast_kw - pv_used_kw, 0.0), 0.0)
        p_ch_kw = _number(record.get("P_ch_kw"), 0.0)
        p_dis_kw = _number(record.get("P_dis_kw"), 0.0)
        p_buy_kw = _number(record.get("P_buy_kw"), 0.0)
        p_sell_kw = _number(record.get("P_sell_kw"), 0.0)
        soc = _number(record.get("SOC"), 0.0)
        soc_next = _number(record.get("SOC_next"), soc)

        if p_ch_kw > tolerance_kw and p_dis_kw > tolerance_kw:
            simultaneous_charge_discharge_count += 1
        if p_buy_kw > tolerance_kw and p_sell_kw > tolerance_kw:
            simultaneous_buy_sell_count += 1

        power_balance_error = abs((p_buy_kw - p_sell_kw) - (load_kw - pv_used_kw - p_dis_kw + p_ch_kw))
        max_power_balance_error = max(max_power_balance_error, power_balance_error)

        pv_split_error = abs((pv_used_kw + pv_curt_kw) - pv_forecast_kw)
        max_pv_split_error = max(max_pv_split_error, pv_split_error)

        expected_soc_next = soc + eta_charge * p_ch_kw * dt_hours / capacity_kwh
        expected_soc_next -= p_dis_kw * dt_hours / (eta_discharge * capacity_kwh)
        max_soc_recurrence_error = max(max_soc_recurrence_error, abs(soc_next - expected_soc_next))
        soc_min_observed = min(soc_min_observed, soc, soc_next)
        soc_max_observed = max(soc_max_observed, soc, soc_next)

        if p_ch_max is not None and p_ch_kw > p_ch_max + tolerance_kw:
            errors.append(f"records[{index}].P_ch_kw exceeds p_ch_max_kw.")
        if p_dis_max is not None and p_dis_kw > p_dis_max + tolerance_kw:
            errors.append(f"records[{index}].P_dis_kw exceeds p_dis_max_kw.")
        if p_buy_max is not None and p_buy_kw > p_buy_max + tolerance_kw:
            errors.append(f"records[{index}].P_buy_kw exceeds p_grid_buy_max_kw.")
        if p_sell_max is not None and p_sell_kw > p_sell_max + tolerance_kw:
            errors.append(f"records[{index}].P_sell_kw exceeds p_grid_sell_max_kw.")

    if max_power_balance_error > tolerance_kw:
        errors.append(f"Max power balance error {max_power_balance_error:.6g} kW exceeds tolerance.")
    if max_pv_split_error > tolerance_kw:
        errors.append(f"Max PV split error {max_pv_split_error:.6g} kW exceeds tolerance.")
    if max_soc_recurrence_error > tolerance_soc:
        errors.append(f"Max SOC recurrence error {max_soc_recurrence_error:.6g} exceeds tolerance.")
    if simultaneous_charge_discharge_count:
        errors.append(f"Simultaneous charge/discharge in {simultaneous_charge_discharge_count} step(s).")
    if simultaneous_buy_sell_count:
        errors.append(f"Simultaneous grid import/export in {simultaneous_buy_sell_count} step(s).")
    if soc_min is not None and soc_min_observed < soc_min - tolerance_soc:
        errors.append(f"Observed SOC minimum {soc_min_observed:.6g} is below configured minimum {soc_min:.6g}.")
    if soc_max is not None and soc_max_observed > soc_max + tolerance_soc:
        errors.append(f"Observed SOC maximum {soc_max_observed:.6g} is above configured maximum {soc_max:.6g}.")

    return {
        "controller": controller,
        "status": "pass" if not errors else "fail",
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "records_count": len(output_records),
            "dt_hours": dt_hours,
            "capacity_kwh": capacity_kwh,
            "eta_charge": eta_charge,
            "eta_discharge": eta_discharge,
            "max_power_balance_error_kw": max_power_balance_error,
            "max_pv_split_error_kw": max_pv_split_error,
            "max_soc_recurrence_error": max_soc_recurrence_error,
            "simultaneous_charge_discharge_count": simultaneous_charge_discharge_count,
            "simultaneous_buy_sell_count": simultaneous_buy_sell_count,
            "soc_min_observed": None if soc_min_observed == float("inf") else soc_min_observed,
            "soc_max_observed": None if soc_max_observed == float("-inf") else soc_max_observed,
        },
    }


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return payload


def _records_by_time(records: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(records, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for item in records:
        if isinstance(item, dict) and item.get("time") is not None:
            result[str(item["time"])] = item
    return result


def _infer_dt_hours(input_records: Any, output_records: list[Any]) -> float:
    records = input_records if isinstance(input_records, list) and len(input_records) > 1 else output_records
    if isinstance(records, list) and len(records) > 1:
        try:
            from pandas import to_datetime

            left = to_datetime(records[0].get("time"))
            right = to_datetime(records[1].get("time"))
            seconds = (right - left).total_seconds()
            if seconds > 0:
                return float(seconds / 3600.0)
        except Exception:
            pass
    return 0.25


def _number(*values: Any) -> float:
    for value in values:
        parsed = _float_or_none(value)
        if parsed is not None:
            return parsed
    return 0.0


def _float_or_none(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not isfinite(parsed):
        return None
    return parsed


def _positive_float(value: Any) -> float | None:
    parsed = _float_or_none(value)
    if parsed is None or parsed <= 0:
        return None
    return parsed


def _bounded_float(value: Any, *, default: float) -> float:
    parsed = _float_or_none(value)
    if parsed is None or parsed <= 0 or parsed > 1:
        return default
    return parsed
