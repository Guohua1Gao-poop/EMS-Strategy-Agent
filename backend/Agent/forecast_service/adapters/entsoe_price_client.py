from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass
class EntsoePriceResponse:
    text: str
    url_without_token: str
    from_cache: bool = False
    fallback_reason: str | None = None


class EntsoePriceClient:
    DEFAULT_API_BASE = "https://web-api.tp.entsoe.eu/api"

    def __init__(
        self,
        *,
        token: str | None = None,
        api_base: str | None = None,
        cache_root: str | Path | None = None,
        timeout_seconds: float | None = None,
        cache_ttl_seconds: int | None = None,
    ) -> None:
        self.token = token if token is not None else os.getenv("ENTSOE_SECURITY_TOKEN", "").strip()
        self.api_base = (api_base or os.getenv("ENTSOE_API_BASE") or self.DEFAULT_API_BASE).strip()
        self.timeout_seconds = float(os.getenv("ENTSOE_TIMEOUT_SECONDS", timeout_seconds or 8))
        self.cache_ttl_seconds = int(os.getenv("ENTSOE_CACHE_TTL_SECONDS", cache_ttl_seconds or 1800))
        self.cache_root = Path(cache_root) if cache_root else Path(__file__).resolve().parents[1] / "var" / "entsoe_cache"

    def fetch(
        self,
        params: dict[str, Any],
        *,
        now: datetime | None = None,
        bypass_cache: bool = False,
    ) -> EntsoePriceResponse:
        if not self.token:
            raise ValueError("ENTSOE_SECURITY_TOKEN is not configured.")
        clean_params = {key: value for key, value in params.items() if value is not None}
        params_with_token = {**clean_params, "securityToken": self.token}
        url = f"{self.api_base}?{urlencode(params_with_token)}"
        public_url = f"{self.api_base}?{urlencode(clean_params)}&securityToken=***"
        cache_path = self._cache_path(clean_params)
        if not bypass_cache and self._cache_fresh(cache_path, now=now):
            return EntsoePriceResponse(cache_path.read_text(encoding="utf-8"), public_url, from_cache=True)

        request = Request(url, headers={"User-Agent": "mpc-config-agent/1.0"})
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                text = response.read().decode("utf-8")
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            if cache_path.exists() and self._use_stale_cache_on_error():
                return EntsoePriceResponse(
                    cache_path.read_text(encoding="utf-8"),
                    public_url,
                    from_cache=True,
                    fallback_reason=str(exc) or exc.__class__.__name__,
                )
            raise
        self.cache_root.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(text, encoding="utf-8")
        return EntsoePriceResponse(text, public_url, from_cache=False)

    def _cache_path(self, params: dict[str, Any]) -> Path:
        key = urlencode(sorted((str(key), str(value)) for key, value in params.items()))
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        return self.cache_root / f"entsoe_{digest}.xml"

    def _cache_fresh(self, path: Path, *, now: datetime | None = None) -> bool:
        if self.cache_ttl_seconds <= 0 or not path.exists():
            return False
        current = (now or datetime.now()).timestamp()
        age = current - path.stat().st_mtime
        return 0 <= age <= self.cache_ttl_seconds

    @staticmethod
    def _use_stale_cache_on_error() -> bool:
        raw = os.getenv("ENTSOE_USE_STALE_CACHE_ON_ERROR", "true").strip().lower()
        return raw not in {"0", "false", "no", "off"}
