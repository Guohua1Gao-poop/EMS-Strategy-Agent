from __future__ import annotations

from datetime import datetime

from .models import ParsedPriceWorkbook, ParsedPvLoadWorkbook


def validate_parsed_price_workbook(data: ParsedPriceWorkbook, expected_rows: int | None = None) -> ParsedPriceWorkbook:
    """Validate parsed price data independent of JSON contract validation."""

    if not data.rows:
        raise ValueError("Price workbook produced no usable data rows.")
    if expected_rows is not None and len(data.rows) < expected_rows:
        raise ValueError(
            f"Price workbook contains only {len(data.rows)} usable rows, expected at least {expected_rows}."
        )
    return data


def validate_parsed_pv_load_workbook(data: ParsedPvLoadWorkbook) -> ParsedPvLoadWorkbook:
    """Validate parsed PV/load time series independent of JSON contract validation."""

    if not data.rows:
        raise ValueError("PV/load workbook produced no usable data rows.")
    seen_timestamps: set[str] = set()
    previous_dt: datetime | None = None
    for row in data.rows:
        if row.timestamp in seen_timestamps:
            raise ValueError(f"Duplicate timestamp detected in PV/load workbook: {row.timestamp}")
        seen_timestamps.add(row.timestamp)
        current_dt = datetime.strptime(row.timestamp, "%Y/%m/%d %H:%M:%S")
        if previous_dt is not None and current_dt < previous_dt:
            raise ValueError("PV/load timestamps must be in non-decreasing order.")
        previous_dt = current_dt
    return data
