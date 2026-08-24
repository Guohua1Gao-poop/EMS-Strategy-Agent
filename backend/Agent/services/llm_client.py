from __future__ import annotations

import json, math, os, re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Optional, List, Dict, Sequence
from openai import OpenAI
from Agent.forecast_service.models import ensure_datetime, isoformat_seconds
from .language_service import detect_response_language, is_chinese
from .time_intent_parser import MAX_HORIZON_MINUTES, HorizonIntent, parse_horizon_intent
from .temporal_parser_provider import ExternalTemporalParser, build_external_temporal_parser

# === Regex Patterns ===
_WEEKDAY_KEYS = ("mon","tue","wed","thu","fri","sat","sun")
_NOON_DEADLINE_PATTERN = re.compile(r"(?:中午|午间|正午|noon|midday|12\s*(?:[:：,，]\s*0{1,2})?\s*(?:点|點|时|時)?|12\s*(?:am|pm)?)", re.IGNORECASE)
_TOMORROW_PATTERN = re.compile(r"(?:明天|明日|tomorrow)", re.IGNORECASE)
_TODAY_PATTERN = re.compile(r"(?:今天|今日|today)", re.IGNORECASE)
_DEADLINE_PATTERN = re.compile(r"(?:之前|以前|前|截止|截至|最晚|最迟|不晚于|不迟于|until|before|by|no\s+later\s+than)", re.IGNORECASE)
_MIDNIGHT_PATTERN = re.compile(r"(?:午夜|零点|0\s*(?:[:：]\s*0{1,2})?\s*(?:点)?|midnight|00:00)", re.IGNORECASE)
_PROFIT_OBJECTIVE_PATTERN = re.compile(r"(?:利润|收益|套利|省钱|省电|节省|电费|成本|费用|赚钱|经济|profit|cost|saving|revenue|earn|money|cheaper|save\s+(?:energy|money|power))", re.IGNORECASE)
_PEAK_OBJECTIVE_PATTERN = re.compile(r"(?:削峰|需量|peak|demand)", re.IGNORECASE)
_LIFETIME_OBJECTIVE_PATTERN = re.compile(r"(?:寿命|保护电池|电池健康|安全|稳定|稳妥|保底|备用|风险|低风险|lifetime|battery\s+health|safe|safer|safety|reliable|reliability|reserve|low\s+risk)", re.IGNORECASE)
_BALANCED_OBJECTIVE_PATTERN = re.compile(r"(?:综合|平衡|balanced|balance)", re.IGNORECASE)
_SELF_CONSUMPTION_OBJECTIVE_PATTERN = re.compile(r"(?:self[-\s]?consumption|self[-\s]?use|use\s+pv|consume\s+pv|自发自用|自用|光伏自消纳|光伏自用|多用光伏|优先用光伏)", re.IGNORECASE)
_DEBUG_OBJECTIVE_PATTERN = re.compile(r"(?:debug\s*mode|debug|manual\s*test|调试|测试模式)", re.IGNORECASE)
_VALLEY_OBJECTIVE_PATTERN = re.compile(r"(?:填谷|谷充|低谷|valley|off[-\s]?peak)", re.IGNORECASE)
_GRID_CHARGE_ALLOWED_PATTERN = re.compile(r"(?:allow\s+grid\s+charging|允许电网充电|可以从电网充电)", re.IGNORECASE)
_GRID_CHARGE_BLOCKED_PATTERN = re.compile(r"(?:no\s+grid\s+charging|do\s+not\s+charge\s+from\s+grid|forbid\s+grid\s+charging|不允许电网充电|不从电网充电|禁止.*充电)", re.IGNORECASE)
_ISLANDING_PATTERN = re.compile(r"(?:孤岛|断网|断开电网|并网开关已断|电网故障|离网|独立运行|脱网|并网点断开|大电网停电|islanding|grid\s+disconnected|off-grid|blackout|雷击|断电)", re.IGNORECASE)
_NO_LOAD_PATTERN = re.compile(r"(?:不需要用电|不用电|没有负荷|零负荷|不上班|工厂休息|放假|停产|停工|no\s+load|no\s+demand|zero\s+load|factory\s+closed|shutdown)", re.IGNORECASE)
_TARGET_SOC_PATTERN = re.compile(r"(?:(?:目标|最终|终止|末端)\s*(?:soc|SoC|SOC)|(?:target|terminal|end)\s*(?:soc|SoC|SOC))", re.IGNORECASE)
_TARGET_SOC_VALUE_PATTERNS = (
    re.compile(r"(?:(?:目标|最终|终止|末端)\s*(?:soc|SoC|SOC)|(?:target|terminal|end)\s*(?:soc|SoC|SOC))[^0-9]{0,24}([0-9]+(?:\.[0-9]+)?)\s*(%)?", re.IGNORECASE),
    re.compile(r"(?:soc|SoC|SOC)\s*(?:目标|最终|终止|末端|target|terminal|end)[^0-9]{0,24}([0-9]+(?:\.[0-9]+)?)\s*(%)?", re.IGNORECASE),
    re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(%)?[^0-9]{0,24}(?:(?:目标|最终|终止|末端)\s*(?:soc|SoC|SOC)|(?:target|terminal|end)\s*(?:soc|SoC|SOC))", re.IGNORECASE),
)
_NUM = r'([0-9]+(?:\.[0-9]+)?)\s*(%)?'
_GRID_IMPORT_CAP_PATTERNS = (
    re.compile(rf"(?:购电|买电|取电|进口|输入|grid\s*import|import)\s*(?:功率)?\s*(?:上限|限制|cap|limit)?[^0-9]{{0,24}}{_NUM}", re.IGNORECASE),
    re.compile(rf"{_NUM}[^0-9]{{0,24}}(?:购电|买电|取电|进口|输入|grid\s*import|import)", re.IGNORECASE),
)
_GRID_EXPORT_CAP_PATTERNS = (
    re.compile(rf"(?:上网|售电|卖电|反送|出口|输出|grid\s*export|export)\s*(?:功率)?\s*(?:上限|限制|cap|limit)?[^0-9]{{0,24}}{_NUM}", re.IGNORECASE),
    re.compile(rf"{_NUM}[^0-9]{{0,24}}(?:上网|售电|卖电|反送|出口|输出|grid\s*export|export)", re.IGNORECASE),
)
_RESERVE_MINIMUM_PATTERNS = (
    re.compile(rf"(?:备用|保底|保留|最低(?:电量|soc)?|reserve(?:\s+minimum)?|minimum\s+reserve)[^0-9]{{0,24}}{_NUM}", re.IGNORECASE),
    re.compile(rf"{_NUM}[^0-9]{{0,24}}(?:备用|保底|保留|最低(?:电量|soc)?|reserve(?:\s+minimum)?|minimum\s+reserve)", re.IGNORECASE),
)
_MAXIMUM_DISCHARGE_PATTERNS = (
    re.compile(rf"(?:最大放电|放电上限|可放电|maximum\s+discharge|max\s+discharge|discharge\s+limit)[^0-9]{{0,24}}{_NUM}", re.IGNORECASE),
    re.compile(rf"{_NUM}[^0-9]{{0,24}}(?:最大放电|放电上限|可放电|maximum\s+discharge|max\s+discharge|discharge\s+limit)", re.IGNORECASE),
)
_TIME_VALUE = r"(?:\d{1,2}\s*[:：]\s*\d{1,2}|\d{1,2}\s*(?:点|时)(?:\s*(?:半|\d{1,2}\s*(?:分|分钟)?))?|\d{1,2}\s*(?:am|pm))"
_OPERATION_WINDOW_PATTERN = re.compile(rf"(?P<prefix>(?:今天|今日|明天|明日|后天|早上|上午|中午|下午|晚上|凌晨|today|tomorrow|morning|afternoon|evening|night|am|pm|[,，;；、。\s])*)(?P<start>{_TIME_VALUE})\s*(?:到|至|-|~|—|--|until|to)\s*(?P<end>{_TIME_VALUE})(?P<suffix>[^,，;；。]*)", re.IGNORECASE)
_OPERATION_BEFORE_WINDOW_PATTERN = re.compile(rf"(?P<prefix>(?:今天|今日|明天|明日|后天|today|tomorrow|[,，;；、。\s])*)(?P<operation>充电|补电|charging|charge|放电|discharging|discharge)\s*(?:from|during|between|在|于|从)?\s*(?P<start>{_TIME_VALUE})\s*(?:到|至|-|~|—|--|until|to)\s*(?P<end>{_TIME_VALUE})(?P<suffix>[^,，;；。]*)", re.IGNORECASE)
_DISCHARGE_OPERATION_PATTERN = re.compile(r"(?:放电|discharging|discharge)", re.IGNORECASE)
_CHARGE_OPERATION_PATTERN = re.compile(r"(?:充电|charging|charge|补电)", re.IGNORECASE)

