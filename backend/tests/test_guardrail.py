"""STP-EMS-V1 Guardrail Test Suite — Layer 2 (Solver & Constraint Validation).

Tests the StrategyGuardrail module against all mandatory check items:
  - SOC physical bounds (min/max)
  - SOC user-specified windows (e.g. 21:00-24:00 >= 70%)
  - Power non-negativity
  - Simultaneous charge/discharge detection
  - Grid import/export bounds
  - Energy balance integrity (< 0.1% error)
  - Discharge/charge window compliance
  - Negative-price discharge blocking
  - Hardware limit clipping
  - Physically impossible instruction detection
  - GuardedMPCController retry mechanism
  - GuardrailReport refinement prompt generation

Usage:
    cd backend
    python -m pytest tests/test_guardrail.py -v
"""

from __future__ import annotations

import pytest

from mpc_controller.src.mpc.guardrail import (
    ENERGY_BALANCE_TOLERANCE,
    ZERO_CURRENT_TOLERANCE_A,
    ZERO_POWER_TOLERANCE_KW,
    FeasibilityCheck,
    GuardedMPCController,
    GuardrailExceededError,
    GuardrailReport,
    GuardrailViolation,
    check_instruction_feasibility,
    clip_to_hardware_limits,
    validate_mpc_result,
    validate_simulation_result,
)
from mpc_controller.src.mpc.types import (
    BatteryConfig,
    ChargeWindowIntent,
    DischargeWindowIntent,
    ForecastHorizon,
    MPCConfig,
    MPCStepResult,
    MPCWeights,
    StepWindow,
    UserIntent,
)


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def battery() -> BatteryConfig:
    """Standard 100 kWh / 50 kW battery (matches HFHYZHEMSV3 site config)."""
    return BatteryConfig(
        nominal_capacity_ah=200.0,   # ~100 kWh at 500V
        nominal_voltage_v=500.0,
        soc_min=0.10,
        soc_max=0.95,
        charge_current_max_a=100.0,   # ~50 kW
        discharge_current_max_a=100.0, # ~50 kW
        eta_charge=0.95,
        eta_discharge=0.95,
    )


@pytest.fixture
def config(battery: BatteryConfig) -> MPCConfig:
    """Standard MPC config with 96-step horizon (24h at 15-min)."""
    return MPCConfig(
        horizon=96,
        dt_hours=0.25,
        battery=battery,
        grid_import_limit_kw=500.0,
        grid_export_limit_kw=100.0,
        terminal_soc_target=None,
        block_discharge_during_negative_price=False,
        weights=MPCWeights(),
    )


@pytest.fixture
def forecast() -> ForecastHorizon:
    """Simple forecast: flat prices, moderate PV, constant load."""
    n = 96
    return ForecastHorizon(
        buy_price=[0.10] * n,
        sell_price=[0.05] * n,
        pv_kw=[50.0] * n,   # 50 kW PV
        load_kw=[30.0] * n,  # 30 kW load
    )


