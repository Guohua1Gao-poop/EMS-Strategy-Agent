from __future__ import annotations

import math
import json
import os
from hmac import compare_digest
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from ..forecast_service.api import ForecastApi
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


class RestBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(RestBaseModel):
    status: str
    service: str
    api_version: str


class VersionResponse(RestBaseModel):
    service: str
    api_version: str
    app_version: str


class ApiKeyPrincipal(RestBaseModel):
    name: str
    key_id: str
    allowed_site_ids: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)


class SiteSummary(RestBaseModel):
    site_id: str
    display_name: str | None = None
    station_name: str | None = None
    site_alias: str | None = None
    station_location: str | None = None
    status: str = "available"
    timezone: str | None = None


class SiteListResponse(RestBaseModel):
    items: list[SiteSummary] = Field(default_factory=list)


class SiteDetailResponse(SiteSummary):
    config: dict[str, Any] = Field(default_factory=dict)
    capabilities: dict[str, Any] = Field(default_factory=dict)


class ForecastCreateRequest(RestBaseModel):
    run_id: str | None = None
    horizon_hours: int = 24
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str = "default"
    resolution_seconds: int = 900
    generated_at: str | None = None
    timezone: str = "Asia/Shanghai"
    forecast_profile: str = "mvp_baseline"
    usage_mode: str = "preview"
    intent_id: str | None = None
    confirmed_at: str | None = None
    allow_demo_site_config: bool = True


class ForecastCreateResponse(RestBaseModel):
    forecast_id: str
    site_id: str
    generated_at: str
    status: str
    quality_status: str
    records_count: int
    horizon_hours: int
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str | None = None
    forecast_package_path: str | None = None
    usage_mode: str
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ForecastPackageResponse(RestBaseModel):
    forecast_id: str
    site_id: str
    generated_at: str
    status: str = "ready"
    quality_status: str | None = None
    records_count: int = 0
    forecast: dict[str, Any] = Field(default_factory=dict)


class StrategyApplicationRequest(SaveStrategyRequest):
    """Final strong-confirmation save request for a reviewed draft."""


class StrategyApplicationResponse(SaveStrategyResponse):
    application_id: str


def require_api_key(
    request: Request,
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> ApiKeyPrincipal:
    configs = _api_key_configs()
    if not _api_auth_enabled(configs):
        return ApiKeyPrincipal(name="local-dev", key_id="auth-disabled", allowed_site_ids=["*"])
    if not configs:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API key authentication is enabled, but no API keys are configured.",
        )

    presented = _presented_api_key(authorization=authorization, x_api_key=x_api_key)
    if not presented:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing API key. Use Authorization: Bearer <api_key> or X-API-Key.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    for config in configs:
        key = str(config.get("key") or "")
        if key and compare_digest(presented, key):
            principal = ApiKeyPrincipal(
                name=str(config.get("name") or config.get("key_id") or "api-client"),
                key_id=str(config.get("key_id") or config.get("name") or "api-key"),
                allowed_site_ids=[str(item) for item in config.get("allowed_site_ids", ["*"])],
                permissions=[str(item) for item in config.get("permissions", ["*"])],
            )
            _ensure_site_allowed(request, principal)
            return principal

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid API key.",
        headers={"WWW-Authenticate": "Bearer"},
    )


router = APIRouter()
public_router = APIRouter(prefix="/api/v1", tags=["REST API v1"])
protected_router = APIRouter(
    prefix="/api/v1",
    tags=["REST API v1"],
    dependencies=[Depends(require_api_key)],
)

store = AgentStore()
intent_service = IntentService(store=store)
proposal_service = ProposalService(store=store, intent_service=intent_service)
strategy_service = StrategyService(store=store)
forecast_api = ForecastApi()
requirement_workflow_service = RequirementWorkflowService(store=store)


@public_router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="strategy-agent", api_version="v1")


@public_router.get("/version", response_model=VersionResponse)
def version() -> VersionResponse:
    return VersionResponse(service="strategy-agent", api_version="v1", app_version="0.1.0")


@protected_router.get("/sites", response_model=SiteListResponse)
def list_sites() -> SiteListResponse:
    return SiteListResponse(items=[_site_summary(item) for item in _site_configs()])


@protected_router.get("/sites/{site_id}", response_model=SiteDetailResponse)
def get_site(site_id: str) -> SiteDetailResponse:
    config = _site_config(site_id)
    return SiteDetailResponse(
        **_site_summary(config).model_dump(),
        config=config,
        capabilities={
            "battery_capacity_kwh": config.get("battery_capacity_kwh"),
            "p_ch_max_kw": config.get("p_ch_max_kw"),
            "p_dis_max_kw": config.get("p_dis_max_kw"),
            "grid_import_limit_kw": config.get("grid_import_limit_kw"),
            "grid_export_limit_kw": config.get("grid_export_limit_kw"),
            "soc_min_default": config.get("soc_min_default"),
            "soc_max_default": config.get("soc_max_default"),
        },
    )


