from __future__ import annotations

from datetime import datetime, time

from ..models import ForecastSeriesResult, TariffPeriod, TariffPlan


DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class TariffRuleForecaster:
    def forecast(self, time_index: list[datetime], tariff_plan: TariffPlan) -> tuple[ForecastSeriesResult, ForecastSeriesResult]:
        buy_values: list[float] = []
        sell_values: list[float] = []
        point_metadata: list[dict[str, object]] = []
        for item in time_index:
            period = self._match_period(item, tariff_plan.periods)
            if period is None:
                buy_values.append(tariff_plan.default_price_buy)
                sell_values.append(tariff_plan.default_price_sell)
                point_metadata.append(
                    {
                        "source": tariff_plan.source or "local_tariff",
                        "method": "local_default_tariff",
                        "is_predicted": False,
                    }
                )
            else:
                buy_values.append(period.price_buy)
                sell_values.append(period.price_sell)
                point_metadata.append(
                    {
                        "source": tariff_plan.source or "local_tariff",
                        "method": "local_time_of_use_tariff",
                        "is_predicted": False,
                    }
                )

        confidence_value = 1.0 if tariff_plan.source != "default_tariff_fallback" else 0.72
        buy = ForecastSeriesResult(
            values=buy_values,
            confidence=[confidence_value for _ in buy_values],
            source_version=tariff_plan.version,
            warnings=list(tariff_plan.warnings),
            point_metadata=[{**item, "side": "buy"} for item in point_metadata],
        )
        sell = ForecastSeriesResult(
            values=sell_values,
            confidence=[confidence_value for _ in sell_values],
            source_version=tariff_plan.version,
            warnings=[],
            point_metadata=[{**item, "side": "sell"} for item in point_metadata],
        )
        return buy, sell

    def _match_period(self, item: datetime, periods: list[TariffPeriod]) -> TariffPeriod | None:
        day = DAY_NAMES[item.weekday()]
        current = item.time().replace(second=0, microsecond=0)
        for period in periods:
            if period.days and day not in period.days:
                continue
            start = self._parse_time(period.start)
            end = self._parse_time(period.end)
            if self._contains(current, start, end):
                return period
        return None

    def _parse_time(self, value: str) -> time:
        hour, minute = value.split(":", maxsplit=1)
        return time(hour=int(hour), minute=int(minute))

    def _contains(self, current: time, start: time, end: time) -> bool:
        if start <= end:
            return start <= current < end
        return current >= start or current < end
