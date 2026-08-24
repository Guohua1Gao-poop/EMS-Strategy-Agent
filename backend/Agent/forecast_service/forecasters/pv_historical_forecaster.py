from __future__ import annotations

import math
import statistics
from datetime import datetime

from ..models import ForecastSeriesResult, SiteConfig, TelemetrySnapshot


class PVHistoricalForecaster:
    def forecast(
        self,
        time_index: list[datetime],
        history: list[dict[str, object]],
        snapshot: TelemetrySnapshot,
        site_config: SiteConfig,
    ) -> ForecastSeriesResult:
        if not site_config.pv_enabled:
            return ForecastSeriesResult(
                values=[0.0 for _ in time_index],
                confidence=[1.0 for _ in time_index],
                source_version="pv_disabled_v1",
                warnings=[],
            )
        if history:
            return self._forecast_from_history(time_index, history, snapshot, site_config)
        return self._fallback_forecast(time_index, snapshot, site_config)

    def _forecast_from_history(
        self,
        time_index: list[datetime],
        history: list[dict[str, object]],
        snapshot: TelemetrySnapshot,
        site_config: SiteConfig,
    ) -> ForecastSeriesResult:
        grouped: dict[tuple[int, int], list[float]] = {}
        for row in history:
            timestamp = row.get("time")
            pv_kw = row.get("pv_kw")
            if not isinstance(timestamp, datetime) or pv_kw is None:
                continue
            grouped.setdefault((timestamp.hour, timestamp.minute), []).append(float(pv_kw))

        raw_values: list[float] = []
        confidence: list[float] = []
        point_metadata: list[dict[str, object]] = []
        for item in time_index:
            candidates = grouped.get((item.hour, item.minute))
            if candidates:
                raw_values.append(max(0.0, statistics.median(candidates)))
                confidence.append(0.66)
                point_metadata.append(
                    {
                        "source": "pv_history",
                        "method": "same_slot_median_nowcast_scaled",
                        "is_predicted": True,
                        "history_samples": len(candidates),
                    }
                )
            else:
                raw_values.append(self._synthetic_pv_value(item, site_config))
                confidence.append(0.44)
                point_metadata.append(
                    {
                        "source": "pv_synthetic_profile",
                        "method": "daylight_sine_curve_fallback",
                        "is_predicted": True,
                        "history_samples": 0,
                    }
                )

        values = self._apply_realtime_scale(time_index, raw_values, snapshot)
        return ForecastSeriesResult(
            values=values,
            confidence=confidence,
            source_version="pv_historical_median_nowcast_v1",
            warnings=[],
            point_metadata=point_metadata,
        )

    def _fallback_forecast(
        self,
        time_index: list[datetime],
        snapshot: TelemetrySnapshot,
        site_config: SiteConfig,
    ) -> ForecastSeriesResult:
        raw_values = [self._synthetic_pv_value(item, site_config) for item in time_index]
        values = self._apply_realtime_scale(time_index, raw_values, snapshot)
        return ForecastSeriesResult(
            values=values,
            confidence=[0.4 for _ in values],
            source_version="pv_fallback_synthetic_curve_v1",
            warnings=[
                "PV history/weather is unavailable; PV forecast uses a conservative synthetic daily curve."
            ],
            point_metadata=[
                {
                    "source": "pv_synthetic_profile",
                    "method": "daylight_sine_curve_fallback",
                    "is_predicted": True,
                    "history_samples": 0,
                }
                for _ in values
            ],
        )

    def _synthetic_pv_value(self, item: datetime, site_config: SiteConfig) -> float:
        hour = item.hour + item.minute / 60
        sunrise = 6.0
        sunset = 18.5
        if hour <= sunrise or hour >= sunset:
            return 0.0
        daylight_ratio = (hour - sunrise) / (sunset - sunrise)
        shape = math.sin(math.pi * daylight_ratio)
        return round(max(0.0, site_config.pv_capacity_kw * 0.55 * shape), 6)

    def _apply_realtime_scale(
        self,
        time_index: list[datetime],
        values: list[float],
        snapshot: TelemetrySnapshot,
    ) -> list[float]:
        if not time_index or snapshot.current_pv_kw is None or values[0] <= 1.0:
            return values
        scale = max(0.4, min(1.4, float(snapshot.current_pv_kw) / values[0]))
        corrected: list[float] = []
        for index, value in enumerate(values):
            blend = max(0.0, 1.0 - index / 8)
            corrected.append(round(value * (scale * blend + (1.0 - blend)), 6))
        return corrected