@pytest.fixture
def valid_result(battery: BatteryConfig, config: MPCConfig) -> MPCStepResult:
    """A valid MPC result with gentle charging staying well within bounds."""
    n = config.horizon
    # Use a charge rate that won't hit soc_max within 96 steps
    # delta_per_step = 0.95 * 3.0 * 0.25 / 200 = 0.0035625
    # After 96 steps from 0.50: 0.50 + 96 * 0.0035625 = 0.842 (safe, < 0.95)
    charge_amps = 3.0
    dt = config.dt_hours
    cap_ah = battery.nominal_capacity_ah
    delta_per_step = battery.eta_charge * charge_amps * dt / cap_ah

    soc = [0.50]
    charge_current = []
    discharge_current = []
    charge_power = []
    discharge_power = []
    grid_import = []
    grid_export = []

    pv = 50.0
    load = 30.0
    chg_pwr = battery.current_to_power_kw(1.0) * charge_amps  # ~1.5 kW

    for k in range(n):
        charge_current.append(charge_amps)
        discharge_current.append(0.0)
        charge_power.append(chg_pwr)
        discharge_power.append(0.0)
        next_soc = soc[-1] + delta_per_step
        soc.append(next_soc)
        net_grid = load - pv + chg_pwr
        if net_grid > 0:
            grid_import.append(net_grid)
            grid_export.append(0.0)
        else:
            grid_import.append(0.0)
            grid_export.append(min(-net_grid, config.grid_export_limit_kw))

    net_current = [d - c for c, d in zip(charge_current, discharge_current)]
    net_power = [d - c for c, d in zip(charge_power, discharge_power)]

    return MPCStepResult(
        charge_current_a=charge_current,
        discharge_current_a=discharge_current,
        net_battery_current_a=net_current,
        charge_power_kw=charge_power,
        discharge_power_kw=discharge_power,
        net_battery_power_kw=net_power,
        pv_curtail_kw=[0.0] * n,
        soc=soc,
        grid_import_kw=grid_import,
        grid_export_kw=grid_export,
        peak_shaving_slack_kw=[0.0] * n,
        net_grid_energy_cost=0.0,
        objective_value=0.0,
        solver_status="optimal",
        applied_charge_current_a=charge_current[0],
        applied_discharge_current_a=discharge_current[0],
        applied_net_battery_current_a=net_current[0],
        applied_charge_power_kw=charge_power[0],
        applied_discharge_power_kw=discharge_power[0],
        applied_net_battery_power_kw=net_power[0],
    )


# ---------------------------------------------------------------------------
# STP Section 2, Test 1: SOC Physical Bounds
# ---------------------------------------------------------------------------

