from __future__ import annotations

from datetime import datetime

from ..models import TelemetrySnapshot, WeatherForecast


class FeatureBuilder:
    def build(
        self,
        time_index: list[datetime],
        snapshot: TelemetrySnapshot,
        weather: WeatherForecast,
    ) -> list[dict[str, object]]:
        features: list[dict[str, object]] = []
        for item in time_index:
            features.append(
                {
                    "hour": item.hour,
                    "minute": item.minute,
                    "weekday": item.weekday(),
                    "is_weekend": item.weekday() >= 5,
                    "has_realtime_telemetry": snapshot.has_realtime_data,
                    "has_weather": bool(weather.records),
                }
            )
        return features
