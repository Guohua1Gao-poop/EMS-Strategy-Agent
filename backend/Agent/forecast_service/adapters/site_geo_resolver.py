from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..models import SiteConfig
from .geocoding import OpenMeteoGeocoder


@dataclass
class GeoResolution:
    latitude: float | None
    longitude: float | None
    elevation_m: float | None = None
    timezone: str | None = None
    country_code: str | None = None
    source: str = "geo_unresolved"
    query: str | None = None
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def resolved(self) -> bool:
        return self.latitude is not None and self.longitude is not None


class SiteGeoResolver:
    def __init__(
        self,
        geocoder: OpenMeteoGeocoder | None = None,
        cache_root: str | Path | None = None,
    ) -> None:
        agent_root = Path(__file__).resolve().parents[2]
        self.cache_root = Path(cache_root) if cache_root else agent_root / "var" / "geocoding"
        self.geocoder = geocoder or OpenMeteoGeocoder()

    def resolve(self, site_config: SiteConfig) -> GeoResolution:
        if site_config.latitude is not None and site_config.longitude is not None:
            return GeoResolution(
                latitude=site_config.latitude,
                longitude=site_config.longitude,
                elevation_m=site_config.elevation_m,
                timezone=site_config.timezone,
                country_code=site_config.country_code,
                source=site_config.geo_source or "site_config_coordinates",
                query=site_config.geo_query,
                confidence=site_config.geo_confidence if site_config.geo_confidence is not None else 1.0,
            )

        cached = self._read_cache(site_config.site_id)
        if cached is not None and cached.confidence >= 0.7:
            return cached

        warnings: list[str] = []
        for query in self._query_candidates(site_config):
            resolved = self._resolve_query(site_config, query)
            if resolved and resolved.resolved:
                self._write_cache(site_config.site_id, resolved)
                return resolved
            warnings.append(f"Geocoding query did not resolve: {query}")

        if cached is not None:
            cached.warnings.extend(warnings)
            cached.warnings.append("Cached geocoding result is below production confidence threshold.")
            return cached

        return GeoResolution(
            latitude=None,
            longitude=None,
            timezone=site_config.timezone,
            country_code=site_config.country_code,
            source="geo_unresolved",
            confidence=0.0,
            warnings=warnings or ["Site location is unavailable; Open-Meteo weather forecast cannot be requested."],
        )

    def _resolve_query(self, site_config: SiteConfig, query: str) -> GeoResolution | None:
        candidate = self.geocoder.search(
            query,
            timezone_hint=site_config.timezone,
            country_code_hint=self._country_code_hint(site_config),
        )
        if candidate is None:
            return None

        confidence = float(candidate.get("score", 0.0))
        warnings: list[str] = []
        if confidence < 0.7:
            warnings.append(
                f"Geocoding confidence is {confidence:.2f}; weather/PV forecast should be treated as preview-quality."
            )
        elif not self._looks_like_plant_level(site_config):
            warnings.append(
                "Geo location resolved from city-level site metadata; plant-level PV accuracy may be lower."
            )

        return GeoResolution(
            latitude=float(candidate["latitude"]),
            longitude=float(candidate["longitude"]),
            elevation_m=self._float(candidate.get("elevation_m")),
            timezone=str(candidate.get("timezone") or site_config.timezone),
            country_code=self._text(candidate.get("country_code")) or self._country_code_hint(site_config),
            source="open_meteo_geocoding",
            query=query,
            confidence=confidence,
            warnings=warnings,
            metadata={
                "name": candidate.get("name"),
                "country": candidate.get("country"),
                "admin1": candidate.get("admin1"),
                "admin2": candidate.get("admin2"),
            },
        )

    def _query_candidates(self, site_config: SiteConfig) -> list[str]:
        values: list[str] = []
        country_code = self._country_code_hint(site_config)
        for value in (
            site_config.station_location,
            site_config.station_name,
            site_config.site_alias,
            site_config.display_name,
        ):
            text = self._text(value)
            if not text:
                continue
            for candidate in self._split_query_candidates(text, country_code):
                if candidate not in values:
                    values.append(candidate)
        return values

    def _split_query_candidates(self, text: str, country_code: str | None) -> list[str]:
        values = [text]
        parts = [part.strip() for part in text.split(",") if part.strip()]
        if parts:
            values.append(parts[0])
            if len(parts) > 1:
                values.append(f"{parts[0]}, {parts[1]}")
            if country_code:
                values.append(f"{parts[0]}, {country_code}")
        elif country_code:
            values.append(f"{text}, {country_code}")
        return list(dict.fromkeys(values))

    def _country_code_hint(self, site_config: SiteConfig) -> str | None:
        if site_config.country_code:
            return site_config.country_code.upper()
        text = " ".join(
            str(item)
            for item in (
                site_config.station_location,
                site_config.station_name,
                site_config.site_alias,
                site_config.display_name,
            )
            if item
        ).lower()
        if any(token in text for token in ("china", "xinjiang", "anhui", "hefei", "wulumuqi", "urumqi")):
            return "CN"
        if site_config.timezone == "Asia/Shanghai":
            return "CN"
        return None

    def _read_cache(self, site_id: str) -> GeoResolution | None:
        path = self._cache_path(site_id)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        latitude = self._float(payload.get("latitude"))
        longitude = self._float(payload.get("longitude"))
        if latitude is None or longitude is None:
            return None
        return GeoResolution(
            latitude=latitude,
            longitude=longitude,
            elevation_m=self._float(payload.get("elevation_m")),
            timezone=self._text(payload.get("timezone")),
            country_code=self._text(payload.get("country_code")),
            source=self._text(payload.get("source")) or "geocoding_cache",
            query=self._text(payload.get("query")),
            confidence=self._float(payload.get("confidence")) or 0.0,
            warnings=[str(item) for item in payload.get("warnings", []) if isinstance(item, str)],
            metadata=payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        )

    def _write_cache(self, site_id: str, resolved: GeoResolution) -> None:
        self.cache_root.mkdir(parents=True, exist_ok=True)
        payload = {
            "site_id": site_id,
            "latitude": resolved.latitude,
            "longitude": resolved.longitude,
            "elevation_m": resolved.elevation_m,
            "timezone": resolved.timezone,
            "country_code": resolved.country_code,
            "source": resolved.source,
            "query": resolved.query,
            "confidence": resolved.confidence,
            "warnings": resolved.warnings,
            "metadata": resolved.metadata,
            "resolved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        self._cache_path(site_id).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _cache_path(self, site_id: str) -> Path:
        safe_site_id = re.sub(r"[^A-Za-z0-9_-]+", "_", site_id).strip("_") or "site"
        return self.cache_root / f"{safe_site_id}.json"

    @staticmethod
    def _looks_like_plant_level(site_config: SiteConfig) -> bool:
        location = " ".join(
            item
            for item in (site_config.station_location, site_config.station_name, site_config.display_name)
            if item
        ).lower()
        return any(keyword in location for keyword in ("address", "road", "street", "park", "plant", "station"))

    @staticmethod
    def _float(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _text(value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None
