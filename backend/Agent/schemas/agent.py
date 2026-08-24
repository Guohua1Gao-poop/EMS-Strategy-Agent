from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


AgentStatus = Literal[
    "needs_clarification",
    "needs_user_confirmation",
    "confirmed",
    "ready",
    "warning",
    "failed",
    "missing_required_inputs",
    "draft_applied",
    "saved",
]


class AgentBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ControlWindow(AgentBaseModel):
    start: str = "00:00"
    end: str = "23:59"
    days: list[str] = Field(default_factory=lambda: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])


class StrategyConfig(AgentBaseModel):
    mode: str | None = None
    secondary_focus: str | None = None
    grid_import_cap_kw: float | None = None
    grid_export_cap_kw: float | None = None
    reserve_minimum_pct: float | None = None
    maximum_discharge_pct: float | None = None
    target_terminal_soc: float | None = None
    terminal_soc_hard_min_ratio: float | None = None
    global_power_control_target: str | None = None
    global_target_power_kw: float | None = None
    power_control_target_applies_to_all_slots: bool | None = None
    time_slots: list[dict[str, Any]] | None = None
    debug_mode: dict[str, Any] | None = None
    debug_operation: str | None = None
    phase_a_power_kw: float | None = None
    phase_b_power_kw: float | None = None
    phase_c_power_kw: float | None = None
    control_window: ControlWindow | dict[str, Any] | None = None


class ConversationMessage(AgentBaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class ClarificationQuestion(AgentBaseModel):
    field: str
    question: str
    options: list[str] = Field(default_factory=list)


class IntentParameterRationale(AgentBaseModel):
    field: str
    label: str
    value: Any = None
    display_value: str | None = None
    value_type: str | None = None
    source: str = "agent_intent"
    why: str
    effect: str
    confidence: Literal["low", "medium", "high"] = "medium"


class ProposalIntent(AgentBaseModel):
    intent_id: str | None = None
    response_language: str | None = None
    mode: Literal[
        "profit", "profit_maximization", "peak_shaving", "weather_reserve",
        "islanding_emergency", "islanding_critical_soc", "battery_lifetime",
        "self_consumption", "balanced",
        "negative_price", "zero_export", "carbon_avoidance",
        "vpp_tracking", "reactive_power", "export_limit", "anti_arbitrage",
        "power_quality", "lifetime", "debug"
    ] | None = None
    objectives: list[str] = Field(default_factory=list)
    requested_windows: list[dict[str, Any]] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)
    allowed_modes: list[str] = Field(default_factory=list)
    requires_debug: bool = False
    debug_requested_explicitly: bool = False
    secondary_focus: str | None = None
    horizon_hours: int | None = None
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: Literal["duration", "deadline", "range", "default"] = "default"
    control_window: ControlWindow | dict[str, Any] | None = None
    grid_import_cap_kw: float | None = None
    grid_export_cap_kw: float | None = None
    reserve_minimum_pct: float | None = None
    maximum_discharge_pct: float | None = None
    battery_preference: Literal["conservative", "normal", "aggressive"] | None = None
    risk_preference: Literal["low", "medium", "high"] | None = None
    target_terminal_soc: float | None = None
    target_terminal_soc_source: Literal["user_objective", "page_form_state", "agent_reference_default"] | None = None
    terminal_soc_hard_min_ratio: float | None = None
    terminal_soc_hard_constraint: bool | None = None
    terminal_soc_hard_source: Literal["user_objective", "page_form_state", "agent_reference_default"] | None = None
    assumptions: list[str] = Field(default_factory=list)
    confirmed_at: str | None = None
    reserve_soc_windows: list[dict[str, Any]] | None = None


class IntentRequest(AgentBaseModel):
    user_objective: str
    response_language: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    conversation_history: list[ConversationMessage] = Field(default_factory=list)
    timezone: str = "Asia/Shanghai"
    usage_mode: str = "proposal"


class IntentResponse(AgentBaseModel):
    intent_id: str
    status: Literal["needs_clarification", "needs_user_confirmation"]
    response_language: str = "zh-CN"
    interpreted_goal: str
    strategy_analysis: str = ""
    proposal_intent: ProposalIntent | None = None
    intent_precheck: dict[str, Any] | None = None
    assumptions: list[str] = Field(default_factory=list)
    intent_review_items: list[IntentParameterRationale] = Field(default_factory=list)
    intent_parameter_rationales: list[IntentParameterRationale] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    confirm_prompt: str | None = None
    llm_provider: str = "openai"
    model: str | None = None
    parser_mode: Literal[
        "v8_agent",
        "v8_agent_hybrid",
        "remote_agent",
        "remote_agent_hybrid",
        "gpt",
        "offline_rule_fallback",
        "fail_safe_fallback",
    ] = "offline_rule_fallback"
    warnings: list[str] = Field(default_factory=list)