@protected_router.get("/sites/{site_id}/strategy-current", response_model=StrategyCurrentResponse)
def get_current_strategy(site_id: str) -> StrategyCurrentResponse:
    return StrategyCurrentResponse(**strategy_service.current_strategy(site_id))


@protected_router.get("/sites/{site_id}/strategies/current", response_model=StrategyCurrentResponse)
def get_current_strategy_resource(site_id: str) -> StrategyCurrentResponse:
    return StrategyCurrentResponse(**strategy_service.current_strategy(site_id))


@protected_router.post("/sites/{site_id}/forecasts", response_model=ForecastCreateResponse, status_code=201)
def create_forecast(site_id: str, request: ForecastCreateRequest) -> ForecastCreateResponse:
    try:
        payload = forecast_api.create_forecast(site_id, request.model_dump(exclude_none=True, mode="json"))
        return ForecastCreateResponse(**payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.get("/sites/{site_id}/forecasts/latest", response_model=ForecastResponse)
def get_latest_forecast(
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
        return proposal_service.forecast(
            site_id,
            horizon_hours=horizon_hours,
            horizon_minutes=effective_minutes,
            horizon_end_time=horizon_end_time.strip() if horizon_end_time and horizon_end_time.strip() else None,
            horizon_source=horizon_source.strip() if horizon_source and horizon_source.strip() else "duration",
            timezone=timezone,
            force_refresh=force_refresh,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.get("/sites/{site_id}/forecasts/{forecast_id}", response_model=ForecastPackageResponse)
def get_forecast(site_id: str, forecast_id: str) -> ForecastPackageResponse:
    try:
        payload = forecast_api.get_forecast(forecast_id)
        if str(payload.get("site_id")) != site_id:
            raise ValueError("Forecast does not belong to this site.")
        quality = payload.get("quality_report") if isinstance(payload.get("quality_report"), dict) else {}
        records = payload.get("records") if isinstance(payload.get("records"), list) else []
        return ForecastPackageResponse(
            forecast_id=str(payload.get("forecast_id") or forecast_id),
            site_id=site_id,
            generated_at=str(payload.get("generated_at") or ""),
            status="ready" if str(quality.get("status") or "pass") != "fail" else "failed",
            quality_status=str(quality.get("status") or "pass"),
            records_count=len(records),
            forecast=payload,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/intents", response_model=IntentResponse, status_code=201)
def create_intent(site_id: str, request: IntentRequest) -> IntentResponse:
    try:
        return intent_service.parse_intent(site_id, request)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.get("/sites/{site_id}/intents/{intent_id}")
def get_intent(site_id: str, intent_id: str) -> dict[str, Any]:
    try:
        payload = store.get_intent(intent_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Intent does not belong to this site.")
        return payload
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/intents/{intent_id}/followups", response_model=IntentFollowupResponse, status_code=201)
def create_intent_followup(site_id: str, intent_id: str, request: IntentFollowupRequest) -> IntentFollowupResponse:
    try:
        return intent_service.handle_followup(site_id, intent_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.put("/sites/{site_id}/intents/{intent_id}/confirmation", response_model=ConfirmIntentResponse)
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


@protected_router.post("/sites/{site_id}/requirement-sessions", response_model=RequirementSessionResponse, status_code=201)
def create_requirement_session(site_id: str, request: RequirementSessionRequest) -> RequirementSessionResponse:
    try:
        return requirement_workflow_service.create_session(site_id, request)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/requirement-sessions/{session_id}/messages", response_model=RequirementSessionResponse, status_code=201)
def create_requirement_session_message(site_id: str, session_id: str, request: RequirementSessionMessageRequest) -> RequirementSessionResponse:
    try:
        return requirement_workflow_service.add_message(site_id, session_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.put("/sites/{site_id}/requirement-sessions/{session_id}/confirmation", response_model=RequirementSessionResponse)
def confirm_requirement_session(site_id: str, session_id: str, request: RequirementSessionConfirmRequest) -> RequirementSessionResponse:
    try:
        return requirement_workflow_service.confirm_requirement(site_id, session_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/requirement-sessions/{session_id}/card-drafts", response_model=CardDraftResponse, status_code=201)
def create_card_draft_from_requirement(site_id: str, session_id: str) -> CardDraftResponse:
    try:
        return requirement_workflow_service.create_card_draft(site_id, session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.get("/sites/{site_id}/card-drafts/{card_draft_id}", response_model=CardDraftResponse)
def get_card_draft(site_id: str, card_draft_id: str) -> CardDraftResponse:
    try:
        return requirement_workflow_service.get_card_draft(site_id, card_draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.patch("/sites/{site_id}/card-drafts/{card_draft_id}", response_model=CardDraftResponse)
def patch_card_draft(site_id: str, card_draft_id: str, request: CardDraftPatchRequest) -> CardDraftResponse:
    try:
        return requirement_workflow_service.patch_card_draft(site_id, card_draft_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.put("/sites/{site_id}/card-drafts/{card_draft_id}/confirmation", response_model=CardDraftResponse)
def confirm_card_draft(site_id: str, card_draft_id: str, request: CardDraftConfirmRequest) -> CardDraftResponse:
    try:
        return requirement_workflow_service.confirm_card_draft(site_id, card_draft_id, request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/card-drafts/{card_draft_id}/strategy-proposals", response_model=ProposalResponse, status_code=201)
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


@protected_router.post("/sites/{site_id}/mpc-input/prechecks")
def create_mpc_precheck(site_id: str, request: MpcPrecheckRequest) -> dict[str, Any]:
    try:
        return proposal_service.precheck(site_id, request.model_dump(exclude_none=True, mode="json"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/strategy-proposals", response_model=ProposalResponse, status_code=201)
def create_strategy_proposal(site_id: str, request: ProposalRequest) -> ProposalResponse:
    try:
        return proposal_service.create_proposal(site_id, request.model_dump(exclude_none=True, mode="json"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.get("/sites/{site_id}/strategy-proposals/{proposal_id}", response_model=ProposalResponse)
def get_strategy_proposal(site_id: str, proposal_id: str) -> ProposalResponse:
    try:
        payload = store.get_proposal(proposal_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Proposal does not belong to this site.")
        return _response_model(ProposalResponse, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/strategy-validations", response_model=ValidateStrategyResponse, status_code=201)
def create_strategy_validation(site_id: str, request: ValidateStrategyRequest) -> ValidateStrategyResponse:
    try:
        return proposal_service.validate_strategy(site_id, request.model_dump(exclude_none=True, mode="json"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/strategy-drafts", response_model=ApplyDraftResponse, status_code=201)
def create_strategy_draft(site_id: str, request: ApplyDraftRequest) -> ApplyDraftResponse:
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


@protected_router.get("/sites/{site_id}/strategy-drafts/{draft_id}", response_model=ApplyDraftResponse)
def get_strategy_draft(site_id: str, draft_id: str) -> ApplyDraftResponse:
    try:
        payload = store.get_draft(draft_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Draft does not belong to this site.")
        return _response_model(ApplyDraftResponse, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.post("/sites/{site_id}/strategy-applications", response_model=StrategyApplicationResponse, status_code=201)
def create_strategy_application(site_id: str, request: StrategyApplicationRequest) -> StrategyApplicationResponse:
    try:
        saved = strategy_service.save_strategy(
            site_id=site_id,
            draft_id=request.draft_id,
            strong_confirmation=request.strong_confirmation,
            user_id=request.user_id,
            page_form_state=request.page_form_state,
        )
        payload = saved.model_dump(mode="json")
        return StrategyApplicationResponse(**payload, application_id=saved.save_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@protected_router.get("/sites/{site_id}/strategy-applications/{application_id}", response_model=StrategyApplicationResponse)
def get_strategy_application(site_id: str, application_id: str) -> StrategyApplicationResponse:
    try:
        payload = store.get_save(application_id)
        if payload.get("site_id") != site_id:
            raise ValueError("Strategy application does not belong to this site.")
        response_payload = dict(payload)
        response_payload["application_id"] = str(payload.get("save_id") or application_id)
        return _response_model(StrategyApplicationResponse, response_payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class EnhanceIntentRequest(RestBaseModel):
    user_objective: str = ""

@protected_router.post("/sites/{site_id}/intents/{intent_id}/enhance")
def enhance_intent_response(site_id: str, intent_id: str, request: EnhanceIntentRequest) -> dict[str, Any]:
    """Generate an LLM-enhanced response for an existing intent.

    This is a separate async call. The intent is created first with fast template
    text, then this endpoint generates a richer LLM response.
    Returns: {"text": "<llm generated text>", "source": "llm"|"template"}
    """
    try:
        intent = store.get_intent(intent_id)
        if intent.get("site_id") != site_id:
            raise HTTPException(status_code=404, detail="Intent does not belong to this site.")

        precheck = intent.get("intent_precheck") or {}
        extracted_state = precheck.get("extracted_state") or {}
        scenario = precheck.get("scenario") or "balanced"

        try:
            from ..services.strategy_constraint_dict import get_strategy_for_scenario
            from ..services.llm_response_generator import LlmResponseGenerator
            strategy_mode = get_strategy_for_scenario(scenario)
            generator = LlmResponseGenerator()
            llm_text = generator.generate(
                user_objective=request.user_objective or str(intent.get("user_objective", "")),
                extracted_state=extracted_state,
                scenario=scenario,
                strategy_mode=strategy_mode,
                language=intent.get("response_language", "zh-CN"),
            )
            if llm_text:
                return {"text": llm_text, "source": "llm"}
        except Exception:
            pass

        # Fallback: use precheck template text
        return {"text": precheck.get("text", ""), "source": "template"}
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Intent not found: {intent_id}")

def _normalize_horizon_minutes(horizon_minutes: int | None, range_value: str) -> int:
    if horizon_minutes is not None:
        if horizon_minutes <= 0:
            raise ValueError("horizon_minutes must be positive.")
        if horizon_minutes > 24 * 60:
            raise ValueError("horizon_minutes must be within 24 hours.")
        return horizon_minutes
    minutes = normalize_range_minutes(range_value)
    if minutes > 24 * 60:
        raise ValueError("range must be within 24 hours.")
    return minutes


def _api_auth_enabled(configs: list[dict[str, Any]]) -> bool:
    raw = os.getenv("AGENT_API_AUTH_ENABLED")
    if raw is not None:
        return _truthy(raw)
    return bool(configs)


def _api_key_configs() -> list[dict[str, Any]]:
    raw_json = os.getenv("AGENT_API_KEYS_JSON") or os.getenv("API_KEYS_JSON")
    if raw_json:
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"AGENT_API_KEYS_JSON is invalid JSON: {exc}",
            ) from exc
        values = payload.get("keys") if isinstance(payload, dict) else payload
        if not isinstance(values, list):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AGENT_API_KEYS_JSON must be a JSON array or an object with a keys array.",
            )
        return [dict(item) for item in values if isinstance(item, dict)]

    single_key = os.getenv("AGENT_API_KEY")
    if not single_key:
        return []
    allowed_site_ids = [
        item.strip()
        for item in (os.getenv("AGENT_API_ALLOWED_SITE_IDS") or "*").split(",")
        if item.strip()
    ]
    permissions = [
        item.strip()
        for item in (os.getenv("AGENT_API_PERMISSIONS") or "*").split(",")
        if item.strip()
    ]
    return [
        {
            "name": os.getenv("AGENT_API_KEY_NAME") or "default-client",
            "key_id": os.getenv("AGENT_API_KEY_ID") or "default",
            "key": single_key,
            "allowed_site_ids": allowed_site_ids or ["*"],
            "permissions": permissions or ["*"],
        }
    ]


def _presented_api_key(*, authorization: str | None, x_api_key: str | None) -> str | None:
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    if authorization and authorization.strip():
        value = authorization.strip()
        prefix = "bearer "
        if value.lower().startswith(prefix):
            return value[len(prefix) :].strip()
        return value
    return None


def _ensure_site_allowed(request: Request, principal: ApiKeyPrincipal) -> None:
    site_id = request.path_params.get("site_id")
    if not site_id:
        return
    allowed = set(principal.allowed_site_ids or ["*"])
    if "*" in allowed or str(site_id) in allowed:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"API key is not allowed to access site_id={site_id}.",
    )


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "on", "enabled"}


def _as_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True, mode="json")
    if isinstance(value, dict):
        return value
    return {}


def _response_model(model_type: type[BaseModel], payload: dict[str, Any]) -> Any:
    allowed = getattr(model_type, "model_fields", {})
    filtered = {field: payload[field] for field in allowed if field in payload}
    return model_type(**filtered)


def _site_config_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "config" / "site_configs"


def _site_configs() -> list[dict[str, Any]]:
    configs = []
    config_dir = _site_config_dir()
    if config_dir.exists():
        for path in sorted(config_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict) and payload.get("site_id"):
                configs.append(payload)
    if not configs:
        configs.append({"site_id": "HFHYZHEMSV3", "timezone": "Asia/Shanghai"})
    by_site_id = {str(item.get("site_id")): item for item in configs}
    return list(by_site_id.values())


def _site_config(site_id: str) -> dict[str, Any]:
    for config in _site_configs():
        if str(config.get("site_id")) == site_id:
            return config
    raise HTTPException(status_code=404, detail=f"Site not found: {site_id}")


def _site_summary(config: dict[str, Any]) -> SiteSummary:
    site_id = str(config.get("site_id") or "")
    display_name = (
        config.get("display_name")
        or config.get("station_name")
        or config.get("site_alias")
        or config.get("name")
        or site_id
    )
    return SiteSummary(
        site_id=site_id,
        display_name=str(display_name),
        station_name=str(config.get("station_name")) if config.get("station_name") else None,
        site_alias=str(config.get("site_alias")) if config.get("site_alias") else None,
        station_location=str(config.get("station_location")) if config.get("station_location") else None,
        status="available",
        timezone=str(config.get("timezone")) if config.get("timezone") else None,
    )


router.include_router(public_router)
router.include_router(protected_router)
