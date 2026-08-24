from __future__ import annotations

from datetime import datetime

from ..models import ForecastSeriesResult, SiteConfig, WeatherForecast


class PVPhysicalForecaster:
    def forecast(
        self,
        time_index: list[datetime],
        weather: WeatherForecast,
        site_config: SiteConfig,
    ) -> ForecastSeriesResult:
        if not site_config.pv_enabled:
            return ForecastSeriesResult(
                values=[0.0 for _ in time_index],
                confidence=[1.0 for _ in time_index],
                source_version="pv_disabled_v1",
                warnings=[],
            )
        if not weather.records:
            return ForecastSeriesResult(
                values=[],
                confidence=[],
                source_version="pv_open_meteo_weather_unavailable",
                warnings=[
                    "Weather source is unavailable; PV physical forecast is skipped."
                ],
            )

        values: list[float] = []
        confidence: list[float] = []
        point_metadata: list[dict[str, object]] = []
        weather_by_time = self._weather_by_time(weather)
        limit_kw = max(0.0, min(site_config.pv_capacity_kw, site_config.inverter_limit_kw))
        source_version = (
            "pv_open_meteo_gti_physical_v1"
            if weather.source_version.startswith("open_meteo")
            else "pv_weather_physical_v1"
        )
        base_confidence = 0.82
        geo = weather.metadata.get("geo") if isinstance(weather.metadata.get("geo"), dict) else {}
        geo_confidence = geo.get("confidence")
        if isinstance(geo_confidence, (int, float)):
            base_confidence = min(base_confidence, max(0.35, float(geo_confidence)))
        if weather.metadata.get("cached"):
            base_confidence = min(base_confidence, 0.68)

        for item in time_index:
            row = self._row_for_time(weather_by_time, item)
            if row is None:
                values.append(0.0)
                confidence.append(0.0)
                point_metadata.append(
                    {
                        "source": "pv_weather_missing",
                        "method": "weather_record_missing",
                        "is_predicted": True,
                    }
                )
                continue
            pv_kw = self._pv_kw_from_weather(row, site_config, limit_kw)
            values.append(round(pv_kw, 6))
            confidence.append(self._record_confidence(row, base_confidence))
            point_metadata.append(
                {
                    "source": "open_meteo_physical" if weather.source_version.startswith("open_meteo") else "weather_physical",
                    "method": "irradiance_temperature_physical_model",
                    "is_predicted": True,
                    "weather_time": row.get("time"),
                }
            )

        return ForecastSeriesResult(
            values=values,
            confidence=confidence,
            source_version=source_version,
            warnings=self._warnings(weather, site_config),
            point_metadata=point_metadata,
        )

    def _pv_kw_from_weather(
        self,
        row: dict[str, object],
        site_config: SiteConfig,
        limit_kw: float,
    ) -> float:
        poa = self._number(row.get("poa_global_w_m2"))
        if poa is None:
            poa = self._number(row.get("ghi_w_m2"))
        if poa is None:
            return 0.0
        is_day = self._number(row.get("is_day"))
        if is_day is not None and is_day <= 0:
            return 0.0
        poa = max(0.0, poa)
        if poa < 5.0:
            return 0.0

        temp_air_c = self._number(row.get("temp_air_c"))
        if temp_air_c is None:
            temp_air_c = 25.0
        cell_temp_c = temp_air_c + (poa / 800.0) * 20.0
        temp_factor = 1.0 + site_config.pv_temperature_coefficient_per_c * (cell_temp_c - 25.0)
        temp_factor = max(0.75, min(1.08, temp_factor))
        derate = max(0.1, min(1.2, site_config.pv_derate_factor))
        pv_kw = site_config.pv_capacity_kw * (poa / 1000.0) * temp_factor * derate
        return max(0.0, min(limit_kw, pv_kw))

    def _record_confidence(self, row: dict[str, object], base_confidence: float) -> float:
        if row.get("poa_global_w_m2") is None and row.get("ghi_w_m2") is not None:
            base_confidence = min(base_confidence, 0.58)
        if row.get("temp_air_c") is None:
            base_confidence = min(base_confidence, 0.72)
        return round(max(0.0, min(1.0, base_confidence)), 4)

    def _weather_by_time(self, weather: WeatherForecast) -> dict[str, dict[str, object]]:
        values: dict[str, dict[str, object]] = {}
        for row in weather.records:
            timestamp = row.get("time")
            if timestamp is None:
                continue
            values[str(timestamp)] = row
            try:
                parsed = datetime.fromisoformat(str(timestamp))
            except ValueError:
                continue
            values[parsed.isoformat(timespec="seconds")] = row
            values[parsed.replace(second=0, microsecond=0).isoformat(timespec="minutes")] = row
        return values

    def _row_for_time(
        self,
        weather_by_time: dict[str, dict[str, object]],
        item: datetime,
    ) -> dict[str, object] | None:
        candidates = [
            item.isoformat(timespec="seconds"),
            item.replace(second=0, microsecond=0).isoformat(timespec="minutes"),
            item.replace(tzinfo=None).isoformat(timespec="seconds"),
            item.replace(tzinfo=None, second=0, microsecond=0).isoformat(timespec="minutes"),
        ]
        for candidate in candidates:
            row = weather_by_time.get(candidate)
            if row is not None:
                return row
        return None

    def _warnings(self, weather: WeatherForecast, site_config: SiteConfig) -> list[str]:
        warnings: list[str] = []
        if site_config.pv_tilt_deg is None:
            warnings.append("PV physical forecast uses a latitude-based default tilt.")
        if site_config.pv_azimuth_deg is None:
            warnings.append("PV physical forecast assumes south-facing modules.")
        if weather.metadata.get("cached"):
            warnings.append("PV physical forecast is based on cached weather data.")
        return warnings

    @staticmethod
    def _number(value: object) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
