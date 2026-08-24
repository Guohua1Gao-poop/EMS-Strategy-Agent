from __future__ import annotations

from ..models import TelemetrySnapshot


class FreshnessValidator:
    def validate(
        self,
        snapshot: TelemetrySnapshot,
        weather_age_seconds: int | None,
        warnings: list[str],
        errors: list[str],
    ) -> dict[str, int | None]:
        if not snapshot.has_realtime_data:
            warnings.append("Realtime telemetry is unavailable; forecast quality is downgraded.")
        elif snapshot.telemetry_age_seconds is not None and snapshot.telemetry_age_seconds > 180:
            errors.append("Realtime telemetry is older than 180 seconds.")

        if weather_age_seconds is not None and weather_age_seconds > 3 * 3600:
            warnings.append("Weather forecast is older than 3 hours; PV forecast should be downgraded.")

        return {
            "telemetry_age_seconds": snapshot.telemetry_age_seconds,
            "weather_age_seconds": weather_age_seconds,
            "forecast_age_seconds": 0,
        }
