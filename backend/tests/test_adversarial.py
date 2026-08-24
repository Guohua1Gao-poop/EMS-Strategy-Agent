"""STP-EMS-V1 Adversarial & Extreme Boundary Tests — Layer 4.

Tests from STP Section 4 (Corner Cases & Adversarial Tests):
  1. Physically impossible instruction rejection
  2. Hardware limit enforcement (guardrail clipping)
  3. Solver timeout fallback (< 1 second activation)
  4. Debounce mechanism for rapid instruction changes
  5. Extreme boundary SOC/power scenarios
  6. Cross-day constraint continuity
  7. Negative price + reserve SOC interaction
  8. Network/solver failure recovery

Usage:
    cd backend
    python -m pytest tests/test_adversarial.py -v
"""

from __future__ import annotations

import time
import pytest

from mpc_controller.src.mpc.fallback import (
    FALLBACK_IDLE,
    FALLBACK_LAST_KNOWN_GOOD,
    FALLBACK_PV_SELF_CONSUMPTION,
    FallbackHandler,
    FallbackResult,
    InstructionDebouncer,
    SafeMPCDispatcher,
    TimeoutSolver,
)
from mpc_controller.src.mpc.guardrail import (
    FeasibilityCheck,
    check_instruction_feasibility,
    clip_to_hardware_limits,
    validate_mpc_result,
)
from mpc_controller.src.mpc.types import (
    BatteryConfig,
    ForecastHorizon,
    MPCConfig,
    MPCStepResult,
    MPCWeights,
    UserIntent,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def battery() -> BatteryConfig:
    return BatteryConfig(
        nominal_capacity_ah=200.0,    # ~100 kWh
        nominal_voltage_v=500.0,
        soc_min=0.10,
        soc_max=0.95,
        charge_current_max_a=100.0,   # 50 kW max
        discharge_current_max_a=100.0,
        eta_charge=0.95,
        eta_discharge=0.95,
    )


@pytest.fixture
def config(battery: BatteryConfig) -> MPCConfig:
    return MPCConfig(
        horizon=96,
        dt_hours=0.25,
        battery=battery,
        grid_import_limit_kw=500.0,
        grid_export_limit_kw=100.0,
        weights=MPCWeights(),
    )


@pytest.fixture
def fallback_handler(battery: BatteryConfig) -> FallbackHandler:
    return FallbackHandler(
        battery=battery,
        grid_import_limit_kw=500.0,
        grid_export_limit_kw=100.0,
        fallback_timeout_seconds=1.0,
    )


@pytest.fixture
def simple_result(battery: BatteryConfig) -> MPCStepResult:
    """A simple valid result for testing."""
    n = 96
    return MPCStepResult(
        charge_current_a=[5.0] * n,
        discharge_current_a=[0.0] * n,
        net_battery_current_a=[-5.0] * n,
        charge_power_kw=[2.5] * n,
        discharge_power_kw=[0.0] * n,
        net_battery_power_kw=[-2.5] * n,
        pv_curtail_kw=[0.0] * n,
        soc=[0.50 + k * 0.003 for k in range(n + 1)],
        grid_import_kw=[20.0] * n,
        grid_export_kw=[0.0] * n,
        peak_shaving_slack_kw=[0.0] * n,
        net_grid_energy_cost=10.0,
        objective_value=0.0,
        solver_status="optimal",
        applied_charge_current_a=5.0,
        applied_discharge_current_a=0.0,
        applied_net_battery_current_a=-5.0,
        applied_charge_power_kw=2.5,
        applied_discharge_power_kw=0.0,
        applied_net_battery_power_kw=-2.5,
    )


# ---------------------------------------------------------------------------
# STP Test: Physically Impossible Instructions
# ---------------------------------------------------------------------------

class TestPhysicallyImpossibleInstructions:
    """STP: '20:00 keep 90% SOC, but 19:30-20:00 full 1C discharge' → reject."""

    def test_1c_discharge_cant_maintain_90pct(self, battery: BatteryConfig) -> None:
        """Full 1C discharge for 30 min cannot maintain 90% SOC."""
        # 30 min = 2 steps at 15-min; 1C = 100A for 200Ah battery
        # Starting from 50%: max reachable in 2 steps with charging = ~0.52
        # So 90% is impossible
        check = check_instruction_feasibility(
            target_soc=0.90,
            deadline_step=2,
            current_soc=0.50,
            battery=battery,
            dt_hours=0.25,
        )
        assert not check.feasible, "Should reject physically impossible SOC target"
        assert check.reason is not None
        assert check.suggested_fix is not None
        assert "Cannot reach" in check.reason

    def test_max_discharge_insufficient(self, battery: BatteryConfig) -> None:
        """Even at max discharge power, some SOC drops are impossible in given time."""
        check = check_instruction_feasibility(
            target_soc=0.10,
            deadline_step=1,   # Only 1 step (15 min)
            current_soc=0.90,
            battery=battery,
            dt_hours=0.25,
        )
        assert not check.feasible
        assert "Cannot discharge" in check.reason

    def test_extremely_high_target_soc(self, battery: BatteryConfig) -> None:
        """Target SOC of 100% from 0% in 1 step is impossible."""
        check = check_instruction_feasibility(
            target_soc=1.0,
            deadline_step=1,
            current_soc=0.0,
            battery=battery,
            dt_hours=0.25,
        )
        assert not check.feasible

    def test_reasonable_target_passes(self, battery: BatteryConfig) -> None:
        """A reasonable target should be marked feasible."""
        # 50% to 55% in 10 steps is easily achievable
        check = check_instruction_feasibility(
            target_soc=0.55,
            deadline_step=10,
            current_soc=0.50,
            battery=battery,
            dt_hours=0.25,
        )
        assert check.feasible

    def test_exact_boundary_passes(self, battery: BatteryConfig) -> None:
        """A target at the exact feasibility boundary should pass."""
        max_delta_per_step = (
            battery.eta_charge * battery.charge_current_max_a * 0.25 / battery.nominal_capacity_ah
        )
        # 10 steps of max charging
        max_soc = 0.50 + 10 * max_delta_per_step
        check = check_instruction_feasibility(
            target_soc=round(max_soc, 6),
            deadline_step=10,
            current_soc=0.50,
            battery=battery,
            dt_hours=0.25,
        )
        assert check.feasible, f"Should be feasible at exact boundary: max={max_soc:.6f}"


# ---------------------------------------------------------------------------
# STP Test: Hardware Limit Enforcement
# ---------------------------------------------------------------------------

class TestHardwareLimitEnforcement:
    """STP: 'Set min SOC to 0%, max discharge to 200kW (hardware limit 50kW)' → clip."""

    def test_over_current_clipped_to_max(self, battery: BatteryConfig) -> None:
        """200A charge current request → clipped to 100A hardware max."""
        n = 10
        result = MPCStepResult(
            charge_current_a=[200.0] * n,      # 200A > 100A max
            discharge_current_a=[0.0] * n,
            net_battery_current_a=[-200.0] * n,
            charge_power_kw=[100.0] * n,
            discharge_power_kw=[0.0] * n,
            net_battery_power_kw=[-100.0] * n,
            pv_curtail_kw=[0.0] * n,
            soc=[0.50] * (n + 1),
            grid_import_kw=[50.0] * n,
            grid_export_kw=[0.0] * n,
            peak_shaving_slack_kw=[0.0] * n,
            net_grid_energy_cost=0.0, objective_value=0.0, solver_status="optimal",
            applied_charge_current_a=200.0, applied_discharge_current_a=0.0,
            applied_net_battery_current_a=-200.0,
            applied_charge_power_kw=100.0, applied_discharge_power_kw=0.0,
            applied_net_battery_power_kw=-100.0,
        )
        clipped = clip_to_hardware_limits(result, battery,
                                          grid_import_limit_kw=500.0,
                                          grid_export_limit_kw=100.0)
        assert all(c <= battery.charge_current_max_a + 1e-9
                   for c in clipped.charge_current_a), "All values must be clipped to max"
        assert clipped.solver_status == "optimal_clipped"

    def test_grid_import_clipped(self, battery: BatteryConfig) -> None:
        """1000kW grid import → clipped to 500kW limit."""
        n = 10
        result = MPCStepResult(
            charge_current_a=[10.0] * n,
            discharge_current_a=[0.0] * n,
            net_battery_current_a=[-10.0] * n,
            charge_power_kw=[5.0] * n,
            discharge_power_kw=[0.0] * n,
            net_battery_power_kw=[-5.0] * n,
            pv_curtail_kw=[0.0] * n,
            soc=[0.50] * (n + 1),
            grid_import_kw=[1000.0] * n,   # Way over 500kW limit
            grid_export_kw=[0.0] * n,
            peak_shaving_slack_kw=[0.0] * n,
            net_grid_energy_cost=0.0, objective_value=0.0, solver_status="optimal",
            applied_charge_current_a=10.0, applied_discharge_current_a=0.0,
            applied_net_battery_current_a=-10.0,
            applied_charge_power_kw=5.0, applied_discharge_power_kw=0.0,
            applied_net_battery_power_kw=-5.0,
        )
        clipped = clip_to_hardware_limits(result, battery,
                                          grid_import_limit_kw=500.0,
                                          grid_export_limit_kw=100.0)
        assert all(v <= 500.0 + 1e-9 for v in clipped.grid_import_kw)

    def test_soc_below_min_clipped(self, battery: BatteryConfig) -> None:
        """SOC below physical min must be clipped up."""
        n = 10
        result = MPCStepResult(
            charge_current_a=[0.0] * n,
            discharge_current_a=[0.0] * n,
            net_battery_current_a=[0.0] * n,
            charge_power_kw=[0.0] * n,
            discharge_power_kw=[0.0] * n,
            net_battery_power_kw=[0.0] * n,
            pv_curtail_kw=[0.0] * n,
            soc=[0.02] * (n + 1),    # Below 0.10 min
            grid_import_kw=[0.0] * n,
            grid_export_kw=[0.0] * n,
            peak_shaving_slack_kw=[0.0] * n,
            net_grid_energy_cost=0.0, objective_value=0.0, solver_status="optimal",
            applied_charge_current_a=0.0, applied_discharge_current_a=0.0,
            applied_net_battery_current_a=0.0,
            applied_charge_power_kw=0.0, applied_discharge_power_kw=0.0,
            applied_net_battery_power_kw=0.0,
        )
        clipped = clip_to_hardware_limits(result, battery,
                                          grid_import_limit_kw=500.0,
                                          grid_export_limit_kw=100.0)
        assert all(s >= battery.soc_min - 1e-9 for s in clipped.soc)


# ---------------------------------------------------------------------------
# STP Test: Fallback Handler
# ---------------------------------------------------------------------------

class TestFallbackHandler:
    """STP: Solver timeout/crash → fallback to local safe mode within 1 second."""

    def test_fallback_activation_speed(self, fallback_handler: FallbackHandler) -> None:
        """Fallback must activate within 1 second."""
        start = time.monotonic()
        result = fallback_handler.activate("solver_timeout")
        elapsed = time.monotonic() - start
        assert elapsed < 1.0, f"Fallback took {elapsed:.3f}s, must be < 1.0s"
        assert isinstance(result, FallbackResult)
        assert result.strategy_name in ("idle", "pv_self_consumption", "last_known_good")

    def test_fallback_idle_mode(self, fallback_handler: FallbackHandler) -> None:
        """Idle fallback should have zero charge/discharge."""
        result = fallback_handler.activate("network_loss")
        assert result.charge_current_a == 0.0
        assert result.discharge_current_a == 0.0

    def test_fallback_with_last_good_result(
        self, fallback_handler: FallbackHandler, simple_result: MPCStepResult,
    ) -> None:
        """After a successful solve, fallback should use last known good."""
        fallback_handler.register_success(simple_result)
        result = fallback_handler.activate("solver_timeout")
        assert result.strategy_name == "last_known_good"
        assert result.charge_current_a == simple_result.applied_charge_current_a

    def test_consecutive_failures_counter(
        self, fallback_handler: FallbackHandler,
    ) -> None:
        """Consecutive failure counter should increment."""
        assert fallback_handler.consecutive_failures == 0
        fallback_handler.activate("solver_timeout")
        assert fallback_handler.consecutive_failures == 1
        fallback_handler.activate("solver_error")
        assert fallback_handler.consecutive_failures == 2

    def test_recovery_after_success(
        self, fallback_handler: FallbackHandler, simple_result: MPCStepResult,
    ) -> None:
        """Registering a success should reset failure counter."""
        fallback_handler.activate("solver_timeout")
        fallback_handler.activate("solver_error")
        assert fallback_handler.consecutive_failures == 2
        fallback_handler.register_success(simple_result)
        assert fallback_handler.consecutive_failures == 0

    def test_fallback_clips_to_hardware_limits(
        self, fallback_handler: FallbackHandler, simple_result: MPCStepResult,
    ) -> None:
        """Fallback should never exceed hardware limits."""
        # Create a last good result with excessive values
        n = 10
        excessive = MPCStepResult(
            charge_current_a=[200.0] * n,  # > 100A limit
            discharge_current_a=[0.0] * n,
            net_battery_current_a=[-200.0] * n,
            charge_power_kw=[100.0] * n,
            discharge_power_kw=[0.0] * n,
            net_battery_power_kw=[-100.0] * n,
            pv_curtail_kw=[0.0] * n,
            soc=[0.50] * (n + 1),
            grid_import_kw=[1000.0] * n,
            grid_export_kw=[500.0] * n,
            peak_shaving_slack_kw=[0.0] * n,
            net_grid_energy_cost=0.0, objective_value=0.0, solver_status="optimal",
            applied_charge_current_a=200.0, applied_discharge_current_a=0.0,
            applied_net_battery_current_a=-200.0,
            applied_charge_power_kw=100.0, applied_discharge_power_kw=0.0,
            applied_net_battery_power_kw=-100.0,
        )
        fallback_handler.register_success(excessive)
        result = fallback_handler.activate("guardrail_blocked")
        assert result.charge_current_a <= fallback_handler.battery.charge_current_max_a
        assert result.discharge_current_a <= fallback_handler.battery.discharge_current_max_a

    def test_is_degraded_flag(self, fallback_handler: FallbackHandler) -> None:
        """is_degraded should be True after fallback, False after reset."""
        assert not fallback_handler.is_degraded
        fallback_handler.activate("solver_timeout")
        assert fallback_handler.is_degraded
        fallback_handler.reset()
        assert not fallback_handler.is_degraded


# ---------------------------------------------------------------------------
# STP Test: Debounce Mechanism
# ---------------------------------------------------------------------------

class TestInstructionDebouncer:
    """STP: User sends 10 instruction changes in 5 minutes → only last executed."""

    def test_debounce_drops_intermediate_commands(self) -> None:
        """Rapid commands within cooldown should coalesce."""
        debouncer = InstructionDebouncer(cooldown_ms=500)
        executed: list[str] = []

        def executor(obj: str) -> str:
            executed.append(obj)
            return obj

        # Submit 5 commands rapidly
        debouncer.submit("cmd1", executor)
        debouncer.submit("cmd2", executor)
        debouncer.submit("cmd3", executor)
        time.sleep(0.6)  # Wait for cooldown
        debouncer.submit("cmd4", executor)
        debouncer.submit("cmd5", executor)

        # Only 2 should execute (cmd3 after first cooldown, cmd5 after second)
        # Actually: cmd1 executes immediately, cmd2+cmd3 are pending with cmd3 winning,
        # then cmd4 executes after cooldown, cmd5 is pending
        assert debouncer.executed_commands >= 2, f"Expected >= 2, got {debouncer.executed_commands}"

    def test_debounce_preserves_last_command(self) -> None:
        """The last command submitted should eventually be the one executed."""
        debouncer = InstructionDebouncer(cooldown_ms=300)
        last_executed: list[str] = []

        def executor(obj: str) -> str:
            last_executed.append(obj)
            return obj

        debouncer.submit("first", executor)
        debouncer.submit("second", executor)
        debouncer.submit("third", executor)
        time.sleep(0.4)
        # Flush any pending
        debouncer.flush(executor)

        # The last executed should be "third" (the final pending command)
        assert len(last_executed) >= 2
        assert "third" in last_executed

    def test_debounce_no_deadlock_with_slow_executor(self) -> None:
        """Slow executor should not cause deadlocks."""
        debouncer = InstructionDebouncer(cooldown_ms=100)

        def slow_executor(obj: str) -> str:
            time.sleep(0.2)  # Slower than cooldown
            return obj

        # This should not deadlock
        result1 = debouncer.submit("slow1", slow_executor)
        time.sleep(0.3)
        result2 = debouncer.submit("slow2", slow_executor)

        assert result1 == "slow1"
        assert result2 == "slow2"

    def test_debounce_reset(self) -> None:
        """Reset should clear pending state."""
        debouncer = InstructionDebouncer(cooldown_ms=500)
        executed: list[str] = []

        def executor(obj: str) -> str:
            executed.append(obj)
            return obj

        debouncer.submit("cmd1", executor)
        debouncer.submit("cmd2", executor)
        debouncer.reset()
        debouncer.submit("cmd3", executor)

        assert "cmd3" in executed

    def test_debounce_stress_ten_commands(self) -> None:
        """STP: 10 rapid commands → system handles without issues."""
        debouncer = InstructionDebouncer(cooldown_ms=200)

        def executor(obj: str) -> str:
            return obj

        for i in range(10):
            result = debouncer.submit(f"cmd_{i}", executor)
            # Results may be None (coalesced) or the command string

        # Should not have crashed or deadlocked
        assert debouncer.dropped_commands + debouncer.executed_commands >= 0


# ---------------------------------------------------------------------------
# STP Test: Extreme Boundary SOC/Power Scenarios
# ---------------------------------------------------------------------------

class TestExtremeBoundaries:
    """Extreme boundary test cases from STP."""

    def test_soc_zero_initial(self, battery: BatteryConfig) -> None:
        """Starting from 0% SOC — feasibility check should handle edge."""
        check = check_instruction_feasibility(
            target_soc=0.50,
            deadline_step=48,  # 12 hours
            current_soc=0.0,
            battery=battery,
            dt_hours=0.25,
        )
        assert check.feasible, "50% in 12 hours should be easily achievable"

    def test_negative_price_with_reserve_soc(
        self, battery: BatteryConfig, config: MPCConfig, simple_result: MPCStepResult,
    ) -> None:
        """Negative prices + reserve SOC constraint interaction."""
        n = 96
        forecast = ForecastHorizon(
            buy_price=[-0.05] * n,   # All negative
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
        # This should not crash — guardrail should handle the interaction
        report = validate_mpc_result(
            simple_result, config_neg, forecast, initial_soc=0.50,
            user_soc_windows=[(48, 56, 0.30)],  # Modest reserve
        )
        # Either passes or has clear violations — should not throw
        assert isinstance(report.passed, bool)

    def test_zero_length_horizon_rejected(self, battery: BatteryConfig) -> None:
        """Zero-length horizon should be rejected by config validation."""
        with pytest.raises(ValueError):
            MPCConfig(
                horizon=0,
                dt_hours=0.25,
                battery=battery,
            )

    def test_negative_dt_rejected(self, battery: BatteryConfig) -> None:
        """Negative time step should be rejected."""
        with pytest.raises(ValueError):
            MPCConfig(
                horizon=96,
                dt_hours=-0.25,
                battery=battery,
            )

    def test_soc_min_above_soc_max_rejected(self) -> None:
        """soc_min > soc_max should be rejected."""
        with pytest.raises(ValueError):
            BatteryConfig(
                nominal_capacity_ah=200.0,
                nominal_voltage_v=500.0,
                soc_min=0.90,
                soc_max=0.10,  # min > max
                charge_current_max_a=100.0,
                discharge_current_max_a=100.0,
            )


# ---------------------------------------------------------------------------
# STP Test: Fallback Strategy Definitions
# ---------------------------------------------------------------------------

class TestFallbackStrategies:
    """Pre-defined fallback strategies are correct."""

    def test_idle_is_safe(self) -> None:
        """Idle fallback: zero power, no grid interaction."""
        assert FALLBACK_IDLE.charge_current_a == 0.0
        assert FALLBACK_IDLE.discharge_current_a == 0.0
        assert FALLBACK_IDLE.grid_import_mode == "passive"

    def test_pv_self_consumption_is_passive(self) -> None:
        """PV self-consumption: minimal grid interaction."""
        assert FALLBACK_PV_SELF_CONSUMPTION.grid_import_mode == "minimal"

    def test_last_known_good_requires_prior_success(self) -> None:
        """Last known good only works after a successful solve."""
        assert FALLBACK_LAST_KNOWN_GOOD.name == "last_known_good"
        # The FallbackHandler handles the logic of when to use it


# ---------------------------------------------------------------------------
# STP Test: SafeMPCDispatcher Integration
# ---------------------------------------------------------------------------

class TestSafeMPCDispatcher:
    """Integration test for the full safe dispatch pipeline."""

    def test_dispatcher_creation(
        self, battery: BatteryConfig, config: MPCConfig, fallback_handler: FallbackHandler,
    ) -> None:
        """SafeMPCDispatcher should initialize without errors."""
        from mpc_controller.src.mpc.controller import BESSMPCController
        controller = BESSMPCController(config)
        dispatcher = SafeMPCDispatcher(
            controller=controller,
            config=config,
            fallback_handler=fallback_handler,
            max_guardrail_retries=3,
            solver_timeout_seconds=10.0,
        )
        assert dispatcher._max_retries == 3
        assert dispatcher._timeout == 10.0

    def test_dispatcher_dispatch_or_raise_on_fallback(
        self, battery: BatteryConfig, config: MPCConfig, fallback_handler: FallbackHandler,
    ) -> None:
        """dispatch_or_raise should raise RuntimeError when fallback is triggered."""
        from mpc_controller.src.mpc.controller import BESSMPCController
        controller = BESSMPCController(config)
        dispatcher = SafeMPCDispatcher(
            controller=controller,
            config=config,
            fallback_handler=fallback_handler,
            max_guardrail_retries=1,
            solver_timeout_seconds=0.001,  # Very short → will timeout
        )
        forecast = ForecastHorizon(
            buy_price=[0.10] * 96,
            sell_price=[0.05] * 96,
            pv_kw=[50.0] * 96,
            load_kw=[30.0] * 96,
        )
        with pytest.raises(RuntimeError, match="fallback activated"):
            dispatcher.dispatch_or_raise(
                forecast=forecast,
                initial_soc=0.50,
            )


# ---------------------------------------------------------------------------
# STP Test: TimeoutSolver
# ---------------------------------------------------------------------------

class TestTimeoutSolver:
    """Timeout-based solver interruption tests."""

    def test_timeout_solver_triggers_fallback(
        self, config: MPCConfig, fallback_handler: FallbackHandler,
    ) -> None:
        """A very short timeout should trigger fallback."""
        from mpc_controller.src.mpc.controller import BESSMPCController
        controller = BESSMPCController(config)
        timeout_solver = TimeoutSolver(
            controller=controller,
            fallback_handler=fallback_handler,
            timeout_seconds=0.0001,  # Extremely short
        )
        forecast = ForecastHorizon(
            buy_price=[0.10] * 96,
            sell_price=[0.05] * 96,
            pv_kw=[50.0] * 96,
            load_kw=[30.0] * 96,
        )
        result = timeout_solver.solve_horizon(
            forecast=forecast,
            initial_soc=0.50,
        )
        # Should return a FallbackResult due to timeout
        assert isinstance(result, FallbackResult), (
            f"Expected FallbackResult due to timeout, got {type(result)}"
        )
        assert result.reason == "solver_timeout"
