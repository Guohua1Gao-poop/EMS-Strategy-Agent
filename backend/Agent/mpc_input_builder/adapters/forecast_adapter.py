from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from Agent.forecast_service import ForecastRequest, ForecastService
from Agent.forecast_service.storage import ForecastStore
from Agent.utils.currency import (
    DISPLAY_PRICE_UNIT,
    require_eur_currency,
    require_eur_price_unit,
)

from ..models import BuildRequest, SourceResult


class ForecastAdapter:
    """Fetch forecast records through ForecastService only.

    The adapter deliberately performs field mapping only; prediction logic stays
    inside ForecastService, matching the boundary in both README files.
    """

    def __init__(
        self,
        forecast_service: ForecastService | None = None,
        forecast_root: str | Path | None = None,
    ) -> None:
        self.forecast_service = forecast_service or ForecastService()
        self.forecast_store = ForecastStore(Path(forecast_root) if forecast_root else None)

    def fetch(self, request: BuildRequest) -> SourceResult:
        if request.forecast_package_path:
            payload = self._read_package_path(Path(request.forecast_package_path))
            return self._from_payload(payload, request.forecast_package_path)

        if request.forecast_version:
            payload = self.forecast_store.read(request.forecast_version)
            package_path = self.forecast_store.root / request.forecast_version / "forecast_package.json"
            return self._from_payload(payload, str(package_path))

        forecast = self.forecast_service.generate(
            ForecastRequest(
                site_id=request.site_id,
                run_id=request.run_id,
                horizon_hours=request.horizon_hours,
                horizon_minutes=request.horizon_minutes,
                horizon_end_time=request.horizon_end_time,
                horizon_source=request.horizon_source,
                resolution_seconds=request.resolution_seconds,
                generated_at=request.generated_at,
                timezone=request.timezone,
                forecast_profile=request.forecast_profile,
                usage_mode=request.usage_mode,
                intent_id=request.intent_id,
                confirmed_at=request.confirmed_at,
                allow_demo_site_config=request.allow_demo_site_config,
            )
        )
        payload = forecast.to_dict()
        return self._from_payload(payload, forecast.forecast_package_path)

    def _from_payload(self, payload: dict[str, Any], package_path: str | None) -> SourceResult:
        quality_report = payload.get("quality_report") if isinstance(payload.get("quality_report"), dict) else {}
        audit_context = payload.get("audit_context") if isinstance(payload.get("audit_context"), dict) else {}
        context = f"forecast package {payload.get('forecast_id') or package_path or 'forecast_unknown'}"
        currency = require_eur_currency(
            payload.get("currency") or audit_context.get("currency"),
            context=context,
        )
        price_unit = require_eur_price_unit(
            payload.get("price_unit") or audit_context.get("price_unit") or DISPLAY_PRICE_UNIT,
            context=context,
        )
        records = payload.get("records")
        if not isinstance(records, list):
            records = []
        weather_summary = payload.get("weather_summary")
        if not isinstance(weather_summary, dict):
            weather_summary = audit_context.get("weather_summary") if isinstance(audit_context, dict) else None
        weather_series = payload.get("weather_series")
        if not isinstance(weather_series, list):
            weather_series = []
        record_metadata = [
            {
                "time": record.get("time"),
                "confidence": record.get("confidence", {}),
                "sources": record.get("sources", {}),
                "methods": record.get("methods", {}),
                "is_predicted": record.get("is_predicted", {}),
                "prediction_bounds": record.get("prediction_bounds", {}),
            }
            for record in records
            if isinstance(record, dict)
        ]

        return SourceResult(
            source="forecast_service",
            version=str(payload.get("forecast_id") or "forecast_unknown"),
            generated_at=str(payload.get("generated_at") or ""),
            status=str(quality_report.get("status") or payload.get("status") or "unknown"),
            records=[
                {
                    "time": record.get("time"),
                    "load_kw": record.get("load_kw", record.get("load_forecast_kw")),
                    "pv_kw": record.get("pv_kw", record.get("pv_forecast_kw")),
                    "price_buy": record.get("price_buy"),
                    "price_sell": record.get("price_sell"),
                    "confidence": record.get("confidence", {}),
                    "sources": record.get("sources", {}),
                    "methods": record.get("methods", {}),
                    "is_predicted": record.get("is_predicted", {}),
                    "prediction_bounds": record.get("prediction_bounds", {}),
                }
                for record in records
                if isinstance(record, dict)
            ],
            warnings=[str(item) for item in quality_report.get("warnings", [])],
            errors=[str(item) for item in quality_report.get("errors", [])],
            metadata={
                "forecast_package_path": package_path,
                "source_versions": payload.get("source_versions", {}),
                "usage_mode": payload.get("usage_mode"),
                "forecast_profile": payload.get("forecast_profile"),
                "currency": currency,
                "price_unit": price_unit,
                "timezone": payload.get("timezone"),
                "horizon_hours": payload.get("horizon_hours"),
                "horizon_minutes": payload.get("horizon_minutes"),
                "horizon_end_time": payload.get("horizon_end_time"),
                "horizon_source": payload.get("horizon_source"),
                "resolution_seconds": payload.get("resolution_seconds"),
                "quality_report": quality_report,
                "audit_context": audit_context,
                "weather_summary": weather_summary if isinstance(weather_summary, dict) else None,
                "weather_series": [item for item in weather_series if isinstance(item, dict)],
                "record_metadata": record_metadata,
            },
        )

    @staticmethod
    def _read_package_path(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise FileNotFoundError(f"Forecast package not found: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Forecast package must be a JSON object: {path}")
        return payload
