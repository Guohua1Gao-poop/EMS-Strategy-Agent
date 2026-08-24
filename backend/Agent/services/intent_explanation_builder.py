from __future__ import annotations

from typing import Any

from .language_service import is_chinese


class IntentExplanationBuilder:
    TARGET_TERMINAL_SOC_REFERENCE = 0.6

    def build(
        self,
        *,
        language: str,
        user_objective: str,
        proposal_intent: dict[str, Any] | None,
        page_form_state: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if not proposal_intent:
            return []

        zh = is_chinese(language)
        intent = proposal_intent or {}
        form_state = page_form_state or {}
        return [
            self._mode_rationale(zh, intent, user_objective, form_state),
            self._secondary_focus_rationale(zh, intent, user_objective, form_state),
            self._grid_cap_rationale(zh, "grid_import_cap_kw", intent, form_state),
            self._grid_cap_rationale(zh, "grid_export_cap_kw", intent, form_state),
            self._reserve_minimum_rationale(zh, intent, form_state),
            self._maximum_discharge_rationale(zh, intent, form_state),
            self._target_soc_rationale(zh, intent),
            self._window_rationale(zh, intent),
        ]

    def _mode_rationale(
        self,
        zh: bool,
        intent: dict[str, Any],
        user_objective: str,
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        mode = str(intent.get("mode") or page_form_state.get("mode") or "balanced")
        if zh:
            label = "优化目标"
            why = {
                "profit": "我理解你这次的目标是优先降低电费、提升收益或做成本优化，所以我先把 MPC 的优化目标设为成本/收益优化。",
                "peak_shaving": "我理解你这次想优先削峰或控制需量，所以我先把 MPC 的优化目标设为削峰优化。",
                "lifetime": "我理解你这次更关注电池寿命或健康，所以我先把 MPC 的优化目标设为电池保护优先。",
                "balanced": "我没有从你的目标里看到某一个指标必须极致优先，所以我先采用收益、削峰和电池保护的综合平衡目标。",
            }.get(mode, "我会根据你的目标和当前表单状态选择这个优化目标。")
            effect = "我会用这个目标来决定后续计算时电价、负荷、PV 预测和电池约束之间的优先级。"
        else:
            label = "Objective"
            why = {
                "profit": "I understand this goal as prioritizing lower cost, better revenue, or cost optimization, so I will start with a cost/profit MPC objective.",
                "peak_shaving": "I understand this goal as prioritizing peak shaving or demand control, so I will start with a peak-shaving MPC objective.",
                "lifetime": "I understand this goal as prioritizing battery lifetime or health, so I will start with battery protection.",
                "balanced": "I do not see one metric that must dominate, so I will balance savings, peak control, and battery protection.",
            }.get(mode, "I will choose this optimization objective from your goal and the current form state.")
            effect = "I will use this objective to set the priority order among tariff, load, PV forecast, and battery constraints."
        return self._item("mode", label, mode, "user_objective" if user_objective else "page_form_state", why, effect)

    def _secondary_focus_rationale(
        self,
        zh: bool,
        intent: dict[str, Any],
        user_objective: str,
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        value = intent.get("secondary_focus") or page_form_state.get("secondary_focus")
        if value is None:
            mode = str(intent.get("mode") or page_form_state.get("mode") or "balanced")
            value = self._default_secondary_focus(mode, str(intent.get("battery_preference") or "normal"))
        source = "user_objective" if user_objective else "page_form_state"
        if zh:
            label = "辅助关注点"
            why = "我会把主优化目标进一步翻译成页面里的辅助关注点，方便你确认策略更偏向哪个运行效果。"
            effect = f"页面会显示为 {self._secondary_focus_label_zh(value)}，并传递给下一步策略建议卡继续使用。"
        else:
            label = "Secondary focus"
            why = "I translate the primary objective into the form-level secondary focus so you can confirm the operating emphasis."
            effect = f"The form will show {self._secondary_focus_label_en(value)}, and the same value is carried into the proposal card."
        return self._item("secondary_focus", label, value, source, why, effect)

    def _window_rationale(self, zh: bool, intent: dict[str, Any]) -> dict[str, Any]:
        window = intent.get("control_window")
        source = str(intent.get("horizon_source") or "default")
        if zh:
            label = "控制窗口"
            if source in {"deadline", "range", "duration"}:
                why = "我从你的目标里看到了时间、时段或截止时间，所以我会把它转换成 MPC 可以计算的控制窗口。"
                source_text = "user_objective"
            else:
                why = "我没有从你的目标里看到更窄的控制时段，所以我先按当天完整窗口来覆盖电价、负荷和光伏变化。"
                source_text = "default_horizon"
            effect = "这样可以避免我只优化某个局部时段，却影响全天收益或窗口结束时的 SoC 稳定性。"
        else:
            label = "Window"
            if source in {"deadline", "range", "duration"}:
                why = "I found a time window, duration, or deadline in your goal, so I will convert it into an MPC control window."
                source_text = "user_objective"
            else:
                why = "I do not see a narrower control period in your goal, so I will use the full-day window to cover tariff, load, and PV variation."
                source_text = "default_horizon"
            effect = "This helps me avoid optimizing only a local period while hurting total savings or terminal SoC stability."
        return self._item("control_window", label, window, source_text, why, effect)

    def _grid_cap_rationale(
        self,
        zh: bool,
        field: str,
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        value, source = self._intent_or_form_value(field, intent, page_form_state)
        is_import = field == "grid_import_cap_kw"
        if zh:
            label = "购电功率上限" if is_import else "上网功率上限"
            if source == "user_objective":
                why = "我从你的目标里识别到了这个功率上限，所以会把它作为本次策略的确认参数。"
            elif source == "page_form_state":
                why = "我没有从目标里看到新的功率上限，所以先沿用当前页面表单里的值。"
            else:
                why = "我没有从目标里看到明确功率上限，后续试算会用当前表单或站点配置生成可确认建议。"
            effect = (
                f"MPC 会按 {value} kW 约束购电功率，帮助控制需量和购电风险。"
                if is_import and value is not None
                else f"MPC 会按 {value} kW 约束上网功率，降低并网越限风险。"
                if value is not None
                else "下一张策略建议卡会展示最终采用的功率上限，用户确认后才会写入页面。"
            )
        else:
            label = "Grid import cap" if is_import else "Grid export cap"
            if source == "user_objective":
                why = "I detected this power cap in your goal, so I will treat it as a confirmed strategy parameter."
            elif source == "page_form_state":
                why = "I did not see a new power cap in the goal, so I will reuse the current form value."
            else:
                why = "I did not see an explicit power cap, so the proposal calculation will use the current form or site configuration."
            effect = (
                f"MPC will constrain grid import to {value} kW to manage demand and import risk."
                if is_import and value is not None
                else f"MPC will constrain grid export to {value} kW to reduce grid-limit violations."
                if value is not None
                else "The proposal card will show the final cap before anything is written back to the form."
            )
        return self._item(field, label, value, source, why, effect, self._confidence(source))

    def _reserve_minimum_rationale(
        self,
        zh: bool,
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        value, source = self._intent_or_form_value("reserve_minimum_pct", intent, page_form_state)
        if zh:
            label = "最低备用电量"
            if source == "user_objective":
                why = "我从你的目标里识别到了最低备用电量，会把它作为电池安全边界。"
            elif source == "page_form_state":
                why = "我没有从目标里看到新的备用电量要求，所以先沿用当前页面表单。"
            else:
                why = "我没有从目标里看到最低备用电量，后续会结合当前表单和站点 SoC 下限生成建议。"
            effect = (
                f"电池会尽量保留至少 {self._pct_points(value)}，降低过度放电和执行风险。"
                if value is not None
                else "下一张策略建议卡会展示最终建议的备用电量，再由用户确认。"
            )
        else:
            label = "Reserve minimum"
            if source == "user_objective":
                why = "I detected the reserve minimum in your goal and will use it as a battery safety boundary."
            elif source == "page_form_state":
                why = "I did not see a new reserve requirement in the goal, so I will reuse the current form value."
            else:
                why = "I did not see a reserve minimum, so the proposal will combine the current form and site SoC limits."
            effect = (
                f"The battery will try to keep at least {self._pct_points(value)} reserve to reduce over-discharge risk."
                if value is not None
                else "The proposal card will show the final reserve value before user confirmation."
            )
        return self._item("reserve_minimum_pct", label, value, source, why, effect, self._confidence(source))

    def _maximum_discharge_rationale(
        self,
        zh: bool,
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        value, source = self._intent_or_form_value("maximum_discharge_pct", intent, page_form_state)
        if zh:
            label = "最大可放电比例"
            if source == "user_objective":
                why = "我从你的目标里识别到了最大放电比例，会用它控制策略激进程度。"
            elif source == "page_form_state":
                why = "我没有从目标里看到新的最大放电比例，所以先沿用当前页面表单。"
            else:
                why = "我没有从目标里看到最大放电比例，后续会根据备用电量或站点 SoC 边界推导。"
            effect = (
                f"策略最多会按约 {self._pct_points(value)} 的可放电比例参与调度。"
                if value is not None
                else "下一张策略建议卡会展示最终最大放电比例，避免在确认前隐藏关键电池边界。"
            )
        else:
            label = "Maximum discharge"
            if source == "user_objective":
                why = "I detected the maximum discharge value in your goal and will use it to control dispatch aggressiveness."
            elif source == "page_form_state":
                why = "I did not see a new maximum discharge value in the goal, so I will reuse the current form value."
            else:
                why = "I did not see a maximum discharge value, so the proposal will derive it from reserve or site SoC boundaries."
            effect = (
                f"The strategy will dispatch up to about {self._pct_points(value)} of dischargeable capacity."
                if value is not None
                else "The proposal card will show the final maximum discharge before confirmation."
            )
        return self._item("maximum_discharge_pct", label, value, source, why, effect, self._confidence(source))

    def _battery_rationale(self, zh: bool, intent: dict[str, Any]) -> dict[str, Any]:
        preference = str(intent.get("battery_preference") or "normal")
        if zh:
            label = "电池策略偏好"
            why = {
                "conservative": "我理解你希望策略更保守、风险更低或更保护电池，所以我会采用更稳妥的电池策略。",
                "aggressive": "我理解你更强调收益或效果，所以我会允许电池在约束内更积极地参与充放电。",
                "normal": "我没有看到你要求特别保守或特别激进，所以我先采用普通策略，在收益、循环损耗和备用电量之间做平衡。",
            }.get(preference, "我会根据你的表达和默认运行策略确定电池偏好。")
            effect = "这个设置会影响我后续对放电深度、备用电量和策略激进程度的取舍。"
        else:
            label = "Battery preference"
            why = {
                "conservative": "I understand that you want a more conservative, lower-risk, or battery-protective strategy, so I will use a safer battery setting.",
                "aggressive": "I understand that you care more about savings or effect, so I will let the battery participate more actively within constraints.",
                "normal": "I do not see a request for conservative or aggressive behavior, so I will use a normal setting that balances savings, cycle wear, and reserve energy.",
            }.get(preference, "I will infer battery preference from your wording and the default operating policy.")
            effect = "This setting affects how I trade off discharge depth, reserve energy, and dispatch aggressiveness."
        source = "user_objective" if preference != "normal" else "default_policy"
        return self._item("battery_preference", label, preference, source, why, effect)

    def _target_soc_rationale(self, zh: bool, intent: dict[str, Any]) -> dict[str, Any]:
        value = intent.get("target_terminal_soc")
        source = str(intent.get("target_terminal_soc_source") or "")
        if value is None:
            value = self.TARGET_TERMINAL_SOC_REFERENCE
            source = "agent_reference_default"
        if zh:
            label = "目标终止 SoC"
            if source == "agent_reference_default":
                why = "我还没有从你的目标里看到窗口结束时必须保留多少 SoC，所以我先给一个 60% 的参考值，作为收益优化和运行余量之间的平衡起点。"
                effect = "后续试算时，我会把 60% 作为窗口结束时的参考目标，避免只追求短期收益而把电池余量压得太低；你也可以通过 Revise goal 调整这个值。"
            elif source == "page_form_state":
                why = f"我没有从你的目标里看到新的终止 SoC 要求，所以我先沿用当前表单里的 {self._pct(value)} 作为参考值。"
                effect = "这样可以保持本次目标理解和你当前页面配置一致，避免我在意图确认阶段突然改动已有策略边界。"
            else:
                why = "我从你的目标里看到了结束 SoC 或目标电量，所以我会把它作为窗口结束时的电池状态目标。"
                effect = "这样可以避免我只追求短期收益，也会尽量让方案在结束时回到你确认的 SoC 水平。"
                source = "user_objective"
        else:
            label = "Target terminal SoC"
            if source == "agent_reference_default":
                why = "I do not see a required ending SoC in your goal, so I will use 60% as a reference value that balances savings with operating reserve."
                effect = "During the trial, I will use 60% as the window-ending reference target so the plan does not chase short-term savings by leaving too little battery reserve; you can revise it if needed."
            elif source == "page_form_state":
                why = f"I do not see a new ending SoC requirement in your goal, so I will reuse the current form value of {self._pct(value)} as the reference."
                effect = "This keeps my interpretation aligned with the current page configuration instead of unexpectedly changing an existing strategy boundary."
            else:
                why = "I found an ending SoC or target battery level in your goal, so I will use it as the battery state target at the end of the window."
                effect = "This keeps me from optimizing short-term savings only; I will also try to return to the SoC level you confirmed."
                source = "user_objective"
        return self._item("target_terminal_soc", label, value, source, why, effect)

    @staticmethod
    def _pct(value: Any) -> str:
        try:
            return f"{float(value) * 100:.0f}%"
        except (TypeError, ValueError):
            return "--"

    @staticmethod
    def _pct_points(value: Any) -> str:
        try:
            return f"{float(value):.0f}%"
        except (TypeError, ValueError):
            return "--"

    def _risk_rationale(self, zh: bool, intent: dict[str, Any]) -> dict[str, Any]:
        preference = str(intent.get("risk_preference") or "medium")
        battery = str(intent.get("battery_preference") or "normal")
        if zh:
            label = "风险偏好"
            why = {
                "low": "我理解你希望采用保守或低风险策略，所以我先设为低风险偏好。",
                "high": "我理解你更关注收益或效果，而且没有提出保守约束，所以我会允许更高风险偏好。",
                "medium": "我没有看到你要求极低风险，也没有看到你要求最大收益优先，所以我先采用中等风险偏好。",
            }.get(preference, "我会根据你的目标和电池偏好来推导风险偏好。")
            effect = "这样我可以继续优化收益，同时仍然受 SoC、功率上限和并网能力等安全约束保护。"
        else:
            label = "Risk preference"
            why = {
                "low": "I understand that you want a conservative or low-risk strategy, so I will use a low risk preference.",
                "high": "I understand that you care more about savings or impact and did not add conservative constraints, so I will allow a higher risk preference.",
                "medium": "I do not see a request for very low risk or maximum-return behavior, so I will use a medium risk preference.",
            }.get(preference, "I will infer risk preference from your goal and battery preference.")
            effect = "This lets me optimize savings while still respecting SoC, power-limit, and grid-connection constraints."
        source = "battery_preference" if battery == "conservative" and preference == "low" else "default_policy"
        return self._item("risk_preference", label, preference, source, why, effect)

    @staticmethod
    def _has_value(value: Any) -> bool:
        return value is not None and value != ""

    @classmethod
    def _intent_or_form_value(
        cls,
        field: str,
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> tuple[Any, str]:
        value = intent.get(field)
        if cls._has_value(value):
            return value, "user_objective"
        value = page_form_state.get(field)
        if cls._has_value(value):
            return value, "page_form_state"
        return None, "proposal_calculation"

    @staticmethod
    def _confidence(source: str) -> str:
        return "medium" if source == "proposal_calculation" else "high"

    @staticmethod
    def _default_secondary_focus(mode: str, battery_preference: str = "normal") -> str:
        if battery_preference == "conservative" or mode == "lifetime":
            return "protect_battery_health"
        if mode == "profit":
            return "minimize_grid_export"
        if mode == "peak_shaving":
            return "reduce_evening_peak"
        return "reduce_evening_peak"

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
    def _item(
        field: str,
        label: str,
        value: Any,
        source: str,
        why: str,
        effect: str,
        confidence: str = "medium",
    ) -> dict[str, Any]:
        return {
            "field": field,
            "label": label,
            "value": value,
            "source": source,
            "why": why,
            "effect": effect,
            "confidence": confidence,
        }
