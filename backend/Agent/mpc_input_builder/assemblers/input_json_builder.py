from __future__ import annotations

from Agent.utils.currency import DISPLAY_CURRENCY, DISPLAY_PRICE_UNIT, require_eur_currency, require_eur_price_unit

from ..models import InputRecord


class InputJsonBuilder:
    def build(
        self,
        records: list[InputRecord],
        *,
        currency: str = DISPLAY_CURRENCY,
        price_unit: str = DISPLAY_PRICE_UNIT,
    ) -> dict[str, object]:
        return {
            "currency": require_eur_currency(currency, context="mpc input.json"),
            "price_unit": require_eur_price_unit(price_unit, context="mpc input.json"),
            "records": [record.to_dict() for record in records],
        }
