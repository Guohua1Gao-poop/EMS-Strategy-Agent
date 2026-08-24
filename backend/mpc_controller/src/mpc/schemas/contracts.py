from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..types import BatteryConfig, MPCWeights

INPUT_SCHEMA_VERSION = "1.0"
OUTPUT_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True)
class PipelineConfig:
    """Configuration contract for the end-to-end scheduling pipeline."""

    initial_soc: float
    coarse_horizon: int = 96
    coarse_dt_hours: float = 0.25
    fine_dt_hours: float = 31.0 / 3600.0
    grid_import_limit_kw: float = 250.0
    grid_export_limit_kw: float = 250.0
    coarse_solver: str = "OSQP"
    fine_solver: str = "OSQP"
    coarse_terminal_soc_target: float = 0.8
    coarse_terminal_soc_target_step: Optional[int] = None
    coarse_minimum_soc_from_step: Optional[int] = 90
    coarse_minimum_soc_value: Optional[float] = 0.8
    demand_charge_rate: float = 0.0
    demand_charge_weight: float = 1.0
    export_penalty_weight: float = 0.0
    pv_curtailment_penalty: float = 1e-5
    negative_price_target_soc: Optional[float] = None
    negative_price_target_weight: float = 0.0
    block_discharge_during_negative_price: bool = False


@dataclass(frozen=True)
class StandardizedInputData:
    """Standardized JSON input contract for the scheduling pipeline."""

    schema_version: str
    source_day: str
    battery: BatteryConfig
    weights: MPCWeights
    pipeline: PipelineConfig
    buy_price_15min: List[float]
    sell_price_15min: List[float]
    pv_15min_avg_kw: List[float]
    load_15min_avg_kw: List[float]
    pv_by_block_kw: List[List[float]]
    load_by_block_kw: List[List[float]]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "StandardizedInputData":
        return cls(
            schema_version=str(payload["schema_version"]),
            source_day=str(payload["source_day"]),
            battery=BatteryConfig(**payload["battery"]),
            weights=MPCWeights(**payload["weights"]),
            pipeline=PipelineConfig(**payload["pipeline"]),
            buy_price_15min=[float(v) for v in payload["buy_price_15min"]],
            sell_price_15min=[float(v) for v in payload["sell_price_15min"]],
            pv_15min_avg_kw=[float(v) for v in payload["pv_15min_avg_kw"]],
            load_15min_avg_kw=[float(v) for v in payload["load_15min_avg_kw"]],
            pv_by_block_kw=[
                [float(value) for value in block] for block in payload["pv_by_block_kw"]
            ],
            load_by_block_kw=[
                [float(value) for value in block] for block in payload["load_by_block_kw"]
            ],
            metadata=dict(payload.get("metadata", {})),
        )


@dataclass(frozen=True)
class StandardizedOutputData:
    """Standardized JSON output contract for the scheduling pipeline."""

    schema_version: str
    input_schema_version: str
    source_day: str
    summary: Dict[str, Any]
    coarse_plan: Dict[str, Any]
    refined_plan: Dict[str, Any]
    block_summary: Dict[str, Any]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: Dict[str, Any]) -> "StandardizedOutputData":
        return cls(
            schema_version=str(payload["schema_version"]),
            input_schema_version=str(payload["input_schema_version"]),
            source_day=str(payload["source_day"]),
            summary=dict(payload["summary"]),
            coarse_plan=dict(payload["coarse_plan"]),
            refined_plan=dict(payload["refined_plan"]),
            block_summary=dict(payload["block_summary"]),
            metadata=dict(payload.get("metadata", {})),
        )


def save_input_json(data: StandardizedInputData, path: str | Path) -> Path:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path


def load_input_json(path: str | Path) -> StandardizedInputData:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Input JSON must contain an object at the top level.")
    return StandardizedInputData.from_dict(payload)


def save_output_json(data: StandardizedOutputData, path: str | Path) -> Path:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(data.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return output_path


def load_output_json(path: str | Path) -> StandardizedOutputData:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Output JSON must contain an object at the top level.")
    return StandardizedOutputData.from_dict(payload)
