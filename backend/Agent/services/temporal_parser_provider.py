from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from Agent.forecast_service.models import ensure_datetime, isoformat_seconds


@dataclass
class ExternalTemporalCandidate:
    kind: str
    start_time: str | None = None
    end_time: str | None = None
    horizon_minutes: int | None = None
    relation: str | None = None
    source_span: str | None = None
    confidence: float = 0.0
    provider: str = "external"
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class ExternalTemporalParser(Protocol):
    provider_name: str

    def parse(self, text: str, now: datetime, timezone: str) -> ExternalTemporalCandidate | None:
        ...


class DucklingTemporalParser:
    provider_name = "duckling"

    def __init__(self, base_url: str, timeout_seconds: float = 1.5, locale: str = "zh_CN") -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.locale = locale

    def parse(self, text: str, now: datetime, timezone: str) -> ExternalTemporalCandidate | None:
        payload = {
            "text": text,
            "locale": self.locale,
            "tz": timezone,
            "dims": json.dumps(["time"]),
            "reftime": str(int(now.timestamp() * 1000)),
        }
        request = urllib.request.Request(
            f"{self.base_url}/parse",
            data=urllib.parse.urlencode(payload).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return ExternalTemporalCandidate(
                kind="default",
                provider=self.provider_name,
                warnings=[f"Duckling temporal parser unavailable: {exc}"],
            )

        try:
            records = json.loads(raw)
        except json.JSONDecodeError as exc:
            return ExternalTemporalCandidate(
                kind="default",
                provider=self.provider_name,
                warnings=[f"Duckling temporal parser returned invalid JSON: {exc}"],
            )

        if not isinstance(records, list):
            return None

        candidates = [self._candidate_from_record(record, now, timezone) for record in records if isinstance(record, dict)]
        candidates = [candidate for candidate in candidates if candidate is not None]
        if not candidates:
            return None
        candidates.sort(key=lambda item: item.confidence, reverse=True)
        return candidates[0]

    def _candidate_from_record(
        self,
        record: dict[str, Any],
        now: datetime,
        timezone: str,
    ) -> ExternalTemporalCandidate | None:
        value = record.get("value")
        if not isinstance(value, dict):
            return None
        record_type = str(value.get("type") or "")
        body = str(record.get("body") or "")
        grain = str(value.get("grain") or "")
        if record_type == "interval":
            start_value = _duckling_time_value(value.get("from"))
            end_value = _duckling_time_value(value.get("to"))
            if not end_value:
                return None
            end_time = ensure_datetime(end_value, timezone)
            start_time = ensure_datetime(start_value, timezone) if start_value else None
            return ExternalTemporalCandidate(
                kind="range" if start_time else "deadline",
                start_time=isoformat_seconds(start_time) if start_time else None,
                end_time=isoformat_seconds(end_time),
                horizon_minutes=_minutes_until(now, end_time),
                relation="between" if start_time else "before",
                source_span=body,
                confidence=0.92 if start_time else 0.88,
                provider=self.provider_name,
            )
        if record_type == "value":
            time_value = _duckling_time_value(value)
            if not time_value:
                return None
            end_time = ensure_datetime(time_value, timezone)
            return ExternalTemporalCandidate(
                kind="date_only" if grain in {"day", "week", "month", "year"} else "deadline",
                end_time=isoformat_seconds(end_time),
                horizon_minutes=_minutes_until(now, end_time),
                relation="at",
                source_span=body,
                confidence=0.82,
                provider=self.provider_name,
            )
        return None


def build_external_temporal_parser() -> ExternalTemporalParser | None:
    provider = os.getenv("AGENT_TEMPORAL_PARSER_PROVIDER", "local").strip().lower()
    if provider in {"", "local", "none", "disabled", "off"}:
        return None
    if provider == "duckling":
        base_url = os.getenv("AGENT_DUCKLING_URL", "http://127.0.0.1:8000").strip()
        timeout = _float_env("AGENT_DUCKLING_TIMEOUT_SECONDS", 1.5)
        locale = os.getenv("AGENT_DUCKLING_LOCALE", "zh_CN").strip() or "zh_CN"
        return DucklingTemporalParser(base_url=base_url, timeout_seconds=timeout, locale=locale)
    return None


def _duckling_time_value(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    raw = value.get("value")
    return str(raw) if raw else None


def _minutes_until(now: datetime, end_time: datetime) -> int:
    return int((end_time - now.astimezone(end_time.tzinfo)).total_seconds() // 60) + 1


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default
