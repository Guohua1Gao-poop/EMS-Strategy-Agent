from __future__ import annotations

import math
from typing import Any


def first_number(*values: Any) -> float | None:
    for value in values:
        if value is None or value == "":
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            return number
    return None


def time_to_minutes(value: Any) -> int | None:
    text = str(value or "").strip()[:5]
    if ":" not in text:
        return None
    try:
        hour, minute = text.split(":", 1)
        hour_number = int(hour)
        minute_number = int(minute)
    except (TypeError, ValueError):
        return None
    if not 0 <= hour_number <= 23 or not 0 <= minute_number <= 59:
        return None
    return hour_number * 60 + minute_number


def format_minutes(value: int) -> str:
    total = value % (24 * 60)
    return f"{total // 60:02d}:{total % 60:02d}"


def normalize_time_slot_config(config: dict[str, Any], source: dict[str, Any] | None = None) -> dict[str, Any]:
    clean = dict(config)
    original_start = str(clean.get("start") or "").strip()[:5]
    original_end = str(clean.get("end") or "").strip()[:5]
    start_minutes = time_to_minutes(original_start)
    end_minutes = time_to_minutes(original_end)

    if start_minutes is not None:
        clean["start"] = format_minutes(start_minutes)
    if end_minutes is not None:
        clean["end"] = format_minutes(end_minutes)
    if start_minutes is None or end_minutes is None or start_minutes != end_minutes:
        return clean

    step_seconds = _step_seconds(clean, source)
    step_minutes = max(15, round(step_seconds / 60))
    clean["end"] = format_minutes(start_minutes + step_minutes)
    return clean


def normalize_time_references(text: Any, original_start: Any, original_end: Any, normalized_end: Any) -> Any:
    if not isinstance(text, str) or not text:
        return text
    start = str(original_start or "").strip()[:5]
    end = str(original_end or "").strip()[:5]
    new_end = str(normalized_end or "").strip()[:5]
    if not start or not end or not new_end or start != end or start == new_end:
        return text
    return text.replace(f"{start}-{start}", f"{start}-{new_end}")


def normalize_time_slot(slot: dict[str, Any], source: dict[str, Any] | None = None) -> dict[str, Any]:
    original_start = slot.get("start")
    original_end = slot.get("end")
    clean = normalize_time_slot_config(slot, source)
    for field in ("reason", "forecast_basis", "expected_effect"):
        clean[field] = normalize_time_references(clean.get(field), original_start, original_end, clean.get("end"))
    if isinstance(clean.get("window"), dict):
        clean["window"] = normalize_time_slot_config(clean["window"], clean)
    return clean


def sanitize_strategy_time_slots(strategy: dict[str, Any]) -> dict[str, Any]:
    clean = dict(strategy)
    slots = clean.get("time_slots")
    if isinstance(slots, list):
        clean_slots = [
            normalize_time_slot(slot, clean)
            for slot in slots
            if isinstance(slot, dict)
        ]
        clean["time_slots"] = clean_slots
        if clean_slots:
            clean["control_window"] = control_window_from_slots(clean_slots, clean.get("control_window"))

    mode_strategies = clean.get("mode_strategies")
    if isinstance(mode_strategies, dict):
        clean["mode_strategies"] = {
            str(mode): sanitize_strategy_time_slots(strategy_value)
            for mode, strategy_value in mode_strategies.items()
            if isinstance(strategy_value, dict)
        }
    return clean


def sanitize_strategy_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    clean = dict(bundle)
    groups = clean.get("groups")
    if isinstance(groups, list):
        clean["groups"] = [
            _sanitize_bundle_group(group)
            for group in groups
            if isinstance(group, dict)
        ]
    return clean


def control_window_from_slots(slots: list[dict[str, Any]], fallback: Any = None) -> dict[str, Any]:
    if not slots:
        return dict(fallback) if isinstance(fallback, dict) else {}
    days: list[str] = []
    for slot in slots:
        for day in slot.get("days", []):
            if day not in days:
                days.append(day)
    return {
        "start": slots[0].get("start") or "00:00",
        "end": slots[-1].get("end") or "23:59",
        "days": days,
    }


def _sanitize_bundle_group(group: dict[str, Any]) -> dict[str, Any]:
    clean = dict(group)
    if isinstance(clean.get("strategy"), dict):
        clean["strategy"] = sanitize_strategy_time_slots(clean["strategy"])
    return clean


def _step_seconds(config: dict[str, Any], source: dict[str, Any] | None) -> float:
    source = source or {}
    nested_window = source.get("window") if isinstance(source.get("window"), dict) else {}
    value = first_number(
        config.get("step_seconds"),
        source.get("step_seconds"),
        nested_window.get("step_seconds"),
        config.get("resolution_seconds"),
        source.get("resolution_seconds"),
        nested_window.get("resolution_seconds"),
        900,
    )
    return value or 900.0
