from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from ..repositories import AgentStore
from ..schemas import (
    ApplyDraftRequest,
    ApplyDraftResponse,
    ConfirmIntentRequest,
    ConfirmIntentResponse,
    ForecastResponse,
    CardDraftConfirmRequest,
    CardDraftPatchRequest,
    CardDraftResponse,
    IntentFollowupRequest,
    IntentFollowupResponse,
    IntentRequest,
    IntentResponse,
    MpcPrecheckRequest,
    ProposalRequest,
    ProposalResponse,
    RequirementSessionConfirmRequest,
    RequirementSessionMessageRequest,
    RequirementSessionRequest,
    RequirementSessionResponse,
    SaveStrategyRequest,
    SaveStrategyResponse,
    StrategyCurrentResponse,
    ValidateStrategyRequest,
    ValidateStrategyResponse,
)
from ..services import IntentService, ProposalService, RequirementWorkflowService, StrategyService
from ..services.time_intent_parser import normalize_range_minutes


router = APIRouter()

store = AgentStore()
intent_service = IntentService(store=store)
proposal_service = ProposalService(store=store, intent_service=intent_service)
strategy_service = StrategyService(store=store)
requirement_workflow_service = RequirementWorkflowService(store=store)


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "strategy-agent"}


@router.post("/sites/{site_id}/agent/intent", response_model=IntentResponse)
def create_intent(site_id: str, request: IntentRequest) -> IntentResponse:
    try:
        return intent_service.parse_intent(site_id, request)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/intent/{intent_id}/enhance")
def enhance_intent(site_id: str, intent_id: str):
    """Generate LLM-enhanced response for an existing intent."""
    from ..services.strategy_constraint_dict import get_strategy_for_scenario
    from ..services.llm_response_generator import LlmResponseGenerator
    intent = store.get_intent(intent_id)
    if intent.get("site_id") != site_id:
        raise HTTPException(status_code=404, detail="Intent does not belong to this site.")
    precheck = intent.get("intent_precheck") or {}
    scenario = precheck.get("scenario") or "balanced"
    extracted_state = precheck.get("extracted_state") or {}
    strategy_mode = get_strategy_for_scenario(scenario)
    generator = LlmResponseGenerator()
    if generator.client is None:
        return {"text": precheck.get("text", ""), "source": "template", "reason": "llm_unavailable"}
    try:
        llm_text = generator.generate(
            user_objective=str(intent.get("user_objective", "")),
            extracted_state=extracted_state,
            scenario=scenario,
            strategy_mode=strategy_mode,
            language=intent.get("response_language", "zh-CN"),
            timeout=20.0,
        )
        if llm_text and len(llm_text) > 50:
            precheck["text"] = llm_text
            precheck["text_source"] = "llm"
            intent["intent_precheck"] = precheck
            store.put_intent(intent_id, intent)
            return {"text": llm_text, "source": "llm"}
    except Exception:
        pass
    return {"text": precheck.get("text", ""), "source": "template"}


