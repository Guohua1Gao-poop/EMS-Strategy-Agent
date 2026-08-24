from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from ..models import InputRecord


CORE_FIELDS = ("load_kw", "pv_kw", "price_buy", "price_sell")


@dataclass
class AlignmentResult:
    records: list[InputRecord]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class TimeSeriesAligner:
    """Validate and resample forecast records into the MPC time grid."""

    def align(
        self,
        records: list[dict[str, Any]],
        horizon_hours: int,
        resolution_seconds: int,
        horizon_minutes: int | None = None,
    ) -> AlignmentResult:
        warnings: list[str] = []
        errors: list[str] = []
        parsed: list[tuple[datetime, dict[str, Any]]] = []

        if not records:
            return AlignmentResult([], errors=["Forecast records must not be empty."])
        effective_minutes = horizon_minutes if horizon_minutes is not None else int(round(horizon_hours * 60))
        if effective_minutes <= 0:
            return AlignmentResult([], errors=["horizon_minutes must be positive."])
        if resolution_seconds <= 0:
            return AlignmentResult([], errors=["resolution_seconds must be positive."])

        for index, record in enumerate(records):
            prefix = f"records[{index}]"
            if not isinstance(record, dict):
                errors.append(f"{prefix} must be an object.")
                continue
            missing = [field for field in ("time", *CORE_FIELDS) if field not in record]
            if missing:
                errors.append(f"{prefix} missing fields: {missing}")
                continue
            timestamp = self._parse_time(record.get("time"))
            if timestamp is None:
                errors.append(f"{prefix}.time is not a valid ISO timestamp.")
                continue
            parsed_record: dict[str, Any] = {"time": record["time"]}
            for field_name in CORE_FIELDS:
                value = self._number(record.get(field_name))
                if value is None:
                    errors.append(f"{prefix}.{field_name} is not a valid number.")
                    continue
                if field_name in {"load_kw", "pv_kw"} and value < 0:
                    errors.append(f"{prefix}.{field_name} must be non-negative.")
                parsed_record[field_name] = value
            parsed.append((timestamp, parsed_record))

        if errors:
            return AlignmentResult([], errors=errors)

        for index in range(1, len(parsed)):
            if parsed[index][0] <= parsed[index - 1][0]:
                errors.append(f"records[{index}].time must be strictly increasing.")
        if errors:
            return AlignmentResult([], errors=errors)

        expected_count = int(math.ceil((effective_minutes * 60) / resolution_seconds))
        if expected_count <= 0:
            return AlignmentResult([], errors=["Requested horizon/resolution produces no records."])
        if effective_minutes * 60 % resolution_seconds:
            warnings.append(
                "horizon_minutes is not an exact multiple of resolution_seconds; output is aligned to the next whole step."
            )

        source_resolution = self._infer_resolution_seconds(parsed)
        if source_resolution and source_resolution != resolution_seconds:
            warnings.append(
                f"Forecast resolution {source_resolution}s is resampled to {resolution_seconds}s by step hold."
            )
        if len(parsed) < expected_count and (source_resolution or resolution_seconds) >= resolution_seconds:
            warnings.append(
                "Forecast has fewer source points than requested output steps; the final known value is held where needed."
            )

        output: list[InputRecord] = []
        source_index = 0
        start_time = parsed[0][0]
        for step in range(expected_count):
            target_time = start_time + timedelta(seconds=step * resolution_seconds)
            while source_index + 1 < len(parsed) and parsed[source_index + 1][0] <= target_time:
                source_index += 1
            source_record = parsed[source_index][1]
            output.append(
                InputRecord(
                    time=target_time.isoformat(timespec="seconds"),
                    price_buy=round(float(source_record["price_buy"]), 6),
                    price_sell=round(float(source_record["price_sell"]), 6),
                    pv_kw=round(float(source_record["pv_kw"]), 6),
                    load_kw=round(float(source_record["load_kw"]), 6),
                )
            )

        return AlignmentResult(output, warnings=warnings)

    @staticmethod
    def _parse_time(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number:
            return None
        return number

    @staticmethod
    def _infer_resolution_seconds(records: list[tuple[datetime, dict[str, Any]]]) -> int | None:
        if len(records) < 2:
            return None
        delta = int((records[1][0] - records[0][0]).total_seconds())
        return delta if delta > 0 else None
