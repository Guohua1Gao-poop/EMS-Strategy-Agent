from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean
from typing import Any


class WeatherInsightService:
    """Turn raw 15-minute weather records into user-facing MPC context."""

    def build(
        self,
        records: list[dict[str, Any]] | None,
        *,
        source_version: str = "weather_unavailable",
        weather_age_seconds: int | None = None,
        metadata: dict[str, Any] | None = None,
        horizon_minutes: int | None = None,
    ) -> dict[str, Any]:
        normalized = [item for item in (self._record(row) for row in records or []) if item]
        if not normalized:
            return {
                "status": "unavailable",
                "source_version": source_version,
                "weather_age_seconds": weather_age_seconds,
                "condition_label": "weather unavailable",
                "summary_text": "Weather forecast is temporarily unavailable; this run uses the next-24-hour power forecast and expert rules only.",
                "risk_level": "unknown",
                "pv_impact_level": "unknown",
                "affected_windows": [],
                "mpc_advice": {
                    "reserve_bias": "neutral",
                    "self_consumption_bias": "unknown",
                    "grid_charge_bias": "neutral",
                },
                "quality_note": "weather_unavailable",
                "metadata": self._public_metadata(metadata),
            }

        scoped = self._scope_records(normalized, horizon_minutes)
        if not scoped:
            scoped = normalized

        precip_values = [row["precip_mm"] for row in scoped if row["precip_mm"] is not None]
        cloud_values = [row["cloud_cover_pct"] for row in scoped if row["cloud_cover_pct"] is not None]
        wind_values = [row["wind_speed_m_s"] for row in scoped if row["wind_speed_m_s"] is not None]
        temp_values = [row["temp_air_c"] for row in scoped if row["temp_air_c"] is not None]
        daytime = [row for row in scoped if (row["is_day"] or 0) > 0]
        daytime_cloud = [row["cloud_cover_pct"] for row in daytime if row["cloud_cover_pct"] is not None]
        daytime_poa = [row["poa_global_w_m2"] for row in daytime if row["poa_global_w_m2"] is not None]

        precip_total = sum(precip_values) if precip_values else 0.0
        precip_max = max(precip_values) if precip_values else 0.0
        cloud_avg = mean(cloud_values) if cloud_values else None
        cloud_max = max(cloud_values) if cloud_values else None
        daylight_cloud_avg = mean(daytime_cloud) if daytime_cloud else cloud_avg
        wind_max = max(wind_values) if wind_values else None
        poa_avg = mean(daytime_poa) if daytime_poa else None
        risk_level = self._risk_level(precip_total, precip_max, cloud_max, wind_max)
        pv_impact_level = self._pv_impact_level(precip_total, daylight_cloud_avg, poa_avg)
        condition_label = self._condition_label(precip_total, precip_max, cloud_avg, wind_max)
        windows = self._risk_windows(scoped)
        mpc_advice = self._mpc_advice(risk_level, pv_impact_level, precip_total, cloud_avg)
        summary_text = self._summary_text(
            condition_label=condition_label,
            risk_level=risk_level,
            precip_total=precip_total,
            cloud_avg=cloud_avg,
            wind_max=wind_max,
            pv_impact_level=pv_impact_level,
            windows=windows,
        )

        return {
            "status": "available",
            "source_version": source_version,
            "weather_age_seconds": weather_age_seconds,
            "condition_label": condition_label,
            "summary_text": summary_text,
            "risk_level": risk_level,
            "pv_impact_level": pv_impact_level,
            "temp_min_c": self._round(min(temp_values) if temp_values else None),
            "temp_max_c": self._round(max(temp_values) if temp_values else None),
            "precip_total_mm": self._round(precip_total, 2),
            "precip_max_15m_mm": self._round(precip_max, 2),
            "cloud_cover_avg_pct": self._round(cloud_avg, 1),
            "cloud_cover_max_pct": self._round(cloud_max, 1),
            "daylight_cloud_cover_avg_pct": self._round(daylight_cloud_avg, 1),
            "wind_speed_max_m_s": self._round(wind_max, 1),
            "poa_daylight_avg_w_m2": self._round(poa_avg, 1),
            "affected_windows": windows,
            "mpc_advice": mpc_advice,
            "quality_note": "ok",
            "metadata": self._public_metadata(metadata),
        }

    def compact_series(
        self,
        records: list[dict[str, Any]] | None,
        *,
        horizon_minutes: int | None = None,
    ) -> list[dict[str, Any]]:
        normalized = [item for item in (self._record(row) for row in records or []) if item]
        scoped = self._scope_records(normalized, horizon_minutes) if horizon_minutes else normalized
        return [
            {
                "time": row["time"].isoformat(timespec="seconds"),
                "precip_mm": self._round(row["precip_mm"], 2),
                "cloud_cover_pct": self._round(row["cloud_cover_pct"], 1),
                "wind_speed_m_s": self._round(row["wind_speed_m_s"], 1),
                "temp_air_c": self._round(row["temp_air_c"], 1),
                "poa_global_w_m2": self._round(row["poa_global_w_m2"], 1),
                "risk_type": self._record_risk_type(row),
            }
            for row in scoped
        ]

    @staticmethod
    def weather_context_from_forecast(forecast: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(forecast, dict):
            return {}
        summary = forecast.get("weather_summary")
        if isinstance(summary, dict) and summary:
            return summary
        audit_context = forecast.get("audit_context") if isinstance(forecast.get("audit_context"), dict) else {}
        summary = audit_context.get("weather_summary") if isinstance(audit_context, dict) else None
        return summary if isinstance(summary, dict) else {}

    @staticmethod
    def answer_weather_question(weather: dict[str, Any] | None, *, language: str = "en-US") -> str:
        zh = str(language or "").lower().startswith("zh")
        if not isinstance(weather, dict) or weather.get("status") != "available":
            if zh:
                return "明天天气预测暂时不可用；当前预审仍会使用未来 24 小时负荷、光伏和电价预测，并按保守规则处理。"
            return "Tomorrow's weather forecast is temporarily unavailable; the precheck still uses the next-24-hour load, PV and tariff forecast plus conservative rules."

        condition = str(weather.get("condition_label") or "weather forecast")
        summary = str(weather.get("summary_text") or "")
        window_text = WeatherInsightService._windows_text(weather.get("affected_windows"))
        pv_impact = str(weather.get("pv_impact_level") or "unknown")
        if zh:
            lines = [
                "天气预测状态:",
                summary or f"未来 24 小时天气为 {condition}。",
            ]
            if window_text:
                lines.append(f"主要影响窗口: {window_text}。")
            lines.extend(
                [
                    "",
                    "对当前 MPC 预审的影响:",
                    WeatherInsightService._weather_strategy_text(weather, zh=True),
                    f"光伏影响等级: {pv_impact}。",
                ]
            )
            return "\n".join(lines)
        lines = [
            "Weather forecast status:",
            summary or f"The next-24-hour weather condition is {condition}.",
        ]
        if window_text:
            lines.append(f"Main affected windows: {window_text}.")
        lines.extend(
            [
                "",
                "Impact on the current MPC precheck:",
                WeatherInsightService._weather_strategy_text(weather, zh=False),
                f"PV impact level: {pv_impact}.",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def weather_impact_text(weather: dict[str, Any] | None, *, zh: bool) -> str:
        if not isinstance(weather, dict) or weather.get("status") != "available":
            if zh:
                return "天气预测暂时不可用；当前预审使用功率预测和专家规则。"
            return "Weather forecast is temporarily unavailable; this precheck uses power forecast and expert rules."
        return WeatherInsightService._weather_strategy_text(weather, zh=zh)

    @staticmethod
    def _weather_strategy_text(weather: dict[str, Any], *, zh: bool) -> str:
        risk = str(weather.get("risk_level") or "unknown")
        pv_impact = str(weather.get("pv_impact_level") or "unknown")
        if zh:
            if risk == "high":
                return "天气风险较高；备用 SOC 应作为硬约束，需要在风险窗口前补电，并限制风险窗口内的经济性放电。"
            if pv_impact in {"medium", "high"}:
                return "云量或降雨会降低光伏确定性；应下调自发自用收益预期，必要时利用低价窗口提前补电。"
            return "天气风险低，光伏出力稳定；策略应全力向分时电价套利和光伏自发自用倾斜，无需为天气预留额外备用。"
        if risk == "high":
            return "Weather risk is high; reserve SOC should be a hard constraint, with charging before the risk window and limited economic discharge during it."
        if pv_impact in {"medium", "high"}:
            return "Cloud or rain reduces PV certainty; reduce self-consumption benefit expectation and use low-price windows for early charging if needed."
        return "Weather risk is low, PV output stable; strategy should prioritize TOU arbitrage and PV self-consumption — no extra weather reserve needed."

    @staticmethod
    def _record(row: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(row, dict):
            return None
        parsed = WeatherInsightService._parse_time(row.get("time"))
        if parsed is None:
            return None
        return {
            "time": parsed,
            "temp_air_c": WeatherInsightService._number(row.get("temp_air_c")),
            "precip_mm": WeatherInsightService._number(row.get("precip_mm")) or 0.0,
            "cloud_cover_pct": WeatherInsightService._number(row.get("cloud_cover_pct")),
            "wind_speed_m_s": WeatherInsightService._number(row.get("wind_speed_m_s")),
            "poa_global_w_m2": WeatherInsightService._number(row.get("poa_global_w_m2")),
            "is_day": WeatherInsightService._number(row.get("is_day")),
        }

    @staticmethod
    def _scope_records(records: list[dict[str, Any]], horizon_minutes: int | None) -> list[dict[str, Any]]:
        if not records or not horizon_minutes:
            return records
        start = records[0]["time"]
        end = start + timedelta(minutes=max(1, int(horizon_minutes)))
        return [row for row in records if start <= row["time"] < end]

    @staticmethod
    def _risk_level(precip_total: float, precip_max: float, cloud_max: float | None, wind_max: float | None) -> str:
        if precip_total >= 12 or precip_max >= 3 or (wind_max is not None and wind_max >= 15):
            return "high"
        if precip_total >= 2 or precip_max >= 0.8 or (cloud_max is not None and cloud_max >= 85) or (wind_max is not None and wind_max >= 10):
            return "medium"
        return "low"

    @staticmethod
    def _pv_impact_level(precip_total: float, daylight_cloud_avg: float | None, poa_avg: float | None) -> str:
        if precip_total >= 8 or (daylight_cloud_avg is not None and daylight_cloud_avg >= 85):
            return "high"
        if precip_total >= 1 or (daylight_cloud_avg is not None and daylight_cloud_avg >= 65) or (poa_avg is not None and poa_avg < 220):
            return "medium"
        return "low"

    @staticmethod
    def _condition_label(precip_total: float, precip_max: float, cloud_avg: float | None, wind_max: float | None) -> str:
        if precip_total >= 12 or precip_max >= 3:
            return "heavy rain"
        if precip_total >= 2:
            return "rain"
        if precip_total > 0:
            return "light or scattered rain"
        if wind_max is not None and wind_max >= 15:
            return "high wind"
        if cloud_avg is not None and cloud_avg >= 75:
            return "cloudy"
        if cloud_avg is not None and cloud_avg >= 45:
            return "partly cloudy"
        return "clear"

    @staticmethod
    def _mpc_advice(risk_level: str, pv_impact_level: str, precip_total: float, cloud_avg: float | None) -> dict[str, str]:
        reserve_bias = "raise" if risk_level == "high" else ("slightly_raise" if risk_level == "medium" else "neutral")
        if pv_impact_level == "high":
            self_consumption_bias = "reduce_expectation"
        elif pv_impact_level == "medium":
            self_consumption_bias = "slightly_reduce_expectation"
        else:
            self_consumption_bias = "normal"
        grid_charge_bias = "allow_before_risk_window" if risk_level in {"medium", "high"} or precip_total > 0 or (cloud_avg or 0) >= 70 else "normal"
        return {
            "reserve_bias": reserve_bias,
            "self_consumption_bias": self_consumption_bias,
            "grid_charge_bias": grid_charge_bias,
        }

    @classmethod
    def _risk_windows(cls, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        windows: list[dict[str, Any]] = []
        current: list[dict[str, Any]] = []
        for row in records:
            risk_type = cls._record_risk_type(row)
            if risk_type and cls._contiguous(current, row):
                current.append({**row, "risk_type": risk_type})
                continue
            cls._append_window(windows, current)
            current = [{**row, "risk_type": risk_type}] if risk_type else []
        cls._append_window(windows, current)
        return windows[:4]

    @staticmethod
    def _record_risk_type(row: dict[str, Any]) -> str | None:
        precip = WeatherInsightService._number(row.get("precip_mm")) or 0.0
        cloud = WeatherInsightService._number(row.get("cloud_cover_pct"))
        wind = WeatherInsightService._number(row.get("wind_speed_m_s"))
        is_day = WeatherInsightService._number(row.get("is_day"))
        if precip >= 3:
            return "heavy_rain"
        if precip >= 0.5:
            return "rain"
        if wind is not None and wind >= 15:
            return "wind"
        if cloud is not None and cloud >= 85 and (is_day is None or is_day > 0):
            return "high_cloud"
        return None

    @staticmethod
    def _contiguous(current: list[dict[str, Any]], row: dict[str, Any]) -> bool:
        if not current:
            return True
        previous = current[-1]["time"]
        current_time = row["time"]
        return 0 <= (current_time - previous).total_seconds() <= 1800

    @classmethod
    def _append_window(cls, windows: list[dict[str, Any]], records: list[dict[str, Any]]) -> None:
        if not records:
            return
        start = records[0]["time"]
        end = records[-1]["time"] + cls._window_step(records)
        types = list(dict.fromkeys(str(row.get("risk_type")) for row in records if row.get("risk_type")))
        precip_total = sum(cls._number(row.get("precip_mm")) or 0.0 for row in records)
        cloud_values = [cls._number(row.get("cloud_cover_pct")) for row in records if cls._number(row.get("cloud_cover_pct")) is not None]
        windows.append(
            {
                "start": start.strftime("%H:%M"),
                "end": end.strftime("%H:%M"),
                "type": types[0] if len(types) == 1 else "mixed_weather",
                "types": types,
                "points": len(records),
                "precip_total_mm": cls._round(precip_total, 2),
                "cloud_cover_max_pct": cls._round(max(cloud_values) if cloud_values else None, 1),
                "reason": cls._window_reason(types, precip_total, max(cloud_values) if cloud_values else None),
            }
        )

    @staticmethod
    def _window_reason(types: list[str], precip_total: float, cloud_max: float | None) -> str:
        if "heavy_rain" in types:
            return "Heavy rain increases power supply and PV uncertainty."
        if "rain" in types:
            return "Rain reduces PV stability."
        if "wind" in types:
            return "High wind increases operating risk."
        if "high_cloud" in types or (cloud_max is not None and cloud_max >= 85):
            return "High cloud cover may suppress PV output."
        if precip_total > 0:
            return "Precipitation may affect the PV forecast."
        return "Weather risk window."

    @staticmethod
    def _summary_text(
        *,
        condition_label: str,
        risk_level: str,
        precip_total: float,
        cloud_avg: float | None,
        wind_max: float | None,
        pv_impact_level: str,
        windows: list[dict[str, Any]],
    ) -> str:
        pieces = [f"The next-24-hour weather condition is {condition_label}"]
        if precip_total > 0:
            pieces.append(f"total precipitation is about {precip_total:.1f} mm")
        if cloud_avg is not None:
            pieces.append(f"average cloud cover is about {cloud_avg:.0f}%")
        if wind_max is not None:
            pieces.append(f"maximum wind speed is about {wind_max:.1f} m/s")
        if windows:
            pieces.append(f"main affected windows are {WeatherInsightService._windows_text(windows)}")
        pieces.append(f"weather risk is {WeatherInsightService._en_level(risk_level)}")
        pieces.append(f"PV impact is {WeatherInsightService._en_level(pv_impact_level)}")
        return ", ".join(pieces) + "."

    @staticmethod
    def _windows_text(windows: Any) -> str:
        if not isinstance(windows, list):
            return ""
        labels = []
        for item in windows[:3]:
            if isinstance(item, dict) and item.get("start") and item.get("end"):
                labels.append(f"{item['start']}-{item['end']}")
        return ", ".join(labels)

    @staticmethod
    def _en_level(level: str) -> str:
        return {"low": "low", "medium": "medium", "high": "high", "unknown": "unknown"}.get(level, level)

    @staticmethod
    def _window_step(records: list[dict[str, Any]]) -> timedelta:
        if len(records) >= 2:
            seconds = (records[-1]["time"] - records[-2]["time"]).total_seconds()
            if seconds > 0:
                return timedelta(seconds=seconds)
        return timedelta(minutes=15)

    @staticmethod
    def _public_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(metadata, dict):
            return {}
        return {
            "provider": metadata.get("provider"),
            "cached": metadata.get("cached"),
            "geo": metadata.get("geo") if isinstance(metadata.get("geo"), dict) else None,
            "records_count": metadata.get("records_count"),
        }

    @staticmethod
    def _parse_time(value: Any) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _number(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number or abs(number) == float("inf"):
            return None
        return number

    @staticmethod
    def _round(value: Any, digits: int = 6) -> float | None:
        number = WeatherInsightService._number(value)
        return round(number, digits) if number is not None else None
