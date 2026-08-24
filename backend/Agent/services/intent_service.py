from __future__ import annotations

import os
from datetime import datetime, timezone as datetime_timezone
from typing import Any

from Agent.forecast_service.api import ForecastApi
from Agent.forecast_service.weather_insight_service import WeatherInsightService

from ..repositories import AgentStore
from ..schemas import ConfirmIntentResponse, IntentFollowupRequest, IntentFollowupResponse, IntentRequest, IntentResponse
from .intent_explanation_builder import IntentExplanationBuilder
from .intent_precheck_builder import IntentPrecheckBuilder
from .intent_review_builder import IntentReviewBuilder
from .language_service import detect_response_language
from .llm_client import GPTIntentParser


class IntentService:
    TARGET_TERMINAL_SOC_REFERENCE = 0.6
    FORECAST_PREVIEW_CACHE_TTL_SECONDS = 60.0

    def __init__(
        self,
        store: AgentStore | None = None,
        parser: GPTIntentParser | None = None,
        explanation_builder: IntentExplanationBuilder | None = None,
        precheck_builder: IntentPrecheckBuilder | None = None,
        review_builder: IntentReviewBuilder | None = None,
        forecast_api: ForecastApi | None = None,
    ) -> None:
        self.store = store or AgentStore()
        self.parser = parser or GPTIntentParser()
        self.explanation_builder = explanation_builder or IntentExplanationBuilder()
        self.precheck_builder = precheck_builder or IntentPrecheckBuilder()
        self.review_builder = review_builder or IntentReviewBuilder()
        self.forecast_api = forecast_api or ForecastApi()

    def parse_intent(self, site_id: str, request: IntentRequest) -> IntentResponse:
        intent_id = self.store.new_id("intent")
        page_form_state = self._as_dict(request.page_form_state)
        response_language = detect_response_language(request.user_objective, request.response_language)

        # --- Telemetry Reset: detect state change, force-clear LLM context ---
        _effective_objective = request.user_objective
        if os.getenv("AGENT_TELEMETRY_RESET_ENABLED", "1") in ("1", "true", "yes", "on"):
            try:
                from .telemetry_reset_engine import TelemetryResetEngine
                _reset_engine = getattr(self, "_telemetry_reset_engine", None)
                if _reset_engine is None:
                    self._telemetry_reset_engine = TelemetryResetEngine()
                    _reset_engine = self._telemetry_reset_engine
                _reset_directive = _reset_engine.process(
                    request.user_objective,
                    session_id=site_id,
                )
                if _reset_directive:
                    _effective_objective = _reset_directive + request.user_objective
                    # Also clear conversation history to prevent LLM context pollution
                    request.conversation_history = []
            except Exception:
                pass

        # Fetch forecast BEFORE LLM — so the LLM can see actual price/PV data
        forecast_context = self._build_forecast_context(site_id, request.timezone)
        parsed = self.parser.parse(
            user_objective=_effective_objective,
            page_form_state=page_form_state,
            conversation_history=[message.model_dump() for message in request.conversation_history],
            timezone=request.timezone,
            response_language=response_language,
            forecast_context=forecast_context,
        )
        if parsed.status == "needs_clarification" and self._looks_like_configurable_objective(request.user_objective):
            parsed = self.parser._fallback_parse(
                user_objective=request.user_objective,
                page_form_state=page_form_state,
                timezone=request.timezone,
                response_language=response_language,
                forecast_context=forecast_context,
                warning="Used local strategy rules because the objective was clear enough for a precheck.",
            )

        # --- Fail-Safe Validation (Production Guard) ---
        proposal_intent = dict(parsed.proposal_intent or {})
        if proposal_intent and os.getenv("AGENT_FAILSAFE_ENABLED", "1") in ("1", "true", "yes", "on"):
            try:
                from ..mpc_input_builder.validators.llm_output_validator import (
                    LLMOutputGuard, SafeFallbackPreset,
                )
                guard = LLMOutputGuard(timeout_seconds=3.0)

                # Detect scenario for fallback
                scenario = self._detect_failsafe_scenario(
                    request.user_objective, proposal_intent
                )

                validation = guard.validate_and_sanitize(
                    {"proposal_intent": proposal_intent},
                    scenario=scenario,
                    user_objective=request.user_objective,
                )

                if not validation.passed:
                    # LLM output failed validation — use conservative fallback
                    logger = __import__("logging").getLogger(__name__)
                    logger.warning(
                        "LLM output validation FAILED for intent %s: %s. "
                        "Using conservative fallback (scenario=%s).",
                        intent_id,
                        "; ".join(validation.errors),
                        scenario,
                    )
                    proposal_intent = dict(validation.fallback_intent or {})
                    parsed.warnings.append(
                        f"LLM output validation failed: {'; '.join(validation.errors)}. "
                        f"Using conservative site expert fallback for scenario='{scenario}'."
                    )
                    parsed.parser_mode = "fail_safe_fallback"
                else:
                    # Validation passed — use validated intent
                    if validation.warnings:
                        parsed.warnings.extend(validation.warnings)
                    if validation.validated_intent:
                        proposal_intent = dict(validation.validated_intent)

            except Exception as exc:
                # Validator itself failed — log but don't crash the pipeline
                logger = __import__("logging").getLogger(__name__)
                logger.error("Fail-safe validator crashed: %s. Pipeline continues.", exc)

        # Continue with (validated or fallback) proposal_intent
        proposal_intent = dict(proposal_intent or {})
        fallback_reason = proposal_intent.pop("fallback_reason", None)
        proposal_intent.pop("user_objective", None)
        if fallback_reason:
            parsed.warnings.append(str(fallback_reason))

        # --- Strip LLM-invented forbidden fields (defense-in-depth) ---
        # These are backend-internal policy objects set by site config / forecast /
        # benchmark injector. The LLM must never output them. If it does, we
        # strip them silently here before Pydantic sees them.
        _FORBIDDEN_LLM_FIELDS = (
            "negative_price_policy", "self_consumption_policy",
            "pv_headroom_policy", "profit_aggressiveness",
        )
        for _field in _FORBIDDEN_LLM_FIELDS:
            proposal_intent.pop(_field, None)

        # Normalize target_terminal_soc_source to valid Literal values
        _valid_soc_sources = {"user_objective", "page_form_state", "agent_reference_default"}
        if proposal_intent.get("target_terminal_soc_source") not in _valid_soc_sources:
            proposal_intent["target_terminal_soc_source"] = "agent_reference_default"

        if proposal_intent:
            proposal_intent["intent_id"] = intent_id
            proposal_intent["response_language"] = response_language
            proposal_intent.setdefault("assumptions", parsed.assumptions)
            self._ensure_allowed_modes_includes_current(proposal_intent)
            self._apply_target_terminal_soc_reference(proposal_intent, page_form_state)
            self._apply_benchmark_overrides(proposal_intent)
            # Preserve reserve_soc_windows from parsed result (may be dropped by processing)
            if parsed.proposal_intent and isinstance(parsed.proposal_intent, dict):
                rsw = parsed.proposal_intent.get("reserve_soc_windows")
                if rsw and not proposal_intent.get("reserve_soc_windows"):
                    proposal_intent["reserve_soc_windows"] = rsw
        forecast_payload, forecast_warnings = self._preview_forecast(
            site_id=site_id,
            proposal_intent=proposal_intent,
            timezone=request.timezone,
        )
        intent_precheck = self.precheck_builder.build(
            language=response_language,
            user_objective=request.user_objective,
            proposal_intent=proposal_intent or None,
            page_form_state=page_form_state,
            forecast_payload=forecast_payload,
            forecast_warnings=forecast_warnings,
            timezone=request.timezone,
            strategy_analysis=parsed.strategy_analysis,
        )

        # --- Physics Guard: validate output against current state ---
        # MUST run AFTER precheck is built so we can check the actual text.
        if os.getenv("AGENT_PHYSICS_GUARD_ENABLED", "1") in ("1", "true", "yes", "on"):
            try:
                from ..mpc_input_builder.validators.grid_physics_guard import GridPhysicsGuard
                guard = GridPhysicsGuard()
                _physics_audit = guard.audit(
                    {
                        "intent_precheck": intent_precheck or {},
                        "proposal_intent": proposal_intent or {},
                    },
                    request.user_objective,
                )
                if not _physics_audit.passed:
                    logger = __import__("logging").getLogger(__name__)
                    for violation in _physics_audit.violations:
                        logger.warning(
                            "PHYSICS GUARD [%s]: %s (forced_scenario=%s)",
                            violation.severity.upper(), violation.message,
                            _physics_audit.forced_scenario or "none",
                        )
                    if _physics_audit.forced_scenario:
                        forced_proposal = dict(proposal_intent or {})
                        if _physics_audit.forced_scenario == "islanding_critical_soc":
                            forced_proposal["mode"] = "lifetime"
                            forced_proposal["objectives"] = ["battery_protection"]
                            forced_proposal.setdefault("constraints", {})["grid_charge_allowed"] = False
                            forced_proposal["constraints"]["islanding_mode"] = True
                        elif _physics_audit.forced_scenario == "grid_connected_low_soc":
                            forced_proposal["mode"] = "profit"
                            forced_proposal["objectives"] = ["cost_optimization"]
                            forced_proposal.setdefault("constraints", {})["grid_charge_allowed"] = True
                        intent_precheck = self.precheck_builder.build(
                            language=response_language,
                            user_objective=request.user_objective,
                            proposal_intent=forced_proposal or None,
                            page_form_state=page_form_state,
                            strategy_analysis=parsed.strategy_analysis,
                            forecast_payload=forecast_payload,
                            forecast_warnings=forecast_warnings,
                            timezone=request.timezone,
                        )
                        proposal_intent = forced_proposal
                        parsed.warnings.append(
                            f"PHYSICS GUARD: Forced scenario to '{_physics_audit.forced_scenario}' "
                            f"due to detected physics violation."
                        )
            except Exception:
                pass

        # --- LLM Response Enhancement ---
        # Async-safe: skipped when API is unavailable. Falls back to template.
        # Enabled only when AGENT_LLM_ENHANCE_ENABLED=1 AND API key is configured.
        llm_enhance_enabled = os.getenv("AGENT_LLM_ENHANCE_ENABLED", "0")
        if llm_enhance_enabled in ("1", "true", "yes", "on") and intent_precheck:
            try:
                from .strategy_constraint_dict import get_strategy_for_scenario
                from .llm_response_generator import LlmResponseGenerator
                scenario = intent_precheck.get("scenario") or "balanced"
                extracted_state = intent_precheck.get("extracted_state") or {}
                strategy_mode = get_strategy_for_scenario(scenario)
                generator = LlmResponseGenerator()
                if generator.client is not None:
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                        future = executor.submit(
                            generator.generate,
                            user_objective=request.user_objective,
                            extracted_state=extracted_state,
                            scenario=scenario,
                            strategy_mode=strategy_mode,
                            language=response_language,
                            timeout=6.0,
                            forecast_data=intent_precheck.get("forecast_basis") or {},
                        )
                        try:
                            llm_text = future.result(timeout=8.0)
                            if llm_text and len(llm_text) > 80:
                                intent_precheck["text"] = llm_text
                                intent_precheck["text_source"] = "llm"
                        except Exception:
                            pass
            except Exception:
                pass

        intent_review_items = self.review_builder.build(
            language=response_language,
            proposal_intent=proposal_intent or None,
            intent_precheck=intent_precheck,
        )
        intent_parameter_rationales = intent_review_items

        payload = {
            "intent_id": intent_id,
            "site_id": site_id,
            "status": parsed.status,
            "response_language": response_language,
            "user_objective": request.user_objective,
            "page_form_state": page_form_state,
            "interpreted_goal": parsed.interpreted_goal,
            "proposal_intent": proposal_intent or None,
            "intent_precheck": intent_precheck,
            "assumptions": parsed.assumptions,
            "intent_review_items": intent_review_items,
            "intent_parameter_rationales": intent_parameter_rationales,
            "questions": parsed.questions,
            "confirm_prompt": parsed.confirm_prompt,
            "llm_provider": "openai",
            "model": parsed.model,
            "parser_mode": parsed.parser_mode,
            "warnings": parsed.warnings,
        }
        self.store.put_intent(intent_id, payload)
        self.store.append_audit("intent_created", payload)

        # --- Graceful Pydantic error handling ---
        # If the LLM output still has issues after stripping, convert to a
        # clarification response instead of throwing a raw 422/500 error.
        try:
            return IntentResponse(
                intent_id=intent_id,
                status=parsed.status,
                response_language=response_language,
                interpreted_goal=parsed.interpreted_goal,
                strategy_analysis=parsed.strategy_analysis,
                proposal_intent=proposal_intent or None,
                intent_precheck=intent_precheck,
                assumptions=parsed.assumptions,
                intent_review_items=intent_review_items,
                intent_parameter_rationales=intent_parameter_rationales,
                questions=parsed.questions,
                confirm_prompt=parsed.confirm_prompt,
                llm_provider="openai",
                model=parsed.model,
                parser_mode=parsed.parser_mode,
                warnings=parsed.warnings,
            )
        except Exception as pydantic_error:
            logger = __import__("logging").getLogger(__name__)
            logger.warning(
                "IntentResponse Pydantic validation failed: %s. "
                "Falling back to clarification response.", pydantic_error,
            )
            zh = response_language and response_language.startswith("zh")
            return IntentResponse(
                intent_id=intent_id,
                status="needs_clarification",
                response_language=response_language or "zh-CN",
                interpreted_goal=(
                    "我需要更多信息才能为你制定精准的策略。"
                    if zh else
                    "I need more information to create a precise strategy for you."
                ),
                proposal_intent=None,
                questions=[
                    {
                        "field": "mode",
                        "question": (
                            "你希望优先实现哪个目标？"
                            if zh else
                            "Which objective would you like to prioritize?"
                        ),
                        "options": (
                            ["降低电费（利益最大化）", "削峰填谷", "保护电池寿命", "综合平衡"]
                            if zh else
                            ["Lower cost (profit max)", "Peak shaving", "Protect battery", "Balanced"]
                        ),
                    },
                    {
                        "field": "load_context",
                        "question": (
                            "明天工厂是否正常用电？有没有特殊情况（比如停工、暴雨、电网故障）？"
                            if zh else
                            "Is the factory operating normally tomorrow? Any special conditions (shutdown, storm, grid fault)?"
                        ),
                        "options": (
                            ["正常用电", "停工/不需要用电", "有暴雨风险", "不确定"]
                            if zh else
                            ["Normal operation", "Shutdown / no load", "Storm risk", "Not sure"]
                        ),
                    },
                ],
                confirm_prompt=None,
                warnings=parsed.warnings,
            )

    def confirm_intent(
        self,
        site_id: str,
        intent_id: str,
        confirmed: bool,
        user_id: str | None = None,
        page_form_state: dict[str, Any] | None = None,
    ) -> ConfirmIntentResponse:
        if not confirmed:
            raise ValueError("Intent confirmation request must set confirmed=true.")

        intent = self.store.get_intent(intent_id)
        if intent.get("site_id") != site_id:
            raise ValueError("Intent does not belong to this site.")
        if intent.get("status") != "needs_user_confirmation":
            raise ValueError("Only intents awaiting user confirmation can be confirmed.")
        proposal_intent = dict(intent.get("proposal_intent") or {})
        if not proposal_intent:
            raise ValueError("Intent has no proposal_intent to confirm.")

        response_language = detect_response_language(
            str(intent.get("user_objective") or ""),
            proposal_intent.get("response_language") or intent.get("response_language"),
        )
        confirmed_at = datetime.now().astimezone().isoformat(timespec="seconds")
        proposal_intent["intent_id"] = intent_id
        proposal_intent["response_language"] = response_language
        proposal_intent["confirmed_at"] = confirmed_at
        proposal_intent.setdefault("assumptions", intent.get("assumptions", []))
        proposal_intent.setdefault(
            "intent_parameter_rationales",
            list(intent.get("intent_parameter_rationales", [])),
        )
        proposal_intent.setdefault(
            "intent_review_items",
            list(intent.get("intent_review_items", [])),
        )
        proposal_intent.setdefault("intent_precheck", intent.get("intent_precheck"))
        intent["status"] = "confirmed"
        intent["confirmed_at"] = confirmed_at
        intent["confirmed_by"] = user_id
        if page_form_state:
            intent["confirmed_page_form_state"] = page_form_state
        intent["confirmed_intent"] = proposal_intent
        self.store.put_intent(intent_id, intent)
        self.store.append_audit("intent_confirmed", intent)

        return ConfirmIntentResponse(
            intent_id=intent_id,
            status="confirmed",
            response_language=response_language,
            confirmed_intent=proposal_intent,
            confirmed_at=confirmed_at,
            warnings=list(intent.get("warnings", [])),
        )

    def get_confirmed_intent(self, site_id: str, intent_id: str) -> dict[str, Any]:
        intent = self.store.get_intent(intent_id)
        if intent.get("site_id") != site_id:
            raise ValueError("Intent does not belong to this site.")
        if intent.get("status") != "confirmed":
            raise ValueError("Intent is not confirmed.")
        confirmed_intent = intent.get("confirmed_intent")
        if not isinstance(confirmed_intent, dict):
            raise ValueError("Confirmed intent payload is missing.")
        return confirmed_intent

    def handle_followup(self, site_id: str, intent_id: str, request: IntentFollowupRequest) -> IntentFollowupResponse:
        intent = self.store.get_intent(intent_id)
        if intent.get("site_id") != site_id:
            raise ValueError("Intent does not belong to this site.")
        if intent.get("status") != "needs_user_confirmation":
            raise ValueError("Only pending intents can receive follow-up messages.")

        message = str(request.message or "").strip()
        if not message:
            raise ValueError("Follow-up message is required.")

        response_language = self._followup_response_language(
            message,
            request.response_language,
            intent.get("response_language"),
        )
        kind = self._classify_followup(message)
        if kind == "confirm":
            return IntentFollowupResponse(
                intent_id=intent_id,
                action="confirm",
                response_language=response_language,
                message="好的，我将按当前方向进入下一步 MPC 试算。" if response_language == "zh-CN" else "OK, I will continue to the next MPC trial with the current direction.",
                confirm_ready=True,
            )
        if kind == "cancel":
            intent["status"] = "cancelled"
            intent["cancelled_message"] = message
            self.store.put_intent(intent_id, intent)
            self.store.append_audit("intent_cancelled", intent)
            return IntentFollowupResponse(
                intent_id=intent_id,
                action="cancel",
                response_language=response_language,
                message="已取消当前预审方向。你可以重新输入一个新的配置目标。" if response_language == "zh-CN" else "Cancelled the current precheck direction. You can enter a new configuration objective.",
            )
        if kind == "new_intent":
            return IntentFollowupResponse(
                intent_id=intent_id,
                action="new_intent",
                response_language=response_language,
                message="我会按这个新目标重新开始意图预审。" if response_language == "zh-CN" else "I will restart intent precheck with this new objective.",
            )
        if kind == "answer":
            answer = self._answer_followup(message, intent, response_language)
            return IntentFollowupResponse(
                intent_id=intent_id,
                action="answer",
                response_language=response_language,
                message=answer,
            )

        merged_objective = self._merge_followup_objective(intent, message, response_language)
        updated = self.parse_intent(
            site_id,
            IntentRequest(
                user_objective=merged_objective,
                response_language=response_language,
                page_form_state=request.page_form_state,
                conversation_history=request.conversation_history,
                timezone=request.timezone,
                usage_mode="proposal",
            ),
        )
        old_payload = self.store.get_intent(intent_id)
        old_payload["status"] = "superseded"
        old_payload["superseded_by"] = updated.intent_id
        old_payload["followup_message"] = message
        self.store.put_intent(intent_id, old_payload)
        self.store.append_audit("intent_superseded_by_followup", old_payload)
        return IntentFollowupResponse(
            intent_id=intent_id,
            action="updated_intent",
            response_language=response_language,
            message=(
                "明白，我已把你的补充合并到当前目标，并重新生成了预审方向。"
                if response_language == "zh-CN"
                else "Understood. I merged your update into the current objective and regenerated the precheck direction."
            ),
            intent=updated,
            warnings=updated.warnings,
        )

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        if hasattr(value, "model_dump"):
            return value.model_dump(exclude_none=True)
        if isinstance(value, dict):
            return value
        return {}

    @staticmethod
    def _followup_response_language(message: str, explicit: str | None, previous: Any) -> str:
        if explicit:
            return detect_response_language(message, explicit)
        detected = detect_response_language(message, None)
        if detected == "zh-CN":
            return detected
        return detect_response_language(message, str(previous) if previous else None)

    @classmethod
    def _intent_field(cls, proposal_intent: dict[str, Any], key: str) -> Any:
        """Read a field from proposal_intent, checking constraints sub-object too."""
        value = proposal_intent.get(key)
        if value is not None:
            return value
        constraints = proposal_intent.get("constraints")
        if isinstance(constraints, dict):
            return constraints.get(key)
        return None

    @classmethod
    def _apply_target_terminal_soc_reference(
        cls,
        proposal_intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> None:
        existing = cls._intent_field(proposal_intent, "target_terminal_soc")
        user_specified = existing is not None
        if user_specified:
            proposal_intent["target_terminal_soc"] = cls._safe_soc_ratio(
                existing, cls.TARGET_TERMINAL_SOC_REFERENCE,
            )
            proposal_intent.setdefault("target_terminal_soc_source", "user_objective")
        else:
            form_value = page_form_state.get("target_terminal_soc")
            if form_value is not None:
                proposal_intent["target_terminal_soc"] = cls._safe_soc_ratio(
                    form_value, cls.TARGET_TERMINAL_SOC_REFERENCE,
                )
                proposal_intent["target_terminal_soc_source"] = "page_form_state"
                user_specified = True
            # No default target_terminal_soc — let MPC optimize freely
            # Only set when user explicitly requests it

        # User-specified target SOC → hard constraint (system floor still takes priority)
        if user_specified:
            proposal_intent.setdefault("terminal_soc_hard_min_ratio", 0.98)
            proposal_intent["terminal_soc_hard_constraint"] = True
            proposal_intent["terminal_soc_hard_source"] = "user_objective"

    @classmethod
    def _ensure_allowed_modes_includes_current(cls, proposal_intent: dict[str, Any]) -> None:
        """Ensure allowed_modes always includes the currently selected mode.

        The LLM sometimes returns allowed_modes that contradict its own mode
        choice (e.g. mode="profit" but allowed_modes=["peak_shaving","balanced"]).
        This method fixes that inconsistency.
        """
        current_mode = str(proposal_intent.get("mode") or "").strip().lower()
        if not current_mode:
            return
        allowed = proposal_intent.get("allowed_modes")
        if not isinstance(allowed, list):
            proposal_intent["allowed_modes"] = [current_mode]
            return
        allowed_lower = {str(m).strip().lower() for m in allowed}
        if current_mode not in allowed_lower:
            allowed.append(current_mode)
            proposal_intent["allowed_modes"] = allowed

    @classmethod
    def _apply_benchmark_overrides(cls, proposal_intent: dict[str, Any]) -> None:
        """Inject benchmark scenario constraint overrides into proposal_intent.

        When AGENT_BENCHMARK_ENABLED=1, reads the active benchmark scenario
        from storage_benchmark_sheet.csv and applies its hard constraints
        (reserve SOC, discharge limits, grid charging policy, etc.)
        directly into the proposal_intent constraints dict.
        """
        if os.getenv("AGENT_BENCHMARK_ENABLED") not in ("1", "true", "yes", "on"):
            return

        try:
            from .benchmark_context_injector import BenchmarkContextInjector
            injector = BenchmarkContextInjector()
            if not injector.is_available():
                return

            scenario = injector.get_scenario_at()
            if scenario is None or scenario.tag == "Normal":
                return

            overrides = scenario.to_dict()
            constraints = proposal_intent.get("constraints")
            if not isinstance(constraints, dict):
                constraints = {}
                proposal_intent["constraints"] = constraints

            # Apply hard constraint overrides
            if "reserve_minimum_pct" in overrides:
                constraints["reserve_minimum_pct"] = overrides["reserve_minimum_pct"]
            if "target_terminal_soc" in overrides:
                proposal_intent["target_terminal_soc"] = overrides["target_terminal_soc"]
                proposal_intent["target_terminal_soc_source"] = "agent_reference_default"
            if "maximum_discharge_pct" in overrides:
                constraints["maximum_discharge_pct"] = overrides["maximum_discharge_pct"]
                if overrides.get("discharge_blocked"):
                    constraints["discharge_blocked"] = True
            if "grid_charge_allowed" in overrides:
                constraints["grid_charge_allowed"] = overrides["grid_charge_allowed"]
            if "pv_utilization" in overrides:
                constraints["pv_utilization"] = overrides["pv_utilization"]
            if "mode" in overrides and overrides["mode"]:
                proposal_intent["mode"] = overrides["mode"]
                proposal_intent["risk_preference"] = "low"
                proposal_intent["battery_preference"] = "conservative"

            # For emergency scenarios: force safety objectives
            if scenario.severity == "emergency":
                proposal_intent["objectives"] = [
                    "battery_protection",
                    "maximize_self_consumption",
                ]
                proposal_intent["allowed_modes"] = ["balanced"]

            # Record the override source
            proposal_intent.setdefault("assumptions", [])
            if isinstance(proposal_intent.get("assumptions"), list):
                proposal_intent["assumptions"].append(
                    f"Benchmark scenario '{scenario.tag}' ({scenario.label}) "
                    f"is active; applied hard safety constraints."
                )

        except Exception:
            # Benchmark injection is best-effort; never break the pipeline
            pass

    @staticmethod
    def _detect_failsafe_scenario(
        user_objective: str, proposal_intent: dict[str, Any]
    ) -> str:
        """Quick scenario detection for fail-safe fallback selection.

        Uses lightweight keyword matching (not full precheck builder)
        to avoid circular dependencies.
        """
        text = str(user_objective or "").lower()
        constraints = proposal_intent.get("constraints") or {}

        # Islanding is highest priority — physical hard constraint
        islanding_kw = (
            "孤岛", "断网", "断开电网", "并网开关已断", "电网故障",
            "离网", "脱网", "islanding", "grid disconnected", "off-grid",
            "blackout", "微电网独立",
        )
        if any(kw in text for kw in islanding_kw) or constraints.get("islanding_mode"):
            return "islanding_emergency"

        # No load
        no_load_kw = ("不需要用电", "不用电", "没有负荷", "零负荷", "不上班",
                       "no load", "no demand", "zero load", "factory closed")
        if any(kw in text for kw in no_load_kw) or constraints.get("load_is_zero"):
            return "no_load_planning"

        # Weather risk
        weather_kw = ("暴雨", "台风", "storm", "heavy rain", "outage")
        if any(kw in text for kw in weather_kw):
            return "weather_reserve"

        return "balanced"

    @staticmethod
    def _safe_soc_ratio(value: Any, fallback: float) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return fallback
        if number < 0 or number > 100:
            return fallback  # physically impossible SOC value, use fallback
        return number / 100.0 if number > 1 else number

    @staticmethod
    def _classify_followup(message: str) -> str:
        text = str(message or "").strip().lower()
        compact = text.replace(" ", "")
        cancel_terms = {"取消", "不要了", "先不用", "停止", "算了", "cancel", "stop"}
        new_terms = {"重新来", "重新开始", "换个目标", "新目标", "restart", "start over", "new objective"}
        answer_terms = (
            "为什么",
            "原因",
            "解释",
            "说明",
            "区别",
            "哪个好",
            "什么意思",
            "能说明",
            "怎么判断",
            "是否有必要",
            "why",
            "explain",
            "difference",
            "compare",
            "what does",
        )
        weather_terms = (
            "天气",
            "下雨",
            "降雨",
            "暴雨",
            "大雨",
            "雷雨",
            "多云",
            "云量",
            "温度",
            "风",
            "光伏受影响",
            "weather",
            "rain",
            "storm",
            "cloud",
            "wind",
            "temperature",
        )
        update_terms = (
            "改",
            "调整",
            "调",
            "提高",
            "降低",
            "设置",
            "设为",
            "不低于",
            "不要",
            "禁止",
            "不允许",
            "改成",
            "保守",
            "激进",
            "自发自用",
            "削峰",
            "填谷",
            "充电",
            "放电",
            "补电",
            "目标",
            "策略",
            "时段",
            "窗口",
            "不上班",
            "不需要用电",
            "soc",
            "SOC",
            "功率",
            "上限",
            "下限",
            "update",
            "change",
            "revise",
            "set",
            "forbid",
            "prohibit",
            "ban",
            "do not",
            "don't",
            "no ",
            "charge",
            "charging",
            "discharge",
            "discharging",
            "target",
            "strategy",
            "window",
            "time slot",
            "closed",
            "factory is closed",
            "no load",
            "no demand",
            "not working",
            "off work",
            "raise",
            "lower",
            "more conservative",
            "self-consumption",
            "peak",
        )
        if any(term in compact for term in cancel_terms):
            return "cancel"
        if any(term in compact for term in new_terms):
            return "new_intent"
        wants_answer = any(term in text for term in answer_terms)
        wants_update = any(term.lower() in text for term in update_terms)
        wants_weather = any(term.lower() in text for term in weather_terms)
        is_question = compact.endswith(("?", "？", "吗", "么")) or "？" in compact or "?" in compact
        strong_update_terms = (
            "改成",
            "设置",
            "设为",
            "禁止",
            "不允许",
            "不低于",
            "充电",
            "放电",
            "补电",
            "不上班",
            "不需要用电",
            "update",
            "change",
            "revise",
            "set",
            "forbid",
            "prohibit",
            "ban",
            "do not",
            "don't",
            "charge",
            "charging",
            "discharge",
            "discharging",
            "target",
            "closed",
            "no load",
            "no demand",
        )
        has_strong_update = any(term.lower() in text for term in strong_update_terms)
        if wants_weather and wants_update:
            return "update"
        if wants_weather:
            return "answer"
        if has_strong_update and not wants_answer:
            return "update"
        if wants_answer or (is_question and not wants_update):
            return "answer"
        if wants_update:
            return "update"
        confirm_terms = {
            "确认",
            "继续",
            "同意",
            "按这个",
            "按当前",
            "按这个方向",
            "就这样",
            "开始试算",
            "进入试算",
            "下一步mpc",
            "下一步MPC",
            "ok",
            "yes",
            "confirm",
            "continue",
            "goahead",
        }
        soft_confirm_exact = {"可以", "好", "好的", "没问题", "ok", "yes"}
        if compact in soft_confirm_exact or any(term.lower() in compact for term in confirm_terms):
            return "confirm"
        return "answer"

    def _answer_followup(self, message: str, intent: dict[str, Any], response_language: str) -> str:
        zh = response_language == "zh-CN"
        text = str(message or "").lower()
        precheck = intent.get("intent_precheck") if isinstance(intent.get("intent_precheck"), dict) else {}
        mode_guidance = str(precheck.get("mode_guidance") or "")
        mode_combination = str(precheck.get("mode_combination") or "")
        reason = str(precheck.get("reason") or "")
        forecast_judgement = str(precheck.get("forecast_judgement") or "")
        weather_summary = precheck.get("weather_summary") if isinstance(precheck.get("weather_summary"), dict) else {}
        if self._looks_like_weather_question(message):
            return WeatherInsightService.answer_weather_question(weather_summary, language=response_language)
        if zh:
            if "自发自用" in text and ("为什么" in text or "不是" in text or "区别" in text or "哪个好" in text):
                return (
                    "自发自用主要适合光伏富余、希望减少上网或减少购电的场景；削峰填谷主要适合存在高价窗口、高负荷窗口或需量风险的场景。\n\n"
                    f"结合当前预审，{mode_guidance or '我会根据未来 24h 负荷、光伏和电价窗口决定两种模式的主次。'}\n\n"
                    "如果你希望改成自发自用为主，可以直接说“改成自发自用为主”，我会重新生成预审方向。"
                )
            if "削峰" in text or "填谷" in text:
                return (
                    "削峰填谷的作用是：低价或低负荷时段准备电量，高价或高负荷时段放电，降低购电峰值和电费。\n\n"
                    f"当前建议的模式组合是：{mode_combination or '综合模式'}\n\n"
                    f"主要原因是：{reason or forecast_judgement or '未来 24h 预测存在需要兼顾成本和负荷峰值的窗口。'}"
                )
            if "soc" in text or "电量" in text or "备用" in text or "下限" in text:
                indicator_text = self._indicator_text(precheck, response_language)
                return (
                    "SOC 相关约束的作用是把备用安全从“建议”变成后续 MPC 必须遵守的边界。\n\n"
                    f"当前预审里的建议是：\n{indicator_text or '保持最低备用 SOC，并限制高风险时段的放电深度。'}\n\n"
                    f"主要原因是：{reason or forecast_judgement or '避免为了短期电费收益把电池余量压得过低。'}\n\n"
                    "如果你想收紧边界，可以直接说“保守一点，SOC 不低于 60%”，我会重新生成预审方向。"
                )
            return (
                f"我的判断依据是：{forecast_judgement or '未来 24h 预测和当前策略目标。'}\n\n"
                f"当前模式建议是：{mode_guidance or mode_combination or '综合平衡配置。'}\n\n"
                f"原因是：{reason or '这样可以在用户目标、预测风险和设备约束之间取得平衡。'}\n\n"
                "你可以继续追问原因，也可以直接提出修改，例如“保守一点，SOC 不低于 60%”。"
            )

        if "self" in text and ("why" in text or "not" in text or "difference" in text or "compare" in text):
            return (
                "Self-consumption is best when PV surplus is the main opportunity; peak shaving/valley filling is better when high-price, high-load, or demand-risk windows are more important.\n\n"
                f"For this precheck, {mode_guidance or 'I use the next-24-hour load, PV, and tariff forecast to choose the mode priority.'}\n\n"
                'If you want self-consumption as the main mode, say "make self-consumption the main mode" and I will regenerate the precheck.'
            )
        return (
            f"My basis is: {forecast_judgement or 'the next-24-hour forecast and the current strategy objective.'}\n\n"
            f"Current mode suggestion: {mode_guidance or mode_combination or 'balanced configuration.'}\n\n"
            f"Reason: {reason or 'This balances the user objective, forecast risks, and equipment constraints.'}"
        )

    @staticmethod
    def _looks_like_weather_question(message: str) -> bool:
        text = str(message or "").lower()
        return any(
            token in text
            for token in (
                "天气",
                "下雨",
                "降雨",
                "暴雨",
                "大雨",
                "雷雨",
                "云量",
                "多云",
                "温度",
                "风",
                "光伏受影响",
                "weather",
                "rain",
                "storm",
                "cloud",
                "wind",
                "temperature",
            )
        )

    @staticmethod
    def _indicator_text(precheck: dict[str, Any], response_language: str) -> str:
        indicators = precheck.get("indicator_ranges") if isinstance(precheck, dict) else None
        if not isinstance(indicators, list):
            return ""
        lines: list[str] = []
        separator = "：" if response_language == "zh-CN" else ": "
        for item in indicators:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            recommendation = str(item.get("recommendation") or "").strip()
            if label and recommendation:
                lines.append(f"{label}{separator}{recommendation}")
        return "\n".join(lines)

    @staticmethod
    def _merge_followup_objective(intent: dict[str, Any], message: str, response_language: str) -> str:
        """Merge old and new objectives, UNLESS the physical state has changed.

        If the new message describes a fundamentally different scenario
        (grid status changed, time of day changed, SOC bucket changed),
        we REPLACE the old objective entirely to prevent context pollution.
        """
        original = str(intent.get("user_objective") or "").strip()
        new_message = message.strip()

        # Detect if physical state has changed → replace, don't merge
        try:
            from .telemetry_reset_engine import TelemetryFingerprint
            old_fp = TelemetryFingerprint.from_text(original)
            new_fp = TelemetryFingerprint.from_text(new_message)

            # If we can't detect state from the new message, fall through to merge
            if new_fp.grid_status != "unknown" or new_fp.soc_bucket != "unknown":
                if old_fp.needs_reset(new_fp):
                    logger = __import__("logging").getLogger(__name__)
                    changes = new_fp.changed_from(old_fp)
                    logger.info(
                        "FOLLOWUP STATE CHANGE DETECTED: %s. "
                        "Replacing old objective to prevent context pollution.",
                        ", ".join(changes),
                    )
                    # REPLACE: the new message IS the objective
                    return new_message
        except Exception:
            pass

        # No state change detected → merge normally
        if response_language == "zh-CN":
            return f"{original}\n用户补充或修改：{new_message}"
        return f"{original}\nUser follow-up update: {new_message}"

    def _build_forecast_context(
        self,
        site_id: str,
        timezone: str,
    ) -> dict[str, Any]:
        """Build a compact forecast summary for injection into the LLM prompt.

        This gives the LLM visibility into actual price/PV/load data so it can
        validate user assumptions and produce more accurate structured output.
        """
        try:
            from statistics import mean
            latest = self._preview_forecast_package(
                site_id=site_id,
                horizon_minutes=24 * 60,
                timezone=timezone,
                force_refresh=False,
            )
            records = latest.get("records", []) if latest else []
            if not records:
                return {"records_count": 0, "forecast_summary": ""}

            prices = []
            pvs = []
            loads = []
            hourly: dict[int, dict[str, list[float]]] = {}
            for r in records[:288]:  # max 288 x 5min = 24h
                try:
                    h = int(r.get("time", "00:00")[11:13])
                    pb = self._record_number(r, "price_buy")
                    pv = self._record_number(r, "pv_kw", "pv_forecast_kw")
                    ld = self._record_number(r, "load_kw", "load_forecast_kw")
                except (ValueError, IndexError, TypeError):
                    continue
                prices.append(pb)
                pvs.append(pv)
                loads.append(ld)
                hourly.setdefault(h, {"buy": [], "pv": [], "load": []})
                hourly[h]["buy"].append(pb)
                hourly[h]["pv"].append(pv)
                hourly[h]["load"].append(ld)

            if not prices:
                return {"records_count": 0, "forecast_summary": ""}

            min_price = min(prices)
            max_price = max(prices)
            max_pv = max(pvs) if pvs else 0
            max_load = max(loads) if loads else 0

            # Find cheapest and most expensive hours
            hourly_avg = [(h, mean(v["buy"])) for h, v in hourly.items()]
            hourly_avg.sort(key=lambda x: x[1])
            cheapest = hourly_avg[:4]
            expensive = hourly_avg[-4:]

            # Find PV windows
            pv_hours = sorted([h for h, v in hourly.items() if mean(v["pv"]) > 10])

            zh = timezone and "Shanghai" in str(timezone)
            lines = []
            if zh:
                lines.append(f"未来24h电价: {min_price:.4f}-{max_price:.4f}")
                lines.append(f"最低价时段: {', '.join(f'{h:02d}:00' for h, _ in cheapest)}")
                lines.append(f"最高价时段: {', '.join(f'{h:02d}:00' for h, _ in expensive)}")
                if pv_hours:
                    lines.append(f"光伏时段: {pv_hours[0]:02d}:00-{pv_hours[-1]+1:02d}:00, 峰值{max_pv:.0f}kW")
                lines.append(f"最大负荷: {max_load:.0f}kW")
            else:
                lines.append(f"24h price range: {min_price:.4f}-{max_price:.4f}")
                lines.append(f"Cheapest: {', '.join(f'{h:02d}:00' for h, _ in cheapest)}")
                lines.append(f"Most expensive: {', '.join(f'{h:02d}:00' for h, _ in expensive)}")
                if pv_hours:
                    lines.append(f"PV: {pv_hours[0]:02d}:00-{pv_hours[-1]+1:02d}:00, peak {max_pv:.0f}kW")
                lines.append(f"Max load: {max_load:.0f}kW")

            return {
                "records_count": len(records),
                "forecast_summary": "; ".join(lines),
            }
        except Exception:
            return {"records_count": 0, "forecast_summary": ""}

    def _preview_forecast(
        self,
        *,
        site_id: str,
        proposal_intent: dict[str, Any],
        timezone: str,
    ) -> tuple[dict[str, Any] | None, list[str]]:
        if not proposal_intent:
            return None, []

        effective_minutes = self._effective_horizon_minutes(proposal_intent)
        warnings: list[str] = []
        try:
            latest = self._preview_forecast_package(
                site_id=site_id,
                horizon_minutes=effective_minutes,
                timezone=timezone,
                force_refresh=False,
            )
            quality = latest.get("quality_report") if isinstance(latest.get("quality_report"), dict) else {}
            warnings.extend(str(item) for item in quality.get("warnings", []) if item)
            warnings.extend(str(item) for item in quality.get("errors", []) if item)
            return latest, warnings
        except Exception as exc:
            return None, [f"Forecast preview is unavailable: {exc}"]

    def _preview_forecast_package(
        self,
        *,
        site_id: str,
        horizon_minutes: int,
        timezone: str,
        force_refresh: bool,
    ) -> dict[str, Any]:
        effective_hours = max(1, (horizon_minutes + 59) // 60)
        if not force_refresh:
            latest = self.forecast_api.get_latest_forecast(
                site_id,
                horizon_hours=effective_hours,
                horizon_minutes=horizon_minutes,
                horizon_source="duration",
            )
            if self._can_reuse_preview_forecast(latest):
                return latest

        created = self.forecast_api.create_forecast(
            site_id,
            {
                "horizon_hours": effective_hours,
                "horizon_minutes": horizon_minutes,
                "horizon_source": "duration",
                "resolution_seconds": 900,
                "timezone": timezone,
                "usage_mode": "preview",
                "force_refresh": True,
            },
        )
        return self.forecast_api.get_forecast(str(created["forecast_id"]))

    def _can_reuse_preview_forecast(self, forecast: dict[str, Any] | None) -> bool:
        if not isinstance(forecast, dict):
            return False
        records = forecast.get("records")
        if not isinstance(records, list) or not records:
            return False
        if self._forecast_age_seconds(forecast) > self.FORECAST_PREVIEW_CACHE_TTL_SECONDS:
            return False

        audit_context = forecast.get("audit_context") if isinstance(forecast.get("audit_context"), dict) else {}
        telemetry_snapshot = (
            audit_context.get("telemetry_snapshot")
            if isinstance(audit_context.get("telemetry_snapshot"), dict)
            else {}
        )
        if not telemetry_snapshot:
            return False
        source_type = str(telemetry_snapshot.get("source_type") or "")
        if source_type and source_type != "forecast_service_realtime":
            return False
        source_version = str(telemetry_snapshot.get("source_version") or "")
        if not source_version or "unavailable" in source_version:
            return False
        return not (
            telemetry_snapshot.get("soc") is None
            and telemetry_snapshot.get("current_grid_kw") is None
            and telemetry_snapshot.get("current_pv_kw") is None
        )

    @staticmethod
    def _forecast_age_seconds(forecast: dict[str, Any]) -> float:
        generated_at = forecast.get("generated_at")
        if not generated_at:
            return float("inf")
        try:
            parsed = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
        except ValueError:
            return float("inf")
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime_timezone.utc)
        return max(0.0, (datetime.now(parsed.tzinfo) - parsed).total_seconds())

    @staticmethod
    def _record_number(record: dict[str, Any], *fields: str) -> float:
        for field in fields:
            value = record.get(field)
            if value is not None:
                return float(value)
        return 0.0

    @staticmethod
    def _effective_horizon_minutes(proposal_intent: dict[str, Any]) -> int:
        for value in (proposal_intent.get("horizon_minutes"),):
            try:
                minutes = int(value)
            except (TypeError, ValueError):
                continue
            if minutes > 0:
                return min(minutes, 24 * 60)
        try:
            hours = int(proposal_intent.get("horizon_hours") or 24)
        except (TypeError, ValueError):
            hours = 24
        return max(1, min(hours, 24)) * 60

    @staticmethod
    def _looks_like_configurable_objective(user_objective: str) -> bool:
        text = str(user_objective or "").strip().lower()
        return any(
            keyword in text
            for keyword in (
                "利润最大", "利润最大化", "收益最大", "收益最大化",
                "省电", "省钱", "电费", "电价", "成本",
                "削峰", "填谷", "自发自用",
                "备用", "保底", "安全",
                "寿命", "保护电池",
                "配置策略", "配置方案", "帮我配置", "策略", "测算",
                "strategy", "profit", "cost", "saving",
                "peak", "self-consumption", "battery health",
                # Production / load management
                "高负荷", "大量用电", "重载", "过载", "超载", "满载",
                "维持生产", "生产", "用电", "负荷",
            )
        )
