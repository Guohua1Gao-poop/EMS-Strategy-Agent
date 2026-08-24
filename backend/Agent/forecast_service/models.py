from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def timezone_from_name(name: str | None) -> timezone:
    timezone_name = name or "Asia/Shanghai"
    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        if timezone_name == "Asia/Shanghai":
            return timezone(timedelta(hours=8), name="Asia/Shanghai")
        return timezone.utc


def ensure_datetime(value: datetime | str | None, timezone_name: str | None) -> datetime:
    tz = timezone_from_name(timezone_name)
    if value is None:
        return datetime.now(tz)
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def isoformat_seconds(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


@dataclass
class ForecastRequest:
    site_id: str
    run_id: str | None = None
    horizon_hours: int = 24
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str = "default"
    resolution_seconds: int = 900
    generated_at: datetime | str | None = None
    timezone: str | None = None
    forecast_profile: str = "mvp_baseline"
    usage_mode: str = "preview"
    intent_id: str | None = None
    confirmed_at: datetime | str | None = None
    allow_demo_site_config: bool = True
    force_refresh: bool = False

    def normalized_generated_at(self, fallback_timezone: str | None = None) -> datetime:
        return ensure_datetime(self.generated_at, self.timezone or fallback_timezone)

    def normalized_confirmed_at(self, fallback_timezone: str | None = None) -> datetime | None:
        if self.confirmed_at is None:
            return None
        return ensure_datetime(self.confirmed_at, self.timezone or fallback_timezone)

    def effective_horizon_minutes(self) -> int:
        if self.horizon_minutes is not None:
            return int(self.horizon_minutes)
        return int(round(float(self.horizon_hours) * 60))


@dataclass
class ForecastConfidence:
    load: float
    pv: float
    tariff: float

    def to_dict(self) -> dict[str, float]:
        return {
            "load": round(self.load, 4),
            "pv": round(self.pv, 4),
            "tariff": round(self.tariff, 4),
        }


@dataclass
class ForecastRecord:
    time: str
    load_forecast_kw: float
    pv_forecast_kw: float
    price_buy: float
    price_sell: float
    confidence: ForecastConfidence
    sources: dict[str, Any] = field(default_factory=dict)
    methods: dict[str, Any] = field(default_factory=dict)
    is_predicted: dict[str, bool] = field(default_factory=dict)
    prediction_bounds: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "time": self.time,
            "load_forecast_kw": round(self.load_forecast_kw, 6),
            "pv_forecast_kw": round(self.pv_forecast_kw, 6),
            "price_buy": round(self.price_buy, 6),
            "price_sell": round(self.price_sell, 6),
            "confidence": self.confidence.to_dict(),
        }
        if self.sources:
            payload["sources"] = self.sources
        if self.methods:
            payload["methods"] = self.methods
        if self.is_predicted:
            payload["is_predicted"] = self.is_predicted
        if self.prediction_bounds:
            payload["prediction_bounds"] = self.prediction_bounds
        return payload


@dataclass
class ForecastQualityReport:
    status: str
    missing_rate: dict[str, float]
    freshness: dict[str, int | None]
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "missing_rate": self.missing_rate,
            "freshness": self.freshness,
            "warnings": self.warnings,
            "errors": self.errors,
        }


@dataclass
class ForecastPackage:
    site_id: str
    forecast_id: str
    generated_at: str
    timezone: str
    horizon_hours: int
    horizon_minutes: int
    horizon_end_time: str | None
    horizon_source: str
    resolution_seconds: int
    usage_mode: str
    forecast_profile: str
    currency: str
    records: list[ForecastRecord]
    source_versions: dict[str, str]
    quality_report: ForecastQualityReport
    run_id: str | None = None
    weather_summary: dict[str, Any] = field(default_factory=dict)
    weather_series: list[dict[str, Any]] = field(default_factory=list)
    audit_context: dict[str, Any] = field(default_factory=dict)
    forecast_package_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "site_id": self.site_id,
            "forecast_id": self.forecast_id,
            "generated_at": self.generated_at,
            "timezone": self.timezone,
            "horizon_hours": self.horizon_hours,
            "horizon_minutes": self.horizon_minutes,
            "horizon_end_time": self.horizon_end_time,
            "horizon_source": self.horizon_source,
            "resolution_seconds": self.resolution_seconds,
            "usage_mode": self.usage_mode,
            "forecast_profile": self.forecast_profile,
            "currency": self.currency,
            "records": [record.to_dict() for record in self.records],
            "source_versions": self.source_versions,
            "quality_report": self.quality_report.to_dict(),
            "weather_summary": self.weather_summary,
            "weather_series": self.weather_series,
            "audit_context": self.audit_context,
        }
        if self.run_id:
            payload["run_id"] = self.run_id
        if self.forecast_package_path:
            payload["forecast_package_path"] = self.forecast_package_path
        return payload


