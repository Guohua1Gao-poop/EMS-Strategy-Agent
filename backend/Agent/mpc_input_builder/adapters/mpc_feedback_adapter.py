"""
MPCFeedbackAdapter: Compare MPC output against CCD constraints and feed
violations back to the user.

Problem 1: LLM-MPC Loose Coupling fix.
- Reads MPC output schedule.
- Compares against CCD constraint values.
- Generates structured feedback that can be shown to the user.
- Allows re-run with adjusted parameters.

Feature flag: AGENT_FEEDBACK_LOOP (default 0).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConstraintSatisfaction:
    """Per-constraint check result."""
    field: str
    constraint_type: str        # "hard_bound", "soft_target", "policy"
    expected: Any
    actual: Any
    satisfied: bool
    deviation: float | None = None
    step_indices: list[int] = field(default_factory=list)
    message: str = ""


@dataclass
class FeedbackReport:
    """Structured feedback comparing MPC output to CCD constraints."""
    run_id: str = ""
    status: str = "all_satisfied"   # "all_satisfied", "warnings", "violations"
    constraint_results: list[ConstraintSatisfaction] = field(default_factory=list)
    summary: str = ""
    suggested_adjustments: list[dict[str, Any]] = field(default_factory=list)


class MPCFeedbackAdapter:
    """Compare MPC schedule output against CCD constraints."""

    def analyze(
        self,
        ccd: Any,  # ControlConfigDictionary
        mpc_schedule: list[dict[str, Any]],
        run_id: str = "",
        forecast_records: list[dict[str, Any]] | None = None,
    ) -> FeedbackReport:
        """Main entry point. Compare MPC output vs CCD constraints.

        Checks:
        1. Terminal SOC: does SOC_next[-1] >= target * hard_min_ratio?
        2. Grid charge policy: if BLOCK, verify no P_buy > 0 during low-price.
        3. PV curtailment: if PV_UTILIZATION == MAXIMUM, check curtailment.
        4. SOC bounds: verify no SOC_next outside [soc_min, soc_max].
        5. Reserve minimum: verify SOC never drops below reserve.
        """
        report = FeedbackReport(run_id=run_id, status="all_satisfied")
        results: list[ConstraintSatisfaction] = []

        # Check 1: Terminal SOC
        term_result = self._check_terminal_soc(ccd, mpc_schedule)
        if term_result is not None:
            results.append(term_result)

        # Check 2: Grid charge policy
        grid_result = self._check_grid_charge_policy(ccd, mpc_schedule)
        if grid_result is not None:
            results.append(grid_result)

        # Check 3: PV curtailment
        pv_result = self._check_pv_curtailment(ccd, mpc_schedule)
        if pv_result is not None:
            results.append(pv_result)

        # Check 4: SOC bounds
        soc_result = self._check_soc_bounds(ccd, mpc_schedule)
        if soc_result is not None:
            results.append(soc_result)

        # Check 5: Reserve minimum
        reserve_result = self._check_reserve_minimum(ccd, mpc_schedule)
        if reserve_result is not None:
            results.append(reserve_result)

        report.constraint_results = results

        # Status
        has_violations = any(not r.satisfied for r in results if r.constraint_type == "hard_bound")
        has_warnings = any(not r.satisfied for r in results if r.constraint_type != "hard_bound")

        if has_violations:
            report.status = "violations"
        elif has_warnings:
            report.status = "warnings"

        # Summary
        report.summary = self._build_summary(results)
        report.suggested_adjustments = self.suggest_adjustments(report, ccd)

        return report

    # ------------------------------------------------------------------
    # Individual checks
    # ------------------------------------------------------------------

    def _check_terminal_soc(
        self,
        ccd: Any,
        mpc_schedule: list[dict[str, Any]],
    ) -> ConstraintSatisfaction | None:
        target = getattr(ccd, "target_terminal_soc", None)
        if target is None or not mpc_schedule:
            return None

        last_soc = float(mpc_schedule[-1].get("SOC_next", mpc_schedule[-1].get("SOC", 0.0)))
        hard_min = float(getattr(ccd, "terminal_soc_hard_min_ratio", 0.98))
        target_val = float(target)
        min_soc = target_val * hard_min

        satisfied = last_soc >= min_soc - 0.001
        return ConstraintSatisfaction(
            field="terminal_soc",
            constraint_type="soft_target",
            expected=round(target_val, 4),
            actual=round(last_soc, 4),
            satisfied=satisfied,
            deviation=round(last_soc - target_val, 6) if not satisfied else None,
            message=(
                f"Terminal SOC: {last_soc:.1%} "
                f"(target {target_val:.1%}, hard floor {min_soc:.1%})"
            ),
        )

    def _check_grid_charge_policy(
        self,
        ccd: Any,
        mpc_schedule: list[dict[str, Any]],
    ) -> ConstraintSatisfaction | None:
        policy = str(getattr(ccd, "grid_charge_policy", "allow"))
        if policy == "allow" or not mpc_schedule:
            return None

        violations: list[int] = []
        for i, step in enumerate(mpc_schedule):
            p_buy = float(step.get("P_buy_kw", 0.0))
            p_ch = float(step.get("P_ch_kw", 0.0))
            if p_buy > 0.01 and p_ch > 0.01:
                violations.append(i)

        satisfied = len(violations) == 0
        return ConstraintSatisfaction(
            field="grid_charge_policy",
            constraint_type="policy",
            expected=policy,
            actual=f"{len(violations)} grid-charge steps detected",
            satisfied=satisfied,
            deviation=float(len(violations)) if not satisfied else None,
            step_indices=violations[:20],
            message=(
                f"Grid charge policy '{policy}': "
                f"{'no violations' if satisfied else f'{len(violations)} violating steps'}"
            ),
        )

    def _check_pv_curtailment(
        self,
        ccd: Any,
        mpc_schedule: list[dict[str, Any]],
    ) -> ConstraintSatisfaction | None:
        pv_priority = str(getattr(ccd, "pv_utilization_priority", "normal"))
        if pv_priority != "maximum" or not mpc_schedule:
            return None

        total_curt = 0.0
        total_pv = 0.0
        for step in mpc_schedule:
            total_curt += float(step.get("P_pv_curt_kw", 0.0))
            total_pv += float(step.get("P_pv_forecast_kw", 0.0))

        if total_pv < 0.1:
            return None

        curtailment_ratio = total_curt / max(total_pv, 1e-6)
        satisfied = curtailment_ratio < 0.10  # less than 10% curtailment

        return ConstraintSatisfaction(
            field="pv_curtailment",
            constraint_type="soft_target",
            expected="<10% of PV",
            actual=f"{curtailment_ratio:.1%}",
            satisfied=satisfied,
            deviation=round(curtailment_ratio, 6) if not satisfied else None,
            message=(
                f"PV curtailment: {curtailment_ratio:.1%} of total PV "
                f"({total_curt:.1f}/{total_pv:.1f} kW)"
            ),
        )

    def _check_soc_bounds(
        self,
        ccd: Any,
        mpc_schedule: list[dict[str, Any]],
    ) -> ConstraintSatisfaction | None:
        if not mpc_schedule:
            return None

        soc_min = float(getattr(ccd, "soc_min", 0.2))
        soc_max = float(getattr(ccd, "soc_max", 0.9))
        violations: list[int] = []

        for i, step in enumerate(mpc_schedule):
            soc = float(step.get("SOC_next", step.get("SOC", 0.5)))
            if soc < soc_min - 0.001 or soc > soc_max + 0.001:
                violations.append(i)

        satisfied = len(violations) == 0
        return ConstraintSatisfaction(
            field="soc_bounds",
            constraint_type="hard_bound",
            expected=f"[{soc_min:.1%}, {soc_max:.1%}]",
            actual=f"{len(violations)} bound violations",
            satisfied=satisfied,
            deviation=float(len(violations)) if not satisfied else None,
            step_indices=violations[:20],
            message=(
                f"SOC bounds [{soc_min:.1%}, {soc_max:.1%}]: "
                f"{'all OK' if satisfied else f'{len(violations)} violations'}"
            ),
        )

    def _check_reserve_minimum(
        self,
        ccd: Any,
        mpc_schedule: list[dict[str, Any]],
    ) -> ConstraintSatisfaction | None:
        if not mpc_schedule:
            return None

        reserve = float(getattr(ccd, "reserve_minimum_ratio", 0.2))
        violations: list[int] = []

        for i, step in enumerate(mpc_schedule):
            soc = float(step.get("SOC_next", step.get("SOC", 0.5)))
            if soc < reserve - 0.001:
                violations.append(i)

        satisfied = len(violations) == 0
        return ConstraintSatisfaction(
            field="reserve_minimum",
            constraint_type="hard_bound",
            expected=f">= {reserve:.1%}",
            actual=f"{len(violations)} breaches",
            satisfied=satisfied,
            deviation=float(len(violations)) if not satisfied else None,
            step_indices=violations[:20],
            message=(
                f"Reserve minimum ({reserve:.1%}): "
                f"{'all OK' if satisfied else f'{len(violations)} breaches'}"
            ),
        )

    # ------------------------------------------------------------------
    # Suggestions
    # ------------------------------------------------------------------

    def suggest_adjustments(
        self,
        report: FeedbackReport,
        ccd: Any,
    ) -> list[dict[str, Any]]:
        """Generate concrete suggestions from violations."""
        suggestions: list[dict[str, Any]] = []
        for result in report.constraint_results:
            if result.satisfied:
                continue

            if result.field == "terminal_soc" and result.deviation is not None:
                suggestions.append({
                    "field": "target_terminal_soc",
                    "action": "lower_target",
                    "message": f"Consider lowering terminal SOC target. "
                               f"Actual achieved: {result.actual:.1%}.",
                    "current": result.expected,
                    "suggested": round(result.actual, 4),
                })

            if result.field == "grid_charge_policy" and not result.satisfied:
                suggestions.append({
                    "field": "grid_charge_policy",
                    "action": "relax_constraint",
                    "message": f"Grid charging was blocked but the MPC needed it "
                               f"at {len(result.step_indices)} steps. "
                               f"Consider allowing grid charging or lowering the SOC target.",
                })

            if result.field == "pv_curtailment" and not result.satisfied:
                suggestions.append({
                    "field": "pv_curtail_cost_per_kwh",
                    "action": "increase_penalty",
                    "message": f"PV curtailment is high ({result.actual}). "
                               f"Increase pv_curtail_cost_per_kwh to penalize waste.",
                })

        return suggestions

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    @staticmethod
    def _build_summary(results: list[ConstraintSatisfaction]) -> str:
        passed = sum(1 for r in results if r.satisfied)
        failed = len(results) - passed
        if failed == 0:
            return f"All {passed} constraint checks passed."
        parts = []
        for r in results:
            status = "✓" if r.satisfied else "✗"
            parts.append(f"  {status} {r.message}")
        header = f"{passed}/{len(results)} checks passed, {failed} issues:"
        return header + "\n" + "\n".join(parts)
