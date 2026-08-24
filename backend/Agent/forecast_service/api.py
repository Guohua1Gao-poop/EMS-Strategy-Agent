from __future__ import annotations

import math
from typing import Any

from .models import BacktestRequest, BacktestResult, ForecastRequest
from .service import ForecastService
from .storage import ForecastStore


class ForecastApi:
    """Small API-style facade matching the README endpoint contracts.

    This is intentionally framework-neutral. A FastAPI router can call these
    methods without moving ForecastService business logic into the web layer.
    """

    def __init__(
        self,
        service: ForecastService | None = None,
        store: ForecastStore | None = None,
    ) -> None:
        self.service = service or ForecastService(store=store)
        self.store = store or self.service.store

    def create_forecast(self, site_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        package = self.service.generate(
            ForecastRequest(
                site_id=site_id,
                run_id=payload.get("run_id"),
                horizon_hours=int(payload.get("horizon_hours", 24)),
                horizon_minutes=(
                    int(payload["horizon_minutes"]) if payload.get("horizon_minutes") is not None else None
                ),
                horizon_end_time=payload.get("horizon_end_time"),
                horizon_source=str(payload.get("horizon_source", "default")),
                resolution_seconds=int(payload.get("resolution_seconds", 900)),
                generated_at=payload.get("generated_at"),
                timezone=payload.get("timezone"),
                forecast_profile=str(payload.get("forecast_profile", "mvp_baseline")),
                usage_mode=str(payload.get("usage_mode", "preview")),
                intent_id=payload.get("intent_id"),
                confirmed_at=payload.get("confirmed_at"),
                allow_demo_site_config=bool(payload.get("allow_demo_site_config", True)),
                force_refresh=bool(payload.get("force_refresh", False)),
            )
        )
        return {
            "forecast_id": package.forecast_id,
            "site_id": package.site_id,
            "generated_at": package.generated_at,
            "status": "ready" if package.quality_report.status != "fail" else "failed",
            "quality_status": package.quality_report.status,
            "records_count": len(package.records),
            "horizon_hours": package.horizon_hours,
            "horizon_minutes": package.horizon_minutes,
            "horizon_end_time": package.horizon_end_time,
            "horizon_source": package.horizon_source,
            "forecast_package_path": package.forecast_package_path,
            "usage_mode": package.usage_mode,
            "warnings": package.quality_report.warnings,
            "errors": package.quality_report.errors,
        }

    def get_latest_forecast(
        self,
        site_id: str,
        horizon_hours: int | None = 24,
        horizon_minutes: int | None = None,
        horizon_end_time: str | None = None,
        horizon_source: str | None = None,
    ) -> dict[str, Any] | None:
        if horizon_minutes is not None and horizon_hours is None:
            horizon_hours = max(1, math.ceil(horizon_minutes / 60))
        return self.store.latest(
            site_id=site_id,
            horizon_hours=horizon_hours,
            horizon_minutes=horizon_minutes,
            horizon_end_time=horizon_end_time,
            horizon_source=horizon_source,
        )

    def get_forecast(self, forecast_id: str) -> dict[str, Any]:
        return self.store.read(forecast_id)

    def backtest(self, site_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = BacktestRequest(
            site_id=site_id,
            start=payload["start"],
            end=payload["end"],
            horizon_hours=int(payload.get("horizon_hours", 24)),
            resolution_seconds=int(payload.get("resolution_seconds", 900)),
            model_profile=str(payload.get("model_profile", "mvp_baseline")),
            timezone=payload.get("timezone", "Asia/Shanghai"),
        )
        result = self._run_backtest(request)
        return result.to_dict()

    def _run_backtest(self, request: BacktestRequest) -> BacktestResult:
        return BacktestResult(
            site_id=request.site_id,
            model_profile=request.model_profile,
            status="warning",
            metrics={
                "mae": None,
                "rmse": None,
                "mape": None,
            },
            warnings=[
                "Backtest runner is not connected yet; metrics are unavailable until historical truth data is wired."
            ],
        )
