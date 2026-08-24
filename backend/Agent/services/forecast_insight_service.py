from __future__ import annotations

from datetime import datetime, timedelta
from statistics import median
from typing import Any


class ForecastInsightService:
    """Summarize forecast and MPC records into windows the Agent can explain."""

    def build(
        self,
        input_payload: dict[str, Any] | None = None,
        output_payload: dict[str, Any] | None = None,
        chart_data: dict[str, Any] | None = None,
        confirmed_intent: dict[str, Any] | None = None,
        page_form_state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        records = self._records(input_payload, output_payload, chart_data)
        intent = confirmed_intent or {}
        form_state = page_form_state or {}
        requested_window = self._window_from_sources(intent, form_state)
        scoped_records = self._records_in_window(records, requested_window) or records
        load_values = [record["load_kw"] for record in scoped_records]
        pv_values = [record["pv_kw"] for record in scoped_records]
        import_values = [record["baseline_import_kw"] for record in scoped_records]
        price_values = [record["price_buy"] for record in scoped_records if record["price_buy"] is not None]
        discharge_values = [record["mpc_discharge_kw"] for record in scoped_records]
        charge_values = [record["mpc_charge_kw"] for record in scoped_records]
        soc_values = [
            value
            for record in scoped_records
            for value in (record["soc"], record["soc_next"])
            if value is not None
        ]

        load_threshold = self._percentile(import_values or load_values, 0.75)
        pv_surplus_threshold = max(0.5, self._percentile([record["pv_surplus_kw"] for record in scoped_records], 0.65))
        low_price_threshold = self._percentile(price_values, 0.35) if price_values else None
        high_price_threshold = self._percentile(price_values, 0.70) if price_values else None
        discharge_threshold = max(0.5, self._percentile(discharge_values, 0.70))
        charge_threshold = max(0.5, self._percentile(charge_values, 0.70))

        load_peak_windows = self._windows(
            scoped_records,
            lambda record: record["baseline_import_kw"] >= load_threshold and record["baseline_import_kw"] > 0,
            "load_peak",
        )
        pv_surplus_windows = self._windows(
            scoped_records,
            lambda record: record["pv_surplus_kw"] >= pv_surplus_threshold and record["pv_surplus_kw"] > 0,
            "pv_surplus",
        )
        low_price_windows = self._windows(
            scoped_records,
            lambda record: low_price_threshold is not None and record["price_buy"] is not None and record["price_buy"] <= low_price_threshold,
            "low_price",
        )
        negative_price_windows = self._windows(
            scoped_records,
            lambda record: record["price_buy"] is not None and record["price_buy"] < 0,
            "negative_price",
        )
        high_price_windows = self._windows(
            scoped_records,
            lambda record: high_price_threshold is not None and record["price_buy"] is not None and record["price_buy"] >= high_price_threshold,
            "high_price",
        )
        mpc_discharge_windows = self._windows(
            scoped_records,
            lambda record: record["mpc_discharge_kw"] >= discharge_threshold and record["mpc_discharge_kw"] > 0,
            "mpc_discharge",
        )
        mpc_charge_windows = self._windows(
            scoped_records,
            lambda record: record["mpc_charge_kw"] >= charge_threshold and record["mpc_charge_kw"] > 0,
            "mpc_charge",
        )

        min_soc = min(soc_values) if soc_values else None
        terminal_soc = soc_values[-1] if soc_values else None
        soc_limit = self._soc_limit_pct(intent, form_state)
        soc_risk_windows = self._windows(
            scoped_records,
            lambda record: (
                soc_limit is not None
                and (record["soc"] is not None or record["soc_next"] is not None)
                and min(value for value in (record["soc"], record["soc_next"]) if value is not None) * 100 <= soc_limit
            ),
            "soc_risk",
        )

        return {
            "requested_window": requested_window,
            "records_count": len(scoped_records),
            "horizon_start": scoped_records[0]["time"] if scoped_records else None,
            "horizon_end": scoped_records[-1]["time"] if scoped_records else None,
            "summary": {
                "max_load_kw": self._round(max(load_values) if load_values else None),
                "max_pv_kw": self._round(max(pv_values) if pv_values else None),
                "max_baseline_import_kw": self._round(max(import_values) if import_values else None),
                "max_pv_surplus_kw": self._round(max((record["pv_surplus_kw"] for record in scoped_records), default=0.0)),
                "median_price_buy": self._round(median(price_values) if price_values else None),
                "min_price_buy": self._round(min(price_values) if price_values else None),
                "negative_price_count": len([value for value in price_values if value < 0]),
                "min_soc": self._round(min_soc),
                "terminal_soc": self._round(terminal_soc),
            },
            "thresholds": {
                "load_peak_kw": self._round(load_threshold),
                "pv_surplus_kw": self._round(pv_surplus_threshold),
                "low_price": self._round(low_price_threshold),
                "high_price": self._round(high_price_threshold),
                "mpc_discharge_kw": self._round(discharge_threshold),
                "mpc_charge_kw": self._round(charge_threshold),
            },
            "windows": {
                "load_peak": load_peak_windows,
                "pv_surplus": pv_surplus_windows,
                "low_price": low_price_windows,
                "negative_price": negative_price_windows,
                "high_price": high_price_windows,
                "mpc_discharge": mpc_discharge_windows,
                "mpc_charge": mpc_charge_windows,
                "soc_risk": soc_risk_windows,
            },
            "recommended_peak_shaving_windows": mpc_discharge_windows or load_peak_windows or high_price_windows,
            "recommended_self_consumption_windows": pv_surplus_windows or mpc_charge_windows,
            "recommended_charge_windows": negative_price_windows or mpc_charge_windows or low_price_windows,
            "data_quality_notes": [],
        }

    @classmethod
    def _records(
        cls,
        input_payload: dict[str, Any] | None,
        output_payload: dict[str, Any] | None,
        chart_data: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        input_records = input_payload.get("records") if isinstance(input_payload, dict) and isinstance(input_payload.get("records"), list) else []
        output_records = output_payload.get("records") if isinstance(output_payload, dict) and isinstance(output_payload.get("records"), list) else []
        chart_records = chart_data.get("series") if isinstance(chart_data, dict) and isinstance(chart_data.get("series"), list) else []
        raw_records = input_records or chart_records
        records: list[dict[str, Any]] = []
        for index, record in enumerate(raw_records):
            if not isinstance(record, dict):
                continue
            output = output_records[index] if index < len(output_records) and isinstance(output_records[index], dict) else {}
            load = cls._number(record.get("load_kw"), record.get("load_forecast_kw")) or 0.0
            pv = cls._number(record.get("pv_kw"), record.get("pv_forecast_kw")) or 0.0
            baseline_import = cls._number(record.get("baseline_import_kw"))
            if baseline_import is None:
                baseline_import = max(load - pv, 0.0)
            records.append(
                {
                    "time": record.get("time"),
                    "day": cls._day_key(record.get("time")),
                    "minute": cls._minute_of_day(record.get("time")),
                    "load_kw": load,
                    "pv_kw": pv,
                    "baseline_import_kw": baseline_import,
                    "pv_surplus_kw": max(pv - load, 0.0),
                    "price_buy": cls._number(record.get("price_buy")),
                    "price_sell": cls._number(record.get("price_sell")),
                    "mpc_charge_kw": cls._number(output.get("P_ch_kw"), output.get("P_charge_kw")) or 0.0,
                    "mpc_discharge_kw": cls._number(output.get("P_dis_kw"), output.get("P_discharge_kw")) or 0.0,
                    "mpc_buy_kw": cls._number(output.get("P_buy_kw")),
                    "mpc_sell_kw": cls._number(output.get("P_sell_kw")),
                    "soc": cls._number(output.get("SOC"), record.get("soc")),
                    "soc_next": cls._number(output.get("SOC_next")),
                }
            )
        return records

    @classmethod
    def _records_in_window(cls, records: list[dict[str, Any]], window: dict[str, Any]) -> list[dict[str, Any]]:
        start = cls._time_to_minutes(window.get("start"))
        end = cls._time_to_minutes(window.get("end"))
        days = {str(day).lower() for day in window.get("days", []) if day}
        if start is None or end is None or not days:
            return records
        selected = []
        for record in records:
            minute = record.get("minute")
            day = record.get("day")
            if minute is None or day not in days:
                continue
            in_range = start <= minute <= end if start <= end else minute >= start or minute <= end
            if in_range:
                selected.append(record)
        return selected

    @staticmethod
    def _window_from_sources(intent: dict[str, Any], form_state: dict[str, Any]) -> dict[str, Any]:
        for source in (intent.get("control_window"), form_state.get("control_window")):
            if isinstance(source, dict):
                return {
                    "start": str(source.get("start") or "00:00")[:5],
                    "end": str(source.get("end") or "23:59")[:5],
                    "days": list(source.get("days") or []),
                }
        return {"start": "00:00", "end": "23:59", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}

    @classmethod
    def _windows(cls, records: list[dict[str, Any]], predicate: Any, kind: str) -> list[dict[str, Any]]:
        windows: list[dict[str, Any]] = []
        current: list[dict[str, Any]] = []
        previous_day: str | None = None
        max_gap_seconds = cls._max_window_gap_seconds(records)
        step_seconds = cls._window_step_seconds(records)
        for record in records:
            if (
                predicate(record)
                and (previous_day is None or record.get("day") == previous_day)
                and cls._is_contiguous(current, record, max_gap_seconds)
            ):
                current.append(record)
            else:
                cls._append_window(windows, current, kind, step_seconds)
                current = [record] if predicate(record) else []
            previous_day = record.get("day")
        cls._append_window(windows, current, kind, step_seconds)
        return sorted(windows, key=lambda item: item.get("score", 0), reverse=True)[:4]

    @classmethod
    def _is_contiguous(cls, current: list[dict[str, Any]], record: dict[str, Any], max_gap_seconds: float) -> bool:
        if not current:
            return True
        previous = cls._parse_time(current[-1].get("time"))
        current_time = cls._parse_time(record.get("time"))
        if previous is None or current_time is None:
            return True
        return 0 <= (current_time - previous).total_seconds() <= max_gap_seconds

    @classmethod
    def _max_window_gap_seconds(cls, records: list[dict[str, Any]]) -> float:
        gaps = cls._positive_time_gaps(records)
        if not gaps:
            return 7200.0
        return max(1800.0, min(gaps) * 2.5)

    @classmethod
    def _window_step_seconds(cls, records: list[dict[str, Any]]) -> float:
        gaps = cls._positive_time_gaps(records)
        return min(gaps) if gaps else 900.0

    @classmethod
    def _positive_time_gaps(cls, records: list[dict[str, Any]]) -> list[float]:
        gaps = []
        previous = None
        for record in records:
            current = cls._parse_time(record.get("time"))
            if current is None:
                continue
            if previous is not None:
                seconds = (current - previous).total_seconds()
                if seconds > 0:
                    gaps.append(seconds)
            previous = current
        return gaps

    @classmethod
    def _append_window(cls, windows: list[dict[str, Any]], records: list[dict[str, Any]], kind: str, step_seconds: float = 900.0) -> None:
        if not records:
            return
        start = cls._time_label(records[0].get("time"))
        end = cls._time_label(records[-1].get("time"), add_step=True, records=records, default_step_seconds=step_seconds)
        days = list(dict.fromkeys(record.get("day") for record in records if record.get("day")))
        load_values = [record["load_kw"] for record in records]
        pv_values = [record["pv_kw"] for record in records]
        baseline_import = [record["baseline_import_kw"] for record in records]
        pv_surplus = [record["pv_surplus_kw"] for record in records]
        charge = [record["mpc_charge_kw"] for record in records]
        discharge = [record["mpc_discharge_kw"] for record in records]
        mpc_buy = [record["mpc_buy_kw"] for record in records if record["mpc_buy_kw"] is not None]
        mpc_sell = [record["mpc_sell_kw"] for record in records if record["mpc_sell_kw"] is not None]
        soc_values = [
            value
            for record in records
            for value in (record["soc"], record["soc_next"])
            if value is not None
        ]
        prices = [record["price_buy"] for record in records if record["price_buy"] is not None]
        score = max(
            max(baseline_import, default=0.0),
            max(pv_surplus, default=0.0),
            max(charge, default=0.0),
            max(discharge, default=0.0),
        )
        windows.append(
            {
                "kind": kind,
                "start": start,
                "end": end,
                "days": days,
                "points": len(records),
                "step_seconds": cls._round(step_seconds),
                "score": cls._round(score),
                "max_load_kw": cls._round(max(load_values, default=0.0)),
                "max_pv_kw": cls._round(max(pv_values, default=0.0)),
                "max_baseline_import_kw": cls._round(max(baseline_import, default=0.0)),
                "max_pv_surplus_kw": cls._round(max(pv_surplus, default=0.0)),
                "avg_pv_surplus_kw": cls._round(sum(pv_surplus) / len(pv_surplus) if pv_surplus else None),
                "max_mpc_charge_kw": cls._round(max(charge, default=0.0)),
                "max_mpc_discharge_kw": cls._round(max(discharge, default=0.0)),
                "max_mpc_buy_kw": cls._round(max(mpc_buy, default=0.0)),
                "max_mpc_sell_kw": cls._round(max(mpc_sell, default=0.0)),
                "min_soc": cls._round(min(soc_values) if soc_values else None),
                "end_soc": cls._round(soc_values[-1] if soc_values else None),
                "avg_price_buy": cls._round(sum(prices) / len(prices) if prices else None),
            }
        )

    @staticmethod
    def _percentile(values: list[float], q: float) -> float:
        clean = sorted(float(value) for value in values if value is not None)
        if not clean:
            return 0.0
        index = max(0, min(len(clean) - 1, round((len(clean) - 1) * q)))
        return clean[index]

    @staticmethod
    def _soc_limit_pct(intent: dict[str, Any], form_state: dict[str, Any]) -> float | None:
        for value in (
            intent.get("target_terminal_soc"),
            form_state.get("target_terminal_soc"),
        ):
            number = ForecastInsightService._number(value)
            if number is None:
                continue
            return number * 100 if 0 <= number <= 1 else number
        return None

    @staticmethod
    def _number(*values: Any) -> float | None:
        for value in values:
            if value is None or value == "":
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            return number if number == number and abs(number) != float("inf") else None
        return None

    @staticmethod
    def _day_key(value: Any) -> str | None:
        date = ForecastInsightService._parse_time(value)
        if date is None:
            return None
        return ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[date.weekday()]

    @staticmethod
    def _minute_of_day(value: Any) -> int | None:
        date = ForecastInsightService._parse_time(value)
        if date is None:
            return None
        return date.hour * 60 + date.minute

    @staticmethod
    def _time_label(
        value: Any,
        add_step: bool = False,
        records: list[dict[str, Any]] | None = None,
        default_step_seconds: float = 900.0,
    ) -> str:
        date = ForecastInsightService._parse_time(value)
        if date is None:
            return "00:00"
        if add_step:
            step = None
            if records and len(records) >= 2:
                first = ForecastInsightService._parse_time(records[-2].get("time"))
                second = ForecastInsightService._parse_time(records[-1].get("time"))
                if first is not None and second is not None:
                    step = (second - first).total_seconds()
            if step is None or step <= 0:
                step = default_step_seconds or 900.0
            date = date + timedelta(seconds=step)
        return date.strftime("%H:%M")

    @staticmethod
    def _parse_time(value: Any) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None

    @staticmethod
    def _time_to_minutes(value: Any) -> int | None:
        text = str(value or "").strip()[:5]
        if ":" not in text:
            return None
        try:
            hour, minute = text.split(":", 1)
            return int(hour) * 60 + int(minute)
        except ValueError:
            return None

    @staticmethod
    def _round(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return round(float(value), 6)
        except (TypeError, ValueError):
            return None
