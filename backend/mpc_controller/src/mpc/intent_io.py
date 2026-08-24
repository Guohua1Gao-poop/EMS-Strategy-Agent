from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Sequence

from .types import (
    ChargeWindowIntent,
    DischargeWindowIntent,
    ExportCapIntent,
    PeakShavingIntent,
    ReferenceTrackingIntent,
    ReserveSOCIntent,
    SelfConsumptionIntent,
    StepWindow,
    TerminalSOCTargetIntent,
    UserIntent,
)


def load_user_intent_from_json(path: str | Path) -> UserIntent:
    """Load a UserIntent payload from a JSON file."""

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("User intent JSON must contain an object at the top level")
    return user_intent_from_dict(payload)


def user_intent_from_dict(payload: Dict[str, Any]) -> UserIntent:
    """Convert a JSON-like dictionary into the UserIntent schema."""

    return UserIntent(
        reserve_soc=_build_optional(payload.get("reserve_soc"), _reserve_soc_from_dict),
        terminal_soc=_build_optional(payload.get("terminal_soc"), _terminal_soc_from_dict),
        no_discharge=_build_optional(payload.get("no_discharge"), _discharge_window_from_dict),
        no_charge=_build_optional(payload.get("no_charge"), _charge_window_from_dict),
        peak_shaving=_build_optional(payload.get("peak_shaving"), _peak_shaving_from_dict),
        reference_tracking=_build_optional(
            payload.get("reference_tracking"),
            _reference_tracking_from_dict,
        ),
        self_consumption=_build_optional(
            payload.get("self_consumption"),
            _self_consumption_from_dict,
        ),
        export_cap=_build_optional(payload.get("export_cap"), _export_cap_from_dict),
        raw_payload=payload,
    )


def _build_optional(value: Any, builder: Any) -> Any:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("Intent sections must be JSON objects")
    return builder(value)


def _reserve_soc_from_dict(data: Dict[str, Any]) -> ReserveSOCIntent:
    return ReserveSOCIntent(minimum_soc=float(data["minimum_soc"]))


def _terminal_soc_from_dict(data: Dict[str, Any]) -> TerminalSOCTargetIntent:
    return TerminalSOCTargetIntent(
        target_soc=float(data["target_soc"]),
        deadline_step=int(data["deadline_step"]),
        as_hard_constraint=bool(data.get("as_hard_constraint", False)),
        penalty_weight=None
        if data.get("penalty_weight") is None
        else float(data["penalty_weight"]),
    )


def _charge_window_from_dict(data: Dict[str, Any]) -> ChargeWindowIntent:
    return ChargeWindowIntent(disabled_windows=_window_list(data.get("disabled_windows", [])))


def _discharge_window_from_dict(data: Dict[str, Any]) -> DischargeWindowIntent:
    return DischargeWindowIntent(disabled_windows=_window_list(data.get("disabled_windows", [])))


def _peak_shaving_from_dict(data: Dict[str, Any]) -> PeakShavingIntent:
    return PeakShavingIntent(
        import_limit_kw=float(data["import_limit_kw"]),
        penalty_weight=None
        if data.get("penalty_weight") is None
        else float(data["penalty_weight"]),
        as_hard_constraint=bool(data.get("as_hard_constraint", False)),
    )


def _reference_tracking_from_dict(data: Dict[str, Any]) -> ReferenceTrackingIntent:
    values = data["target_net_battery_power_kw"]
    if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
        raise ValueError("target_net_battery_power_kw must be a JSON array")
    return ReferenceTrackingIntent(
        target_net_battery_power_kw=[float(value) for value in values],
        penalty_weight=float(data.get("penalty_weight", 0.5)),
    )


def _self_consumption_from_dict(data: Dict[str, Any]) -> SelfConsumptionIntent:
    return SelfConsumptionIntent(
        export_penalty_weight=float(data.get("export_penalty_weight", 0.2))
    )


def _export_cap_from_dict(data: Dict[str, Any]) -> ExportCapIntent:
    return ExportCapIntent(export_limit_kw=float(data["export_limit_kw"]))


def _window_list(values: Any) -> list[StepWindow]:
    if not isinstance(values, list):
        raise ValueError("disabled_windows must be a JSON array")
    return [
        StepWindow(start_index=int(item["start_index"]), end_index=int(item["end_index"]))
        for item in values
    ]