class IntentFollowupRequest(AgentBaseModel):
    message: str
    response_language: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    conversation_history: list[ConversationMessage] = Field(default_factory=list)
    timezone: str = "Asia/Shanghai"


class IntentFollowupResponse(AgentBaseModel):
    intent_id: str
    action: Literal["answer", "updated_intent", "confirm", "cancel", "new_intent"]
    response_language: str = "zh-CN"
    message: str
    intent: IntentResponse | None = None
    confirm_ready: bool = False
    warnings: list[str] = Field(default_factory=list)


class ConfirmIntentRequest(AgentBaseModel):
    confirmed: bool = True
    user_id: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)


class ConfirmIntentResponse(AgentBaseModel):
    intent_id: str
    status: Literal["confirmed"]
    response_language: str = "zh-CN"
    confirmed_intent: dict[str, Any]
    confirmed_at: str
    warnings: list[str] = Field(default_factory=list)


class RequirementSessionRequest(AgentBaseModel):
    user_objective: str
    response_language: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    conversation_history: list[ConversationMessage] = Field(default_factory=list)
    timezone: str = "Asia/Shanghai"


class RequirementSessionMessageRequest(AgentBaseModel):
    message: str
    response_language: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    timezone: str = "Asia/Shanghai"


class RequirementSessionConfirmRequest(AgentBaseModel):
    confirmed: bool = True
    user_id: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    timezone: str = "Asia/Shanghai"


class RequirementSessionResponse(AgentBaseModel):
    session_id: str
    site_id: str
    status: Literal["requirement_draft", "requirement_confirmed", "card_review", "cancelled"]
    response_language: str = "en-US"
    version: int = 1
    message: str
    context_summary: str = ""
    normalized_requirement: dict[str, Any] = Field(default_factory=dict)
    deep_analysis: dict[str, Any] = Field(default_factory=dict)
    field_history: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    recent_turns: list[dict[str, Any]] = Field(default_factory=list)
    pending_conflicts: list[dict[str, Any]] = Field(default_factory=list)
    pending_questions: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CardDraftPatchRequest(AgentBaseModel):
    updates: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None
    response_language: str | None = None
    timezone: str = "Asia/Shanghai"


class CardDraftConfirmRequest(AgentBaseModel):
    confirmed: bool = True
    user_id: str | None = None


class CardDraftResponse(AgentBaseModel):
    card_draft_id: str
    session_id: str
    site_id: str
    status: Literal["card_review", "card_confirmed"]
    response_language: str = "en-US"
    requirement_version: int
    message: str = ""
    cards: list[dict[str, Any]] = Field(default_factory=list)
    draft_strategy: dict[str, Any] = Field(default_factory=dict)
    confirmed_intent: dict[str, Any] = Field(default_factory=dict)
    user_overrides: dict[str, Any] = Field(default_factory=dict)
    validation: dict[str, Any] = Field(default_factory=dict)
    deep_analysis: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class MpcPrecheckRequest(AgentBaseModel):
    intent_id: str | None = None
    run_id: str | None = None
    response_language: str | None = None
    horizon_hours: int = 24
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str | None = None
    resolution_seconds: int = 900
    generated_at: str | None = None
    timezone: str = "Asia/Shanghai"
    forecast_version: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    confirmed_intent: dict[str, Any] | None = None
    allow_demo_site_config: bool = True
    allow_demo_telemetry: bool = True


class ProposedChange(AgentBaseModel):
    field: str
    current_value: Any = None
    proposed_value: Any = None
    source: str = "agent_proposal"
    reason: str


class ImpactMetrics(AgentBaseModel):
    baseline_peak_kw: float | None = None
    mpc_peak_kw: float | None = None
    peak_reduction_kw: float | None = None
    peak_reduction_pct: float | None = None
    baseline_energy_cost: float | None = None
    mpc_energy_cost: float | None = None
    energy_savings: float | None = None
    baseline_demand_cost_prorated: float | None = None
    mpc_demand_cost_prorated: float | None = None
    demand_savings: float | None = None
    demand_savings_monthly_equivalent: float | None = None
    demand_charge_rate_per_kw_month: float | None = None
    demand_charge_proration_days: float | None = None
    mpc_degradation_cost: float | None = None
    baseline_total_cost: float | None = None
    mpc_total_cost: float | None = None
    estimated_savings: float | None = None
    min_soc: float | None = None
    terminal_soc: float | None = None


