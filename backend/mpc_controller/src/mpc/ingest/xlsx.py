from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from ..schemas.contracts import (
    INPUT_SCHEMA_VERSION,
    PipelineConfig,
    StandardizedInputData,
    save_input_json,
)
from ..types import BatteryConfig, MPCWeights
from .models import ParsedPriceRow, ParsedPriceWorkbook, ParsedPvLoadRow, ParsedPvLoadWorkbook
from .validator import validate_parsed_price_workbook, validate_parsed_pv_load_workbook

DEFAULT_WORKSHEET_XML_PATH = "xl/worksheets/sheet1.xml"
PRICE_COLUMN_ALIASES = {
    "buy_price": ("买入价", "buy_price", "buy", "purchase_price"),
    "sell_price": ("卖出价", "sell_price", "sell", "feed_in_price"),
}
PV_LOAD_COLUMN_ALIASES = {
    "time": ("time", "timestamp", "datetime"),
    "pv_power_w": ("pvpower(w)", "pvpower", "pv_power_w", "pv_w"),
    "load_power_w": ("loadpower(w)", "loadpower", "load_power_w", "load_w"),
}


def parse_price_workbook(path: str | Path) -> ParsedPriceWorkbook:
    """Parse the coarse price workbook into normalized rows."""

    workbook_path = Path(path)
    worksheet_name, rows = _read_first_sheet_rows(workbook_path)
    if not rows:
        raise ValueError(f"No rows found in price workbook: {workbook_path}")

    header = rows[0]
    buy_column = _find_column(header, PRICE_COLUMN_ALIASES["buy_price"])
    sell_column = _find_column(header, PRICE_COLUMN_ALIASES["sell_price"])
    parsed_rows: list[ParsedPriceRow] = []
    for step_index, row in enumerate(rows[1:]):
        buy_value = _require_cell(row, buy_column, f"buy price at row {step_index + 2}")
        sell_value = _require_cell(row, sell_column, f"sell price at row {step_index + 2}")
        parsed_rows.append(
            ParsedPriceRow(
                step_index=step_index,
                buy_price=_parse_float(buy_value, f"buy price at row {step_index + 2}"),
                sell_price=_parse_float(sell_value, f"sell price at row {step_index + 2}"),
            )
        )
    return ParsedPriceWorkbook(
        source_path=str(workbook_path),
        worksheet_name=worksheet_name,
        rows=parsed_rows,
        metadata={"column_aliases": PRICE_COLUMN_ALIASES},
    )


def parse_pv_load_workbook(path: str | Path) -> ParsedPvLoadWorkbook:
    """Parse the fine-resolution PV/load workbook into normalized rows."""

    workbook_path = Path(path)
    worksheet_name, rows = _read_first_sheet_rows(workbook_path)
    if not rows:
        raise ValueError(f"No rows found in PV/load workbook: {workbook_path}")

    header = rows[0]
    time_column = _find_column(header, PV_LOAD_COLUMN_ALIASES["time"])
    pv_column = _find_column(header, PV_LOAD_COLUMN_ALIASES["pv_power_w"])
    load_column = _find_column(header, PV_LOAD_COLUMN_ALIASES["load_power_w"])
    parsed_rows: list[ParsedPvLoadRow] = []
    for row_index, row in enumerate(rows[1:], start=2):
        timestamp_text = _require_cell(row, time_column, f"time at row {row_index}")
        pv_text = _require_cell(row, pv_column, f"PV power at row {row_index}")
        load_text = _require_cell(row, load_column, f"load power at row {row_index}")
        timestamp = _parse_timestamp(timestamp_text, f"time at row {row_index}")
        parsed_rows.append(
            ParsedPvLoadRow(
                timestamp=timestamp.strftime("%Y/%m/%d %H:%M:%S"),
                pv_kw=_parse_float(pv_text, f"PV power at row {row_index}") / 1000.0,
                load_kw=_parse_float(load_text, f"load power at row {row_index}") / 1000.0,
            )
        )
    return ParsedPvLoadWorkbook(
        source_path=str(workbook_path),
        worksheet_name=worksheet_name,
        rows=parsed_rows,
        metadata={"column_aliases": PV_LOAD_COLUMN_ALIASES, "source_units": {"pv": "W", "load": "W"}},
    )


