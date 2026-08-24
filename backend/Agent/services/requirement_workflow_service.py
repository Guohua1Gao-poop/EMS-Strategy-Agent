from __future__ import annotations

from datetime import datetime
from typing import Any

from Agent.forecast_service.api import ForecastApi

from ..repositories import AgentStore
from ..schemas import (
    CardDraftConfirmRequest,
    CardDraftPatchRequest,
    CardDraftResponse,
    RequirementSessionConfirmRequest,
    RequirementSessionMessageRequest,
    RequirementSessionRequest,
    RequirementSessionResponse,
)
from .intent_precheck_builder import IntentPrecheckBuilder
from .intent_review_builder import IntentReviewBuilder
from .intent_service import IntentService
from .language_service import detect_response_language, is_chinese
from .llm_client import GPTIntentParser


class RequirementWorkflowService:
    """Three-stage workflow: deep requirement analysis, card draft review, strategy calculation handoff."""

    TARGET_TERMINAL_SOC_REFERENCE = 0.6
    MAX_RECENT_TURNS = 12

    def __init__(
        self,
        store: AgentStore | None = None,
        parser: GPTIntentParser | None = None,
        precheck_builder: IntentPrecheckBuilder | None = None,
        review_builder: IntentReviewBuilder | None = None,
        forecast_api: ForecastApi | None = None,
    ) -> None:
        self.store = store or AgentStore()
        self.parser = parser or GPTIntentParser()
        self.precheck_builder = precheck_builder or IntentPrecheckBuilder()
        self.review_builder = review_builder or IntentReviewBuilder()
        self.forecast_api = forecast_api or ForecastApi()

    def create_session(self, site_id: str, request: RequirementSessionRequest) -> RequirementSessionResponse:
        session_id = self.store.new_id("req_session")
        page_form_state = self._as_dict(request.page_form_state)
        language = detect_response_language(request.user_objective, request.response_language)
        conversation_history = self._request_history(request.conversation_history)
        analysis_objective = self._objective_with_history(request.user_objective, conversation_history, language)
        result = self._analyze(
            site_id=site_id,
            objective=analysis_objective,
            parser_objective=request.user_objective,
            conversation_history=conversation_history,
            language=language,
            page_form_state=page_form_state,
            timezone=request.timezone,
        )
        requirement = self._normalize_requirement(result["proposal_intent"], page_form_state)
        self._apply_context_flags(requirement, self._context_text(conversation_history, request.user_objective))
        now = self._now()
        session = {
            "session_id": session_id,
            "site_id": site_id,
            "status": "requirement_draft",
            "response_language": language,
            "version": 1,
            "user_objective": analysis_objective,
            "context_summary": self._context_summary(requirement, language),
            "normalized_requirement": requirement,
            "deep_analysis": result["deep_analysis"],
            "field_history": self._initial_field_history(requirement, now),
            "recent_turns": self._seed_recent_turns(conversation_history, request.user_objective, now),
                "pending_conflicts": self._conflicts(requirement, language, request.user_objective),
            "pending_questions": result["pending_questions"],
            "warnings": result["warnings"],
            "page_form_state": page_form_state,
            "timezone": request.timezone,
            "created_at": now,
            "updated_at": now,
        }
        session["message"] = self._analysis_message(session)
        self._append_turn(session, "assistant", session["message"])
        self.store.put_requirement_session(session_id, session)
        self.store.append_audit("requirement_session_created", session)
        return self._session_response(session)

    def add_message(
        self,
        site_id: str,
        session_id: str,
        request: RequirementSessionMessageRequest,
    ) -> RequirementSessionResponse:
        session = self._get_session(site_id, session_id)
        if session.get("status") != "requirement_draft":
            raise ValueError("Only requirement_draft sessions can receive requirement messages.")

        message = str(request.message or "").strip()
        if not message:
            raise ValueError("Message is required.")
        language = detect_response_language(message, request.response_language or session.get("response_language"))
        kind = IntentService._classify_followup(message)
        if kind == "cancel":
            self._append_turn(session, "user", message)
            session["status"] = "cancelled"
            session["message"] = "Cancelled the requirement analysis session." if language != "zh-CN" else "已取消当前需求分析会话。"
            self._append_turn(session, "assistant", session["message"])
            self.store.put_requirement_session(session_id, session)
            self.store.append_audit("requirement_session_cancelled", session)
            return self._session_response(session)
        if kind == "confirm":
            self._append_turn(session, "user", message)
            self.store.put_requirement_session(session_id, session)
            return self.confirm_requirement(
                site_id,
                session_id,
                RequirementSessionConfirmRequest(confirmed=True, page_form_state=request.page_form_state, timezone=request.timezone),
            )
        if kind == "answer":
            self._append_turn(session, "user", message)
            session["message"] = self._answer_from_deep_analysis(message, session, language)
            session["response_language"] = language
            self._append_turn(session, "assistant", session["message"])
            self.store.put_requirement_session(session_id, session)
            return self._session_response(session)

        page_form_state = self._as_dict(request.page_form_state) or self._as_dict(session.get("page_form_state"))
        conversation_history = self._session_history(session)
        objective, state_reset = self._merged_objective(session, message, language)
        result = self._analyze(
            site_id=site_id,
            objective=objective,
            parser_objective=message,
            conversation_history=conversation_history,
            language=language,
            page_form_state=page_form_state,
            timezone=request.timezone or str(session.get("timezone") or "Asia/Shanghai"),
        )
        previous = self._as_dict(session.get("normalized_requirement"))
        # If state changed, reset previous to prevent old constraints leaking
        if state_reset:
            previous = {}
        updated = self._merge_requirement(previous, result["proposal_intent"], page_form_state)
        self._apply_context_flags(updated, self._context_text(conversation_history, message), previous)
        version = int(session.get("version") or 1) + 1
        session.update(
            {
                "status": "requirement_draft",
                "response_language": language,
                "version": version,
                "user_objective": objective,
                "context_summary": self._context_summary(updated, language),
                "normalized_requirement": updated,
                "deep_analysis": result["deep_analysis"],
                "pending_conflicts": self._conflicts(updated, language, objective),
                "pending_questions": result["pending_questions"],
                "warnings": result["warnings"],
                "page_form_state": page_form_state,
                "timezone": request.timezone,
                "updated_at": self._now(),
            }
        )
        self._record_field_changes(session, previous, updated, message, version)
        self._append_turn(session, "user", message)
        session["message"] = self._analysis_message(session)
        self._append_turn(session, "assistant", session["message"])
        self.store.put_requirement_session(session_id, session)
        self.store.append_audit("requirement_session_updated", session)
        return self._session_response(session)

    def confirm_requirement(
        self,
        site_id: str,
        session_id: str,
        request: RequirementSessionConfirmRequest,
    ) -> RequirementSessionResponse:
        if not request.confirmed:
            raise ValueError("Requirement confirmation requires confirmed=true.")
        session = self._get_session(site_id, session_id)
        if session.get("status") not in {"requirement_draft", "requirement_confirmed"}:
            raise ValueError("Only draft requirement sessions can be confirmed.")
        session["status"] = "requirement_confirmed"
        session["confirmed_at"] = self._now()
        session["confirmed_by"] = request.user_id
        session["message"] = (
            "Requirement confirmed. I can now generate the review cards."
            if session.get("response_language") != "zh-CN"
            else "需求已确认。现在可以进入卡片匹配。"
        )
        self._append_turn(session, "assistant", session["message"])
        self.store.put_requirement_session(session_id, session)
        self.store.append_audit("requirement_session_confirmed", session)
        return self._session_response(session)

    def create_card_draft(self, site_id: str, session_id: str) -> CardDraftResponse:
        session = self._get_session(site_id, session_id)
        if session.get("status") not in {"requirement_confirmed", "card_review"}:
            raise ValueError("Confirm the requirement session before generating review cards.")
        card_draft_id = self.store.new_id("card_draft")
        language = str(session.get("response_language") or "en-US")
        requirement = self._as_dict(session.get("normalized_requirement"))
        cards = self.review_builder.build(
            language=language,
            proposal_intent=requirement,
            intent_precheck=self._as_dict(session.get("deep_analysis")),
        )
        draft_strategy = self._draft_strategy_from_requirement(requirement)
        validation = self._validate_card_draft(draft_strategy, language)
        payload = {
            "card_draft_id": card_draft_id,
            "session_id": session_id,
            "site_id": site_id,
            "status": "card_review",
            "response_language": language,
            "requirement_version": int(session.get("version") or 1),
            "message": "Review cards generated from the confirmed requirement.",
            "cards": cards,
            "draft_strategy": draft_strategy,
            "confirmed_intent": self._confirmed_intent_from_requirement(session, requirement),
            "user_overrides": {},
            "validation": validation,
            "deep_analysis": self._as_dict(session.get("deep_analysis")),
            "warnings": list(session.get("warnings") or []),
        }
        session["status"] = "card_review"
        session["card_draft_id"] = card_draft_id
        session["updated_at"] = self._now()
        self.store.put_requirement_session(session_id, session)
        self.store.put_card_draft(card_draft_id, payload)
        self.store.append_audit("card_draft_created", payload)
        return self._card_response(payload)

    def get_card_draft(self, site_id: str, card_draft_id: str) -> CardDraftResponse:
        payload = self.store.get_card_draft(card_draft_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Card draft does not belong to this site.")
        return self._card_response(payload)

    def patch_card_draft(
        self,
        site_id: str,
        card_draft_id: str,
        request: CardDraftPatchRequest,
    ) -> CardDraftResponse:
        payload = self.store.get_card_draft(card_draft_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Card draft does not belong to this site.")
        if payload.get("status") != "card_review":
            raise ValueError("Only card_review drafts can be modified.")

        language = detect_response_language(request.message or "", request.response_language or payload.get("response_language"))
        updates = dict(request.updates or {})
        if request.message and not updates:
            parsed = self.parser.parse(
                user_objective=request.message,
                page_form_state={},
                conversation_history=[],
                timezone=request.timezone,
                response_language=language,
            )
            updates = self._card_updates_from_intent(parsed.proposal_intent or {})
        if request.message and "target_terminal_soc" not in updates:
            parsed_soc = self.parser.parse(
                user_objective=request.message,
                page_form_state={},
                conversation_history=[],
                timezone=request.timezone,
                response_language=language,
            ).proposal_intent or {}
            if parsed_soc.get("target_terminal_soc") is not None and str(parsed_soc.get("target_terminal_soc_source") or "") != "agent_reference_default":
                updates["target_terminal_soc"] = parsed_soc.get("target_terminal_soc")
        if not updates:
            raise ValueError("No card updates were provided or detected.")

        draft_strategy = self._apply_card_updates(self._as_dict(payload.get("draft_strategy")), updates)
        confirmed_intent = self._apply_card_updates(self._as_dict(payload.get("confirmed_intent")), updates)
        cards = self.review_builder.build(
            language=language,
            proposal_intent=confirmed_intent,
            intent_precheck=self._as_dict(payload.get("deep_analysis")),
        )
        payload["draft_strategy"] = draft_strategy
        payload["confirmed_intent"] = confirmed_intent
        payload["user_overrides"] = {**self._as_dict(payload.get("user_overrides")), **updates}
        payload["validation"] = self._validate_card_draft(draft_strategy, language)
        payload["message"] = self._card_patch_message(updates, language)
        payload["response_language"] = language
        payload["cards"] = cards
        self.store.put_card_draft(card_draft_id, payload)
        self.store.append_audit("card_draft_updated", payload)
        return self._card_response(payload)

    def confirm_card_draft(
        self,
        site_id: str,
        card_draft_id: str,
        request: CardDraftConfirmRequest,
    ) -> CardDraftResponse:
        if not request.confirmed:
            raise ValueError("Card draft confirmation requires confirmed=true.")
        payload = self.store.get_card_draft(card_draft_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Card draft does not belong to this site.")
        payload["status"] = "card_confirmed"
        payload["confirmed_at"] = self._now()
        payload["confirmed_by"] = request.user_id
        payload["message"] = "Card draft confirmed. It is ready for strategy proposal calculation."
        session_id = str(payload.get("session_id") or "")
        if session_id:
            session = self.store.get_requirement_session(session_id)
            session["status"] = "card_review"
            session["card_confirmed_at"] = payload["confirmed_at"]
            self.store.put_requirement_session(session_id, session)
        self.store.put_card_draft(card_draft_id, payload)
        self.store.append_audit("card_draft_confirmed", payload)
        return self._card_response(payload)

    def proposal_payload_from_card_draft(self, site_id: str, card_draft_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        draft = self.store.get_card_draft(card_draft_id)
        if draft.get("site_id") != site_id:
            raise ValueError("Card draft does not belong to this site.")
        if draft.get("status") != "card_confirmed":
            raise ValueError("Confirm the card draft before creating a strategy proposal.")
        request_payload = dict(payload)
        request_payload["confirmed_intent"] = self._as_dict(draft.get("confirmed_intent"))
        request_payload["page_form_state"] = {
            **self._as_dict(payload.get("page_form_state")),
            **self._as_dict(draft.get("draft_strategy")),
        }
        request_payload["response_language"] = draft.get("response_language")
        return request_payload

    def _analyze(
        self,
        *,
        site_id: str,
        objective: str,
        parser_objective: str | None = None,
        conversation_history: list[dict[str, str]] | None = None,
        language: str,
        page_form_state: dict[str, Any],
        timezone: str,
    ) -> dict[str, Any]:
        parsed = self.parser.parse(
            user_objective=parser_objective or objective,
            page_form_state=page_form_state,
            conversation_history=conversation_history or [],
            timezone=timezone,
            response_language=language,
        )
        proposal_intent = dict(parsed.proposal_intent or {})
        if proposal_intent:
            proposal_intent["response_language"] = language
            proposal_intent.setdefault("assumptions", parsed.assumptions)
            self._apply_target_terminal_soc_reference(proposal_intent, page_form_state)
        forecast_payload, forecast_warnings = self._preview_forecast(site_id, proposal_intent, timezone)
        deep_analysis = self.precheck_builder.build(
            language=language,
            user_objective=objective,
            proposal_intent=proposal_intent or None,
            page_form_state=page_form_state,
            forecast_payload=forecast_payload,
            forecast_warnings=forecast_warnings,
            timezone=timezone,
        ) or {}
        return {
            "proposal_intent": proposal_intent,
            "deep_analysis": deep_analysis,
            "pending_questions": [self._as_dict(item) for item in parsed.questions],
            "warnings": [*list(parsed.warnings or []), *forecast_warnings],
        }

    def _preview_forecast(self, site_id: str, proposal_intent: dict[str, Any], timezone: str) -> tuple[dict[str, Any] | None, list[str]]:
        if not proposal_intent:
            return None, []
        effective_minutes = self._effective_horizon_minutes(proposal_intent)
        effective_hours = max(1, (effective_minutes + 59) // 60)
        try:
            created = self.forecast_api.create_forecast(
                site_id,
                {
                    "horizon_hours": effective_hours,
                    "horizon_minutes": effective_minutes,
                    "horizon_end_time": proposal_intent.get("horizon_end_time"),
                    "horizon_source": str(proposal_intent.get("horizon_source") or "duration"),
                    "resolution_seconds": 900,
                    "timezone": timezone,
                    "usage_mode": "preview",
                },
            )
            latest = self.forecast_api.get_forecast(str(created["forecast_id"]))
            quality = latest.get("quality_report") if isinstance(latest.get("quality_report"), dict) else {}
            warnings = [str(item) for item in quality.get("warnings", []) if item]
            warnings.extend(str(item) for item in quality.get("errors", []) if item)
            return latest, warnings
        except Exception as exc:
            return None, [f"Forecast preview is unavailable: {exc}"]

    def _request_history(self, conversation_history: list[Any] | None) -> list[dict[str, str]]:
        history: list[dict[str, str]] = []
        for message in conversation_history or []:
            item = message if isinstance(message, dict) else self._as_dict(message)
            role = str(item.get("role") or "").strip().lower()
            content = str(item.get("content") or "").strip()
            if role and content:
                history.append({"role": role, "content": content})
        return history[-self.MAX_RECENT_TURNS :]

    def _session_history(self, session: dict[str, Any]) -> list[dict[str, str]]:
        history = self._request_history(session.get("recent_turns"))
        current = str(session.get("user_objective") or "").strip()
        if not history and current:
            history = [{"role": "user", "content": current}]
        return history[-self.MAX_RECENT_TURNS :]

    @staticmethod
    def _context_text(conversation_history: list[dict[str, str]], current_message: str) -> str:
        turns = [str(item.get("content") or "").strip() for item in conversation_history if str(item.get("content") or "").strip()]
        if current_message.strip():
            turns.append(current_message.strip())
        return "\n".join(turns[-6:])

    def _objective_with_history(self, user_objective: str, conversation_history: list[dict[str, str]], language: str) -> str:
        objective = str(user_objective or "").strip()
        if not conversation_history:
            return objective
        prefix = "上下文历史:" if language == "zh-CN" else "Conversation history:"
        history_text = "\n".join(
            f"{item.get('role', 'user')}: {str(item.get('content') or '').strip()}"
            for item in conversation_history[-self.MAX_RECENT_TURNS :]
            if str(item.get("content") or "").strip()
        )
        if not history_text:
            return objective
        return f"{prefix}\n{history_text}\nCurrent user objective:\n{objective}" if objective else f"{prefix}\n{history_text}"

    @staticmethod
    def _seed_recent_turns(
        conversation_history: list[dict[str, str]],
        user_objective: str,
        now: str,
    ) -> list[dict[str, Any]]:
        turns = [
            {"role": item.get("role", "user"), "content": str(item.get("content") or "").strip(), "created_at": now}
            for item in conversation_history
            if str(item.get("content") or "").strip()
        ]
        if user_objective.strip() and (not turns or turns[-1].get("content") != user_objective.strip()):
            turns.append({"role": "user", "content": user_objective.strip(), "created_at": now})
        return turns[-RequirementWorkflowService.MAX_RECENT_TURNS :]

    @staticmethod
    def _apply_context_flags(
        requirement: dict[str, Any],
        context_text: str,
        previous: dict[str, Any] | None = None,
    ) -> None:
        text = str(context_text or "").lower()
        if not text:
            return

        constraints = requirement.setdefault("constraints", {}) if isinstance(requirement, dict) else {}
        if not isinstance(constraints, dict):
            constraints = {}
            requirement["constraints"] = constraints

        closed = any(term in text for term in ("factory is closed", "factory closed", "closed factory", "工厂关闭", "工厂停工", "停工"))
        no_load = any(term in text for term in ("no load", "no demand", "load is zero", "无负荷", "没有负荷", "没有负载", "无负载"))
        if closed:
            requirement["factory_closed"] = True
            constraints["factory_closed"] = True
        if no_load:
            requirement["load_required"] = False
            constraints["load_required"] = False
        if closed and no_load:
            requirement["operating_context"] = "factory_closed_no_load"
        elif closed:
            requirement["operating_context"] = "factory_closed"
        elif no_load:
            requirement["operating_context"] = "no_load"

        if previous:
            if previous.get("target_terminal_soc") is not None and requirement.get("target_terminal_soc") is None:
                requirement["target_terminal_soc"] = previous.get("target_terminal_soc")
                requirement["target_terminal_soc_source"] = previous.get("target_terminal_soc_source") or "previous_requirement"
            if previous.get("target_terminal_soc") is not None and requirement.get("target_terminal_soc") == previous.get("target_terminal_soc"):
                requirement["target_terminal_soc_source"] = previous.get("target_terminal_soc_source") or requirement.get("target_terminal_soc_source") or "previous_requirement"

    @staticmethod
    def _normalize_requirement(proposal_intent: dict[str, Any], page_form_state: dict[str, Any]) -> dict[str, Any]:
        requirement = dict(proposal_intent or {})
        requirement.setdefault("mode", "balanced")
        requirement.setdefault("objectives", [])
        requirement.setdefault("requested_windows", [])
        requirement.setdefault("constraints", {})
        requirement.setdefault("allowed_modes", [])
        if "target_terminal_soc" not in requirement and page_form_state.get("target_terminal_soc") is not None:
            requirement["target_terminal_soc"] = page_form_state.get("target_terminal_soc")
            requirement["target_terminal_soc_source"] = "page_form_state"
        return requirement

    def _merge_requirement(
        self,
        previous: dict[str, Any],
        proposal_intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        patch = self._normalize_requirement(proposal_intent, page_form_state)
        result = dict(previous)
        for key, value in patch.items():
            if key == "target_terminal_soc":
                source = str(patch.get("target_terminal_soc_source") or "")
                if previous.get("target_terminal_soc") is not None and source == "agent_reference_default":
                    continue
            if key in {"requested_windows", "objectives", "allowed_modes", "assumptions"}:
                if value:
                    result[key] = value
                continue
            if key == "constraints":
                result[key] = {**self._as_dict(result.get("constraints")), **self._as_dict(value)}
                continue
            if value is not None and value != "":
                result[key] = value
        return result

    @staticmethod
    def _context_summary(requirement: dict[str, Any], language: str) -> str:
        zh = language == "zh-CN"
        mode = str(requirement.get("mode") or "balanced")
        windows = requirement.get("requested_windows") if isinstance(requirement.get("requested_windows"), list) else []
        window_text = ", ".join(
            f"{item.get('start')}-{item.get('end')} {item.get('operation')}"
            for item in windows
            if isinstance(item, dict) and item.get("start") and item.get("end")
        )
        soc = requirement.get("target_terminal_soc")
        constraints = requirement.get("constraints") if isinstance(requirement.get("constraints"), dict) else {}
        parts = [
            f"mode={mode}" if not zh else f"模式={mode}",
            f"windows={window_text or 'none'}" if not zh else f"时段={window_text or '无'}",
        ]
        if soc is not None:
            parts.append(f"target SOC={RequirementWorkflowService._fmt_pct(soc)}" if not zh else f"目标SOC={RequirementWorkflowService._fmt_pct(soc)}")
        operating_context = str(requirement.get("operating_context") or "").strip()
        if operating_context:
            parts.append(f"context={operating_context}")
            if not zh and operating_context in {"factory_closed_no_load", "no_load"}:
                parts.append("no load")
        if constraints.get("forbid_low_price_charging"):
            parts.append("forbid low-price charging" if not zh else "禁止低价充电")
        return "; ".join(parts)

    def _analysis_message(self, session: dict[str, Any]) -> str:
        deep = self._as_dict(session.get("deep_analysis"))
        text = str(deep.get("text") or "").strip()
        language = str(session.get("response_language") or "en-US")
        suffix = (
            "You can keep refining the requirement. When it is correct, say \"confirm requirement\" to generate review cards."
            if language != "zh-CN"
            else "你可以继续优化需求；确认无误后，说“确认需求”进入卡片匹配。"
        )
        return f"{text}\n\n{suffix}" if text else suffix

    @staticmethod
    def _conflicts(requirement: dict[str, Any], language: str, objective: str | None = None) -> list[dict[str, Any]]:
        conflicts: list[dict[str, Any]] = []
        objective_text = str(objective or "").lower()
        constraints = requirement.get("constraints") if isinstance(requirement.get("constraints"), dict) else {}
        windows = requirement.get("requested_windows") if isinstance(requirement.get("requested_windows"), list) else []
        soc = requirement.get("target_terminal_soc")
        try:
            soc_number = float(soc)
        except (TypeError, ValueError):
            soc_number = None
        if soc_number is not None and not 0 <= soc_number <= 1:
            conflicts.append(
                {
                    "code": "target_soc_out_of_range",
                    "severity": "error",
                    "field": "target_terminal_soc",
                    "message": (
                        "Target SOC must be between 0% and 100%. Please set a feasible final SOC, for example 50% to 90% depending on reserve requirements."
                        if language != "zh-CN"
                        else "目标 SOC 必须在 0% 到 100% 之间。请设置可执行的最终 SOC，例如根据备用要求设置为 50% 到 90%。"
                    ),
                    "suggestion": "Use a ratio between 0 and 1, such as 0.9 for 90%.",
                }
            )
        has_user_charge = any(
            isinstance(window, dict)
            and window.get("source") == "user_objective"
            and str(window.get("operation") or "").lower() == "charge"
            for window in windows
        )
        if constraints.get("forbid_low_price_charging") and has_user_charge:
            conflicts.append(
                {
                    "code": "user_charge_vs_low_price_forbidden",
                    "severity": "warning",
                    "message": (
                        "The user specified a charge window while also forbidding low-price charging. If the window is low-price, user-specified windows should be confirmed as the exception."
                        if language != "zh-CN"
                        else "用户指定了充电窗口，同时禁止低价充电；如果该窗口属于低价时段，需要确认用户指定窗口是否作为例外。"
                    ),
                    "suggestion": "Either allow the specified charge window as an exception, or remove the charge window.",
                }
            )
        has_user_discharge = any(
            isinstance(window, dict)
            and str(window.get("operation") or "").lower() == "discharge"
            for window in windows
        ) or "discharge" in objective_text or "discharging" in objective_text
        if requirement.get("factory_closed") and requirement.get("load_required") is False and has_user_discharge:
            conflicts.append(
                {
                    "code": "closed_factory_no_load_discharge",
                    "severity": "warning",
                    "message": (
                        "The factory is marked closed with no load, but the requirement asks for discharge. With no site load, forced discharge may be unnecessary or may export energy instead of serving demand."
                        if language != "zh-CN"
                        else "已识别工厂停工且无负荷，但需求要求放电。无站内负荷时强制放电可能没有必要，或会变成上网送电而不是服务负荷。"
                    ),
                    "suggestion": "Consider standby/self-consumption only, keep a higher reserve SOC, or confirm that export discharge is intended.",
                }
            )
        return conflicts

    @staticmethod
    def _draft_strategy_from_requirement(requirement: dict[str, Any]) -> dict[str, Any]:
        windows = [
            window
            for window in requirement.get("requested_windows", [])
            if isinstance(window, dict) and window.get("start") and window.get("end")
        ] if isinstance(requirement.get("requested_windows"), list) else []
        slots = []
        for index, window in enumerate(windows):
            operation = str(window.get("operation") or "discharge").lower()
            if operation not in {"charge", "discharge"}:
                operation = "discharge"
            slots.append(
                {
                    "id": f"requirement-slot-{index + 1}",
                    "days": list(window.get("days") or []),
                    "start": str(window.get("start") or "00:00")[:5],
                    "end": str(window.get("end") or "23:59")[:5],
                    "operation": operation,
                    "status": operation,
                    "allow_grid_charging": bool(operation == "charge"),
                    "soc_limit_pct": RequirementWorkflowService._soc_pct(requirement.get("target_terminal_soc"), default=60),
                }
            )
        control_window = requirement.get("control_window") if isinstance(requirement.get("control_window"), dict) else {}
        if slots:
            control_window = {
                "start": slots[0]["start"],
                "end": slots[-1]["end"],
                "days": list(dict.fromkeys(day for slot in slots for day in slot.get("days", []))) or list(control_window.get("days") or []),
            }
        return {
            "mode": "peak_shaving" if str(requirement.get("mode")) in {"profit", "peak_shaving"} else str(requirement.get("mode") or "balanced"),
            "secondary_focus": requirement.get("secondary_focus"),
            "target_terminal_soc": requirement.get("target_terminal_soc"),
            "control_window": control_window,
            "time_slots": slots,
            "power_control_target_applies_to_all_slots": False,
        }

    @staticmethod
    def _confirmed_intent_from_requirement(session: dict[str, Any], requirement: dict[str, Any]) -> dict[str, Any]:
        confirmed = dict(requirement)
        confirmed["intent_id"] = session.get("session_id")
        confirmed["session_id"] = session.get("session_id")
        confirmed["response_language"] = session.get("response_language")
        confirmed["confirmed_at"] = session.get("confirmed_at") or RequirementWorkflowService._now()
        confirmed["intent_precheck"] = session.get("deep_analysis")
        return confirmed

    @staticmethod
    def _card_updates_from_intent(intent: dict[str, Any]) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        if intent.get("target_terminal_soc") is not None and str(intent.get("target_terminal_soc_source") or "") != "agent_reference_default":
            updates["target_terminal_soc"] = intent.get("target_terminal_soc")
        windows = intent.get("requested_windows") if isinstance(intent.get("requested_windows"), list) else []
        explicit_windows = [window for window in windows if isinstance(window, dict) and window.get("source") == "user_objective"]
        if explicit_windows:
            updates["requested_windows"] = explicit_windows
        for field in ("grid_import_cap_kw", "grid_export_cap_kw", "reserve_minimum_pct", "maximum_discharge_pct"):
            if intent.get(field) is not None:
                updates[field] = intent.get(field)
        return updates

    @staticmethod
    def _apply_card_updates(target: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
        result = dict(target)
        if "target_terminal_soc" in updates:
            result["target_terminal_soc"] = updates["target_terminal_soc"]
            result["target_terminal_soc_source"] = "card_user_override"
            for slot in result.get("time_slots", []) if isinstance(result.get("time_slots"), list) else []:
                if isinstance(slot, dict):
                    slot["soc_limit_pct"] = RequirementWorkflowService._soc_pct(updates["target_terminal_soc"], default=60)
        if "requested_windows" in updates and isinstance(updates["requested_windows"], list):
            result["requested_windows"] = updates["requested_windows"]
            result["time_slots"] = [
                {
                    "days": list(window.get("days") or []),
                    "start": str(window.get("start") or "00:00")[:5],
                    "end": str(window.get("end") or "23:59")[:5],
                    "operation": str(window.get("operation") or "discharge"),
                    "status": str(window.get("operation") or "discharge"),
                    "soc_limit_pct": RequirementWorkflowService._soc_pct(result.get("target_terminal_soc"), default=60),
                }
                for window in updates["requested_windows"]
                if isinstance(window, dict)
            ]
        for field in ("grid_import_cap_kw", "grid_export_cap_kw", "reserve_minimum_pct", "maximum_discharge_pct"):
            if field in updates:
                result[field] = updates[field]
        return result

    @staticmethod
    def _validate_card_draft(strategy: dict[str, Any], language: str) -> dict[str, Any]:
        warnings = []
        soc = strategy.get("target_terminal_soc")
        try:
            soc_number = float(soc)
        except (TypeError, ValueError):
            soc_number = None
        if soc_number is not None and not 0 <= soc_number <= 1:
            warnings.append("Target terminal SOC should be a ratio between 0 and 1.")
        return {"status": "warning" if warnings else "pass", "warnings": warnings}

    @staticmethod
    def _card_patch_message(updates: dict[str, Any], language: str) -> str:
        if language == "zh-CN":
            return "已更新卡片草稿参数。"
        fields = ", ".join(sorted(str(key) for key in updates))
        return f"Updated card draft parameters: {fields}."

    @staticmethod
    def _answer_from_deep_analysis(message: str, session: dict[str, Any], language: str) -> str:
        deep = session.get("deep_analysis") if isinstance(session.get("deep_analysis"), dict) else {}
        if language == "zh-CN":
            return str(deep.get("reason") or deep.get("forecast_judgement") or "当前回答基于已解析需求、预测数据和天气影响。")
        return str(deep.get("reason") or deep.get("forecast_judgement") or "This answer is based on the parsed requirement, forecast data, and weather impact.")

    @staticmethod
    def _merged_objective(session: dict[str, Any], message: str, language: str) -> tuple[str, bool]:
        """Merge old and new objectives. Returns (objective, state_reset).

        If physical state (grid/SOC/PV/time) has changed, REPLACE the old
        objective entirely and return state_reset=True so downstream merges
        also reset.
        """
        original = str(session.get("user_objective") or "").strip()
        new_message = message.strip()

        # Detect physical state change
        try:
            from .telemetry_reset_engine import TelemetryFingerprint
            old_fp = TelemetryFingerprint.from_text(original)
            new_fp = TelemetryFingerprint.from_text(new_message)
            if new_fp.grid_status != "unknown" or new_fp.soc_bucket != "unknown":
                if old_fp.needs_reset(new_fp):
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.info(
                        "REQUIREMENT STATE CHANGE: %s. REPLACING old objective AND constraints.",
                        ", ".join(new_fp.changed_from(old_fp)),
                    )
                    return new_message, True  # REPLACE
        except Exception:
            pass

        summary = str(session.get("context_summary") or "").strip()
        if language == "zh-CN":
            return f"{original}\n当前上下文摘要：{summary}\n用户补充或修改：{new_message}", False
        return f"{original}\nCurrent context summary: {summary}\nUser follow-up update: {new_message}", False

    @staticmethod
    def _initial_field_history(requirement: dict[str, Any], now: str) -> dict[str, list[dict[str, Any]]]:
        history: dict[str, list[dict[str, Any]]] = {}
        for field in ("mode", "target_terminal_soc", "control_window", "requested_windows"):
            if requirement.get(field) is not None:
                history[field] = [{"value": requirement.get(field), "source": "initial_user_requirement", "version": 1, "created_at": now}]
        return history

    @staticmethod
    def _record_field_changes(session: dict[str, Any], previous: dict[str, Any], updated: dict[str, Any], message: str, version: int) -> None:
        history = session.get("field_history") if isinstance(session.get("field_history"), dict) else {}
        now = RequirementWorkflowService._now()
        for field in ("mode", "target_terminal_soc", "control_window", "requested_windows", "constraints"):
            if previous.get(field) != updated.get(field):
                history.setdefault(field, []).append(
                    {"value": updated.get(field), "source": "user_requirement_update", "message": message, "version": version, "created_at": now}
                )
        session["field_history"] = history

    @classmethod
    def _append_turn(cls, session: dict[str, Any], role: str, content: str) -> None:
        turns = session.get("recent_turns") if isinstance(session.get("recent_turns"), list) else []
        turns.append({"role": role, "content": content, "version": session.get("version"), "created_at": cls._now()})
        session["recent_turns"] = turns[-cls.MAX_RECENT_TURNS :]

    def _get_session(self, site_id: str, session_id: str) -> dict[str, Any]:
        session = self.store.get_requirement_session(session_id)
        if session.get("site_id") != site_id:
            raise ValueError("Requirement session does not belong to this site.")
        return session

    @staticmethod
    def _session_response(session: dict[str, Any]) -> RequirementSessionResponse:
        return RequirementSessionResponse(
            session_id=str(session.get("session_id")),
            site_id=str(session.get("site_id")),
            status=session.get("status", "requirement_draft"),
            response_language=str(session.get("response_language") or "en-US"),
            version=int(session.get("version") or 1),
            message=str(session.get("message") or ""),
            context_summary=str(session.get("context_summary") or ""),
            normalized_requirement=session.get("normalized_requirement") if isinstance(session.get("normalized_requirement"), dict) else {},
            deep_analysis=session.get("deep_analysis") if isinstance(session.get("deep_analysis"), dict) else {},
            field_history=session.get("field_history") if isinstance(session.get("field_history"), dict) else {},
            recent_turns=session.get("recent_turns") if isinstance(session.get("recent_turns"), list) else [],
            pending_conflicts=session.get("pending_conflicts") if isinstance(session.get("pending_conflicts"), list) else [],
            pending_questions=session.get("pending_questions") if isinstance(session.get("pending_questions"), list) else [],
            warnings=[str(item) for item in session.get("warnings", [])],
        )

    @staticmethod
    def _card_response(payload: dict[str, Any]) -> CardDraftResponse:
        allowed = set(CardDraftResponse.model_fields)
        return CardDraftResponse(**{key: value for key, value in payload.items() if key in allowed})

    @staticmethod
    def _apply_target_terminal_soc_reference(proposal_intent: dict[str, Any], page_form_state: dict[str, Any]) -> None:
        if proposal_intent.get("target_terminal_soc") is not None:
            proposal_intent.setdefault("target_terminal_soc_source", "user_objective")
            return
        form_value = page_form_state.get("target_terminal_soc")
        if form_value is not None:
            proposal_intent["target_terminal_soc"] = form_value
            proposal_intent["target_terminal_soc_source"] = "page_form_state"
            return
        proposal_intent["target_terminal_soc"] = RequirementWorkflowService.TARGET_TERMINAL_SOC_REFERENCE
        proposal_intent["target_terminal_soc_source"] = "agent_reference_default"

    @staticmethod
    def _effective_horizon_minutes(proposal_intent: dict[str, Any]) -> int:
        try:
            minutes = int(proposal_intent.get("horizon_minutes"))
            if minutes > 0:
                return min(minutes, 24 * 60)
        except (TypeError, ValueError):
            pass
        try:
            hours = int(proposal_intent.get("horizon_hours") or 24)
        except (TypeError, ValueError):
            hours = 24
        return max(1, min(hours, 24)) * 60

    @staticmethod
    def _soc_pct(value: Any, default: float = 60) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return default
        return round(number * 100 if 0 <= number <= 2 else number, 6)

    @staticmethod
    def _fmt_pct(value: Any) -> str:
        try:
            number = float(value)
        except (TypeError, ValueError):
            pct = 0
        else:
            pct = number * 100 if 0 <= number <= 2 else number
        return f"{int(pct)}%" if float(pct).is_integer() else f"{pct:.1f}%"

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        if hasattr(value, "model_dump"):
            return value.model_dump(exclude_none=True, mode="json")
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _now() -> str:
        return datetime.now().astimezone().isoformat(timespec="seconds")
