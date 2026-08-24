from __future__ import annotations

from typing import Any

from .language_service import is_chinese


class IntentReviewBuilder:
    """Build one source of truth for the intent confirmation card and details."""

    TARGET_TERMINAL_SOC_REFERENCE = 0.6

    def build(
        self,
        *,
        language: str,
        proposal_intent: dict[str, Any] | None,
        intent_precheck: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not proposal_intent:
            return []

        zh = is_chinese(language)
        intent = proposal_intent or {}
        precheck = intent_precheck or {}
        indicator_map = precheck.get("indicator_map") if isinstance(precheck.get("indicator_map"), dict) else {}
        items = [
            self._item(
                field="mode",
                label="优化目标" if zh else "Objective",
                value=intent.get("mode") or "balanced",
                display_value=self._mode_label(intent.get("mode"), zh),
                value_type="confirmed_value",
                source="user_objective",
                why=self._mode_why(intent.get("mode"), zh),
                effect=(
                    "MPC 会按这个目标决定电价、负荷、PV 和电池约束的优先级。"
                    if zh
                    else "MPC uses this objective to prioritize tariff, load, PV, and battery constraints."
                ),
            ),
            self._item(
                field="mode_combination",
                label="模式组合" if zh else "Mode combination",
                value=precheck.get("mode_combination") or intent.get("allowed_modes") or [],
                display_value=str(precheck.get("mode_combination") or self._allowed_modes_label(intent, zh)),
                value_type="recommended_direction",
                source="forecast_precheck",
                why=(
                    "结合用户目标和未来 24h 预测后，先给出模式主次关系，避免直接进入单一模式。"
                    if zh
                    else "This combines the user goal with the next-24-hour forecast before committing to one operating mode."
                ),
                effect=precheck.get("mode_guidance")
                or (
                    "后续试算会按这个模式组合生成可确认方案。"
                    if zh
                    else "The proposal trial will generate a confirmable strategy from this mode combination."
                ),
            ),
            self._item(
                field="control_window",
                label="控制窗口" if zh else "Control window",
                value=intent.get("control_window"),
                display_value=self._window_label(intent, zh),
                value_type="confirmed_value",
                source=self._window_source(intent),
                why=self._window_why(intent, zh),
                effect=(
                    "该窗口会限定未来预测和 MPC 试算覆盖的时间范围。"
                    if zh
                    else "This window bounds the forecast horizon and MPC trial."
                ),
            ),
            self._item(
                field="weather_impact",
                label="天气影响" if zh else "Weather impact",
                value=precheck.get("weather_impact"),
                display_value=str(precheck.get("weather_impact") or ("暂无明显天气风险" if zh else "No clear weather risk")),
                value_type="forecast_assessment",
                source="forecast_precheck",
                why=(
                    "天气会影响 PV 出力不确定性、备用需求和风险窗口。"
                    if zh
                    else "Weather affects PV uncertainty, reserve needs, and risk windows."
                ),
                effect=(
                    "如果天气风险升高，后续建议会提高备用 SOC 或收紧放电。"
                    if zh
                    else "If weather risk rises, later recommendations raise reserve SOC or tighten discharging."
                ),
            ),
        ]
        items.extend(self._power_cap_items(zh, intent, indicator_map))
        items.extend([
            self._target_soc_item(zh, intent, indicator_map),
            self._range_or_value_item(
                zh=zh,
                field="reserve_minimum_pct",
                label="最低备用 SOC" if zh else "Minimum reserve SOC",
                intent=intent,
                indicator_map=indicator_map,
                source_when_missing="proposal_calculation",
                missing_display="下一步试算生成" if zh else "Generated in next trial",
                why=(
                    "备用 SOC 是安全边界，用来防止策略为了短期收益把电池放得过低。"
                    if zh
                    else "Reserve SOC is the safety boundary that prevents short-term savings from draining the battery too far."
                ),
                effect=(
                    "后续 MPC 试算会在该边界内寻找收益、削峰和风险之间的平衡。"
                    if zh
                    else "The MPC trial balances savings, peak control, and risk inside this boundary."
                ),
            ),
            self._range_or_value_item(
                zh=zh,
                field="maximum_discharge_pct",
                label="最大放电比例" if zh else "Maximum discharge",
                intent=intent,
                indicator_map=indicator_map,
                source_when_missing="proposal_calculation",
                missing_display="下一步试算生成" if zh else "Generated in next trial",
                why=(
                    "最大放电比例控制策略激进程度，避免高价窗口一次性放电过深。"
                    if zh
                    else "Maximum discharge controls dispatch aggressiveness and avoids draining too deeply in high-price windows."
                ),
                effect=(
                    "后续方案会在收益和备用能力之间限制放电深度。"
                    if zh
                    else "The later proposal limits discharge depth while balancing savings and reserve capability."
                ),
            ),
            self._item(
                field="reason",
                label="判断原因" if zh else "Reason",
                value=precheck.get("reason"),
                display_value=str(precheck.get("reason") or ("基于用户目标和未来 24h 预测综合判断。" if zh else "Based on the user goal and next-24-hour forecast.")),
                value_type="reason",
                source="forecast_precheck",
                why=(
                    "这是当前预审方向的总依据。"
                    if zh
                    else "This is the overall basis for the current precheck direction."
                ),
                effect=(
                    "用户确认后才会进入正式 MPC 试算。"
                    if zh
                    else "The formal MPC trial starts only after user confirmation."
                ),
            ),
        ])
        return items

    def _power_cap_items(
        self,
        zh: bool,
        intent: dict[str, Any],
        indicator_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        definitions = [
            (
                "grid_import_cap_kw",
                "购电功率上限" if zh else "Grid import cap",
                "这个功率上限会限制从电网购电的峰值。" if zh else "This cap limits peak grid import.",
            ),
            (
                "grid_export_cap_kw",
                "上网功率上限" if zh else "Grid export cap",
                "这个功率上限会限制向电网反送的峰值。" if zh else "This cap limits peak grid export.",
            ),
        ]
        for field, label, effect in definitions:
            indicator = indicator_map.get(field) if isinstance(indicator_map, dict) else None
            value = intent.get(field)
            if isinstance(indicator, dict) and indicator.get("recommendation"):
                items.append(
                    self._item(
                        field=field,
                        label=label,
                        value=value,
                        display_value=str(indicator.get("recommendation")),
                        value_type="recommended_range",
                        source="forecast_precheck",
                        why="结合未来 24h 预测给出的功率控制建议。" if zh else "Power-control recommendation from the next-24-hour forecast.",
                        effect=effect,
                    )
                )
                continue
            if value is None:
                continue
            items.append(
                self._item(
                    field=field,
                    label=label,
                    value=value,
                    display_value=f"{self._number(value)} kW",
                    value_type="confirmed_value",
                    source="user_objective",
                    why="用户目标中明确给出了该功率参数。" if zh else "The user explicitly provided this power parameter.",
                    effect=effect,
                    confidence="high",
                )
            )
        return items

    def _target_soc_item(
        self,
        zh: bool,
        intent: dict[str, Any],
        indicator_map: dict[str, Any],
    ) -> dict[str, Any]:
        source = str(intent.get("target_terminal_soc_source") or "")
        value = intent.get("target_terminal_soc")
        if source in {"user_objective", "card_user_override"} and value is not None:
            display = self._ratio_pct(value)
            why = (
                "The user explicitly mentioned ending SOC or target battery level, so this is a confirmation parameter."
                if not zh
                else "The user explicitly mentioned ending SOC or target battery level, so this is a confirmation parameter."
            )
            return self._item(
                field="target_terminal_soc",
                label="Target terminal SOC",
                value=value,
                display_value=display,
                value_type="confirmed_value",
                source=source,
                why=why,
                effect="It constrains battery reserve at the end of the window instead of chasing short-term savings only.",
            )

        indicator = indicator_map.get("target_terminal_soc") if isinstance(indicator_map, dict) else None
        if isinstance(indicator, dict) and indicator.get("recommendation"):
            return self._item(
                field="target_terminal_soc",
                label="Target terminal SOC",
                value=value,
                display_value=str(indicator.get("recommendation")),
                value_type="recommended_range",
                source="forecast_precheck",
                why="This is a precheck range from the next-24-hour tariff, load, PV, and weather forecast, not the current time-slot SOC limit.",
                effect="After confirmation, the next MPC trial calculates the executable value.",
            )

        if value is None:
            value = self.TARGET_TERMINAL_SOC_REFERENCE
            source = "agent_reference_default"
        display = self._ratio_pct(value)
        if source == "user_objective":
            why = "The user explicitly mentioned ending SOC or target battery level, so this is a confirmation parameter."
        else:
            why = "The user did not specify ending SOC, so this uses a reference default and will still be checked in the trial."
            source = source or "agent_reference_default"
        return self._item(
            field="target_terminal_soc",
            label="Target terminal SOC",
            value=value,
            display_value=display,
            value_type="confirmed_value" if source == "user_objective" else "reference_value",
            source=source,
            why=why,
            effect="It constrains battery reserve at the end of the window instead of chasing short-term savings only.",
        )

    def _range_or_value_item(
        self,
        *,
        zh: bool,
        field: str,
        label: str,
        intent: dict[str, Any],
        indicator_map: dict[str, Any],
        source_when_missing: str,
        missing_display: str,
        why: str,
        effect: str,
    ) -> dict[str, Any]:
        indicator = indicator_map.get(field) if isinstance(indicator_map, dict) else None
        if isinstance(indicator, dict) and indicator.get("recommendation"):
            return self._item(
                field=field,
                label=label,
                value=intent.get(field),
                display_value=str(indicator.get("recommendation")),
                value_type="recommended_range",
                source="forecast_precheck",
                why=why,
                effect=effect,
            )
        value = intent.get(field)
        return self._item(
            field=field,
            label=label,
            value=value,
            display_value=self._pct_points(value) if value is not None else missing_display,
            value_type="confirmed_value" if value is not None else "proposal_calculation",
            source="user_objective" if value is not None else source_when_missing,
            why=why,
            effect=effect,
            confidence="high" if value is not None else "medium",
        )

    @staticmethod
    def _item(
        *,
        field: str,
        label: str,
        value: Any,
        display_value: str,
        value_type: str,
        source: str,
        why: str,
        effect: str,
        confidence: str = "medium",
    ) -> dict[str, Any]:
        return {
            "field": field,
            "label": label,
            "value": value,
            "display_value": display_value,
            "value_type": value_type,
            "source": source,
            "why": why,
            "effect": effect,
            "confidence": confidence,
        }

    @staticmethod
    def _mode_label(mode: Any, zh: bool) -> str:
        labels = {
            "profit": ("利润/成本优化优先", "Profit / cost optimization"),
            "peak_shaving": ("削峰优先", "Peak shaving"),
            "lifetime": ("电池保护优先", "Battery protection"),
            "balanced": ("综合平衡", "Balanced"),
            "debug": ("调试模式", "Debug mode"),
        }
        zh_label, en_label = labels.get(str(mode or "balanced"), labels["balanced"])
        return zh_label if zh else en_label

    @staticmethod
    def _mode_why(mode: Any, zh: bool) -> str:
        if zh:
            return {
                "profit": "用户目标偏向利润最大化、省电费或收益优化。",
                "peak_shaving": "用户目标偏向削峰、需量控制或高负荷风险控制。",
                "lifetime": "用户目标偏向电池寿命、健康或保守运行。",
                "debug": "用户明确选择了调试相关操作。",
            }.get(str(mode or "balanced"), "用户目标没有单一指标绝对优先，先采用综合平衡。")
        return {
            "profit": "The user goal prioritizes profit, lower cost, or revenue optimization.",
            "peak_shaving": "The user goal prioritizes peak shaving, demand control, or high-load risk.",
            "lifetime": "The user goal prioritizes battery lifetime, health, or conservative operation.",
            "debug": "The user explicitly selected a debug operation.",
        }.get(str(mode or "balanced"), "No single metric dominates the user goal, so the precheck uses a balanced objective.")

    @staticmethod
    def _allowed_modes_label(intent: dict[str, Any], zh: bool) -> str:
        modes = intent.get("allowed_modes")
        if not isinstance(modes, list) or not modes:
            return "综合模式" if zh else "Balanced mode"
        labels = {
            "peak_shaving": "削峰填谷" if zh else "Peak shaving / valley filling",
            "balanced": "自发自用" if zh else "Self-consumption",
            "debug": "调试" if zh else "Debug",
        }
        return " + ".join(labels.get(str(mode), str(mode)) for mode in modes)

    @staticmethod
    def _window_label(intent: dict[str, Any], zh: bool) -> str:
        minutes = intent.get("horizon_minutes")
        if isinstance(minutes, (int, float)) and minutes > 0:
            hours = round(float(minutes) / 60.0, 1)
            return f"未来 {hours:g}h" if zh else f"Next {hours:g}h"
        window = intent.get("control_window")
        if isinstance(window, dict):
            start = window.get("start") or "00:00"
            end = window.get("end") or "23:59"
            return f"{start}-{end}"
        return "未来 24h" if zh else "Next 24h"

    @staticmethod
    def _window_source(intent: dict[str, Any]) -> str:
        return "user_objective" if str(intent.get("horizon_source") or "") in {"deadline", "range", "duration"} else "default_horizon"

    @staticmethod
    def _window_why(intent: dict[str, Any], zh: bool) -> str:
        source = str(intent.get("horizon_source") or "")
        if source in {"deadline", "range", "duration"}:
            return (
                "用户目标中包含时间、时段或截止时间。"
                if zh
                else "The user goal includes a time window, duration, or deadline."
            )
        return (
            "用户没有指定更窄时段，所以先按未来 24h 做完整预审。"
            if zh
            else "The user did not specify a narrower window, so the precheck uses the next 24 hours."
        )

    @staticmethod
    def _ratio_pct(value: Any) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "--"
        if 0 <= number <= 1:
            number *= 100.0
        return f"{number:.0f}%"

    @staticmethod
    def _pct_points(value: Any) -> str:
        try:
            return f"{float(value):.0f}%"
        except (TypeError, ValueError):
            return "--"

    @staticmethod
    def _number(value: Any) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "--"
        return f"{number:g}"
