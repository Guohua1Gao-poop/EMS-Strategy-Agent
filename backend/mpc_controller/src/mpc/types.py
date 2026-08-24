from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Any, Dict, List, Optional, Sequence


@dataclass(frozen=True)
class BatteryConfig:
    """Physical parameters of the battery energy storage system."""

    nominal_capacity_ah: float
    nominal_voltage_v: float
    soc_min: float
    soc_max: float
    charge_current_max_a: float
    discharge_current_max_a: float
    eta_charge: float = 0.95
    eta_discharge: float = 0.95

    def __post_init__(self) -> None:
        if self.nominal_capacity_ah <= 0.0:
            raise ValueError("nominal_capacity_ah must be positive")
        if self.nominal_voltage_v <= 0.0:
            raise ValueError("nominal_voltage_v must be positive")
        if self.charge_current_max_a < 0.0 or self.discharge_current_max_a < 0.0:
            raise ValueError("charge/discharge current limits must be non-negative")
        if not 0.0 <= self.soc_min <= self.soc_max <= 1.0:
            raise ValueError("soc_min and soc_max must satisfy 0 <= soc_min <= soc_max <= 1")
        if not 0.0 < self.eta_charge <= 1.0 or not 0.0 < self.eta_discharge <= 1.0:
            raise ValueError("charge/discharge efficiency must be in (0, 1]")

    @property
    def nominal_energy_kwh(self) -> float:
        """Equivalent nominal energy under a constant-voltage approximation."""

        return self.nominal_capacity_ah * self.nominal_voltage_v / 1000.0

    def current_to_power_kw(self, current_a: float) -> float:
        """Convert a battery current in A to an equivalent power in kW."""

        return current_a * self.nominal_voltage_v / 1000.0


@dataclass(frozen=True)
class MPCWeights:
    """Weights for the convex MPC objective."""

    grid_energy_cost: float = 20.0
    throughput: float = 0.01
    smoothness: float = 0.05
    terminal_soc: float = 8.0
    slack: float = 1000.0

    def __post_init__(self) -> None:
        if (
            self.grid_energy_cost < 0.0
            or self.throughput < 0.0
            or self.smoothness < 0.0
            or self.terminal_soc < 0.0
            or self.slack < 0.0
        ):
            raise ValueError("objective weights must be non-negative")


@dataclass(frozen=True)
class StepWindow:
    """Half-open horizon window [start_index, end_index) in local MPC step indices."""

    start_index: int
    end_index: int

    def indices(self, horizon: int) -> List[int]:
        if self.start_index < 0 or self.end_index < self.start_index or self.end_index > horizon:
            raise ValueError(
                f"Invalid window [{self.start_index}, {self.end_index}) for horizon {horizon}"
            )
        return list(range(self.start_index, self.end_index))


@dataclass(frozen=True)
class ReserveSOCIntent:
    """Maintain a minimum reserve SOC over the horizon as a hard constraint."""

    minimum_soc: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.minimum_soc <= 1.0:
            raise ValueError("minimum_soc must be within [0, 1]")


@dataclass(frozen=True)
class TerminalSOCTargetIntent:
    """Track or enforce a target SOC at a specified deadline step."""

    target_soc: float
    deadline_step: int
    as_hard_constraint: bool = False
    penalty_weight: Optional[float] = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.target_soc <= 1.0:
            raise ValueError("target_soc must be within [0, 1]")
        if self.deadline_step < 1:
            raise ValueError("deadline_step must be at least 1")
        if self.penalty_weight is not None and self.penalty_weight < 0.0:
            raise ValueError("penalty_weight must be non-negative")


@dataclass(frozen=True)
class ChargeWindowIntent:
    """Forbid charging in specified horizon windows."""

    disabled_windows: Sequence[StepWindow]


@dataclass(frozen=True)
class DischargeWindowIntent:
    """Forbid discharging in specified horizon windows."""

    disabled_windows: Sequence[StepWindow]


@dataclass(frozen=True)
class PeakShavingIntent:
    """Limit grid import with optional slack as a soft constraint."""

    import_limit_kw: float
    penalty_weight: Optional[float] = None
    as_hard_constraint: bool = False

    def __post_init__(self) -> None:
        if self.import_limit_kw < 0.0:
            raise ValueError("import_limit_kw must be non-negative")
        if self.penalty_weight is not None and self.penalty_weight < 0.0:
            raise ValueError("penalty_weight must be non-negative")


@dataclass(frozen=True)
class ReferenceTrackingIntent:
    """Track a reference battery net-power trajectory as a penalty term."""

    target_net_battery_power_kw: Sequence[float]
    penalty_weight: float = 0.5

    def __post_init__(self) -> None:
        if self.penalty_weight < 0.0:
            raise ValueError("penalty_weight must be non-negative")


@dataclass(frozen=True)
class SelfConsumptionIntent:
    """Penalize export to favor local self-consumption over grid export."""

    export_penalty_weight: float = 0.2

    def __post_init__(self) -> None:
        if self.export_penalty_weight < 0.0:
            raise ValueError("export_penalty_weight must be non-negative")


@dataclass(frozen=True)
class ExportCapIntent:
    """Cap grid export as a hard constraint."""

    export_limit_kw: float

    def __post_init__(self) -> None:
        if self.export_limit_kw < 0.0:
            raise ValueError("export_limit_kw must be non-negative")


