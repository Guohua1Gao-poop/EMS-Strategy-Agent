from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..models import ForecastRequest, SiteConfig, WeatherForecast
from .site_geo_resolver import GeoResolution, SiteGeoResolver


class WeatherAdapter:
    def __init__(
        self,
        geo_resolver: SiteGeoResolver | None = None,
        cache_root: str | Path | None = None,
    ) -> None:
        agent_root = Path(__file__).resolve().parents[2]
        self.geo_resolver = geo_resolver or SiteGeoResolver()
        self.cache_root = Path(cache_root) if cache_root else agent_root / "var" / "weather"
        self.base_url = os.getenv("OPEN_METEO_BASE_URL") or "https://api.open-meteo.com/v1/forecast"
        self.customer_base_url = os.getenv("OPEN_METEO_CUSTOMER_BASE_URL") or "https://customer-api.open-meteo.com/v1/forecast"
        self.api_key = os.getenv("OPEN_METEO_API_KEY")
        self.timeout_seconds = float(os.getenv("OPEN_METEO_TIMEOUT_SECONDS", "30"))
        self.retry_attempts = max(1, int(os.getenv("OPEN_METEO_RETRY_ATTEMPTS", "3")))
        self.cache_ttl_seconds = int(os.getenv("OPEN_METEO_CACHE_TTL_SECONDS", "900"))
        self.last_good_max_age_seconds = int(os.getenv("OPEN_METEO_LAST_GOOD_MAX_AGE_SECONDS", "7200"))

    def fetch(self, request: ForecastRequest, site_config: SiteConfig) -> WeatherForecast:
        if str(site_config.weather_provider or "open_meteo").lower() not in {"open_meteo", "open-meteo"}:
            return WeatherForecast(
                source_version="weather_provider_not_supported",
                weather_age_seconds=None,
                records=[],
                warnings=[f"Weather provider {site_config.weather_provider} is not supported; Open-Meteo is expected."],
            )

        geo = self.geo_resolver.resolve(site_config)
        self._apply_geo_to_site_config(site_config, geo)
        if not geo.resolved:
            return WeatherForecast(
                source_version="weather_geo_unresolved",
                weather_age_seconds=None,
                records=[],
                warnings=geo.warnings,
                metadata={"geo": self._geo_metadata(geo)},
            )

        cache_context = self._cache_context(request, site_config, geo)
        cached = self._read_latest_cache(site_config.site_id)
        cached_age_seconds = self._payload_age_seconds(cached) if cached else None
        cache_compatible = self._is_cache_compatible(cached, cache_context) if cached else False
        bypass_ttl_cache = self._should_bypass_ttl_cache(request)
        if (
            not bypass_ttl_cache
            and cached
            and cache_compatible
            and cached_age_seconds is not None
            and cached_age_seconds <= self.cache_ttl_seconds
        ):
            return self._forecast_from_payload(cached, geo, from_cache=True)

        error_message = "unknown error"
        try:
            payload = self._fetch_open_meteo_with_fallback(request, site_config, geo)
            self._write_cache(site_config.site_id, payload)
            return self._forecast_from_payload(payload, geo, from_cache=False)
        except Exception as exc:
            error_message = str(exc) or exc.__class__.__name__
            if cached and cache_compatible and cached_age_seconds is not None and cached_age_seconds <= self.last_good_max_age_seconds:
                forecast = self._forecast_from_payload(cached, geo, from_cache=True)
                forecast.warnings.append(f"Open-Meteo request failed; last-good weather cache is used: {error_message}")
                return forecast

        return WeatherForecast(
            source_version="open_meteo_unavailable",
            weather_age_seconds=None,
            records=[],
            warnings=[f"Open-Meteo weather source is unavailable: {error_message}"],
            metadata={"geo": self._geo_metadata(geo)},
        )

    def _fetch_open_meteo_with_fallback(
        self,
        request: ForecastRequest,
        site_config: SiteConfig,
        geo: GeoResolution,
    ) -> dict[str, Any]:
        full_errors: list[str] = []
        try:
            return self._fetch_open_meteo(request, site_config, geo, degraded=False)
        except Exception as exc:
            full_errors.append(str(exc) or exc.__class__.__name__)

        try:
            payload = self._fetch_open_meteo(request, site_config, geo, degraded=True)
        except Exception as exc:
            full_errors.append(str(exc) or exc.__class__.__name__)
            raise RuntimeError("; ".join(full_errors)) from exc

        meta = payload.get("_agent_weather_meta") if isinstance(payload.get("_agent_weather_meta"), dict) else {}
        meta["degraded"] = True
        meta["fallback_reason"] = f"Full Open-Meteo request failed: {full_errors[0]}"
        payload["_agent_weather_meta"] = meta
        return payload

    def _fetch_open_meteo(
        self,
        request: ForecastRequest,
        site_config: SiteConfig,
        geo: GeoResolution,
        *,
        degraded: bool,
    ) -> dict[str, Any]:
        assert geo.latitude is not None
        assert geo.longitude is not None
        generated_at = request.normalized_generated_at(site_config.timezone)
        query = self._weather_query(request, site_config, geo, degraded=degraded)
        weather_model = str(query.get("models") or "lightweight")
        params: dict[str, Any] = {
            **query,
            "timeformat": "iso8601",
            "wind_speed_unit": "ms",
        }
        if self.api_key:
            params["apikey"] = self.api_key
        url = f"{self.customer_base_url if self.api_key else self.base_url}?{urlencode(params)}"
        errors: list[str] = []
        payload: dict[str, Any] | None = None
        for attempt in range(1, self.retry_attempts + 1):
            try:
                http_request = Request(url, headers={"User-Agent": "mpc-config-agent/1.0"})
                with urlopen(http_request, timeout=self.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except Exception as exc:
                errors.append(f"attempt {attempt}: {str(exc) or exc.__class__.__name__}")
        if payload is None:
            raise RuntimeError("; ".join(errors))

        if not isinstance(payload, dict) or "minutely_15" not in payload:
            raise ValueError("Open-Meteo response does not contain minutely_15 weather data.")
        payload["_agent_weather_meta"] = {
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "site_id": site_config.site_id,
            "generated_at": generated_at.isoformat(timespec="seconds"),
            "source_version": f"open_meteo_{weather_model}_minutely15_v1",
            "query": query,
            "geo": self._geo_metadata(geo),
            "degraded": degraded,
            "pv_defaults": {
                "pv_tilt_defaulted": site_config.pv_tilt_deg is None,
                "pv_azimuth_defaulted": site_config.pv_azimuth_deg is None,
            },
        }
        return payload

    def _forecast_from_payload(
        self,
        payload: dict[str, Any],
        geo: GeoResolution,
        *,
        from_cache: bool,
    ) -> WeatherForecast:
        meta = payload.get("_agent_weather_meta") if isinstance(payload.get("_agent_weather_meta"), dict) else {}
        minutely = payload.get("minutely_15")
        if not isinstance(minutely, dict):
            return WeatherForecast(
                source_version="open_meteo_payload_invalid",
                weather_age_seconds=None,
                records=[],
                warnings=["Open-Meteo cached payload is invalid; weather forecast is unavailable."],
                metadata={"geo": self._geo_metadata(geo)},
            )
        records = self._records_from_minutely(minutely)
        warnings = list(geo.warnings)
        pv_defaults = meta.get("pv_defaults") if isinstance(meta.get("pv_defaults"), dict) else {}
        if pv_defaults.get("pv_tilt_defaulted"):
            warnings.append("Site config has no pv_tilt_deg; PV physical forecast uses a latitude-based default tilt.")
        if pv_defaults.get("pv_azimuth_defaulted"):
            warnings.append("Site config has no pv_azimuth_deg; PV physical forecast assumes south-facing modules.")
        if from_cache:
            warnings.append("Weather forecast uses cached Open-Meteo data.")
        if meta.get("degraded"):
            warnings.append("Open-Meteo full weather request failed; lightweight weather fallback is used.")
        weather_age_seconds = self._payload_age_seconds(payload)
        source_version = str(meta.get("source_version") or "open_meteo_minutely15_v1")
        return WeatherForecast(
            source_version=source_version,
            weather_age_seconds=weather_age_seconds,
            records=records,
            warnings=list(dict.fromkeys(warnings)),
            metadata={
                "provider": "open_meteo",
                "cached": from_cache,
                "geo": meta.get("geo") if isinstance(meta.get("geo"), dict) else self._geo_metadata(geo),
                "query": meta.get("query") if isinstance(meta.get("query"), dict) else {},
                "records_count": len(records),
                "degraded": bool(meta.get("degraded")),
                "fallback_reason": meta.get("fallback_reason"),
            },
        )

    def _records_from_minutely(self, minutely: dict[str, Any]) -> list[dict[str, Any]]:
        times = minutely.get("time")
        if not isinstance(times, list):
            return []
        records: list[dict[str, Any]] = []
        for index, timestamp in enumerate(times):
            records.append(
                {
                    "time": timestamp,
                    "temp_air_c": self._series_value(minutely, "temperature_2m", index),
                    "humidity_pct": self._series_value(minutely, "relative_humidity_2m", index),
                    "precip_mm": self._series_value(minutely, "precipitation", index),
                    "cloud_cover_pct": self._series_value(minutely, "cloud_cover", index),
                    "wind_speed_m_s": self._series_value(minutely, "wind_speed_10m", index),
                    "ghi_w_m2": self._series_value(minutely, "shortwave_radiation", index),
                    "direct_radiation_w_m2": self._series_value(minutely, "direct_radiation", index),
                    "dni_w_m2": self._series_value(minutely, "direct_normal_irradiance", index),
                    "dhi_w_m2": self._series_value(minutely, "diffuse_radiation", index),
                    "poa_global_w_m2": self._series_value(minutely, "global_tilted_irradiance", index),
                    "is_day": self._series_value(minutely, "is_day", index),
                    "source": "open_meteo_minutely15",
                }
            )
        return records

    def _read_latest_cache(self, site_id: str) -> dict[str, Any] | None:
        path = self._site_cache_dir(site_id) / "open_meteo_latest.json"
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _write_cache(self, site_id: str, payload: dict[str, Any]) -> None:
        cache_dir = self._site_cache_dir(site_id)
        cache_dir.mkdir(parents=True, exist_ok=True)
        latest_path = cache_dir / "open_meteo_latest.json"
        latest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        (cache_dir / f"open_meteo_{timestamp}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _site_cache_dir(self, site_id: str) -> Path:
        safe_site_id = re.sub(r"[^A-Za-z0-9_-]+", "_", site_id).strip("_") or "site"
        return self.cache_root / safe_site_id

    def _payload_age_seconds(self, payload: dict[str, Any]) -> int | None:
        meta = payload.get("_agent_weather_meta") if isinstance(payload.get("_agent_weather_meta"), dict) else {}
        fetched_at = meta.get("fetched_at")
        if not fetched_at:
            return None
        try:
            timestamp = datetime.fromisoformat(str(fetched_at).replace("Z", "+00:00"))
        except ValueError:
            return None
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return max(0, int((datetime.now(timezone.utc) - timestamp.astimezone(timezone.utc)).total_seconds()))

    def _weather_query(
        self,
        request: ForecastRequest,
        site_config: SiteConfig,
        geo: GeoResolution,
        *,
        degraded: bool = False,
    ) -> dict[str, Any]:
        assert geo.latitude is not None
        assert geo.longitude is not None
        horizon_minutes = request.effective_horizon_minutes()
        forecast_steps = max(1, math.ceil(horizon_minutes * 60 / request.resolution_seconds) + 4)
        weather_model = site_config.weather_model or os.getenv("OPEN_METEO_MODEL") or "best_match"
        variables = self._lightweight_weather_variables() if degraded else self._weather_variables()
        query = {
            "latitude": round(geo.latitude, 6),
            "longitude": round(geo.longitude, 6),
            "timezone": site_config.timezone or geo.timezone or "auto",
            "forecast_minutely_15": forecast_steps,
            "minutely_15": ",".join(variables),
        }
        if not degraded:
            query.update(
                {
                    "models": weather_model,
                    "tilt": round(self._pv_tilt(site_config, geo), 2),
                    "azimuth": round(self._open_meteo_azimuth(site_config.pv_azimuth_deg), 2),
                }
            )
        return query

    def _cache_context(
        self,
        request: ForecastRequest,
        site_config: SiteConfig,
        geo: GeoResolution,
    ) -> dict[str, Any]:
        return {
            "query": self._weather_query(request, site_config, geo),
            "pv_defaults": {
                "pv_tilt_defaulted": site_config.pv_tilt_deg is None,
                "pv_azimuth_defaulted": site_config.pv_azimuth_deg is None,
            },
        }

    def _is_cache_compatible(self, payload: dict[str, Any] | None, context: dict[str, Any]) -> bool:
        if not isinstance(payload, dict):
            return False
        meta = payload.get("_agent_weather_meta") if isinstance(payload.get("_agent_weather_meta"), dict) else {}
        cached_query = meta.get("query") if isinstance(meta.get("query"), dict) else None
        cached_defaults = meta.get("pv_defaults") if isinstance(meta.get("pv_defaults"), dict) else None
        if cached_query is None or cached_defaults is None:
            return False

        cached_degraded = bool(meta.get("degraded"))
        required_keys = {"latitude", "longitude", "timezone", "forecast_minutely_15"}
        if cached_degraded:
            for key in required_keys:
                if cached_query.get(key) != context.get("query", {}).get(key):
                    return False
            cached_variables = set(str(cached_query.get("minutely_15") or "").split(","))
            required_variables = set(self._lightweight_weather_variables())
            return required_variables.issubset(cached_variables)

        for key, value in context.get("query", {}).items():
            if cached_query.get(key) != value:
                return False
        for key, value in context.get("pv_defaults", {}).items():
            if cached_defaults.get(key) != value:
                return False
        return True

    @staticmethod
    def _should_bypass_ttl_cache(request: ForecastRequest) -> bool:
        return bool(getattr(request, "force_refresh", False)) or str(request.usage_mode or "").lower() == "preview"

    @staticmethod
    def _weather_variables() -> list[str]:
        return [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "cloud_cover",
            "wind_speed_10m",
            "shortwave_radiation",
            "direct_radiation",
            "direct_normal_irradiance",
            "diffuse_radiation",
            "global_tilted_irradiance",
            "is_day",
        ]

    @staticmethod
    def _lightweight_weather_variables() -> list[str]:
        return [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "cloud_cover",
            "wind_speed_10m",
            "shortwave_radiation",
            "is_day",
        ]

    @staticmethod
    def _series_value(payload: dict[str, Any], key: str, index: int) -> float | None:
        series = payload.get(key)
        if not isinstance(series, list) or index >= len(series):
            return None
        value = series[index]
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _geo_metadata(geo: GeoResolution) -> dict[str, Any]:
        return {
            "latitude": geo.latitude,
            "longitude": geo.longitude,
            "elevation_m": geo.elevation_m,
            "timezone": geo.timezone,
            "country_code": geo.country_code,
            "source": geo.source,
            "query": geo.query,
            "confidence": geo.confidence,
            "metadata": geo.metadata,
        }

    @staticmethod
    def _pv_tilt(site_config: SiteConfig, geo: GeoResolution) -> float:
        if site_config.pv_tilt_deg is not None:
            return max(0.0, min(90.0, site_config.pv_tilt_deg))
        if geo.latitude is None:
            return 30.0
        return max(10.0, min(45.0, abs(float(geo.latitude)) * 0.76))

    @staticmethod
    def _open_meteo_azimuth(value: float | None) -> float:
        if value is None:
            return 0.0
        # Many PV configs use 180 as south. Open-Meteo uses 0 as south,
        # -90 east and 90 west. Keep already-normalized values unchanged.
        if -180.0 <= value <= 180.0:
            if abs(value) <= 90.0:
                return value
            return value - 180.0 if value > 0 else value + 180.0
        return 0.0

    @staticmethod
    def _apply_geo_to_site_config(site_config: SiteConfig, geo: GeoResolution) -> None:
        if geo.resolved:
            site_config.latitude = geo.latitude
            site_config.longitude = geo.longitude
            site_config.elevation_m = geo.elevation_m if geo.elevation_m is not None else site_config.elevation_m
            site_config.country_code = geo.country_code or site_config.country_code
            site_config.geo_confidence = geo.confidence
            site_config.geo_source = geo.source
            site_config.geo_query = geo.query
            if geo.timezone and not site_config.timezone:
                site_config.timezone = geo.timezone
