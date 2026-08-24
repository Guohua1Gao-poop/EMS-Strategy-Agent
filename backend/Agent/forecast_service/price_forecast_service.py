from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from .adapters.entsoe_day_ahead_price_adapter import EntsoeDayAheadPriceAdapter, EntsoePricePoint
from .forecasters.price_forecaster import PriceForecaster
from .forecasters.tariff_rule_forecaster import TariffRuleForecaster
from .models import ForecastRequest, ForecastSeriesResult, SiteConfig, TariffPlan


@dataclass
class PriceForecastResult:
    buy: ForecastSeriesResult
    sell: ForecastSeriesResult
    currency: str
    context: dict[str, Any]


class PriceForecastService:
    def __init__(
        self,
        *,
        entsoe_adapter: EntsoeDayAheadPriceAdapter | None = None,
        price_forecaster: PriceForecaster | None = None,
        tariff_forecaster: TariffRuleForecaster | None = None,
    ) -> None:
        self.entsoe_adapter = entsoe_adapter or EntsoeDayAheadPriceAdapter()
        self.price_forecaster = price_forecaster or PriceForecaster()
        self.tariff_forecaster = tariff_forecaster or TariffRuleForecaster()

    def resolve(
        self,
        *,
        time_index: list[datetime],
        request: ForecastRequest,
        site_config: SiteConfig,
        tariff_plan: TariffPlan,
    ) -> PriceForecastResult:
        if not self._entsoe_enabled(site_config):
            buy, sell = self.tariff_forecaster.forecast(time_index, tariff_plan)
            if str(site_config.tariff_provider or "").strip().lower() == "entsoe":
                buy.warnings.append(
                    "ENTSO-E tariff provider is configured, but the API is not enabled or no security token is configured; local EUR tariff fallback is used."
                )
            return PriceForecastResult(
                buy=buy,
                sell=sell,
                currency=tariff_plan.currency,
                context=self._local_context(tariff_plan),
            )

        try:
            return self._resolve_entsoe(
                time_index=time_index,
                request=request,
                site_config=site_config,
                tariff_plan=tariff_plan,
            )
        except Exception as exc:
            if self._allow_local_fallback():
                buy, sell = self.tariff_forecaster.forecast(time_index, tariff_plan)
                warning = f"ENTSO-E price unavailable; local tariff fallback is used: {exc}"
                buy.warnings.append(warning)
                return PriceForecastResult(
                    buy=buy,
                    sell=sell,
                    currency=tariff_plan.currency,
                    context={**self._local_context(tariff_plan), "provider": "local_fallback", "fallback_reason": str(exc)},
                )
            raise

    def _resolve_entsoe(
        self,
        *,
        time_index: list[datetime],
        request: ForecastRequest,
        site_config: SiteConfig,
        tariff_plan: TariffPlan,
    ) -> PriceForecastResult:
        initial_warnings: list[str] = []
        try:
            fetched = self.entsoe_adapter.fetch(request, site_config, time_index)
        except Exception as exc:
            fetched = None
            initial_warnings.append(
                f"ENTSO-E day-ahead price request failed; using historical price profile prediction: {exc}"
            )
        if fetched is None:
            spot_values, confidence, history_context, point_metadata = self._predict_from_history(
                time_index=time_index,
                request=request,
                site_config=site_config,
            )
            fetched_metadata = {
                "provider": "entsoe",
                "mode": "history_prediction",
                "fallback_reason": initial_warnings[-1],
                "currency": "EUR",
                "price_unit": "EUR/kWh",
            }
            fetched_source_version = "entsoe_day_ahead_unavailable"
            published_count = 0
            total = len(time_index)
            published_coverage = 0.0
            min_coverage = self._float_env("ENTSOE_MIN_PUBLISHED_COVERAGE", 0.95)
            requested_mode = os.getenv("ENTSOE_PRICE_MODE", "published_then_predict").strip().lower() or "published_then_predict"
            predicted_used = True
            mode = "history_prediction"
            warnings = initial_warnings + [
                "ENTSO-E returned no usable live future price points; all intervals are filled by historical price profile prediction."
            ]
            buy_values = [self._retail_buy_price(value, site_config) for value in spot_values]
            sell_values = [self._sell_price(value, site_config) for value in spot_values]
            negative_clipped = False
            if not site_config.allow_negative_price:
                clipped_buy = [max(0.0, value) for value in buy_values]
                clipped_sell = [max(0.0, value) for value in sell_values]
                negative_clipped = clipped_buy != buy_values or clipped_sell != sell_values
                buy_values, sell_values = clipped_buy, clipped_sell
                if negative_clipped:
                    warnings.append("Negative ENTSO-E derived prices were clipped to 0 because allow_negative_price=false.")
            negative_summary = self._negative_price_summary(
                time_index=time_index,
                spot_values=spot_values,
                buy_values=buy_values,
                sell_values=sell_values,
            )
            source_version = fetched_source_version + "_predicted"
            buy = ForecastSeriesResult(
                values=buy_values,
                confidence=confidence,
                source_version=source_version,
                warnings=warnings,
                metadata=fetched_metadata,
                point_metadata=self._price_point_metadata(point_metadata, side="buy"),
            )
            sell = ForecastSeriesResult(
                values=sell_values,
                confidence=confidence,
                source_version=source_version,
                warnings=[],
                metadata=fetched_metadata,
                point_metadata=self._price_point_metadata(point_metadata, side="sell"),
            )
            return PriceForecastResult(
                buy=buy,
                sell=sell,
                currency="EUR",
                context={
                    **fetched_metadata,
                    "mode": mode,
                    "requested_mode": requested_mode,
                    "published_coverage": round(published_coverage, 4),
                    "predicted_coverage": 1.0,
                    "has_predicted_prices": predicted_used,
                    "min_published_coverage": min_coverage,
                    "negative_price_clipped": negative_clipped,
                    "allow_negative_price": site_config.allow_negative_price,
                    "grid_fee_per_kwh": site_config.grid_fee_per_kwh,
                    "retail_markup_per_kwh": site_config.retail_markup_per_kwh,
                    "sell_discount_ratio": site_config.sell_discount_ratio,
                    "demand_charge_rate": tariff_plan.demand_charge_rate,
                    "demand_charge_rate_source": tariff_plan.source,
                    "price_source_mode": "history_prediction",
                    **negative_summary,
                    **history_context,
                },
            )

        published_spot = self._align_points(time_index, fetched.points)
        published_count = sum(1 for value in published_spot if value is not None)
        total = len(time_index)
        published_coverage = published_count / total if total else 0.0
        min_coverage = self._float_env("ENTSOE_MIN_PUBLISHED_COVERAGE", 0.95)
        requested_mode = os.getenv("ENTSOE_PRICE_MODE", "published_then_predict").strip().lower() or "published_then_predict"

        predicted_used = False
        warnings = list(fetched.warnings)
        point_metadata: list[dict[str, Any]] = []
        history_context: dict[str, Any] = {}
        if requested_mode != "published_then_predict":
            warnings.append(f"Unsupported ENTSOE_PRICE_MODE={requested_mode}; using published_then_predict.")
        mode = "published_then_predict"
        if published_count == total:
            spot_values = [float(value) for value in published_spot if value is not None]
            confidence = [1.0 for _ in spot_values]
            point_metadata = [
                {
                    "source": "entsoe_published",
                    "method": "published_day_ahead_price",
                    "is_predicted": False,
                    "history_samples": 0,
                }
                for _ in spot_values
            ]
        elif published_count > 0:
            historical_profiles, history_context = self._historical_spot_profiles(
                time_index=time_index,
                request=request,
                site_config=site_config,
            )
            spot_values, confidence, point_metadata = self.price_forecaster.predict_missing(
                time_index,
                published_spot,
                historical_profiles,
            )
            predicted_used = True
            if history_context.get("history_samples_count"):
                warnings.append(
                    f"ENTSO-E day-ahead price coverage is {published_coverage:.1%}; missing intervals are filled by historical price profile prediction."
                )
            else:
                warnings.append(
                    f"ENTSO-E day-ahead price coverage is {published_coverage:.1%}; missing intervals are filled by baseline price prediction."
                )
        else:
            spot_values, confidence, history_context, point_metadata = self._predict_from_history(
                time_index=time_index,
                request=request,
                site_config=site_config,
            )
            predicted_used = True
            mode = "history_prediction"
            warnings.append("ENTSO-E returned no published future price points; all intervals are filled by historical baseline prediction.")

        buy_values = [self._retail_buy_price(value, site_config) for value in spot_values]
        sell_values = [self._sell_price(value, site_config) for value in spot_values]
        negative_clipped = False
        if not site_config.allow_negative_price:
            clipped_buy = [max(0.0, value) for value in buy_values]
            clipped_sell = [max(0.0, value) for value in sell_values]
            negative_clipped = clipped_buy != buy_values or clipped_sell != sell_values
            buy_values, sell_values = clipped_buy, clipped_sell
            if negative_clipped:
                warnings.append("Negative ENTSO-E derived prices were clipped to 0 because allow_negative_price=false.")

        negative_summary = self._negative_price_summary(
            time_index=time_index,
            spot_values=spot_values,
            buy_values=buy_values,
            sell_values=sell_values,
        )
        source_version = fetched.source_version + ("_predicted" if predicted_used else "_published")
        buy = ForecastSeriesResult(
            values=buy_values,
            confidence=confidence,
            source_version=source_version,
            warnings=warnings,
            metadata=fetched.metadata,
            point_metadata=self._price_point_metadata(point_metadata, side="buy"),
        )
        sell = ForecastSeriesResult(
            values=sell_values,
            confidence=confidence,
            source_version=source_version,
            warnings=[],
            metadata=fetched.metadata,
            point_metadata=self._price_point_metadata(point_metadata, side="sell"),
        )
        return PriceForecastResult(
            buy=buy,
            sell=sell,
            currency="EUR",
            context={
                **fetched.metadata,
                "mode": mode,
                "requested_mode": requested_mode,
                "published_coverage": round(published_coverage, 4),
                "predicted_coverage": round(1 - published_coverage, 4),
                "has_predicted_prices": predicted_used,
                "min_published_coverage": min_coverage,
                "negative_price_clipped": negative_clipped,
                "allow_negative_price": site_config.allow_negative_price,
                "grid_fee_per_kwh": site_config.grid_fee_per_kwh,
                "retail_markup_per_kwh": site_config.retail_markup_per_kwh,
                "sell_discount_ratio": site_config.sell_discount_ratio,
                "demand_charge_rate": tariff_plan.demand_charge_rate,
                "demand_charge_rate_source": tariff_plan.source,
                "price_source_mode": "history_prediction" if mode == "history_prediction" else (
                    "published" if not predicted_used else "published_then_predict"
                ),
                **negative_summary,
                **history_context,
            },
        )

    def _predict_from_history(
        self,
        *,
        time_index: list[datetime],
        request: ForecastRequest,
        site_config: SiteConfig,
    ) -> tuple[list[float], list[float], dict[str, Any], list[dict[str, Any]]]:
        historical_profiles, history_context = self._historical_spot_profiles(
            time_index=time_index,
            request=request,
            site_config=site_config,
        )
        all_samples = [
            float(value)
            for profile in historical_profiles
            for value in profile
            if value is not None
        ]
        if not all_samples:
            raise ValueError("ENTSO-E returned no usable published or historical prices for prediction.")
        known_values = [None for _ in time_index]
        values, confidence, point_metadata = self.price_forecaster.predict_missing(
            time_index,
            known_values,
            historical_profiles,
        )
        return values, confidence, history_context, point_metadata

    def _historical_spot_profiles(
        self,
        *,
        time_index: list[datetime],
        request: ForecastRequest,
        site_config: SiteConfig,
    ) -> tuple[list[list[float | None]], dict[str, Any]]:
        history_days = max(1, int(os.getenv("ENTSOE_HISTORY_DAYS", "14")))
        profiles: list[list[float | None]] = []
        successful_days = 0
        failed_days = 0
        for day_offset in range(1, history_days + 1):
            historical_index = [stamp - timedelta(days=day_offset) for stamp in time_index]
            try:
                fetched = self.entsoe_adapter.fetch(request, site_config, historical_index)
            except Exception:
                failed_days += 1
                continue
            aligned = self._align_points(historical_index, fetched.points)
            if not any(value is not None for value in aligned):
                continue
            successful_days += 1
            profiles.append(aligned)
        samples_count = sum(1 for profile in profiles for value in profile if value is not None)
        return profiles, {
            "history_days_requested": history_days,
            "history_days_used": successful_days,
            "history_days_failed": failed_days,
            "history_samples_count": samples_count,
        }

    @staticmethod
    def _price_point_metadata(point_metadata: list[dict[str, Any]], *, side: str) -> list[dict[str, Any]]:
        values = []
        for item in point_metadata:
            if not isinstance(item, dict):
                values.append({"source": "unknown", "method": "unknown", "is_predicted": True, "side": side})
                continue
            values.append({**item, "side": side})
        return values

    @staticmethod
    def _align_points(time_index: list[datetime], points: list[EntsoePricePoint]) -> list[float | None]:
        values: list[float | None] = []
        for stamp in time_index:
            matched = next((point for point in points if point.start <= stamp < point.end), None)
            values.append(matched.spot_price_per_kwh if matched else None)
        return values

    @staticmethod
    def _retail_buy_price(spot_price: float, site_config: SiteConfig) -> float:
        return float(spot_price) + float(site_config.grid_fee_per_kwh) + float(site_config.retail_markup_per_kwh)

    @staticmethod
    def _sell_price(spot_price: float, site_config: SiteConfig) -> float:
        return float(spot_price) * float(site_config.sell_discount_ratio)

    @classmethod
    def _negative_price_summary(
        cls,
        *,
        time_index: list[datetime],
        spot_values: list[float],
        buy_values: list[float],
        sell_values: list[float],
    ) -> dict[str, Any]:
        return {
            "min_spot_price": cls._rounded_min(spot_values),
            "max_spot_price": cls._rounded_max(spot_values),
            "min_price_buy": cls._rounded_min(buy_values),
            "max_price_buy": cls._rounded_max(buy_values),
            "min_price_sell": cls._rounded_min(sell_values),
            "max_price_sell": cls._rounded_max(sell_values),
            "negative_spot_price_count": sum(1 for value in spot_values if value < 0),
            "negative_price_count": sum(1 for value in buy_values if value < 0),
            "negative_sell_price_count": sum(1 for value in sell_values if value < 0),
            "negative_price_windows": cls._price_windows(time_index, buy_values, lambda value: value < 0),
            "negative_spot_price_windows": cls._price_windows(time_index, spot_values, lambda value: value < 0),
            "negative_sell_price_windows": cls._price_windows(time_index, sell_values, lambda value: value < 0),
        }

    @staticmethod
    def _rounded_min(values: list[float]) -> float | None:
        return round(min(values), 6) if values else None

    @staticmethod
    def _rounded_max(values: list[float]) -> float | None:
        return round(max(values), 6) if values else None

    @staticmethod
    def _price_windows(
        time_index: list[datetime],
        values: list[float],
        predicate: Any,
    ) -> list[dict[str, Any]]:
        windows: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        for index, (stamp, value) in enumerate(zip(time_index, values)):
            if predicate(float(value)):
                if current is None:
                    current = {
                        "start": stamp.isoformat(timespec="seconds"),
                        "end": stamp.isoformat(timespec="seconds"),
                        "count": 0,
                        "min_price": float(value),
                        "max_price": float(value),
                    }
                current["end"] = stamp.isoformat(timespec="seconds")
                current["count"] = int(current["count"]) + 1
                current["min_price"] = min(float(current["min_price"]), float(value))
                current["max_price"] = max(float(current["max_price"]), float(value))
                continue
            if current is not None:
                windows.append(PriceForecastService._finalize_price_window(current, time_index, index))
                current = None
        if current is not None:
            windows.append(PriceForecastService._finalize_price_window(current, time_index, len(time_index)))
        return windows

    @staticmethod
    def _finalize_price_window(
        window: dict[str, Any],
        time_index: list[datetime],
        next_index: int,
    ) -> dict[str, Any]:
        if time_index:
            if len(time_index) >= 2:
                step = time_index[1] - time_index[0]
            else:
                step = timedelta(hours=1)
            end_index = max(0, min(next_index - 1, len(time_index) - 1))
            window["end"] = (time_index[end_index] + step).isoformat(timespec="seconds")
        window["min_price"] = round(float(window["min_price"]), 6)
        window["max_price"] = round(float(window["max_price"]), 6)
        return window

    @staticmethod
    def _entsoe_enabled(site_config: SiteConfig) -> bool:
        if str(site_config.tariff_provider or "").strip().lower() != "entsoe":
            return False
        raw_enabled = os.getenv("ENTSOE_ENABLED")
        if raw_enabled is not None:
            value = raw_enabled.strip().lower()
            if value in {"0", "false", "no", "off"}:
                return False
            if value in {"1", "true", "yes", "on", "auto", ""}:
                return bool(os.getenv("ENTSOE_SECURITY_TOKEN", "").strip()) or value in {"1", "true", "yes", "on"}
        return bool(os.getenv("ENTSOE_SECURITY_TOKEN", "").strip())

    @staticmethod
    def _allow_local_fallback() -> bool:
        raw = os.getenv("ENTSOE_ALLOW_LOCAL_TARIFF_FALLBACK", "false").strip().lower()
        return raw in {"1", "true", "yes", "on"}

    @staticmethod
    def _float_env(name: str, default: float) -> float:
        try:
            return float(os.getenv(name, str(default)))
        except ValueError:
            return default

    @staticmethod
    def _local_context(tariff_plan: TariffPlan) -> dict[str, Any]:
        return {
            "provider": "local",
            "mode": "local_tariff",
            "currency": tariff_plan.currency,
            "price_unit": f"{tariff_plan.currency}/kWh",
            "source": tariff_plan.source,
            "demand_charge_rate": tariff_plan.demand_charge_rate,
            "published_coverage": 0.0,
            "predicted_coverage": 0.0,
            "has_predicted_prices": False,
        }