def build_standardized_input_data(
    price_workbook: ParsedPriceWorkbook,
    pv_load_workbook: ParsedPvLoadWorkbook,
    battery: BatteryConfig,
    weights: MPCWeights,
    pipeline: PipelineConfig,
) -> StandardizedInputData:
    """Build the standardized input JSON model from parsed xlsx workbooks."""

    validated_price = validate_parsed_price_workbook(price_workbook, expected_rows=pipeline.coarse_horizon)
    validated_pv_load = validate_parsed_pv_load_workbook(pv_load_workbook)

    selected_price_rows = validated_price.rows[: pipeline.coarse_horizon]
    source_day, pv_by_block_kw, load_by_block_kw, pv_15min_avg_kw, load_15min_avg_kw = _group_pv_load_by_day(
        validated_pv_load,
        expected_blocks=pipeline.coarse_horizon,
    )
    return StandardizedInputData(
        schema_version=INPUT_SCHEMA_VERSION,
        source_day=source_day,
        battery=battery,
        weights=weights,
        pipeline=pipeline,
        buy_price_15min=[row.buy_price for row in selected_price_rows],
        sell_price_15min=[row.sell_price for row in selected_price_rows],
        pv_15min_avg_kw=pv_15min_avg_kw,
        load_15min_avg_kw=load_15min_avg_kw,
        pv_by_block_kw=pv_by_block_kw,
        load_by_block_kw=load_by_block_kw,
        metadata={
            "source_files": {
                "price_xlsx_path": price_workbook.source_path,
                "pv_load_xlsx_path": pv_load_workbook.source_path,
            },
            "source_sheets": {
                "price": price_workbook.worksheet_name,
                "pv_load": pv_load_workbook.worksheet_name,
            },
            "units": {
                "buy_price_15min": "currency_per_kwh",
                "sell_price_15min": "currency_per_kwh",
                "pv_15min_avg_kw": "kW",
                "load_15min_avg_kw": "kW",
                "pv_by_block_kw": "kW",
                "load_by_block_kw": "kW",
            },
            "alignment": {
                "coarse_step_count": pipeline.coarse_horizon,
                "coarse_dt_hours": pipeline.coarse_dt_hours,
                "fine_dt_hours_nominal": pipeline.fine_dt_hours,
                "price_series_alignment": "step index aligned to coarse horizon order",
                "pv_load_alignment": "fine samples grouped by source_day into coarse blocks in timestamp order",
            },
        },
    )


def ingest_xlsx_to_input_data(
    price_xlsx_path: str | Path,
    pv_load_xlsx_path: str | Path,
    battery: BatteryConfig,
    weights: MPCWeights,
    pipeline: PipelineConfig,
) -> StandardizedInputData:
    """Read source xlsx files and produce the standardized input contract."""

    return build_standardized_input_data(
        price_workbook=parse_price_workbook(price_xlsx_path),
        pv_load_workbook=parse_pv_load_workbook(pv_load_xlsx_path),
        battery=battery,
        weights=weights,
        pipeline=pipeline,
    )


def ingest_xlsx_to_input_json(
    price_xlsx_path: str | Path,
    pv_load_xlsx_path: str | Path,
    output_json_path: str | Path,
    battery: BatteryConfig,
    weights: MPCWeights,
    pipeline: PipelineConfig,
) -> Path:
    data = ingest_xlsx_to_input_data(
        price_xlsx_path=price_xlsx_path,
        pv_load_xlsx_path=pv_load_xlsx_path,
        battery=battery,
        weights=weights,
        pipeline=pipeline,
    )
    return save_input_json(data, output_json_path)