@dataclass
class SiteConfig:
    site_id: str
    timezone: str = "Asia/Shanghai"
    display_name: str | None = None
    station_name: str | None = None
    site_alias: str | None = None
    station_location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    elevation_m: float | None = None
    country_code: str | None = None
    region: str | None = None
    telemetry_entity_id: str | None = None
    telemetry_tables: dict[str, Any] = field(default_factory=dict)
    load_power_policy: dict[str, Any] = field(default_factory=dict)
    pv_enabled: bool = True
    pv_capacity_kw: float = 200.0
    inverter_limit_kw: float = 200.0
    pv_tilt_deg: float | None = None
    pv_azimuth_deg: float | None = None
    pv_derate_factor: float = 0.86
    pv_temperature_coefficient_per_c: float = -0.004
    grid_import_limit_kw: float = 500.0
    grid_export_limit_kw: float = 100.0
    default_load_kw: float = 120.0
    default_price_buy: float = 0.0715
    default_price_sell: float = 0.0325
    currency: str = "EUR"
    tariff_provider: str = "local"
    entsoe_bidding_zone_eic: str | None = None
    retail_markup_per_kwh: float = 0.0
    grid_fee_per_kwh: float = 0.0
    sell_discount_ratio: float = 0.8
    allow_negative_price: bool = False
    negative_price_policy: dict[str, Any] = field(default_factory=dict)
    weather_provider: str = "open_meteo"
    weather_model: str = "best_match"
    geo_confidence: float | None = None
    geo_source: str | None = None
    geo_query: str | None = None
    source_version: str = "site_config_demo_default_v1"
    source_type: str = "demo_default"
    is_professional_config: bool = False
    warnings: list[str] = field(default_factory=list)


@dataclass
class TelemetrySnapshot:
    generated_at: str | None = None
    soc: float | None = None
    current_grid_kw: float | None = None
    current_pv_kw: float | None = None
    current_pcs_kw: float | None = None
    current_grid_total_kw: float | None = None
    current_pv_total_kw: float | None = None
    current_pv_active_kw: float | None = None
    current_pcs_grid_side_kw: float | None = None
    current_pcs_isolated_side_kw: float | None = None
    current_cabinet_total_active_kw: float | None = None
    current_load_active_power_kw: float | None = None
    load_active_power_source: str | None = None
    load_formula_version: str = "load_grid_plus_active_power_v2"
    include_pv_in_load: bool = False
    pcs_power_mode: str | None = None
    pcs_power_source: str | None = None
    pcs_available: bool = True
    alarms: list[str] = field(default_factory=list)
    telemetry_age_seconds: int | None = None
    source_version: str = "telemetry_snapshot_unavailable"
    warnings: list[str] = field(default_factory=list)

    @property
    def has_realtime_data(self) -> bool:
        return self.generated_at is not None

    @property
    def current_load_proxy_kw(self) -> float | None:
        grid = self.current_grid_total_kw
        if grid is None:
            grid = self.current_grid_kw
        active_power = self.current_load_active_power_kw
        if active_power is None:
            active_power = self.current_pcs_kw
        if grid is None and active_power is None:
            return None
        return max(0.0, float(grid or 0.0) + float(active_power or 0.0))


@dataclass
class TariffPeriod:
    days: list[str]
    start: str
    end: str
    price_buy: float
    price_sell: float


@dataclass
class TariffPlan:
    site_id: str
    timezone: str
    version: str
    currency: str
    periods: list[TariffPeriod]
    default_price_buy: float
    default_price_sell: float
    demand_charge_rate: float | None = None
    source: str = "local_tariff_json"
    warnings: list[str] = field(default_factory=list)


@dataclass
class WeatherForecast:
    source_version: str = "weather_unavailable"
    weather_age_seconds: int | None = None
    records: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ForecastSeriesResult:
    values: list[float]
    confidence: list[float]
    source_version: str
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    point_metadata: list[dict[str, Any]] = field(default_factory=list)
    lower_bounds: list[float | None] = field(default_factory=list)
    upper_bounds: list[float | None] = field(default_factory=list)


@dataclass
class BacktestRequest:
    site_id: str
    start: datetime | str
    end: datetime | str
    horizon_hours: int = 24
    resolution_seconds: int = 900
    model_profile: str = "mvp_baseline"
    timezone: str | None = "Asia/Shanghai"


@dataclass
class BacktestResult:
    site_id: str
    model_profile: str
    status: str
    metrics: dict[str, float | None]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "site_id": self.site_id,
            "model_profile": self.model_profile,
            "status": self.status,
            "metrics": self.metrics,
            "warnings": self.warnings,
        }
