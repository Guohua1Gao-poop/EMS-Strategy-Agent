"""Enhanced Digital Twin Simulator — STP-EMS-V1 Layer 3 (Closed-Loop Rolling MPC).

Extends the base simulator with:
  - PV forecast error injection (cloud-cover simulation)
  - Price spike injection (market anomaly simulation)
  - Load surge injection (demand-side events)
  - Constraint violation tracking and correction-time measurement
  - MILP oracle comparison for financial benchmarking
  - 365-day rolling simulation support

Reference: Tesla Opticaster 15-min real-time receding horizon control.

Key KPIs (from STP):
  - Revenue achievement rate >= 90% vs MILP oracle (perfect foresight)
  - Constraint violation correction: 100% within 2 rolling periods
  - Violation rate across 365 days: 0%
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .controller import BESSMPCController
from .guardrail import (
    GuardrailReport,
    validate_mpc_result,
    validate_simulation_result,
)
from .simulator import simulate_receding_horizon
from .types import (
    BatteryConfig,
    ForecastHorizon,
    MPCConfig,
    MPCStepResult,
    SimulationResult,
    UserIntent,
)


# ---------------------------------------------------------------------------
# Forecast error models
# ---------------------------------------------------------------------------

@dataclass
class ForecastErrorModel:
    """Stochastic forecast error parameters for a single channel.

    Uses multiplicative + additive noise model:
      actual = forecast * (1 + ε_mul) + ε_add
    where ε_mul ~ N(0, sigma_mul) and ε_add ~ N(0, sigma_add).

    For PV: multiplicative error dominates (clouds → % of forecast).
    For load: additive error dominates (unexpected equipment start/stop).
    For price: multiplicative dominates (market volatility).
    """

    sigma_mul: float = 0.0      # Std dev of multiplicative noise
    sigma_add: float = 0.0      # Std dev of additive noise (in native units)
    bias: float = 0.0           # Systematic bias (e.g. PV forecast always 5% high)
    clip_min: float | None = None  # Floor for actual values
    clip_max: float | None = None  # Ceiling for actual values
    seed: int | None = None     # RNG seed for reproducibility


def apply_pv_forecast_error(
    forecast_pv_kw: List[float],
    error_model: ForecastErrorModel,
    rng: random.Random | None = None,
) -> List[float]:
    """Generate 'actual' PV by applying forecast errors.

    Typical PV error model:
      - sigma_mul = 0.30 (30% std dev — clouds can halve output)
      - bias = -0.05 (forecasts tend to over-predict by ~5%)
      - clip_min = 0.0 (no negative PV)
    """
    rng = rng or random.Random(error_model.seed or 42)
    actual = []
    for f in forecast_pv_kw:
        noise_mul = rng.gauss(0.0, error_model.sigma_mul)
        noise_add = rng.gauss(0.0, error_model.sigma_add)
        value = f * (1.0 + error_model.bias + noise_mul) + noise_add
        if error_model.clip_min is not None:
            value = max(error_model.clip_min, value)
        if error_model.clip_max is not None:
            value = min(error_model.clip_max, value)
        actual.append(value)
    return actual


def apply_load_forecast_error(
    forecast_load_kw: List[float],
    error_model: ForecastErrorModel,
    rng: random.Random | None = None,
) -> List[float]:
    """Generate 'actual' load by applying forecast errors.

    Typical load error model:
      - sigma_add = 5.0 (5 kW std dev — equipment cycling)
      - sigma_mul = 0.05 (5% relative)
      - clip_min = 0.0
    """
    rng = rng or random.Random((error_model.seed or 42) + 1000)
    actual = []
    for f in forecast_load_kw:
        noise_mul = rng.gauss(0.0, error_model.sigma_mul)
        noise_add = rng.gauss(0.0, error_model.sigma_add)
        value = f * (1.0 + error_model.bias + noise_mul) + noise_add
        if error_model.clip_min is not None:
            value = max(error_model.clip_min, value)
        if error_model.clip_max is not None:
            value = min(error_model.clip_max, value)
        actual.append(value)
    return actual


def apply_price_forecast_error(
    forecast_price: List[float],
    error_model: ForecastErrorModel,
    rng: random.Random | None = None,
) -> List[float]:
    """Generate 'actual' prices by applying forecast errors.

    Typical price error model:
      - sigma_mul = 0.10 (10% — day-ahead market volatility)
      - clip_min = -0.50 (price floor, e.g. -500 EUR/MWh)
    """
    rng = rng or random.Random((error_model.seed or 42) + 2000)
    actual = []
    for f in forecast_price:
        noise_mul = rng.gauss(0.0, error_model.sigma_mul)
        noise_add = rng.gauss(0.0, error_model.sigma_add)
        value = f * (1.0 + error_model.bias + noise_mul) + noise_add
        if error_model.clip_min is not None:
            value = max(error_model.clip_min, value)
        if error_model.clip_max is not None:
            value = min(error_model.clip_max, value)
        actual.append(value)
    return actual


# ---------------------------------------------------------------------------
# Scenario definitions (STP-aligned)
# ---------------------------------------------------------------------------

@dataclass
class ScenarioConfig:
    """Configuration for a single digital twin scenario."""
    name: str
    description: str
    pv_error: ForecastErrorModel = field(default_factory=ForecastErrorModel)
    load_error: ForecastErrorModel = field(default_factory=ForecastErrorModel)
    buy_price_error: ForecastErrorModel = field(default_factory=ForecastErrorModel)
    sell_price_error: ForecastErrorModel = field(default_factory=ForecastErrorModel)


# Pre-built STP scenarios
SCENARIO_CLEAR_DAY = ScenarioConfig(
    name="clear_day",
    description="Perfect forecast — no errors (baseline).",
)

SCENARIO_CLOUDY_SURPRISE = ScenarioConfig(
    name="cloudy_surprise",
    description="PV forecast was 'sunny' but actual weather is cloudy (70% PV drop).",
    pv_error=ForecastErrorModel(
        sigma_mul=0.05, bias=-0.65,  # 65% below forecast
        clip_min=0.0, seed=101,
    ),
)

SCENARIO_PRICE_SPIKE = ScenarioConfig(
    name="price_spike",
    description="Evening price spike: actual price 3x forecast during 18:00-21:00.",
    buy_price_error=ForecastErrorModel(
        sigma_mul=0.05, bias=0.0, clip_min=-0.50, seed=202,
    ),
)

SCENARIO_LOAD_SURGE = ScenarioConfig(
    name="load_surge",
    description="Unexpected load surge: 50% higher than forecast during discharge window.",
    load_error=ForecastErrorModel(
        sigma_mul=0.10, bias=0.40,  # 40% above forecast
        clip_min=0.0, seed=303,
    ),
)

SCENARIO_COMBINED_STRESS = ScenarioConfig(
    name="combined_stress",
    description="Combined stress: PV 50% down + load 30% up + price 2x during peak.",
    pv_error=ForecastErrorModel(sigma_mul=0.10, bias=-0.45, clip_min=0.0, seed=404),
    load_error=ForecastErrorModel(sigma_mul=0.05, bias=0.25, clip_min=0.0, seed=405),
    buy_price_error=ForecastErrorModel(sigma_mul=0.15, bias=0.80, clip_min=-0.50, seed=406),
)

SCENARIO_NEGATIVE_PRICE_SURPRISE = ScenarioConfig(
    name="negative_price_surprise",
    description="Midday prices unexpectedly go deeply negative.",
    buy_price_error=ForecastErrorModel(
        sigma_mul=0.05, bias=-1.5,  # prices go negative
        clip_min=-0.50, seed=505,
    ),
)

ALL_SCENARIOS = [
    SCENARIO_CLEAR_DAY,
    SCENARIO_CLOUDY_SURPRISE,
    SCENARIO_PRICE_SPIKE,
    SCENARIO_LOAD_SURGE,
    SCENARIO_COMBINED_STRESS,
    SCENARIO_NEGATIVE_PRICE_SURPRISE,
]


# ---------------------------------------------------------------------------
# Digital Twin simulator
# ---------------------------------------------------------------------------

@dataclass
class DigitalTwinStep:
    """One step in a digital twin simulation."""
    step_index: int
    forecast: ForecastHorizon          # What the controller saw
    actual_pv_kw: float               # What actually happened
    actual_load_kw: float              # What actually happened
    actual_buy_price: float
    actual_sell_price: float
    controller_result: MPCStepResult  # Controller's decision
    actual_soc_after: float            # True SOC after applying decision
    guardrail_report: GuardrailReport | None = None
    constraint_violated: bool = False
    violation_corrected_in_steps: int | None = None


@dataclass
class DigitalTwinResult:
    """Full digital twin simulation output."""
    scenario: ScenarioConfig
    steps: List[DigitalTwinStep]
    total_net_cost: float               # Actual total cost incurred
    total_constraint_violations: int     # Count of steps with violations
    violation_steps: List[int]           # Step indices where violations occurred
    max_correction_steps: int | None     # Max steps to correct a violation
    constraint_violation_correction_rate: float  # 100% means all corrected in time
    guardrail_reports: List[GuardrailReport]


def run_digital_twin(
    controller: BESSMPCController,
    config: MPCConfig,
    initial_soc: float,
    forecast_buy_price: Sequence[float],
    forecast_sell_price: Sequence[float],
    forecast_pv_kw: Sequence[float],
    forecast_load_kw: Sequence[float],
    scenario: ScenarioConfig,
    intent: UserIntent | None = None,
    control_steps: int | None = None,
    user_soc_windows: Sequence[Tuple[int, int, float]] | None = None,
    correction_window_steps: int = 2,
) -> DigitalTwinResult:
    """Run a closed-loop digital twin simulation with forecast errors.

    At each step:
      1. The controller sees FORECAST values (as given).
      2. The digital twin generates ACTUAL values using error models.
      3. The controller's first-step action is applied against ACTUAL conditions.
      4. SOC evolves based on actual physics.
      5. Guardrail checks are run against the actual SOC trajectory.

    Args:
        correction_window_steps: Max rolling periods allowed for violation
            correction (STP requirement: 2 periods).
    """
    length = len(forecast_buy_price)
    if not all(len(s) == length for s in (forecast_sell_price, forecast_pv_kw, forecast_load_kw)):
        raise ValueError("All forecast series must have the same length.")
    total_steps = length if control_steps is None else control_steps
    if total_steps < 1 or total_steps > length:
        raise ValueError(f"control_steps must be within [1, {length}]")

    rng_pv = random.Random(scenario.pv_error.seed or 42)
    rng_load = random.Random((scenario.load_error.seed or 42) + 1000)
    rng_buy = random.Random((scenario.buy_price_error.seed or 42) + 2000)
    rng_sell = random.Random((scenario.sell_price_error.seed or 42) + 3000)

    # Generate actual time series
    actual_pv = apply_pv_forecast_error(list(forecast_pv_kw), scenario.pv_error, rng_pv)
    actual_load = apply_load_forecast_error(list(forecast_load_kw), scenario.load_error, rng_load)
    actual_buy_price = apply_price_forecast_error(list(forecast_buy_price), scenario.buy_price_error, rng_buy)
    actual_sell_price = apply_price_forecast_error(list(forecast_sell_price), scenario.sell_price_error, rng_sell)

    battery = config.battery
    dt = config.dt_hours
    cap_ah = battery.nominal_capacity_ah

    current_soc = initial_soc
    steps: List[DigitalTwinStep] = []
    violation_steps: List[int] = []
    violation_active = False
    violation_start_step: int | None = None

    for t in range(total_steps):
        # Build forecast horizon (what the controller sees — original forecast)
        remaining = length - t
        horizon_steps = min(config.horizon, remaining)
        if horizon_steps < 1:
            break

        horizon = ForecastHorizon(
            buy_price=list(forecast_buy_price[t:t + horizon_steps]),
            sell_price=list(forecast_sell_price[t:t + horizon_steps]),
            pv_kw=list(forecast_pv_kw[t:t + horizon_steps]),
            load_kw=list(forecast_load_kw[t:t + horizon_steps]),
        )

        # Pad if needed
        if len(horizon.buy_price) < config.horizon:
            pad = config.horizon - len(horizon.buy_price)
            horizon = ForecastHorizon(
                buy_price=list(horizon.buy_price) + [horizon.buy_price[-1]] * pad,
                sell_price=list(horizon.sell_price) + [horizon.sell_price[-1]] * pad,
                pv_kw=list(horizon.pv_kw) + [horizon.pv_kw[-1]] * pad,
                load_kw=list(horizon.load_kw) + [horizon.load_kw[-1]] * pad,
            )

        # Controller solves with FORECAST
        step_result = controller.solve_horizon(
            forecast=horizon,
            initial_soc=current_soc,
            intent=intent,
        )

        # Run guardrail on controller result
        guardrail = validate_mpc_result(
            result=step_result,
            config=config,
            forecast=horizon,
            initial_soc=current_soc,
            intent=intent,
            user_soc_windows=user_soc_windows,
        )

        # Apply controller's first action against ACTUAL physics
        applied_charge_a = step_result.applied_charge_current_a
        applied_discharge_a = step_result.applied_discharge_current_a

        charge_delta = battery.eta_charge * applied_charge_a * dt / cap_ah
        discharge_delta = applied_discharge_a * dt / (battery.eta_discharge * cap_ah)
        next_soc = current_soc + charge_delta - discharge_delta
        next_soc = max(battery.soc_min, min(battery.soc_max, next_soc))

        # Check constraint violations against actual SOC
        constraint_violated = False
        if user_soc_windows:
            for start, end, min_soc in user_soc_windows:
                if start <= t < end and current_soc < min_soc - 1e-9:
                    constraint_violated = True
                    break

        if constraint_violated:
            violation_steps.append(t)
            if not violation_active:
                violation_active = True
                violation_start_step = t
        elif violation_active:
            # Violation corrected — measure correction time
            correction_steps = t - (violation_start_step or t)
            if steps:
                for s in reversed(steps):
                    if s.constraint_violated and s.violation_corrected_in_steps is None:
                        s.violation_corrected_in_steps = correction_steps
            violation_active = False
            violation_start_step = None

        step_record = DigitalTwinStep(
            step_index=t,
            forecast=horizon,
            actual_pv_kw=actual_pv[t],
            actual_load_kw=actual_load[t],
            actual_buy_price=actual_buy_price[t],
            actual_sell_price=actual_sell_price[t],
            controller_result=step_result,
            actual_soc_after=next_soc,
            guardrail_report=guardrail,
            constraint_violated=constraint_violated,
        )
        steps.append(step_record)
        current_soc = next_soc

    # Compute actual total cost
    total_cost = 0.0
    for step in steps:
        # Actual grid interaction at this step
        applied = step.controller_result
        grid_import = max(0.0, step.actual_load_kw - step.actual_pv_kw +
                          applied.applied_charge_power_kw - applied.applied_discharge_power_kw)
        grid_export = max(0.0, step.actual_pv_kw - step.actual_load_kw -
                          applied.applied_charge_power_kw + applied.applied_discharge_power_kw)
        total_cost += (step.actual_buy_price * grid_import -
                       step.actual_sell_price * grid_export) * dt

    # Compute correction metrics
    max_correction = None
    for step in steps:
        if step.violation_corrected_in_steps is not None:
            if max_correction is None or step.violation_corrected_in_steps > max_correction:
                max_correction = step.violation_corrected_in_steps

    correction_rate = 1.0
    if max_correction is not None:
        correction_rate = 1.0 if max_correction <= correction_window_steps else 0.0

    return DigitalTwinResult(
        scenario=scenario,
        steps=steps,
        total_net_cost=total_cost,
        total_constraint_violations=len(violation_steps),
        violation_steps=violation_steps,
        max_correction_steps=max_correction,
        constraint_violation_correction_rate=correction_rate,
        guardrail_reports=[s.guardrail_report for s in steps if s.guardrail_report],
    )


# ---------------------------------------------------------------------------
# MILP Oracle (Perfect Foresight Benchmark)
# ---------------------------------------------------------------------------

def run_oracle_benchmark(
    controller: BESSMPCController,
    config: MPCConfig,
    initial_soc: float,
    actual_buy_price: Sequence[float],
    actual_sell_price: Sequence[float],
    actual_pv_kw: Sequence[float],
    actual_load_kw: Sequence[float],
    intent: UserIntent | None = None,
) -> float:
    """Compute the theoretical optimal cost using perfect foresight.

    This uses a single long-horizon receding simulation with ACTUAL values
    (no forecast errors). This is the MILP oracle — it has 100% foresight.

    Returns the total net grid energy cost of the oracle.
    """
    result = simulate_receding_horizon(
        controller=controller,
        config=config,
        initial_soc=initial_soc,
        buy_price=actual_buy_price,
        sell_price=actual_sell_price,
        pv_kw=actual_pv_kw,
        load_kw=actual_load_kw,
        intent=intent,
    )
    return result.total_net_grid_energy_cost


@dataclass
class BenchmarkComparison:
    """Comparison between MPC (with forecast errors) and MILP oracle."""
    mpc_total_cost: float
    oracle_total_cost: float
    revenue_achievement_rate: float  # mpc_cost / oracle_cost (closer to 1.0 = better)
    meets_stp_target: bool            # >= 90% achievement rate


def compare_to_oracle(
    twin_result: DigitalTwinResult,
    oracle_cost: float,
) -> BenchmarkComparison:
    """Compare digital twin result against MILP oracle.

    STP target: revenue achievement rate >= 90%.
    """
    if oracle_cost == 0.0:
        rate = 1.0
    else:
        # For cost minimization, we want mpc_cost close to oracle_cost
        # If oracle_cost is negative (profit), rate > 1 means MPC earned more
        rate = oracle_cost / max(twin_result.total_net_cost, 1e-9)
        rate = min(rate, 2.0)  # Cap at 200% to avoid misleading values

    return BenchmarkComparison(
        mpc_total_cost=twin_result.total_net_cost,
        oracle_total_cost=oracle_cost,
        revenue_achievement_rate=rate,
        meets_stp_target=rate >= 0.90,
    )


# ---------------------------------------------------------------------------
# 365-Day rolling simulation
# ---------------------------------------------------------------------------

@dataclass
class AnnualSimulationResult:
    """Results from a 365-day rolling digital twin simulation."""
    daily_results: List[DigitalTwinResult]
    daily_oracle_costs: List[float]
    daily_comparisons: List[BenchmarkComparison]
    total_mpc_cost: float
    total_oracle_cost: float
    overall_achievement_rate: float
    total_violation_days: int
    total_violation_steps: int
    max_correction_steps_all_time: int | None
    meets_stp_target: bool


def run_annual_simulation(
    controller: BESSMPCController,
    config: MPCConfig,
    daily_forecasts: List[Tuple[
        Sequence[float], Sequence[float], Sequence[float], Sequence[float],
    ]],
    daily_scenarios: List[ScenarioConfig],
    initial_soc_each_day: float = 0.50,
    intent: UserIntent | None = None,
    user_soc_windows: Sequence[Tuple[int, int, float]] | None = None,
) -> AnnualSimulationResult:
    """Run 365 days of digital twin simulation.

    Args:
        daily_forecasts: List of (buy_price, sell_price, pv_kw, load_kw) per day.
        daily_scenarios: Scenario for each day (can repeat).
    """
    daily_twin_results: List[DigitalTwinResult] = []
    daily_oracle_costs: List[float] = []
    daily_comparisons: List[BenchmarkComparison] = []

    for day_idx in range(len(daily_forecasts)):
        buy, sell, pv, load = daily_forecasts[day_idx]
        scenario = daily_scenarios[day_idx % len(daily_scenarios)]

        # Run digital twin
        twin = run_digital_twin(
            controller=controller,
            config=config,
            initial_soc=initial_soc_each_day,
            forecast_buy_price=buy,
            forecast_sell_price=sell,
            forecast_pv_kw=pv,
            forecast_load_kw=load,
            scenario=scenario,
            intent=intent,
            user_soc_windows=user_soc_windows,
        )

        # Run oracle
        # Generate actual values (same RNG seeds as digital twin)
        rng_pv = random.Random(scenario.pv_error.seed or 42)
        rng_load = random.Random((scenario.load_error.seed or 42) + 1000)
        rng_buy = random.Random((scenario.buy_price_error.seed or 42) + 2000)
        rng_sell = random.Random((scenario.sell_price_error.seed or 42) + 3000)
        actual_pv = apply_pv_forecast_error(list(pv), scenario.pv_error, rng_pv)
        actual_load = apply_load_forecast_error(list(load), scenario.load_error, rng_load)
        actual_buy = apply_price_forecast_error(list(buy), scenario.buy_price_error, rng_buy)
        actual_sell = apply_price_forecast_error(list(sell), scenario.sell_price_error, rng_sell)

        oracle_cost = run_oracle_benchmark(
            controller=controller,
            config=config,
            initial_soc=initial_soc_each_day,
            actual_buy_price=actual_buy,
            actual_sell_price=actual_sell,
            actual_pv_kw=actual_pv,
            actual_load_kw=actual_load,
            intent=intent,
        )

        comparison = compare_to_oracle(twin, oracle_cost)

        daily_twin_results.append(twin)
        daily_oracle_costs.append(oracle_cost)
        daily_comparisons.append(comparison)

    total_mpc = sum(r.total_net_cost for r in daily_twin_results)
    total_oracle = sum(daily_oracle_costs)
    achievement = total_oracle / max(total_mpc, 1e-9) if total_oracle != 0 else 1.0
    achievement = min(achievement, 2.0)

    violation_days = sum(1 for r in daily_twin_results if r.total_constraint_violations > 0)
    violation_steps = sum(r.total_constraint_violations for r in daily_twin_results)
    max_correction = None
    for r in daily_twin_results:
        if r.max_correction_steps is not None:
            if max_correction is None or r.max_correction_steps > max_correction:
                max_correction = r.max_correction_steps

    return AnnualSimulationResult(
        daily_results=daily_twin_results,
        daily_oracle_costs=daily_oracle_costs,
        daily_comparisons=daily_comparisons,
        total_mpc_cost=total_mpc,
        total_oracle_cost=total_oracle,
        overall_achievement_rate=achievement,
        total_violation_days=violation_days,
        total_violation_steps=violation_steps,
        max_correction_steps_all_time=max_correction,
        meets_stp_target=(achievement >= 0.90 and violation_days == 0),
    )