class RiskSummary(AgentBaseModel):
    level: Literal["low", "medium", "high"]
    reasons: list[str] = Field(default_factory=list)


class ProposalRequest(AgentBaseModel):
    intent_id: str | None = None
    confirmed_intent: dict[str, Any] | None = None
    user_objective: str | None = None
    response_language: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    run_id: str | None = None
    horizon_hours: int = 24
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str | None = None
    resolution_seconds: int = 900
    generated_at: str | None = None
    timezone: str = "Asia/Shanghai"
    forecast_version: str | None = None
    run_mpc: bool = True
    allow_demo_site_config: bool = True
    allow_demo_telemetry: bool = True


class ProposalResponse(AgentBaseModel):
    proposal_id: str
    status: AgentStatus
    response_language: str = "zh-CN"
    currency: str = "EUR"
    cost_unit: str = "EUR"
    price_unit: str = "EUR/kWh"
    site_id: str
    intent_id: str | None = None
    run_id: str | None = None
    recommended_strategy: dict[str, Any] = Field(default_factory=dict)
    proposed_strategy: dict[str, Any] = Field(default_factory=dict)
    strategy_bundle: dict[str, Any] = Field(default_factory=dict)
    forecast_insights: dict[str, Any] = Field(default_factory=dict)
    review_cards: list[dict[str, Any]] = Field(default_factory=list)
    proposed_changes: list[ProposedChange] = Field(default_factory=list)
    reason: str = ""
    next_suggestion: str = ""
    impact_metrics: ImpactMetrics = Field(default_factory=ImpactMetrics)
    risk: RiskSummary = Field(default_factory=lambda: RiskSummary(level="medium"))
    data_quality: dict[str, Any] = Field(default_factory=dict)
    proposal_explanation: dict[str, Any] = Field(default_factory=dict)
    chart_data: dict[str, Any] = Field(default_factory=dict)
    hourly_summary: list[dict[str, Any]] = Field(default_factory=list)
    chart_analysis: dict[str, Any] = Field(default_factory=dict)
    mpc_run: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, Any] = Field(default_factory=dict)
    feedback_report: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ValidateStrategyRequest(AgentBaseModel):
    proposal_id: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)
    confirmed_intent: dict[str, Any] | None = None
    horizon_hours: int = 24
    horizon_minutes: int | None = None
    resolution_seconds: int = 900
    forecast_version: str | None = None


class ValidateStrategyResponse(AgentBaseModel):
    status: Literal["pass", "warning", "fail", "missing_required_inputs"]
    issues: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class ApplyDraftRequest(AgentBaseModel):
    proposal_id: str
    apply_confirmed: bool
    user_id: str | None = None
    approved_card_ids: list[str] | None = None
    approved_group_modes: list[str] | None = None
    debug_confirmed: bool = False


class ApplyDraftResponse(AgentBaseModel):
    draft_id: str
    proposal_id: str
    site_id: str
    status: Literal["draft_applied"]
    applied_changes: list[ProposedChange] = Field(default_factory=list)
    draft_strategy: dict[str, Any] = Field(default_factory=dict)
    audit_path: str | None = None


class SaveStrategyRequest(AgentBaseModel):
    draft_id: str
    strong_confirmation: bool
    user_id: str | None = None
    page_form_state: StrategyConfig | dict[str, Any] = Field(default_factory=dict)


class SaveStrategyResponse(AgentBaseModel):
    save_id: str
    draft_id: str
    site_id: str
    status: Literal["saved"]
    saved_strategy: dict[str, Any] = Field(default_factory=dict)
    audit_path: str | None = None


class StrategyCurrentResponse(AgentBaseModel):
    site_id: str
    strategy: dict[str, Any]
    draft: dict[str, Any] | None = None
    saved: dict[str, Any] | None = None


class ForecastResponse(AgentBaseModel):
    site_id: str
    status: str
    forecast_id: str | None = None
    horizon_hours: int | None = None
    horizon_minutes: int | None = None
    horizon_end_time: str | None = None
    horizon_source: str | None = None
    resolution_seconds: int | None = None
    records_count: int = 0
    generated_at: str | None = None
    quality_status: str | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    weather_summary: dict[str, Any] | None = None
    weather_series: list[dict[str, Any]] = Field(default_factory=list)
    forecast: dict[str, Any] | None = None
