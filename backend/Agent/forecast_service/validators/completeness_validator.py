from __future__ import annotations

from ..models import ForecastRecord


class CompletenessValidator:
    CORE_FIELDS = ["load_forecast_kw", "pv_forecast_kw", "price_buy", "price_sell"]

    def missing_rate(self, records: list[ForecastRecord]) -> dict[str, float]:
        if not records:
            return {field: 1.0 for field in self.CORE_FIELDS}
        result: dict[str, float] = {}
        for field in self.CORE_FIELDS:
            missing = sum(1 for record in records if getattr(record, field) is None)
            result[field] = round(missing / len(records), 6)
        return result

    def validate(self, records: list[ForecastRecord], errors: list[str]) -> None:
        missing_rate = self.missing_rate(records)
        for field, rate in missing_rate.items():
            if rate > 0:
                errors.append(f"{field} missing_rate is {rate}.")
