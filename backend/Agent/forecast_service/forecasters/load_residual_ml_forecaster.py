from __future__ import annotations

from ..models import ForecastSeriesResult


class LoadResidualMLForecaster:
    def forecast_residual(self, base_result: ForecastSeriesResult) -> ForecastSeriesResult:
        return ForecastSeriesResult(
            values=[0.0 for _ in base_result.values],
            confidence=[0.0 for _ in base_result.values],
            source_version="load_residual_ml_not_configured",
            warnings=[
                "Load residual ML model is not configured; forecast uses baseline only."
            ],
        )