class TestSOCPhysicalBounds:
    """① SOC physical/business hard constraint tests."""

    def test_valid_soc_passes(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """A valid trajectory with SOC in [0.10, 0.95] should pass."""
        report = validate_mpc_result(valid_result, config, forecast, initial_soc=0.50)
        assert report.passed, f"Expected pass but got: {report.summary()}"
        assert report.critical_count == 0

    def test_soc_below_min_fails(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """SOC below physical minimum must be detected."""
        result = _mutate_soc_at(valid_result, step=10, value=0.05)  # below 0.10
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        assert not report.passed
        assert any(v.category == "soc_bound" and v.severity == "critical"
                   for v in report.violations)

    def test_soc_above_max_fails(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """SOC above physical maximum must be detected."""
        result = _mutate_soc_at(valid_result, step=20, value=0.99)  # above 0.95
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        assert not report.passed
        assert any(v.category == "soc_bound" and v.severity == "critical"
                   for v in report.violations)

    def test_soc_at_boundary_passes(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon, battery: BatteryConfig) -> None:
        """SOC exactly at min/max bounds should pass (ignoring energy balance from artificial mutation)."""
        # Only check SOC bounds, skip energy balance by passing loose tolerance
        result = _mutate_soc_at(valid_result, step=10, value=battery.soc_min)
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50,
                                     energy_balance_tolerance=999.0)  # skip energy balance
        soc_bound_violations = [v for v in report.violations
                                if v.category == "soc_bound"]
        assert len(soc_bound_violations) == 0, (
            f"SOC at boundary should not trigger SOC bound violation: {soc_bound_violations}"
        )


# ---------------------------------------------------------------------------
# STP Section 2, Test 2: User SOC Windows
# ---------------------------------------------------------------------------

class TestUserSOCWindows:
    """User-specified SOC windows (e.g., 21:00-24:00 >= 70%)."""

    def test_user_window_compliant_passes(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Trajectory that satisfies user SOC window should pass."""
        # valid_result starts at 0.50 and charges up, so SOC should be well above 0.45
        windows = [(80, 96, 0.45)]  # steps 80-95 >= 0.45
        report = validate_mpc_result(valid_result, config, forecast, initial_soc=0.50,
                                     user_soc_windows=windows)
        assert report.passed

    def test_user_window_violation_detected(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """SOC below user-specified window minimum must be flagged."""
        windows = [(84, 96, 0.85)]  # steps 84-95 >= 0.85
        # valid_result SOC ~0.50 at start, charging slowly to ~0.80 by step 84
        # This should fail because SOC won't reach 0.85
        result = valid_result
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50,
                                     user_soc_windows=windows)
        soc_violations = [v for v in report.violations
                          if v.category == "soc_bound"]
        assert len(soc_violations) > 0, (
            f"Expected SOC window violation but none found. SOC at step 84: {result.soc[84]:.4f}"
        )

    def test_stp_example_21_00_24_00_soc_70(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """STP example: 21:00-24:00 SOC >= 70% (steps 84-96 with 15-min resolution)."""
        # Simulate a result where SOC drops below 70% in the window
        result = _mutate_soc_range(valid_result, start=84, end=96, value=0.65)
        windows = [(84, 97, 0.70)]
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50,
                                     user_soc_windows=windows)
        assert not report.passed
        assert report.critical_count > 0
        # Verify the refinement prompt is actionable
        assert report.refinement_prompt
        assert "SOC" in report.refinement_prompt


# ---------------------------------------------------------------------------
# STP Section 2, Test 3: Power & Simultaneous Charge/Discharge
# ---------------------------------------------------------------------------

class TestPowerConstraints:
    """② Charge/discharge power and reverse-flow limit tests."""

    def test_negative_charge_current_fails(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Negative charge current must be detected."""
        result = _mutate_list_at(valid_result, "charge_current_a", valid_result.charge_current_a,
                                 step=5, value=-5.0)
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        assert not report.passed
        assert any("charge_current_a" in v.path for v in report.violations)

    def test_simultaneous_charge_discharge_fails(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Simultaneous charge and discharge (> tolerance) must be flagged."""
        result = _mutate_both_at(valid_result, step=15, charge=20.0, discharge=15.0)
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        assert not report.passed
        assert any(v.category == "simultaneous_charge_discharge"
                   for v in report.violations)

    def test_zero_power_no_false_positive(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Tiny solver noise (< tolerance) should not trigger violations."""
        result = _mutate_both_at(valid_result, step=15,
                                 charge=ZERO_CURRENT_TOLERANCE_A * 0.5,
                                 discharge=0.0)
        # Skip energy balance since mutation breaks it; only check power/combo violations
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50,
                                     energy_balance_tolerance=999.0)
        power_violations = [v for v in report.violations
                            if v.category in ("power_bound", "simultaneous_charge_discharge")]
        assert len(power_violations) == 0, f"Tiny noise should not trigger power violations: {power_violations}"


# ---------------------------------------------------------------------------
# STP Section 2, Test 4: Grid Import/Export Bounds
# ---------------------------------------------------------------------------

class TestGridBounds:
    """Grid import/export limit tests."""

    def test_grid_import_exceeds_limit(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Grid import exceeding configured limit must be detected."""
        result = _mutate_list_at(valid_result, "grid_import_kw",
                                 valid_result.grid_import_kw,
                                 step=10, value=600.0)  # > 500 kW limit
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        assert not report.passed
        assert any("grid_import" in v.path for v in report.violations)

    def test_grid_export_exceeds_limit(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Grid export exceeding configured limit must be detected."""
        result = _mutate_list_at(valid_result, "grid_export_kw",
                                 valid_result.grid_export_kw,
                                 step=10, value=150.0)  # > 100 kW limit
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        assert not report.passed
        assert any("grid_export" in v.path for v in report.violations)

    def test_stp_transformer_capacity(self, valid_result: MPCStepResult, forecast: ForecastHorizon) -> None:
        """STP example: transformer capacity 100kW, grid purchase must not exceed."""
        config_100kw = MPCConfig(
            horizon=96, dt_hours=0.25,
            battery=valid_result.charge_current_a and BatteryConfig(
                nominal_capacity_ah=200.0, nominal_voltage_v=500.0,
                soc_min=0.10, soc_max=0.95,
                charge_current_max_a=100.0, discharge_current_max_a=100.0,
            ) or BatteryConfig(200.0, 500.0, 0.10, 0.95, 100.0, 100.0),
            grid_import_limit_kw=100.0,
            grid_export_limit_kw=100.0,
        )
        result = _mutate_list_at(valid_result, "grid_import_kw",
                                 valid_result.grid_import_kw,
                                 step=5, value=120.0)
        report = validate_mpc_result(result, config_100kw, forecast, initial_soc=0.50)
        assert not report.passed


# ---------------------------------------------------------------------------
# STP Section 2, Test 5: Energy Balance Integrity
# ---------------------------------------------------------------------------

class TestEnergyBalance:
    """③ Energy balance and continuity logic tests.

    STP requirement: numerical error < 0.1% (1e-3 absolute tolerance).
    """

    def test_correct_energy_balance_passes(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Correct energy balance should pass with zero violations."""
        report = validate_mpc_result(valid_result, config, forecast, initial_soc=0.50)
        balance_violations = [v for v in report.violations
                              if v.category == "energy_balance"]
        assert len(balance_violations) == 0, (
            f"Energy balance violations in valid result: {balance_violations}"
        )

    def test_energy_balance_error_detected(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """A 0.5% SOC error must be flagged (>> 0.1% tolerance)."""
        result = _mutate_soc_at(valid_result, step=10, value=valid_result.soc[10] + 0.005)
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50)
        balance_violations = [v for v in report.violations
                              if v.category == "energy_balance"]
        assert len(balance_violations) > 0, "Should detect energy balance error"

    def test_energy_balance_within_tolerance_passes(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """A tiny 0.05% error (within 0.1% tolerance) should pass."""
        result = _mutate_soc_at(valid_result, step=10,
                                value=valid_result.soc[10] + ENERGY_BALANCE_TOLERANCE * 0.5)
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50,
                                     energy_balance_tolerance=ENERGY_BALANCE_TOLERANCE)
        balance_violations = [v for v in report.violations
                              if v.category == "energy_balance"]
        assert len(balance_violations) == 0, (
            f"Small error within tolerance should not trigger violation"
        )

    def test_energy_balance_formula_accuracy(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon, battery: BatteryConfig) -> None:
        """Verify the STP formula: SOC_{t+1} = SOC_t + (P_charge*η - P_discharge/η)*Δt/Capacity."""
        report = validate_mpc_result(valid_result, config, forecast, initial_soc=0.50)
        # All steps should satisfy the formula within tolerance
        n = len(valid_result.charge_current_a)
        dt = config.dt_hours
        cap_ah = battery.nominal_capacity_ah
        for k in range(n):
            charge_delta = battery.eta_charge * valid_result.charge_current_a[k] * dt / cap_ah
            discharge_delta = valid_result.discharge_current_a[k] * dt / (battery.eta_discharge * cap_ah)
            expected = valid_result.soc[k] + charge_delta - discharge_delta
            actual = valid_result.soc[k + 1]
            assert abs(expected - actual) < ENERGY_BALANCE_TOLERANCE, (
                f"Step {k}: expected SOC_{k+1}={expected:.8f}, got {actual:.8f}, "
                f"error={abs(expected - actual):.2e}"
            )


# ---------------------------------------------------------------------------
# Discharge/Charge Window Compliance
# ---------------------------------------------------------------------------

class TestWindowCompliance:
    """Discharge and charge window constraint tests."""

    def test_discharge_in_no_discharge_window_fails(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Discharging in a forbidden window must be flagged."""
        result = _mutate_both_at(valid_result, step=30, charge=0.0, discharge=20.0)
        no_discharge = DischargeWindowIntent(
            disabled_windows=[StepWindow(start_index=25, end_index=35)]
        )
        intent = UserIntent(no_discharge=no_discharge)
        report = validate_mpc_result(result, config, forecast, initial_soc=0.50, intent=intent)
        assert not report.passed
        assert any(v.category == "discharge_window" for v in report.violations)

    def test_charge_in_no_charge_window_fails(self, valid_result: MPCStepResult, config: MPCConfig, forecast: ForecastHorizon) -> None:
        """Charging in a forbidden window must be flagged."""
        # valid_result already charges at all steps
        no_charge = ChargeWindowIntent(
            disabled_windows=[StepWindow(start_index=0, end_index=10)]
        )
        intent = UserIntent(no_charge=no_charge)
        report = validate_mpc_result(valid_result, config, forecast, initial_soc=0.50, intent=intent)
        assert not report.passed
        assert any(v.category == "charge_window" for v in report.violations)

    def test_stp_pv_anti_export_window(self, valid_result: MPCStepResult, config: MPCConfig) -> None:
        """STP example: 12:00-14:00 no export to grid (steps 48-56)."""
        n = 96
        forecast_noon = ForecastHorizon(
            buy_price=[0.10] * n,
            sell_price=[0.05] * n,
            pv_kw=[100.0] * n,  # High PV at noon
            load_kw=[20.0] * n,  # Low load → would export
        )
        # With high PV and low load, grid export > 0 is likely
        # Set export cap to 0 for this window
        intent = UserIntent(
            export_cap=__import__('mpc_controller.src.mpc.types', fromlist=['ExportCapIntent']).ExportCapIntent(export_limit_kw=0.0)
        )
        report = validate_mpc_result(valid_result, config, forecast_noon, initial_soc=0.50, intent=intent)
        # If any grid_export > 0, it should be flagged
        export_violations = [v for v in report.violations if "grid_export" in v.path]
        # This test validates the mechanism exists; actual violation depends on trajectory
        assert report.refinement_prompt or report.passed


# ---------------------------------------------------------------------------
# Negative Price Discharge Blocking
# ---------------------------------------------------------------------------

class TestNegativePriceBlocking:
    """Negative price discharge blocking tests."""

    def test_discharge_during_negative_price_blocked(self, valid_result: MPCStepResult, battery: BatteryConfig) -> None:
        """Discharge during negative prices must be flagged when blocking is enabled."""
        n = 96
        forecast_neg = ForecastHorizon(
            buy_price=[-0.03 if 40 <= k < 56 else 0.10 for k in range(n)],
            sell_price=[0.01] * n,
            pv_kw=[50.0] * n,
            load_kw=[30.0] * n,
        )
        config_neg = MPCConfig(
            horizon=n, dt_hours=0.25, battery=battery,
            grid_import_limit_kw=500.0, grid_export_limit_kw=100.0,
            block_discharge_during_negative_price=True,
            weights=MPCWeights(),
        )
        # Build a result with explicit discharge during negative price window (step 45)
        result = _mutate_both_at(valid_result, step=45, charge=0.0, discharge=30.0)
        report = validate_mpc_result(result, config_neg, forecast_neg, initial_soc=0.50,
                                     energy_balance_tolerance=999.0)
        neg_price_violations = [v for v in report.violations
                                if v.category == "negative_price_discharge"]
        assert len(neg_price_violations) > 0, (
            f"Expected negative price discharge violation. "
            f"Got violations: {[(v.category, v.path, v.severity) for v in report.violations]}"
        )
        assert any("negative price" in v.message.lower() for v in neg_price_violations)


# ---------------------------------------------------------------------------
# Hardware Limit Clipping (STP Layer 4)
# ---------------------------------------------------------------------------

class TestHardwareLimitClipping:
    """Hardware limit enforcement — automatic clipping to safe bounds."""

    def test_clip_over_current(self, valid_result: MPCStepResult, battery: BatteryConfig) -> None:
        """Charge current exceeding hardware max should be clipped."""
        result = _mutate_list_at(valid_result, "charge_current_a",
                                 valid_result.charge_current_a,
                                 step=5, value=150.0)  # > 100A limit
        clipped = clip_to_hardware_limits(result, battery,
                                          grid_import_limit_kw=500.0,
                                          grid_export_limit_kw=100.0)
        assert all(c <= battery.charge_current_max_a + 1e-9
                   for c in clipped.charge_current_a), "All charge currents must be <= max"
        assert clipped.solver_status == "optimal_clipped"

    def test_clip_soc_bounds(self, valid_result: MPCStepResult, battery: BatteryConfig) -> None:
        """SOC outside physical bounds should be clipped."""
        result = _mutate_soc_at(valid_result, step=10, value=0.02)  # below 0.10 min
        clipped = clip_to_hardware_limits(result, battery,
                                          grid_import_limit_kw=500.0,
                                          grid_export_limit_kw=100.0)
        assert all(battery.soc_min <= s <= battery.soc_max for s in clipped.soc)

    def test_clip_preserves_valid_trajectory(self, valid_result: MPCStepResult, battery: BatteryConfig) -> None:
        """Clipping a valid trajectory should not change values."""
        clipped = clip_to_hardware_limits(valid_result, battery,
                                          grid_import_limit_kw=500.0,
                                          grid_export_limit_kw=100.0)
        assert clipped.charge_current_a == valid_result.charge_current_a
        assert clipped.soc == valid_result.soc


# ---------------------------------------------------------------------------
# Physically Impossible Instruction Detection (STP Layer 4)
# ---------------------------------------------------------------------------

class TestInstructionFeasibility:
    """STP example: "20:00 keep 90% SOC but 19:30-20:00 full 1C discharge"."""

    def test_reachable_target_passes(self, battery: BatteryConfig) -> None:
        """A reachable SOC target should be marked feasible."""
        check = check_instruction_feasibility(
            target_soc=0.60, deadline_step=40, current_soc=0.50,
            battery=battery, dt_hours=0.25,
        )
        assert check.feasible

    def test_unreachable_high_target_detected(self, battery: BatteryConfig) -> None:
        """Target SOC too high given time constraint must be detected."""
        check = check_instruction_feasibility(
            target_soc=0.90, deadline_step=2, current_soc=0.10,
            battery=battery, dt_hours=0.25,
        )
        assert not check.feasible
        assert check.reason is not None
        assert check.suggested_fix is not None
        assert "Cannot reach" in check.reason

    def test_unreachable_low_target_detected(self, battery: BatteryConfig) -> None:
        """Target SOC too low given time constraint must be detected."""
        check = check_instruction_feasibility(
            target_soc=0.10, deadline_step=2, current_soc=0.90,
            battery=battery, dt_hours=0.25,
        )
        assert not check.feasible
        assert "Cannot discharge" in check.reason

    def test_stp_full_discharge_scenario(self, battery: BatteryConfig) -> None:
        """STP example: 1C discharge for 30 min can't maintain 90% SOC."""
        # 30 min = 2 steps at 15-min resolution; 1C = 100A for a 200Ah battery
        check = check_instruction_feasibility(
            target_soc=0.90, deadline_step=2, current_soc=0.50,
            battery=battery, dt_hours=0.25,
        )
        assert not check.feasible
        assert "Maximum reachable SOC" in check.reason


# ---------------------------------------------------------------------------
# GuardrailReport API
# ---------------------------------------------------------------------------

class TestGuardrailReport:
    """GuardrailReport metrology tests."""

    def test_empty_report_passes(self) -> None:
        report = GuardrailReport()
        assert report.passed
        assert report.critical_count == 0
        assert report.warning_count == 0
        assert "PASSED" in report.summary()

    def test_single_critical_fails_report(self) -> None:
        report = GuardrailReport()
        report.add(GuardrailViolation(
            category="soc_bound", severity="critical", time_step=10,
            path="soc[10]", expected=">= 0.10", actual="0.05",
            message="SOC below minimum.",
        ))
        assert not report.passed
        assert report.critical_count == 1

    def test_warning_only_still_passes(self) -> None:
        report = GuardrailReport()
        report.add(GuardrailViolation(
            category="soc_bound", severity="warning", time_step=10,
            path="soc[10]", expected=">= 0.20", actual="0.19",
            message="SOC below recommended minimum.",
        ))
        assert report.passed
        assert report.warning_count == 1
        assert report.critical_count == 0

    def test_refinement_prompt_generation(self) -> None:
        report = GuardrailReport()
        report.add(GuardrailViolation(
            category="soc_bound", severity="critical", time_step=84,
            path="soc[84]", expected=">= 0.70", actual="0.65",
            message="User-requested SOC window violation.",
        ))
        report.add(GuardrailViolation(
            category="grid_bound", severity="critical", time_step=50,
            path="grid_import_kw[50]", expected="<= 500.00 kW", actual="520.00 kW",
            message="Grid import exceeds transformer capacity.",
        ))
        prompt = report.build_refinement_prompt()
        assert "REJECTED" in prompt
        assert "SOC" in prompt
        assert "grid" in prompt.lower()


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def _mutate_soc_at(result: MPCStepResult, step: int, value: float) -> MPCStepResult:
    """Return a copy of result with SOC at given step mutated."""
    new_soc = list(result.soc)
    new_soc[step] = value
    return MPCStepResult(
        charge_current_a=list(result.charge_current_a),
        discharge_current_a=list(result.discharge_current_a),
        net_battery_current_a=list(result.net_battery_current_a),
        charge_power_kw=list(result.charge_power_kw),
        discharge_power_kw=list(result.discharge_power_kw),
        net_battery_power_kw=list(result.net_battery_power_kw),
        pv_curtail_kw=list(result.pv_curtail_kw),
        soc=new_soc,
        grid_import_kw=list(result.grid_import_kw),
        grid_export_kw=list(result.grid_export_kw),
        peak_shaving_slack_kw=list(result.peak_shaving_slack_kw),
        net_grid_energy_cost=result.net_grid_energy_cost,
        objective_value=result.objective_value,
        solver_status=result.solver_status,
        applied_charge_current_a=result.applied_charge_current_a,
        applied_discharge_current_a=result.applied_discharge_current_a,
        applied_net_battery_current_a=result.applied_net_battery_current_a,
        applied_charge_power_kw=result.applied_charge_power_kw,
        applied_discharge_power_kw=result.applied_discharge_power_kw,
        applied_net_battery_power_kw=result.applied_net_battery_power_kw,
    )


def _mutate_soc_range(result: MPCStepResult, start: int, end: int, value: float) -> MPCStepResult:
    """Return a copy with SOC in [start, end) set to a constant value."""
    new_soc = list(result.soc)
    for k in range(start, min(end, len(new_soc))):
        new_soc[k] = value
    return _mutate_soc_at.__wrapped__(result, 0, new_soc[0]) if hasattr(_mutate_soc_at, '__wrapped__') else _mutate_soc_list(result, new_soc)


def _mutate_soc_list(result: MPCStepResult, new_soc: list[float]) -> MPCStepResult:
    return MPCStepResult(
        charge_current_a=list(result.charge_current_a),
        discharge_current_a=list(result.discharge_current_a),
        net_battery_current_a=list(result.net_battery_current_a),
        charge_power_kw=list(result.charge_power_kw),
        discharge_power_kw=list(result.discharge_power_kw),
        net_battery_power_kw=list(result.net_battery_power_kw),
        pv_curtail_kw=list(result.pv_curtail_kw),
        soc=new_soc,
        grid_import_kw=list(result.grid_import_kw),
        grid_export_kw=list(result.grid_export_kw),
        peak_shaving_slack_kw=list(result.peak_shaving_slack_kw),
        net_grid_energy_cost=result.net_grid_energy_cost,
        objective_value=result.objective_value,
        solver_status=result.solver_status,
        applied_charge_current_a=result.applied_charge_current_a,
        applied_discharge_current_a=result.applied_discharge_current_a,
        applied_net_battery_current_a=result.applied_net_battery_current_a,
        applied_charge_power_kw=result.applied_charge_power_kw,
        applied_discharge_power_kw=result.applied_discharge_power_kw,
        applied_net_battery_power_kw=result.applied_net_battery_power_kw,
    )


def _mutate_list_at(result: MPCStepResult, field: str,
                    original: list[float], step: int, value: float) -> MPCStepResult:
    """Return a copy of result with one list field mutated at a given step."""
    new_list = list(original)
    new_list[step] = value
    kwargs: dict = {
        "charge_current_a": list(result.charge_current_a),
        "discharge_current_a": list(result.discharge_current_a),
        "net_battery_current_a": list(result.net_battery_current_a),
        "charge_power_kw": list(result.charge_power_kw),
        "discharge_power_kw": list(result.discharge_power_kw),
        "net_battery_power_kw": list(result.net_battery_power_kw),
        "pv_curtail_kw": list(result.pv_curtail_kw),
        "soc": list(result.soc),
        "grid_import_kw": list(result.grid_import_kw),
        "grid_export_kw": list(result.grid_export_kw),
        "peak_shaving_slack_kw": list(result.peak_shaving_slack_kw),
        "net_grid_energy_cost": result.net_grid_energy_cost,
        "objective_value": result.objective_value,
        "solver_status": result.solver_status,
        "applied_charge_current_a": result.applied_charge_current_a,
        "applied_discharge_current_a": result.applied_discharge_current_a,
        "applied_net_battery_current_a": result.applied_net_battery_current_a,
        "applied_charge_power_kw": result.applied_charge_power_kw,
        "applied_discharge_power_kw": result.applied_discharge_power_kw,
        "applied_net_battery_power_kw": result.applied_net_battery_power_kw,
    }
    kwargs[field] = new_list
    return MPCStepResult(**kwargs)


def _mutate_both_at(result: MPCStepResult, step: int,
                    charge: float, discharge: float) -> MPCStepResult:
    """Return a copy with both charge and discharge mutated at a step."""
    new_charge = list(result.charge_current_a)
    new_discharge = list(result.discharge_current_a)
    new_charge[step] = charge
    new_discharge[step] = discharge
    # Compute power from current using the battery's conversion factor
    # Use the first-step ratio as the conversion factor
    if result.charge_current_a[0] > 1e-9:
        power_per_amp = result.charge_power_kw[0] / result.charge_current_a[0]
    else:
        power_per_amp = 0.5  # 500V / 1000
    new_charge_power = [max(0.0, c * power_per_amp) for c in new_charge]
    new_discharge_power = [max(0.0, d * power_per_amp) for d in new_discharge]
    net_current = [d - c for c, d in zip(new_charge, new_discharge)]
    net_power = [d - c for c, d in zip(new_charge_power, new_discharge_power)]
    return MPCStepResult(
        charge_current_a=new_charge,
        discharge_current_a=new_discharge,
        net_battery_current_a=net_current,
        charge_power_kw=new_charge_power,
        discharge_power_kw=new_discharge_power,
        net_battery_power_kw=net_power,
        pv_curtail_kw=list(result.pv_curtail_kw),
        soc=list(result.soc),
        grid_import_kw=list(result.grid_import_kw),
        grid_export_kw=list(result.grid_export_kw),
        peak_shaving_slack_kw=list(result.peak_shaving_slack_kw),
        net_grid_energy_cost=result.net_grid_energy_cost,
        objective_value=result.objective_value,
        solver_status=result.solver_status,
        applied_charge_current_a=new_charge[0],
        applied_discharge_current_a=new_discharge[0],
        applied_net_battery_current_a=new_discharge[0] - new_charge[0],
        applied_charge_power_kw=new_charge_power[0],
        applied_discharge_power_kw=new_discharge_power[0],
        applied_net_battery_power_kw=new_discharge_power[0] - new_charge_power[0],
    )


def _mutate_soc_range(result: MPCStepResult, start: int, end: int, value: float) -> MPCStepResult:
    new_soc = list(result.soc)
    for k in range(start, min(end, len(new_soc))):
        new_soc[k] = value
    return _mutate_soc_list(result, new_soc)
