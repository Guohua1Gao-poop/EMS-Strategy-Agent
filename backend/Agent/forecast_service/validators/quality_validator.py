from __future__ import annotations

from datetime import datetime

from ..models import ForecastQualityReport, ForecastRecord, SiteConfig, TelemetrySnapshot
from .backtest_metric_validator import BacktestMetricValidator
from .completeness_validator import CompletenessValidator
from .freshness_validator import FreshnessValidator
from .range_validator import RangeValidator


class QualityValidator:
    def __init__(self) -> None:
        self.completeness_validator = CompletenessValidator()
        self.freshness_validator = FreshnessValidator()
        self.range_validator = RangeValidator()
        self.backtest_metric_validator = BacktestMetricValidator()

    def validate(
        self,
        records: list[ForecastRecord],
        generated_at: datetime,
        horizon_hours: int,
        horizon_minutes: int | None,
        resolution_seconds: int,
        site_config: SiteConfig,
        snapshot: TelemetrySnapshot,
        warnings: list[str],
        source_versions: dict[str, str],
        usage_mode: str = "preview",
        weather_age_seconds: int | None = None,
        weather_metadata: dict[str, object] | None = None,
        backtest_metrics: dict[str, float | None] | None = None,
    ) -> ForecastQualityReport:
        _ = generated_at
        errors: list[str] = []
        all_warnings = list(dict.fromkeys(warnings))
        missing_rate = self.completeness_validator.missing_rate(records)

        if not records:
            errors.append("Forecast records are empty.")
        else:
            self._validate_time(records, resolution_seconds, errors)
            self._validate_horizon(records, horizon_hours, horizon_minutes, resolution_seconds, all_warnings)
            self.completeness_validator.validate(records, errors)
            self.range_validator.validate(records, site_config, errors)

        freshness = self.freshness_validator.validate(
            snapshot=snapshot,
            weather_age_seconds=weather_age_seconds,
            warnings=all_warnings,
            errors=errors,
        )
        self.backtest_metric_validator.validate(backtest_metrics or {}, all_warnings)

        if usage_mode == "proposal" and site_config.source_type == "demo_default":
            all_warnings.append(
                "Proposal-mode forecast uses demo site configuration; MpcInputBuilder must not treat these limits as professional equipment constraints."
            )
        if usage_mode == "proposal":
            weather_source = str(source_versions.get("weather") or "")
            if weather_source in {"weather_unavailable", "weather_geo_unresolved", "open_meteo_unavailable"}:
                errors.append("Proposal-mode forecast requires resolved Open-Meteo weather data.")
            geo_confidence = self._geo_confidence(site_config, weather_metadata or {})
            if geo_confidence is not None and geo_confidence < 0.7:
                errors.append("Proposal-mode forecast requires geo_confidence >= 0.7.")

        for key in ("load_model", "pv_model", "tariff", "telemetry_snapshot", "site_config"):
            if key not in source_versions:
                errors.append(f"source_versions.{key} is missing.")

        status = "fail" if errors else ("warning" if all_warnings else "pass")
        return ForecastQualityReport(
            status=status,
            missing_rate=missing_rate,
            freshness=freshness,
            warnings=list(dict.fromkeys(all_warnings)),
            errors=errors,
        )

    def _geo_confidence(
        self,
        site_config: SiteConfig,
        weather_metadata: dict[str, object],
    ) -> float | None:
        geo_confidence = site_config.geo_confidence
        geo_metadata = weather_metadata.get("geo")
        if isinstance(geo_metadata, dict):
            value = geo_metadata.get("confidence")
            try:
                geo_confidence = float(value) if value is not None else geo_confidence
            except (TypeError, ValueError):
                pass
        return geo_confidence

    def _validate_time(
        self,
        records: list[ForecastRecord],
        resolution_seconds: int,
        errors: list[str],
    ) -> None:
        timestamps = [datetime.fromisoformat(record.time) for record in records]
        for previous, current in zip(timestamps, timestamps[1:]):
            if current <= previous:
                errors.append("Forecast record timestamps must be strictly increasing.")
                return
            actual_step = int((current - previous).total_seconds())
            if actual_step != resolution_seconds:
                errors.append("Forecast record timestamps do not match resolution_seconds.")
                return

    def _validate_horizon(
        self,
        records: list[ForecastRecord],
        horizon_hours: int,
        horizon_minutes: int | None,
        resolution_seconds: int,
        warnings: list[str],
    ) -> None:
        effective_minutes = horizon_minutes if horizon_minutes is not None else horizon_hours * 60
        expected = (effective_minutes * 60 + resolution_seconds - 1) // resolution_seconds
        if len(records) != expected:
            warnings.append(
                f"Forecast records count is {len(records)}, expected {expected} for the requested horizon."
            )
