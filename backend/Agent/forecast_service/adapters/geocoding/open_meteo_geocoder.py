from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class OpenMeteoGeocoder:
    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.base_url = (
            base_url
            or os.getenv("OPEN_METEO_GEOCODING_URL")
            or "https://geocoding-api.open-meteo.com/v1/search"
        )
        self.timeout_seconds = float(os.getenv("OPEN_METEO_TIMEOUT_SECONDS", timeout_seconds or 8))

    def search(
        self,
        query: str,
        *,
        timezone_hint: str | None = None,
        country_code_hint: str | None = None,
        language: str = "en",
        count: int = 5,
    ) -> dict[str, Any] | None:
        normalized_query = " ".join(str(query).strip().split())
        if not normalized_query:
            return None

        params = {
            "name": normalized_query,
            "count": max(1, min(int(count), 10)),
            "language": language,
            "format": "json",
        }
        url = f"{self.base_url}?{urlencode(params)}"
        request = Request(url, headers={"User-Agent": "mpc-config-agent/1.0"})
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
            return None

        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            return None

        candidates = [item for item in results if isinstance(item, dict)]
        if not candidates:
            return None
        return self._best_candidate(
            candidates,
            query=normalized_query,
            timezone_hint=timezone_hint,
            country_code_hint=country_code_hint,
        )

    def _best_candidate(
        self,
        candidates: list[dict[str, Any]],
        *,
        query: str,
        timezone_hint: str | None,
        country_code_hint: str | None,
    ) -> dict[str, Any] | None:
        scored = [
            (
                self._score_candidate(
                    candidate,
                    query=query,
                    timezone_hint=timezone_hint,
                    country_code_hint=country_code_hint,
                    candidate_count=len(candidates),
                ),
                candidate,
            )
            for candidate in candidates
        ]
        scored.sort(key=lambda item: item[0], reverse=True)
        score, candidate = scored[0]
        latitude = self._float(candidate.get("latitude"))
        longitude = self._float(candidate.get("longitude"))
        if latitude is None or longitude is None:
            return None

        return {
            "latitude": latitude,
            "longitude": longitude,
            "elevation_m": self._float(candidate.get("elevation")),
            "timezone": self._text(candidate.get("timezone")),
            "country_code": self._text(candidate.get("country_code")),
            "country": self._text(candidate.get("country")),
            "name": self._text(candidate.get("name")),
            "admin1": self._text(candidate.get("admin1")),
            "admin2": self._text(candidate.get("admin2")),
            "score": round(max(0.0, min(1.0, score)), 4),
            "raw": candidate,
        }

    def _score_candidate(
        self,
        candidate: dict[str, Any],
        *,
        query: str,
        timezone_hint: str | None,
        country_code_hint: str | None,
        candidate_count: int,
    ) -> float:
        score = 0.62
        candidate_country = self._text(candidate.get("country_code"))
        candidate_timezone = self._text(candidate.get("timezone"))
        candidate_name = (self._text(candidate.get("name")) or "").lower()
        normalized_query = query.lower()

        if candidate_name and candidate_name in normalized_query:
            score += 0.08
        if country_code_hint and candidate_country and candidate_country.upper() == country_code_hint.upper():
            score += 0.14
        elif country_code_hint and not candidate_country:
            score -= 0.05
        if timezone_hint and candidate_timezone == timezone_hint:
            score += 0.12
        elif timezone_hint and candidate_timezone:
            hint_region = timezone_hint.split("/", 1)[0]
            candidate_region = candidate_timezone.split("/", 1)[0]
            if hint_region == candidate_region:
                score += 0.04
        if candidate.get("admin1"):
            score += 0.03
        if candidate_count == 1:
            score += 0.08
        elif candidate_count > 3:
            score -= 0.05
        return score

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
