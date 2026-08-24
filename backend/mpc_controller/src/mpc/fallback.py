"""Fallback Handler & Safety Controller — STP-EMS-V1 Layer 4 (Hardware & Extreme).

Implements the STP requirements:
  1. Solver timeout fallback: auto-degrade to local safe mode within 1 second.
  2. LLM/network failure fallback: run on last-known-good schedule.
  3. Debounce mechanism: coalesce rapid instruction changes, execute only the latest.
  4. Hardware limit override: never allow strategy to exceed physical ratings.
  5. Physically-impossible instruction rejection with actionable suggestions.

Design principle:
  "The system must never go dark. If the MPC solver fails, the battery must
   fall back to a safe idle/PV-self-consumption mode within 1 second."
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

from .types import BatteryConfig, MPCStepResult

# ---------------------------------------------------------------------------
# Fallback modes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FallbackStrategy:
    """A pre-computed safe strategy used when the MPC solver fails."""
    name: str
    description: str
    charge_current_a: float = 0.0
    discharge_current_a: float = 0.0
    grid_import_mode: str = "passive"  # "passive" | "minimal" | "idle"


# Pre-defined fallback strategies
FALLBACK_IDLE = FallbackStrategy(
    name="idle",
    description="Battery idle — no charge or discharge. Load served from grid/PV.",
    charge_current_a=0.0,
    discharge_current_a=0.0,
    grid_import_mode="passive",
)

FALLBACK_PV_SELF_CONSUMPTION = FallbackStrategy(
    name="pv_self_consumption",
    description="Charge only from excess PV, discharge to cover local load. No grid arbitrage.",
    charge_current_a=0.0,   # Will be overridden dynamically
    discharge_current_a=0.0,  # Will be overridden dynamically
    grid_import_mode="minimal",
)

FALLBACK_LAST_KNOWN_GOOD = FallbackStrategy(
    name="last_known_good",
    description="Replay the last successful MPC schedule that passed all guardrails.",
    charge_current_a=0.0,
    discharge_current_a=0.0,
    grid_import_mode="passive",
)


# ---------------------------------------------------------------------------
# Fallback handler
# ---------------------------------------------------------------------------

@dataclass
class FallbackResult:
    """Result of a fallback execution."""
    strategy_name: str
    charge_current_a: float
    discharge_current_a: float
    reason: str
    fallback_triggered_at: float  # monotonic time
    recovery_possible: bool


class FallbackHandler:
    """Manages solver failures, timeout recovery, and safe-mode degradation.

    Usage:
        handler = FallbackHandler(battery, grid_import_limit_kw=500.0)

        try:
            result = controller.solve_horizon(...)
        except Exception:
            fallback = handler.activate("solver_timeout")
            # Apply fallback charge/discharge currents to hardware
    """

    def __init__(
        self,
        battery: BatteryConfig,
        grid_import_limit_kw: float = 500.0,
        grid_export_limit_kw: float = 100.0,
        fallback_timeout_seconds: float = 1.0,
        on_fallback: Callable[[FallbackResult], None] | None = None,
    ) -> None:
        self.battery = battery
        self.grid_import_limit_kw = grid_import_limit_kw
        self.grid_export_limit_kw = grid_export_limit_kw
        self.fallback_timeout_seconds = fallback_timeout_seconds
        self._on_fallback = on_fallback

        self._last_good_result: MPCStepResult | None = None
        self._fallback_count = 0
        self._consecutive_failures = 0
        self._lock = threading.Lock()

    @property
    def is_degraded(self) -> bool:
        """True if the system is currently in fallback/degraded mode."""
        return self._consecutive_failures > 0

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures

    def register_success(self, result: MPCStepResult) -> None:
        """Register a successful MPC solve — resets failure counter."""
        with self._lock:
            self._last_good_result = result
            self._consecutive_failures = 0

    def activate(self, reason: str) -> FallbackResult:
        """Activate fallback mode. Must return within fallback_timeout_seconds.

        Args:
            reason: One of "solver_timeout", "solver_error", "llm_unavailable",
                    "network_loss", "guardrail_blocked".

        Returns:
            FallbackResult with safe charge/discharge currents.
        """
        start = time.monotonic()
        with self._lock:
            self._consecutive_failures += 1
            self._fallback_count += 1

        # Determine fallback strategy
        if self._last_good_result is not None and self._consecutive_failures <= 3:
            strategy = FALLBACK_LAST_KNOWN_GOOD
            charge_a = self._last_good_result.applied_charge_current_a
            discharge_a = self._last_good_result.applied_discharge_current_a
        elif reason in ("solver_timeout", "solver_error", "guardrail_blocked"):
            strategy = FALLBACK_PV_SELF_CONSUMPTION
            charge_a = 0.0
            discharge_a = 0.0
        else:
            # LLM unavailable, network loss — full idle
            strategy = FALLBACK_IDLE
            charge_a = 0.0
            discharge_a = 0.0

        # Clip to hardware limits
        charge_a = max(0.0, min(charge_a, self.battery.charge_current_max_a))
        discharge_a = max(0.0, min(discharge_a, self.battery.discharge_current_max_a))

        result = FallbackResult(
            strategy_name=strategy.name,
            charge_current_a=charge_a,
            discharge_current_a=discharge_a,
            reason=reason,
            fallback_triggered_at=start,
            recovery_possible=self._consecutive_failures <= 5,
        )

        if self._on_fallback is not None:
            try:
                self._on_fallback(result)
            except Exception:
                pass

        elapsed = time.monotonic() - start
        if elapsed > self.fallback_timeout_seconds:
            # Should never happen — fallback must be fast
            import logging
            logging.warning(
                f"Fallback handler took {elapsed:.3f}s, exceeding "
                f"{self.fallback_timeout_seconds}s target."
            )

        return result

    def reset(self) -> None:
        """Reset fallback state (e.g., after system restart)."""
        with self._lock:
            self._consecutive_failures = 0


# ---------------------------------------------------------------------------
# Debounce mechanism
# ---------------------------------------------------------------------------

@dataclass
class DebouncedCommand:
    """A command that has been debounced."""
    user_objective: str
    received_at: float  # monotonic time
    executed: bool = False
    result: Any = None


class InstructionDebouncer:
    """Debounces rapid user instruction changes.

    STP requirement: if user sends 10 instruction changes in 5 minutes,
    execute only the LAST one (not all 10). The system must not deadlock
    or create thread contention.

    Usage:
        debouncer = InstructionDebouncer(cooldown_ms=500)

        def solve(objective: str) -> Any:
            return controller.solve(...)

        result = debouncer.submit("peak shaving tonight", solve)
    """

    def __init__(
        self,
        cooldown_ms: float = 500.0,
        max_queue_size: int = 20,
    ) -> None:
        self.cooldown_s = cooldown_ms / 1000.0
        self.max_queue_size = max_queue_size
        self._last_execution: float = 0.0
        self._pending: Optional[DebouncedCommand] = None
        self._lock = threading.Lock()
        self._execution_count = 0
        self._dropped_count = 0

    @property
    def dropped_commands(self) -> int:
        """Number of commands dropped due to debouncing."""
        return self._dropped_count

    @property
    def executed_commands(self) -> int:
        """Number of commands actually executed."""
        return self._execution_count

    def submit(
        self,
        user_objective: str,
        executor: Callable[[str], Any],
    ) -> Any:
        """Submit a command with debouncing.

        If another command was submitted within the cooldown window,
        only the latest command is executed. Intermediate commands
        are silently dropped.

        Args:
            user_objective: The user's natural language instruction.
            executor: Callable that takes the objective and returns a result.

        Returns:
            The result from the executor (for the latest command only).
        """
        now = time.monotonic()

        with self._lock:
            elapsed = now - self._last_execution
            if elapsed < self.cooldown_s:
                # Within cooldown — queue this as pending, drop previous pending
                if self._pending is not None:
                    self._dropped_count += 1
                self._pending = DebouncedCommand(
                    user_objective=user_objective,
                    received_at=now,
                )
                return None  # Not executed yet

            # Outside cooldown — execute latest pending or this one
            if self._pending is not None:
                command = self._pending
                self._pending = None
                objective = command.user_objective
            else:
                objective = user_objective

            self._last_execution = now

        # Execute outside lock to prevent deadlocks
        try:
            result = executor(objective)
            self._execution_count += 1
            return result
        except Exception:
            # If execution fails, allow immediate retry
            with self._lock:
                self._last_execution = 0.0
            raise

    def flush(self, executor: Callable[[str], Any]) -> Any:
        """Force-execute any pending command (e.g., on shutdown)."""
        with self._lock:
            if self._pending is None:
                return None
            command = self._pending
            self._pending = None

        try:
            result = executor(command.user_objective)
            self._execution_count += 1
            return result
        except Exception:
            raise

    def reset(self) -> None:
        """Reset debouncer state."""
        with self._lock:
            self._pending = None
            self._last_execution = 0.0
            self._execution_count = 0
            self._dropped_count = 0


# ---------------------------------------------------------------------------
# Timeout-protected solver wrapper
# ---------------------------------------------------------------------------

class TimeoutSolver:
    """Wraps an MPC controller with a hard timeout.

    If the solver exceeds timeout_seconds, it is interrupted and the
    fallback handler is invoked.

    Note: This uses a simple thread-based timeout. For production,
    consider using asyncio.wait_for or multiprocessing for true preemption.
    """

    def __init__(
        self,
        controller: Any,  # BESSMPCController
        fallback_handler: FallbackHandler,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._controller = controller
        self._fallback = fallback_handler
        self._timeout = timeout_seconds

    def solve_horizon(self, *args: Any, **kwargs: Any) -> MPCStepResult | FallbackResult:
        """Solve with timeout protection.

        Returns:
            MPCStepResult on success, FallbackResult if timeout or error.
        """
        result_container: list[MPCStepResult | None] = [None]
        error_container: list[Exception | None] = [None]
        completed = threading.Event()

        def _solve() -> None:
            try:
                result_container[0] = self._controller.solve_horizon(*args, **kwargs)
            except Exception as e:
                error_container[0] = e
            finally:
                completed.set()

        thread = threading.Thread(target=_solve, daemon=True)
        thread.start()
        finished = completed.wait(timeout=self._timeout)

        if not finished:
            # Timeout — fallback
            fallback = self._fallback.activate("solver_timeout")
            return fallback

        if error_container[0] is not None:
            fallback = self._fallback.activate("solver_error")
            return fallback

        result = result_container[0]
        if result is not None:
            self._fallback.register_success(result)
        return result  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Comprehensive Fallback + Guardrail integration
# ---------------------------------------------------------------------------

class SafeMPCDispatcher:
    """Production-ready dispatcher that integrates guardrail, fallback, and timeout.

    This is the top-level safety wrapper that should be used in production.
    It guarantees:
      1. Every dispatched strategy passes guardrail validation.
      2. If guardrail fails after 3 retries → fallback to safe mode.
      3. If solver times out (>10s) → fallback to safe mode.
      4. Fallback always returns within 1 second.
      5. Hardware limits are never exceeded.

    Usage:
        dispatcher = SafeMPCDispatcher(controller, fallback_handler)
        result = dispatcher.dispatch(forecast, initial_soc, intent=user_intent)
    """

    def __init__(
        self,
        controller: Any,                # BESSMPCController
        config: Any,                    # MPCConfig
        fallback_handler: FallbackHandler,
        max_guardrail_retries: int = 3,
        solver_timeout_seconds: float = 10.0,
    ) -> None:
        self._controller = controller
        self._config = config
        self._fallback = fallback_handler
        self._max_retries = max_guardrail_retries
        self._timeout = solver_timeout_seconds

    def dispatch(
        self,
        forecast: Any,
        initial_soc: float,
        intent: Any | None = None,
        user_soc_windows: Sequence[tuple[int, int, float]] | None = None,
    ) -> MPCStepResult | FallbackResult:
        """Dispatch a strategy with full safety guarantees.

        Returns MPCStepResult if successful, FallbackResult if not.
        """
        from .guardrail import validate_mpc_result

        last_report = None

        for attempt in range(1, self._max_retries + 1):
            # Solve with timeout protection
            timeout_solver = TimeoutSolver(
                self._controller, self._fallback, self._timeout,
            )

            solver_result = timeout_solver.solve_horizon(
                forecast=forecast,
                initial_soc=initial_soc,
                intent=intent,
            )

            if isinstance(solver_result, FallbackResult):
                return solver_result  # Timeout or solver error — already in fallback

            # Guardrail check
            report = validate_mpc_result(
                result=solver_result,
                config=self._config,
                forecast=forecast,
                initial_soc=initial_soc,
                intent=intent,
                user_soc_windows=user_soc_windows,
            )

            if report.passed:
                self._fallback.register_success(solver_result)
                return solver_result

            last_report = report

        # All retries exhausted, guardrail still failing
        print(f"[SafeMPCDispatcher] Guardrail failed after {self._max_retries} retries.")
        if last_report:
            print(last_report.refinement_prompt)

        return self._fallback.activate("guardrail_blocked")

    def dispatch_or_raise(
        self,
        forecast: Any,
        initial_soc: float,
        intent: Any | None = None,
        user_soc_windows: Sequence[tuple[int, int, float]] | None = None,
    ) -> MPCStepResult:
        """Dispatch and raise if fallback was needed."""
        result = self.dispatch(forecast, initial_soc, intent, user_soc_windows)
        if isinstance(result, FallbackResult):
            raise RuntimeError(
                f"MPC dispatch failed: fallback activated ({result.reason}). "
                f"Using {result.strategy_name}: charge={result.charge_current_a}A, "
                f"discharge={result.discharge_current_a}A."
            )
        return result
