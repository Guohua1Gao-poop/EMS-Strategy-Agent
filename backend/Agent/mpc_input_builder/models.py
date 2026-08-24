from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return _jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    return value


def to_plain_dict(value: Any) -> dict[str, Any]:
    payload = _jsonable(value)
    if not isinstance(payload, dict):
        raise TypeError(f"Expected object-like payload, got {type(payload)!r}")
    return payload


@dataclass
class BuildRequest:
    site_id: str
    run_id: str | None = None
    horizon_hours: int = 24
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str = "default"
    resolution_seconds: int = 900
    generated_at: datetime | str | None = None
    timezone: str | None = "Asia/Shanghai"
    forecast_profile: str = "mvp_baseline"
    forecast_version: str | None = None
    usage_mode: str = "preview"
    intent_id: str | None = None
    confirmed_at: datetime | str | None = None
    confirmed_intent: dict[str, Any] = field(default_factory=dict)
    user_objective: str | None = None
    page_form_state: dict[str, Any] = field(default_factory=dict)
    draft_id: str | None = None
    forecast_package_path: str | None = None
    site_config: dict[str, Any] = field(default_factory=dict)
    telemetry_snapshot: dict[str, Any] = field(default_factory=dict)
    run_root: str | None = None
    mpc_controller_root: str | None = None
    allow_fallback: bool = True
    allow_demo_site_config: bool = True
    allow_demo_telemetry: bool = True

    def effective_horizon_minutes(self) -> int:
        if self.horizon_minutes is not None:
            return int(self.horizon_minutes)
        return int(round(float(self.horizon_hours) * 60))


@dataclass
class SourceResult:
    source: str
    version: str
    generated_at: str
    status: str
    records: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class MissingInput:
    field: str
    category: str
    required_for: str
    source_policy: str
    editable_by: list[str] = field(default_factory=list)
    ui_action: str = "review_data_readiness"
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class BuildPrecheckResult:
    status: str
    missing_inputs: list[MissingInput] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "ready"

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class InputRecord:
    time: str
    price_buy: float
    price_sell: float
    pv_kw: float
    load_kw: float

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class MpcConfig:
    mode: str
    soc_init: float
    target_terminal_soc: float
    terminal_soc_hard_min_ratio: float
    p_ch_max_kw: float
    p_dis_max_kw: float
    p_grid_buy_max_kw: float
    p_grid_sell_max_kw: float
    control_window: dict[str, Any]
    currency: str = "EUR"
    price_unit: str = "EUR/kWh"
    battery_capacity_kwh: float | None = None
    soc_min_default: float | None = None
    soc_max_default: float | None = None
    demand_charge_rate: float | None = None
    horizon_steps: int | None = None
    upper_interval_seconds: int = 900
    negative_price_policy: dict[str, Any] = field(default_factory=dict)
    self_consumption_policy: dict[str, Any] = field(default_factory=dict)
    pv_headroom_policy: dict[str, Any] = field(default_factory=dict)
    profit_aggressiveness: str | None = None
    per_step_settlement_price: list[float] = field(default_factory=list)
    mode_profile_path: str | None = None
    reserve_soc_windows: list = None

    def __post_init__(self):
        if self.reserve_soc_windows is None:
            self.reserve_soc_windows = []

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class QualityReport:
    status: str
    records_count: int
    missing_rate: dict[str, float]
    freshness: dict[str, int | None]
    source_versions: dict[str, str]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    missing_inputs: list[MissingInput] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class SourceManifest:
    run_id: str
    site_id: str
    generated_at: str
    forecast: dict[str, Any]
    site_config: dict[str, Any]
    telemetry: dict[str, Any]
    strategy_draft: dict[str, Any]
    confirmed_intent: dict[str, Any]
    source_versions: dict[str, str]
    currency: str = "EUR"
    price_unit: str = "EUR/kWh"
    field_sources: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)


@dataclass
class MpcInputPackage:
    run_id: str
    site_id: str
    generated_at: str
    timezone: str
    horizon_hours: int
    horizon_minutes: int
    horizon_end_time: str | None
    horizon_source: str
    resolution_seconds: int
    status: str
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    missing_inputs: list[MissingInput] = field(default_factory=list)
    records_count: int = 0
    run_workspace: str | None = None
    input_json_path: str | None = None
    mpc_config_path: str | None = None
    quality_report_path: str | None = None
    source_manifest_path: str | None = None
    mpc_output_json_path: str | None = None
    mpc_run_report_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        result = to_plain_dict(self)
        result["metadata"] = self.metadata
        return result


@dataclass
class MpcRunResult:
    status: str
    input_validation: dict[str, Any]
    output_validation: dict[str, Any] | None = None
    output_json_path: str | None = None
    report_path: str | None = None
    solver_diagnostics: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "pass"

    def to_dict(self) -> dict[str, Any]:
        return to_plain_dict(self)
