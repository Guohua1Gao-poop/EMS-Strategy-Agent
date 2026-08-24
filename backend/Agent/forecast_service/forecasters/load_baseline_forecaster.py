from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..models import ForecastSeriesResult, SiteConfig, TelemetrySnapshot


@dataclass
class _LoadCandidate:
    value: float
    confidence: float
    source: str
    method: str
    history_samples: int = 0
    components: dict[str, Any] | None = None


class LoadBaselineForecaster:
    """Robust deterministic load forecaster for industrial MPC inputs.

    The model intentionally remains local and auditable: it uses historical
    same-slot demand, nearby-slot demand, same-hour profiles, recent operating
    level, and realtime nowcast scaling. It avoids opaque dependencies while
    producing a 15-minute-grade curve with point-level provenance.
    """

    MIN_HISTORY_POINTS = 12
    NEIGHBOR_MINUTES = 45
    MAX_SCALE = 1.8
    MIN_SCALE = 0.45

    def forecast(
        self,
        time_index: list[datetime],
        history: list[dict[str, object]],
        snapshot: TelemetrySnapshot,
        site_config: SiteConfig,
    ) -> ForecastSeriesResult:
        if not time_index:
            return ForecastSeriesResult(
                values=[],
                confidence=[],
                source_version="load_industrial_robust_empty_v1",
            )

        cleaned = self._clean_history(history)
        if len(cleaned) >= self.MIN_HISTORY_POINTS:
            return self._forecast_from_history(time_index, cleaned, snapshot, site_config)
        return self._fallback_forecast(time_index, snapshot, site_config, len(cleaned))

    def _forecast_from_history(
        self,
        time_index: list[datetime],
        history: list[dict[str, Any]],
        snapshot: TelemetrySnapshot,
        site_config: SiteConfig,
    ) -> ForecastSeriesResult:
        by_weekday_slot: dict[tuple[int, int], list[float]] = {}
        by_slot: dict[int, list[float]] = {}
        by_hour: dict[int, list[float]] = {}
        by_weekday_hour: dict[tuple[int, int], list[float]] = {}
        by_date: dict[datetime.date, list[float]] = {}
        recent_rows = self._recent_rows(history)

        for row in history:
            timestamp = row["time"]
            slot = self._slot_of_day(timestamp)
            load = float(row["load_kw"])
            by_weekday_slot.setdefault((timestamp.weekday(), slot), []).append(load)
            by_slot.setdefault(slot, []).append(load)
            by_hour.setdefault(timestamp.hour, []).append(load)
            by_weekday_hour.setdefault((timestamp.weekday(), timestamp.hour), []).append(load)
            by_date.setdefault(timestamp.date(), []).append(load)

        global_baseline = self._robust_median([float(row["load_kw"]) for row in history])
        recent_level = self._robust_median([float(row["load_kw"]) for row in recent_rows]) if recent_rows else global_baseline
        profile_level = self._profile_reference_level(time_index[0], by_weekday_slot, by_slot, by_hour, global_baseline)
        scale = self._bounded_scale(recent_level, profile_level)
        trend_per_step = self._recent_trend_per_step(recent_rows)
        day_factor = self._day_type_factor(time_index[0], by_date, global_baseline)

        values: list[float] = []
        confidence: list[float] = []
        point_metadata: list[dict[str, object]] = []
        lower_bounds: list[float | None] = []
        upper_bounds: list[float | None] = []

        previous = max(0.0, recent_level)
        for index, stamp in enumerate(time_index):
            candidate = self._candidate_for_stamp(
                stamp=stamp,
                by_weekday_slot=by_weekday_slot,
                by_slot=by_slot,
                by_hour=by_hour,
                by_weekday_hour=by_weekday_hour,
                global_baseline=global_baseline,
            )
            horizon_decay = max(0.35, 1.0 - index / max(1, len(time_index)) * 0.22)
            trend = trend_per_step * min(index, 8)
            raw_value = max(0.0, candidate.value * scale * day_factor + trend)
            smoothed = self._smooth_step(previous, raw_value, index)
            value = self._round(smoothed)
            previous = value

            spread = self._spread_for_stamp(stamp, by_weekday_slot, by_slot, by_hour, fallback=max(1.0, value * 0.12))
            confidence_value = self._confidence(candidate.confidence, candidate.history_samples, horizon_decay, spread, value)
            interval = self._prediction_interval(value, spread, confidence_value)

            values.append(value)
            confidence.append(confidence_value)
            lower_bounds.append(interval[0])
            upper_bounds.append(interval[1])
            point_metadata.append(
                {
                    "source": candidate.source,
                    "method": candidate.method,
                    "is_predicted": True,
                    "history_samples": candidate.history_samples,
                    "scale_factor": self._round(scale, 4),
                    "day_factor": self._round(day_factor, 4),
                    "recent_level_kw": self._round(recent_level),
                    "profile_level_kw": self._round(profile_level),
                    "trend_kw_per_step": self._round(trend_per_step),
                    "prediction_interval_kw": {
                        "lower": interval[0],
                        "upper": interval[1],
                    },
                    "components": candidate.components or {},
                }
            )

        return ForecastSeriesResult(
            values=values,
            confidence=confidence,
            source_version="load_industrial_robust_profile_v1",
            warnings=[],
            metadata={
                "load_source": self._history_load_source(history),
                "history_points": len(history),
                "recent_points": len(recent_rows),
                "scale_factor": self._round(scale, 4),
                "day_factor": self._round(day_factor, 4),
                "model": "robust_multi_period_nowcast_scaled",
            },
            point_metadata=point_metadata,
            lower_bounds=lower_bounds,
            upper_bounds=upper_bounds,
        )

    def _fallback_forecast(
        self,
        time_index: list[datetime],
        snapshot: TelemetrySnapshot,
        site_config: SiteConfig,
        history_points: int = 0,
    ) -> ForecastSeriesResult:
        base = self._current_load_proxy(snapshot, site_config)
        values: list[float] = []
        confidence: list[float] = []
        point_metadata: list[dict[str, object]] = []
        lower_bounds: list[float | None] = []
        upper_bounds: list[float | None] = []
        previous = base
        for index, stamp in enumerate(time_index):
            shape = self._industrial_daily_shape(stamp)
            target = max(0.0, base * shape)
            value = self._round(self._smooth_step(previous, target, index))
            previous = value
            conf = self._decayed_confidence(0.44, index, len(time_index))
            spread = max(2.0, value * 0.2)
            interval = self._prediction_interval(value, spread, conf)
            values.append(value)
            confidence.append(conf)
            lower_bounds.append(interval[0])
            upper_bounds.append(interval[1])
            point_metadata.append(
                {
                    "source": "load_proxy_profile",
                    "method": "industrial_daily_shape_fallback",
                    "is_predicted": True,
                    "history_samples": 0,
                    "current_load_proxy_kw": self._round(base),
                    "shape_factor": self._round(shape, 4),
                    "prediction_interval_kw": {
                        "lower": interval[0],
                        "upper": interval[1],
                    },
                }
            )
        return ForecastSeriesResult(
            values=values,
            confidence=confidence,
            source_version="load_industrial_fallback_profile_v1",
            warnings=[
                "Load history is insufficient; load forecast uses realtime proxy with industrial daily-shape fallback."
            ],
            metadata={
                "load_source": "proxy_or_default_uncalibrated",
                "history_points": history_points,
                "model": "industrial_daily_shape_fallback",
            },
            point_metadata=point_metadata,
            lower_bounds=lower_bounds,
            upper_bounds=upper_bounds,
        )

    def _candidate_for_stamp(
        self,
        *,
        stamp: datetime,
        by_weekday_slot: dict[tuple[int, int], list[float]],
        by_slot: dict[int, list[float]],
        by_hour: dict[int, list[float]],
        by_weekday_hour: dict[tuple[int, int], list[float]],
        global_baseline: float,
    ) -> _LoadCandidate:
        slot = self._slot_of_day(stamp)
        weekday_slot_values = by_weekday_slot.get((stamp.weekday(), slot), [])
        if weekday_slot_values:
            return self._candidate(
                weekday_slot_values,
                0.82,
                "load_history",
                "same_weekday_slot_robust_median",
                {"slot": slot, "weekday": stamp.weekday()},
            )

        neighbor_values = self._neighbor_values(stamp.weekday(), slot, by_weekday_slot)
        if neighbor_values:
            return self._candidate(
                neighbor_values,
                0.74,
                "load_history",
                "same_weekday_neighbor_slot_robust_median",
                {"slot": slot, "weekday": stamp.weekday(), "neighbor_minutes": self.NEIGHBOR_MINUTES},
            )

        slot_values = by_slot.get(slot, [])
        if slot_values:
            return self._candidate(
                slot_values,
                0.66,
                "load_history",
                "same_time_slot_recent_robust_median",
                {"slot": slot},
            )

        weekday_hour_values = by_weekday_hour.get((stamp.weekday(), stamp.hour), [])
        if weekday_hour_values:
            return self._candidate(
                weekday_hour_values,
                0.58,
                "load_history",
                "same_weekday_hour_robust_median",
                {"weekday": stamp.weekday(), "hour": stamp.hour},
            )

        hour_values = by_hour.get(stamp.hour, [])
        if hour_values:
            return self._candidate(
                hour_values,
                0.52,
                "load_history",
                "same_hour_recent_robust_median",
                {"hour": stamp.hour},
            )

        return _LoadCandidate(
            value=max(0.0, global_baseline * self._industrial_daily_shape(stamp)),
            confidence=0.46,
            source="load_history_profile",
            method="global_history_daily_shape_fallback",
            history_samples=0,
            components={"global_baseline_kw": self._round(global_baseline)},
        )

    def _candidate(
        self,
        values: list[float],
        confidence: float,
        source: str,
        method: str,
        components: dict[str, Any],
    ) -> _LoadCandidate:
        cleaned = self._remove_outliers(values)
        return _LoadCandidate(
            value=max(0.0, self._robust_median(cleaned)),
            confidence=confidence,
            source=source,
            method=method,
            history_samples=len(cleaned),
            components=components,
        )

    def _neighbor_values(
        self,
        weekday: int,
        slot: int,
        by_weekday_slot: dict[tuple[int, int], list[float]],
    ) -> list[float]:
        radius = max(1, int(round(self.NEIGHBOR_MINUTES / 15)))
        values: list[float] = []
        slots_per_day = 96
        for offset in range(-radius, radius + 1):
            if offset == 0:
                continue
            neighbor_slot = (slot + offset) % slots_per_day
            values.extend(by_weekday_slot.get((weekday, neighbor_slot), []))
        return values

    def _clean_history(self, history: list[dict[str, object]]) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for row in history:
            timestamp = row.get("time")
            value = row.get("load_kw")
            if not isinstance(timestamp, datetime) or value is None:
                continue
            try:
                load = float(value)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(load) or load < 0:
                continue
            cleaned.append({**row, "time": timestamp, "load_kw": load})
        if len(cleaned) < 4:
            return cleaned
        values = [float(row["load_kw"]) for row in cleaned]
        lower, upper = self._iqr_bounds(values, multiplier=3.0)
        return [row for row in cleaned if lower <= float(row["load_kw"]) <= upper]

    def _recent_rows(self, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not history:
            return []
        latest = max(row["time"] for row in history)
        cutoff = latest - timedelta(hours=6)
        rows = [row for row in history if row["time"] >= cutoff]
        return rows[-24:] if len(rows) > 24 else rows

    def _profile_reference_level(
        self,
        stamp: datetime,
        by_weekday_slot: dict[tuple[int, int], list[float]],
        by_slot: dict[int, list[float]],
        by_hour: dict[int, list[float]],
        global_baseline: float,
    ) -> float:
        slot = self._slot_of_day(stamp)
        values = by_weekday_slot.get((stamp.weekday(), slot)) or by_slot.get(slot) or by_hour.get(stamp.hour)
        if values:
            return max(0.001, self._robust_median(self._remove_outliers(values)))
        return max(0.001, global_baseline * self._industrial_daily_shape(stamp))

    def _day_type_factor(
        self,
        start_stamp: datetime,
        by_date: dict[datetime.date, list[float]],
        global_baseline: float,
    ) -> float:
        same_weekday_days: list[float] = []
        all_days: list[float] = []
        for day, values in by_date.items():
            if not values:
                continue
            daily = self._robust_median(values)
            all_days.append(daily)
            if day.weekday() == start_stamp.weekday():
                same_weekday_days.append(daily)
        if not same_weekday_days or not all_days:
            return 1.0
        denominator = self._robust_median(all_days) or global_baseline
        return self._bounded_scale(self._robust_median(same_weekday_days), denominator, lower=0.75, upper=1.25)

    def _recent_trend_per_step(self, recent_rows: list[dict[str, Any]]) -> float:
        if len(recent_rows) < 4:
            return 0.0
        values = [float(row["load_kw"]) for row in recent_rows[-8:]]
        if len(values) < 4:
            return 0.0
        diffs = [current - previous for previous, current in zip(values, values[1:])]
        trend = statistics.median(diffs)
        scale = max(1.0, statistics.median(values))
        if abs(trend) > scale * 0.08:
            trend = math.copysign(scale * 0.08, trend)
        return trend

    def _spread_for_stamp(
        self,
        stamp: datetime,
        by_weekday_slot: dict[tuple[int, int], list[float]],
        by_slot: dict[int, list[float]],
        by_hour: dict[int, list[float]],
        fallback: float,
    ) -> float:
        slot = self._slot_of_day(stamp)
        values = (
            by_weekday_slot.get((stamp.weekday(), slot))
            or by_slot.get(slot)
            or by_hour.get(stamp.hour)
            or []
        )
        cleaned = self._remove_outliers(values)
        if len(cleaned) >= 2:
            return max(0.5, self._robust_std(cleaned))
        return max(0.5, fallback)

    def _confidence(
        self,
        base: float,
        sample_count: int,
        horizon_decay: float,
        spread: float,
        value: float,
    ) -> float:
        sample_bonus = min(0.1, math.log1p(max(0, sample_count)) / 40)
        volatility_penalty = min(0.18, (spread / max(1.0, value)) * 0.35)
        return round(max(0.28, min(0.92, (base + sample_bonus - volatility_penalty) * horizon_decay)), 4)

    def _prediction_interval(self, value: float, spread: float, confidence: float) -> tuple[float, float]:
        width = max(spread, value * 0.04) * (1.15 + (1.0 - confidence))
        return self._round(max(0.0, value - width)), self._round(value + width)

    def _smooth_step(self, previous: float, target: float, index: int) -> float:
        if index == 0:
            return target
        max_delta = max(2.0, abs(previous) * 0.28)
        delta = target - previous
        if abs(delta) <= max_delta:
            return target
        return previous + math.copysign(max_delta, delta)

    def _industrial_daily_shape(self, item: datetime) -> float:
        hour = item.hour + item.minute / 60
        anchors = [
            (0.0, 0.72),
            (5.5, 0.68),
            (7.5, 0.88),
            (10.0, 1.03),
            (13.0, 1.08),
            (16.5, 1.02),
            (18.5, 1.18),
            (21.5, 1.12),
            (24.0, 0.78),
        ]
        factor = anchors[-1][1]
        for (left_hour, left_value), (right_hour, right_value) in zip(anchors, anchors[1:]):
            if left_hour <= hour <= right_hour:
                ratio = (hour - left_hour) / max(0.001, right_hour - left_hour)
                factor = left_value + (right_value - left_value) * ratio
                break
        if item.weekday() >= 5:
            factor *= 0.92
        return max(0.2, factor)

    def _current_load_proxy(self, snapshot: TelemetrySnapshot, site_config: SiteConfig) -> float:
        if snapshot.current_load_proxy_kw is not None:
            return max(0.0, float(snapshot.current_load_proxy_kw))
        return max(0.0, site_config.default_load_kw)

    def _history_load_source(self, history: list[dict[str, Any]]) -> str:
        sources = {
            str(row.get("load_source"))
            for row in history
            if row.get("load_source")
        }
        for source in (
            "load_formula_grid_plus_cabinet_active_power_v2",
            "load_formula_grid_plus_pcs_isolated_side_v2",
            "load_formula_grid_plus_pcs_grid_side_v2",
            "load_formula_grid_plus_active_power_v2",
        ):
            if source in sources:
                return source
        if "load_formula_grid_pv_selected_pcs_v1" in sources:
            return "load_formula_grid_pv_selected_pcs_v1"
        if "proxy_uncalibrated" in sources:
            return "proxy_uncalibrated"
        return "historical_meter_or_proxy"

    @staticmethod
    def _slot_of_day(value: datetime) -> int:
        return value.hour * 4 + value.minute // 15

    @staticmethod
    def _bounded_scale(
        numerator: float,
        denominator: float,
        *,
        lower: float | None = None,
        upper: float | None = None,
    ) -> float:
        if denominator is None or abs(denominator) < 1e-9:
            return 1.0
        scale = numerator / denominator
        if not math.isfinite(scale) or scale <= 0:
            return 1.0
        return max(lower or LoadBaselineForecaster.MIN_SCALE, min(upper or LoadBaselineForecaster.MAX_SCALE, scale))

    @staticmethod
    def _robust_median(values: list[float]) -> float:
        valid = [float(value) for value in values if math.isfinite(float(value))]
        if not valid:
            return 0.0
        return float(statistics.median(valid))

    @staticmethod
    def _robust_std(values: list[float]) -> float:
        valid = [float(value) for value in values if math.isfinite(float(value))]
        if len(valid) < 2:
            return 0.0
        median_value = statistics.median(valid)
        deviations = [abs(value - median_value) for value in valid]
        mad = statistics.median(deviations)
        if mad > 1e-9:
            return float(mad * 1.4826)
        return float(statistics.pstdev(valid))

    @classmethod
    def _remove_outliers(cls, values: list[float]) -> list[float]:
        valid = [float(value) for value in values if math.isfinite(float(value))]
        if len(valid) < 6:
            return valid
        lower, upper = cls._iqr_bounds(valid, multiplier=2.5)
        filtered = [value for value in valid if lower <= value <= upper]
        return filtered or valid

    @staticmethod
    def _iqr_bounds(values: list[float], multiplier: float) -> tuple[float, float]:
        if len(values) < 4:
            return -math.inf, math.inf
        ordered = sorted(values)
        midpoint = len(ordered) // 2
        lower_half = ordered[:midpoint]
        upper_half = ordered[midpoint + (len(ordered) % 2):]
        q1 = statistics.median(lower_half) if lower_half else ordered[0]
        q3 = statistics.median(upper_half) if upper_half else ordered[-1]
        iqr = q3 - q1
        if iqr <= 1e-9:
            return min(ordered), max(ordered)
        return q1 - multiplier * iqr, q3 + multiplier * iqr

    @staticmethod
    def _decayed_confidence(base: float, index: int, total: int) -> float:
        if total <= 1:
            return round(max(0.0, min(1.0, base)), 4)
        horizon_ratio = max(0.0, min(1.0, index / max(1, total - 1)))
        return round(max(0.25, min(1.0, base - horizon_ratio * 0.08)), 4)

    @staticmethod
    def _round(value: float, digits: int = 6) -> float:
        return round(float(value), digits)
