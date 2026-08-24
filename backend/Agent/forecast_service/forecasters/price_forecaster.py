from __future__ import annotations

from datetime import datetime
from statistics import median
from typing import Any


class PriceForecaster:
    """Small deterministic filler for unpublished ENTSO-E price intervals."""

    def predict_missing(
        self,
        time_index: list[datetime],
        known_values: list[float | None],
        historical_profiles: list[list[float | None]] | None = None,
    ) -> tuple[list[float], list[float], list[dict[str, Any]]]:
        valid_values = [float(value) for value in known_values if value is not None]
        historical_profiles = historical_profiles or []
        historical_samples = [
            float(value)
            for profile in historical_profiles
            for value in profile
            if value is not None
        ]
        if not valid_values and not historical_samples:
            raise ValueError("No known prices are available for baseline price prediction.")
        global_median = median(valid_values or historical_samples)
        by_hour: dict[int, list[float]] = {}
        historical_by_slot: list[list[float]] = [[] for _ in time_index]
        historical_by_weekday_slot: list[list[float]] = [[] for _ in time_index]
        historical_by_hour: dict[int, list[float]] = {}
        for stamp, value in zip(time_index, known_values):
            if value is None:
                continue
            by_hour.setdefault(stamp.hour, []).append(float(value))
        for profile_index, profile in enumerate(historical_profiles, start=1):
            for index, value in enumerate(profile[: len(time_index)]):
                if value is None:
                    continue
                price = float(value)
                historical_stamp = time_index[index]
                historical_by_slot[index].append(price)
                if profile_index % 7 == 0:
                    historical_by_weekday_slot[index].append(price)
                historical_by_hour.setdefault(historical_stamp.hour, []).append(price)

        values: list[float] = []
        confidence: list[float] = []
        point_metadata: list[dict[str, Any]] = []
        previous = global_median
        published_median = median(valid_values) if valid_values else None
        history_median = median(historical_samples) if historical_samples else None
        scale = self._history_scale(published_median, history_median)
        for index, (stamp, value) in enumerate(zip(time_index, known_values)):
            if value is not None:
                previous = float(value)
                values.append(previous)
                confidence.append(1.0)
                point_metadata.append(
                    {
                        "source": "entsoe_published",
                        "method": "published_day_ahead_price",
                        "is_predicted": False,
                        "history_samples": 0,
                    }
                )
                continue
            weekday_slot_values = historical_by_weekday_slot[index]
            if weekday_slot_values:
                predicted = float(median(weekday_slot_values)) * scale
                values.append(predicted)
                confidence.append(self._decayed_confidence(0.68, index, len(time_index)))
                point_metadata.append(
                    {
                        "source": "entsoe_history_prediction",
                        "method": "same_weekday_slot_median_scaled",
                        "is_predicted": True,
                        "history_samples": len(weekday_slot_values),
                    }
                )
                previous = predicted
                continue
            slot_values = historical_by_slot[index]
            if slot_values:
                predicted = float(median(slot_values)) * scale
                values.append(predicted)
                confidence.append(self._decayed_confidence(0.62, index, len(time_index)))
                point_metadata.append(
                    {
                        "source": "entsoe_history_prediction",
                        "method": "same_slot_recent_median_scaled",
                        "is_predicted": True,
                        "history_samples": len(slot_values),
                    }
                )
                previous = predicted
                continue
            historical_hour_values = historical_by_hour.get(stamp.hour)
            if historical_hour_values:
                predicted = float(median(historical_hour_values)) * scale
                values.append(predicted)
                confidence.append(self._decayed_confidence(0.54, index, len(time_index)))
                point_metadata.append(
                    {
                        "source": "entsoe_history_prediction",
                        "method": "same_hour_recent_median_scaled",
                        "is_predicted": True,
                        "history_samples": len(historical_hour_values),
                    }
                )
                previous = predicted
                continue
            hour_values = by_hour.get(stamp.hour)
            if hour_values:
                predicted = float(median(hour_values))
                values.append(predicted)
                confidence.append(self._decayed_confidence(0.5, index, len(time_index)))
                point_metadata.append(
                    {
                        "source": "entsoe_partial_published_prediction",
                        "method": "same_hour_published_median",
                        "is_predicted": True,
                        "history_samples": 0,
                    }
                )
                previous = predicted
            else:
                values.append(previous)
                confidence.append(self._decayed_confidence(0.42, index, len(time_index)))
                point_metadata.append(
                    {
                        "source": "entsoe_baseline_prediction",
                        "method": "previous_value_fallback",
                        "is_predicted": True,
                        "history_samples": 0,
                    }
                )
        return values, confidence, point_metadata

    @staticmethod
    def _history_scale(published_median: float | None, history_median: float | None) -> float:
        if published_median is None or history_median is None:
            return 1.0
        if abs(history_median) < 1e-9:
            return 1.0
        scale = published_median / history_median
        if scale <= 0:
            return 1.0
        return max(0.5, min(1.8, scale))

    @staticmethod
    def _decayed_confidence(base: float, index: int, total: int) -> float:
        if total <= 1:
            return round(max(0.0, min(1.0, base)), 4)
        horizon_ratio = max(0.0, min(1.0, index / max(1, total - 1)))
        return round(max(0.25, min(1.0, base - horizon_ratio * 0.08)), 4)
