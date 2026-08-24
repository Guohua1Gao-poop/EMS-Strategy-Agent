"""
LLM Output Validator & Fail-Safe Guard

Production-grade safety net between the non-deterministic LLM output and
the MPC convex optimizer. This module ensures the system NEVER crashes
due to malformed LLM responses, network timeouts, or physically impossible
parameter combinations.

Architecture:
  1. Schema validation: strict Pydantic model for LLM output
  2. Physics validation: reject impossible parameter combinations
  3. Timeout guard: 3-second timeout wrapper for LLM calls
  4. Conservative fallback: safe defaults when validation fails
  5. Audit logging: record every validation failure for debugging

Feature flag: AGENT_FAILSAFE_ENABLED (default 1 — always on in production).
"""

from __future__ import annotations

import functools
import logging
import os
import signal
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


# ==================================================================
# Pydantic schema for LLM output validation
# ==================================================================

from pydantic import BaseModel, Field, model_validator


class ProposalIntentConstraints(BaseModel):
    """Strict schema for LLM-output constraints."""
    grid_charge_allowed: Optional[bool] = None
    reserve_minimum_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    maximum_discharge_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    target_terminal_soc: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    grid_import_cap_kw: Optional[float] = Field(default=None, ge=0.0)
    grid_export_cap_kw: Optional[float] = Field(default=None, ge=0.0)
    pv_utilization: Optional[str] = None
    islanding_mode: Optional[bool] = None
    pv_curtailment_enabled: Optional[bool] = None
    soc_curtail_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    load_is_zero: Optional[bool] = None
    forbid_low_price_charging: Optional[bool] = None
    discharge_blocked: Optional[bool] = None

    @model_validator(mode="after")
    def check_physical_consistency(self) -> "ProposalIntentConstraints":
        """Reject physically impossible parameter combinations."""
        # Reserve + discharge must not exceed 100%
        reserve = self.reserve_minimum_pct
        discharge = self.maximum_discharge_pct
        if reserve is not None and discharge is not None:
            if reserve + discharge > 100.0:
                raise ValueError(
                    f"reserve_minimum_pct ({reserve}%) + maximum_discharge_pct "
                    f"({discharge}%) = {reserve + discharge}% > 100% — "
                    f"physically impossible: battery cannot reserve {reserve}% "
                    f"while discharging {discharge}%."
                )

        # Islanding mode must have zero grid caps
        if self.islanding_mode:
            if self.grid_import_cap_kw is not None and self.grid_import_cap_kw > 0.01:
                raise ValueError(
                    "islanding_mode=True but grid_import_cap_kw > 0: "
                    "grid is physically disconnected — import must be zero."
                )
            if self.grid_export_cap_kw is not None and self.grid_export_cap_kw > 0.01:
                raise ValueError(
                    "islanding_mode=True but grid_export_cap_kw > 0: "
                    "grid is physically disconnected — export must be zero."
                )

        # SOC curtailment threshold must be between 0.5 and 1.0
        if self.soc_curtail_threshold is not None:
            if self.soc_curtail_threshold < 0.5:
                raise ValueError(
                    f"soc_curtail_threshold={self.soc_curtail_threshold}: "
                    f"curtailment below 50% SOC makes no physical sense."
                )

        return self


class ProposalIntentValidated(BaseModel):
    """Validated proposal_intent structure."""
    mode: str = Field(default="balanced")
    objectives: list[str] = Field(default_factory=list)
    constraints: ProposalIntentConstraints = Field(default_factory=ProposalIntentConstraints)
    battery_preference: str = Field(default="normal")
    risk_preference: str = Field(default="medium")
    target_terminal_soc: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    horizon_minutes: int = Field(default=1440, ge=1, le=1440)


# ==================================================================
# Conservative fallback presets (site expert heuristic rules)
# ==================================================================

