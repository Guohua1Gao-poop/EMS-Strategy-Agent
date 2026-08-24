"""StrategyGuardrail — Post-solve constraint validation for MPC scheduling outputs.

This module implements the STP-EMS-V1 Layer-2 verification pipeline (Kraken Flex style):
every strategy must pass all hard-constraint checks before it can be dispatched to hardware.

Checks performed:
  1. SOC physical bounds         — soc_min <= SOC_t <= soc_max for all t
  2. SOC user-specified windows  — e.g. "21:00-24:00 SOC >= 70%"
  3. Power non-negativity        — charge/discharge currents and powers >= 0
  4. Simultaneous charge/discharge — no concurrent charge+discharge beyond tolerance
  5. Grid import/export bounds   — within transformer capacity limits
  6. Energy balance integrity    — SOC_{t+1} = SOC_t + ΔSOC (charge) - ΔSOC (discharge)
  7. Charge/discharge window compliance — no charging in no-charge windows, etc.
  8. Negative-price discharge blocking — enforced when configured

Design principle:
  "No violating strategy ever reaches the hardware."
  If guardrail fails, the strategy is blocked and an error report is generated
  for the refinement feedback loop (max 3 retries per STP checklist).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .types import (
    BatteryConfig,
    ChargeWindowIntent,
    DischargeWindowIntent,
    ForecastHorizon,
    MPCConfig,
    MPCStepResult,
    UserIntent,
)


# ---------------------------------------------------------------------------
# Report data structures
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GuardrailViolation:
    """A single constraint violation found during post-solve validation."""

    category: str          # "soc_bound", "power_bound", "energy_balance", "grid_bound",
                           # "simultaneous_charge_discharge", "discharge_window", "charge_window",
                           # "negative_price_discharge", "hardware_limit"
    severity: str          # "critical" (blocks dispatch) | "warning" (logged but allowed)
    time_step: int | None  # 0-indexed time step where violation occurred, None if global
    path: str              # e.g. "soc[42]", "grid_import[18]"
    expected: str          # Human-readable expected constraint
    actual: str            # Human-readable actual value
    message: str           # Full description for the refinement feedback loop

    def to_refinement_prompt(self) -> str:
        """Build a one-line prompt fragment for the solver refinement loop."""
        return (
            f"[{self.severity.upper()}] {self.category} at {self.path}: "
            f"expected {self.expected}, got {self.actual}. {self.message}"
        )


@dataclass
class GuardrailReport:
    """Result of a post-solve guardrail check.

    Attributes:
        passed: True if no critical violations were found.
        violations: All violations detected (critical + warning).
        critical_count: Number of critical (blocking) violations.
        warning_count: Number of warnings.
        refinement_prompt: Concatenated violation descriptions for the solver retry loop.
    """

    passed: bool = True
    violations: List[GuardrailViolation] = field(default_factory=list)
    refinement_prompt: str = ""

    @property
    def critical_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == "critical")

    @property
    def warning_count(self) -> int:
        return sum(1 for v in self.violations if v.severity == "warning")

    def add(self, violation: GuardrailViolation) -> None:
        self.violations.append(violation)
        if violation.severity == "critical":
            self.passed = False

    def build_refinement_prompt(self) -> str:
        """Build a refinement feedback prompt from all violations."""
        if not self.violations:
            return ""
        lines = [
            "The previous MPC strategy was REJECTED by the StrategyGuardrail. "
            "Please fix the following constraint violations and re-solve:",
            "",
        ]
        for i, v in enumerate(self.violations, 1):
            lines.append(f"  {i}. {v.to_refinement_prompt()}")
        self.refinement_prompt = "\n".join(lines)
        return self.refinement_prompt

    def summary(self) -> str:
        if self.passed and not self.violations:
            return "Guardrail: ALL CHECKS PASSED — strategy is safe for dispatch."
        status = "PASSED" if self.passed else "BLOCKED"
        return (
            f"Guardrail: {status} — "
            f"{self.critical_count} critical violation(s), "
            f"{self.warning_count} warning(s)."
        )


# ---------------------------------------------------------------------------
# Numerical tolerances
# ---------------------------------------------------------------------------

#: Absolute tolerance for SOC energy-balance checks (0.1% as per STP spec).
ENERGY_BALANCE_TOLERANCE = 1e-3  # 0.1% of SOC range

#: Tolerance for "zero" charge/discharge current (amps) to allow tiny solver noise.
ZERO_CURRENT_TOLERANCE_A = 1e-4

#: Tolerance for "zero" power (kW).
ZERO_POWER_TOLERANCE_KW = 1e-4


# ---------------------------------------------------------------------------
# Main guardrail entry point
# ---------------------------------------------------------------------------

def validate_mpc_result(
    result: MPCStepResult,
    config: MPCConfig,
    forecast: ForecastHorizon,
    initial_soc: float,
    intent: UserIntent | None = None,
    *,
    user_soc_windows: Sequence[Tuple[int, int, float]] | None = None,
    energy_balance_tolerance: float = ENERGY_BALANCE_TOLERANCE,
) -> GuardrailReport:
    """Run all guardrail checks on a single MPC horizon result.

    Args:
        result: The MPCStepResult returned by BESSMPCController.solve_horizon().
        config: The MPCConfig used for the solve (contains battery, grid limits).
        forecast: The ForecastHorizon used for the solve.
        initial_soc: The initial SOC value passed to the solver.
        intent: Optional UserIntent for window-based constraint checks.
        user_soc_windows: Optional list of (start_step, end_step, min_soc) tuples
            for additional user-specified SOC windows to validate.
            e.g. [(84, 96, 0.70)] means "steps 84-95 must have SOC >= 0.70".

    Returns:
        GuardrailReport with all findings.
    """
    report = GuardrailReport()
    battery = config.battery
    n = config.horizon
    dt = config.dt_hours

    _check_soc_physical_bounds(result, battery, n, report)
    _check_power_non_negativity(result, n, report)
    _check_simultaneous_charge_discharge(result, n, report)
    _check_grid_bounds(result, config, n, report)
    _check_energy_balance(result, battery, dt, initial_soc, energy_balance_tolerance, report)
    _check_user_soc_windows(result, user_soc_windows or [], report)

    # Config-based checks (run regardless of intent)
    _check_negative_price_discharge(result, forecast, config, n, report)

    # Intent-based checks
    if intent is not None:
        _check_discharge_windows(result, intent.no_discharge, n, report)
        _check_charge_windows(result, intent.no_charge, n, report)
        if intent.peak_shaving is not None and intent.peak_shaving.as_hard_constraint:
            _check_peak_shaving_hard(result, intent.peak_shaving.import_limit_kw, n, report)
        if intent.export_cap is not None:
            _check_export_cap(result, intent.export_cap.export_limit_kw, n, report)

    report.build_refinement_prompt()
    return report


def validate_simulation_result(
    sim_result: object,  # SimulationResult
    config: MPCConfig,
    intent: UserIntent | None = None,
    *,
    user_soc_windows: Sequence[Tuple[int, int, float]] | None = None,
    energy_balance_tolerance: float = ENERGY_BALANCE_TOLERANCE,
) -> GuardrailReport:
    """Run guardrail checks across a full closed-loop SimulationResult.

    This validates the actual applied trajectory (not just the planned horizon)
    against all hard constraints.
    """
    report = GuardrailReport()
    battery = config.battery
    dt = config.dt_hours
    n_steps = len(sim_result.charge_current_a)  # type: ignore[union-attr]

    # Build an MPCStepResult-like structure for the applied trajectory
    # We check the actual applied values at each step
    soc = list(sim_result.soc)  # type: ignore[union-attr]

    _check_soc_physical_bounds_list(soc, battery, report)
    _check_power_non_negativity_list(
        sim_result.charge_power_kw, sim_result.discharge_power_kw,  # type: ignore[union-attr]
        sim_result.charge_current_a, sim_result.discharge_current_a,  # type: ignore[union-attr]
        n_steps, report,
    )
    _check_simultaneous_charge_discharge_list(
        sim_result.charge_current_a, sim_result.discharge_current_a,  # type: ignore[union-attr]
        n_steps, report,
    )
    _check_grid_bounds_list(
        sim_result.grid_import_kw, sim_result.grid_export_kw,  # type: ignore[union-attr]
        config, n_steps, report,
    )
    _check_energy_balance_list(soc, sim_result.charge_current_a,  # type: ignore[union-attr]
                               sim_result.discharge_current_a, battery, dt,
                               energy_balance_tolerance, report)
    _check_user_soc_windows_list(soc, user_soc_windows or [], report)

    if intent is not None:
        if intent.peak_shaving is not None and intent.peak_shaving.as_hard_constraint:
            _check_peak_shaving_hard_list(
                sim_result.grid_import_kw,  # type: ignore[union-attr]
                intent.peak_shaving.import_limit_kw, n_steps, report,
            )
        if intent.export_cap is not None:
            _check_export_cap_list(
                sim_result.grid_export_kw,  # type: ignore[union-attr]
                intent.export_cap.export_limit_kw, n_steps, report,
            )

    report.build_refinement_prompt()
    return report


# ---------------------------------------------------------------------------
# Guardrail decorator / wrapper
# ---------------------------------------------------------------------------

class GuardedMPCController:
    """Wrapper around BESSMPCController that enforces post-solve guardrail checks.

    Usage:
        controller = BESSMPCController(config)
        guarded = GuardedMPCController(controller, max_retries=3)
        result = guarded.solve_horizon(forecast, initial_soc, intent=intent)
    """

    def __init__(
        self,
        controller: Any,  # BESSMPCController
        max_retries: int = 3,
        user_soc_windows: Sequence[Tuple[int, int, float]] | None = None,
        on_violation: Callable[[GuardrailReport], None] | None = None,
    ) -> None:
        self._controller = controller
        self._max_retries = max_retries
        self._user_soc_windows = user_soc_windows or []
        self._on_violation = on_violation

    def solve_horizon(
        self,
        forecast: ForecastHorizon,
        initial_soc: float,
        intent: UserIntent | None = None,
        **kwargs: Any,
    ) -> MPCStepResult:
        """Solve with guardrail enforcement and automatic retry on violation."""
        last_report: GuardrailReport | None = None

        for attempt in range(1, self._max_retries + 1):
            result = self._controller.solve_horizon(
                forecast=forecast,
                initial_soc=initial_soc,
                intent=intent,
                **kwargs,
            )

            report = validate_mpc_result(
                result=result,
                config=self._controller.config,
                forecast=forecast,
                initial_soc=initial_soc,
                intent=intent,
                user_soc_windows=self._user_soc_windows,
            )

            if report.passed:
                return result

            last_report = report
            if self._on_violation is not None:
                self._on_violation(report)

            if attempt < self._max_retries:
                # Add refinement feedback as a terminal SOC override hint
                # for the next retry — the caller should use the report
                # to adjust constraints before the next solve.
                continue

        # All retries exhausted
        raise GuardrailExceededError(last_report)


class GuardrailExceededError(RuntimeError):
    """Raised when the guardrail blocks a strategy after all retries."""

    def __init__(self, report: GuardrailReport) -> None:
        self.report = report
        super().__init__(report.summary())


# ---------------------------------------------------------------------------
# Individual check functions — MPCStepResult (single horizon)
# ---------------------------------------------------------------------------

def _check_soc_physical_bounds(
    result: MPCStepResult,
    battery: BatteryConfig,
    n: int,
    report: GuardrailReport,
) -> None:
    """Check that SOC at all time steps is within [soc_min, soc_max]."""
    for k in range(n + 1):
        soc_k = result.soc[k]
        if soc_k < battery.soc_min - 1e-9:
            report.add(GuardrailViolation(
                category="soc_bound",
                severity="critical",
                time_step=k,
                path=f"soc[{k}]",
                expected=f">= {battery.soc_min:.4f}",
                actual=f"{soc_k:.6f}",
                message=(
                    f"SOC at step {k} is {soc_k:.4f}, below the physical minimum "
                    f"of {battery.soc_min:.4f}. Increase charging or reduce discharging "
                    f"before this step."
                ),
            ))
        if soc_k > battery.soc_max + 1e-9:
            report.add(GuardrailViolation(
                category="soc_bound",
                severity="critical",
                time_step=k,
                path=f"soc[{k}]",
                expected=f"<= {battery.soc_max:.4f}",
                actual=f"{soc_k:.6f}",
                message=(
                    f"SOC at step {k} is {soc_k:.4f}, above the physical maximum "
                    f"of {battery.soc_max:.4f}. Reduce charging or increase discharging "
                    f"before this step."
                ),
            ))


def _check_power_non_negativity(
    result: MPCStepResult,
    n: int,
    report: GuardrailReport,
) -> None:
    """Check that charge/discharge currents and powers are non-negative."""
    for k in range(n):
        for field, path_fmt, value in [
            ("charge_current_a", "charge_current_a[{}]", result.charge_current_a[k]),
            ("discharge_current_a", "discharge_current_a[{}]", result.discharge_current_a[k]),
            ("charge_power_kw", "charge_power_kw[{}]", result.charge_power_kw[k]),
            ("discharge_power_kw", "discharge_power_kw[{}]", result.discharge_power_kw[k]),
        ]:
            if value < -ZERO_CURRENT_TOLERANCE_A:
                report.add(GuardrailViolation(
                    category="power_bound",
                    severity="critical",
                    time_step=k,
                    path=path_fmt.format(k),
                    expected=">= 0",
                    actual=f"{value:.6f}",
                    message=f"Negative {field} at step {k}: {value:.6f}.",
                ))


def _check_simultaneous_charge_discharge(
    result: MPCStepResult,
    n: int,
    report: GuardrailReport,
) -> None:
    """Check that charge and discharge are not both active at the same step."""
    for k in range(n):
        charge = result.charge_current_a[k]
        discharge = result.discharge_current_a[k]
        if charge > ZERO_CURRENT_TOLERANCE_A and discharge > ZERO_CURRENT_TOLERANCE_A:
            report.add(GuardrailViolation(
                category="simultaneous_charge_discharge",
                severity="critical",
                time_step=k,
                path=f"step[{k}]",
                expected="charge==0 or discharge==0",
                actual=f"charge={charge:.6f}A, discharge={discharge:.6f}A",
                message=(
                    f"Simultaneous charge ({charge:.4f}A) and discharge "
                    f"({discharge:.4f}A) at step {k}. This is physically impossible."
                ),
            ))


def _check_grid_bounds(
    result: MPCStepResult,
    config: MPCConfig,
    n: int,
    report: GuardrailReport,
) -> None:
    """Check grid import/export against configured limits."""
    for k in range(n):
        imp = result.grid_import_kw[k]
        exp = result.grid_export_kw[k]
        if imp > config.grid_import_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound",
                severity="critical",
                time_step=k,
                path=f"grid_import_kw[{k}]",
                expected=f"<= {config.grid_import_limit_kw:.2f} kW",
                actual=f"{imp:.4f} kW",
                message=(
                    f"Grid import at step {k} is {imp:.2f} kW, exceeding the "
                    f"limit of {config.grid_import_limit_kw:.2f} kW."
                ),
            ))
        if exp > config.grid_export_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound",
                severity="critical",
                time_step=k,
                path=f"grid_export_kw[{k}]",
                expected=f"<= {config.grid_export_limit_kw:.2f} kW",
                actual=f"{exp:.4f} kW",
                message=(
                    f"Grid export at step {k} is {exp:.2f} kW, exceeding the "
                    f"limit of {config.grid_export_limit_kw:.2f} kW."
                ),
            ))


def _check_energy_balance(
    result: MPCStepResult,
    battery: BatteryConfig,
    dt: float,
    initial_soc: float,
    tolerance: float,
    report: GuardrailReport,
) -> None:
    """Verify SOC dynamics: SOC_{k+1} = SOC_k + charge_delta - discharge_delta.

    The STP requires numerical error < 0.1% (tolerance = 1e-3).
    """
    capacity_ah = battery.nominal_capacity_ah
    for k in range(len(result.charge_current_a)):
        charge_delta = battery.eta_charge * result.charge_current_a[k] * dt / capacity_ah
        discharge_delta = result.discharge_current_a[k] * dt / (battery.eta_discharge * capacity_ah)
        expected_soc = result.soc[k] + charge_delta - discharge_delta
        actual_soc = result.soc[k + 1]
        error = abs(expected_soc - actual_soc)
        if error > tolerance:
            report.add(GuardrailViolation(
                category="energy_balance",
                severity="critical",
                time_step=k,
                path=f"soc[{k}]→soc[{k+1}]",
                expected=f"{expected_soc:.8f}",
                actual=f"{actual_soc:.8f} (error={error:.2e})",
                message=(
                    f"Energy balance violation at step {k}→{k+1}: "
                    f"SOC_{k}={result.soc[k]:.6f}, "
                    f"charge_delta={charge_delta:.6f}, "
                    f"discharge_delta={discharge_delta:.6f}, "
                    f"expected SOC_{k+1}={expected_soc:.6f}, "
                    f"got {actual_soc:.6f} (error={error:.2e} > {tolerance:.1e})."
                ),
            ))


def _check_user_soc_windows(
    result: MPCStepResult,
    windows: Sequence[Tuple[int, int, float]],
    report: GuardrailReport,
) -> None:
    """Verify user-specified SOC windows (e.g., steps 84-95 >= 0.70)."""
    for start_step, end_step, min_soc in windows:
        for k in range(start_step, end_step):
            if k >= len(result.soc):
                break
            if result.soc[k] < min_soc - 1e-3:
                report.add(GuardrailViolation(
                    category="soc_bound",
                    severity="critical",
                    time_step=k,
                    path=f"soc[{k}]",
                    expected=f">= {min_soc:.4f} (user window [{start_step},{end_step}))",
                    actual=f"{result.soc[k]:.6f}",
                    message=(
                        f"User-requested SOC window [{start_step},{end_step}) requires "
                        f"SOC >= {min_soc:.2%}, but SOC at step {k} is {result.soc[k]:.4f}."
                    ),
                ))


def _check_discharge_windows(
    result: MPCStepResult,
    no_discharge: DischargeWindowIntent | None,
    n: int,
    report: GuardrailReport,
) -> None:
    """Check that no discharging occurs in user-specified no-discharge windows."""
    if no_discharge is None:
        return
    for window in no_discharge.disabled_windows:
        for k in window.indices(n):
            if k >= len(result.discharge_current_a):
                break
            if result.discharge_current_a[k] > ZERO_CURRENT_TOLERANCE_A:
                report.add(GuardrailViolation(
                    category="discharge_window",
                    severity="critical",
                    time_step=k,
                    path=f"discharge_current_a[{k}]",
                    expected="0 (discharge forbidden in window "
                             f"[{window.start_index},{window.end_index}))",
                    actual=f"{result.discharge_current_a[k]:.6f}A",
                    message=(
                        f"Discharge detected at step {k} ({result.discharge_current_a[k]:.4f}A) "
                        f"within a no-discharge window [{window.start_index},{window.end_index})."
                    ),
                ))


def _check_charge_windows(
    result: MPCStepResult,
    no_charge: ChargeWindowIntent | None,
    n: int,
    report: GuardrailReport,
) -> None:
    """Check that no charging occurs in user-specified no-charge windows."""
    if no_charge is None:
        return
    for window in no_charge.disabled_windows:
        for k in window.indices(n):
            if k >= len(result.charge_current_a):
                break
            if result.charge_current_a[k] > ZERO_CURRENT_TOLERANCE_A:
                report.add(GuardrailViolation(
                    category="charge_window",
                    severity="critical",
                    time_step=k,
                    path=f"charge_current_a[{k}]",
                    expected="0 (charge forbidden in window "
                             f"[{window.start_index},{window.end_index}))",
                    actual=f"{result.charge_current_a[k]:.6f}A",
                    message=(
                        f"Charge detected at step {k} ({result.charge_current_a[k]:.4f}A) "
                        f"within a no-charge window [{window.start_index},{window.end_index})."
                    ),
                ))


def _check_negative_price_discharge(
    result: MPCStepResult,
    forecast: ForecastHorizon,
    config: MPCConfig,
    n: int,
    report: GuardrailReport,
) -> None:
    """Verify that discharge is blocked during negative-price periods when configured."""
    if not config.block_discharge_during_negative_price:
        return
    for k in range(n):
        if k >= len(forecast.buy_price):
            break
        if forecast.buy_price[k] < 0.0 and result.discharge_current_a[k] > ZERO_CURRENT_TOLERANCE_A:
            report.add(GuardrailViolation(
                category="negative_price_discharge",
                severity="critical",
                time_step=k,
                path=f"discharge_current_a[{k}]",
                expected="0 (discharge blocked during negative price)",
                actual=f"{result.discharge_current_a[k]:.6f}A "
                       f"(buy_price={forecast.buy_price[k]:.4f})",
                message=(
                    f"Discharge ({result.discharge_current_a[k]:.4f}A) during negative "
                    f"price period at step {k} (buy_price={forecast.buy_price[k]:.4f})."
                ),
            ))


def _check_peak_shaving_hard(
    result: MPCStepResult,
    import_limit_kw: float,
    n: int,
    report: GuardrailReport,
) -> None:
    """Verify hard peak shaving constraint."""
    for k in range(n):
        if result.grid_import_kw[k] > import_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound",
                severity="critical",
                time_step=k,
                path=f"grid_import_kw[{k}]",
                expected=f"<= {import_limit_kw:.2f} kW (peak shaving)",
                actual=f"{result.grid_import_kw[k]:.4f} kW",
                message=(
                    f"Peak shaving violation: grid import {result.grid_import_kw[k]:.2f} kW "
                    f"exceeds limit {import_limit_kw:.2f} kW at step {k}."
                ),
            ))


def _check_export_cap(
    result: MPCStepResult,
    export_limit_kw: float,
    n: int,
    report: GuardrailReport,
) -> None:
    """Verify export cap constraint."""
    for k in range(n):
        if result.grid_export_kw[k] > export_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound",
                severity="critical",
                time_step=k,
                path=f"grid_export_kw[{k}]",
                expected=f"<= {export_limit_kw:.2f} kW (export cap)",
                actual=f"{result.grid_export_kw[k]:.4f} kW",
                message=(
                    f"Export cap violation: grid export {result.grid_export_kw[k]:.2f} kW "
                    f"exceeds limit {export_limit_kw:.2f} kW at step {k}."
                ),
            ))


# ---------------------------------------------------------------------------
# List-based check functions — for SimulationResult trajectories
# ---------------------------------------------------------------------------

def _check_soc_physical_bounds_list(
    soc: List[float],
    battery: BatteryConfig,
    report: GuardrailReport,
) -> None:
    for k, s in enumerate(soc):
        if s < battery.soc_min - 1e-9:
            report.add(GuardrailViolation(
                category="soc_bound", severity="critical", time_step=k,
                path=f"soc[{k}]", expected=f">= {battery.soc_min:.4f}", actual=f"{s:.6f}",
                message=f"SOC {s:.4f} below physical min {battery.soc_min:.4f} at step {k}.",
            ))
        if s > battery.soc_max + 1e-9:
            report.add(GuardrailViolation(
                category="soc_bound", severity="critical", time_step=k,
                path=f"soc[{k}]", expected=f"<= {battery.soc_max:.4f}", actual=f"{s:.6f}",
                message=f"SOC {s:.4f} above physical max {battery.soc_max:.4f} at step {k}.",
            ))


def _check_power_non_negativity_list(
    charge_power: List[float],
    discharge_power: List[float],
    charge_current: List[float],
    discharge_current: List[float],
    n: int,
    report: GuardrailReport,
) -> None:
    for k in range(n):
        for name, val in [("charge_power_kw", charge_power[k]),
                          ("discharge_power_kw", discharge_power[k]),
                          ("charge_current_a", charge_current[k]),
                          ("discharge_current_a", discharge_current[k])]:
            if val < -ZERO_CURRENT_TOLERANCE_A:
                report.add(GuardrailViolation(
                    category="power_bound", severity="critical", time_step=k,
                    path=f"{name}[{k}]", expected=">= 0", actual=f"{val:.6f}",
                    message=f"Negative {name} at step {k}: {val:.6f}.",
                ))


def _check_simultaneous_charge_discharge_list(
    charge_current: List[float],
    discharge_current: List[float],
    n: int,
    report: GuardrailReport,
) -> None:
    for k in range(n):
        if charge_current[k] > ZERO_CURRENT_TOLERANCE_A and discharge_current[k] > ZERO_CURRENT_TOLERANCE_A:
            report.add(GuardrailViolation(
                category="simultaneous_charge_discharge", severity="critical", time_step=k,
                path=f"step[{k}]", expected="charge==0 or discharge==0",
                actual=f"charge={charge_current[k]:.6f}A, discharge={discharge_current[k]:.6f}A",
                message=f"Simultaneous charge/discharge at step {k}.",
            ))


def _check_grid_bounds_list(
    grid_import: List[float],
    grid_export: List[float],
    config: MPCConfig,
    n: int,
    report: GuardrailReport,
) -> None:
    for k in range(n):
        if grid_import[k] > config.grid_import_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound", severity="critical", time_step=k,
                path=f"grid_import_kw[{k}]",
                expected=f"<= {config.grid_import_limit_kw:.2f}",
                actual=f"{grid_import[k]:.4f}",
                message=f"Grid import {grid_import[k]:.2f} kW > limit {config.grid_import_limit_kw:.2f} kW.",
            ))
        if grid_export[k] > config.grid_export_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound", severity="critical", time_step=k,
                path=f"grid_export_kw[{k}]",
                expected=f"<= {config.grid_export_limit_kw:.2f}",
                actual=f"{grid_export[k]:.4f}",
                message=f"Grid export {grid_export[k]:.2f} kW > limit {config.grid_export_limit_kw:.2f} kW.",
            ))


def _check_energy_balance_list(
    soc: List[float],
    charge_current: List[float],
    discharge_current: List[float],
    battery: BatteryConfig,
    dt: float,
    tolerance: float,
    report: GuardrailReport,
) -> None:
    capacity_ah = battery.nominal_capacity_ah
    for k in range(len(charge_current)):
        charge_delta = battery.eta_charge * charge_current[k] * dt / capacity_ah
        discharge_delta = discharge_current[k] * dt / (battery.eta_discharge * capacity_ah)
        expected_soc = soc[k] + charge_delta - discharge_delta
        actual_soc = soc[k + 1]
        error = abs(expected_soc - actual_soc)
        if error > tolerance:
            report.add(GuardrailViolation(
                category="energy_balance", severity="critical", time_step=k,
                path=f"soc[{k}]→soc[{k+1}]",
                expected=f"{expected_soc:.8f}", actual=f"{actual_soc:.8f} (err={error:.2e})",
                message=f"Energy balance error {error:.2e} > {tolerance:.1e} at step {k}.",
            ))


def _check_user_soc_windows_list(
    soc: List[float],
    windows: Sequence[Tuple[int, int, float]],
    report: GuardrailReport,
) -> None:
    for start, end, min_soc in windows:
        for k in range(start, min(end, len(soc))):
            if soc[k] < min_soc - 1e-3:
                report.add(GuardrailViolation(
                    category="soc_bound", severity="critical", time_step=k,
                    path=f"soc[{k}]",
                    expected=f">= {min_soc:.4f} (window [{start},{end}))",
                    actual=f"{soc[k]:.6f}",
                    message=f"User SOC window violation at step {k}.",
                ))


def _check_peak_shaving_hard_list(
    grid_import: List[float],
    import_limit_kw: float,
    n: int,
    report: GuardrailReport,
) -> None:
    for k in range(n):
        if grid_import[k] > import_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound", severity="critical", time_step=k,
                path=f"grid_import_kw[{k}]",
                expected=f"<= {import_limit_kw:.2f}",
                actual=f"{grid_import[k]:.4f}",
                message=f"Peak shaving violation at step {k}.",
            ))


def _check_export_cap_list(
    grid_export: List[float],
    export_limit_kw: float,
    n: int,
    report: GuardrailReport,
) -> None:
    for k in range(n):
        if grid_export[k] > export_limit_kw + ZERO_POWER_TOLERANCE_KW:
            report.add(GuardrailViolation(
                category="grid_bound", severity="critical", time_step=k,
                path=f"grid_export_kw[{k}]",
                expected=f"<= {export_limit_kw:.2f}",
                actual=f"{grid_export[k]:.4f}",
                message=f"Export cap violation at step {k}.",
            ))


# ---------------------------------------------------------------------------
# Hardware limit enforcement (STP Layer 4)
# ---------------------------------------------------------------------------

def clip_to_hardware_limits(
    result: MPCStepResult,
    battery: BatteryConfig,
    grid_import_limit_kw: float,
    grid_export_limit_kw: float,
) -> MPCStepResult:
    """Force-clip all trajectory values to hardware safety limits.

    This is the last-resort safety net — it modifies the strategy in-place
    to prevent hardware damage. Used only when the guardrail fails and
    the system must fall back to a safe trajectory.

    Returns a new MPCStepResult with all values clipped.
    """
    n = len(result.charge_current_a)

    clipped_charge_current = [
        max(0.0, min(v, battery.charge_current_max_a)) for v in result.charge_current_a
    ]
    clipped_discharge_current = [
        max(0.0, min(v, battery.discharge_current_max_a)) for v in result.discharge_current_a
    ]
    clipped_grid_import = [
        max(0.0, min(v, grid_import_limit_kw)) for v in result.grid_import_kw
    ]
    clipped_grid_export = [
        max(0.0, min(v, grid_export_limit_kw)) for v in result.grid_export_kw
    ]
    clipped_soc = [
        max(battery.soc_min, min(battery.soc_max, v)) for v in result.soc
    ]

    return MPCStepResult(
        charge_current_a=clipped_charge_current,
        discharge_current_a=clipped_discharge_current,
        net_battery_current_a=[d - c for c, d in zip(clipped_charge_current, clipped_discharge_current)],
        charge_power_kw=[battery.current_to_power_kw(1.0) * v for v in clipped_charge_current],
        discharge_power_kw=[battery.current_to_power_kw(1.0) * v for v in clipped_discharge_current],
        net_battery_power_kw=[
            battery.current_to_power_kw(1.0) * (d - c)
            for c, d in zip(clipped_charge_current, clipped_discharge_current)
        ],
        pv_curtail_kw=list(result.pv_curtail_kw),
        soc=clipped_soc,
        grid_import_kw=clipped_grid_import,
        grid_export_kw=clipped_grid_export,
        peak_shaving_slack_kw=list(result.peak_shaving_slack_kw),
        net_grid_energy_cost=result.net_grid_energy_cost,
        objective_value=result.objective_value,
        solver_status=f"{result.solver_status}_clipped",
        applied_charge_current_a=clipped_charge_current[0],
        applied_discharge_current_a=clipped_discharge_current[0],
        applied_net_battery_current_a=clipped_charge_current[0] - clipped_discharge_current[0],
        applied_charge_power_kw=battery.current_to_power_kw(1.0) * clipped_charge_current[0],
        applied_discharge_power_kw=battery.current_to_power_kw(1.0) * clipped_discharge_current[0],
        applied_net_battery_power_kw=battery.current_to_power_kw(1.0) * (
            clipped_charge_current[0] - clipped_discharge_current[0]
        ),
    )


# ---------------------------------------------------------------------------
# Physically-impossible instruction detection (STP Layer 4)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FeasibilityCheck:
    """Result of checking whether a user instruction is physically possible."""
    feasible: bool
    reason: str | None = None
    suggested_fix: str | None = None


def check_instruction_feasibility(
    target_soc: float,
    deadline_step: int,
    current_soc: float,
    battery: BatteryConfig,
    dt_hours: float,
) -> FeasibilityCheck:
    """Check if reaching a target SOC by a deadline is physically possible.

    Example from STP:
      User: "20:00 keep 90% SOC, but 19:30-20:00 full 1C discharge"
      → max discharge is limited by battery capacity, so reaching 90% may be impossible.
      → This function detects such cases.

    Returns FeasibilityCheck with feasible=False and a suggested remedy.
    """
    max_charge_rate_soc_per_step = (
        battery.eta_charge * battery.charge_current_max_a * dt_hours / battery.nominal_capacity_ah
    )
    max_discharge_rate_soc_per_step = (
        battery.discharge_current_max_a * dt_hours
        / (battery.eta_discharge * battery.nominal_capacity_ah)
    )

    max_reachable = current_soc + deadline_step * max_charge_rate_soc_per_step
    min_reachable = current_soc - deadline_step * max_discharge_rate_soc_per_step

    if target_soc > max_reachable + 1e-9:
        needed_steps = int((target_soc - current_soc) / max_charge_rate_soc_per_step) + 1
        return FeasibilityCheck(
            feasible=False,
            reason=(
                f"Cannot reach SOC {target_soc:.2%} in {deadline_step} steps "
                f"({deadline_step * dt_hours * 60:.0f} min) from SOC {current_soc:.2%}. "
                f"Maximum reachable SOC is {max_reachable:.2%}."
            ),
            suggested_fix=(
                f"Either reduce target SOC to ≤{max_reachable:.2%}, "
                f"extend deadline by {needed_steps - deadline_step} steps "
                f"({(needed_steps - deadline_step) * dt_hours * 60:.0f} min), "
                f"or increase charge power limit."
            ),
        )

    if target_soc < min_reachable - 1e-9:
        needed_steps = int((current_soc - target_soc) / max_discharge_rate_soc_per_step) + 1
        return FeasibilityCheck(
            feasible=False,
            reason=(
                f"Cannot discharge to SOC {target_soc:.2%} in {deadline_step} steps "
                f"({deadline_step * dt_hours * 60:.0f} min) from SOC {current_soc:.2%}. "
                f"Minimum reachable SOC is {min_reachable:.2%}."
            ),
            suggested_fix=(
                f"Either increase target SOC to ≥{min_reachable:.2%}, "
                f"extend deadline by {needed_steps - deadline_step} steps "
                f"({(needed_steps - deadline_step) * dt_hours * 60:.0f} min), "
                f"or increase discharge power limit."
            ),
        )

    return FeasibilityCheck(feasible=True)
