"""Validation helpers for normalized MPC input and output JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


REQUIRED_RECORD_FIELDS = ["time", "price_buy", "price_sell", "pv_kw", "load_kw"]
REQUIRED_OUTPUT_FIELDS = [
    "time",
    "state",
    "P_ch_kw",
    "P_dis_kw",
    "P_buy_kw",
    "P_sell_kw",
    "P_grid_kw",
    "SOC",
    "SOC_next",
]


@dataclass
class ValidationResult:
    """Structured validation result for callers."""

    passed: bool
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Return a plain dictionary with pass/fail and error messages."""

        return {
            "status": "pass" if self.passed else "fail",
            "passed": self.passed,
            "errors": self.errors,
        }


def validate_input_payload(payload: Dict[str, Any]) -> ValidationResult:
    """Validate an in-memory normalized input payload."""

    errors: List[str] = []

    if not isinstance(payload, dict):
        return ValidationResult(False, ["Payload must be a JSON object."])

    records = payload.get("records")
    if records is None:
        return ValidationResult(False, ["Missing top-level 'records' field."])
    if not isinstance(records, list):
        return ValidationResult(False, ["'records' must be a list."])
    if not records:
        return ValidationResult(False, ["'records' must not be empty."])

    previous_time = None
    for index, record in enumerate(records):
        prefix = f"records[{index}]"
        if not isinstance(record, dict):
            errors.append(f"{prefix} must be an object.")
            continue

        missing = [field for field in REQUIRED_RECORD_FIELDS if field not in record]
        if missing:
            errors.append(f"{prefix} missing fields: {missing}")
            continue

        raw_time = record.get("time")
        parsed_time = pd.to_datetime(raw_time, errors="coerce")
        if pd.isna(parsed_time):
            errors.append(f"{prefix}.time is not a valid datetime: {raw_time!r}")
        else:
            if previous_time is not None and parsed_time <= previous_time:
                errors.append(f"{prefix}.time must be strictly increasing.")
            previous_time = parsed_time

        for field_name in ["price_buy", "price_sell", "pv_kw", "load_kw"]:
            value = pd.to_numeric(record.get(field_name), errors="coerce")
            if pd.isna(value):
                errors.append(f"{prefix}.{field_name} is not a valid number.")

    return ValidationResult(len(errors) == 0, errors)


def validate_input_json(json_path: str | Path) -> ValidationResult:
    """Validate a normalized input JSON file."""

    path = Path(json_path)
    if not path.exists():
        return ValidationResult(False, [f"JSON file not found: {path}"])

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ValidationResult(False, [f"Invalid JSON syntax: {exc}"])

    return validate_input_payload(payload)


def validate_output_payload(payload: Dict[str, Any]) -> ValidationResult:
    """Validate an in-memory MPC output payload."""

    errors: List[str] = []

    if not isinstance(payload, dict):
        return ValidationResult(False, ["Payload must be a JSON object."])

    records = payload.get("records")
    if records is None:
        return ValidationResult(False, ["Missing top-level 'records' field."])
    if not isinstance(records, list):
        return ValidationResult(False, ["'records' must be a list."])
    if not records:
        return ValidationResult(False, ["'records' must not be empty."])

    previous_time = None
    for index, record in enumerate(records):
        prefix = f"records[{index}]"
        if not isinstance(record, dict):
            errors.append(f"{prefix} must be an object.")
            continue

        missing = [field for field in REQUIRED_OUTPUT_FIELDS if field not in record]
        if missing:
            errors.append(f"{prefix} missing fields: {missing}")
            continue

        raw_time = record.get("time")
        parsed_time = pd.to_datetime(raw_time, errors="coerce")
        if pd.isna(parsed_time):
            errors.append(f"{prefix}.time is not a valid datetime: {raw_time!r}")
        else:
            if previous_time is not None and parsed_time <= previous_time:
                errors.append(f"{prefix}.time must be strictly increasing.")
            previous_time = parsed_time

        state = record.get("state")
        if state not in {"charge", "idle", "discharge"}:
            errors.append(f"{prefix}.state must be one of: charge, idle, discharge.")

        for field_name in REQUIRED_OUTPUT_FIELDS:
            if field_name in {"time", "state"}:
                continue
            value = pd.to_numeric(record.get(field_name), errors="coerce")
            if pd.isna(value):
                errors.append(f"{prefix}.{field_name} is not a valid number.")

    return ValidationResult(len(errors) == 0, errors)


def validate_output_json(json_path: str | Path) -> ValidationResult:
    """Validate an MPC output JSON file."""

    path = Path(json_path)
    if not path.exists():
        return ValidationResult(False, [f"JSON file not found: {path}"])

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return ValidationResult(False, [f"Invalid JSON syntax: {exc}"])

    return validate_output_payload(payload)


__all__ = [
    "REQUIRED_RECORD_FIELDS",
    "REQUIRED_OUTPUT_FIELDS",
    "ValidationResult",
    "validate_input_json",
    "validate_input_payload",
    "validate_output_json",
    "validate_output_payload",
]