@dataclass
class IntentParseResult:
    status: str
    interpreted_goal: str
    strategy_analysis: str = ""
    proposal_intent: dict[str, Any] | None = None
    assumptions: list[str] = field(default_factory=list)
    questions: list[dict[str, Any]] = field(default_factory=list)
    confirm_prompt: str | None = None
    parser_mode: str = "offline_rule_fallback"
    model: str | None = None
    warnings: list[str] = field(default_factory=list)


class GPTIntentParser:
    """Parse user goals into controlled ProposalIntent objects."""

    def __init__(self, model=None, api_key=None, base_url=None, offline=None, temporal_parser=None):
        self.model = model or os.getenv("AGENT_GPT_MODEL", "gpt-5.4")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL") or os.getenv("AGENT_OPENAI_BASE_URL")
        self.v8_base_url = os.getenv("V8_AGENT_API_BASE_URL") or os.getenv("AGENT_V8_API_BASE_URL")
        self.v8_api_key = os.getenv("V8_AGENT_API_KEY") or os.getenv("AGENT_EMS_TOKEN") or os.getenv("AGENT_API_KEY")
        self.v8_timeout_seconds = self._float_env("V8_AGENT_TIMEOUT_SECONDS", 90.0)
        self.v8_mode = os.getenv("V8_AGENT_MODE", "simple")
        self.offline = self._env_bool("AGENT_LLM_OFFLINE", default=False) if offline is None else offline
        self.client = self._create_client() if self.api_key and not self.offline else None
        self.temporal_parser = temporal_parser if temporal_parser is not None else build_external_temporal_parser()

    def parse(self, user_objective, page_form_state=None, conversation_history=None, timezone="Asia/Shanghai", response_language=None, forecast_context=None):
        language = detect_response_language(user_objective, response_language)
        history = conversation_history or []
        effective_objective = self._effective_objective_from_history(user_objective, history)
        forecast_ctx = forecast_context or {}

        # Priority 1: Agent V8 (remote) - skip if offline
        if self.v8_base_url and not self.offline:
            llm_result = self._parse_via_remote_agent(effective_objective, page_form_state or {}, forecast_ctx, timezone, language)
            if llm_result is not None:
                return self._attach_local_horizon(llm_result, effective_objective, timezone, language)

        # Priority 2: OpenAI API
        if self.client is not None:
            try:
                fc = forecast_ctx.get("forecast_summary", "")
                payload = {"user_objective": user_objective, "resolved_objective": effective_objective, "page_form_state": page_form_state or {}, "conversation_history": history, "timezone": timezone, "response_language": language, "forecast_context": {"summary": fc, "records_count": forecast_ctx.get("records_count", 0)}}
                response = self.client.responses.create(model=self.model, instructions=self._instructions(), input=json.dumps(payload, ensure_ascii=False), text={"format": {"type": "json_schema", "name": "strategy_agent_intent", "schema": self._json_schema(), "strict": True}})
                parsed = json.loads(response.output_text)
                result = IntentParseResult(status=str(parsed["status"]), interpreted_goal=str(parsed["interpreted_goal"]), strategy_analysis=str(parsed.get("strategy_analysis","")), proposal_intent=parsed.get("proposal_intent"), assumptions=[str(i) for i in parsed.get("assumptions",[])], questions=list(parsed.get("questions",[])), confirm_prompt=parsed.get("confirm_prompt"), parser_mode="gpt", model=self.model)
                if result.status == "needs_clarification" and self._has_strategy_objective(effective_objective):
                    fallback = self._fallback_parse(effective_objective, page_form_state or {}, timezone, "Used local strategy rules.", language, forecast_ctx)
                    fallback.parser_mode = result.parser_mode; fallback.model = result.model
                    if result.strategy_analysis: fallback.strategy_analysis = result.strategy_analysis
                    return self._attach_local_horizon(fallback, effective_objective, timezone, language)
                return self._attach_local_horizon(result, effective_objective, timezone, language)
            except Exception:
                pass

        # Priority 3: Local fallback
        return self._fallback_parse(effective_objective, page_form_state or {}, timezone, "All LLM sources unavailable; used offline fallback.", language, forecast_ctx)

    def _create_client(self):
        t = self._float_env("AGENT_LLM_TIMEOUT_SECONDS", 20.0)
        return OpenAI(api_key=self.api_key, base_url=self.base_url, timeout=t) if self.base_url else OpenAI(api_key=self.api_key, timeout=t)

    @staticmethod
    def _env_bool(name, default=False):
        v = os.getenv(name)
        return v.strip().lower() in {"1","true","yes","on"} if v else default

    @staticmethod
    def _float_env(name, default):
        try: return max(0, float(os.getenv(name)))
        except: return default

    def _parse_via_remote_agent(self, user_objective, page_form_state, forecast_ctx, timezone, language):
        remote_url = self.v8_base_url.rstrip("/").replace("/v1","") + "/v1/chat"
        fc = forecast_ctx.get("forecast_summary","")
        site_id = os.getenv("AGENT_SITE_ID") or os.getenv("FRONTEND_SITE_ID") or "HFHYZHEMSV3"
        body = json.dumps({"message": f"Site: {site_id}. Forecast: {fc}. User requests: {user_objective}. Please call get_strategy with this objective and return the strategy now.", "agent_mode": self.v8_mode}, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if self.v8_api_key:
            headers["Authorization"] = f"Bearer {self.v8_api_key}"
            headers["x-api-key"] = self.v8_api_key

        try:
            import urllib.request as _ur
            req = _ur.Request(remote_url, data=body, headers=headers, method="POST")
            with _ur.urlopen(req, timeout=self.v8_timeout_seconds) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

        answer = str(raw.get("answer",""))
        tool_calls = raw.get("tool_calls") or []
        strategy_call = next((tc for tc in tool_calls if isinstance(tc, dict) and tc.get("name") == "get_strategy"), None)
        llm_reasoning = ""
        if answer:
            lines = [l.strip() for l in answer.split("\n") if l.strip() and not l.strip().startswith("#")]
            llm_reasoning = " ".join(lines[:5])[:600]

        if strategy_call:
            args = strategy_call.get("arguments") or {}
            return IntentParseResult(status="needs_user_confirmation", interpreted_goal=user_objective[:200], strategy_analysis=llm_reasoning or str(strategy_call.get("summary","")), proposal_intent={"mode": args.get("mode","profit"), "objectives": args.get("objectives",["cost_optimization"]), "constraints": args.get("constraints",{}), "allowed_modes": args.get("allowed_modes",["profit","peak_shaving","balanced"]), "reserve_soc_windows": args.get("reserve_soc_windows",[]), "control_window": args.get("control_window",{"start":"00:00","end":"23:59","days":["mon","tue","wed","thu","fri","sat","sun"]}), "horizon_minutes": 1440, "horizon_hours": 24, "battery_preference": "normal", "risk_preference": "medium"}, assumptions=["Via remote V8 Agent"], parser_mode="v8_agent", model="v8-agent")

        fallback = self._fallback_parse(user_objective, page_form_state, timezone, "Remote Agent returned chat only; hybrid mode.", language, forecast_ctx)
        if llm_reasoning:
            fallback.strategy_analysis = llm_reasoning
            fallback.parser_mode = "v8_agent_hybrid"
        return fallback

    def _fallback_parse(self, user_objective, page_form_state, timezone, warning, response_language=None, forecast_context=None):
        page_form_state = page_form_state or {}
        response_language = detect_response_language(user_objective, response_language)
        zh = is_chinese(response_language)
        text = user_objective.strip()
        lowered = text.lower()
        target_terminal_soc = self._extract_target_terminal_soc(text)
        explicit_parameters = self._extract_strategy_parameters(text)
        if not text or self._looks_ambiguous(text):
            return IntentParseResult(status="needs_clarification", interpreted_goal="用户目标还不够明确，不能进入 MPC 试算。" if zh else "The objective is not specific enough.", questions=[{"field":"mode","question":"你希望优先降低电费、削峰、保护电池寿命，还是综合平衡？" if zh else "Prioritize lower cost, peak shaving, battery lifetime, or balanced?","options":["降低电费","削峰","保护电池","综合平衡"] if zh else ["Lower cost","Peak shaving","Protect battery","Balanced"]}], model=self.model, warnings=[warning])

        horizon_text = self._strip_target_soc_value_text(text)
        horizon = parse_horizon_intent(horizon_text, timezone=timezone)
        horizon = self._fallback_noon_deadline_horizon(horizon_text, horizon, timezone)
        horizon, temporal_warnings = self._enhance_horizon_with_external_parser(horizon_text, horizon, timezone)
        if horizon.errors:
            return self._horizon_clarification(horizon, [warning, *temporal_warnings], response_language)

        mode = self._normalize_mode(page_form_state.get("mode") if isinstance(page_form_state, dict) else None, text)
        control_window = self._horizon_control_window(horizon, timezone) if horizon.horizon_source in {"deadline","range"} else self._infer_window(text, mode, timezone)
        objectives = self._infer_objectives(text, mode)
        allowed_modes = self._allowed_modes_from_objectives(objectives, mode)
        constraints = self._infer_constraints(text, target_terminal_soc)
        requested_windows = self._infer_requested_windows(text, control_window, objectives)
        span = self._requested_window_span(requested_windows, timezone)
        if span and (span["horizon_minutes"] > horizon.horizon_minutes or len(span["windows"]) > 1):
            horizon.horizon_minutes = int(span["horizon_minutes"]); horizon.horizon_end_time = str(span["horizon_end_time"]); horizon.horizon_source = "range"; horizon.control_window = dict(span["control_window"]); control_window = dict(span["control_window"])
        battery_preference = self._infer_battery_preference(lowered)
        risk_preference = "low" if battery_preference == "conservative" else "medium"
        reserve_soc_windows = self._extract_reserve_soc_windows(text)
        interpreted_goal = self._interpreted_goal(mode, control_window, battery_preference, response_language, target_terminal_soc)
        assumptions = [f"按站点时区 {timezone} 解释用户目标。"] if zh else [f"Interpreted in site timezone {timezone}."]
        if horizon.horizon_source == "deadline": assumptions.append("将截止时间换算为预测窗口。" if zh else "Deadline converted to forecast window.")
        elif horizon.horizon_source == "duration": assumptions.append("将时长换算为预测窗口。" if zh else "Duration converted to forecast window.")
        if battery_preference == "conservative": assumptions.append("将保守/低风险解释为提高电池备用。" if zh else "Conservative interpreted as higher reserve.")
        if target_terminal_soc is not None: assumptions.append(f"目标终止 SoC 解析为 {self._format_soc_pct(target_terminal_soc)}。" if zh else f"Target terminal SoC: {self._format_soc_pct(target_terminal_soc)}.")

        proposal_intent = {"mode":mode,"objectives":objectives,"requested_windows":requested_windows,"constraints":constraints,"allowed_modes":allowed_modes,"requires_debug":"debug" in allowed_modes,"debug_requested_explicitly":bool(_DEBUG_OBJECTIVE_PATTERN.search(text)),"secondary_focus":self._secondary_focus(mode,battery_preference),"horizon_hours":self._compat_hours(horizon.horizon_minutes),"horizon_minutes":horizon.horizon_minutes,"horizon_end_time":horizon.horizon_end_time,"horizon_source":horizon.horizon_source,"control_window":control_window,"response_language":response_language,"battery_preference":battery_preference,"risk_preference":risk_preference,"reserve_soc_windows":reserve_soc_windows,"assumptions":assumptions}
        if explicit_parameters:
            for key in ("grid_import_cap_kw","grid_export_cap_kw","reserve_minimum_pct","maximum_discharge_pct"):
                if key in explicit_parameters: proposal_intent[key] = explicit_parameters[key]
        if target_terminal_soc is not None: constraints["target_terminal_soc"] = target_terminal_soc
        return IntentParseResult(status="needs_user_confirmation", interpreted_goal=interpreted_goal, proposal_intent=proposal_intent, assumptions=assumptions, model=self.model, warnings=[warning, *temporal_warnings])

    # --- Attach local horizon ---
    def _attach_local_horizon(self, result, user_objective, timezone, language):
        if self._should_use_local_horizon(result.proposal_intent):
            result = self._apply_horizon_to_intent(result, user_objective, timezone, language, True)
        return result

    @staticmethod
    def _should_use_local_horizon(pi):
        if not pi: return True
        if not pi.get("horizon_minutes"): return True
        cw = pi.get("control_window")
        if isinstance(cw, dict) and cw.get("end") == "23:59": return True
        return False

    def _apply_horizon_to_intent(self, result, user_objective, timezone, language, use_local_parser=False):
        pi = dict(result.proposal_intent) if result.proposal_intent else {}
        text = self._strip_target_soc_value_text(user_objective)
        horizon = parse_horizon_intent(text, timezone=timezone)
        if use_local_parser: horizon = self._fallback_noon_deadline_horizon(text, horizon, timezone); horizon, _ = self._enhance_horizon_with_external_parser(text, horizon, timezone)
        cw = self._horizon_control_window(horizon, timezone) if horizon.horizon_source in {"deadline","range"} else self._infer_window(text, pi.get("mode","profit"), timezone)
        pi["horizon_minutes"]=horizon.horizon_minutes; pi["horizon_hours"]=self._compat_hours(horizon.horizon_minutes)
        pi["horizon_end_time"]=horizon.horizon_end_time; pi["horizon_source"]=horizon.horizon_source; pi["control_window"]=cw
        result.proposal_intent = pi
        return result

    def _fallback_noon_deadline_horizon(self, text, horizon, timezone):
        if self._explicit_noon_deadline_text(text) and not self._horizon_ends_at_noon(horizon):
            horizon.horizon_end_time = None
            return parse_horizon_intent(text+" 到今天12:00", timezone=timezone)
        return horizon

    @staticmethod
    def _explicit_noon_deadline_text(text): return bool(_NOON_DEADLINE_PATTERN.search(text) and _DEADLINE_PATTERN.search(text))
    @staticmethod
    def _horizon_ends_at_noon(horizon):
        if "T12:00:00" in str(horizon.horizon_end_time or ""): return True
        cw = horizon.control_window if isinstance(horizon.control_window, dict) else {}
        return str(cw.get("end") or "").strip() == "12:00"

    @classmethod
    def _effective_objective_from_history(cls, user_objective, conversation_history):
        current = str(user_objective or "").strip()
        if cls._has_primary_strategy_objective(current): return current
        for message in reversed(conversation_history[-8:]):
            if str(message.get("role") or "").lower() != "user": continue
            content = str(message.get("content") or "").strip()
            if content and cls._has_primary_strategy_objective(content): return f"{content}\n{current}" if current else content
        return current

    @staticmethod
    def _has_primary_strategy_objective(text):
        normalized = str(text or "").lower()
        return bool(_DEBUG_OBJECTIVE_PATTERN.search(normalized) or _SELF_CONSUMPTION_OBJECTIVE_PATTERN.search(normalized) or _PROFIT_OBJECTIVE_PATTERN.search(normalized) or _PEAK_OBJECTIVE_PATTERN.search(normalized) or _LIFETIME_OBJECTIVE_PATTERN.search(normalized) or _BALANCED_OBJECTIVE_PATTERN.search(normalized) or any(kw in normalized for kw in ("利润最大","利润最大化","利益最大","利益最大化","收益最大","收益最大化","省电","省钱","电费","配置策略","配置方案","帮我配置","策略")))

    @staticmethod
    def _has_strategy_objective(text): return bool(GPTIntentParser._has_primary_strategy_objective(text) or GPTIntentParser._extract_target_terminal_soc(text) is not None)
    @staticmethod
    def _compat_hours(minutes): return max(1, min(24, math.ceil(minutes/60)))

    def _enhance_horizon_with_external_parser(self, text, horizon, timezone):
        warnings = []
        if not self.temporal_parser or not self.temporal_parser.is_available(): return horizon, warnings
        try: horizon = self.temporal_parser.enhance(horizon, text, timezone=timezone)
        except Exception as exc: warnings.append(f"Temporal parser skipped: {exc}")
        return horizon, warnings

    def _horizon_clarification(self, horizon, warnings, response_language):
        zh = is_chinese(response_language)
        reason = "; ".join(str(err) for err in horizon.errors)
        return IntentParseResult(status="needs_clarification", interpreted_goal=f"时间窗口不完整或不合法，无法继续。{reason}" if zh else f"Time window invalid: {reason}", questions=[{"field":"horizon_minutes","question":"请给出 24 小时内的未来时间窗口，例如 30分钟、1.5小时、到今天18:00 或到明天09:00。" if zh else "Please provide a future window within 24 hours.","options":["30分钟","6小时","到明天09:00"] if zh else ["30 minutes","6 hours","Until tomorrow 09:00"]}], model=self.model, warnings=warnings)

    @classmethod
    def _normalize_mode(cls, value, user_objective):
        text = user_objective.lower()
        if _DEBUG_OBJECTIVE_PATTERN.search(user_objective): return "debug"
        if _SELF_CONSUMPTION_OBJECTIVE_PATTERN.search(user_objective): return "balanced"
        if _PROFIT_OBJECTIVE_PATTERN.search(user_objective): return "profit"
        if _LIFETIME_OBJECTIVE_PATTERN.search(user_objective): return "lifetime"
        if _PEAK_OBJECTIVE_PATTERN.search(user_objective): return "peak_shaving"
        if _BALANCED_OBJECTIVE_PATTERN.search(user_objective): return "balanced"
        if any(kw in text for kw in ("寿命","保护电池","电池健康","lifetime","battery health")): return "lifetime"
        if any(kw in text for kw in ("削峰","需量","peak","demand","高负荷","大量用电","重载","过载","超载","满载","超标","控制购电","变压器越限")): return "peak_shaving"
        if any(kw in text for kw in ("综合","平衡","balanced","balance")): return "balanced"
        if _ISLANDING_PATTERN.search(text): return "lifetime"
        if any(kw in text for kw in ("最省电","省电","省钱","节省","降低电费","电费","费用","经济","收益","利益最大","利益最大化","套利","赚钱","电价","负电价","energy-saving","save energy","lowest cost","cost","profit","arbitrage","price")): return "profit"
        normalized = str(value or "").strip()
        if normalized in {"profit","peak_shaving","balanced","lifetime","debug"}: return cls._infer_mode(text) if normalized=="peak_shaving" and not any(kw in text for kw in ("削峰","需量","峰值","尖峰","超载","越限","peak","demand","overload")) else normalized
        return cls._infer_mode(text)

    @staticmethod
    def _deadline_control_window(horizon, timezone):
        if not horizon.horizon_end_time: return {"start":"00:00","end":"23:59","days":[GPTIntentParser._relative_weekday(0,timezone)]}
        end_time = ensure_datetime(horizon.horizon_end_time, timezone)
        return {"start":"00:00","end":end_time.strftime("%H:%M"),"days":[GPTIntentParser._weekday_key(end_time)]}

    @staticmethod
    def _horizon_control_window(horizon, timezone):
        if isinstance(horizon.control_window, dict):
            s = str(horizon.control_window.get("start") or "").strip(); e = str(horizon.control_window.get("end") or "").strip()
            days = horizon.control_window.get("days")
            if GPTIntentParser._is_time(s) and GPTIntentParser._is_time(e) and isinstance(days, list):
                nd = GPTIntentParser._normalize_days(days, timezone)
                if nd: return {"start":s,"end":e,"days":nd}
        return GPTIntentParser._deadline_control_window(horizon, timezone)

    @classmethod
    def _normalize_control_window(cls, value, user_objective, mode, timezone):
        fallback = cls._infer_window(user_objective, mode, timezone)
        if not isinstance(value, dict): return fallback
        s = str(value.get("start") or "").strip(); e = str(value.get("end") or "").strip()
        if not cls._is_time(s) or not cls._is_time(e): return fallback
        nd = cls._normalize_days(value.get("days"), timezone) or fallback.get("days") or ["mon","tue","wed","thu","fri","sat","sun"]
        return {"start":s,"end":e,"days":nd}

    @staticmethod
    def _normalize_choice(value, allowed, default):
        t = str(value or "").strip().lower()
        return t if t in allowed else default

    @classmethod
    def _extract_target_terminal_soc(cls, text):
        if not _TARGET_SOC_PATTERN.search(text or ""): return None
        for pattern in _TARGET_SOC_VALUE_PATTERNS:
            m = pattern.search(text)
            if m:
                v = cls._normalize_soc_ratio(m.group(1), percent=bool(m.group(2)))
                if v is not None: return v
        return None

    @classmethod
    def _extract_strategy_parameters(cls, text):
        result = {}
        for key, patterns in [("grid_import_cap_kw",_GRID_IMPORT_CAP_PATTERNS),("grid_export_cap_kw",_GRID_EXPORT_CAP_PATTERNS),("reserve_minimum_pct",_RESERVE_MINIMUM_PATTERNS),("maximum_discharge_pct",_MAXIMUM_DISCHARGE_PATTERNS)]:
            v = cls._extract_number(text, patterns)
            if v is not None: result[key] = cls._clamp_pct(v) if "pct" in key else v
        if "reserve_minimum_pct" in result and "maximum_discharge_pct" not in result: result["maximum_discharge_pct"] = round(100.0-float(result["reserve_minimum_pct"]),6)
        elif "maximum_discharge_pct" in result and "reserve_minimum_pct" not in result: result["reserve_minimum_pct"] = round(100.0-float(result["maximum_discharge_pct"]),6)
        return result

    @classmethod
    def _infer_objectives(cls, text, mode):
        objectives = []
        if _SELF_CONSUMPTION_OBJECTIVE_PATTERN.search(text): objectives.append("maximize_self_consumption")
        if _PEAK_OBJECTIVE_PATTERN.search(text) or mode == "peak_shaving": objectives.append("reduce_peak")
        if _VALLEY_OBJECTIVE_PATTERN.search(text): objectives.append("valley_filling")
        if _PROFIT_OBJECTIVE_PATTERN.search(text) or mode == "profit": objectives.append("cost_optimization")
        if _LIFETIME_OBJECTIVE_PATTERN.search(text) or mode == "lifetime": objectives.append("battery_protection")
        if _NO_LOAD_PATTERN.search(text): objectives = ["maximize_self_consumption","minimize_grid_export"]; objectives = [o for o in objectives if o not in ("reduce_peak","valley_filling")]
        if not objectives: objectives.append("cost_optimization" if mode=="profit" else "reduce_peak" if mode=="peak_shaving" else "maximize_self_consumption")
        return list(dict.fromkeys(objectives))

    @staticmethod
    def _allowed_modes_from_objectives(objectives, mode):
        modes = []
        os_set = set(objectives)
        if "cost_optimization" in os_set: modes.extend(["peak_shaving","balanced"])
        if os_set.intersection({"maximize_self_consumption","minimize_grid_export"}): modes.append("balanced")
        if os_set.intersection({"reduce_peak","valley_filling","battery_protection"}): modes.append("peak_shaving")
        if "battery_protection" in os_set and mode in {"profit","balanced","lifetime"}: modes.append("balanced")
        if not modes: modes.append("balanced" if mode=="balanced" else "peak_shaving")
        return list(dict.fromkeys(modes))

    @classmethod
    def _infer_constraints(cls, text, target_terminal_soc):
        constraints = {}
        if target_terminal_soc is not None: constraints["target_terminal_soc"] = target_terminal_soc; constraints["soc_limit_pct"] = round(target_terminal_soc*100,6)
        if _GRID_CHARGE_ALLOWED_PATTERN.search(text): constraints["allow_grid_charging"]=True; constraints["grid_charge_allowed"]=True
        if _GRID_CHARGE_BLOCKED_PATTERN.search(text): constraints["allow_grid_charging"]=False; constraints["grid_charge_allowed"]=False
        if _SELF_CONSUMPTION_OBJECTIVE_PATTERN.search(text): constraints["pv_utilization"]="maximum"
        else: constraints["pv_utilization"]="normal"
        if "allow_grid_charging" in constraints: constraints["grid_charge_allowed"]=bool(constraints["allow_grid_charging"])
        constraints.setdefault("grid_charge_allowed",True)
        if _ISLANDING_PATTERN.search(text): constraints["grid_charge_allowed"]=False; constraints["grid_import_cap_kw"]=0.0; constraints["grid_export_cap_kw"]=0.0; constraints["islanding_mode"]=True
        if _NO_LOAD_PATTERN.search(text): constraints["load_is_zero"]=True; constraints["grid_charge_allowed"]=False
        return constraints

    _CN_NUM: dict[str, int] = {'一':1,'二':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9,'十':10,'十一':11,'十二':12,'十三':13,'十四':14,'十五':15,'十六':16,'十七':17,'十八':18,'十九':19,'二十':20,'二十一':21,'二十二':22,'二十三':23,'二十四':24}
    _PM_INDICATORS = ('下午','晚上','傍晚','夜间')
    _AM_INDICATORS = ('上午','早上','凌晨')

    _RESERVE_WINDOW_PATTERN = re.compile(r'(?:在\s*)?(\d{1,2}|' + '|'.join(_CN_NUM.keys()) + r')\s*(?:点|:)?\s*(?:(\d{2})\s*(?:分)?)?\s*[到至-]\s*.*?(\d{1,2}|' + '|'.join(_CN_NUM.keys()) + r')\s*(?:点|:)\s*(?:(\d{2})\s*(?:分)?)?.*?(?:保持|维持|保留|不低于|不少于|SOC)\D*(\d{1,3})\s*%\s*(?:以上|左右)?', re.IGNORECASE)

    @classmethod
    def _extract_reserve_soc_windows(cls, text):
        windows = []
        for m in cls._RESERVE_WINDOW_PATTERN.finditer(text):
            sh = cls._parse_reserve_hour(m.group(1), m.group(2), text); eh = cls._parse_reserve_hour(m.group(3), m.group(4), text)
            sm = int(m.group(2)) if m.group(2) and m.group(2).isdigit() else 0; em = int(m.group(4)) if m.group(4) and m.group(4).isdigit() else 0
            windows.append({"start":f"{sh:02d}:{sm:02d}","end":f"{eh:02d}:{em:02d}","soc_min_pct":int(m.group(5))})
        return windows

    @classmethod
    def _parse_reserve_hour(cls, cap_h, cap_m, text):
        h = int(cap_h) if cap_h.isdigit() else cls._CN_NUM.get(cap_h, 0)
        for kw in cls._PM_INDICATORS:
            if kw in text and 0 < h <= 12: h += 12
        for kw in cls._AM_INDICATORS:
            if kw in text and h == 12: h = 0
        return h

    @classmethod
    def _infer_requested_windows(cls, text, control_window, objectives):
        windows = []
        explicit = cls._extract_operation_windows(text, control_window)
        if control_window and not explicit:
            p = "manual_debug" if "manual_debug" in set(objectives) else "self_consumption" if "maximize_self_consumption" in set(objectives) else "peak_shaving" if "reduce_peak" in set(objectives) else "general"
            windows.append({"start":control_window.get("start","00:00"),"end":control_window.get("end","23:59"),"days":list(control_window.get("days") or []),"purpose":p})
        windows.extend(explicit)
        lowered = text.lower()
        if "白天" in text or "daytime" in lowered: windows.append({"start":"08:00","end":"18:00","days":list(control_window.get("days") or []),"purpose":"self_consumption"})
        if "晚上" in text or "晚高峰" in text or "evening" in lowered: windows.append({"start":"18:00","end":"22:00","days":list(control_window.get("days") or []),"purpose":"peak_shaving"})
        return cls._dedupe_requested_windows(windows)

    @classmethod
    def _extract_operation_windows(cls, text, control_window):
        windows = []
        days = list(control_window.get("days") or [])
        for match in _OPERATION_WINDOW_PATTERN.finditer(text or ""):
            prefix = str(match.group("prefix") or ""); suffix = str(match.group("suffix") or "")
            op = cls._operation_from_text(f"{prefix} {match.group(0)} {suffix}")
            if not op: continue
            start = cls._time_text(match.group("start"), prefix); end = cls._time_text(match.group("end"), f"{prefix} {match.group('start')}")
            if not start or not end: continue
            windows.append({"start":start,"end":end,"days":days or cls._days_from_text(f"{prefix} {match.group(0)} {suffix}"),"purpose":"valley_charge" if op=="charge" else "peak_discharge","operation":op,"source":"user_objective"})
        return windows

    @staticmethod
    def _operation_from_text(text):
        has_d = bool(_DISCHARGE_OPERATION_PATTERN.search(text or "")); has_c = bool(_CHARGE_OPERATION_PATTERN.search(text or ""))
        if has_d and not has_c: return "discharge"
        if has_c and not has_d: return "charge"
        return None

    @classmethod
    def _time_text(cls, value, context=""):
        raw = str(value or "").strip().replace("：",":")
        m = re.search(r"(\d{1,2})\s*:\s*(\d{1,2})", raw)
        if m: hour = int(m.group(1)); minute = int(m.group(2))
        else:
            m = re.search(r"(\d{1,2})\s*(?:点|时)(?:\s*(半|(\d{1,2})\s*(?:分|分钟)?))?\s*(am|pm)?", raw, re.IGNORECASE)
            if not m: return None
            hour = int(m.group(1)); minute = 30 if m.group(2)=="半" else int(m.group(3) or 0)
            context = f"{context} {m.group(4) or ''}"
        if hour > 24 or minute > 59: return None
        lowered = context.lower()
        if ("下午" in context or "晚上" in context or "pm" in lowered) and 1 <= hour <= 11: hour += 12
        if ("凌晨" in context or "早上" in context or "上午" in context or "am" in lowered) and hour == 12: hour = 0
        return f"{hour:02d}:{minute:02d}"

    @staticmethod
    def _days_from_text(text):
        t = str(text or "").lower()
        if "明天" in text or "tomorrow" in t: return ["tomorrow"]
        if "今天" in text or "today" in t: return ["today"]
        return ["mon","tue","wed","thu","fri","sat","sun"]

    @classmethod
    def _dedupe_requested_windows(cls, windows):
        seen = set(); deduped = []
        for w in windows:
            k = (str(w.get("start") or ""), str(w.get("end") or ""), str(w.get("purpose") or ""))
            if k not in seen: seen.add(k); deduped.append(w)
        return deduped

    @classmethod
    def _requested_window_span(cls, windows, timezone):
        if not windows: return None
        tw = [w for w in windows if cls._is_time(w.get("start")) and cls._is_time(w.get("end"))]
        if not tw: return None
        earliest = min(tw, key=lambda w: w["start"])["start"]; latest = max(tw, key=lambda w: w["end"])["end"]
        sm = cls._time_to_minutes(earliest); em = cls._time_to_minutes(latest)
        if em <= sm: em += 24*60
        hm = em - sm
        if hm <= 0: return None
        days = set()
        for w in tw:
            for d in w.get("days") or []: days.add(str(d))
        return {"horizon_minutes":hm,"horizon_end_time":f"{timezone.split('/')[0]}T{latest}:00","control_window":{"start":earliest,"end":latest,"days":sorted(days) if days else ["mon","tue","wed","thu","fri","sat","sun"]},"windows":tw}

    @staticmethod
    def _time_to_minutes(v):
        p = str(v or "").strip().split(":")
        return int(p[0])*60+int(p[1]) if len(p)==2 else 0

    @classmethod
    def _extract_number(cls, text, patterns):
        for pattern in patterns:
            m = pattern.search(text)
            if m:
                for g in m.groups():
                    try: return float(g)
                    except: continue
        return None

    @staticmethod
    def _clamp_pct(value): return max(0.0, min(100.0, value))

    @classmethod
    def _secondary_focus(cls, mode, battery_preference):
        if battery_preference == "conservative": return "conservative_battery"
        if mode in ("peak_shaving",): return "reduce_evening_peak"
        return None

    @staticmethod
    def _strip_target_soc_value_text(text):
        for p in _TARGET_SOC_VALUE_PATTERNS: text = p.sub("", text)
        return text

    @classmethod
    def _normalize_soc_ratio(cls, value, percent=False):
        try: n = float(value)
        except: return None
        return n/100.0 if percent or n > 1 else (n if 0 <= n <= 1 else None)

    @classmethod
    def _format_soc_pct(cls, value):
        return f"{round(value*100,1)}%" if 0 <= value <= 1 else f"{round(value,1)}%"

    @staticmethod
    def _is_time(value): return bool(re.match(r"\d{1,2}:\d{2}", str(value or "").strip()))
    @staticmethod
    def _normalize_days(days, timezone):
        if not isinstance(days, list): return None
        n = []
        for d in days:
            ds = str(d).strip().lower()
            if ds in _WEEKDAY_KEYS: n.append(ds)
            elif ds in ("today","tomorrow"): n.append(ds)
            else: return None
        return n if n else None
    @staticmethod
    def _weekday_key(dt): return _WEEKDAY_KEYS[dt.weekday()]
    @staticmethod
    def _relative_weekday(offset, timezone):
        from datetime import datetime, timezone as tz
        try:
            from zoneinfo import ZoneInfo; now = datetime.now(ZoneInfo(timezone))
        except: now = datetime.now()
        return _WEEKDAY_KEYS[(now.weekday()+offset)%7]

    @staticmethod
    def _looks_ambiguous(text):
        t = str(text or "").strip().lower()
        if len(t) < 3: return True
        if any(p.search(t) for p in (_PROFIT_OBJECTIVE_PATTERN,_PEAK_OBJECTIVE_PATTERN,_LIFETIME_OBJECTIVE_PATTERN,_BALANCED_OBJECTIVE_PATTERN,_SELF_CONSUMPTION_OBJECTIVE_PATTERN,_ISLANDING_PATTERN,_NO_LOAD_PATTERN)): return False
        if any(kw in t for kw in ("策略","配置","优化","省钱","省电","strategy","电价","充电","放电","soc","利益","套利","削峰","保护电池","自发自用","光伏","负荷","便宜","贵")): return False
        return True

    @staticmethod
    def _infer_mode(text):
        t = text.lower()
        if any(kw in t for kw in ("省钱","省电","电费","套利","收益","利益","利润","赚钱","cost","profit","arbitrage")): return "profit"
        if any(kw in t for kw in ("削峰","需量","peak","demand","超载","过载")): return "peak_shaving"
        if any(kw in t for kw in ("保护电池","寿命","battery","lifetime","安全","稳妥")): return "lifetime"
        if any(kw in t for kw in ("综合","平衡","balanced")): return "balanced"
        if any(kw in t for kw in ("自发自用","self","光伏自用")): return "balanced"
        return "balanced"

    @staticmethod
    def _infer_window(text, mode, timezone):
        days = ["mon","tue","wed","thu","fri","sat","sun"]
        if "明天" in text or "tomorrow" in text.lower():
            from datetime import datetime as _dt
            try:
                from zoneinfo import ZoneInfo; now = _dt.now(ZoneInfo(timezone))
            except: now = _dt.now()
            days = [_WEEKDAY_KEYS[(now.weekday()+1)%7]]
        return {"start":"00:00","end":"23:59","days":days}

    @staticmethod
    def _infer_battery_preference(text):
        t = text.lower()
        if any(kw in t for kw in ("保守","保护","安全","conservative","safe","protect")): return "conservative"
        if any(kw in t for kw in ("激进","aggressive","max")): return "aggressive"
        return "normal"

    @staticmethod
    def _interpreted_goal(mode, control_window, battery_preference, response_language, target_terminal_soc=None):
        zh = is_chinese(response_language)
        mode_texts = {"profit":"利润/成本优化优先" if zh else "Profit/cost optimization first","peak_shaving":"削峰填谷优先" if zh else "Peak shaving first","lifetime":"电池寿命保护优先" if zh else "Battery lifetime protection first","balanced":"综合平衡优化" if zh else "Balanced optimization"}
        mode_text = mode_texts.get(mode, "Debug Mode")
        soc_text = f"，目标终止 SoC {GPTIntentParser._format_soc_pct(target_terminal_soc)}" if target_terminal_soc is not None else ""
        return f"{mode_text}，控制窗口 {control_window['start']}-{control_window['end']}，电池策略偏好为 {battery_preference}{soc_text}。"

    @staticmethod
    def _instructions():
        return "You are an industrial microgrid EMS expert. Convert user objective into structured ProposalIntent. Use forecast_context for data validation. Safety always beats economics. Allowed modes: profit, peak_shaving, balanced, lifetime, debug. Never invent equipment capability."

    @staticmethod
    def _json_schema():
        return {"type":"object","additionalProperties":False,"required":["status","interpreted_goal","strategy_analysis","proposal_intent","assumptions","questions","confirm_prompt"],"properties":{"status":{"type":"string","enum":["needs_clarification","needs_user_confirmation"]},"interpreted_goal":{"type":"string"},"strategy_analysis":{"type":"string"},"proposal_intent":{"anyOf":[{"type":"null"},{"type":"object","additionalProperties":False,"required":["mode","objectives","requested_windows","constraints","allowed_modes"],"properties":{"mode":{"type":"string","enum":["profit","peak_shaving","balanced","lifetime","debug"]},"objectives":{"type":"array","items":{"type":"string","enum":["maximize_self_consumption","minimize_grid_export","reduce_peak","valley_filling","cost_optimization","battery_protection","manual_debug"]}},"constraints":{"type":"object","properties":{"reserve_minimum_pct":{"type":"number"},"maximum_discharge_pct":{"type":"number"},"grid_charge_allowed":{"type":"boolean"},"grid_import_cap_kw":{"type":"number"},"grid_export_cap_kw":{"type":"number"},"target_terminal_soc":{"type":"number"}}},"allowed_modes":{"type":"array","items":{"type":"string"}},"requested_windows":{"type":"array"},"reserve_soc_windows":{"type":"array"}}}]},"assumptions":{"type":"array","items":{"type":"string"}},"questions":{"type":"array"},"confirm_prompt":{"type":"string"}}}