@dataclass
class SafeFallbackPreset:
    """Conservative, physically-safe fallback constraints.

    These are the "expert rules" that the system defaults to when
    the LLM fails. They are deliberately conservative — safety over profit.
    """
    mode: str = "balanced"
    objectives: list[str] = field(default_factory=lambda: ["battery_protection", "maximize_self_consumption"])
    reserve_minimum_pct: float = 30.0          # conservative: keep at least 30%
    maximum_discharge_pct: float = 50.0         # conservative: don't drain too deep
    target_terminal_soc: float = 0.50           # conservative: end at 50%
    grid_charge_allowed: bool = True            # allow grid charging by default
    grid_import_cap_kw: Optional[float] = None  # no cap by default
    grid_export_cap_kw: Optional[float] = None
    battery_preference: str = "conservative"
    risk_preference: str = "low"
    horizon_minutes: int = 1440
    pv_utilization: str = "normal"

    def to_proposal_intent(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "objectives": list(self.objectives),
            "constraints": {
                "reserve_minimum_pct": self.reserve_minimum_pct,
                "maximum_discharge_pct": self.maximum_discharge_pct,
                "target_terminal_soc": self.target_terminal_soc,
                "grid_charge_allowed": self.grid_charge_allowed,
                "pv_utilization": self.pv_utilization,
            },
            "battery_preference": self.battery_preference,
            "risk_preference": self.risk_preference,
            "target_terminal_soc": self.target_terminal_soc,
            "horizon_minutes": self.horizon_minutes,
            "target_terminal_soc_source": "fail_safe_fallback",
        }


# Per-scenario tuned fallbacks (more specific than the global default)
SCENARIO_FALLBACKS: dict[str, SafeFallbackPreset] = {
    "islanding_emergency": SafeFallbackPreset(
        mode="lifetime",
        objectives=["battery_protection", "maximize_self_consumption"],
        reserve_minimum_pct=30.0,           # night minimum
        maximum_discharge_pct=70.0,         # 95%→30% range
        target_terminal_soc=0.30,           # tomorrow 9am target
        grid_charge_allowed=False,          # grid physically disconnected
        grid_import_cap_kw=0.0,             # HARD: no import path
        grid_export_cap_kw=0.0,             # HARD: no export path
        pv_utilization="maximum",
        battery_preference="conservative",
        risk_preference="low",
    ),
    "no_load_planning": SafeFallbackPreset(
        mode="balanced",
        objectives=["maximize_self_consumption", "minimize_grid_export"],
        reserve_minimum_pct=20.0,
        maximum_discharge_pct=60.0,
        target_terminal_soc=0.80,
        grid_charge_allowed=False,
        pv_utilization="maximum",
    ),
    "weather_reserve": SafeFallbackPreset(
        mode="lifetime",
        objectives=["battery_protection"],
        reserve_minimum_pct=50.0,
        maximum_discharge_pct=30.0,
        target_terminal_soc=0.70,
        battery_preference="conservative",
        risk_preference="low",
    ),
}


# ==================================================================
# Validation + Fail-Safe Engine
# ==================================================================

@dataclass
class ValidationResult:
    """Result of LLM output validation."""
    passed: bool
    validated_intent: Optional[dict[str, Any]] = None
    fallback_intent: Optional[dict[str, Any]] = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fallback_reason: str = ""
    latency_ms: float = 0.0


