from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from Agent.utils.currency import DISPLAY_CURRENCY, require_eur_currency, tariff_plan_to_display_currency

from ..models import ForecastRequest, SiteConfig, TariffPeriod, TariffPlan


class TariffPlanAdapter:
    def __init__(self, tariff_dir: Path | None = None) -> None:
        self.tariff_dir = tariff_dir or Path(__file__).resolve().parents[1] / "config" / "tariffs"

    def fetch(self, request: ForecastRequest, site_config: SiteConfig) -> TariffPlan:
        path = self.tariff_dir / f"{request.site_id}.json"
        if path.exists():
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            return tariff_plan_to_display_currency(self._from_payload(payload, source=str(path)))

        return tariff_plan_to_display_currency(TariffPlan(
            site_id=request.site_id,
            timezone=site_config.timezone,
            version=f"tariff_{request.site_id}_default_v1",
            currency=site_config.currency,
            periods=[],
            default_price_buy=site_config.default_price_buy,
            default_price_sell=site_config.default_price_sell,
            demand_charge_rate=None,
            source="default_tariff_fallback",
            warnings=[
                "Tariff JSON is missing; default buy/sell prices are used and revenue claims must be treated as assumptions."
            ],
        ))

    def _from_payload(self, payload: dict[str, Any], source: str) -> TariffPlan:
        default = payload.get("default", {})
        periods = [
            TariffPeriod(
                days=list(period.get("days", [])),
                start=str(period["start"]),
                end=str(period["end"]),
                price_buy=float(period["price_buy"]),
                price_sell=float(period["price_sell"]),
            )
            for period in payload.get("periods", [])
        ]
        currency = require_eur_currency(payload.get("currency", DISPLAY_CURRENCY), context=f"tariff JSON {source}")
        return TariffPlan(
            site_id=str(payload["site_id"]),
            timezone=str(payload.get("timezone", "Asia/Shanghai")),
            version=str(payload.get("version", "tariff_local_v1")),
            currency=currency,
            periods=periods,
            default_price_buy=float(default.get("price_buy", 0.55)),
            default_price_sell=float(default.get("price_sell", 0.25)),
            demand_charge_rate=payload.get("demand_charge_rate"),
            source=source,
            warnings=[],
        )
