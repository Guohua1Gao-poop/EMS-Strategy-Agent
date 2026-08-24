from __future__ import annotations

import sys
import zipfile
from datetime import datetime
from pathlib import Path


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    root_dir = script_dir.parent
    sys.path.insert(0, str(root_dir / "src"))

    from mpc import parse_price_workbook, parse_pv_load_workbook

    output_dir = script_dir / "templates"
    output_dir.mkdir(parents=True, exist_ok=True)
    pv_load_path = root_dir / "pvandload.xlsx"
    price_path = _resolve_price_workbook(root_dir)
    parsed_price = parse_price_workbook(price_path)
    parsed_pv_load = parse_pv_load_workbook(pv_load_path)
    day_price_rows = _one_day_price_rows(parsed_price)
    day_pv_load_rows = _one_day_pv_load_rows(parsed_pv_load)

    _write_xlsx(
        output_dir / "price_template.xlsx",
        rows=_price_template_rows(day_price_rows),
    )
    _write_xlsx(
        output_dir / "pv_load_template.xlsx",
        rows=_pv_load_template_rows(day_pv_load_rows),
    )
    (output_dir / "README.md").write_text(
        "\n".join(
            [
                "# XLSX Templates",
                "",
                "## price_template.xlsx",
                "",
                "- Sheet: first sheet only",
                "- Required columns: `buy_price`, `sell_price`",
                "- Unit: currency per kWh",
                "- One row = one coarse control step",
                "- Row order must match the scheduling horizon order",
                "- Current template keeps one day of coarse price data",
                "- Sampling interval: 15 minutes",
                f"- Current file is populated from `{price_path.name}` with {len(day_price_rows)} data rows",
                "",
                "## pv_load_template.xlsx",
                "",
                "- Sheet: first sheet only",
                "- Required columns: `time`, `pvpower(W)`, `loadpower(W)`",
                "- Time format: `YYYY/MM/DD HH:MM:SS`",
                "- PV and load units: `W`",
                "- Rows must be in non-decreasing time order",
                "- Timestamps cannot repeat",
                "- Current template keeps one day of fine PV/load data",
                "- Sampling interval: source 31-second series",
                f"- Current file is populated from `{pv_load_path.name}` with {len(day_pv_load_rows)} data rows",
                "",
                "The current ingest logic reads only the first sheet and matches columns by header name.",
            ]
        ),
        encoding="utf-8",
    )


def _resolve_price_workbook(root_dir: Path) -> Path:
    candidates = sorted(
        p
        for p in root_dir.glob("*.xlsx")
        if p.name.lower() not in {"pvandload.xlsx", "load.xlsx"}
    )
    if not candidates:
        raise FileNotFoundError("No price workbook (*.xlsx) was found in the repository root.")
    return candidates[0]


def _one_day_price_rows(parsed_price: object) -> list[object]:
    if len(parsed_price.rows) < 96:
        raise ValueError("Price workbook must contain at least 96 rows for one day of 15-minute data.")
    return list(parsed_price.rows[:96])


def _one_day_pv_load_rows(parsed_pv_load: object) -> list[object]:
    ordered_days: list[object] = []
    seen_days: set[object] = set()
    for row in parsed_pv_load.rows:
        day = datetime.strptime(row.timestamp, "%Y/%m/%d %H:%M:%S").date()
        if day not in seen_days:
            seen_days.add(day)
            ordered_days.append(day)
    if len(ordered_days) < 2:
        raise ValueError("PV/load workbook must contain at least two days to build the next-day template.")
    target_day = ordered_days[1]
    return [
        row
        for row in parsed_pv_load.rows
        if datetime.strptime(row.timestamp, "%Y/%m/%d %H:%M:%S").date() == target_day
    ]


def _price_template_rows(price_rows: list[object]) -> list[list[str]]:
    rows = [["buy_price", "sell_price", "step_index"]]
    for row in price_rows:
        rows.append([str(row.buy_price), str(row.sell_price), str(row.step_index)])
    return rows


def _pv_load_template_rows(pv_load_rows: list[object]) -> list[list[str]]:
    rows = [["time", "pvpower(W)", "loadpower(W)", "source_index"]]
    for index, row in enumerate(pv_load_rows):
        rows.append(
            [
                row.timestamp,
                str(int(round(row.pv_kw * 1000.0))),
                str(int(round(row.load_kw * 1000.0))),
                str(index),
            ]
        )
    return rows


def _write_xlsx(path: Path, rows: list[list[str]]) -> None:
    shared_strings: list[str] = []
    shared_index: dict[str, int] = {}

    def cell_xml(cell_ref: str, value: str, is_numeric: bool) -> str:
        if is_numeric:
            return f'<c r="{cell_ref}"><v>{value}</v></c>'
        if value not in shared_index:
            shared_index[value] = len(shared_strings)
            shared_strings.append(value)
        return f'<c r="{cell_ref}" t="s"><v>{shared_index[value]}</v></c>'

    sheet_row_xml: list[str] = []
    for row_idx, row in enumerate(rows, start=1):
        cells = []
        for col_idx, value in enumerate(row, start=1):
            col_ref = _column_ref(col_idx)
            cells.append(cell_xml(f"{col_ref}{row_idx}", value, _is_numeric(value)))
        sheet_row_xml.append(f'<row r="{row_idx}">{"".join(cells)}</row>')

    shared_strings_xml = "".join(
        f"<si><t>{_xml_escape(value)}</t></si>" for value in shared_strings
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    worksheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_row_xml)}</sheetData></worksheet>'
    )
    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" '
        'Target="sharedStrings.xml"/></Relationships>'
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        '</Types>'
    )
    shared_strings_doc = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">{shared_strings_xml}</sst>'
    )

    with zipfile.ZipFile(path, "w") as workbook:
        workbook.writestr("[Content_Types].xml", content_types_xml)
        workbook.writestr("_rels/.rels", root_rels_xml)
        workbook.writestr("xl/workbook.xml", workbook_xml)
        workbook.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        workbook.writestr("xl/worksheets/sheet1.xml", worksheet_xml)
        workbook.writestr("xl/sharedStrings.xml", shared_strings_doc)


def _column_ref(index: int) -> str:
    result = ""
    current = index
    while current > 0:
        current, remainder = divmod(current - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result


def _is_numeric(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def _xml_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


if __name__ == "__main__":
    main()
