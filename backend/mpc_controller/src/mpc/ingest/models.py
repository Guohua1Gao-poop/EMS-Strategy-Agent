from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class ParsedPriceRow:
    """One normalized coarse price row parsed from xlsx."""

    step_index: int
    buy_price: float
    sell_price: float


@dataclass(frozen=True)
class ParsedPvLoadRow:
    """One normalized fine-resolution PV/load row parsed from xlsx."""

    timestamp: str
    pv_kw: float
    load_kw: float


@dataclass(frozen=True)
class ParsedPriceWorkbook:
    """Parsed price workbook content before JSON serialization."""

    source_path: str
    worksheet_name: str
    rows: List[ParsedPriceRow]
    metadata: Dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedPvLoadWorkbook:
    """Parsed PV/load workbook content before JSON serialization."""

    source_path: str
    worksheet_name: str
    rows: List[ParsedPvLoadRow]
    metadata: Dict[str, object] = field(default_factory=dict)
