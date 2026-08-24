"""
PhysicalFeasibilityAssert: validate that CCD parameters are physically
achievable given the battery model and forecast data.

Problem 3: Data Dictionary Inconsistency fix.
- Verifies SOC targets are reachable within the horizon.
- Verifies reserve constraints don't conflict with terminal SOC.
- Verifies grid charge blocking is consistent with SOC targets.
- Detects parameter conflicts and returns structured violation reports.

Feature flag: AGENT_ASSERT_ENABLED (default 0).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FeasibilityViolation:
    """A single detected conflict between semantic intent and physical reality."""
    severity: str           # "error", "warning", "info"
    code: str               # machine-readable code
    field: str              # which CCD field is involved
    message: str            # human-readable explanation
    current_value: Any = None
    suggested_value: Any = None
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class FeasibilityReport:
    """Structured report from physical feasibility checks."""
    status: str             # "pass", "warning", "fail"
    violations: list[FeasibilityViolation] = field(default_factory=list)
    passed_checks: list[str] = field(default_factory=list)

    def has_errors(self) -> bool:
        return any(v.severity == "error" for v in self.violations)

    def has_warnings(self) -> bool:
        return any(v.severity == "warning" for v in self.violations)


class PhysicalFeasibilityAssert:
    """Run physics checks on a ControlConfigDictionary.

    This is the "data defense line" before MPC execution — it catches
    parameter conflicts and physical impossibilities before they reach
    the solver, which would either produce invalid results or infeasibility.
    """

    def __init__(self, battery_capacity_kwh: float = 100.0):
        self.capacity_kwh = battery_capacity_kwh

    def assert_feasible(
        self,
        ccd: Any,  # ControlConfigDictionary
        forecast_records: list[dict[str, Any]],
    ) -> FeasibilityReport:
        """Run all feasibility checks.

        Checks:
        1. SOC_TARGET_REACHABLE
        2. RESERVE_VS_TERMINAL_CONSISTENCY
        3. GRID_CHARGE_SOC_FEASIBILITY
        4. DATA_REFERENCE_CONSISTENCY
        5. PV_CURTAIL_COST_MINIMUM
        """
        report = FeasibilityReport(status="pass")

        # Check 1: SOC target reachability
        violations = self._check_soc_target_reachable(ccd, forecast_records)
        report.violations.extend(violations)
        if not violations:
            report.passed_checks.append("SOC_TARGET_REACHABLE")

        # Check 2: Reserve vs terminal SOC consistency
        violations = self._check_reserve_consistency(ccd)
        report.violations.extend(violations)
        if not violations:
            report.passed_checks.append("RESERVE_VS_TERMINAL_CONSISTENCY")

        # Check 3: Grid charge SOC feasibility
        violations = self._check_grid_charge_soc_feasibility(ccd, forecast_records)
        report.violations.extend(violations)
        if not violations:
            report.passed_checks.append("GRID_CHARGE_SOC_FEASIBILITY")

        # Check 4: Data reference consistency
        violations = self._check_reference_consistency(ccd)
        report.violations.extend(violations)
        if not violations:
            report.passed_checks.append("DATA_REFERENCE_CONSISTENCY")

        # Check 5: PV curtailment cost minimum
        violations = self._check_pv_curtail_cost(ccd)
        report.violations.extend(violations)
        if not violations:
            report.passed_checks.append("PV_CURTAIL_COST_MINIMUM")

        # Determine overall status
        if report.has_errors():
            report.status = "fail"
        elif report.has_warnings():
            report.status = "warning"

        return report

    # ------------------------------------------------------------------
    # Check 1: SOC target reachable
    # ------------------------------------------------------------------

    def _check_soc_target_reachable(
        self,
        ccd: Any,
        forecast_records: list[dict[str, Any]],
    ) -> list[FeasibilityViolation]:
        """Verify the battery can reach target_terminal_soc within the horizon."""
        target_soc = getattr(ccd, "target_terminal_soc", None)
        if target_soc is None:
            return []

        soc_init = float(getattr(ccd, "soc_init", 0.5))
        p_ch_max = float(getattr(ccd, "p_ch_max_kw", 50.0))
        p_dis_max = float(getattr(ccd, "p_dis_max_kw", 50.0))
        capacity = float(getattr(ccd, "battery_capacity_kwh", 100.0))
        soc_min = float(getattr(ccd, "soc_min", 0.2))
        soc_max = float(getattr(ccd, "soc_max", 0.9))
        eta_c = float(getattr(ccd, "eta_c", 0.95))
        eta_d = float(getattr(ccd, "eta_d", 0.95))
        horizon_hours = float(getattr(ccd, "horizon_hours", 24.0))

        max_charge_delta = min(
            p_ch_max * horizon_hours * eta_c / capacity,
            soc_max - soc_init,
        )
        max_discharge_delta = min(
            p_dis_max * horizon_hours / (eta_d * capacity),
            soc_init - soc_min,
        )

        target = float(target_soc)
        violations: list[FeasibilityViolation] = []

        if target > soc_init + max_charge_delta + 0.01:
            violations.append(FeasibilityViolation(
                severity="warning",
                code="SOC_TARGET_UNREACHABLE_HIGH",
                field="target_terminal_soc",
                message=(
                    f"Target SOC {target:.1%} cannot be reached from "
                    f"current SOC {soc_init:.1%} within {horizon_hours:.0f}h. "
                    f"Maximum achievable SOC is {soc_init + max_charge_delta:.1%}."
                ),
                current_value=target,
                suggested_value=round(soc_init + max_charge_delta, 4),
                evidence={
                    "soc_init": soc_init,
                    "target_soc": target,
                    "max_charge_delta": round(max_charge_delta, 4),
                    "p_ch_max_kw": p_ch_max,
                    "horizon_hours": horizon_hours,
                },
            ))

        if target < soc_init - max_discharge_delta - 0.01:
            violations.append(FeasibilityViolation(
                severity="warning",
                code="SOC_TARGET_UNREACHABLE_LOW",
                field="target_terminal_soc",
                message=(
                    f"Target SOC {target:.1%} is below the minimum achievable "
                    f"SOC {soc_init - max_discharge_delta:.1%} from current "
                    f"SOC {soc_init:.1%} within {horizon_hours:.0f}h."
                ),
                current_value=target,
                suggested_value=round(soc_init - max_discharge_delta, 4),
            ))

        return violations

    # ------------------------------------------------------------------
    # Check 2: Reserve vs terminal SOC consistency
    # ------------------------------------------------------------------

    def _check_reserve_consistency(self, ccd: Any) -> list[FeasibilityViolation]:
        """Check reserve_minimum doesn't conflict with target_terminal_soc."""
        reserve = float(getattr(ccd, "reserve_minimum_ratio", 0.2))
        target = getattr(ccd, "target_terminal_soc", None)

        if target is None:
            return []

        target_val = float(target)
        if reserve > target_val and abs(reserve - target_val) > 0.05:
            return [FeasibilityViolation(
                severity="warning",
                code="RESERVE_EXCEEDS_TARGET",
                field="reserve_minimum_ratio",
                message=(
                    f"Reserve minimum ({reserve:.1%}) exceeds target terminal "
                    f"SOC ({target_val:.1%}). The battery cannot both meet the "
                    f"reserve and end at the target."
                ),
                current_value=reserve,
                suggested_value=target_val,
                evidence={"reserve": reserve, "target_soc": target_val},
            )]

        return []

    # ------------------------------------------------------------------
    # Check 3: Grid charge + SOC feasibility
    # ------------------------------------------------------------------

    def _check_grid_charge_soc_feasibility(
        self,
        ccd: Any,
        forecast_records: list[dict[str, Any]],
    ) -> list[FeasibilityViolation]:
        """If grid charging is blocked, check PV alone can reach target SOC."""
        grid_policy = str(getattr(ccd, "grid_charge_policy", "allow"))
        if grid_policy not in ("block", "pv_only"):
            return []

        target_soc = getattr(ccd, "target_terminal_soc", None)
        if target_soc is None:
            return []

        soc_init = float(getattr(ccd, "soc_init", 0.5))
        capacity = float(getattr(ccd, "battery_capacity_kwh", 100.0))
        target = float(target_soc)

        if target <= soc_init:
            return []

        # Estimate total PV energy over horizon
        total_pv_kwh = 0.0
        for rec in forecast_records:
            pv = float(rec.get("pv_kw", rec.get("pv(kW)", 0.0)))
            load = float(rec.get("load_kw", rec.get("load(kW)", 0.0)))
            surplus = max(0.0, pv - load)
            total_pv_kwh += surplus * 0.25  # assuming 15-min steps

        eta_c = float(getattr(ccd, "eta_c", 0.95))
        needed_kwh = (target - soc_init) * capacity / eta_c

        if total_pv_kwh < needed_kwh * 0.8:
            return [FeasibilityViolation(
                severity="error",
                code="GRID_CHARGE_BLOCKED_INSUFFICIENT_PV",
                field="grid_charge_policy",
                message=(
                    f"Grid charging is blocked ({grid_policy}) but available PV "
                    f"surplus ({total_pv_kwh:.1f} kWh) is insufficient to reach "
                    f"target SOC {target:.1%} from {soc_init:.1%} "
                    f"(need ~{needed_kwh:.1f} kWh). "
                    f"Either allow grid charging or lower the SOC target."
                ),
                current_value=grid_policy,
                suggested_value="allow",
                evidence={
                    "total_pv_surplus_kwh": round(total_pv_kwh, 2),
                    "needed_kwh": round(needed_kwh, 2),
                    "soc_init": soc_init,
                    "target_soc": target,
                },
            )]

        return []

    # ------------------------------------------------------------------
    # Check 4: Data reference consistency (Problem 3 fix)
    # ------------------------------------------------------------------

    def _check_reference_consistency(self, ccd: Any) -> list[FeasibilityViolation]:
        """Compare TARGET_TERMINAL_SOC_REFERENCE (0.6) with optimizer defaults."""
        # Import locally to avoid circular dependency
        try:
            from Agent.services.intent_service import IntentService
            intent_ref = IntentService.TARGET_TERMINAL_SOC_REFERENCE
        except (ImportError, AttributeError):
            intent_ref = 0.6

        target_soc = getattr(ccd, "target_terminal_soc", None)
        risk = getattr(ccd, "risk_preference", "medium")

        if target_soc is None:
            return []

        target_val = float(target_soc)

        # Check: target is close to IntentService reference
        if abs(target_val - intent_ref) < 0.01:
            return []  # consistent

        # For low risk, optimizer would use conservative defaults (70%+)
        if risk == "low" and target_val < 0.65:
            return [FeasibilityViolation(
                severity="warning",
                code="DATA_REFERENCE_CONSISTENCY",
                field="target_terminal_soc",
                message=(
                    f"Target terminal SOC ({target_val:.1%}) is well below "
                    f"the conservative risk default (>=65%). "
                    f"The IntentService reference is {intent_ref:.1%}. "
                    f"Consider aligning these references."
                ),
                current_value=target_val,
                suggested_value=max(target_val, intent_ref),
                evidence={
                    "intent_service_reference": intent_ref,
                    "risk_preference": risk,
                },
            )]

        return []

    # ------------------------------------------------------------------
    # Check 5: PV curtailment cost minimum (Problem 2)
    # ------------------------------------------------------------------

    def _check_pv_curtail_cost(self, ccd: Any) -> list[FeasibilityViolation]:
        """PV curtailment cost must be > 0 (Problem 2 fix)."""
        cost = float(getattr(ccd, "pv_curtail_cost_per_kwh", 0.0))
        if cost <= 0.001:
            return [FeasibilityViolation(
                severity="warning",
                code="PV_CURTAIL_COST_ZERO",
                field="pv_curtail_cost_per_kwh",
                message=(
                    f"PV curtailment cost is {cost:.4f} (effectively zero). "
                    f"This causes the solver to treat PV curtailment as free. "
                    f"Minimum recommended: 0.05."
                ),
                current_value=cost,
                suggested_value=0.05,
            )]
        return []

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _max_possible_charge_delta(ccd: Any, horizon_hours: float) -> float:
        p_ch_max = float(getattr(ccd, "p_ch_max_kw", 50.0))
        capacity = float(getattr(ccd, "battery_capacity_kwh", 100.0))
        eta_c = float(getattr(ccd, "eta_c", 0.95))
        soc_max = float(getattr(ccd, "soc_max", 0.9))
        soc_init = float(getattr(ccd, "soc_init", 0.5))
        return min(
            p_ch_max * horizon_hours * eta_c / capacity,
            soc_max - soc_init,
        )

    @staticmethod
    def _total_pv_energy_available(
        forecast_records: list[dict[str, Any]],
        dt_hours: float = 0.25,
    ) -> float:
        total = 0.0
        for rec in forecast_records:
            pv = float(rec.get("pv_kw", rec.get("pv(kW)", 0.0)))
            load = float(rec.get("load_kw", rec.get("load(kW)", 0.0)))
            total += max(0.0, pv - load) * dt_hours
        return total