@dataclass(frozen=True)
class MPCConfig:
    """Solver and horizon settings for the MPC controller."""

    horizon: int
    dt_hours: float
    battery: BatteryConfig
    grid_import_limit_kw: float = 250.0
    grid_export_limit_kw: float = 250.0
    terminal_soc_target: Optional[float] = None
    terminal_soc_hard_constraint: bool = False
    demand_charge_rate: float = 0.0
    demand_charge_weight: float = 1.0
    export_penalty_weight: float = 0.0
    pv_curtailment_penalty: float = 1e-5
    negative_price_target_soc: Optional[float] = None
    negative_price_target_weight: float = 0.0
    block_discharge_during_negative_price: bool = False
    weights: MPCWeights = field(default_factory=MPCWeights)
    solver: str = "OSQP"
    fallback_to_idle_on_failure: bool = True

    def __post_init__(self) -> None:
        if self.horizon < 1:
            raise ValueError("horizon must be at least 1")
        if self.dt_hours <= 0.0:
            raise ValueError("dt_hours must be positive")
        if self.grid_import_limit_kw < 0.0:
            raise ValueError("grid_import_limit_kw must be non-negative")
        if self.grid_export_limit_kw < 0.0:
            raise ValueError("grid_export_limit_kw must be non-negative")
        if self.terminal_soc_target is not None:
            if not self.battery.soc_min <= self.terminal_soc_target <= self.battery.soc_max:
                raise ValueError(
                    "terminal_soc_target must be within the configured battery SOC bounds"
                )
        if self.demand_charge_rate < 0.0:
            raise ValueError("demand_charge_rate must be non-negative")
        if self.demand_charge_weight < 0.0:
            raise ValueError("demand_charge_weight must be non-negative")
        if self.export_penalty_weight < 0.0:
            raise ValueError("export_penalty_weight must be non-negative")
        if self.pv_curtailment_penalty < 0.0:
            raise ValueError("pv_curtailment_penalty must be non-negative")
        if self.negative_price_target_soc is not None:
            if not self.battery.soc_min <= self.negative_price_target_soc <= self.battery.soc_max:
                raise ValueError("negative_price_target_soc must be within the configured battery SOC bounds")
        if self.negative_price_target_weight < 0.0:
            raise ValueError("negative_price_target_weight must be non-negative")


@dataclass(frozen=True)
class ForecastHorizon:
    """Forecast vectors over a single MPC horizon."""

    buy_price: Sequence[float]
    sell_price: Sequence[float]
    pv_kw: Sequence[float]
    load_kw: Sequence[float]

    def validate(self, horizon: int) -> None:
        for name, values in (
            ("buy_price", self.buy_price),
            ("sell_price", self.sell_price),
            ("pv_kw", self.pv_kw),
            ("load_kw", self.load_kw),
        ):
            if len(values) != horizon:
                raise ValueError(f"{name} length {len(values)} does not match horizon {horizon}")
            for value in values:
                if not isfinite(float(value)):
                    raise ValueError(f"{name} must contain only finite values")
        for k, (buy_price, sell_price) in enumerate(zip(self.buy_price, self.sell_price)):
            if sell_price > buy_price + 1e-12:
                raise ValueError(
                    "sell_price cannot exceed buy_price in this convex import/export split model "
                    f"(step {k}: buy={buy_price}, sell={sell_price})"
                )


@dataclass(frozen=True)
class UserIntent:
    """Pure user-intent data schema supplied by upstream systems such as an LLM."""

    reserve_soc: Optional[ReserveSOCIntent] = None
    terminal_soc: Optional[TerminalSOCTargetIntent] = None
    no_discharge: Optional[DischargeWindowIntent] = None
    no_charge: Optional[ChargeWindowIntent] = None
    peak_shaving: Optional[PeakShavingIntent] = None
    reference_tracking: Optional[ReferenceTrackingIntent] = None
    self_consumption: Optional[SelfConsumptionIntent] = None
    export_cap: Optional[ExportCapIntent] = None

    raw_payload: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class MPCStepResult:
    """Result from one horizon solve."""

    charge_current_a: List[float]
    discharge_current_a: List[float]
    net_battery_current_a: List[float]
    charge_power_kw: List[float]
    discharge_power_kw: List[float]
    net_battery_power_kw: List[float]
    pv_curtail_kw: List[float]
    soc: List[float]
    grid_import_kw: List[float]
    grid_export_kw: List[float]
    peak_shaving_slack_kw: List[float]
    net_grid_energy_cost: float
    objective_value: float
    solver_status: str
    applied_charge_current_a: float
    applied_discharge_current_a: float
    applied_net_battery_current_a: float
    applied_charge_power_kw: float
    applied_discharge_power_kw: float
    applied_net_battery_power_kw: float


@dataclass(frozen=True)
class SimulationResult:
    """Closed-loop MPC simulation output."""

    soc: List[float]
    charge_current_a: List[float]
    discharge_current_a: List[float]
    net_battery_current_a: List[float]
    charge_power_kw: List[float]
    discharge_power_kw: List[float]
    net_battery_power_kw: List[float]
    pv_curtail_kw: List[float]
    grid_import_kw: List[float]
    grid_export_kw: List[float]
    step_net_grid_energy_costs: List[float]
    total_net_grid_energy_cost: float
    objective_values: List[float]
    solver_statuses: List[str]
    step_results: List[MPCStepResult]
