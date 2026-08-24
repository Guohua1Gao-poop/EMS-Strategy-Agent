from __future__ import annotations

from ..models import ForecastRecord, SiteConfig


class RangeValidator:
    MIN_ALLOWED_PRICE = -1.0
    MAX_ALLOWED_PRICE = 5.0

    def validate(
        self,
        records: list[ForecastRecord],
        site_config: SiteConfig,
        errors: list[str],
    ) -> None:
        pv_limit = max(0.0, min(site_config.pv_capacity_kw, site_config.inverter_limit_kw))
        for index, record in enumerate(records):
            if record.load_forecast_kw < 0:
                errors.append(f"records[{index}].load_forecast_kw is negative.")
            if record.pv_forecast_kw < 0:
                errors.append(f"records[{index}].pv_forecast_kw is negative.")
            if record.pv_forecast_kw > pv_limit + 1e-6:
                errors.append(f"records[{index}].pv_forecast_kw exceeds PV physical limit.")
            for field_name, value in (
                ("price_buy", record.price_buy),
                ("price_sell", record.price_sell),
            ):
                if value < 0 and not site_config.allow_negative_price:
                    errors.append(f"records[{index}] contains a negative price.")
                elif value < self.MIN_ALLOWED_PRICE:
                    errors.append(
                        f"records[{index}].{field_name} is below the allowed negative-price guardrail."
                    )
                elif value > self.MAX_ALLOWED_PRICE:
                    errors.append(
                        f"records[{index}].{field_name} exceeds the allowed price guardrail."
                    )
