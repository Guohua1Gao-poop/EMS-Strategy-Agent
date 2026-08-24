from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from ..models import ForecastRequest, SiteConfig
from .cloud_toolkit_client import CloudDataToolkitClient


class SiteConfigAdapter:
    _LOCAL_MISSING_GEO_WARNING = (
        "Local site config has no plant-level latitude/longitude; weather adapter will try automatic geocoding."
    )
    _CLOUD_MISSING_GEO_WARNING = (
        "Cloud station_info has no latitude/longitude; weather adapter will try automatic geocoding."
    )
    _CLOUD_STATION_INFO_FIELDS = [
        "station_id",
        "station_name",
        "timezone",
        "owner",
        "site_alias",
        "station_location",
        "station_longitude_latitude",
        "online_status",
        "organization_name",
        "primary_region",
        "labels",
        "tags",
    ]

    def __init__(
        self,
        cloud_client: CloudDataToolkitClient | None = None,
        config_root: str | Path | None = None,
    ) -> None:
        self.cloud_client = cloud_client or CloudDataToolkitClient()
        agent_root = Path(__file__).resolve().parents[2]
        configured_root = config_root or os.getenv("AGENT_SITE_CONFIG_DIR")
        self.config_root = Path(configured_root) if configured_root else agent_root / "config" / "site_configs"

    def fetch(self, request: ForecastRequest) -> SiteConfig:
        local_config = self._fetch_local_config(request)
        if local_config is not None:
            self._enrich_missing_geo_from_cloud(local_config, request)
            return local_config
        if self.cloud_client.available:
            cloud_config = self._fetch_cloud_config(request)
            if cloud_config is not None:
                return cloud_config
        return self._demo_config(request)

    def _fetch_local_config(self, request: ForecastRequest) -> SiteConfig | None:
        payload, error, path = self._load_local_config(request.site_id)
        if payload is None:
            if error:
                return SiteConfig(
                    site_id=request.site_id,
                    timezone=request.timezone or "Asia/Shanghai",
                    source_version="site_config_file_invalid",
                    source_type="local_file_invalid",
                    is_professional_config=False,
                    warnings=[error],
                )
            return None

        warnings: list[str] = []
        source_version = str(payload.get("source_version") or f"site_config_file:{path.name if path else request.site_id}")
        timezone_name = str(payload.get("timezone") or request.timezone or "Asia/Shanghai")
        professional = bool(payload.get("is_professional_config", True))
        if not professional:
            warnings.append(f"Local site config {path.name if path else request.site_id} is not marked professional.")

        pv_capacity_kw = (
            self._positive_value(payload.get("pv_capacity_kw"))
            or self._positive_value(payload.get("dcdc_power_limit"))
        )
        inverter_limit_kw = (
            self._positive_value(payload.get("inverter_limit_kw"))
            or self._positive_value(payload.get("pcs_power_limit"))
            or self._positive_value(payload.get("p_dis_max_kw"))
            or self._positive_value(payload.get("p_ch_max_kw"))
        )
        grid_import_limit_kw = self._positive_value(payload.get("grid_import_limit_kw"))
        grid_export_limit_kw = self._positive_value(payload.get("grid_export_limit_kw"))
        default_load_kw = self._positive_value(payload.get("default_load_kw"))
        latitude = self._bounded_value(payload.get("latitude"), -90.0, 90.0)
        longitude = self._bounded_value(
            payload.get("longitude", payload.get("lon", payload.get("lng"))),
            -180.0,
            180.0,
        )
        elevation_m = self._numeric_value(payload.get("elevation_m", payload.get("elevation")))
        pv_tilt_deg = self._bounded_value(payload.get("pv_tilt_deg"), 0.0, 90.0)
        pv_azimuth_deg = self._numeric_value(payload.get("pv_azimuth_deg"))
        pv_derate_factor = self._bounded_value(payload.get("pv_derate_factor"), 0.1, 1.2)
        pv_temperature_coefficient = self._numeric_value(payload.get("pv_temperature_coefficient_per_c"))
        geo_confidence = self._bounded_value(payload.get("geo_confidence"), 0.0, 1.0)

        if pv_capacity_kw is None:
            pv_capacity_kw = SiteConfig.pv_capacity_kw
            warnings.append("Local site config has no pv_capacity_kw; ForecastService uses model default PV capacity.")
        if inverter_limit_kw is None:
            inverter_limit_kw = SiteConfig.inverter_limit_kw
            warnings.append("Local site config has no inverter_limit_kw/pcs_power_limit; ForecastService uses model default inverter limit.")
        if grid_import_limit_kw is None:
            grid_import_limit_kw = SiteConfig.grid_import_limit_kw
            warnings.append("Local site config has no grid_import_limit_kw; ForecastService uses model default import limit.")
        if grid_export_limit_kw is None:
            grid_export_limit_kw = SiteConfig.grid_export_limit_kw
            warnings.append("Local site config has no grid_export_limit_kw; ForecastService uses model default export limit.")
        if default_load_kw is None:
            default_load_kw = SiteConfig.default_load_kw
            warnings.append("Local site config has no default_load_kw; ForecastService uses model default load.")
        if latitude is None or longitude is None:
            warnings.append(self._LOCAL_MISSING_GEO_WARNING)
        if pv_tilt_deg is None:
            warnings.append("Local site config has no pv_tilt_deg; PV physical forecast will use a latitude-based default tilt.")
        if pv_azimuth_deg is None:
            warnings.append("Local site config has no pv_azimuth_deg; PV physical forecast will assume south-facing modules.")

        return SiteConfig(
            site_id=request.site_id,
            timezone=timezone_name,
            display_name=self._payload_text(payload, "display_name"),
            station_name=self._payload_text(payload, "station_name"),
            site_alias=self._payload_text(payload, "site_alias"),
            station_location=self._payload_text(payload, "station_location"),
            latitude=latitude,
            longitude=longitude,
            elevation_m=elevation_m,
            country_code=self._payload_text(payload, "country_code"),
            region=self._payload_text(payload, "region") or self._payload_text(payload, "primary_region"),
            telemetry_entity_id=self._payload_text(payload, "telemetry_entity_id"),
            telemetry_tables=self._payload_object(payload, "telemetry_tables"),
            load_power_policy=self._payload_object(payload, "load_power_policy"),
            pv_enabled=bool(payload.get("pv_enabled", True)),
            pv_capacity_kw=pv_capacity_kw,
            inverter_limit_kw=inverter_limit_kw,
            pv_tilt_deg=pv_tilt_deg,
            pv_azimuth_deg=pv_azimuth_deg,
            pv_derate_factor=pv_derate_factor if pv_derate_factor is not None else SiteConfig.pv_derate_factor,
            pv_temperature_coefficient_per_c=(
                pv_temperature_coefficient
                if pv_temperature_coefficient is not None
                else SiteConfig.pv_temperature_coefficient_per_c
            ),
            grid_import_limit_kw=grid_import_limit_kw,
            grid_export_limit_kw=grid_export_limit_kw,
            default_load_kw=default_load_kw,
            default_price_buy=float(payload.get("default_price_buy", SiteConfig.default_price_buy)),
            default_price_sell=float(payload.get("default_price_sell", SiteConfig.default_price_sell)),
            currency=str(payload.get("currency") or SiteConfig.currency),
            tariff_provider=str(payload.get("tariff_provider") or SiteConfig.tariff_provider),
            entsoe_bidding_zone_eic=self._payload_text(payload, "entsoe_bidding_zone_eic"),
            retail_markup_per_kwh=float(payload.get("retail_markup_per_kwh", SiteConfig.retail_markup_per_kwh)),
            grid_fee_per_kwh=float(payload.get("grid_fee_per_kwh", SiteConfig.grid_fee_per_kwh)),
            sell_discount_ratio=float(payload.get("sell_discount_ratio", SiteConfig.sell_discount_ratio)),
            allow_negative_price=bool(payload.get("allow_negative_price", SiteConfig.allow_negative_price)),
            negative_price_policy=self._payload_object(payload, "negative_price_policy"),
            weather_provider=str(payload.get("weather_provider") or SiteConfig.weather_provider),
            weather_model=str(payload.get("weather_model") or SiteConfig.weather_model),
            geo_confidence=geo_confidence,
            geo_source=self._payload_text(payload, "geo_source"),
            geo_query=self._payload_text(payload, "geo_query"),
            source_version=source_version,
            source_type=str(payload.get("source_type") or "local_site_config"),
            is_professional_config=professional,
            warnings=warnings,
        )

    def _fetch_cloud_config(self, request: ForecastRequest) -> SiteConfig | None:
        site_code = request.site_id.lower()
        config_response = self.cloud_client.get_data(
            "site_configuration",
            query_mode="snapshot",
            entity_id=site_code,
            limit=1,
        )
        station_response = self._fetch_cloud_station_info(request.site_id)

        warnings: list[str] = []
        config_data = config_response.get("data") if config_response.get("ok") else None
        station_data = station_response.get("data") if station_response.get("ok") else None
        config_row = self.cloud_client.first_row(config_data)
        station_row = self.cloud_client.first_row(station_data)

        if not config_row and not station_row:
            warnings.extend(self._response_warning("site_configuration", config_response))
            warnings.extend(self._response_warning("station_info", station_response))
            return None

        if not config_row:
            warnings.extend(self._response_warning("site_configuration", config_response))
        if not station_row:
            warnings.extend(self._response_warning("station_info", station_response))

        timezone_name = (
            self._text(station_row, "timezone")
            or request.timezone
            or "Asia/Shanghai"
        )
        pcs_power_limit = self._positive_number(config_row, "pcs_power_limit")
        dcdc_power_limit = self._positive_number(config_row, "dcdc_power_limit")
        transformer_capacity = self._positive_number(config_row, "transformer_available_capacity")
        phase_total = sum(
            value
            for value in (
                self._positive_number(config_row, "phase_a_power"),
                self._positive_number(config_row, "phase_b_power"),
                self._positive_number(config_row, "phase_c_power"),
            )
            if value is not None
        )

        demo = self._demo_config(request)
        inverter_limit_kw = pcs_power_limit or dcdc_power_limit or demo.inverter_limit_kw
        pv_capacity_kw = dcdc_power_limit or demo.pv_capacity_kw
        grid_import_limit_kw = transformer_capacity or demo.grid_import_limit_kw
        grid_export_limit_kw = min(
            value for value in (transformer_capacity, pcs_power_limit, demo.grid_export_limit_kw) if value is not None
        )
        default_load_kw = phase_total if phase_total > 0 else demo.default_load_kw

        warnings.append(
            "Site config is loaded from cloud site_configuration/station_info, but asset capacity is only partially mapped."
        )
        if pcs_power_limit is None:
            warnings.append("Cloud site_configuration has no valid pcs_power_limit; demo PCS limit remains in use.")
        if transformer_capacity is None:
            warnings.append("Cloud site_configuration has no valid transformer_available_capacity; demo grid limit remains in use.")
        if dcdc_power_limit is None:
            warnings.append("Cloud site_configuration has no PV capacity field; demo PV clipping capacity remains in use.")
        else:
            warnings.append("PV capacity is approximated from dcdc_power_limit until professional PV asset capacity is configured.")
        warnings.append(
            "Battery capacity is not provided by ForecastService cloud config mapping; MpcInputBuilder must obtain it from professional configuration."
        )
        if request.usage_mode == "proposal" and not request.allow_demo_site_config:
            warnings.append(
                "Proposal mode uses partial cloud site config; MpcInputBuilder must verify professional equipment constraints before MPC."
            )

        source_parts = [
            "site_config_cloud_partial_v1",
            self.cloud_client.source_version(config_data, "site_configuration_unavailable"),
            self.cloud_client.source_version(station_data, "station_info_unavailable"),
        ]
        station_name = (
            self._text(station_row, "station_name")
            or self._text(station_row, "name")
            or self._text(station_row, "site_name")
        )
        site_alias = self._text(station_row, "site_alias") or self._text(station_row, "alias")
        station_location = (
            self._text(station_row, "station_location")
            or self._text(station_row, "location")
            or self._text(station_row, "address")
        )
        latitude, longitude, geo_source, geo_query = self._extract_cloud_station_geo(station_row)
        elevation_m = self._numeric_value(self._first_present(station_row, "elevation_m", "elevation"))
        if latitude is None or longitude is None:
            warnings.append(self._CLOUD_MISSING_GEO_WARNING)
        return SiteConfig(
            site_id=request.site_id,
            timezone=timezone_name,
            display_name=station_name or site_alias,
            station_name=station_name,
            site_alias=site_alias,
            station_location=station_location,
            latitude=latitude,
            longitude=longitude,
            elevation_m=elevation_m,
            country_code=self._text(station_row, "country_code"),
            region=self._text(station_row, "region") or self._text(station_row, "primary_region"),
            telemetry_entity_id=request.site_id.lower(),
            load_power_policy=demo.load_power_policy,
            pv_enabled=True,
            pv_capacity_kw=pv_capacity_kw,
            inverter_limit_kw=inverter_limit_kw,
            grid_import_limit_kw=grid_import_limit_kw,
            grid_export_limit_kw=grid_export_limit_kw,
            default_load_kw=default_load_kw,
            default_price_buy=demo.default_price_buy,
            default_price_sell=demo.default_price_sell,
            geo_confidence=1.0 if latitude is not None and longitude is not None else None,
            geo_source=geo_source if latitude is not None and longitude is not None else None,
            geo_query=geo_query,
            source_version="|".join(source_parts),
            source_type="cloud_config_partial",
            is_professional_config=False,
            warnings=warnings,
        )

    def _enrich_missing_geo_from_cloud(self, site_config: SiteConfig, request: ForecastRequest) -> None:
        if site_config.latitude is not None and site_config.longitude is not None:
            return
        if not self.cloud_client.available:
            return

        station_response = self._fetch_cloud_station_info(request.site_id)
        station_data = station_response.get("data") if station_response.get("ok") else None
        station_row = self.cloud_client.first_row(station_data)
        latitude, longitude, geo_source, geo_query = self._extract_cloud_station_geo(station_row)
        if latitude is None or longitude is None:
            return

        site_config.latitude = latitude
        site_config.longitude = longitude
        site_config.geo_confidence = site_config.geo_confidence if site_config.geo_confidence is not None else 1.0
        site_config.geo_source = site_config.geo_source or geo_source
        site_config.geo_query = site_config.geo_query or geo_query
        if not site_config.station_location:
            site_config.station_location = self._text(station_row, "station_location")
        if not site_config.region:
            site_config.region = self._text(station_row, "region") or self._text(station_row, "primary_region")
        site_config.warnings = [
            warning for warning in site_config.warnings if warning != self._LOCAL_MISSING_GEO_WARNING
        ]

        source_version = self.cloud_client.source_version(station_data, "station_info_unavailable")
        marker = f"cloud_geo:{source_version}"
        if marker not in site_config.source_version:
            site_config.source_version = f"{site_config.source_version}|{marker}"

    def _fetch_cloud_station_info(self, site_id: str) -> dict[str, Any]:
        response = self.cloud_client.get_data(
            "station_info",
            query_mode="snapshot",
            entity_id=site_id,
            fields=self._CLOUD_STATION_INFO_FIELDS,
            limit=1,
        )
        if response.get("ok"):
            return response
        return self.cloud_client.get_data(
            "station_info",
            query_mode="snapshot",
            entity_id=site_id,
            limit=1,
        )

    def _demo_config(self, request: ForecastRequest) -> SiteConfig:
        timezone_name = request.timezone or "Asia/Shanghai"
        warnings = [
            "Site config uses explicit demo defaults; cloud/professional SiteConfigAdapter is not connected."
        ]
        if self.cloud_client.last_error:
            warnings.append(f"Cloud SiteConfigAdapter is unavailable: {self.cloud_client.last_error}")
        if request.usage_mode == "proposal" and not request.allow_demo_site_config:
            warnings.append(
                "Professional site config is missing for proposal mode; downstream Builder should fail or request commissioning data."
            )
        return SiteConfig(
            site_id=request.site_id,
            timezone=timezone_name,
            telemetry_entity_id=request.site_id.lower(),
            source_version="site_config_demo_default_v1",
            source_type="demo_default",
            is_professional_config=False,
            warnings=warnings,
        )

    def _response_warning(self, metric: str, response: dict[str, Any]) -> list[str]:
        if response.get("ok"):
            return [f"Cloud {metric} query returned no rows."]
        error = response.get("error") or {}
        message = error.get("message") or "unknown error"
        return [f"Cloud {metric} query failed: {message}"]

    def _extract_cloud_station_geo(
        self,
        station_row: dict[str, Any] | None,
    ) -> tuple[float | None, float | None, str | None, str | None]:
        latitude = self._bounded_value(
            self._first_present(station_row, "latitude", "lat", "station_latitude"),
            -90.0,
            90.0,
        )
        longitude = self._bounded_value(
            self._first_present(station_row, "longitude", "lon", "lng", "station_longitude"),
            -180.0,
            180.0,
        )
        if latitude is not None and longitude is not None:
            return latitude, longitude, "cloud_station_info_coordinates", None

        for field in (
            "station_longitude_latitude",
            "longitude_latitude",
            "lon_lat",
            "lng_lat",
            "coordinates",
            "coordinate",
            "geo",
        ):
            value = self._first_present(station_row, field)
            parsed = self._parse_coordinate_pair(value)
            if parsed is not None:
                parsed_longitude, parsed_latitude = parsed
                return (
                    parsed_latitude,
                    parsed_longitude,
                    f"cloud_station_info.{field}",
                    str(value).strip() if value is not None else None,
                )
        return None, None, None, None

    def _parse_coordinate_pair(self, value: Any) -> tuple[float, float] | None:
        if value is None or value == "":
            return None

        if isinstance(value, dict):
            latitude = self._bounded_value(
                self._first_present(value, "latitude", "lat", "station_latitude"),
                -90.0,
                90.0,
            )
            longitude = self._bounded_value(
                self._first_present(value, "longitude", "lon", "lng", "station_longitude"),
                -180.0,
                180.0,
            )
            if latitude is not None and longitude is not None:
                return longitude, latitude
            return self._parse_coordinate_pair(
                self._first_present(value, "station_longitude_latitude", "longitude_latitude", "coordinates")
            )

        if isinstance(value, (list, tuple)) and len(value) >= 2:
            return self._coordinate_pair_from_numbers(value[0], value[1], default_order="lon_lat")

        text = str(value).strip()
        if not text:
            return None

        if text[:1] in {"[", "{"}:
            try:
                return self._parse_coordinate_pair(json.loads(text))
            except json.JSONDecodeError:
                pass

        labeled = self._coordinate_pair_from_labeled_text(text)
        if labeled is not None:
            return labeled

        numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", text)
        if len(numbers) < 2:
            return None
        return self._coordinate_pair_from_numbers(numbers[0], numbers[1], default_order="lon_lat")

    def _coordinate_pair_from_labeled_text(self, text: str) -> tuple[float, float] | None:
        latitude_match = re.search(
            r"(?:latitude|lat)\s*[:=]\s*([-+]?\d+(?:\.\d+)?)",
            text,
            flags=re.IGNORECASE,
        )
        longitude_match = re.search(
            r"(?:longitude|lng|lon)\s*[:=]\s*([-+]?\d+(?:\.\d+)?)",
            text,
            flags=re.IGNORECASE,
        )
        if not latitude_match or not longitude_match:
            return None
        latitude = self._bounded_value(latitude_match.group(1), -90.0, 90.0)
        longitude = self._bounded_value(longitude_match.group(1), -180.0, 180.0)
        if latitude is None or longitude is None:
            return None
        return longitude, latitude

    def _coordinate_pair_from_numbers(
        self,
        first: Any,
        second: Any,
        *,
        default_order: str,
    ) -> tuple[float, float] | None:
        first_number = self._numeric_value(first)
        second_number = self._numeric_value(second)
        if first_number is None or second_number is None:
            return None

        first_can_be_latitude = -90.0 <= first_number <= 90.0
        second_can_be_latitude = -90.0 <= second_number <= 90.0
        first_can_be_longitude = -180.0 <= first_number <= 180.0
        second_can_be_longitude = -180.0 <= second_number <= 180.0

        if first_can_be_longitude and second_can_be_latitude and not second_can_be_longitude:
            return first_number, second_number
        if first_can_be_longitude and second_can_be_latitude and default_order == "lon_lat":
            return first_number, second_number
        if first_can_be_latitude and second_can_be_longitude:
            return second_number, first_number
        return None

    def _load_local_config(self, site_id: str) -> tuple[dict[str, Any] | None, str | None, Path | None]:
        for path in self._config_path_candidates(site_id):
            if not path.exists():
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                return None, f"Local site config {path} is invalid JSON: {exc}", path
            if not isinstance(payload, dict):
                return None, f"Local site config {path} must be a JSON object.", path
            return payload, None, path
        return None, None, None

    def _config_path_candidates(self, site_id: str) -> list[Path]:
        safe_site_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(site_id)).strip("_")
        names = [safe_site_id, safe_site_id.lower(), safe_site_id.upper()]
        candidates: list[Path] = []
        for name in names:
            if not name:
                continue
            path = self.config_root / f"{name}.json"
            if path not in candidates:
                candidates.append(path)
        return candidates

    @staticmethod
    def _text(row: dict[str, Any] | None, field: str) -> str | None:
        if not row:
            return None
        value = row.get(field)
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _payload_text(payload: dict[str, Any], field: str) -> str | None:
        value = payload.get(field)
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _payload_object(payload: dict[str, Any], field: str) -> dict[str, Any]:
        value = payload.get(field)
        return dict(value) if isinstance(value, dict) else {}

    @staticmethod
    def _positive_number(row: dict[str, Any] | None, field: str) -> float | None:
        if not row:
            return None
        value = row.get(field)
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if number > 0 else None

    @staticmethod
    def _positive_value(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if number > 0 else None

    @staticmethod
    def _numeric_value(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @classmethod
    def _bounded_value(cls, value: Any, minimum: float, maximum: float) -> float | None:
        number = cls._numeric_value(value)
        if number is None:
            return None
        return number if minimum <= number <= maximum else None

    @staticmethod
    def _first_present(row: dict[str, Any] | None, *fields: str) -> Any:
        if not row:
            return None
        for field in fields:
            value = row.get(field)
            if value is not None and value != "":
                return value
        return None
