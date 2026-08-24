from __future__ import annotations

import math
import re
from datetime import datetime

from .adapters import (
    CloudDataToolkitClient,
    SiteConfigAdapter,
    TariffPlanAdapter,
    TelemetryHistoryAdapter,
    TelemetrySnapshotAdapter,
    WeatherAdapter,
)
from .correction import BiasCorrector, ConstraintClipper, NowcastBlender
from .forecasters import (
    LoadBaselineForecaster,
    LoadResidualMLForecaster,
    PVHistoricalForecaster,
    PVPhysicalForecaster,
    TariffRuleForecaster,
)
from .models import (
    ForecastConfidence,
    ForecastPackage,
    ForecastRecord,
    ForecastRequest,
    isoformat_seconds,
)
from .preparation import FeatureBuilder, Resampler, SiteTableResolver, TimeIndexFactory
from .price_forecast_service import PriceForecastService
from .storage import ForecastStore
from .validators import QualityValidator
from .weather_insight_service import WeatherInsightService


class ForecastService:
    def __init__(
        self,
        site_config_adapter: SiteConfigAdapter | None = None,
        telemetry_history_adapter: TelemetryHistoryAdapter | None = None,
        telemetry_snapshot_adapter: TelemetrySnapshotAdapter | None = None,
        tariff_plan_adapter: TariffPlanAdapter | None = None,
        weather_adapter: WeatherAdapter | None = None,
        store: ForecastStore | None = None,
    ) -> None:
        cloud_client = CloudDataToolkitClient()
        self.site_config_adapter = site_config_adapter or SiteConfigAdapter(cloud_client)
        self.telemetry_history_adapter = telemetry_history_adapter or TelemetryHistoryAdapter(cloud_client)
        self.telemetry_snapshot_adapter = telemetry_snapshot_adapter or TelemetrySnapshotAdapter(cloud_client)
        self.tariff_plan_adapter = tariff_plan_adapter or TariffPlanAdapter()
        self.weather_adapter = weather_adapter or WeatherAdapter()
        self.site_table_resolver = SiteTableResolver()
        self.resampler = Resampler()
        self.feature_builder = FeatureBuilder()
        self.time_index_factory = TimeIndexFactory()
        self.load_forecaster = LoadBaselineForecaster()
        self.load_residual_forecaster = LoadResidualMLForecaster()
        self.pv_forecaster = PVHistoricalForecaster()
        self.pv_physical_forecaster = PVPhysicalForecaster()
        self.tariff_forecaster = TariffRuleForecaster()
        self.price_forecast_service = PriceForecastService(tariff_forecaster=self.tariff_forecaster)
        self.bias_corrector = BiasCorrector()
        self.nowcast_blender = NowcastBlender()
        self.constraint_clipper = ConstraintClipper()
        self.quality_validator = QualityValidator()
        self.weather_insight_service = WeatherInsightService()
        self.store = store or ForecastStore()

    def generate(self, request: ForecastRequest) -> ForecastPackage:
        site_config = self.site_config_adapter.fetch(request)
        generated_at = request.normalized_generated_at(site_config.timezone)
        confirmed_at = request.normalized_confirmed_at(site_config.timezone)
        horizon_minutes = request.effective_horizon_minutes()
        horizon_hours = max(1, math.ceil(horizon_minutes / 60))
        site_table_mapping = self.site_table_resolver.resolve(request, site_config)
        time_index = self.time_index_factory.build(request, generated_at)

        snapshot = self.telemetry_snapshot_adapter.fetch(request, site_config)
        history = self.telemetry_history_adapter.fetch(request, site_config)
        weather = self.weather_adapter.fetch(request, site_config)
        tariff_plan = self.tariff_plan_adapter.fetch(request, site_config)
        features = self.feature_builder.build(time_index, snapshot, weather)

        load_result = self.load_forecaster.forecast(time_index, history, snapshot, site_config)
        load_residual_result = self.load_residual_forecaster.forecast_residual(load_result)
        pv_result = self.pv_forecaster.forecast(time_index, history, snapshot, site_config)
        pv_physical_result = self.pv_physical_forecaster.forecast(time_index, weather, site_config)
        price_result = self.price_forecast_service.resolve(
            time_index=time_index,
            request=request,
            site_config=site_config,
            tariff_plan=tariff_plan,
        )
        price_buy_result, price_sell_result = price_result.buy, price_result.sell

        load_values = self.resampler.align_future_series(time_index, load_result.values)
        pv_values = self.resampler.align_future_series(time_index, pv_result.values)
        pv_physical_values = self.resampler.align_future_series(time_index, pv_physical_result.values)
        price_buy_values = self.resampler.align_future_series(time_index, price_buy_result.values)
        price_sell_values = self.resampler.align_future_series(time_index, price_sell_result.values)
        load_confidence = self.resampler.align_future_series(time_index, load_result.confidence, 0.0)
        load_lower_bounds = self._align_optional_bounds(time_index, load_result.lower_bounds)
        load_upper_bounds = self._align_optional_bounds(time_index, load_result.upper_bounds)
        pv_confidence = self.resampler.align_future_series(time_index, pv_result.confidence, 0.0)
        pv_physical_confidence = self.resampler.align_future_series(
            time_index,
            pv_physical_result.confidence,
            0.0,
        )
        tariff_confidence = self.resampler.align_future_series(time_index, price_buy_result.confidence, 0.0)
        load_point_metadata = self._align_point_metadata(
            time_index,
            load_result.point_metadata,
            self._default_point_metadata(load_result.source_version, "baseline_forecast", True),
        )
        pv_point_metadata = self._align_point_metadata(
            time_index,
            pv_result.point_metadata,
            self._default_point_metadata(pv_result.source_version, "historical_forecast", True),
        )
        pv_physical_point_metadata = self._align_point_metadata(
            time_index,
            pv_physical_result.point_metadata,
            self._default_point_metadata(pv_physical_result.source_version, "physical_forecast", True),
        )
        price_point_metadata = self._align_point_metadata(
            time_index,
            price_buy_result.point_metadata,
            self._default_point_metadata(price_buy_result.source_version, "price_forecast", True),
        )

        if weather.records and pv_physical_values:
            pv_values, pv_confidence = self._blend_pv_forecasts(
                time_index=time_index,
                historical_values=pv_values,
                physical_values=pv_physical_values,
                historical_confidence=pv_confidence,
                physical_confidence=pv_physical_confidence,
            )
            pv_point_metadata = self._blend_pv_point_metadata(
                historical_metadata=pv_point_metadata,
                physical_metadata=pv_physical_point_metadata,
            )

        load_correction_warning = self.bias_corrector.load_correction_warning(load_values, snapshot)
        corrected_load_values = self.bias_corrector.correct_load(load_values, snapshot)
        corrected_pv_values = self.bias_corrector.correct_pv(pv_values, snapshot)
        load_values = self.nowcast_blender.blend(load_values, corrected_load_values)
        pv_values = self.nowcast_blender.blend(pv_values, corrected_pv_values)

        load_values, load_clip_warnings = self.constraint_clipper.clip_load(load_values)
        pv_values, pv_clip_warnings = self.constraint_clipper.clip_pv(pv_values, site_config)
        price_buy_values, price_buy_warnings = self.constraint_clipper.clip_price(
            price_buy_values,
            "price_buy",
            allow_negative_price=site_config.allow_negative_price,
        )
        price_sell_values, price_sell_warnings = self.constraint_clipper.clip_price(
            price_sell_values,
            "price_sell",
            allow_negative_price=site_config.allow_negative_price,
        )

        records = self._build_records(
            time_index=time_index,
            load_values=load_values,
            pv_values=pv_values,
            price_buy_values=price_buy_values,
            price_sell_values=price_sell_values,
            load_confidence=load_confidence,
            load_lower_bounds=load_lower_bounds,
            load_upper_bounds=load_upper_bounds,
            pv_confidence=pv_confidence,
            tariff_confidence=tariff_confidence,
            load_point_metadata=load_point_metadata,
            pv_point_metadata=pv_point_metadata,
            price_point_metadata=price_point_metadata,
        )

        source_versions = {
            "load_model": load_result.source_version,
            "pv_model": (
                f"{pv_physical_result.source_version}+{pv_result.source_version}"
                if weather.records and pv_physical_values
                else pv_result.source_version
            ),
            "tariff": price_buy_result.source_version,
            "telemetry_snapshot": snapshot.source_version,
            "site_config": site_config.source_version,
            "site_table_mapping": str(site_table_mapping.get("source_version", "site_table_mapping_unresolved")),
            "weather": weather.source_version,
        }
        weather_summary = self.weather_insight_service.build(
            weather.records,
            source_version=weather.source_version,
            weather_age_seconds=weather.weather_age_seconds,
            metadata=weather.metadata,
            horizon_minutes=horizon_minutes,
        )
        weather_series = self.weather_insight_service.compact_series(
            weather.records,
            horizon_minutes=horizon_minutes,
        )

        warnings = []
        if request.usage_mode not in {"preview", "proposal", "scheduled", "backtest"}:
            warnings.append(
                f"Unknown usage_mode={request.usage_mode}; forecast is treated as preview-quality."
            )
        if request.usage_mode == "proposal" and not request.intent_id:
            warnings.append(
                "Proposal-mode forecast has no confirmed intent_id; downstream Agent must not use it for a formal proposal."
            )
        if site_config.source_type == "demo_default":
            warnings.append(
                "Site capability limits come from demo defaults and must not be treated as professional equipment configuration."
            )
        warnings.extend(site_config.warnings)
        warnings.extend(snapshot.warnings)
        warnings.extend(weather.warnings)
        warnings.extend(tariff_plan.warnings)
        warnings.extend(load_result.warnings)
        warnings.extend(load_residual_result.warnings)
        warnings.extend(pv_result.warnings)
        if pv_physical_result.warnings and weather.records:
            warnings.extend(pv_physical_result.warnings)
        warnings.extend(price_buy_result.warnings)
        if load_correction_warning:
            warnings.append(load_correction_warning)
        warnings.extend(load_clip_warnings)
        warnings.extend(pv_clip_warnings)
        warnings.extend(price_buy_warnings)
        warnings.extend(price_sell_warnings)
        weather_records_count = len(weather.records)
        if weather_records_count and weather_records_count < len(time_index):
            warnings.append(
                f"Weather records count is {weather_records_count}, below forecast records count {len(time_index)}; "
                "missing weather steps fall back to historical PV confidence."
            )
        if load_result.metadata.get("load_source"):
            warnings.append(f"load_source={load_result.metadata['load_source']}")
        if horizon_minutes * 60 % request.resolution_seconds:
            warnings.append(
                "Requested horizon is not an exact multiple of resolution_seconds; "
                "forecast is aligned to the next time grid step."
            )

        quality_report = self.quality_validator.validate(
            records=records,
            generated_at=generated_at,
            horizon_hours=horizon_hours,
            horizon_minutes=horizon_minutes,
            resolution_seconds=request.resolution_seconds,
            site_config=site_config,
            snapshot=snapshot,
            warnings=warnings,
            source_versions=source_versions,
            usage_mode=request.usage_mode,
            weather_age_seconds=weather.weather_age_seconds,
            weather_metadata=weather.metadata,
            backtest_metrics=None,
        )

        forecast_id = self._forecast_id(
            site_id=request.site_id,
            generated_at=generated_at,
            usage_mode=request.usage_mode,
            run_id=request.run_id,
        )
        package = ForecastPackage(
            site_id=request.site_id,
            forecast_id=forecast_id,
            generated_at=isoformat_seconds(generated_at),
            timezone=site_config.timezone,
            horizon_hours=horizon_hours,
            horizon_minutes=horizon_minutes,
            horizon_end_time=request.horizon_end_time,
            horizon_source=request.horizon_source,
            resolution_seconds=request.resolution_seconds,
            usage_mode=request.usage_mode,
            forecast_profile=request.forecast_profile,
            currency=price_result.currency,
            records=records,
            source_versions=source_versions,
            quality_report=quality_report,
            run_id=request.run_id,
            weather_summary=weather_summary,
            weather_series=weather_series,
            audit_context={
                "run_id": request.run_id,
                "intent_id": request.intent_id,
                "confirmed_at": isoformat_seconds(confirmed_at) if confirmed_at else None,
                "usage_mode": request.usage_mode,
                "horizon_minutes": horizon_minutes,
                "horizon_end_time": request.horizon_end_time,
                "horizon_source": request.horizon_source,
                "site_config_source_type": site_config.source_type,
                "is_professional_site_config": site_config.is_professional_config,
                "site_table_mapping": site_table_mapping,
                "feature_records_count": len(features),
                "weather_source_version": weather.source_version,
                "weather_metadata": weather.metadata,
                "weather_summary": weather_summary,
                "currency": price_result.currency,
                "price_unit": f"{price_result.currency}/kWh",
                "tariff_context": price_result.context,
                "current_soc": snapshot.soc,
                "current_grid_kw": snapshot.current_grid_kw,
                "current_pv_kw": snapshot.current_pv_kw,
                "current_pcs_kw": snapshot.current_pcs_kw,
                "current_load_proxy_kw": snapshot.current_load_proxy_kw,
                "load_formula": "grid_total_active_power + active_power",
                "load_formula_version": snapshot.load_formula_version,
                "include_pv_in_load": snapshot.include_pv_in_load,
                "current_load_active_power_kw": snapshot.current_load_active_power_kw,
                "load_active_power_source": snapshot.load_active_power_source,
                "current_grid_total_kw": snapshot.current_grid_total_kw,
                "current_pv_total_kw": snapshot.current_pv_total_kw,
                "current_pv_active_kw": snapshot.current_pv_active_kw,
                "current_pcs_grid_side_kw": snapshot.current_pcs_grid_side_kw,
                "current_pcs_isolated_side_kw": snapshot.current_pcs_isolated_side_kw,
                "current_cabinet_total_active_kw": snapshot.current_cabinet_total_active_kw,
                "pcs_power_mode": snapshot.pcs_power_mode,
                "pcs_power_source": snapshot.pcs_power_source,
                "telemetry_snapshot": {
                    "generated_at": snapshot.generated_at,
                    "soc": snapshot.soc,
                    "current_grid_kw": snapshot.current_grid_kw,
                    "current_pv_kw": snapshot.current_pv_kw,
                    "current_pcs_kw": snapshot.current_pcs_kw,
                    "current_load_proxy_kw": snapshot.current_load_proxy_kw,
                    "load_formula": "grid_total_active_power + active_power",
                    "load_formula_version": snapshot.load_formula_version,
                    "include_pv_in_load": snapshot.include_pv_in_load,
                    "current_load_active_power_kw": snapshot.current_load_active_power_kw,
                    "load_active_power_source": snapshot.load_active_power_source,
                    "current_grid_total_kw": snapshot.current_grid_total_kw,
                    "current_pv_total_kw": snapshot.current_pv_total_kw,
                    "current_pv_active_kw": snapshot.current_pv_active_kw,
                    "current_pcs_grid_side_kw": snapshot.current_pcs_grid_side_kw,
                    "current_pcs_isolated_side_kw": snapshot.current_pcs_isolated_side_kw,
                    "current_cabinet_total_active_kw": snapshot.current_cabinet_total_active_kw,
                    "pcs_power_mode": snapshot.pcs_power_mode,
                    "pcs_power_source": snapshot.pcs_power_source,
                    "pcs_available": snapshot.pcs_available,
                    "alarms": snapshot.alarms,
                    "telemetry_age_seconds": snapshot.telemetry_age_seconds,
                    "source_version": snapshot.source_version,
                    "source_type": "forecast_service_realtime",
                },
            },
        )
        return self.store.write(package)

    def _build_records(
        self,
        time_index: list[datetime],
        load_values: list[float],
        pv_values: list[float],
        price_buy_values: list[float],
        price_sell_values: list[float],
        load_confidence: list[float],
        load_lower_bounds: list[float | None],
        load_upper_bounds: list[float | None],
        pv_confidence: list[float],
        tariff_confidence: list[float],
        load_point_metadata: list[dict[str, object]],
        pv_point_metadata: list[dict[str, object]],
        price_point_metadata: list[dict[str, object]],
    ) -> list[ForecastRecord]:
        records: list[ForecastRecord] = []
        for index, item in enumerate(time_index):
            load_meta = load_point_metadata[index] if index < len(load_point_metadata) else {}
            pv_meta = pv_point_metadata[index] if index < len(pv_point_metadata) else {}
            price_meta = price_point_metadata[index] if index < len(price_point_metadata) else {}
            prediction_bounds = self._prediction_bounds(
                index=index,
                load_value=load_values[index],
                load_lower_bounds=load_lower_bounds,
                load_upper_bounds=load_upper_bounds,
                load_meta=load_meta,
            )
            records.append(
                ForecastRecord(
                    time=isoformat_seconds(item),
                    load_forecast_kw=load_values[index],
                    pv_forecast_kw=pv_values[index],
                    price_buy=price_buy_values[index],
                    price_sell=price_sell_values[index],
                    confidence=ForecastConfidence(
                        load=load_confidence[index],
                        pv=pv_confidence[index],
                        tariff=tariff_confidence[index],
                    ),
                    sources={
                        "load": str(load_meta.get("source") or "unknown"),
                        "pv": str(pv_meta.get("source") or "unknown"),
                        "price": str(price_meta.get("source") or "unknown"),
                    },
                    methods={
                        "load": str(load_meta.get("method") or "unknown"),
                        "pv": str(pv_meta.get("method") or "unknown"),
                        "price": str(price_meta.get("method") or "unknown"),
                    },
                    is_predicted={
                        "load": bool(load_meta.get("is_predicted", True)),
                        "pv": bool(pv_meta.get("is_predicted", True)),
                        "price": bool(price_meta.get("is_predicted", True)),
                    },
                    prediction_bounds=prediction_bounds,
                )
            )
        return records

    @staticmethod
    def _align_optional_bounds(time_index: list[datetime], values: list[float | None]) -> list[float | None]:
        if len(values) == len(time_index):
            return values
        if not values:
            return [None for _ in time_index]
        if len(values) > len(time_index):
            return values[: len(time_index)]
        return values + [values[-1] for _ in range(len(time_index) - len(values))]

    @staticmethod
    def _prediction_bounds(
        *,
        index: int,
        load_value: float,
        load_lower_bounds: list[float | None],
        load_upper_bounds: list[float | None],
        load_meta: dict[str, object],
    ) -> dict[str, object]:
        lower = load_lower_bounds[index] if index < len(load_lower_bounds) else None
        upper = load_upper_bounds[index] if index < len(load_upper_bounds) else None
        if lower is None or upper is None:
            interval = load_meta.get("prediction_interval_kw")
            if isinstance(interval, dict):
                lower = interval.get("lower")
                upper = interval.get("upper")
        bounds: dict[str, object] = {}
        if lower is not None and upper is not None:
            try:
                lower = min(float(lower), float(load_value))
                upper = max(float(upper), float(load_value))
            except (TypeError, ValueError):
                return bounds
            bounds["load_kw"] = {"lower": lower, "upper": upper}
        return bounds

    def _forecast_id(
        self,
        site_id: str,
        generated_at: datetime,
        usage_mode: str,
        run_id: str | None = None,
    ) -> str:
        safe_site_id = re.sub(r"[^A-Za-z0-9_-]+", "_", site_id).strip("_")
        safe_usage_mode = re.sub(r"[^A-Za-z0-9_-]+", "_", usage_mode).strip("_") or "preview"
        suffix = f"_{re.sub(r'[^A-Za-z0-9_-]+', '_', run_id).strip('_')}" if run_id else ""
        return f"forecast_{safe_site_id}_{generated_at.strftime('%Y%m%d_%H%M%S')}_{safe_usage_mode}{suffix}"

    def _blend_pv_forecasts(
        self,
        *,
        time_index: list[datetime],
        historical_values: list[float],
        physical_values: list[float],
        historical_confidence: list[float],
        physical_confidence: list[float],
    ) -> tuple[list[float], list[float]]:
        values: list[float] = []
        confidence: list[float] = []
        for index, _ in enumerate(time_index):
            historical = historical_values[index] if index < len(historical_values) else 0.0
            physical = physical_values[index] if index < len(physical_values) else 0.0
            historical_conf = historical_confidence[index] if index < len(historical_confidence) else 0.0
            physical_conf = physical_confidence[index] if index < len(physical_confidence) else 0.0
            physical_weight = self._pv_physical_weight(index)
            historical_weight = 1.0 - physical_weight
            if historical_conf <= 0:
                physical_weight = 1.0
                historical_weight = 0.0
            if physical_conf <= 0:
                physical_weight = 0.0
                historical_weight = 1.0
            values.append(round(physical * physical_weight + historical * historical_weight, 6))
            confidence.append(
                round(
                    max(0.0, min(1.0, physical_conf * physical_weight + historical_conf * historical_weight)),
                    4,
                )
            )
        return values, confidence

    @staticmethod
    def _default_point_metadata(source: str, method: str, is_predicted: bool) -> dict[str, object]:
        return {
            "source": source or "unknown",
            "method": method,
            "is_predicted": is_predicted,
        }

    @staticmethod
    def _align_point_metadata(
        time_index: list[datetime],
        metadata: list[dict[str, object]],
        default_item: dict[str, object],
    ) -> list[dict[str, object]]:
        if len(metadata) == len(time_index):
            return [dict(item) if isinstance(item, dict) else dict(default_item) for item in metadata]
        if not metadata:
            return [dict(default_item) for _ in time_index]
        if len(metadata) > len(time_index):
            return [dict(item) if isinstance(item, dict) else dict(default_item) for item in metadata[: len(time_index)]]
        items = [dict(item) if isinstance(item, dict) else dict(default_item) for item in metadata]
        last = dict(items[-1]) if items else dict(default_item)
        items.extend(dict(last) for _ in range(len(time_index) - len(items)))
        return items

    @staticmethod
    def _blend_pv_point_metadata(
        *,
        historical_metadata: list[dict[str, object]],
        physical_metadata: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        count = max(len(historical_metadata), len(physical_metadata))
        values: list[dict[str, object]] = []
        for index in range(count):
            historical = historical_metadata[index] if index < len(historical_metadata) else {}
            physical = physical_metadata[index] if index < len(physical_metadata) else {}
            physical_confident = bool(physical.get("source")) and str(physical.get("source")) != "pv_open_meteo_weather_unavailable"
            if physical_confident:
                values.append(
                    {
                        "source": "pv_physical_history_blend",
                        "method": "open_meteo_physical_blended_with_historical_profile",
                        "is_predicted": True,
                        "physical_source": physical.get("source"),
                        "historical_source": historical.get("source"),
                    }
                )
            else:
                values.append(dict(historical))
        return values

    @staticmethod
    def _pv_physical_weight(index: int) -> float:
        if index < 8:
            return 0.45
        if index < 96:
            return 0.75
        return 0.85
