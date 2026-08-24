from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from Agent.forecast_service.models import ensure_datetime

from ..models import BuildRequest, MissingInput, SourceResult


class StrategyDraftAdapter:
    """Merge confirmed intent and page form state into MPC strategy inputs."""

    WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

    MODE_MAP = {
        # Profit / Economic
        "cost": "profit", "cost_optimization": "profit", "maximize_profit": "profit",
        "profit": "profit", "profit_maximization": "profit_maximization",
        "arbitrage": "profit_maximization", "negative_price": "negative_price",
        # Peak / Defense
        "peak": "peak_shaving", "peak_shaving": "peak_shaving",
        "weather_reserve": "weather_reserve",
        # Self-consumption / ESG
        "balanced": "balanced", "balance": "balanced",
        "self_consumption": "self_consumption", "self-consumption": "self_consumption",
        "maximize_self_consumption": "self_consumption",
        "zero_export": "zero_export", "carbon_avoidance": "carbon_avoidance",
        # Battery / Lifetime
        "lifetime": "battery_lifetime", "battery_lifetime": "battery_lifetime",
        "battery_protection": "battery_lifetime",
        # Islanding / Emergency
        "islanding_emergency": "islanding_emergency",
        "islanding_critical_soc": "islanding_emergency",
        "survival_first": "islanding_emergency",
        "power_quality": "power_quality",
        # Ancillary
        "vpp_tracking": "vpp_tracking", "reactive_power": "reactive_power",
        # Compliance
        "export_limit": "export_limit", "anti_arbitrage": "anti_arbitrage",
        # Debug
        "debug": "debug", "debug_mode": "debug",
    }

    def fetch(self, request: BuildRequest) -> SourceResult:
        warnings: list[str] = []
        errors: list[str] = []
        missing_inputs: list[MissingInput] = []
        strategy: dict[str, Any] = {}
        field_sources: dict[str, str] = {}

        form = request.page_form_state or {}
        intent = request.confirmed_intent or {}

        mode, mode_source = self._first_with_source(intent, form, "mode", "objective", "primary_strategy")
        normalized_mode = self._normalize_mode(mode)
        if normalized_mode is None:
            if request.usage_mode == "proposal":
                missing_inputs.append(
                    MissingInput(
                        field="mode",
                        category="user_strategy_input",
                        required_for="mpc_config",
                        source_policy="confirmed_intent_or_strategy_form",
                        editable_by=["current_user"],
                        ui_action="confirm_intent",
                        reason="Proposal mode requires a confirmed optimization mode.",
                    )
                )
            normalized_mode = "profit"
            warnings.append("mode is missing; Builder uses explicit MVP strategy default profit.")
            field_sources["mode"] = "builder_mvp_strategy_default_v1"
        else:
            field_sources["mode"] = mode_source or "confirmed_intent"
        strategy["mode"] = normalized_mode
        secondary_focus = self._first(intent, "secondary_focus") or self._first(form, "secondary_focus")
        if secondary_focus is not None:
            strategy["secondary_focus"] = str(secondary_focus)
            field_sources["secondary_focus"] = "confirmed_intent" if "secondary_focus" in intent else "page_form_state"
        objectives = self._first(intent, "objectives") or self._first(form, "objectives")
        if isinstance(objectives, list):
            strategy["objectives"] = [str(item) for item in objectives if item not in (None, "")]
            field_sources["objectives"] = "confirmed_intent" if "objectives" in intent else "page_form_state"
        # Pass through reserve_soc_windows from intent
        value, source = self._first_with_source(intent, form, "reserve_soc_windows")
        if isinstance(value, list) and value:
            strategy["reserve_soc_windows"] = [item for item in value if isinstance(item, dict)]
            field_sources["reserve_soc_windows"] = source
        value, source = self._first_with_source(intent, form, "grid_charge_allowed")
        if value is not None:
            strategy["grid_charge_allowed"] = value
            field_sources["grid_charge_allowed"] = source

        for target_field, keys in {
            "profit_aggressiveness": ("profit_aggressiveness", "aggressiveness", "risk_preference"),
            "negative_price_policy": ("negative_price_policy",),
            "self_consumption_policy": ("self_consumption_policy",),
            "pv_headroom_policy": ("pv_headroom_policy",),
        }.items():
            value, source = self._first_with_source(intent, form, *keys)
            if value is not None:
                strategy[target_field] = value
                field_sources[target_field] = source
        if "profit_aggressiveness" not in strategy and self._text_requests_aggressive_profit(request.user_objective):
            strategy["profit_aggressiveness"] = "aggressive"
            field_sources["profit_aggressiveness"] = "user_objective"

        for target_field, keys in {
            "grid_import_cap_kw": ("grid_import_cap_kw", "grid_import_cap", "import_cap_kw"),
            "grid_export_cap_kw": ("grid_export_cap_kw", "grid_export_cap", "export_cap_kw"),
            "reserve_minimum_pct": ("reserve_minimum_pct", "reserve_minimum", "reserve_pct"),
            "maximum_discharge_pct": ("maximum_discharge_pct", "maximum_discharge", "max_discharge_pct"),
            "target_terminal_soc": ("target_terminal_soc", "target_terminal_soc_pct"),
            "terminal_soc_hard_min_ratio": ("terminal_soc_hard_min_ratio",),
        }.items():
            value, source = self._first_with_source(intent, form, *keys)
            if value is not None:
                if target_field.endswith("_soc") or target_field.endswith("_ratio"):
                    value = self._ratio(value)
                elif target_field.endswith("_pct"):
                    value = self._percent(value)
                strategy[target_field] = value
                field_sources[target_field] = source

        control_window, source = self._first_with_source(intent, form, "control_window", "peak_window")
        if isinstance(control_window, dict):
            strategy["control_window"] = self._normalize_control_window(control_window, request)
            field_sources["control_window"] = source
        elif request.usage_mode == "proposal" and normalized_mode == "peak_shaving":
            missing_inputs.append(
                MissingInput(
                    field="control_window",
                    category="user_strategy_input",
                    required_for="mpc_config",
                    source_policy="confirmed_intent_or_strategy_form",
                    editable_by=["current_user"],
                    ui_action="confirm_intent",
                    reason="Peak shaving proposals require a control window.",
                )
            )

        if request.intent_id or intent.get("intent_id"):
            strategy["intent_id"] = request.intent_id or intent.get("intent_id")
            field_sources["intent_id"] = "confirmed_intent"
        if request.draft_id:
            strategy["draft_id"] = request.draft_id
            field_sources["draft_id"] = "strategy_draft"

        return SourceResult(
            source="strategy_draft_adapter",
            version=str(request.draft_id or request.intent_id or intent.get("intent_id") or "strategy_draft_inline"),
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            status="ok" if not errors and not missing_inputs else "missing_required_inputs",
            records=[],
            warnings=warnings,
            errors=errors,
            metadata={
                "strategy": strategy,
                "field_sources": field_sources,
                "missing_inputs": [item.to_dict() for item in missing_inputs],
                "user_objective": request.user_objective,
                "page_form_state": form,
                "confirmed_intent": intent,
            },
        )

    def _normalize_mode(self, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip().lower()
        if not text:
            return None
        return self.MODE_MAP.get(text)

    @staticmethod
    def _text_requests_aggressive_profit(value: Any) -> bool:
        text = str(value or "").strip().lower()
        if not text:
            return False
        keywords = (
            "大胆",
            "高利润",
            "利润最大化",
            "最大利润",
            "高省电",
            "maximize profit",
            "maximum profit",
            "aggressive",
            "bold",
        )
        return any(keyword in text for keyword in keywords)

    @staticmethod
    def _first(mapping: dict[str, Any], *keys: str) -> Any:
        # Search top-level first, then inside "constraints" (where LLM nests fields)
        for key in keys:
            if key in mapping and mapping[key] not in (None, ""):
                return mapping[key]
        constraints = mapping.get("constraints")
        if isinstance(constraints, dict):
            for key in keys:
                if key in constraints and constraints[key] not in (None, ""):
                    return constraints[key]
        return None

    @staticmethod
    def _first_with_source(intent: dict[str, Any], form: dict[str, Any], *keys: str) -> tuple[Any, str]:
        # Search intent top-level, then intent.constraints, then form
        for key in keys:
            if key in intent and intent[key] not in (None, ""):
                return intent[key], "confirmed_intent"
        constraints = intent.get("constraints")
        if isinstance(constraints, dict):
            for key in keys:
                if key in constraints and constraints[key] not in (None, ""):
                    return constraints[key], "confirmed_intent"
        for key in keys:
            if key in form and form[key] not in (None, ""):
                return form[key], "page_form_state"
        constraints = form.get("constraints")
        if isinstance(constraints, dict):
            for key in keys:
                if key in constraints and constraints[key] not in (None, ""):
                    return constraints[key], "page_form_state"
        return None, ""

    @staticmethod
    def _ratio(value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip().replace("%", "")
        try:
            number = float(value)
        except (TypeError, ValueError):
            return value
        if number > 1:
            return number / 100.0
        return number

    @staticmethod
    def _percent(value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip().replace("%", "")
        try:
            number = float(value)
        except (TypeError, ValueError):
            return value
        if 0 <= number <= 1:
            return round(number * 100.0, 6)
        return round(number, 6)

    @classmethod
    def _normalize_control_window(cls, value: dict[str, Any], request: BuildRequest) -> dict[str, Any]:
        normalized = dict(value)
        normalized["days"] = cls._normalize_days(value.get("days"), request)
        return normalized

    @classmethod
    def _normalize_days(cls, value: Any, request: BuildRequest) -> list[str]:
        if not isinstance(value, list):
            return []
        days: list[str] = []
        for item in value:
            text = str(item).strip().lower()
            if text in cls.WEEKDAY_KEYS:
                days.append(text)
            elif text == "today":
                days.append(cls._relative_weekday(0, request))
            elif text == "tomorrow":
                days.append(cls._relative_weekday(1, request))
        return list(dict.fromkeys(days))

    @classmethod
    def _relative_weekday(cls, offset_days: int, request: BuildRequest) -> str:
        reference = request.confirmed_at or request.confirmed_intent.get("confirmed_at") or request.generated_at
        current = ensure_datetime(reference, request.timezone)
        return cls.WEEKDAY_KEYS[(current.weekday() + offset_days) % 7]