class LLMOutputGuard:
    """Production safety net for LLM → MPC pipeline.

    Usage:
        guard = LLMOutputGuard(timeout_seconds=3.0)
        result = guard.validate_and_sanitize(llm_output_dict, scenario="balanced")
        if result.passed:
            safe_intent = result.validated_intent
        else:
            safe_intent = result.fallback_intent  # conservative defaults
    """

    def __init__(self, timeout_seconds: float = 3.0):
        self.timeout_seconds = timeout_seconds
        self._consecutive_failures = 0

    @property
    def is_circuit_open(self) -> bool:
        """If too many consecutive failures, skip LLM entirely."""
        return self._consecutive_failures >= 5

    def validate_and_sanitize(
        self,
        llm_output: dict[str, Any] | None,
        scenario: str = "balanced",
        user_objective: str = "",
    ) -> ValidationResult:
        """Validate LLM output and return safe intent.

        Flow:
        1. Check if LLM output is None/empty → fallback
        2. Validate against Pydantic schema → reject malformed
        3. Check physical consistency → reject impossible combos
        4. If all checks pass → return validated intent
        5. If any check fails → return conservative fallback
        """
        t0 = time.time()

        # --- Check 1: Output exists ---
        if llm_output is None or not isinstance(llm_output, dict):
            self._consecutive_failures += 1
            return ValidationResult(
                passed=False,
                fallback_intent=self._get_fallback(scenario, user_objective),
                fallback_reason="LLM output is None or not a dict",
                errors=["LLM returned no output"],
                latency_ms=(time.time() - t0) * 1000,
            )

        proposal_intent = llm_output.get("proposal_intent")
        if proposal_intent is None:
            # LLM returned a response but no proposal_intent (e.g., clarification needed)
            # This is not a failure — the LLM is asking for more info
            return ValidationResult(
                passed=True,
                validated_intent=llm_output,
                latency_ms=(time.time() - t0) * 1000,
            )

        if not isinstance(proposal_intent, dict):
            self._consecutive_failures += 1
            return ValidationResult(
                passed=False,
                fallback_intent=self._get_fallback(scenario, user_objective),
                fallback_reason="proposal_intent is not a dict",
                errors=[f"proposal_intent type: {type(proposal_intent).__name__}"],
                latency_ms=(time.time() - t0) * 1000,
            )

        # --- Check 2: Schema validation ---
        errors: list[str] = []
        warnings: list[str] = []

        try:
            constraints_dict = proposal_intent.get("constraints") or {}
            validated_constraints = ProposalIntentConstraints(**constraints_dict)
        except Exception as exc:
            errors.append(f"Constraint validation failed: {exc}")
            # Try to salvage: apply only the valid fields, drop the rest
            try:
                valid_fields = {}
                for key in ("reserve_minimum_pct", "maximum_discharge_pct",
                            "target_terminal_soc", "grid_charge_allowed",
                            "grid_import_cap_kw", "grid_export_cap_kw",
                            "pv_utilization"):
                    if key in constraints_dict and constraints_dict[key] is not None:
                        valid_fields[key] = constraints_dict[key]
                validated_constraints = ProposalIntentConstraints(**valid_fields)
                warnings.append("Partially validated constraints — some fields were dropped.")
            except Exception:
                validated_constraints = ProposalIntentConstraints()
                errors.append("All constraints dropped — using empty defaults.")

        # --- Check 3: Mode validation ---
        mode = str(proposal_intent.get("mode") or "balanced")
        valid_modes = {"profit", "profit_maximization", "peak_shaving", "weather_reserve",
        "islanding_emergency", "islanding_critical_soc", "battery_lifetime",
        "self_consumption", "balanced",
        "negative_price", "zero_export", "carbon_avoidance",
        "vpp_tracking", "reactive_power", "export_limit", "anti_arbitrage",
        "power_quality", "lifetime", "debug"}
        if mode not in valid_modes:
            warnings.append(f"Invalid mode '{mode}' — defaulting to 'balanced'.")
            mode = "balanced"

        # --- Check 4: Horizon validation ---
        horizon = proposal_intent.get("horizon_minutes", 1440)
        try:
            horizon = int(horizon)
        except (TypeError, ValueError):
            horizon = 1440
            warnings.append("Invalid horizon_minutes — defaulting to 1440.")
        horizon = max(1, min(1440, horizon))

        # --- Check 5: Terminal SOC consistency ---
        target_soc = proposal_intent.get("target_terminal_soc")
        if target_soc is not None:
            try:
                target_soc = float(target_soc)
            except (TypeError, ValueError):
                target_soc = None
                warnings.append("Invalid target_terminal_soc — dropped.")
        reserve = validated_constraints.reserve_minimum_pct
        if target_soc is not None and reserve is not None:
            reserve_ratio = reserve / 100.0
            if target_soc < reserve_ratio - 0.01:
                warnings.append(
                    f"target_terminal_soc ({target_soc:.1%}) < "
                    f"reserve_minimum ({reserve:.0f}%) — "
                    f"controller will be unable to meet both targets."
                )

        # --- Build validated intent ---
        validated = {
            "mode": mode,
            "objectives": list(proposal_intent.get("objectives", [])),
            "constraints": validated_constraints.model_dump(exclude_none=True),
            "battery_preference": str(proposal_intent.get("battery_preference") or "normal"),
            "risk_preference": str(proposal_intent.get("risk_preference") or "medium"),
            "horizon_minutes": horizon,
            "horizon_hours": max(1, (horizon + 59) // 60),
            "control_window": proposal_intent.get("control_window") or {},
            "requested_windows": proposal_intent.get("requested_windows") or [],
            "allowed_modes": proposal_intent.get("allowed_modes") or [],
            "secondary_focus": proposal_intent.get("secondary_focus") or "",
            "assumptions": proposal_intent.get("assumptions") or [],
            "intent_id": proposal_intent.get("intent_id"),
            "response_language": proposal_intent.get("response_language", "zh-CN"),
            "target_terminal_soc": target_soc,
            "target_terminal_soc_source": proposal_intent.get(
                "target_terminal_soc_source", "validated"
            ),
            "requires_debug": proposal_intent.get("requires_debug", False),
            "debug_requested_explicitly": proposal_intent.get("debug_requested_explicitly", False),
            "horizon_source": proposal_intent.get("horizon_source", "default"),
            "horizon_end_time": proposal_intent.get("horizon_end_time"),
            "grid_import_cap_kw": proposal_intent.get("grid_import_cap_kw"),
            "grid_export_cap_kw": proposal_intent.get("grid_export_cap_kw"),
            "reserve_minimum_pct": proposal_intent.get("reserve_minimum_pct"),
            "maximum_discharge_pct": proposal_intent.get("maximum_discharge_pct"),
            "terminal_soc_hard_min_ratio": proposal_intent.get("terminal_soc_hard_min_ratio"),
            "negative_price_policy": proposal_intent.get("negative_price_policy") or {},
            "self_consumption_policy": proposal_intent.get("self_consumption_policy") or {},
            "pv_headroom_policy": proposal_intent.get("pv_headroom_policy") or {},
            "profit_aggressiveness": proposal_intent.get("profit_aggressiveness"),
        }

        latency_ms = (time.time() - t0) * 1000

        if errors:
            self._consecutive_failures += 1
            logger.warning(
                "LLM output validation FAILED (consecutive=%d): %s",
                self._consecutive_failures, "; ".join(errors),
            )
            return ValidationResult(
                passed=False,
                validated_intent=validated,
                fallback_intent=self._get_fallback(scenario, user_objective),
                fallback_reason=f"Schema validation failed: {'; '.join(errors)}",
                errors=errors,
                warnings=warnings,
                latency_ms=latency_ms,
            )

        # All checks passed
        self._consecutive_failures = 0
        return ValidationResult(
            passed=True,
            validated_intent=validated,
            errors=errors,
            warnings=warnings,
            latency_ms=latency_ms,
        )

    def _get_fallback(
        self, scenario: str, user_objective: str = ""
    ) -> dict[str, Any]:
        """Return conservative fallback intent for the given scenario."""
        preset = SCENARIO_FALLBACKS.get(scenario, SafeFallbackPreset())
        fallback = preset.to_proposal_intent()
        fallback["fallback_reason"] = (
            f"LLM output validation failed (consecutive_failures={self._consecutive_failures}). "
            f"Using conservative site expert heuristic rules for scenario='{scenario}'."
        )
        if user_objective:
            fallback["user_objective"] = user_objective
        logger.info(
            "Fail-safe activated: scenario=%s, mode=%s, reserve=%.0f%%, discharge=%.0f%%",
            scenario, preset.mode, preset.reserve_minimum_pct, preset.maximum_discharge_pct,
        )
        return fallback

    def reset_circuit(self) -> None:
        """Reset the circuit breaker after a successful LLM call."""
        self._consecutive_failures = 0


# ==================================================================
# Timeout wrapper
# ==================================================================

class LLMTimeoutError(Exception):
    """Raised when the LLM call exceeds the timeout."""
    pass


@contextmanager
def llm_timeout_context(seconds: float = 3.0):
    """Context manager that raises LLMTimeoutError after `seconds`.

    Usage:
        try:
            with llm_timeout_context(3.0):
                result = llm_client.parse(user_objective)
        except LLMTimeoutError:
            result = fallback_preset
    """
    if os.name == "nt":
        # Windows: no signal.SIGALRM, use a simpler approach
        start = time.time()
        yield
        elapsed = time.time() - start
        if elapsed > seconds:
            raise LLMTimeoutError(f"LLM call exceeded {seconds}s timeout ({elapsed:.1f}s)")
    else:
        def _handler(signum, frame):
            raise LLMTimeoutError(f"LLM call exceeded {seconds}s timeout")

        old_handler = signal.signal(signal.SIGALRM, _handler)
        signal.alarm(int(seconds))
        try:
            yield
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old_handler)


def safe_llm_call(
    llm_func: Callable,
    timeout: float = 3.0,
    fallback_scenario: str = "balanced",
    user_objective: str = "",
) -> tuple[dict[str, Any] | None, bool]:
    """Wrap an LLM call with timeout and validation.

    Returns:
        (result_dict, is_fallback) — is_fallback=True means the LLM failed
        and the result is a safe fallback preset.
    """
    guard = LLMOutputGuard(timeout_seconds=timeout)

    try:
        with llm_timeout_context(timeout):
            raw_result = llm_func()
    except LLMTimeoutError:
        logger.warning("LLM call timed out after %.1fs — using fallback.", timeout)
        return guard._get_fallback(fallback_scenario, user_objective), True
    except Exception as exc:
        logger.warning("LLM call failed: %s — using fallback.", exc)
        return guard._get_fallback(fallback_scenario, user_objective), True

    validation = guard.validate_and_sanitize(
        raw_result, scenario=fallback_scenario, user_objective=user_objective
    )

    if validation.passed:
        return validation.validated_intent, False

    return validation.fallback_intent, True
