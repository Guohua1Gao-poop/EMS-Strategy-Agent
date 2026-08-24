from __future__ import annotations

from typing import Any

from ..schemas import ImpactMetrics, ProposedChange
from Agent.utils.currency import DISPLAY_CURRENCY, require_eur_currency
from .language_service import is_chinese


class ProposalExplanationBuilder:
    RATIONALE_FIELDS = (
        "mode",
        "secondary_focus",
        "grid_import_cap_kw",
        "grid_export_cap_kw",
        "reserve_minimum_pct",
        "maximum_discharge_pct",
        "target_terminal_soc",
        "control_window",
    )

    def build(
        self,
        *,
        language: str,
        currency: str = DISPLAY_CURRENCY,
        confirmed_intent: dict[str, Any],
        proposed_strategy: dict[str, Any],
        changes: list[ProposedChange],
        impact: ImpactMetrics,
        field_sources: dict[str, str],
        quality_issues: list[dict[str, Any]],
    ) -> dict[str, Any]:
        zh = is_chinese(language)
        cost_unit = self._currency(currency)
        return {
            "language": "zh-CN" if zh else "en-US",
            "currency": cost_unit,
            "cost_unit": cost_unit,
            "price_unit": f"{cost_unit}/kWh",
            "summary": self._summary(zh, confirmed_intent, proposed_strategy, impact, cost_unit),
            "parameter_rationales": [
                self._parameter_rationale(zh, change, proposed_strategy, confirmed_intent, field_sources)
                for change in self._rationale_changes(proposed_strategy, changes)
            ],
            "expected_effects": self._expected_effects(zh, impact, cost_unit),
            "tradeoffs": self._tradeoffs(zh, quality_issues, impact),
        }

    def _rationale_changes(
        self,
        proposed_strategy: dict[str, Any],
        changes: list[ProposedChange],
    ) -> list[ProposedChange]:
        by_field = {change.field: change for change in changes}
        result: list[ProposedChange] = []
        for field in self.RATIONALE_FIELDS:
            if field not in proposed_strategy:
                continue
            result.append(
                by_field.get(field)
                or ProposedChange(
                    field=field,
                    current_value=proposed_strategy.get(field),
                    proposed_value=proposed_strategy.get(field),
                    source="recommended_strategy",
                    reason="",
                )
            )
        return result

    def _summary(
        self,
        zh: bool,
        intent: dict[str, Any],
        strategy: dict[str, Any],
        impact: ImpactMetrics,
        cost_unit: str,
    ) -> str:
        mode = str(intent.get("mode") or strategy.get("mode") or "balanced")
        window = self._format_window(strategy.get("control_window"))
        if zh:
            mode_text = {
                "profit": "利润/电费收益最大化",
                "peak_shaving": "削峰",
                "lifetime": "保护电池寿命",
                "balanced": "综合平衡",
            }.get(mode, "综合平衡")
            effect = self._main_effect_zh(impact, cost_unit)
            return f"本方案按已确认的{mode_text}目标生成，控制窗口为 {window}。{effect}"
        mode_text = {
            "profit": "profit/cost optimization",
            "peak_shaving": "peak shaving",
            "lifetime": "battery lifetime protection",
            "balanced": "balanced optimization",
        }.get(mode, "balanced optimization")
        effect = self._main_effect_en(impact, cost_unit)
        return f"This proposal follows the confirmed {mode_text} goal with control window {window}. {effect}"

    def _parameter_rationale(
        self,
        zh: bool,
        change: ProposedChange,
        strategy: dict[str, Any],
        intent: dict[str, Any],
        field_sources: dict[str, str],
    ) -> dict[str, Any]:
        field = change.field
        value = change.proposed_value
        source = self._source_for_field(field, field_sources, change.source)
        if zh:
            why, effect = self._why_effect_zh(field, value, source, strategy, intent)
            label = self._field_label_zh(field)
        else:
            why, effect = self._why_effect_en(field, value, source, strategy, intent)
            label = self._field_label_en(field)
        return {
            "field": field,
            "label": label,
            "value": value,
            "source": source,
            "why": why,
            "effect": effect,
            "confidence": "medium" if "default" in source or "demo" in source else "high",
        }

    def _expected_effects(self, zh: bool, impact: ImpactMetrics, cost_unit: str) -> list[str]:
        effects: list[str] = []
        if impact.baseline_peak_kw is not None and impact.mpc_peak_kw is not None:
            if zh:
                effects.append(
                    f"预计购电峰值从 {impact.baseline_peak_kw:.2f} kW 调整为 {impact.mpc_peak_kw:.2f} kW，变化 {impact.peak_reduction_kw or 0:.2f} kW。"
                )
            else:
                effects.append(
                    f"Grid import peak is expected to move from {impact.baseline_peak_kw:.2f} kW to {impact.mpc_peak_kw:.2f} kW, a change of {impact.peak_reduction_kw or 0:.2f} kW."
                )
        if impact.baseline_total_cost is not None and impact.mpc_total_cost is not None:
            savings = impact.estimated_savings or 0.0
            if zh:
                direction = "降低" if savings >= 0 else "增加"
                effects.append(
                    f"预计按日折算综合成本从 {self._money(impact.baseline_total_cost, cost_unit)} 调整为 {self._money(impact.mpc_total_cost, cost_unit)}，约{direction} {self._money(abs(savings), cost_unit)}。"
                )
            else:
                direction = "decrease" if savings >= 0 else "increase"
                effects.append(
                    f"Estimated daily-prorated total cost moves from {self._money(impact.baseline_total_cost, cost_unit)} to {self._money(impact.mpc_total_cost, cost_unit)}, an expected {direction} of {self._money(abs(savings), cost_unit)}."
                )
        cost_breakdown = self._cost_breakdown_effect(zh, impact, cost_unit)
        if cost_breakdown:
            effects.append(cost_breakdown)
        if impact.min_soc is not None or impact.terminal_soc is not None:
            min_soc = self._pct(impact.min_soc)
            terminal = self._pct(impact.terminal_soc)
            if zh:
                effects.append(f"预计最低 SoC 约 {min_soc}，窗口结束 SoC 约 {terminal}。")
            else:
                effects.append(f"Expected minimum SoC is about {min_soc}; terminal SoC is about {terminal}.")
        return effects

    def _cost_breakdown_effect(self, zh: bool, impact: ImpactMetrics, cost_unit: str) -> str | None:
        has_breakdown = any(
            value is not None
            for value in (
                impact.energy_savings,
                impact.demand_savings,
                impact.mpc_degradation_cost,
            )
        )
        if not has_breakdown:
            return None

        days = impact.demand_charge_proration_days or 1.0
        if zh:
            parts: list[str] = []
            if impact.energy_savings is not None:
                parts.append(f"电量电费收益 {self._money(impact.energy_savings, cost_unit)}")
            if impact.demand_savings is not None:
                parts.append(f"需量收益按 {days:.1f} 天折算为 {self._money(impact.demand_savings, cost_unit)}")
            if impact.mpc_degradation_cost is not None:
                parts.append(f"电池损耗成本 {self._money(impact.mpc_degradation_cost, cost_unit)}")
            monthly = ""
            if impact.demand_savings_monthly_equivalent is not None:
                monthly = (
                    f"未折算的月度等效需量影响约 {self._money(impact.demand_savings_monthly_equivalent, cost_unit)}，"
                    "不再作为单日收益直接展示。"
                )
            return "日收益口径包含：" + "，".join(parts) + "。" + monthly

        parts = []
        if impact.energy_savings is not None:
            parts.append(f"energy-price impact {self._money(impact.energy_savings, cost_unit)}")
        if impact.demand_savings is not None:
            parts.append(
                f"demand-charge impact {self._money(impact.demand_savings, cost_unit)} after prorating to {days:.1f} day(s)"
            )
        if impact.mpc_degradation_cost is not None:
            parts.append(f"battery degradation cost {self._money(impact.mpc_degradation_cost, cost_unit)}")
        monthly = ""
        if impact.demand_savings_monthly_equivalent is not None:
            monthly = (
                f" Monthly-equivalent demand impact is about {self._money(impact.demand_savings_monthly_equivalent, cost_unit)}, "
                "so it is not shown as a one-day saving."
            )
        return "Daily savings includes " + ", ".join(parts) + "." + monthly

    def _tradeoffs(self, zh: bool, quality_issues: list[dict[str, Any]], impact: ImpactMetrics) -> list[str]:
        tradeoffs: list[str] = []
        if (impact.estimated_savings or 0) < 0:
            tradeoffs.append(
                "本次试算的成本指标为负收益，可能是削峰或 SoC 约束优先于纯电费收益。"
                if zh
                else "The trial shows negative cost savings; peak or SoC constraints may be taking priority over pure cost savings."
            )
        for issue in quality_issues[:3]:
            impact_text = str(issue.get("user_impact") or "").strip()
            if impact_text:
                tradeoffs.append(impact_text)
        if not tradeoffs:
            tradeoffs.append("当前输入未返回阻塞性质量问题，仍建议确认关键参数后再应用。" if zh else "No blocking quality issue was returned, but key parameters should still be reviewed before applying.")
        return tradeoffs

    @staticmethod
    def _source_for_field(field: str, field_sources: dict[str, str], fallback: str) -> str:
        source_key = {
            "secondary_focus": "secondary_focus",
            "grid_import_cap_kw": "p_grid_buy_max_kw",
            "grid_export_cap_kw": "p_grid_sell_max_kw",
            "reserve_minimum_pct": "soc_min_default",
            "maximum_discharge_pct": "soc_min_default",
        }.get(field, field)
        return str(field_sources.get(source_key) or field_sources.get(field) or fallback or "unknown")

    @staticmethod
    def _format_window(value: Any) -> str:
        if not isinstance(value, dict):
            return "--"
        days = value.get("days")
        day_text = ", ".join(str(day) for day in days) if isinstance(days, list) and days else "all days"
        return f"{value.get('start', '--')}-{value.get('end', '--')}, {day_text}"

    @staticmethod
    def _pct(value: float | None) -> str:
        if value is None:
            return "--"
        return f"{float(value) * 100:.1f}%"

    @staticmethod
    def _field_label_zh(field: str) -> str:
        return {
            "mode": "优化目标",
            "secondary_focus": "辅助关注点",
            "grid_import_cap_kw": "购电功率上限",
            "grid_export_cap_kw": "上网功率上限",
            "reserve_minimum_pct": "最低备用电量",
            "maximum_discharge_pct": "最大可放电比例",
            "target_terminal_soc": "目标终止 SoC",
            "terminal_soc_hard_min_ratio": "终止 SoC 硬约束比例",
            "control_window": "控制窗口",
        }.get(field, field)

    @staticmethod
    def _field_label_en(field: str) -> str:
        return {
            "mode": "Optimization mode",
            "secondary_focus": "Secondary focus",
            "grid_import_cap_kw": "Grid import cap",
            "grid_export_cap_kw": "Grid export cap",
            "reserve_minimum_pct": "Reserve minimum",
            "maximum_discharge_pct": "Maximum discharge",
            "target_terminal_soc": "Target terminal SoC",
            "terminal_soc_hard_min_ratio": "Terminal SoC hard minimum",
            "control_window": "Control window",
        }.get(field, field)

    def _why_effect_zh(
        self,
        field: str,
        value: Any,
        source: str,
        strategy: dict[str, Any],
        intent: dict[str, Any],
    ) -> tuple[str, str]:
        if field == "mode":
            return (
                f"用户确认的目标为 {value}，因此 MPC 按该目标函数选择充放电计划。",
                "该设置决定策略优先优化收益、削峰、电池寿命或综合平衡。",
            )
        if field == "secondary_focus":
            return (
                f"辅助关注点来自 {self._source_text_zh(source)}，用于把主目标进一步落到页面可确认的策略侧重点。",
                f"页面会显示为 {self._secondary_focus_label_zh(value)}，帮助用户确认本次方案更关注哪个运行效果。",
            )
        if field == "control_window":
            return (
                f"该窗口来自 {self._source_text_zh(source)}，对应用户表达或当前表单中的时间范围。",
                f"MPC 会围绕 {self._format_window(value)} 计算策略，避免把无关时段纳入主要控制目标。",
            )
        if field == "reserve_minimum_pct":
            return (
                f"该值由站点 SoC 下限或配置来源 {self._source_text_zh(source)} 推导。",
                f"电池会尽量保留约 {value}% 备用电量，降低过度放电风险。",
            )
        if field == "maximum_discharge_pct":
            return (
                "该值由最低备用电量反推，表示理论最大可释放电量比例。",
                f"最大放电比例约 {value}%，用于限制策略激进程度。",
            )
        if field == "target_terminal_soc":
            return (
                f"该值来自 {self._source_text_zh(source)}，用于约束窗口结束时的电池状态。",
                f"策略会尽量在结束时回到 {self._pct(float(value) if value is not None else None)}，避免只追求短期收益。",
            )
        if field == "grid_import_cap_kw":
            return (
                f"该购电上限来自 {self._source_text_zh(source)}，并受站点硬约束校验。",
                f"购电功率会尽量不超过 {value} kW，从而控制需量或购电风险。",
            )
        if field == "grid_export_cap_kw":
            return (
                f"该上网上限来自 {self._source_text_zh(source)}，并受站点并网能力校验。",
                f"上网功率会被限制在 {value} kW 内，减少越限风险。",
            )
        return (
            f"该参数来自 {self._source_text_zh(source)} 并通过 MPC 输入校验。",
            "它会参与约束最终充放电计划和可执行性。",
        )

    def _why_effect_en(
        self,
        field: str,
        value: Any,
        source: str,
        strategy: dict[str, Any],
        intent: dict[str, Any],
    ) -> tuple[str, str]:
        if field == "mode":
            return (
                f"The confirmed objective is {value}, so MPC optimizes dispatch using that mode.",
                "This determines whether the plan prioritizes profit, peak shaving, battery life, or balance.",
            )
        if field == "secondary_focus":
            return (
                f"The secondary focus comes from {self._source_text_en(source)} and translates the main objective into a form-level focus.",
                f"The form will show {self._secondary_focus_label_en(value)} so the operator can confirm the intended operating emphasis.",
            )
        if field == "control_window":
            return (
                f"The window comes from {self._source_text_en(source)}, matching the requested or current form time range.",
                f"MPC focuses the strategy on {self._format_window(value)} instead of treating unrelated hours as the main control target.",
            )
        if field == "reserve_minimum_pct":
            return (
                f"This value is derived from the site SoC lower bound or source {self._source_text_en(source)}.",
                f"The battery keeps about {value}% reserve to reduce over-discharge risk.",
            )
        if field == "maximum_discharge_pct":
            return (
                "This value is derived from the reserve minimum and represents the theoretical dischargeable share.",
                f"Maximum discharge is about {value}%, limiting dispatch aggressiveness.",
            )
        if field == "target_terminal_soc":
            return (
                f"This value comes from {self._source_text_en(source)} and constrains the battery state at the end of the window.",
                f"The strategy tries to end around {self._pct(float(value) if value is not None else None)} instead of optimizing short-term value only.",
            )
        if field == "grid_import_cap_kw":
            return (
                f"This import cap comes from {self._source_text_en(source)} and is checked against site hard limits.",
                f"Grid import is planned to stay within {value} kW where feasible.",
            )
        if field == "grid_export_cap_kw":
            return (
                f"This export cap comes from {self._source_text_en(source)} and is checked against grid export capability.",
                f"Grid export is limited to {value} kW to reduce violation risk.",
            )
        return (
            f"This parameter comes from {self._source_text_en(source)} and passed MPC input validation.",
            "It contributes to the final dispatch constraints and feasibility.",
        )

    @staticmethod
    def _source_text_zh(source: str) -> str:
        if source == "mpc_terminal_soc_recommendation":
            return "Agent/MPC recommended value"
        if source == "confirmed_intent":
            return "用户已确认目标"
        if source == "page_form_state":
            return "页面当前表单"
        if source == "recommended_strategy":
            return "完整推荐策略"
        if "default" in source:
            return "系统默认值"
        if "site_config" in source:
            return "站点专业配置"
        if "telemetry" in source:
            return "实时遥测"
        return source or "未知来源"

    @staticmethod
    def _source_text_en(source: str) -> str:
        if source == "mpc_terminal_soc_recommendation":
            return "the Agent/MPC recommended value"
        if source == "confirmed_intent":
            return "the confirmed intent"
        if source == "page_form_state":
            return "the current form state"
        if source == "recommended_strategy":
            return "the complete recommended strategy"
        if "default" in source:
            return "a system default"
        if "site_config" in source:
            return "site configuration"
        if "telemetry" in source:
            return "realtime telemetry"
        return source or "unknown source"

    @staticmethod
    def _secondary_focus_label_zh(value: Any) -> str:
        return {
            "reduce_evening_peak": "降低晚高峰",
            "protect_battery_health": "保护电池健康",
            "minimize_grid_export": "减少上网功率",
        }.get(str(value), str(value or "--"))

    @staticmethod
    def _secondary_focus_label_en(value: Any) -> str:
        return {
            "reduce_evening_peak": "Reduce evening peak",
            "protect_battery_health": "Protect battery health",
            "minimize_grid_export": "Minimize grid export",
        }.get(str(value), str(value or "--"))

    @staticmethod
    def _main_effect_zh(impact: ImpactMetrics, cost_unit: str) -> str:
        if impact.estimated_savings is not None:
            if impact.estimated_savings >= 0:
                return f"预计按日折算综合成本降低约 {ProposalExplanationBuilder._money(impact.estimated_savings, cost_unit)}。"
            return f"当前试算按日折算综合成本增加约 {ProposalExplanationBuilder._money(abs(impact.estimated_savings), cost_unit)}，需结合削峰或 SoC 约束判断是否接受。"
        if impact.peak_reduction_kw is not None:
            return f"预计峰值变化约 {impact.peak_reduction_kw:.2f} kW。"
        return "MPC 已返回可用于复核的试算结果。"

    @staticmethod
    def _main_effect_en(impact: ImpactMetrics, cost_unit: str) -> str:
        if impact.estimated_savings is not None:
            if impact.estimated_savings >= 0:
                return f"Estimated daily-prorated total cost decreases by about {ProposalExplanationBuilder._money(impact.estimated_savings, cost_unit)}."
            return f"The trial increases daily-prorated total cost by about {ProposalExplanationBuilder._money(abs(impact.estimated_savings), cost_unit)}; review peak and SoC constraints before accepting."
        if impact.peak_reduction_kw is not None:
            return f"Estimated peak change is about {impact.peak_reduction_kw:.2f} kW."
        return "MPC returned a trial result for review."

    @staticmethod
    def _currency(value: str | None) -> str:
        return require_eur_currency(value or DISPLAY_CURRENCY, context="proposal explanation")

    @staticmethod
    def _money(value: float | None, currency: str) -> str:
        if value is None:
            return f"-- {currency}"
        return f"{float(value):.2f} {currency}"
