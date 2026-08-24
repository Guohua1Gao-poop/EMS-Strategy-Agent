from __future__ import annotations

from datetime import datetime
from typing import Any

from ..schemas import ImpactMetrics, RiskSummary
from .language_service import is_chinese


class ChartAnalysisBuilder:
    def build(
        self,
        *,
        language: str,
        chart_data: dict[str, Any],
        impact: ImpactMetrics,
        risk: RiskSummary,
        quality_issues: list[dict[str, Any]],
        strategy: dict[str, Any] | None = None,
        strategy_bundle: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        zh = is_chinese(language)
        series = [item for item in chart_data.get("series", []) if isinstance(item, dict)]
        metrics = self._metrics(series, impact)
        timeline_insights = self._timeline_insights(zh, series, strategy or {}, strategy_bundle or {}, chart_data)
        insights = self._insights(zh, metrics, chart_data, timeline_insights)
        risk_notes = self._risk_notes(zh, risk, quality_issues)
        return {
            "language": "zh-CN" if zh else "en-US",
            "summary": self._summary(zh, metrics),
            "metrics": metrics,
            "insights": insights,
            "timeline_insights": timeline_insights,
            "risk_notes": risk_notes,
        }

    def _metrics(self, series: list[dict[str, Any]], impact: ImpactMetrics) -> dict[str, Any]:
        baseline_peak = self._peak(series, "baseline_import_kw")
        after_peak = self._peak(series, "after_import_kw")
        min_soc = self._minimum(series, "soc")
        terminal_soc = self._last_number(series, "soc")
        high_price_effect = self._high_price_import_change(series)

        baseline_peak_kw = self._first_number(impact.baseline_peak_kw, baseline_peak.get("value"))
        after_peak_kw = self._first_number(impact.mpc_peak_kw, after_peak.get("value"))
        reduction_kw = self._first_number(impact.peak_reduction_kw, self._diff(baseline_peak_kw, after_peak_kw))
        reduction_pct = self._first_number(
            impact.peak_reduction_pct,
            (reduction_kw / baseline_peak_kw * 100) if baseline_peak_kw and reduction_kw is not None else None,
        )
        min_soc_ratio = self._first_number(impact.min_soc, min_soc.get("value"))
        terminal_soc_ratio = self._first_number(impact.terminal_soc, terminal_soc)

        return {
            "baseline_peak_kw": self._round(baseline_peak_kw),
            "baseline_peak_time": baseline_peak.get("time"),
            "after_peak_kw": self._round(after_peak_kw),
            "after_peak_time": after_peak.get("time"),
            "peak_reduction_kw": self._round(reduction_kw),
            "peak_reduction_pct": self._round(reduction_pct, 2),
            "min_soc_pct": self._round(self._ratio_to_pct(min_soc_ratio), 1),
            "min_soc_time": min_soc.get("time"),
            "terminal_soc_pct": self._round(self._ratio_to_pct(terminal_soc_ratio), 1),
            "high_price_import_change_kw": self._round(high_price_effect),
        }

    def _insights(
        self,
        zh: bool,
        metrics: dict[str, Any],
        chart_data: dict[str, Any],
        timeline_insights: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        insights: list[str] = []
        baseline_peak = metrics.get("baseline_peak_kw")
        after_peak = metrics.get("after_peak_kw")
        reduction = metrics.get("peak_reduction_kw")
        reduction_pct = metrics.get("peak_reduction_pct")
        min_soc = metrics.get("min_soc_pct")
        terminal_soc = metrics.get("terminal_soc_pct")
        high_price_change = metrics.get("high_price_import_change_kw")
        cap = self._number(chart_data.get("grid_import_cap_kw"))

        if baseline_peak is not None and after_peak is not None:
            if zh:
                insights.append(
                    f"\u914d\u7f6e\u540e\u8d2d\u7535\u5cf0\u503c\u9884\u8ba1\u4ece {baseline_peak:.2f} kW "
                    f"\u8c03\u6574\u5230 {after_peak:.2f} kW\uff0c\u524a\u5cf0\u7ea6 {self._display_number(reduction)} kW"
                    + (f"\uff08{reduction_pct:.1f}%\uff09" if reduction_pct is not None else "")
                    + "\u3002"
                )
            else:
                insights.append(
                    f"Grid import peak is expected to move from {baseline_peak:.2f} kW to {after_peak:.2f} kW, reducing about {self._display_number(reduction)} kW"
                    + (f" ({reduction_pct:.1f}%)" if reduction_pct is not None else "")
                    + "."
                )
        if high_price_change is not None:
            if high_price_change < -0.01:
                insights.append(
                    f"\u9ad8\u7535\u4ef7\u65f6\u6bb5\u914d\u7f6e\u540e\u8d2d\u7535\u5e73\u5747\u4e0b\u964d\u7ea6 {abs(high_price_change):.2f} kW\uff0c"
                    "\u8bf4\u660e\u7b56\u7565\u5728\u8d35\u7535\u65f6\u6bb5\u4e3b\u52a8\u51cf\u5c11\u8d2d\u7535\u3002"
                    if zh
                    else f"During higher-price periods, after-strategy import drops by about {abs(high_price_change):.2f} kW on average."
                )
            elif high_price_change > 0.01:
                insights.append(
                    f"\u9ad8\u7535\u4ef7\u65f6\u6bb5\u914d\u7f6e\u540e\u8d2d\u7535\u5e73\u5747\u589e\u52a0\u7ea6 {high_price_change:.2f} kW\uff0c"
                    "\u9700\u7ed3\u5408 SoC \u548c\u524a\u5cf0\u7ea6\u675f\u5224\u65ad\u662f\u5426\u53ef\u63a5\u53d7\u3002"
                    if zh
                    else f"During higher-price periods, after-strategy import rises by about {high_price_change:.2f} kW on average; review this against SoC and peak constraints."
                )
        if min_soc is not None or terminal_soc is not None:
            insights.append(
                f"SoC \u6700\u4f4e\u7ea6 {self._display_number(min_soc)}%\uff0c\u7a97\u53e3\u672b\u7aef\u7ea6 {self._display_number(terminal_soc)}%\uff0c"
                "\u53ef\u7528\u4e8e\u5224\u65ad\u7535\u6c60\u5b89\u5168\u4f59\u91cf\u3002"
                if zh
                else f"Minimum SoC is about {self._display_number(min_soc)}%; terminal SoC is about {self._display_number(terminal_soc)}%, which helps review battery reserve."
            )
        if cap is not None and after_peak is not None:
            margin = cap - after_peak
            if margin >= 0:
                insights.append(
                    f"\u914d\u7f6e\u540e\u8d2d\u7535\u5cf0\u503c\u4f4e\u4e8e\u8d2d\u7535\u4e0a\u9650\u7ea6 {margin:.2f} kW\uff0c"
                    "\u8d8b\u52bf\u7ebf\u6ca1\u6709\u89e6\u78b0\u786c\u4e0a\u9650\u3002"
                    if zh
                    else f"After-strategy peak stays about {margin:.2f} kW below the import cap."
                )
            else:
                insights.append(
                    f"\u914d\u7f6e\u540e\u8d2d\u7535\u5cf0\u503c\u4ecd\u9ad8\u4e8e\u8d2d\u7535\u4e0a\u9650\u7ea6 {abs(margin):.2f} kW\uff0c"
                    "\u9700\u8981\u590d\u6838\u529f\u7387\u7ea6\u675f\u6216\u8f93\u5165\u6570\u636e\u3002"
                    if zh
                    else f"After-strategy peak is still about {abs(margin):.2f} kW above the import cap; review constraints or inputs."
                )
        detailed = [
            str(item.get("text"))
            for item in timeline_insights or []
            if isinstance(item, dict) and item.get("text")
        ]
        return (detailed[:5] + insights)[:8]

    @classmethod
    def _timeline_insights(
        cls,
        zh: bool,
        series: list[dict[str, Any]],
        strategy: dict[str, Any],
        strategy_bundle: dict[str, Any],
        chart_data: dict[str, Any],
    ) -> list[dict[str, Any]]:
        normalized_series = cls._normalized_series(series)
        slots = cls._strategy_slots(strategy, strategy_bundle)
        insights: list[dict[str, Any]] = []
        for slot in slots:
            points = cls._points_for_slot(normalized_series, slot)
            if not points:
                continue
            insight = cls._slot_insight(zh, slot, points, normalized_series, chart_data)
            if insight:
                insights.append(insight)
        if not insights:
            event_insight = cls._largest_curve_event(zh, normalized_series, chart_data)
            if event_insight:
                insights.append(event_insight)
        return insights[:6]

    @classmethod
    def _strategy_slots(cls, strategy: dict[str, Any], strategy_bundle: dict[str, Any]) -> list[dict[str, Any]]:
        slots: list[dict[str, Any]] = []
        groups = strategy_bundle.get("groups") if isinstance(strategy_bundle.get("groups"), list) else []
        for group in groups:
            if not isinstance(group, dict):
                continue
            mode = str(group.get("mode") or "")
            group_strategy = group.get("strategy") if isinstance(group.get("strategy"), dict) else {}
            for slot in group_strategy.get("time_slots", []) if isinstance(group_strategy.get("time_slots"), list) else []:
                if isinstance(slot, dict):
                    slots.append({**slot, "mode": mode or slot.get("mode"), "group_title": group.get("title")})
        if slots:
            return slots
        mode_strategies = strategy.get("mode_strategies") if isinstance(strategy.get("mode_strategies"), dict) else {}
        for mode, mode_strategy in mode_strategies.items():
            if not isinstance(mode_strategy, dict):
                continue
            for slot in mode_strategy.get("time_slots", []) if isinstance(mode_strategy.get("time_slots"), list) else []:
                if isinstance(slot, dict):
                    slots.append({**slot, "mode": mode})
        if slots:
            return slots
        for slot in strategy.get("time_slots", []) if isinstance(strategy.get("time_slots"), list) else []:
            if isinstance(slot, dict):
                slots.append({**slot, "mode": strategy.get("mode")})
        return slots

    @classmethod
    def _normalized_series(cls, series: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized = []
        for point in series:
            time = cls._parse_time(point.get("time"))
            normalized.append(
                {
                    **point,
                    "_dt": time,
                    "_minute": time.hour * 60 + time.minute if time else None,
                    "_day": ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[time.weekday()] if time else None,
                    "load_kw": cls._number(point.get("load_kw")),
                    "pv_kw": cls._number(point.get("pv_kw")),
                    "baseline_import_kw": cls._number(point.get("baseline_import_kw")),
                    "after_import_kw": cls._number(point.get("after_import_kw")),
                    "soc": cls._number(point.get("soc")),
                    "price_buy": cls._number(point.get("price_buy")),
                    "price_sell": cls._number(point.get("price_sell")),
                }
            )
        return normalized

    @classmethod
    def _points_for_slot(cls, series: list[dict[str, Any]], slot: dict[str, Any]) -> list[dict[str, Any]]:
        start = cls._time_to_minutes(slot.get("start"))
        end = cls._time_to_minutes(slot.get("end"))
        days = {str(day).lower() for day in slot.get("days", []) if day}
        if start is None or end is None:
            return []
        if start == end:
            end = start + 15
        points = []
        for point in series:
            minute = point.get("_minute")
            if minute is None:
                continue
            if days and point.get("_day") not in days:
                continue
            in_range = start <= minute < end if start <= end else minute >= start or minute < end
            if in_range:
                points.append(point)
        return points

    @classmethod
    def _slot_insight(
        cls,
        zh: bool,
        slot: dict[str, Any],
        points: list[dict[str, Any]],
        series: list[dict[str, Any]],
        chart_data: dict[str, Any],
    ) -> dict[str, Any] | None:
        before_values = [point["baseline_import_kw"] for point in points if point["baseline_import_kw"] is not None]
        after_values = [point["after_import_kw"] for point in points if point["after_import_kw"] is not None]
        if not before_values and not after_values:
            return None
        avg_before = cls._avg(before_values)
        avg_after = cls._avg(after_values)
        peak_before = max(before_values) if before_values else None
        peak_after = max(after_values) if after_values else None
        avg_delta = cls._diff(avg_before, avg_after)
        peak_delta = cls._diff(peak_before, peak_after)
        start_soc = cls._first_number(points[0].get("soc")) if points else None
        end_soc = cls._last_value(points, "soc")
        soc_delta_pct = cls._ratio_to_pct(end_soc - start_soc) if start_soc is not None and end_soc is not None else None
        avg_price = cls._avg([point["price_buy"] for point in points if point["price_buy"] is not None])
        price_label = cls._price_label(zh, avg_price, series)
        trigger = cls._slot_trigger(zh, slot, points)
        effect = cls._slot_effect_text(zh, slot, avg_delta, peak_delta, soc_delta_pct)
        details = cls._slot_details(zh, slot, points, avg_before, avg_after, peak_before, peak_after, start_soc, end_soc, avg_price)
        display_start, display_end = cls._slot_time_labels(slot)
        window = f"{display_start}-{display_end}"
        text = (
            f"{window}：由于{trigger}，图中 Before/After 购电曲线出现{effect}"
            f"{price_label}。"
            if zh
            else f"{window}: because {trigger}, the Before/After import curves show {effect}"
            f"{price_label}."
        )
        return {
            "start": display_start,
            "end": display_end,
            "mode": slot.get("mode"),
            "operation": slot.get("operation"),
            "control_target": slot.get("control_target"),
            "avg_before_import_kw": cls._round(avg_before),
            "avg_after_import_kw": cls._round(avg_after),
            "avg_import_reduction_kw": cls._round(avg_delta),
            "peak_import_reduction_kw": cls._round(peak_delta),
            "soc_change_pct": cls._round(soc_delta_pct, 1),
            "avg_price_buy": cls._round(avg_price, 3),
            "text": text,
            "details": details,
        }

    @classmethod
    def _slot_details(
        cls,
        zh: bool,
        slot: dict[str, Any],
        points: list[dict[str, Any]],
        avg_before: float | None,
        avg_after: float | None,
        peak_before: float | None,
        peak_after: float | None,
        start_soc: float | None,
        end_soc: float | None,
        avg_price: float | None,
    ) -> list[str]:
        if not points:
            return []
        start_point = points[0]
        peak_point = max(points, key=lambda point: (point.get("baseline_import_kw") or 0) - (point.get("after_import_kw") or 0))
        end_point = points[-1]
        start_time = cls._time_label(start_point.get("time"))
        peak_time = cls._time_label(peak_point.get("time"))
        end_time = cls._time_label(end_point.get("time"))
        start_before = cls._number(start_point.get("baseline_import_kw"))
        start_after = cls._number(start_point.get("after_import_kw"))
        start_load = cls._number(start_point.get("load_kw"))
        start_pv = cls._number(start_point.get("pv_kw"))
        peak_before_value = cls._number(peak_point.get("baseline_import_kw"))
        peak_after_value = cls._number(peak_point.get("after_import_kw"))
        peak_load = cls._number(peak_point.get("load_kw"))
        peak_pv = cls._number(peak_point.get("pv_kw"))
        end_after = cls._number(end_point.get("after_import_kw"))
        end_before = cls._number(end_point.get("baseline_import_kw"))
        avg_delta = cls._diff(avg_before, avg_after)
        peak_delta = cls._diff(peak_before, peak_after)
        point_delta = cls._diff(peak_before_value, peak_after_value)
        soc_delta_pct = cls._ratio_to_pct(end_soc - start_soc) if start_soc is not None and end_soc is not None else None
        operation = str(slot.get("operation") or "").lower()
        mode = str(slot.get("mode") or "").lower()
        target = str(slot.get("control_target") or "")

        def fmt(value: Any, digits: int = 2) -> str:
            number = cls._number(value)
            return "--" if number is None else f"{number:.{digits}f}"

        def pct(value: Any) -> str:
            number = cls._ratio_to_pct(value)
            return "--" if number is None else f"{number:.1f}%"

        def signed_kw(value: Any) -> str:
            number = cls._number(value)
            if number is None:
                return "--"
            direction = "下降" if number >= 0 else "增加"
            en_direction = "drops" if number >= 0 else "rises"
            return (
                f"{direction}约 {abs(number):.2f} kW"
                if zh
                else f"{en_direction} by about {abs(number):.2f} kW"
            )

        if operation == "charge":
            action_zh = "该窗口是充电/储能动作，After 购电可能高于 Before，这是为了提前抬高 SoC 或吸收可用电量。"
            action_en = "This window is a charging/storage action, so After import may sit above Before while SOC is lifted or usable energy is stored."
        elif operation == "discharge" and "Sell-to-Grid" in target:
            action_zh = "该窗口是放电并关注上网功率，重点看可用电量是否转化为上网或减少购电。"
            action_en = "This window discharges with export power in focus, so the key check is whether usable energy turns into export or lower import."
        elif operation == "discharge":
            action_zh = "该窗口是放电动作，After 曲线低于 Before 且 SoC 同步下降时，说明电池正在替代电网购电。"
            action_en = "This window is a discharge action; when After stays below Before and SOC falls, the battery is replacing grid import."
        elif mode == "balanced":
            action_zh = "该窗口属于自发自用控制，重点看 PV、负荷和 SoC 是否共同推动本地消纳。"
            action_en = "This window belongs to self-consumption control, so the key check is how PV, load, and SOC support local use."
        else:
            action_zh = "该窗口的曲线变化需要结合策略动作、负荷、PV 和 SoC 一起判断。"
            action_en = "This window should be judged by reading the strategy action together with load, PV, and SOC."

        if zh:
            details = [
                f"窗口平均：Before 约 {fmt(avg_before)} kW，After 约 {fmt(avg_after)} kW，平均购电{signed_kw(avg_delta)}；局部峰值{signed_kw(peak_delta)}。",
                f"起点 {start_time}：Before 约 {fmt(start_before)} kW，After 约 {fmt(start_after)} kW，负荷 {fmt(start_load)} kW，PV {fmt(start_pv)} kW。",
                f"最明显的调节点在 {peak_time}：Before 约 {fmt(peak_before_value)} kW，After 约 {fmt(peak_after_value)} kW，单点购电{signed_kw(point_delta)}；当时负荷 {fmt(peak_load)} kW，PV {fmt(peak_pv)} kW。",
                f"窗口末端 {end_time}：Before 约 {fmt(end_before)} kW，After 约 {fmt(end_after)} kW，SoC 从 {pct(start_soc)} 变化到 {pct(end_soc)}，累计变化约 {fmt(soc_delta_pct, 1)}%。",
                action_zh,
            ]
            if avg_price is not None:
                details.append(f"平均电价约 {avg_price:.3f}，说明该窗口的调节是在{('高价段' if avg_price >= 0.66 else '低价段' if avg_price <= 0.34 else '中价段')}完成的。")
        else:
            details = [
                f"Window average: Before is about {fmt(avg_before)} kW, After is about {fmt(avg_after)} kW, so average import {signed_kw(avg_delta)}; local peak {signed_kw(peak_delta)}.",
                f"Start {start_time}: Before is about {fmt(start_before)} kW, After is about {fmt(start_after)} kW, load {fmt(start_load)} kW, PV {fmt(start_pv)} kW.",
                f"The clearest adjustment point is {peak_time}: Before is about {fmt(peak_before_value)} kW, After is about {fmt(peak_after_value)} kW, so single-point import {signed_kw(point_delta)}; load is {fmt(peak_load)} kW and PV is {fmt(peak_pv)} kW.",
                f"At the end of the window {end_time}: Before is about {fmt(end_before)} kW, After is about {fmt(end_after)} kW, and SOC moves from {pct(start_soc)} to {pct(end_soc)}, a net change of about {fmt(soc_delta_pct, 1)}%.",
                action_en,
            ]
            if avg_price is not None:
                band = "high-price" if avg_price >= 0.66 else "low-price" if avg_price <= 0.34 else "mid-price"
                details.append(f"Average buy price is about {avg_price:.3f}, so this window is being shaped in a {band} segment.")
        return details

    @classmethod
    def _slot_trigger(cls, zh: bool, slot: dict[str, Any], points: list[dict[str, Any]]) -> str:
        operation = str(slot.get("operation") or "").lower()
        mode = str(slot.get("mode") or "").lower()
        target = str(slot.get("control_target") or slot.get("global_power_control_target") or "")
        max_power = cls._number(slot.get("max_power_kw"))
        soc_limit = cls._number(slot.get("soc_limit_pct"))
        pv_surplus = max(
            ((point["pv_kw"] or 0.0) - (point["load_kw"] or 0.0) for point in points if point.get("pv_kw") is not None and point.get("load_kw") is not None),
            default=0.0,
        )
        power_text = f"{max_power:.2f} kW" if max_power is not None else "-- kW"
        soc_text = f"{soc_limit:.1f}%" if soc_limit is not None else "--%"
        if mode == "balanced":
            if "Sell-to-Grid" in target:
                return (
                    f"自发自用模式启用上网功率目标，最大功率约 {power_text}，并用 SoC 下限 {soc_text} 保护电池"
                    if zh
                    else f"self-consumption mode uses the Sell-to-Grid target, max power about {power_text}, with SOC limit {soc_text}"
                )
            if pv_surplus > 0:
                return (
                    f"自发自用模式在 PV 富余窗口启用，优先把光伏留在本地消纳"
                    if zh
                    else "self-consumption is enabled during a PV-surplus window to keep PV energy on site"
                )
            return (
                f"自发自用模式启用，最大功率约 {power_text}，并按页面的充电限制运行"
                if zh
                else f"self-consumption mode is enabled with max power about {power_text} and page-level charging limits"
            )
        if operation == "charge":
            return (
                f"削峰填谷策略在准备窗口充电，最大功率约 {power_text}，把 SoC 提前抬高到可用区间"
                if zh
                else f"the peak-shaving strategy charges in a preparation window at about {power_text} max power to raise SOC"
            )
        if "Sell-to-Grid" in target:
            return (
                f"策略选择放电并以 Sell-to-Grid Power 为控制目标，尝试把可用电量转为上网收益"
                if zh
                else "the strategy discharges with Sell-to-Grid Power as the control target to convert stored energy into export revenue"
            )
        return (
            f"削峰填谷策略在高负荷或高电价窗口放电，目标功率约 {cls._display_number(slot.get('target_power_kw'))} kW"
            if zh
            else f"the peak-shaving strategy discharges during a high-load or high-price window, target power about {cls._display_number(slot.get('target_power_kw'))} kW"
        )

    @classmethod
    def _slot_effect_text(
        cls,
        zh: bool,
        slot: dict[str, Any],
        avg_delta: float | None,
        peak_delta: float | None,
        soc_delta_pct: float | None,
    ) -> str:
        operation = str(slot.get("operation") or "").lower()
        pieces = []
        if avg_delta is not None:
            if avg_delta > 0.05:
                pieces.append(
                    f"平均购电下降约 {avg_delta:.2f} kW"
                    if zh
                    else f"an average import reduction of about {avg_delta:.2f} kW"
                )
            elif avg_delta < -0.05:
                pieces.append(
                    f"平均购电增加约 {abs(avg_delta):.2f} kW"
                    if zh
                    else f"an average import increase of about {abs(avg_delta):.2f} kW"
                )
        if peak_delta is not None and peak_delta > 0.05:
            pieces.append(
                f"局部峰值被压低约 {peak_delta:.2f} kW"
                if zh
                else f"local peak reduction of about {peak_delta:.2f} kW"
            )
        if soc_delta_pct is not None and abs(soc_delta_pct) > 0.1:
            direction = "下降" if soc_delta_pct < 0 else "上升"
            en_direction = "falls" if soc_delta_pct < 0 else "rises"
            pieces.append(
                f"SoC {direction}约 {abs(soc_delta_pct):.1f}%"
                if zh
                else f"SoC {en_direction} by about {abs(soc_delta_pct):.1f}%"
            )
        if pieces:
            return "，".join(pieces) if zh else ", ".join(pieces)
        if operation == "charge":
            return "购电曲线变化较小，主要效果体现在 SoC 准备" if zh else "limited import movement, with the main effect appearing in SOC preparation"
        return "曲线变化较小，说明该窗口受负荷、PV 或功率约束限制" if zh else "limited curve movement, suggesting load, PV, or power constraints limit this window"

    @classmethod
    def _largest_curve_event(cls, zh: bool, series: list[dict[str, Any]], chart_data: dict[str, Any]) -> dict[str, Any] | None:
        best = None
        for point in series:
            before = point.get("baseline_import_kw")
            after = point.get("after_import_kw")
            if before is None or after is None:
                continue
            delta = before - after
            if best is None or abs(delta) > abs(best["delta"]):
                best = {"point": point, "delta": delta}
        if not best:
            return None
        point = best["point"]
        time_text = cls._time_label(point.get("time"))
        delta = best["delta"]
        soc = cls._ratio_to_pct(point.get("soc"))
        text = (
            f"{time_text} 附近 Before/After 曲线差异最大，购电{'下降' if delta >= 0 else '增加'}约 {abs(delta):.2f} kW；"
            f"当时 SoC 约 {cls._display_number(soc)}%，可用于判断策略动作是否符合电池余量。"
            if zh
            else f"Around {time_text}, the Before/After curves differ the most: import {'drops' if delta >= 0 else 'rises'} by about {abs(delta):.2f} kW; "
            f"SOC is about {cls._display_number(soc)}%, useful for checking the action against battery reserve."
        )
        before = cls._number(point.get("baseline_import_kw"))
        after = cls._number(point.get("after_import_kw"))
        load = cls._number(point.get("load_kw"))
        pv = cls._number(point.get("pv_kw"))
        price = cls._number(point.get("price_buy"))
        details = (
            [
                f"该节点 Before 约 {cls._display_number(before)} kW，After 约 {cls._display_number(after)} kW，是全图最明显的曲线差异点。",
                f"当时负荷约 {cls._display_number(load)} kW，PV 约 {cls._display_number(pv)} kW，SoC 约 {cls._display_number(soc)}%。",
                f"电价约 {cls._display_number(price)}，可结合该节点判断策略是否在合适的价格段动作。",
            ]
            if zh
            else [
                f"At this point, Before is about {cls._display_number(before)} kW and After is about {cls._display_number(after)} kW, making it the clearest curve difference.",
                f"Load is about {cls._display_number(load)} kW, PV is about {cls._display_number(pv)} kW, and SOC is about {cls._display_number(soc)}%.",
                f"Price is about {cls._display_number(price)}, which helps check whether the action occurs in the right price segment.",
            ]
        )
        return {"start": time_text, "avg_import_reduction_kw": cls._round(delta), "text": text, "details": details}

    @classmethod
    def _price_label(cls, zh: bool, avg_price: float | None, series: list[dict[str, Any]]) -> str:
        if avg_price is None:
            return ""
        prices = [point.get("price_buy") for point in series if point.get("price_buy") is not None]
        if not prices:
            return ""
        low = min(prices)
        high = max(prices)
        if high <= low:
            return f"；该窗口电价约 {avg_price:.3f}" if zh else f"; price is about {avg_price:.3f}"
        ratio = (avg_price - low) / (high - low)
        if ratio >= 0.66:
            return f"；该窗口处于较高电价段，策略减少购电的收益更明显" if zh else "; this is a higher-price window, so import reduction has stronger cost value"
        if ratio <= 0.34:
            return f"；该窗口处于低电价段，更适合为后续削峰或保留电量做准备" if zh else "; this is a lower-price window, better suited for preparation before later peaks"
        return f"；该窗口电价处于中间水平，主要看负荷、PV 和 SoC 约束" if zh else "; price is mid-range, so load, PV, and SOC constraints drive the result"

    def _risk_notes(self, zh: bool, risk: RiskSummary, quality_issues: list[dict[str, Any]]) -> list[str]:
        notes: list[str] = []
        seen: set[str] = set()
        for issue in quality_issues:
            text = str(issue.get("user_impact") or issue.get("message") or "").strip()
            key = " ".join(text.lower().split())
            if text and key not in seen:
                notes.append(text)
                seen.add(key)
            if len(notes) >= 2:
                break
        if not notes and risk.level != "low":
            notes.append(
                "\u5f53\u524d\u56fe\u8868\u4e3a\u8bd5\u7b97\u8d8b\u52bf\uff0c\u9700\u7ed3\u5408\u6570\u636e\u8d28\u91cf\u548c\u73b0\u573a\u72b6\u6001\u590d\u6838\u540e\u518d\u5e94\u7528\u3002"
                if zh
                else "This chart is a trial trend; review data quality and site state before applying."
            )
        return notes[:3]

    @staticmethod
    def _summary(zh: bool, metrics: dict[str, Any]) -> str:
        reduction = metrics.get("peak_reduction_kw")
        min_soc = metrics.get("min_soc_pct")
        if zh:
            parts = []
            if reduction is not None:
                parts.append(f"\u914d\u7f6e\u540e\u8d2d\u7535\u5cf0\u503c\u9884\u8ba1\u4e0b\u964d\u7ea6 {reduction:.2f} kW")
            if min_soc is not None:
                parts.append(f"SoC \u6700\u4f4e\u7ea6 {min_soc:.1f}%")
            return "\uff0c".join(parts) + "\u3002" if parts else "\u914d\u7f6e\u540e\u8d8b\u52bf\u56fe\u5df2\u751f\u6210\uff0c\u53ef\u7528\u4e8e\u590d\u6838\u8d2d\u7535\u3001SoC \u548c\u7535\u4ef7\u54cd\u5e94\u3002"
        parts = []
        if reduction is not None:
            parts.append(f"after-strategy peak import changes by about {reduction:.2f} kW")
        if min_soc is not None:
            parts.append(f"minimum SoC is about {min_soc:.1f}%")
        return "; ".join(parts).capitalize() + "." if parts else "Configured trend is available for reviewing import, SoC, and price response."

    @staticmethod
    def _peak(series: list[dict[str, Any]], key: str) -> dict[str, Any]:
        best: dict[str, Any] = {}
        for point in series:
            value = ChartAnalysisBuilder._number(point.get(key))
            if value is None:
                continue
            if not best or value > best["value"]:
                best = {"value": value, "time": point.get("time")}
        return best

    @staticmethod
    def _minimum(series: list[dict[str, Any]], key: str) -> dict[str, Any]:
        best: dict[str, Any] = {}
        for point in series:
            value = ChartAnalysisBuilder._number(point.get(key))
            if value is None:
                continue
            if not best or value < best["value"]:
                best = {"value": value, "time": point.get("time")}
        return best

    @staticmethod
    def _last_number(series: list[dict[str, Any]], key: str) -> float | None:
        for point in reversed(series):
            value = ChartAnalysisBuilder._number(point.get(key))
            if value is not None:
                return value
        return None

    @staticmethod
    def _last_value(series: list[dict[str, Any]], key: str) -> float | None:
        for point in reversed(series):
            value = point.get(key)
            if value is not None:
                return value
        return None

    @staticmethod
    def _high_price_import_change(series: list[dict[str, Any]]) -> float | None:
        prices = [ChartAnalysisBuilder._number(item.get("price_buy")) for item in series]
        clean_prices = [price for price in prices if price is not None]
        if not clean_prices:
            return None
        threshold = sorted(clean_prices)[max(0, int((len(clean_prices) - 1) * 0.75))]
        changes: list[float] = []
        for point in series:
            price = ChartAnalysisBuilder._number(point.get("price_buy"))
            before = ChartAnalysisBuilder._number(point.get("baseline_import_kw"))
            after = ChartAnalysisBuilder._number(point.get("after_import_kw"))
            if price is None or before is None or after is None or price < threshold:
                continue
            changes.append(after - before)
        if not changes:
            return None
        return sum(changes) / len(changes)

    @staticmethod
    def _number(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed == parsed else None

    @staticmethod
    def _first_number(*values: Any) -> float | None:
        for value in values:
            parsed = ChartAnalysisBuilder._number(value)
            if parsed is not None:
                return parsed
        return None

    @staticmethod
    def _diff(before: float | None, after: float | None) -> float | None:
        if before is None or after is None:
            return None
        return before - after

    @staticmethod
    def _avg(values: list[float]) -> float | None:
        clean = [value for value in values if value is not None]
        return sum(clean) / len(clean) if clean else None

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
        except (TypeError, ValueError):
            return None

    @classmethod
    def _slot_time_labels(cls, slot: dict[str, Any]) -> tuple[str, str]:
        start_text = str(slot.get("start") or "--").strip()[:5]
        end_text = str(slot.get("end") or "--").strip()[:5]
        start = cls._time_to_minutes(start_text)
        end = cls._time_to_minutes(end_text)
        if start is not None and end is not None and start == end:
            end_text = cls._format_minutes(start + 15)
        return start_text, end_text

    @staticmethod
    def _format_minutes(value: int) -> str:
        total = value % (24 * 60)
        return f"{total // 60:02d}:{total % 60:02d}"

    @staticmethod
    def _time_label(value: Any) -> str:
        parsed = ChartAnalysisBuilder._parse_time(value)
        if parsed is not None:
            return parsed.strftime("%H:%M")
        return str(value or "--")[:5]

    @staticmethod
    def _ratio_to_pct(value: float | None) -> float | None:
        if value is None:
            return None
        return value * 100 if value <= 1 else value

    @staticmethod
    def _round(value: float | None, digits: int = 2) -> float | None:
        return round(value, digits) if value is not None else None

    @staticmethod
    def _display_number(value: Any) -> str:
        number = ChartAnalysisBuilder._number(value)
        return "--" if number is None else f"{number:.2f}"