def _group_pv_load_by_day(
    workbook: ParsedPvLoadWorkbook,
    expected_blocks: int,
) -> tuple[str, list[list[float]], list[list[float]], list[float], list[float]]:
    day = datetime.strptime(workbook.rows[0].timestamp, "%Y/%m/%d %H:%M:%S").date()
    day_rows = [
        row
        for row in workbook.rows
        if datetime.strptime(row.timestamp, "%Y/%m/%d %H:%M:%S").date() == day
    ]
    pv_by_block_kw: list[list[float]] = [[] for _ in range(expected_blocks)]
    load_by_block_kw: list[list[float]] = [[] for _ in range(expected_blocks)]
    minutes_per_block = int(24 * 60 / expected_blocks)
    for row in day_rows:
        dt = datetime.strptime(row.timestamp, "%Y/%m/%d %H:%M:%S")
        block_index = (dt.hour * 60 + dt.minute) // minutes_per_block
        if 0 <= block_index < expected_blocks:
            pv_by_block_kw[block_index].append(row.pv_kw)
            load_by_block_kw[block_index].append(row.load_kw)
    if any(len(block) == 0 for block in pv_by_block_kw):
        raise ValueError(f"Selected day does not fully cover all {expected_blocks} coarse blocks.")
    pv_avg = [sum(block) / len(block) for block in pv_by_block_kw]
    load_avg = [sum(block) / len(block) for block in load_by_block_kw]
    return str(day), pv_by_block_kw, load_by_block_kw, pv_avg, load_avg


def _read_first_sheet_rows(path: Path) -> tuple[str, list[dict[str, str]]]:
    ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path) as workbook:
        shared_strings = _read_shared_strings(workbook, ns)
        if DEFAULT_WORKSHEET_XML_PATH not in workbook.namelist():
            raise ValueError(
                f"Expected worksheet XML '{DEFAULT_WORKSHEET_XML_PATH}' was not found in workbook {path}."
            )
        worksheet = ET.fromstring(workbook.read(DEFAULT_WORKSHEET_XML_PATH))
        rows = _read_sheet_rows(worksheet, shared_strings, ns)
        workbook_xml = ET.fromstring(workbook.read("xl/workbook.xml"))
        sheet_name = _read_first_sheet_name(workbook_xml, ns)
    return sheet_name, rows


def _read_shared_strings(workbook: zipfile.ZipFile, ns: dict[str, str]) -> list[str]:
    if "xl/sharedStrings.xml" not in workbook.namelist():
        return []
    root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
    return [
        "".join(text.text or "" for text in item.iterfind(".//a:t", ns))
        for item in root.findall("a:si", ns)
    ]


def _read_sheet_rows(
    sheet: ET.Element,
    shared_strings: list[str],
    ns: dict[str, str],
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for row in sheet.findall(".//a:sheetData/a:row", ns):
        values: dict[str, str] = {}
        for cell in row.findall("a:c", ns):
            ref = cell.attrib.get("r", "")
            column = "".join(ch for ch in ref if ch.isalpha())
            cell_type = cell.attrib.get("t")
            raw = cell.find("a:v", ns)
            if raw is None:
                continue
            if cell_type == "s":
                try:
                    values[column] = shared_strings[int(raw.text)]
                except Exception:
                    values[column] = str(raw.text)
            else:
                values[column] = str(raw.text)
        if values:
            rows.append(values)
    return rows


def _read_first_sheet_name(workbook_xml: ET.Element, ns: dict[str, str]) -> str:
    sheet = workbook_xml.find("a:sheets/a:sheet", ns)
    if sheet is None:
        raise ValueError("Workbook contains no sheet metadata.")
    return str(sheet.attrib.get("name", "Sheet1"))


def _find_column(header: dict[str, str], candidate_labels: tuple[str, ...]) -> str:
    normalized_candidates = {_normalize_label(label) for label in candidate_labels}
    for column, value in header.items():
        if _normalize_label(value) in normalized_candidates:
            return column
    raise ValueError(f"None of the expected columns {candidate_labels} were found in workbook header")


def _normalize_label(value: object) -> str:
    text = str(value).strip().lower()
    return "".join(ch for ch in text if ch.isalnum())


def _require_cell(row: dict[str, str], column: str, field_name: str) -> str:
    if column not in row:
        raise ValueError(f"Missing {field_name}.")
    value = str(row[column]).strip()
    if not value:
        raise ValueError(f"Blank {field_name}.")
    return value


def _parse_float(value: str, field_name: str) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value for {field_name}: {value!r}") from exc


def _parse_timestamp(value: str, field_name: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y/%m/%d %H:%M:%S")
    except ValueError as exc:
        raise ValueError(
            f"Invalid timestamp for {field_name}: {value!r}. Expected format YYYY/MM/DD HH:MM:SS."
        ) from exc
