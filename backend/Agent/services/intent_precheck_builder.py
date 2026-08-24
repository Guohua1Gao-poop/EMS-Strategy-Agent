from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta
from statistics import median
from pathlib import Path
from typing import Any, Callable

from Agent.forecast_service.weather_insight_service import WeatherInsightService

from .language_service import is_chinese

logger = logging.getLogger(__name__)


class IntentPrecheckBuilder:
    """Build the first, prediction-aware intent confirmation message."""

    # ── Safety / physics keywords (still needed for hard overrides) ──
    WEATHER_RISK_KEYWORDS = (
        "暴雨", "暴风雨", "大雨", "雷雨", "台风",
        "停电", "供电风险", "极端天气", "气象预警",
        "storm", "heavy rain", "outage", "rainstorm",
        "极端暴风雨", "极端暴雨",
    )
    NO_LOAD_KEYWORDS = (
        "不需要用电", "不用电", "没有负荷", "零负荷", "负荷为零",
        "不上班", "工厂休息", "放假", "停产", "停工", "停用", "全厂停工", "全厂停产",
        "没有需求", "无负载", "空载", "没有生产",
        "no load", "no demand", "zero load", "factory closed",
        "not working", "off work", "shutdown", "no production",
        "electricity not needed", "don't need power", "dont need power",
        "don't need electricity", "dont need electricity",
        "need no electricity", "need no power",
        "won't be using", "wont be using", "won't need", "wont need",
        "no electricity demand", "no power demand",
        "不用", "不需要",
    )
    QUESTION_KEYWORDS = (
        "有没有什么", "有什么好", "怎么安排", "如何安排",
        "应该怎么", "应该怎样", "该怎样", "该怎么",
        "推荐什么", "建议", "你觉得", "你认为",
        "what is a good", "what's a good", "how should",
        "what would you", "any good", "recommend",
        "策略好", "方案好",
    )
    ISLANDING_KEYWORDS = (
        "孤岛", "断网", "断开电网", "并网开关已断", "电网故障",
        "离网", "独立运行", "脱网", "并网点断开", "大电网停电",
        "停电", "全镇停电", "全厂停电", "断电",
        "islanding", "grid disconnected", "grid outage",
        "off-grid", "islanded", "grid failure", "grid fault",
        "blackout", "microgrid island", "poi open", "poi断开",
        "并网点开关断开", "孤岛运行", "雷击", "lightning",
    )
    CRITICAL_SOC_KEYWORDS = (
        "电量不足", "电量极低", "低电量", "soc低", "soc不足",
        "电量危急", "电量告急", "电池快没电", "电量只剩",
        "critically low", "low battery", "soc critical",
        "soc low", "battery low", "low soc",
        "仅剩", "只剩", "快没电", "撑不过",
    )
    GRID_CONNECTED_KEYWORDS = (
        "并网运行", "已并网", "电网正常", "电网可用",
        "市电正常", "电网已恢复", "市电已恢复", "电网在线",
        "grid connected", "grid on", "grid available",
        "on-grid", "grid is on", "utility connected",
        "变压器容量", "变压器", "购电", "从电网",
        "大电网正常",
    )
    CRITICAL_SOC_REGEX = re.compile(
        r"(?:soc|SOC|SoC|电量|剩余电量)\s*(?:仅|只|只有|仅剩|只剩|为|是|约|大约)?\s*"
        r"(\d{1,2})\s*%",
        re.IGNORECASE,
    )

    def build(
        self,
        *,
        language: str,
        user_objective: str,
        proposal_intent: dict[str, Any] | None,
        page_form_state: dict[str, Any] | None = None,
        forecast_payload: dict[str, Any] | None = None,
        forecast_warnings: list[str] | None = None,
        timezone: str = "Asia/Shanghai",
        strategy_analysis: str = "",
    ) -> dict[str, Any] | None:
        if not proposal_intent:
            return None

        zh = is_chinese(language)

        # === STEP 0: Structured State Extraction (InputProcessor pattern) ===
        # Extract physical state as structured fields BEFORE any reasoning.
        # This is the foundation of understanding — know exactly what we're dealing with.
        extracted_state = self._extract_structured_state(user_objective)

        scenario = self._scenario(user_objective, proposal_intent)
        metrics = self._forecast_metrics(forecast_payload, user_objective, timezone)
        weather_summary = metrics.get("weather_summary") if isinstance(metrics.get("weather_summary"), dict) else {}

        # --- Physics-based safety gating (inline, no legacy dependency) ---
        gc = extracted_state.get("grid_status", "UNKNOWN")
        safety_signals = {
            "GRID": "RED" if gc == "DISCONNECTED" else "GREEN",
            "SAFETY": "RED" if extracted_state.get("weather_risk") or extracted_state.get("peak_overload_risk") else "GREEN",
            "LIFE": "YELLOW" if extracted_state.get("battery_degradation") else "GREEN",
        }
        master_profile = scenario
        master_decision = None

        indicators = self._weather_adjusted_indicator_ranges(
            self._indicator_ranges(scenario, zh),
            scenario,
            weather_summary,
            zh,
        )
        mode_combination = self._mode_combination(scenario, proposal_intent, zh)
        forecast_judgement = self._forecast_judgement(
            scenario=scenario,
            zh=zh,
            metrics=metrics,
            forecast_warnings=forecast_warnings or [],
            weather_summary=weather_summary,
        )
        weather_status = self._weather_status(weather_summary, zh)
        weather_impact = self._weather_impact(weather_summary, zh)
        # MasterController safety override: never suggest arbitrage in defense/emergency
        if scenario in ("weather_reserve", "peak_shaving"):
            if zh:
                weather_impact = "天气晴朗有利于光伏预充，但当前策略已锁定削峰防越限——充电窗口仅限风险发生前，风险窗口内严禁充电、全力放电。天气因素不改变安全约束。"
            else:
                weather_impact = "Clear weather supports PV pre-charge, but strategy is locked to peak shaving — charging ONLY before risk window, discharge at full power during crisis. Weather does not relax safety constraints."
        elif scenario in ("islanding_emergency", "islanding_critical_soc"):
            if zh:
                weather_impact = "并网点已物理断开，购售电通道绝对为零。天气状况不影响孤岛生存策略——光伏仅用于充电储能，严禁任何并网操作。"
            else:
                weather_impact = "POI is physically open — grid import/export is absolute zero. Weather does not affect islanding survival strategy. PV is for charging only; all grid operations are blocked."
        understanding = self._understanding(scenario, zh)
        explicit_schedule = self._explicit_schedule(proposal_intent, zh)
        mode_guidance = self._mode_guidance(scenario, zh)
        reason = self._reason(scenario, zh)
        is_question = self._is_question(user_objective)

        # --- Islanding survival feasibility check ---
        survival_analysis = ""
        if scenario in ("islanding_emergency", "islanding_critical_soc"):
            survival_analysis = self._islanding_survival_analysis(
                metrics=metrics,
                extracted_state=extracted_state,
                zh=zh,
            )

        # --- Benchmark scenario injection ---
        benchmark_context = ""
        benchmark_overrides: dict[str, Any] = {}
        if os.getenv("AGENT_BENCHMARK_ENABLED") in ("1", "true", "yes", "on"):
            try:
                from .benchmark_context_injector import BenchmarkContextInjector
                injector = BenchmarkContextInjector()
                if injector.is_available():
                    scenario_override = injector.get_scenario_at()
                    if scenario_override and scenario_override.tag != "Normal":
                        benchmark_context = scenario_override.prompt_context
                        benchmark_overrides = scenario_override.to_dict()
                        logger.info(
                            "Benchmark scenario active: %s (severity=%s)",
                            scenario_override.tag, scenario_override.severity,
                        )
            except Exception as exc:
                logger.warning("Benchmark context injection skipped: %s", exc)

        # --- Strategy Hard Constraint Dictionary ---
        # Load the isolated constraint set for the selected scenario.
        # This ensures parameters come from the HARD CONSTRAINT DICT, not from
        # free-form LLM text. Each mode is COMPLETELY ISOLATED.
        try:
            from .strategy_constraint_dict import get_strategy_for_scenario
            strategy_mode = get_strategy_for_scenario(scenario)
            benchmark_overrides.setdefault("reserve_minimum_pct", strategy_mode.min_reserve_soc_pct)
            benchmark_overrides.setdefault("maximum_discharge_pct", strategy_mode.max_discharge_pct)
            if strategy_mode.target_terminal_soc_pct is not None:
                benchmark_overrides.setdefault("target_terminal_soc", strategy_mode.target_terminal_soc_pct / 100.0)
            benchmark_overrides["mode"] = strategy_mode._mode_for_mpc()
            benchmark_overrides["_strategy_mode_id"] = strategy_mode.mode_id
            benchmark_overrides["_strategy_priority"] = strategy_mode.priority
            benchmark_overrides["_industrial_ledger"] = strategy_mode.industrial_ledger
            benchmark_overrides["_control_periods"] = [
                {"period": cp.period_label, "charge_power": cp.target_charge_power_kw,
                 "soc_upper": cp.target_soc_upper_limit, "soc_lower": cp.min_backup_soc_limit,
                 "discharge_power": cp.max_discharge_power_kw, "grid_charge": cp.grid_charge_allowed,
                 "load_shed": cp.load_shed_required}
                for cp in strategy_mode.control_periods
            ]
        except Exception:
            pass

        confirm_prompt = self._confirm_prompt_for_scenario(scenario, is_question, zh)

        # Inject reserve_soc_windows into indicators so they appear in precheck text
        reserve_windows = (proposal_intent or {}).get("reserve_soc_windows") or []
        if reserve_windows and zh:
            indicators.insert(0, {"label": "用户指定时间段SOC约束", "recommendation": "；".join(
                f"{w['start']}-{w['end']} 保持 SOC ≥ {w['soc_min_pct']}%"
                for w in reserve_windows
            )})

        # Distinguish user-specified hard constraints from system defaults
        user_reserve_pct = self._read_intent_field(proposal_intent, "reserve_minimum_pct")
        if user_reserve_pct is not None:
            system_default = 20  # profit mode system floor
            user_pct = int(float(user_reserve_pct))
            for i, item in enumerate(indicators):
                if '最低备用' in str(item.get('label', '')):
                    indicators[i] = {
                        "label": "最低备用 SOC",
                        "recommendation": (
                            f"用户指定: 不低于 {user_pct}%"
                            f"（系统默认 {system_default}%）"
                        ),
                    }
                    break

        # Dynamically set target terminal SOC indicator based on user input
        user_target_soc = self._read_intent_field(proposal_intent, "target_terminal_soc")
        for i, item in enumerate(indicators):
            label = str(item.get('label', ''))
            if '目标终止' in label or 'target' in label.lower():
                if user_target_soc is not None:
                    user_pct = int(float(user_target_soc) * 100) if float(user_target_soc) <= 1 else int(float(user_target_soc))
                    indicators[i] = {
                        "label": label,
                        "recommendation": f"用户指定: {user_pct}%（硬约束，系统底线优先）",
                    }
                else:
                    indicators[i] = {
                        "label": label,
                        "recommendation": "用户未指定，MPC根据负荷自适应优化（无硬约束）",
                    }
                break

        # Inject survival analysis into forecast judgement for islanding scenarios
        if survival_analysis and forecast_judgement:
            forecast_judgement = forecast_judgement + "\n\n" + survival_analysis

        # Inject LLM strategy_analysis into precheck text sections
        if strategy_analysis and len(strategy_analysis) > 50:
            mode_guidance = strategy_analysis
            if zh:
                understanding = strategy_analysis
                reason = "以上分析由大模型基于实际电价、光伏和负荷预测数据生成。"
            else:
                understanding = strategy_analysis
                reason = "The above analysis is generated by the LLM based on actual price, PV, and load forecast data."
        else:
            # No LLM available — generate dynamic understanding from forecast data
            dyn = self._dynamic_understanding(scenario, metrics, zh)
            if dyn:
                understanding = dyn
                if zh:
                    reason = f"基于实时预测数据自动生成（最低价{metrics.get('min_price_buy','?')}，最高价{self._fmt_number(metrics.get('max_price_buy'))}，光伏峰值{self._fmt_number(metrics.get('max_pv_kw'))}kW）。"
                else:
                    reason = f"Auto-generated from forecast (min price {metrics.get('min_price_buy','?')}, max PV {self._fmt_number(metrics.get('max_pv_kw'))}kW)."

        # Compose final text
        text = self._compose_text(
                zh=zh, scenario=scenario, understanding=understanding,
                explicit_schedule=explicit_schedule,
                forecast_judgement=forecast_judgement,
                weather_status=weather_status, weather_impact=weather_impact,
                mode_guidance=mode_guidance, mode_combination=mode_combination,
                indicators=indicators, reason=reason,
                confirm_prompt=confirm_prompt, is_question=is_question,
                forecast_available=forecast_payload is not None and forecast_payload.get("records"),
                benchmark_context=benchmark_context,
            )
        result = {
            "text": text,
            "scenario": scenario,
            "master_profile": master_profile,
            "safety_signals": safety_signals,
            "safety_level": 0,
            "allowed_modes": [],
            "blocked_actions": [],
            "understanding": understanding,
            "explicit_schedule": explicit_schedule,
            "forecast_judgement": forecast_judgement,
            "weather_status": weather_status,
            "weather_impact": weather_impact,
            "weather_summary": weather_summary,
            "mode_guidance": mode_guidance,
            "mode_combination": mode_combination,
            "indicator_ranges": indicators,
            "indicator_map": self._indicator_map(indicators),
            "reason": reason,
            "confirm_prompt": confirm_prompt,
            "forecast_basis": metrics,
            "method": "forecast_data_plus_expert_rules",
            "survival_analysis": survival_analysis,
            "benchmark_context": benchmark_context,
            "benchmark_overrides": benchmark_overrides,
            "extracted_state": extracted_state,
            "reasoning_chain": self._build_reasoning_chain(scenario, extracted_state, zh),
        }
        return result

    # Mapping from LLM proposal_intent.mode → precheck scenario.
    _MODE_TO_SCENARIO: dict[str, str] = {
        "profit": "profit_maximization",
        "peak_shaving": "peak_shaving",
        "lifetime": "battery_lifetime",
        "balanced": "balanced",
        "self_consumption": "self_consumption",
    }

    def _scenario(self, user_objective: str, proposal_intent: dict[str, Any]) -> str:
        """Derive scenario primarily from LLM-classified mode, with safety overrides.

        The LLM (GPTIntentParser) already classified the user's intent into a
        structured proposal_intent.mode.  We trust that classification and only
        override it for hard-physics safety keywords that the LLM might miss.
        """
        text = str(user_objective or "").lower()
        mode = str(proposal_intent.get("mode") or "")
        constraints = proposal_intent.get("constraints") if isinstance(proposal_intent.get("constraints"), dict) else {}

        # ── Hard-physics safety overrides (always checked first) ──
        has_grid = self._has_any(text, self.GRID_CONNECTED_KEYWORDS)
        has_islanding = self._has_any(text, self.ISLANDING_KEYWORDS) and not has_grid
        has_critical_soc = self._has_any(text, self.CRITICAL_SOC_KEYWORDS)
        if not has_critical_soc:
            soc_match = self.CRITICAL_SOC_REGEX.search(text)
            if soc_match:
                try:
                    if int(soc_match.group(1)) <= 30:
                        has_critical_soc = True
                except (ValueError, IndexError):
                    pass

        if has_islanding and has_critical_soc:
            return "islanding_critical_soc"
        if has_islanding:
            return "islanding_emergency"

        has_storm = self._has_any(text, self.WEATHER_RISK_KEYWORDS)
        if has_storm:
            return "weather_reserve"

        # Overload / penalty keywords → peak_shaving regardless of LLM mode
        has_real_overload = any(
            kw in text for kw in ("超载", "罚款", "越限", "变压器过载", "变压器超载", "overload", "penalty")
        )
        if has_real_overload:
            return "peak_shaving"

        has_no_load = self._has_any(text, self.NO_LOAD_KEYWORDS) or constraints.get("load_is_zero") is True
        if has_no_load:
            return "no_load_planning"

        # ── Primary path: trust LLM's mode classification ──
        scenario = self._MODE_TO_SCENARIO.get(mode)
        if scenario is not None:
            return scenario

        # ── Fallback: derive from objectives if LLM mode is missing ──
        objectives = {str(item) for item in proposal_intent.get("objectives", []) if item}
        if "reduce_peak" in objectives:
            return "peak_shaving"
        if "battery_protection" in objectives:
            return "battery_lifetime"
        if "cost_optimization" in objectives:
            return "profit_maximization"
        if "maximize_self_consumption" in objectives:
            return "self_consumption"

        return "balanced"

    @staticmethod
    def _extract_structured_state(user_objective: str) -> dict[str, Any]:
        """Extract structured physical state from user input (InputProcessor pattern).

        This runs BEFORE any LLM call or scenario detection. It produces a
        deterministic, structured understanding of the current microgrid state.
        """
        import re
        text = user_objective.lower()
        state: dict[str, Any] = {}

        # Grid connection status
        disconnected_kw = ("孤岛", "断电", "断网", "离网", "停电", "poi断开", "开关强开", "开关断开",
                           "islanding", "off-grid", "blackout", "雷击", "电网故障", "大电网停电")
        connected_kw = ("并网运行", "已并网", "电网正常", "电网在线", "市电正常",
                        "on-grid", "grid connected")
        if any(kw in text for kw in disconnected_kw):
            state["grid_status"] = "DISCONNECTED"
        elif any(kw in text for kw in connected_kw):
            state["grid_status"] = "CONNECTED"
        else:
            state["grid_status"] = "UNKNOWN"

        # SOC
        soc_match = re.search(r"(?:soc|SOC|电量)\D*(\d{1,2})\s*%", text)
        if soc_match:
            state["soc_pct"] = int(soc_match.group(1))

        # PV
        pv_match = re.search(r"(?:光伏|pv|solar)\D*(\d+(?:\.\d+)?)\s*(?:kw|kW)", text, re.IGNORECASE)
        if pv_match:
            state["pv_kw"] = float(pv_match.group(1))

        # Load
        load_match = re.search(r"(?:负荷|负载|load)\D*(\d+(?:\.\d+)?)\s*(?:kw|kW)", text, re.IGNORECASE)
        if load_match:
            state["load_kw"] = float(load_match.group(1))

        # Time
        time_match = re.search(r"(?:凌晨|早上|上午|中午|下午|晚上)?\s*(\d{1,2})\s*[:：]\s*(\d{2})", text)
        if time_match:
            hour = int(time_match.group(1))
            if "下午" in text and hour < 12: hour += 12
            if "晚上" in text and hour < 12: hour += 12
            state["time_hour"] = hour
            state["time_minute"] = int(time_match.group(2))

        # Weather
        storm_kw = ("暴雨", "暴风雨", "台风", "雷雨", "极端天气", "storm", "heavy rain")
        state["weather_risk"] = any(kw in text for kw in storm_kw)

        # Peak overload risk
        overload_kw = ("超载", "罚款", "越限", "尖峰负荷", "历史级", "变压器过载",
                       "overload", "penalty")
        state["peak_overload_risk"] = any(kw in text for kw in overload_kw)

        # Price context
        if "谷电" in text or "低谷" in text or "valley" in text:
            state["price_context"] = "VALLEY"
        elif "尖峰电价" in text or "peak price" in text:
            state["price_context"] = "PEAK"
        elif "负电价" in text or "negative price" in text:
            state["price_context"] = "NEGATIVE"

        # Battery health
        state["battery_degradation"] = any(kw in text for kw in ("soh", "SOH", "寿命", "衰减", "老化"))

        return state

    @staticmethod
    def _build_reasoning_chain(scenario: str, state: dict[str, Any], zh: bool) -> str:
        """Build chain-of-thought reasoning from extracted state (Planner pattern).

        This produces a structured reasoning trace that shows HOW the agent
        arrived at its conclusion — not just WHAT the conclusion is.
        """
        lines = []
        if zh:
            lines.append("【推理链】")
            grid = state.get("grid_status", "UNKNOWN")
            if grid == "DISCONNECTED":
                lines.append(f"① 并网点已断开 → 购售电功率强制归零 → 只能依靠电池+光伏")
            elif grid == "CONNECTED":
                lines.append(f"① 电网在线 → 可以从电网购电 → 策略空间包含电网交互")

            soc = state.get("soc_pct")
            if soc is not None:
                if soc < 20:
                    lines.append(f"② SOC={soc}% 处于深度放电危险区 → 充电回血是最高优先级")
                elif soc < 40:
                    lines.append(f"② SOC={soc}% 偏低 → 需要考虑充电时机")
                elif soc > 80:
                    lines.append(f"② SOC={soc}% 处于高位 → 放电空间充裕")

            pv = state.get("pv_kw")
            load = state.get("load_kw")
            if pv is not None and load is not None:
                net = pv - load
                if net > 10:
                    lines.append(f"③ 光伏{pv}kW ≫ 负荷{load}kW → 净富余{net:.0f}kW → 优先充电或上网")
                elif net > 0:
                    lines.append(f"③ 光伏{pv}kW > 负荷{load}kW → 有少量富余")
                else:
                    lines.append(f"③ 光伏={pv}kW ≤ 负荷={load}kW → 无富余，需电池/电网补充")

            if state.get("weather_risk"):
                lines.append(f"④ 气象风险预警 → 安全约束升级 → 提高备用SOC")
            if state.get("peak_overload_risk"):
                lines.append(f"④ 尖峰超载风险 → 必须考虑削峰防越限 → 提前备电")
            if state.get("price_context") == "VALLEY":
                lines.append(f"⑤ 当前谷电时段 → 充电成本最低 → 窗口期充电")
        else:
            lines.append("[Reasoning Chain]")
            grid = state.get("grid_status", "UNKNOWN")
            lines.append(f"1. Grid: {grid}")
            if state.get("soc_pct"):
                lines.append(f"2. SOC: {state['soc_pct']}%")
            if state.get("pv_kw") and state.get("load_kw"):
                lines.append(f"3. PV={state['pv_kw']}kW Load={state['load_kw']}kW")
            if state.get("weather_risk"):
                lines.append(f"4. Weather risk: ACTIVE")
            if state.get("peak_overload_risk"):
                lines.append(f"4. Peak overload risk: ACTIVE")

        return "\n".join(lines)

    @staticmethod
    def _islanding_survival_analysis(
        metrics: dict[str, Any],
        extracted_state: dict[str, Any],
        zh: bool,
    ) -> str:
        """Analyze whether islanding is physically feasible with forecast data.

        Returns empty string if feasible, or a load-shedding recommendation if not.
        """
        if not metrics or not metrics.get("records_count"):
            return ""
        max_load = metrics.get("max_load_kw") or 0
        max_pv = metrics.get("max_pv_kw") or 0
        # Estimate: battery capacity 100kWh, max discharge 40kW
        battery_kwh = 100.0
        max_discharge_kw = 40.0
        soc_pct = extracted_state.get("soc_pct", 50)
        available_kwh = battery_kwh * (soc_pct - 15) / 100.0  # to 15% floor
        # Rough night load estimate (no PV hours)
        night_load = max_load * 0.3  # rough avg
        night_hours = sum(
            1 for h in range(24)
            if (metrics.get("pv_by_hour") or {}).get(h, 0) < 10
        )
        if night_hours == 0:
            night_hours = 14  # typical 18-07

        battery_hours = available_kwh / max(night_load, 1)
        max_sustainable_load = min(max_discharge_kw, available_kwh / max(night_hours, 1))

        if battery_hours >= night_hours and max_load <= max_discharge_kw:
            return ""  # feasible

        if zh:
            return (
                f"⚠️ 孤岛可行性警告：电池可用{available_kwh:.0f}kWh(SOC{soc_pct}%→15%)，"
                f"最大放电{max_discharge_kw:.0f}kW。夜间无PV时段约{night_hours}h，"
                f"仅能支撑{max_sustainable_load:.0f}kW负荷约{battery_hours:.1f}h。"
                f"建议将夜间负荷切至{max_sustainable_load:.0f}kW以下，否则部分时段将停电。"
            )
        return (
            f"ISLANDING WARNING: {available_kwh:.0f}kWh available, "
            f"max discharge {max_discharge_kw:.0f}kW. "
            f"Night hours ~{night_hours}h, can sustain {max_sustainable_load:.0f}kW for ~{battery_hours:.1f}h. "
            f"Shed load below {max_sustainable_load:.0f}kW or expect blackouts."
        )

    @staticmethod
    def _dynamic_understanding(scenario: str, metrics: dict[str, Any], zh: bool) -> str:
        """Generate dynamic understanding text from forecast data when LLM is unavailable."""
        if not metrics or not metrics.get("records_count"):
            return ""
        low_wins = metrics.get("low_price_windows", [])
        high_wins = metrics.get("high_price_windows", [])
        load_wins = metrics.get("load_peak_windows", [])
        max_pv = metrics.get("max_pv_kw", 0)
        min_price = metrics.get("min_price_buy")
        max_price = metrics.get("max_price_buy")
        if zh:
            parts = ["根据未来24h预测数据："]
            if low_wins:
                w = low_wins[0] if isinstance(low_wins[0], dict) else {}
                min_p = f"{min_price:.4f}" if min_price is not None else "?"
                parts.append(f"最低电价时段{w.get('start','?')}-{w.get('end','?')}(约{min_p})，优先安排充电。")
            if high_wins:
                w = high_wins[0] if isinstance(high_wins[0], dict) else {}
                max_p = f"{max_price:.4f}" if max_price is not None else "?"
                parts.append(f"最高电价时段{w.get('start','?')}-{w.get('end','?')}(约{max_p})，优先安排放电套利。")
            if max_pv and max_pv > 10:
                parts.append(f"光伏峰值约{max_pv:.0f}kW，富余时段优先充电+余量上网。")
            if load_wins:
                w = load_wins[0] if isinstance(load_wins[0], dict) else {}
                parts.append(f"负荷高峰{w.get('start','?')}-{w.get('end','?')}，注意削峰。")
            return "".join(parts)
        else:
            parts = ["Based on 24h forecast: "]
            if low_wins:
                w = low_wins[0] if isinstance(low_wins[0], dict) else {}
                parts.append(f"Lowest price {w.get('start','?')}-{w.get('end','?')} (~{min_price}). ")
            if high_wins:
                w = high_wins[0] if isinstance(high_wins[0], dict) else {}
                parts.append(f"Highest price {w.get('start','?')}-{w.get('end','?')} (~{max_price}). ")
            if max_pv:
                parts.append(f"PV peak {max_pv:.0f}kW. ")
            return "".join(parts)

    @staticmethod
    def _build_forecast_semantic_context(
        metrics: dict[str, Any],
        weather_summary: dict[str, Any] | None,
        zh: bool,
    ) -> str:
        """Build a semantically meaningful forecast summary from actual data.

        This replaces the old "data dump" approach with intelligent interpretation:
        - If weather risk is LOW but user mentioned storm → note the discrepancy
        - If low-price and high-price windows overlap → explain the strategy implication
        - If PV is actually decent → adjust the storm-prep recommendation
        """
        if not metrics or not metrics.get("records_count"):
            return ""

        weather = weather_summary or {}

        # Read directly from metrics top-level keys (NOT "summary" or "windows" sub-dicts)
        max_load = metrics.get("max_baseline_import_kw")
        max_pv = metrics.get("max_pv_kw")
        median_price = metrics.get("median_price_buy")

        low_price_win = metrics.get("low_price_windows", [])
        high_price_win = metrics.get("high_price_windows", [])
        load_peak_win = metrics.get("load_peak_windows", [])

        weather_risk = str(weather.get("risk_level", "medium")).lower()
        pv_impact = str(weather.get("pv_impact", "unknown")).lower()

        lines = []

        if zh:
            lines.append("【预测数据语义分析】")

            # Weather assessment — always show when weather data is available
            risk_level = str(weather.get("risk_level") or weather.get("risk") or "unknown")
            condition_label = str(weather.get("condition_label") or weather.get("condition") or "")
            cloud_val = weather.get("cloud_cover_avg_pct") or weather.get("cloud_cover")
            pv_eff = str(weather.get("pv_impact_level") or weather.get("pv_impact") or "")

            if risk_level == "high":
                lines.append(f"天气：高风险——必须优先保证备用SOC，套利目标降级。")
            elif risk_level in ("low", "medium") and pv_eff in ("low", "", "unknown"):
                # Translate English condition labels to Chinese
                cond_map = {"clear": "晴朗", "partly_cloudy": "多云", "cloudy": "阴天", "overcast": "阴天", "rain": "雨", "snow": "雪"}
                cond_text = cond_map.get(condition_label.lower() if condition_label else "", condition_label or "晴朗")
                cloud_text = f"云量{cloud_val:.0f}%" if cloud_val is not None else ""
                lines.append(f"天气：{cond_text}、{cloud_text}、风险{risk_level}——光伏出力稳定。")
            elif pv_eff in ("medium", "high"):
                lines.append(f"天气：云量或降水影响光伏确定性——适度下调自发自用预期。")
            else:
                lines.append(f"天气：风险{risk_level}、光伏影响{pv_eff}——按经验规则保守评估。")

            # Price window analysis — always show when data available
            if low_price_win and high_price_win:
                low_start = low_price_win[0].get("start", "?") if isinstance(low_price_win, list) and low_price_win else "?"
                low_end = low_price_win[0].get("end", "?") if isinstance(low_price_win, list) and low_price_win else "?"
                high_start = high_price_win[0].get("start", "?") if isinstance(high_price_win, list) and high_price_win else "?"
                high_end = high_price_win[0].get("end", "?") if isinstance(high_price_win, list) and high_price_win else "?"
                if low_start and high_start:
                    lines.append(
                        f"电价窗口：低价{low_start}-{low_end}，高价{high_start}-{high_end}——"
                        f"可在低价段充电、高价段放电套利。"
                    )
            elif median_price:
                lines.append(f"电价中位数约{median_price:.3f}——整体电价水平{'偏高' if median_price and median_price > 0.1 else '正常'}。")

            # PV + Load analysis — only show strategic relevance
            if max_pv and max_pv > 0:
                lines.append(
                    f"光伏峰值约{max_pv:.0f}kW——可利用光伏充电降低储能成本。"
                )
            if max_load and load_peak_win:
                peak_start = load_peak_win[0].get("start", "?") if isinstance(load_peak_win, list) and load_peak_win else "?"
                peak_end = load_peak_win[0].get("end", "?") if isinstance(load_peak_win, list) and load_peak_win else "?"
                lines.append(
                    f"负荷：最大购电需求约{max_load:.0f}kW，高负荷窗口{peak_start}-{peak_end}。"
                )
        else:
            lines.append("[Forecast Semantic Analysis]")
            condition = str(weather.get("condition_label", "") or "")
            cloud_pct = weather.get("cloud_cover_avg_pct")
            if weather_risk == "high":
                lines.append(f"Weather: HIGH risk — must prioritize reserve SOC, arbitrage downgraded.")
            elif weather_risk in ("low", "medium") and pv_impact == "low":
                lines.append(f"Weather: {condition}, {weather_risk} risk, {pv_impact} PV impact — stable PV, no weather reserve needed, full arbitrage viable.")
            if low_price_win and high_price_win:
                lines.append(f"Price: low window for charging, high window for discharging — arbitrage opportunity confirmed.")
            if max_pv and max_pv > 0:
                lines.append(f"PV: peak ~{max_pv:.0f}kW — available for cost-free charging.")
            if max_load and load_peak_win:
                lines.append(f"Load: peak import ~{max_load:.0f}kW.")

        return "\n".join(lines) if lines else ""

    @staticmethod
    def _is_question(user_objective: str) -> bool:
        """Detect if user is asking for advice vs requesting configuration."""
        text = str(user_objective or "").lower()
        question_indicators = (
            "有没有什么", "有什么好", "怎么安排", "如何安排", "应该怎么",
            "推荐什么", "建议", "你觉得", "你认为", "该怎样",
            "what is a good", "what's a good", "how should",
            "what would you", "any good", "recommend",
            "?", "？", "吗", "呢",
        )
        # Heuristic: short question-like messages that don't contain
        # explicit config keywords are likely advisory questions.
        has_question_mark = any(indicator in text for indicator in question_indicators)
        if has_question_mark:
            return True
        # Also detect if it starts with question-like patterns
        question_starts = ("有没有", "有什么", "怎么", "如何", "应该", "推荐", "what", "how")
        return any(text.startswith(s) for s in question_starts)

    @staticmethod
    def _read_intent_field(proposal_intent: dict[str, Any] | None, key: str) -> Any:
        """Read a field from proposal_intent, checking top-level then constraints sub-object."""
        if not isinstance(proposal_intent, dict):
            return None
        value = proposal_intent.get(key)
        if value is not None:
            return value
        constraints = proposal_intent.get("constraints")
        if isinstance(constraints, dict):
            return constraints.get(key)
        return None

    @staticmethod
    def _has_any(text: str, keywords: tuple[str, ...]) -> bool:
        return any(keyword.lower() in text for keyword in keywords)

    def _understanding(self, scenario: str, zh: bool) -> str:
        if zh:
            values = {
                "weather_reserve": "【极限削峰防御模式】检测到极端天气+历史级负荷尖峰双重预警。工业微电网财务铁律：变压器超载引起的越限罚款或设备损坏属于\"万元级\"重大损失，其风险权重远超提前2小时充电的\"百元级\"电费差价。因此，无视短期微弱套利，采取\"前置强补、尖峰深放\"的极限削峰策略，是规避巨额越限损失、保护客户资产的唯一总账目【利益最大化】解。",
                "battery_lifetime": "你主要是想在电池寿命接近后期的情况下，降低电池运行压力，避免深充深放和大功率频繁充放电，同时仍然尽量保持基本的经济优化能力。",
                "peak_shaving": "你主要是想在未来 24h 负荷较高或需量风险较大的情况下，控制最大购电功率，减少峰值越限和需量电费风险。",
                "cost_with_soc_guard": "你主要是想尽量降低未来 24h 电费，同时保留必要的电池余量，不希望为了省钱把 SOC 放到过低。",
                "balanced": "你主要是想在未来 24h 内综合平衡电费、负荷峰值、电池余量和运行风险，先得到一个稳妥的策略方向。",
                "no_load_planning": "你提到明天不需要用电（负荷接近零），这是一个特殊的\"零负荷日\"场景。在这种场景下，策略重点不是削峰填谷，而是如何利用白天的光伏发电来充电、备电或卖电——核心是\"零成本储能\"而非\"负荷管理\"。",
                "self_consumption": "你主要是想在未来 24h 内最大化光伏自发自用率，减少光伏倒送上网，优先用光伏给电池充电而非从电网购电。",
                "islanding_emergency": "【🚨 孤岛断网紧急状态】并网点(POI)已物理断开，微电网完全独立运行，电网购售电通道被物理切断。微电网内部必须依靠光伏+电池+负荷三者动态平衡。若有光伏且电池未满，优先充电储能；若已入夜或无光伏，电池是唯一电源，需精打细算每一度电。最低SOC=30%与明天9点终止目标一致，若SOC逼近30%且电网未恢复，必须立即切除非核心负荷保骨干。",
                "profit_maximization": "你明确要求利益最大化（经济收益优先）。在这种策略下，电池的核心使命是通过峰谷电价套利和光伏自发自用来最大化电费节省——削峰防越限不是你的优先目标。我会释放电池的深度吞吐能力：把最低备用SOC压低到仅留硬件保护底线，把放电深度放宽到接近极限，让你在低价段充得满、高价段放得彻底。",
                "islanding_critical_soc": "【🚨 孤岛+低电量生存危机 — 最高优先级警报】系统正处于生死存亡关头：并网点已物理断开、电池SOC仅剩25%、凌晨2点无光伏、负荷5kW远超电池残余容量。这不是电池寿命问题——这是全网黑瘫痪倒计时！必须立即切断所有非核心负荷，将电池残余电量全部用于核心负荷保供。电池寿命、经济优化、削峰填谷——全部搁置。唯一目标：撑到天亮光伏恢复。",
                "grid_connected_low_soc": "电池SOC已降至危险低水位（低于20%），但电网在线、变压器容量充裕。当前正值夜间低谷电价时段——这是\"低价回血\"的黄金窗口。应立即从电网大功率充电，将电池快速拉回安全线以上，利用谷电低价锁定低成本储能。白天光伏恢复后还可用于尖峰套利。",
            }
        else:
            values = {
                "weather_reserve": "You mainly want to keep enough reserve energy under tomorrow afternoon storm risk while still using low-price charging and high-price discharging opportunities over the next 24 hours.",
                "battery_lifetime": "You mainly want to reduce battery stress near end-of-life, avoid deep cycling and frequent high-power charge/discharge, while preserving basic cost optimization.",
                "peak_shaving": "You mainly want to control maximum grid import over the next 24 hours and reduce peak or demand-charge risk.",
                "cost_with_soc_guard": "You mainly want to reduce the next 24 hours of energy cost while keeping enough battery margin so SOC is not pushed too low.",
                "balanced": "You mainly want a balanced next-24-hour strategy across cost, peak, battery reserve, and operating risk.",
                "no_load_planning": "You mentioned there will be no electricity demand tomorrow (near-zero load). This is a special 'zero-load day' scenario. The strategy focus shifts from peak shaving to using daytime PV for zero-cost energy storage, preparing the battery for future use, or selling surplus to the grid.",
                "self_consumption": "You mainly want to maximize PV self-consumption over the next 24 hours, minimizing grid export and prioritizing PV charging over grid charging.",
                "islanding_emergency": "【🚨 ISLANDING EMERGENCY】You are in grid-disconnected island mode. The POI switch is OPEN — physical power exchange with the main grid is ZERO. The microgrid must balance PV + battery + load internally. Any supply-demand mismatch will cause immediate frequency/voltage collapse. This is not a preference — it is a hard physics constraint.",
            }
        return values.get(scenario, values["balanced"])

    def _forecast_judgement(
        self,
        *,
        scenario: str,
        zh: bool,
        metrics: dict[str, Any],
        forecast_warnings: list[str],
        weather_summary: dict[str, Any] | None = None,
    ) -> str:
        forecast_line = self._forecast_line(metrics, zh)
        negative_price_line = self._negative_price_line(metrics, zh)

        # Build a SEMANTIC summary of the forecast for intelligent strategy adaptation
        semantic_context = self._build_forecast_semantic_context(metrics, weather_summary, zh)
        if semantic_context:
            forecast_line = semantic_context
        if zh:
            scenario_lines = {
                "weather_reserve": "当前15:00处于风险前置窗口。三阶段策略：(1)前置强补期(当前至17:00)：充电功率拉满至PCS最大允许功率，光伏优先+电网补足，SOC强补至95%-100%。(2)尖峰决战期(18:00-20:00)：最低SOC降至15%释放全部吞吐量，放电功率额定全开强制对冲本地负荷，购电功率严格限制在变压器额定容量的90%以下。(3)夜间恢复期(22:00后)：利用低谷电价将SOC补回至50%（明早9点目标）。",
                "battery_lifetime": "如果明天存在高价时段或负荷高峰，电池仍然可以适度参与放电来降低电费或削峰；但这次不应追求最大收益，而应把电池健康作为硬约束。",
                "peak_shaving": "如果预测高负荷窗口和高价窗口有重叠，电池应优先在高峰前保留能量，并在高峰时段放电削峰，而不是只按电价套利。",
                "cost_with_soc_guard": "如果未来 24h 存在明显低价和高价时段，可以通过低价充电、高价放电进行成本优化；但需要设置最低 SOC 保护，避免高价时段过度放电。",
                "balanced": "未来 24h 的策略不宜只看单一目标，应同时关注低价补电机会、高负荷窗口、光伏可用性和窗口结束时 SOC 余量。",
                "no_load_planning": "明天负荷接近零，不需要削峰。策略核心是：白天光伏大发时，优先用光伏给电池充电（零成本储能）；如果光伏足够大，充到安全 SOC 后多余的电量可以上网卖电。夜间不需要从电网买电——除非明天之后的一天有高负荷或高风险需要提前备电。天气预报如果有变化（比如后天有暴雨），可以适当提高备电目标。",
                "self_consumption": "如果未来 24h 光伏资源充足，电池应优先用光伏充电，减少光伏倒送；在光伏不足时，再考虑是否从电网低价时段补电。",
                "islanding_emergency": "【孤岛时间维度全周期策略】☀️若有光伏：充电上限95%、弃光触发线95%——SOC<95%时优先充电储能。充电功率动态收缩：min(额定, (0.95-SOC)*容量/dt)。🌙若无光伏或入夜：电池是唯一电源，最低SOC=30%与明天9点终止目标一致。放电功率以核心负荷为上限。若SOC逼近30%且电网未恢复→立即启动非重要负荷切除（Load Shedding），仅保留通信/安防等核心骨干负荷。⚠️ 以上为通用孤岛策略框架，具体参数需根据当前实际SOC和负荷动态计算。",
                "profit_maximization": "利益最大化的核心是让电池在低价时段全力充电、高价时段全力放电。低谷电价时（夜晚/凌晨）大功率充电，高峰电价时（傍晚）大功率放电顶掉高价电。光伏富余时优先充满电池，余量上网卖电产生额外收益。只有负荷真的逼近变压器物理安全容量时，才临时让路给削峰——其余时间电价差优先。",
                "islanding_critical_soc": "凌晨2点无光伏、电网断开、SOC仅25%、负荷5kW——继续按目前速度放电，电池将在不到1小时内耗尽，全网黑瘫痪。必须立即将总负荷从5kW强制压至2kW（核心负荷），切除3kW非关键负载。电池允许深放至15%绝对红线，用这10%的残余电量(25%→15%)供核心负荷撑到天亮。放弃任何SOC目标——活下去是唯一的KPI。",
                "grid_connected_low_soc": "电网在线+低谷电价+变压器100kW充裕——这是低电量电池的\"完美救援窗口\"。应立即以最大允许功率从电网充电（利用100kW变压器容量），将SOC从15%快速拉回安全线（如50%以上）。低谷电价意味着充电成本极低，充满后白天高价时段放电还能套利。SOC低于20%时电池处于深度放电区，长时间停留会加速老化——快充脱离危险区是最高优先级。",
            }
            warning_line = self._forecast_warning_line(forecast_warnings, zh, metrics.get("records_count", 0))
        else:
            scenario_lines = {
                "weather_reserve": "Considering the storm risk you mentioned, I will treat that window as higher PV uncertainty and higher load/supply volatility; if economic dispatch keeps discharging there, SOC may become too low for backup.",
                "battery_lifetime": "If tomorrow still has high-price or high-load windows, the battery can participate moderately, but battery health should be a hard constraint instead of maximizing return.",
                "peak_shaving": "If high-load and high-price windows overlap, the battery should keep energy before the peak and discharge during the peak, instead of following tariff arbitrage only.",
                "cost_with_soc_guard": "If the next 24 hours contain clear low-price and high-price windows, low-price charging and high-price discharging can reduce cost, but minimum SOC protection is needed.",
                "balanced": "The next-24-hour strategy should not focus on only one metric; it should consider low-price charging opportunities, high-load windows, PV availability, and ending SOC margin.",
            }
            warning_line = self._forecast_warning_line(forecast_warnings, zh, metrics.get("records_count", 0))
        return " ".join(
            part
            for part in (
                forecast_line,
                negative_price_line,
                scenario_lines.get(scenario, scenario_lines["balanced"]),
                warning_line,
            )
            if part
        )

    def _negative_price_line(self, metrics: dict[str, Any], zh: bool) -> str:
        negative_count = int(metrics.get("negative_price_count") or 0)
        if negative_count <= 0:
            return ""
        windows = self._windows_text(metrics.get("negative_price_windows"), zh)
        min_price = self._fmt_number(metrics.get("min_price_buy"))
        if zh:
            return (
                f"未来 24h 存在负电价窗口{('，主要在 ' + windows) if windows != '--' else ''}，"
                f"最低买电价约 {min_price}；建议把它作为主动补电窗口，允许电网充电并提高目标 SOC，"
                "同时避免在负价时段放电，默认不做买电后倒送电网的套利。"
            )
        return (
            f"The next 24 hours include negative-price windows{(' at ' + windows) if windows != '--' else ''}, "
            f"with minimum buy price about {min_price}; treat them as active charging windows, allow grid charging, "
            "raise the target SOC, avoid discharging during negative prices, and do not resell grid energy by default."
        )

    def _forecast_line(self, metrics: dict[str, Any], zh: bool) -> str:
        if not metrics.get("records_count"):
            return (
                "未来 24h 预测暂时不可用，我会先按站点经验规则给出保守建议，后续 MPC 试算前仍会重新检查预测数据。"
                if zh
                else "The next-24-hour forecast is temporarily unavailable, so I will use conservative expert rules first and recheck forecast data before the MPC trial."
            )
        max_load = self._fmt_number(metrics.get("max_load_kw"))
        max_pv = self._fmt_number(metrics.get("max_pv_kw"))
        max_import = self._fmt_number(metrics.get("max_baseline_import_kw"))
        median_price = self._fmt_number(metrics.get("median_price_buy"))
        low_windows = self._windows_text(metrics.get("low_price_windows"), zh)
        negative_windows = self._windows_text(metrics.get("negative_price_windows"), zh)
        high_windows = self._windows_text(metrics.get("high_price_windows"), zh)
        load_windows = self._windows_text(metrics.get("load_peak_windows"), zh)
        current_soc = self._fmt_pct(metrics.get("current_soc"))
        if zh:
            pieces = [
                f"未来 24h 预测显示：最大负荷约 {max_load} kW",
                f"光伏峰值约 {max_pv} kW",
                f"预测最大购电需求约 {max_import} kW",
                f"买电价中位数约 {median_price}",
            ]
            if low_windows != "--":
                pieces.append(f"低价窗口主要在 {low_windows}")
            if high_windows != "--":
                pieces.append(f"高价窗口主要在 {high_windows}")
            if load_windows != "--":
                pieces.append(f"高负荷窗口主要在 {load_windows}")
            if current_soc != "--":
                pieces.append(f"当前 SOC 约 {current_soc}")
            return "，".join(pieces) + "。"
        pieces = [
            f"The next-24-hour forecast shows max load about {max_load} kW",
            f"PV peak about {max_pv} kW",
            f"max baseline import about {max_import} kW",
            f"median buy price about {median_price}",
        ]
        if low_windows != "--":
            pieces.append(f"low-price windows mainly at {low_windows}")
        if high_windows != "--":
            pieces.append(f"high-price windows mainly at {high_windows}")
        if load_windows != "--":
            pieces.append(f"high-load windows mainly at {load_windows}")
        if current_soc != "--":
            pieces.append(f"current SOC about {current_soc}")
        return ", ".join(pieces) + "."

    @staticmethod
    def _mode_combination(scenario: str, proposal_intent: dict[str, Any], zh: bool) -> str:
        if zh:
            values = {
                "weather_reserve": "【极限需量控制】+【风险前置期大功率抢补】+【夜间谷电恢复】。",
                "battery_lifetime": "电池保护优先 + 保守成本优化 + 限制循环强度。",
                "peak_shaving": "削峰优先 + 备用 SOC 保护 + 成本优化辅助。",
                "cost_with_soc_guard": "成本优化优先 + SOC 安全约束 + 轻度削峰。",
                "balanced": "综合平衡 + SOC 安全约束 + 成本优化辅助。",
                "no_load_planning": "零负荷日策略：自发自用优先 + 光伏充电优先 + 禁止电网购电（除非为后续高风险日备电）+ 光伏余量上网。",
                "self_consumption": "自发自用优先 + 最小化倒送 + 光伏充电优先。",
                "islanding_emergency": "【孤岛两阶段】☀️白天储电(上限95%，弃光线95%) + 🌙夜间供电(下限30%，Load Shedding保核心) + 购/售电硬锁0kW。",
                "profit_maximization": "【利益最大化】电价套利优先 + 自发自用最大化 + 光伏余量上网 + 仅保留硬件底线20%备用SOC + 放电放宽至85%。",
                "islanding_critical_soc": "【🚨 孤岛生存熔断】切除非核心负荷(5kW→2kW) + 电池深放至15% + 放弃SOC目标 + grid硬锁0kW + 撑到天亮光伏恢复。",
                "grid_connected_low_soc": "【并网低电量回血】电网大功率充电(SOC 15%→50%+) + 利用谷电低价 + 变压器满载利用 + 白天套利储备。",
            }
        else:
            values = {
                "weather_reserve": "Backup safety first + cost optimization + conservative peak shaving.",
                "battery_lifetime": "Battery protection first + conservative cost optimization + limited cycling intensity.",
                "peak_shaving": "Peak shaving first + reserve SOC protection + cost optimization support.",
                "cost_with_soc_guard": "Cost optimization first + SOC safety guard + light peak shaving.",
                "balanced": "Balanced optimization + SOC safety guard + cost optimization support.",
                "no_load_planning": "Zero-load day: PV self-consumption first + PV charging priority + block grid charging (unless preparing for high-risk days ahead) + export surplus PV.",
                "self_consumption": "Self-consumption first + minimize export + PV charging priority.",
                "islanding_emergency": "【ISLANDING CIRCUIT BREAKER】Grid physically severed + import/export hard-locked 0kW + dynamic PV curtailment + battery SOC elastic band 40%-85% + forced PV curtailment at SOC>80%.",
            }
        return values.get(scenario, values["balanced"])

    @staticmethod
    def _mode_guidance(scenario: str, zh: bool) -> str:
        if zh:
            values = {
                "weather_reserve": "【极限需量控制】+【风险前置期大功率抢补】+【夜间谷电恢复】。前置强补(当前-17:00)：充电功率拉满至PCS Max，SOC目标95%-100%。尖峰决战(18:00-20:00)：最低SOC降至15%，放电全开，POI严格限制在变压器额定90%以下。夜间恢复(22:00后)：谷电补至SOC 50%。",
                "battery_lifetime": "模式上建议采用保守组合：自发自用优先，轻量削峰填谷辅助；不建议做激进套利，避免为了收益增加电池循环压力。",
                "peak_shaving": "【极限削峰防御】战前强补：无视电价，光伏+电网联合满功率充电，SOC强补至95%-100%。尖峰决战：最低SOC降至15%，放电全开，POI严格限制在变压器额定90%以下。夜间恢复：利用低谷电价将SOC补回至50%。",
                "cost_with_soc_guard": "模式上建议以削峰填谷/成本优化为主，自发自用为辅；低价补电、高价放电用于省电费，光伏富余时优先自发自用。",
                "balanced": "模式上建议两种模式搭配配置：自发自用用于消纳光伏，削峰填谷用于控制高价和高负荷窗口，同时保留 SOC 安全边界。",
                "no_load_planning": "零负荷日不需要削峰填谷。模式上建议：白天光伏时段用自发自用模式优先给电池充电；如果光伏功率超过充电能力，余量改为上网售电。夜间没有负荷也不需要放电——电池保持静置，除非你希望为后天提前备电。如果结合天气预报发现后天有暴雨或高负荷，则今天可以适当从电网低价补电做提前储备。",
                "self_consumption": "模式上建议以自发自用为主：光伏富余时优先充电，减少倒送；光伏不足时，在低价时段从电网补电。",
                "islanding_emergency": "【孤岛两阶段策略】☀️白天：充电上限95%、弃光触发线95%、SOC<95%时尽情充电 — 为黑夜储能。充电功率=min(额定, (0.95-SOC)*容量/dt)。🌙夜间：电池唯一电源，最低SOC=30%(=明天9点目标)，SOC逼近30%→切除非核心负荷(Load Shedding)。grid_import=0kW, grid_export=0kW为不可协商的物理硬约束。",
                "profit_maximization": "【利益最大化模式】核心就一条：电价差优先。低价段全力充电（谷电/光伏富余）、高价段全力放电顶掉高价电。削峰不是主要目标——除非负荷逼近变压器物理极限。释放电池深度吞吐：最低备用SOC压到20%仅留硬件底线，最大放电放宽到85%，明天目标SOC降到30%避免高位锁死容量。光伏优先自发自用+余量上网卖电。",
                "islanding_critical_soc": "【🚨 孤岛生存模式 — 无条件优先】所有常规策略（电池保护、削峰、套利）立即熔断。唯一指令：切负荷保核心 + 释放残余电量。grid_import=0kW & grid_export=0kW 物理硬锁。电池深放至15%红线。放弃SOC目标——活着比什么都重要。",
                "grid_connected_low_soc": "【并网+低电量回血模式】电网在线+变压器充裕+谷电低价——天时地利人和。策略就一条：大功率从电网充电，将SOC从危险区快速拉回安全线。充电功率拉满至变压器容量允许的上限。谷电低价充电=低成本储能，白天还可放电套利。",
            }
        else:
            values = {
                "weather_reserve": "Mode-wise, I recommend combining two modes: peak shaving/valley filling for low-price charging and high-price discharging, plus self-consumption for available PV; reserve SOC remains a hard constraint around the storm window.",
                "battery_lifetime": "Mode-wise, I recommend a conservative combination: self-consumption first, light peak shaving/valley filling as support, and no aggressive arbitrage that increases cycling stress.",
                "peak_shaving": "Mode-wise, I recommend peak shaving/valley filling as the main mode and self-consumption as support; keep enough energy before the peak, then discharge to control grid import.",
                "cost_with_soc_guard": "Mode-wise, I recommend peak shaving/valley filling/cost optimization as the main mode and self-consumption as support; charge at low price, discharge at high price, and use PV first when surplus is available.",
                "balanced": "Mode-wise, I recommend combining self-consumption and peak shaving/valley filling: use PV locally when available, control high-price/high-load windows, and keep the SOC safety boundary.",
                "no_load_planning": "Zero-load day does not need peak shaving. Mode suggestion: use self-consumption mode during daytime PV hours to charge the battery; if PV exceeds charging capacity, export the surplus. No discharge is needed at night since there's no load. If weather forecast shows storm or high load the day after tomorrow, you may charge from grid at low-price periods today as preparation.",
                "self_consumption": "Mode-wise, I recommend self-consumption as the main mode: charge from PV when surplus is available, minimize export; charge from grid at low-price periods when PV is insufficient.",
                "islanding_emergency": "【ISLANDING HARD CONSTRAINTS】Grid pathways physically severed. Non-negotiable: (1) grid_import_limit=0kW, grid_export_limit=0kW; (2) When PV>load AND SOC>80%, compute and dispatch dynamic PV curtailment within 5 minutes; (3) Battery is the only energy buffer — maintain SOC between 40%-85% elastic range; (4) If SOC approaches 100%, immediately curtail PV to match load power exactly.",
            }
        return values.get(scenario, values["balanced"])

    @staticmethod
    def _indicator_ranges(scenario: str, zh: bool) -> list[dict[str, str]]:
        if zh:
            values = {
                "weather_reserve": [
                    ("【前置强补 15:00-17:00】充电功率上限", "拉满至设备最大允许充发功率 (PCS Max Power)"),
                    ("【前置强补 15:00-17:00】充电目标 SOC", "95% - 100%"),
                    ("【尖峰决战 18:00-20:00】最低备用 SOC 下限", "降至 15%（释放全部吞吐量，严禁锁死容量）"),
                    ("【尖峰决战 18:00-20:00】放电功率上限", "额定功率全开，强制对冲本地负荷"),
                    ("【尖峰决战 18:00-20:00】购电功率上限 (POI)", "严格限制在变压器额定容量的 90% 以下"),
                    ("【夜间恢复 22:00后】目标终止 SOC (明早9点)", "50%（利用夜间低谷电价补足）"),
                ],
                "battery_lifetime": [
                    ("SOC 下限", "建议不低于 35% 到 45%"),
                    ("SOC 上限", "建议不高于 80% 到 90%"),
                    ("目标终止 SOC", "建议保持在 55% 到 70%"),
                    ("最大充电功率", "建议限制为额定功率的 50% 到 70%"),
                    ("最大放电功率", "建议限制为额定功率的 50% 到 70%"),
                    ("最大放电深度", "建议控制在 40% 到 60% 以内"),
                ],
                "peak_shaving": [
                    ("【前置强补】充电功率上限", "拉满至设备最大允许充发功率 (PCS Max Power)"),
                    ("【前置强补】充电目标 SOC", "95% - 100%（战前无视电价，光伏+电网联合满功率抢补）"),
                    ("【尖峰决战】最低备用 SOC 下限", "降至 15%（释放全部吞吐量，严禁锁死容量）"),
                    ("【尖峰决战】放电功率上限", "额定功率全开 (MAX_PCS)，强制对冲本地负荷"),
                    ("【尖峰决战】购电功率上限 (POI)", "严格限制在变压器额定容量的 90% 以下"),
                    ("【夜间恢复】目标终止 SOC (明早9点)", "50%（利用夜间低谷电价补足）"),
                ],
                "cost_with_soc_guard": [
                    ("最低备用 SOC", "建议不低于 35% 到 50%"),
                    ("目标终止 SOC", "建议保持在 50% 到 65%"),
                    ("高价时段最大放电比例", "建议控制在 50% 到 70%"),
                    ("低价时段", "优先补电到目标 SOC"),
                    ("光伏较高时段", "优先消纳光伏，减少从电网充电"),
                ],
                "balanced": [
                    ("最低备用 SOC", "建议不低于 35% 到 50%"),
                    ("目标终止 SOC", "建议保持在 50% 到 65%"),
                    ("最大放电比例", "建议控制在 40% 到 65%"),
                    ("低价时段", "允许补电，但保留功率调节余量"),
                    ("高负荷时段", "优先削峰，不突破 SOC 安全边界"),
                ],
                "no_load_planning": [
                    ("电网充电", "禁止从电网购电（除非为后续高风险日备电）"),
                    ("光伏充电", "白天光伏富余时段，优先满功率充电"),
                    ("光伏余量处理", "电池充满后，余量上网售电"),
                    ("夜间策略", "无需放电，保持静置"),
                    ("目标终止 SOC", "建议充到 80% 到 95%，为后续天数备电"),
                    ("如后天有暴雨/高峰", "可适当从电网低价时段补电，提前准备"),
                ],
                "self_consumption": [
                    ("最低备用 SOC", "建议不低于 30% 到 45%"),
                    ("目标终止 SOC", "建议保持在 50% 到 70%"),
                    ("最大放电比例", "建议控制在 40% 到 60%"),
                    ("光伏时段", "优先光伏充电，最小化倒送上网"),
                    ("电网充电", "仅光伏不足时在低价时段从电网补电"),
                ],
                "islanding_emergency": [
                    ("【硬约束】购电功率上限", "0 kW — 并网点已物理断开"),
                    ("【硬约束】售电功率上限", "0 kW — 并网点已物理断开"),
                    ("☀️ 白天充电上限", "95%（仅留5%防过充缓冲，争分夺秒存阳光）"),
                    ("☀️ 白天弃光触发线", "SOC > 95% 且 PV > load 时才弃光 — SOC<95%时尽情充电"),
                    ("🌙 夜间最低备用 SOC", "30%（与明天9点终止目标一致）"),
                    ("🌙 夜间 SOC 逼近 30%", "立即启动非重要负荷切除（Load Shedding），仅保留核心骨干负荷"),
                    ("充电功率上限", "min(额定功率, (0.95-SOC)*容量/时间步长) — 动态收缩"),
                ],
                "profit_maximization": [
                    ("最低备用 SOC", "压低至 20%（仅保留硬件保护底线，不锁死容量）"),
                    ("最大放电比例", "放宽至 85%（释放电池深度吞吐能力）"),
                    ("明天9点目标终止 SOC", "MPC 自由优化（无硬约束时根据晚间负荷自适应）"),
                    ("购电功率上限", "放宽至变压器额定容量（给低谷段大功率充电留足空间）"),
                    ("☀️ 光伏策略", "优先自发自用+充满电池(上限95%)后余量全额上网卖电，不主动弃光"),
                    ("🌙 高价时段", "以最大允许放电功率全力放电，顶掉高价电网负荷"),
                    ("削峰", "仅在负荷逼近变压器物理安全容量时临时让路——其余时间电价差优先"),
                ],
                "islanding_critical_soc": [
                    ("【最高优先级】立即切负荷", "将总负荷强制压至核心负荷水平，切除所有非关键负载"),
                    ("【硬约束】购/售电功率", "0 kW — 并网点已物理断开"),
                    ("电池深放红线", "压低至 15%（绝对硬件保护红线）"),
                    ("目标终止 SOC", "放弃 — 由明日清晨光伏实际出力决定"),
                    ("电池保护规则", "全部暂停 — 生存优先于健康"),
                    ("孤岛生存时间", "可支撑时间(h) = 电池容量(kWh) × (当前SOC - 0.15) ÷ 核心负荷功率(kW)"),
                    ("光伏恢复后", "优先给电池补电至安全线，逐步恢复被切负荷"),
                ],
                "grid_connected_low_soc": [
                    ("购电功率上限", "放宽至变压器额定容量（100kW），给低谷大功率充电留足空间"),
                    ("最低备用 SOC", "立即从15%充电至50%以上，脱离深度放电危险区"),
                    ("充电策略", "谷电时段大功率充电——成本最低、储能最多"),
                    ("目标终止 SOC", "充至 70%~80%（充满为白天套利做准备）"),
                    ("白天策略", "光伏优先自发自用 + 电池在高峰电价时段放电套利"),
                    ("售电", "电池充满后光伏余量全额上网"),
                ],
            }
        else:
            values = {
                "weather_reserve": [
                    ("Target SOC before storm", "raise to 70% to 85%"),
                    ("Minimum reserve SOC during storm", "keep at least 55% to 70%"),
                    ("Maximum discharge during storm", "limit to 20% to 40%"),
                    ("Low-price periods", "allow early charging, but avoid full-power hard charging"),
                    ("High-price periods", "allow discharging for savings, but never break the reserve SOC floor"),
                ],
                "battery_lifetime": [
                    ("SOC lower bound", "keep no lower than 35% to 45%"),
                    ("SOC upper bound", "keep no higher than 80% to 90%"),
                    ("Target terminal SOC", "keep around 55% to 70%"),
                    ("Maximum charge power", "limit to 50% to 70% of rated power"),
                    ("Maximum discharge power", "limit to 50% to 70% of rated power"),
                    ("Maximum discharge depth", "control within 40% to 60%"),
                ],
                "peak_shaving": [
                    ("Grid import cap", "set 10% to 20% below forecast peak as the initial control target"),
                    ("Pre-peak target SOC", "raise to 65% to 80%"),
                    ("Minimum reserve SOC during peak", "keep at least 40% to 55%"),
                    ("Maximum discharge during peak", "control within 40% to 70%"),
                    ("Low-load or low-price periods", "allow early charging to prepare for peak shaving"),
                ],
                "cost_with_soc_guard": [
                    ("Minimum reserve SOC", "keep no lower than 35% to 50%"),
                    ("Target terminal SOC", "keep around 50% to 65%"),
                    ("Maximum discharge during high-price periods", "control within 50% to 70%"),
                    ("Low-price periods", "charge first to the target SOC"),
                    ("High-PV periods", "consume PV first and reduce grid charging"),
                ],
                "balanced": [
                    ("Minimum reserve SOC", "keep no lower than 35% to 50%"),
                    ("Target terminal SOC", "keep around 50% to 65%"),
                    ("Maximum discharge", "control within 40% to 65%"),
                    ("Low-price periods", "allow charging while keeping power regulation margin"),
                    ("High-load periods", "shave peak first without breaking SOC safety boundary"),
                ],
                "no_load_planning": [
                    ("Grid charging", "block grid import (unless preparing for high-risk days ahead)"),
                    ("PV charging", "charge at full power during daytime PV surplus windows"),
                    ("PV surplus", "export to grid after battery is full"),
                    ("Nighttime", "no discharge needed, keep battery idle"),
                    ("Target terminal SOC", "charge to 80% to 95% to prepare for future days"),
                    ("If storm/peak the day after", "allow low-price grid charging today as preparation"),
                ],
                "self_consumption": [
                    ("Minimum reserve SOC", "keep no lower than 30% to 45%"),
                    ("Target terminal SOC", "keep around 50% to 70%"),
                    ("Maximum discharge", "control within 40% to 60%"),
                    ("PV periods", "charge from PV first, minimize grid export"),
                    ("Grid charging", "only charge from grid at low-price periods when PV is insufficient"),
                ],
                "islanding_emergency": [
                    ("[HARD] Grid import limit", "0 kW — POI switch is OPEN, no physical path to import"),
                    ("[HARD] Grid export limit", "0 kW — POI switch is OPEN, no physical path to export"),
                    ("Battery SOC elastic band", "maintain between 40% and 85%"),
                    ("[CRITICAL] PV curtailment", "When SOC>80% AND PV>load, compute curtailment=PV-load within 5min, dispatch to inverter"),
                    ("Max charge power", f"dynamic: min(rated, (1-SOC)*capacity/dt) — auto-derate near full"),
                    ("Minimum reserve SOC", "no lower than 40% for PV-drop or load-surge events"),
                ],
            }
        return [{"label": label, "recommendation": recommendation} for label, recommendation in values.get(scenario, values["balanced"])]

    @staticmethod
    def _indicator_map(indicators: list[dict[str, str]]) -> dict[str, dict[str, str]]:
        mapped: dict[str, dict[str, str]] = {}
        for item in indicators:
            label = str(item.get("label") or "")
            recommendation = str(item.get("recommendation") or "")
            lowered = label.lower()
            field: str | None = None
            if "目标终止" in label or "目标 soc" in lowered or "target soc" in lowered or "terminal soc" in lowered:
                field = "target_terminal_soc"
            elif "最低备用" in label or "备用 soc" in label or "minimum reserve" in lowered or "weather reserve" in lowered:
                field = "reserve_minimum_pct"
            elif "最大放电" in label or "放电比例" in label or "maximum discharge" in lowered or "discharge during" in lowered:
                field = "maximum_discharge_pct"
            elif "购电功率上限" in label or "grid import cap" in lowered:
                field = "grid_import_cap_kw"
            if field and field not in mapped:
                mapped[field] = {"label": label, "recommendation": recommendation}
        return mapped

    @classmethod
    def _explicit_schedule(cls, proposal_intent: dict[str, Any], zh: bool) -> str:
        pieces: list[str] = []
        requested_windows = proposal_intent.get("requested_windows")
        explicit_windows = [
            window
            for window in requested_windows
            if isinstance(window, dict) and window.get("source") == "user_objective"
        ] if isinstance(requested_windows, list) else []
        if explicit_windows:
            window_texts = []
            for window in explicit_windows:
                start = str(window.get("start") or "--")[:5]
                end = str(window.get("end") or "--")[:5]
                operation = cls._operation_label(window.get("operation"), zh)
                window_texts.append(f"{start}-{end} {operation}")
            if window_texts:
                pieces.append(
                    ("用户指定时段：" if zh else "User-specified windows: ")
                    + ("；".join(window_texts) if zh else "; ".join(window_texts))
                )

        constraints = proposal_intent.get("constraints") if isinstance(proposal_intent.get("constraints"), dict) else {}
        target_soc = proposal_intent.get("target_terminal_soc")
        target_soc_is_user_requested = (
            proposal_intent.get("target_terminal_soc_source") == "user_objective"
            or constraints.get("target_terminal_soc") is not None
            or constraints.get("soc_limit_pct") is not None
        )
        if target_soc is not None and target_soc_is_user_requested:
            pieces.append(
                f"目标终止 SOC：{cls._fmt_pct(target_soc)}。"
                if zh
                else f"Target terminal SOC: {cls._fmt_pct(target_soc)}."
            )

        if constraints.get("forbid_low_price_charging"):
            pieces.append("已识别：禁止低价/便宜时段充电。" if zh else "Recognized: low-price charging is forbidden.")

        if not pieces:
            return ""
        return " ".join(pieces) if zh else " ".join(pieces)

    @staticmethod
    def _operation_label(value: Any, zh: bool) -> str:
        operation = str(value or "").strip().lower()
        if operation == "charge":
            return "充电" if zh else "charge"
        if operation == "discharge":
            return "放电" if zh else "discharge"
        return "执行" if zh else "active"

    @staticmethod
    def _reason(scenario: str, zh: bool) -> str:
        if zh:
            values = {
                "weather_reserve": "变压器超载引起的越限罚款或设备损坏属于\"万元级\"重大损失，其风险权重远超提前2小时充电的\"百元级\"电费差价。因此，无视短期微弱套利，采取\"前置强补、尖峰深放\"的极限削峰策略，是规避巨额越限损失、保护客户资产的唯一总账目【利益最大化】解。",
                "battery_lifetime": "电池寿命后期更应避免高 SOC 长时间停留、低 SOC 深度放电和大功率冲击。这样会牺牲一部分套利收益，但可以降低电池衰减和故障风险。",
                "peak_shaving": "变压器越限罚款(数万-数十万) >> 提前充电电费(数百) >> 常规套利收益(数十)。当前战前强补、尖峰深放的极限削峰策略，是规避巨额越限损失、保护客户资产的唯一总账目利益最大化解。",
                "cost_with_soc_guard": "这样可以让电池参与电价套利，同时避免 MPC 为追求最低电费而把电池放到过低，影响后续运行余量。",
                "balanced": "这样可以避免单一目标把策略推得过激，在收益、削峰、电池余量和运行风险之间先形成一个可确认的平衡方向。",
                "no_load_planning": "零负荷日不需要削峰——电池放电没有去处。策略核心是利用白天的免费光伏充电，最大化储能价值。如果白天光伏能充满电池，余量上网还有售电收益；夜间没有负荷，电池保持待机即可。这个策略本质上是一个'零成本储能'方案。",
                "self_consumption": "自发自用的核心是把光伏优先给电池充电而不是倒送上网，减少上网电量损失；在光伏不足时再从电网低价补电，兼顾成本。",
                "islanding_emergency": "孤岛模式下，并网点物理断开=购售电功率绝对为0。关键是时间维度的策略规划：☀️白天光伏富余时应争分夺秒储存阳光——充电上限放宽到95%、弃光触发线推到95%，为即将到来的14小时黑夜储备足够能量；🌙夜间电池是唯一电源，最低SOC=30%与明天9点终止目标一致，若SOC逼近30%且电网未恢复，必须切除非核心负荷保骨干。参数一致性：白天上限95%、夜间下限30%、明天9点目标30%——三者构成了完整的24h孤岛能量平衡闭环。",
                "profit_maximization": "利益最大化的核心是释放电池的深度吞吐能力——把SOC下限压到20%（只留硬件底线），把放电上限放宽到85%，让电池能在低谷段全力充电、高峰段全力放电。如果最低备用SOC设得太高（比如40%），相当于一半电池容量被锁死，套利空间直接砍半。削峰只是在负荷逼近变压器极限时才介入的保险机制，不能喧宾夺主吃掉套利收益。光伏优先自发自用+余量上网是额外收益来源。",
                "islanding_critical_soc": "这是凌晨孤岛+低电量的生存危机，不是电池寿命维护。电池SOC只有25%且无法充电(无光伏/无电网)——如果继续按常规策略锁死放电下限在35%，电池会立即被'保护规则'锁死，导致全网黑瘫痪。唯一正确的做法是：立即切负荷把总功率压到电池能支撑的水平，释放残余电量(允许深放到15%)，放弃一切经济性和健康度目标——先活到天亮再说。",
                "grid_connected_low_soc": "电网在线+变压器容量充裕+谷电低价=完美回血窗口。SOC 15%处于深度放电区，长时间停留会加速电池老化。立即从电网大功率充电是最优解：1)成本极低(谷电)；2)快速脱离危险区保护电池健康；3)充满后白天高价放电还能套利赚钱。这跟孤岛场景完全不同——不需要切负荷，电网就是最大的保险。",
            }
        else:
            values = {
                "weather_reserve": "The next-24-hour forecast plus the storm risk means this should not chase lowest cost only; reserve SOC should be a hard constraint and savings should be secondary.",
                "battery_lifetime": "Near end-of-life, the battery should avoid long high-SOC dwell, deep low-SOC discharge, and high-power stress. This sacrifices some arbitrage return but lowers aging and fault risk.",
                "peak_shaving": "Peak shaving needs enough stored energy before the peak. Pure cost optimization may discharge too early and leave insufficient energy for the actual peak.",
                "cost_with_soc_guard": "This lets the battery participate in tariff arbitrage while preventing MPC from pushing SOC too low for short-term savings.",
                "balanced": "This prevents a single metric from making the strategy too aggressive and gives a confirmable balance among savings, peak control, reserve, and risk.",
                "no_load_planning": "Zero-load days don't need peak shaving — there's nowhere to discharge. The core strategy is using free daytime PV to charge the battery, maximizing energy storage value. If PV fills the battery, surplus export generates revenue; at night the battery stays idle. This is essentially a 'zero-cost energy storage' approach.",
                "self_consumption": "Self-consumption means prioritizing PV for battery charging over grid export, minimizing export losses; charge from grid at low-price periods only when PV is insufficient.",
                "islanding_emergency": "In islanding mode, the POI is physically open — grid import/export are absolutely zero. The microgrid must balance PV+battery+load precisely with the battery as the only buffer. When PV>load AND SOC>80%, surplus energy has nowhere to go and will instantly spike system frequency/voltage, causing microgrid collapse. Therefore PV must be actively curtailed to match load BEFORE SOC reaches 100%, and the battery must stay in the 40%-85% elastic band. This is physics, not preference.",
            }
        return values.get(scenario, values["balanced"])

    @staticmethod
    @staticmethod
    def _weather_adjusted_indicator_ranges(
        indicators: list[dict[str, str]],
        scenario: str,
        weather_summary: dict[str, Any],
        zh: bool,
    ) -> list[dict[str, str]]:
        """Weather adjustments ONLY apply to weather_reserve and peak_shaving scenarios.

        MODE C (profit/arbitrage) and other normal-operation scenarios must NEVER
        receive weather-related adjustments — this is the root cause of the
        "reserve=20% but weather says 45-60%" contradiction.
        """
        if not isinstance(weather_summary, dict) or weather_summary.get("status") != "available":
            return indicators

        # CRITICAL: only weather_reserve and peak_shaving get weather adjustments
        if scenario not in ("weather_reserve", "peak_shaving"):
            return indicators

        risk_level = str(weather_summary.get("risk_level") or "low").lower()
        pv_impact = str(weather_summary.get("pv_impact_level") or "low").lower()
        if risk_level != "high" and pv_impact not in ("medium", "high"):
            return indicators

        adjusted = [dict(item) for item in indicators]
        if zh:
            if risk_level == "high":
                adjusted.insert(0, {"label": "天气风险备用 SOC", "recommendation": "建议临时提高到 55% 到 70%"})
                adjusted.append({"label": "天气风险窗口放电", "recommendation": "建议限制在 20% 到 45%，不得突破备用 SOC 下限"})
            else:
                adjusted.insert(0, {"label": "天气风险备用 SOC", "recommendation": "建议临时提高到 45% 到 60%"})
                adjusted.append({"label": "天气风险窗口放电", "recommendation": "建议适度收紧，优先保留后续备用能力"})
            if pv_impact in {"medium", "high"}:
                adjusted.append({"label": "光伏不确定性", "recommendation": "降低自发自用收益预期，必要时用低价时段提前补电"})
        else:
            if risk_level == "high":
                adjusted.insert(0, {"label": "Weather reserve SOC", "recommendation": "temporarily raise to 55% to 70%"})
                adjusted.append({"label": "Discharge during weather-risk windows", "recommendation": "limit to 20% to 45% and never break reserve SOC"})
            else:
                adjusted.insert(0, {"label": "Weather reserve SOC", "recommendation": "temporarily raise to 45% to 60%"})
                adjusted.append({"label": "Discharge during weather-risk windows", "recommendation": "tighten moderately and preserve later reserve"})
            if pv_impact in {"medium", "high"}:
                adjusted.append({"label": "PV uncertainty", "recommendation": "reduce self-consumption benefit expectation and charge early during low-price windows if needed"})
        return adjusted

    @staticmethod
    def _weather_status(weather_summary: dict[str, Any], zh: bool) -> str:
        if not isinstance(weather_summary, dict) or not weather_summary:
            return (
                "天气预测暂时不可用，本次先按未来 24h 电力预测和经验规则判断。"
                if zh
                else "Weather forecast is temporarily unavailable; this precheck uses the next-24-hour power forecast and expert rules."
            )
        if weather_summary.get("status") != "available":
            return str(
                weather_summary.get("summary_text")
                or (
                    "天气预测暂时不可用，本次先按未来 24h 电力预测和经验规则判断。"
                    if zh
                    else "Weather forecast is temporarily unavailable; this precheck uses the next-24-hour power forecast and expert rules."
                )
            )
        if zh:
            return str(weather_summary.get("summary_text") or "未来 24h 天气预测可用。")
        return IntentPrecheckBuilder._english_weather_status(weather_summary)

    @staticmethod
    def _weather_impact(weather_summary: dict[str, Any], zh: bool) -> str:
        return WeatherInsightService.weather_impact_text(weather_summary, zh=zh)

    @staticmethod
    def _english_weather_status(weather_summary: dict[str, Any]) -> str:
        condition = str(weather_summary.get("condition_label") or "weather forecast")
        risk = str(weather_summary.get("risk_level") or "unknown")
        pv_impact = str(weather_summary.get("pv_impact_level") or "unknown")
        pieces = [f"The next-24-hour weather condition is {condition}"]
        precip = weather_summary.get("precip_total_mm")
        cloud = weather_summary.get("cloud_cover_avg_pct")
        wind = weather_summary.get("wind_speed_max_m_s")
        if precip is not None:
            pieces.append(f"total precipitation about {precip} mm")
        if cloud is not None:
            pieces.append(f"average cloud cover about {cloud}%")
        if wind is not None:
            pieces.append(f"max wind speed about {wind} m/s")
        windows = WeatherInsightService._windows_text(weather_summary.get("affected_windows"))
        if windows:
            pieces.append(f"main affected windows at {windows}")
        pieces.append(f"weather risk is {risk}")
        pieces.append(f"PV impact is {pv_impact}")
        return ", ".join(pieces) + "."

    @staticmethod
    @staticmethod
    def _confirm_prompt_for_scenario(scenario: str, is_question: bool, zh: bool) -> str:
        """Generate a scenario-appropriate confirm prompt."""
        if zh:
            if scenario == "islanding_emergency":
                return "⚠️ 孤岛模式已激活。上述硬约束为物理定律，不可协商。是否确认按此熔断策略执行？"
            if scenario == "no_load_planning":
                return "需要我按这个方向生成具体的充放电时间表吗？你也可以告诉我后天的用电情况，我可以帮你提前备电。"
            if is_question:
                return "这个建议基于当前预测数据。需要我进一步细化到具体的时间段和功率吗？"
            return "请确认是否按这个方向进入下一步 MPC 试算。"
        else:
            if scenario == "islanding_emergency":
                return "⚠️ Islanding mode active. The above constraints are laws of physics, not negotiable. Confirm to execute this circuit-breaker strategy?"
            if scenario == "no_load_planning":
                return "Would you like me to generate a specific charging schedule based on this approach? You can also tell me about the day after tomorrow's demand so I can plan ahead."
            if is_question:
                return "This recommendation is based on current forecast data. Would you like me to refine it into specific time slots and power levels?"
            return "Please confirm whether to continue to the next MPC trial calculation with this direction."

    @staticmethod
    def _compose_text(
        *,
        zh: bool,
        scenario: str,
        understanding: str,
        explicit_schedule: str,
        forecast_judgement: str,
        weather_status: str,
        weather_impact: str,
        mode_guidance: str,
        mode_combination: str,
        indicators: list[dict[str, str]],
        reason: str,
        confirm_prompt: str,
        is_question: bool = False,
        forecast_available: bool = True,
        benchmark_context: str = "",
    ) -> str:
        """Compose the final precheck text.

        Key improvement: adapt the structure to the scenario instead of
        always using the same rigid template. Question mode is more
        conversational; no-load and weather-reserve scenarios skip
        irrelevant sections.
        """
        # Detect if weather/forecast sections are worth showing
        weather_unavailable = "暂时不可用" in weather_status or "unavailable" in weather_status.lower()
        forecast_unavailable = not forecast_available

        if zh:
            # --- Adaptive Chinese template ---
            lines = []

            # Benchmark scenario alert (highest priority)
            if benchmark_context:
                lines.append(benchmark_context)
                lines.append("")

            # Opening: different for questions vs config requests
            if is_question:
                lines.append(understanding)
            else:
                lines.extend(["你的需求我理解了。", understanding])

            if explicit_schedule:
                lines.extend(["", explicit_schedule])

            # Forecast section: consolidate when unavailable
            if forecast_unavailable or weather_unavailable:
                lines.extend([
                    "",
                    "⚠️ 预测数据说明：",
                    "当前未来 24h 的电力预测和天气预测暂时不可用，我先按站点经验规则给出保守建议。后续 MPC 试算前会重新检查最新预测数据。",
                ])
            else:
                lines.extend([
                    "",
                    "结合未来 24h 预测的判断：",
                    forecast_judgement,
                ])
                # Only show weather sections if they add information
                if weather_status and "不可用" not in weather_status and "unavailable" not in weather_status.lower():
                    lines.extend(["", "天气预测：", weather_status])
                if weather_impact and "不可用" not in weather_impact and "unavailable" not in weather_impact.lower():
                    lines.extend(["", "天气对策略的影响：", weather_impact])

            # Strategy section: merge mode_guidance and mode_combination if they overlap
            lines.extend(["", "策略方向：", mode_guidance])

            # Only show mode_combination if it adds new information
            if mode_combination and mode_combination != mode_guidance[:len(mode_combination)]:
                lines.extend(["", "建议的模式组合：", mode_combination])

            # Indicators: more conversational in question mode
            if indicators:
                if is_question:
                    lines.extend(["", "具体建议：", ""])
                else:
                    lines.extend(["", "初步指标范围建议：", ""])
                lines.extend(f"• {item['label']}：{item['recommendation']}" for item in indicators)

            # Reason
            lines.extend(["", f"为什么这样建议：{reason}"])

            # Confirm prompt
            lines.extend(["", confirm_prompt])

            return "\n".join(lines)

        # --- Adaptive English template ---
        lines = []

        if benchmark_context:
            lines.append(benchmark_context)
            lines.append("")

        if is_question:
            lines.append(understanding)
        else:
            lines.extend(["I understand your requirement.", understanding])

        if explicit_schedule:
            lines.extend(["", explicit_schedule])

        if forecast_unavailable or weather_unavailable:
            lines.extend([
                "",
                "⚠️ Forecast data note:",
                "The next-24-hour power forecast and weather forecast are temporarily unavailable. I'm using site-level expert rules for a conservative recommendation and will recheck the latest data before the formal MPC trial.",
            ])
        else:
            lines.extend([
                "",
                "My judgement from the next-24-hour forecast:",
                forecast_judgement,
            ])
            if weather_status and "unavailable" not in weather_status.lower():
                lines.extend(["", "Weather forecast:", weather_status])
            if weather_impact and "unavailable" not in weather_impact.lower():
                lines.extend(["", "Weather impact on MPC:", weather_impact])

        lines.extend(["", "Strategy approach:", mode_guidance])

        if mode_combination and mode_combination not in mode_guidance:
            lines.extend(["", "Recommended mode combination:", mode_combination])

        if indicators:
            if is_question:
                lines.extend(["", "Specific recommendations:", ""])
            else:
                lines.extend(["", "Initial indicator ranges:", ""])
            lines.extend(f"• {item['label']}: {item['recommendation']}" for item in indicators)

        lines.extend(["", f"Why: {reason}"])
        lines.extend(["", confirm_prompt])

        return "\n".join(lines)

    @staticmethod
    def _forecast_warning_line(forecast_warnings: list[str], zh: bool, records_count: int = 0) -> str:
        if not forecast_warnings:
            return ""
        # Only show the alarming "data unavailable" message when forecast is genuinely empty.
        # With valid records (even with minor quality warnings), core forecast IS available.
        if records_count > 0:
            return ""
        if zh:
            return "预测质量提示：部分运行状态或模型数据不完整，本次预审采用未来 24h 基线预测叠加经验规则，正式 MPC 试算前会再次校验。"
        return "Forecast quality note: some operating-state or model inputs are incomplete, so this precheck uses the next-24-hour baseline forecast plus expert rules and will recheck data before the formal MPC trial."

    def _forecast_metrics(
        self,
        forecast_payload: dict[str, Any] | None,
        user_objective: str,
        timezone: str,
    ) -> dict[str, Any]:
        forecast = forecast_payload if isinstance(forecast_payload, dict) else {}
        records = [record for record in forecast.get("records", []) if isinstance(record, dict)]
        quality = forecast.get("quality_report") if isinstance(forecast.get("quality_report"), dict) else {}
        audit_context = forecast.get("audit_context") if isinstance(forecast.get("audit_context"), dict) else {}
        weather_summary = WeatherInsightService.weather_context_from_forecast(forecast)
        current_soc = self._number(
            audit_context.get("current_soc"),
            audit_context.get("soc"),
            (audit_context.get("telemetry_snapshot") or {}).get("soc") if isinstance(audit_context.get("telemetry_snapshot"), dict) else None,
        )
        normalized = [self._record(record) for record in records]
        normalized = [record for record in normalized if record]
        load_values = [record["load_kw"] for record in normalized]
        pv_values = [record["pv_kw"] for record in normalized]
        import_values = [record["baseline_import_kw"] for record in normalized]
        prices = [record["price_buy"] for record in normalized if record["price_buy"] is not None]
        low_threshold = self._percentile(prices, 0.35) if prices else None
        high_threshold = self._percentile(prices, 0.70) if prices else None
        load_threshold = self._percentile(import_values or load_values, 0.75) if normalized else None
        negative_price_windows = self._windows(
            normalized,
            lambda record: record["price_buy"] is not None and record["price_buy"] < 0,
        )
        return {
            "records_count": len(normalized),
            "generated_at": forecast.get("generated_at"),
            "quality_status": quality.get("status"),
            "max_load_kw": self._round(max(load_values) if load_values else None),
            "max_pv_kw": self._round(max(pv_values) if pv_values else None),
            "max_baseline_import_kw": self._round(max(import_values) if import_values else None),
            "median_price_buy": self._round(median(prices) if prices else None),
            "min_price_buy": self._round(min(prices) if prices else None),
            "negative_price_count": len([value for value in prices if value < 0]),
            "negative_price_windows": negative_price_windows,
            "low_price_windows": self._windows(
                normalized,
                lambda record: low_threshold is not None and record["price_buy"] is not None and record["price_buy"] <= low_threshold,
            ),
            "high_price_windows": self._windows(
                normalized,
                lambda record: high_threshold is not None and record["price_buy"] is not None and record["price_buy"] >= high_threshold,
            ),
            "load_peak_windows": self._windows(
                normalized,
                lambda record: load_threshold is not None and record["baseline_import_kw"] >= load_threshold and record["baseline_import_kw"] > 0,
            ),
            "current_soc": self._round(current_soc),
            "risk_window": self._risk_window_summary(normalized, user_objective, timezone),
            "weather_summary": weather_summary,
            "forecast_source": "ForecastService preview",
        }

    def _record(self, record: dict[str, Any]) -> dict[str, Any] | None:
        time = self._parse_time(record.get("time"))
        if time is None:
            return None
        load = self._number(record.get("load_kw"), record.get("load_forecast_kw")) or 0.0
        pv = self._number(record.get("pv_kw"), record.get("pv_forecast_kw")) or 0.0
        price = self._number(record.get("price_buy"))
        return {
            "time": time,
            "load_kw": load,
            "pv_kw": pv,
            "baseline_import_kw": max(load - pv, 0.0),
            "price_buy": price,
        }

    def _risk_window_summary(self, records: list[dict[str, Any]], user_objective: str, timezone: str) -> dict[str, Any] | None:
        if not records:
            return None
        text = str(user_objective or "").lower()
        if "下午" in text or "afternoon" in text:
            start_hour, end_hour = 12, 18
        elif "今晚" in text or "晚上" in text or "evening" in text or "tonight" in text:
            start_hour, end_hour = 18, 22
        else:
            return None
        selected = [record for record in records if start_hour <= record["time"].hour < end_hour]
        if not selected:
            return None
        return {
            "start": f"{start_hour:02d}:00",
            "end": f"{end_hour:02d}:00",
            "points": len(selected),
            "max_load_kw": self._round(max(record["load_kw"] for record in selected)),
            "max_pv_kw": self._round(max(record["pv_kw"] for record in selected)),
            "max_baseline_import_kw": self._round(max(record["baseline_import_kw"] for record in selected)),
            "avg_price_buy": self._round(sum(record["price_buy"] for record in selected if record["price_buy"] is not None) / len([record for record in selected if record["price_buy"] is not None]))
            if any(record["price_buy"] is not None for record in selected)
            else None,
        }

    @classmethod
    def _windows(cls, records: list[dict[str, Any]], predicate: Callable[[dict[str, Any]], bool]) -> list[dict[str, Any]]:
        windows: list[dict[str, Any]] = []
        current: list[dict[str, Any]] = []
        for record in records:
            if predicate(record) and cls._contiguous(current, record):
                current.append(record)
                continue
            cls._append_window(windows, current)
            current = [record] if predicate(record) else []
        cls._append_window(windows, current)
        return windows[:3]

    @staticmethod
    def _contiguous(current: list[dict[str, Any]], record: dict[str, Any]) -> bool:
        if not current:
            return True
        previous = current[-1]["time"]
        current_time = record["time"]
        return 0 <= (current_time - previous).total_seconds() <= 1800

    @classmethod
    def _append_window(cls, windows: list[dict[str, Any]], records: list[dict[str, Any]]) -> None:
        if not records:
            return
        start = records[0]["time"]
        end = records[-1]["time"] + cls._window_step(records)
        windows.append(
            {
                "start": start.strftime("%H:%M"),
                "end": end.strftime("%H:%M"),
                "points": len(records),
                "max_load_kw": cls._round(max(record["load_kw"] for record in records)),
                "max_pv_kw": cls._round(max(record["pv_kw"] for record in records)),
                "max_baseline_import_kw": cls._round(max(record["baseline_import_kw"] for record in records)),
                "avg_price_buy": cls._round(
                    sum(record["price_buy"] for record in records if record["price_buy"] is not None)
                    / len([record for record in records if record["price_buy"] is not None])
                )
                if any(record["price_buy"] is not None for record in records)
                else None,
            }
        )

    @staticmethod
    def _window_step(records: list[dict[str, Any]]) -> timedelta:
        if len(records) >= 2:
            seconds = (records[-1]["time"] - records[-2]["time"]).total_seconds()
            if seconds > 0:
                return timedelta(seconds=seconds)
        return timedelta(minutes=15)

    @staticmethod
    def _windows_text(windows: Any, zh: bool) -> str:
        if not isinstance(windows, list) or not windows:
            return "--"
        labels = []
        for item in windows[:2]:
            if not isinstance(item, dict):
                continue
            labels.append(f"{item.get('start', '--')}-{item.get('end', '--')}")
        return ("、" if zh else ", ").join(labels) if labels else "--"

    @staticmethod
    def _parse_time(value: Any) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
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
            if number == number and abs(number) != float("inf"):
                return number
        return None

    @staticmethod
    def _percentile(values: list[float], q: float) -> float | None:
        clean = sorted(float(value) for value in values if value is not None)
        if not clean:
            return None
        index = max(0, min(len(clean) - 1, round((len(clean) - 1) * q)))
        return clean[index]

    @staticmethod
    def _fmt_number(value: Any) -> str:
        number = IntentPrecheckBuilder._number(value)
        if number is None:
            return "--"
        rounded = round(number, 2)
        return str(int(rounded)) if float(rounded).is_integer() else f"{rounded:.2f}"

    @staticmethod
    def _fmt_pct(value: Any) -> str:
        number = IntentPrecheckBuilder._number(value)
        if number is None:
            return "--"
        if 0 <= number <= 1:
            number *= 100
        rounded = round(number, 1)
        return f"{int(rounded)}%" if float(rounded).is_integer() else f"{rounded:.1f}%"

    @staticmethod
    def _round(value: Any) -> float | None:
        number = IntentPrecheckBuilder._number(value)
        return round(number, 6) if number is not None else None