@router.post("/sites/{site_id}/agent/intent/{intent_id}/followup", response_model=IntentFollowupResponse)
def followup_intent(site_id: str, intent_id: str, request: IntentFollowupRequest) -> IntentFollowupResponse:
    try:
        return intent_service.handle_followup(site_id, intent_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/intent/{intent_id}/confirm", response_model=ConfirmIntentResponse)
def confirm_intent(site_id: str, intent_id: str, request: ConfirmIntentRequest) -> ConfirmIntentResponse:
    try:
        return intent_service.confirm_intent(
            site_id=site_id,
            intent_id=intent_id,
            confirmed=request.confirmed,
            user_id=request.user_id,
            page_form_state=_as_dict(request.page_form_state),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/requirement-sessions", response_model=RequirementSessionResponse)
def create_requirement_session(site_id: str, request: RequirementSessionRequest) -> RequirementSessionResponse:
    try:
        return requirement_workflow_service.create_session(site_id, request)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/requirement-sessions/{session_id}/messages", response_model=RequirementSessionResponse)
def create_requirement_session_message(site_id: str, session_id: str, request: RequirementSessionMessageRequest) -> RequirementSessionResponse:
    try:
        return requirement_workflow_service.add_message(site_id, session_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/requirement-sessions/{session_id}/confirm", response_model=RequirementSessionResponse)
def confirm_requirement_session(site_id: str, session_id: str, request: RequirementSessionConfirmRequest) -> RequirementSessionResponse:
    try:
        return requirement_workflow_service.confirm_requirement(site_id, session_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/requirement-sessions/{session_id}/card-draft", response_model=CardDraftResponse)
def create_card_draft_from_requirement(site_id: str, session_id: str) -> CardDraftResponse:
    try:
        return requirement_workflow_service.create_card_draft(site_id, session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sites/{site_id}/agent/card-drafts/{card_draft_id}", response_model=CardDraftResponse)
def get_card_draft(site_id: str, card_draft_id: str) -> CardDraftResponse:
    try:
        return requirement_workflow_service.get_card_draft(site_id, card_draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/sites/{site_id}/agent/card-drafts/{card_draft_id}", response_model=CardDraftResponse)
def patch_card_draft(site_id: str, card_draft_id: str, request: CardDraftPatchRequest) -> CardDraftResponse:
    try:
        return requirement_workflow_service.patch_card_draft(site_id, card_draft_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/card-drafts/{card_draft_id}/confirm", response_model=CardDraftResponse)
def confirm_card_draft(site_id: str, card_draft_id: str, request: CardDraftConfirmRequest) -> CardDraftResponse:
    try:
        return requirement_workflow_service.confirm_card_draft(site_id, card_draft_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/agent/card-drafts/{card_draft_id}/strategy-proposals", response_model=ProposalResponse)
def create_strategy_proposal_from_card_draft(site_id: str, card_draft_id: str, request: ProposalRequest) -> ProposalResponse:
    try:
        payload = requirement_workflow_service.proposal_payload_from_card_draft(
            site_id,
            card_draft_id,
            request.model_dump(exclude_none=True, mode="json"),
        )
        return proposal_service.create_proposal(site_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/mpc-input/precheck")
def mpc_precheck(site_id: str, request: MpcPrecheckRequest) -> dict[str, Any]:
    try:
        return proposal_service.precheck(site_id, request.model_dump(exclude_none=True, mode="json"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/sites/{site_id}/strategy/current", response_model=StrategyCurrentResponse)
def current_strategy(site_id: str) -> StrategyCurrentResponse:
    return StrategyCurrentResponse(**strategy_service.current_strategy(site_id))


@router.get("/sites/{site_id}/forecast", response_model=ForecastResponse)
def latest_forecast(
    site_id: str,
    range_value: str = Query("24h", alias="range"),
    horizon_minutes: int | None = Query(None),
    horizon_end_time: str | None = Query(None),
    horizon_source: str = Query("duration"),
    timezone: str = Query("Asia/Shanghai"),
    force_refresh: bool = Query(False),
) -> ForecastResponse:
    try:
        effective_minutes = _normalize_horizon_minutes(horizon_minutes, range_value)
        horizon_hours = max(1, math.ceil(effective_minutes / 60))
        normalized_end_time = horizon_end_time.strip() if horizon_end_time and horizon_end_time.strip() else None
        normalized_source = horizon_source.strip() if horizon_source and horizon_source.strip() else "duration"
        return proposal_service.forecast(
            site_id,
            horizon_hours=horizon_hours,
            horizon_minutes=effective_minutes,
            horizon_end_time=normalized_end_time,
            horizon_source=normalized_source,
            timezone=timezone,
            force_refresh=force_refresh,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/strategy/proposals", response_model=ProposalResponse)
def create_proposal(site_id: str, request: ProposalRequest) -> ProposalResponse:
    try:
        return proposal_service.create_proposal(site_id, request.model_dump(exclude_none=True, mode="json"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/strategy/validate", response_model=ValidateStrategyResponse)
def validate_strategy(site_id: str, request: ValidateStrategyRequest) -> ValidateStrategyResponse:
    try:
        return proposal_service.validate_strategy(site_id, request.model_dump(exclude_none=True, mode="json"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/sites/{site_id}/strategy/draft", response_model=ApplyDraftResponse)
def apply_draft(site_id: str, request: ApplyDraftRequest) -> ApplyDraftResponse:
    try:
        return strategy_service.apply_draft(
            site_id=site_id,
            proposal_id=request.proposal_id,
            apply_confirmed=request.apply_confirmed,
            user_id=request.user_id,
            approved_card_ids=request.approved_card_ids,
            approved_group_modes=request.approved_group_modes,
            debug_confirmed=request.debug_confirmed,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sites/{site_id}/strategy/save", response_model=SaveStrategyResponse)
def save_strategy(site_id: str, request: SaveStrategyRequest) -> SaveStrategyResponse:
    try:
        return strategy_service.save_strategy(
            site_id=site_id,
            draft_id=request.draft_id,
            strong_confirmation=request.strong_confirmation,
            user_id=request.user_id,
            page_form_state=request.page_form_state,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _normalize_horizon_minutes(horizon_minutes: int | None, range_value: str) -> int:
    if horizon_minutes is not None:
        if horizon_minutes <= 0:
            raise ValueError("horizon_minutes must be positive.")
        if horizon_minutes > 24 * 60:
            raise ValueError("horizon_minutes must be within 24 hours.")
        return horizon_minutes
    minutes = _parse_range_minutes(range_value)
    if minutes > 24 * 60:
        raise ValueError("range must be within 24 hours.")
    return minutes


def _parse_range_minutes(value: str) -> int:
    return normalize_range_minutes(value)


def _parse_range_hours(value: str) -> int:
    return max(1, math.ceil(_parse_range_minutes(value) / 60))


def _as_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True, mode="json")
    if isinstance(value, dict):
        return value
    return {}
