from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
import xml.etree.ElementTree as ET

from ..models import ForecastRequest, SiteConfig, timezone_from_name
from .entsoe_price_client import EntsoePriceClient


@dataclass
class EntsoePricePoint:
    start: datetime
    end: datetime
    spot_price_per_kwh: float
    raw_price_per_mwh: float


@dataclass
class EntsoePriceFetchResult:
    points: list[EntsoePricePoint]
    source_version: str
    warnings: list[str]
    metadata: dict[str, Any]


class EntsoeDayAheadPriceAdapter:
    DOCUMENT_TYPE = "A44"

    def __init__(self, client: EntsoePriceClient | None = None) -> None:
        self.client = client or EntsoePriceClient()

    def fetch(
        self,
        request: ForecastRequest,
        site_config: SiteConfig,
        time_index: list[datetime],
    ) -> EntsoePriceFetchResult:
        if not time_index:
            return EntsoePriceFetchResult([], "entsoe_day_ahead_empty", ["No time index for ENTSO-E price query."], {})
        eic = (site_config.entsoe_bidding_zone_eic or "").strip()
        if not eic:
            raise ValueError("Site config is missing entsoe_bidding_zone_eic.")

        query_start = min(time_index)
        step = self._time_step(time_index)
        query_end = max(time_index) + step
        params = {
            "documentType": self.DOCUMENT_TYPE,
            "in_Domain": eic,
            "out_Domain": eic,
            "periodStart": self._format_entsoe_time(query_start),
            "periodEnd": self._format_entsoe_time(query_end),
        }
        response = self.client.fetch(params, bypass_cache=self._should_bypass_cache(request))
        points = self.parse_points(response.text, site_config.timezone)
        source_version = f"entsoe_day_ahead_A44_{eic}"
        warnings: list[str] = []
        if response.from_cache:
            if response.fallback_reason:
                warnings.append(
                    f"ENTSO-E live request failed; stale day-ahead price cache is used: {response.fallback_reason}"
                )
            else:
                warnings.append("ENTSO-E day-ahead price response is loaded from cache.")
        return EntsoePriceFetchResult(
            points=points,
            source_version=source_version,
            warnings=warnings,
            metadata={
                "provider": "entsoe",
                "document_type": self.DOCUMENT_TYPE,
                "bidding_zone_eic": eic,
                "currency": "EUR",
                "raw_unit": "EUR/MWh",
                "price_unit": "EUR/kWh",
                "url": response.url_without_token,
                "from_cache": response.from_cache,
                "points_count": len(points),
            },
        )

    @staticmethod
    def _should_bypass_cache(request: ForecastRequest) -> bool:
        return str(request.usage_mode or "").lower() == "preview"

    @classmethod
    def parse_points(cls, xml_text: str, timezone_name: str | None) -> list[EntsoePricePoint]:
        root = ET.fromstring(xml_text)
        points: list[EntsoePricePoint] = []
        for period in root.findall(".//{*}Period"):
            start_text = cls._node_text(period, ".//{*}timeInterval/{*}start")
            resolution_text = cls._node_text(period, "{*}resolution") or cls._node_text(period, ".//{*}resolution")
            if not start_text or not resolution_text:
                continue
            period_start = cls._parse_xml_time(start_text, timezone_name)
            step = cls._parse_duration(resolution_text)
            for point in period.findall("{*}Point"):
                position_text = cls._node_text(point, "{*}position")
                price_text = cls._node_text(point, "{*}price.amount")
                if not position_text or price_text is None:
                    continue
                try:
                    position = int(position_text)
                    raw_price = float(price_text)
                except ValueError:
                    continue
                start = period_start + step * max(0, position - 1)
                end = start + step
                points.append(
                    EntsoePricePoint(
                        start=start,
                        end=end,
                        spot_price_per_kwh=raw_price / 1000.0,
                        raw_price_per_mwh=raw_price,
                    )
                )
        return sorted(points, key=lambda item: item.start)

    @staticmethod
    def _node_text(element: ET.Element, path: str) -> str | None:
        node = element.find(path)
        return node.text.strip() if node is not None and node.text is not None else None

    @staticmethod
    def _parse_xml_time(value: str, timezone_name: str | None) -> datetime:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone_from_name(timezone_name))

    @staticmethod
    def _parse_duration(value: str) -> timedelta:
        normalized = value.strip().upper()
        if not normalized.startswith("PT") or not normalized.endswith("M"):
            if normalized == "PT1H":
                return timedelta(hours=1)
            raise ValueError(f"Unsupported ENTSO-E resolution: {value}")
        minutes = int(normalized[2:-1])
        return timedelta(minutes=minutes)

    @staticmethod
    def _format_entsoe_time(value: datetime) -> str:
        utc_value = value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return utc_value.strftime("%Y%m%d%H%M")

    @staticmethod
    def _time_step(time_index: list[datetime]) -> timedelta:
        if len(time_index) >= 2:
            delta = time_index[1] - time_index[0]
            if delta.total_seconds() > 0:
                return delta
        return timedelta(minutes=15)
