"""
ControlConfigCompiler: translate LLM proposal_intent + site config + forecast
into a strict ControlConfigDictionary (CCD) that both sides honour.

Architecture:
  LLM outputs semantic constraints (booleans, enums, ranges).
  The Compiler enriches them with physical defaults from site_config and forecast.
  The resulting CCD is the single source of truth for MPC configuration.

Feature flag: AGENT_CCD_ENABLED (default 0 for backward compatibility).

Problem addressed:
  Problem 1: Semantic-Parameter Loose Coupling
    - Maps LLM boolean/enum constraints to MPC hard constraint parameters.
    - grid_charge_allowed=false -> per_step settlement price sentinel values.
  Problem 2: Cost Function Imbalance
    - Detects PV curtailment cost = 0 and raises minimum to 0.05.
    - Determines temporal_opportunity_mode from user objectives.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class GridChargePolicy(str, Enum):
    """LLM-level semantic policy, mapped to hard MPC constraints."""
    ALLOW = "allow"                # grid charging unrestricted
    BLOCK = "block"                # grid charging completely forbidden
    PV_ONLY = "pv_only"            # charge only from PV surplus
    LOW_PRICE_ONLY = "low_price_only"  # charge only during low-price windows


class PVUtilizationPriority(str, Enum):
    """How aggressively to use PV generation."""
    MAXIMUM = "maximum"            # minimize curtailment at all costs
    NORMAL = "normal"              # balanced PV utilization
    EXPORT_FIRST = "export_first"  # prefer export over battery charging


class TemporalOpportunityMode(str, Enum):
    """How to treat daytime PV energy vs. nighttime grid energy in cost."""
    EQUAL = "equal"                    # legacy: all kWh cost the same
    PV_PREFERRED = "pv_preferred"      # PV energy during surplus windows is cheaper
    FORECAST_ADAPTIVE = "forecast_adaptive"  # context-dependent


@dataclass
class ControlConfigDictionary:
    """Single source of truth for constraint-to-MPC mapping.

    This is the intermediate data structure that bridges the semantic
    gap between LLM intent (natural language / boolean constraints)
    and MPC mathematical parameters (numerical bounds, weights, costs).
    """

    # --- Mode (from LLM intent, one of profit/peak_shaving/balanced/lifetime/debug) ---
    mode: str = "profit"

    # --- Physical bounds (populated from site config + telemetry) ---
    soc_init: float = 0.5
    soc_min: float = 0.2
    soc_max: float = 0.9
    p_ch_max_kw: float = 50.0
    p_dis_max_kw: float = 50.0
    p_grid_buy_max_kw: float = 100.0
    p_grid_sell_max_kw: float = 100.0
    battery_capacity_kwh: float = 100.0
    eta_c: float = 0.95
    eta_d: float = 0.95
    dt_hours: float = 0.25

    # --- Terminal SOC targets ---
    target_terminal_soc: Optional[float] = None
    terminal_soc_hard_min_ratio: float = 0.98
    terminal_soc_soft_max: Optional[float] = None

    # --- Semantic constraint mappings (Problem 1 & 2) ---
    grid_charge_policy: GridChargePolicy = GridChargePolicy.ALLOW
    pv_utilization_priority: PVUtilizationPriority = PVUtilizationPriority.NORMAL
    temporal_opportunity_mode: TemporalOpportunityMode = TemporalOpportunityMode.EQUAL

    # --- Risk / safety (from LLM intent) ---
    reserve_minimum_ratio: float = 0.2
    maximum_discharge_depth_ratio: float = 0.8
    risk_preference: str = "medium"          # "low" | "medium" | "high"
    battery_preference: str = "normal"       # "conservative" | "normal" | "aggressive"

    # --- PV curtailment (Problem 2 fix: minimum nonzero cost) ---
    pv_curtail_cost_per_kwh: float = 0.05

    # --- Demand charge ---
    demand_charge_rate: Optional[float] = None

    # --- Dynamic objective weights (Problem 2) ---
    w_energy: float = 1.0
    w_demand: float = 1.0
    w_degradation: float = 1.0
    w_terminal_soc: float = 0.0
    w_pv_curtail: float = 1.0

    # --- Policies (existing, passthrough) ---
    negative_price_policy: dict[str, Any] = field(default_factory=dict)
    self_consumption_policy: dict[str, Any] = field(default_factory=dict)
    pv_headroom_policy: dict[str, Any] = field(default_factory=dict)
    profit_aggressiveness: Optional[str] = None

    # --- Temporal opportunity cost array (Problem 2 & 4) ---
    # Per-step internal settlement price, length = horizon_steps.
    # Zero during PV-surplus+zero-load periods when temporal_opportunity_mode
    # is PV_PREFERRED or FORECAST_ADAPTIVE.
    # Sentinel high values when grid_charge_policy == BLOCK during low-price windows.
    per_step_settlement_price: list[float] = field(default_factory=list)

    # --- Control window ---
    control_window: dict[str, Any] = field(default_factory=dict)

    # --- Horizon ---
    horizon_steps: int = 96
    upper_interval_seconds: int = 900

    # --- Metadata ---
    field_sources: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    feature_flags: dict[str, bool] = field(default_factory=dict)

    @property
    def horizon_hours(self) -> float:
        return self.horizon_steps * self.upper_interval_seconds / 3600.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the dict format compatible with MpcConfig."""
        return {
            "mode": self.mode,
            "soc_init": self.soc_init,
            "soc_min_default": self.soc_min,
            "soc_max_default": self.soc_max,
            "target_terminal_soc": self.target_terminal_soc,
            "terminal_soc_hard_min_ratio": self.terminal_soc_hard_min_ratio,
            "p_ch_max_kw": self.p_ch_max_kw,
            "p_dis_max_kw": self.p_dis_max_kw,
            "p_grid_buy_max_kw": self.p_grid_buy_max_kw,
            "p_grid_sell_max_kw": self.p_grid_sell_max_kw,
            "demand_charge_rate": self.demand_charge_rate,
            "negative_price_policy": self.negative_price_policy,
            "self_consumption_policy": self.self_consumption_policy,
            "pv_headroom_policy": self.pv_headroom_policy,
            "profit_aggressiveness": self.profit_aggressiveness,
            "per_step_settlement_price": self.per_step_settlement_price,
            "control_window": self.control_window,
            "horizon_steps": self.horizon_steps,
            "upper_interval_seconds": self.upper_interval_seconds,
            "battery_capacity_kwh": self.battery_capacity_kwh,
            # Additional metadata for downstream consumers
            "field_sources": self.field_sources,
            "warnings": self.warnings,
            "_grid_charge_policy": self.grid_charge_policy.value,
            "_pv_utilization_priority": self.pv_utilization_priority.value,
            "_temporal_opportunity_mode": self.temporal_opportunity_mode.value,
            "_pv_curtail_cost_per_kwh": self.pv_curtail_cost_per_kwh,
            "_w_energy": self.w_energy,
            "_w_demand": self.w_demand,
            "_w_degradation": self.w_degradation,
            "_w_terminal_soc": self.w_terminal_soc,
            "_w_pv_curtail": self.w_pv_curtail,
        }

    def to_objective_weights(self) -> dict[str, float]:
        """Extract the dynamic objective weights for MPC solver."""
        return {
            "w_energy": self.w_energy,
            "w_demand": self.w_demand,
            "w_degradation": self.w_degradation,
            "w_terminal_soc": self.w_terminal_soc,
            "w_pv_curtail": self.w_pv_curtail,
            "c_pv_curtail": self.pv_curtail_cost_per_kwh,
        }


class ControlConfigCompiler:
    """Compile LLM intent + site config + forecast into a strict CCD.

    This is the central module that bridges the semantic-parameter gap.
    It takes the LLM's natural-language-derived constraints (booleans and enums
    in the proposal_intent) and translates them into numerical MPC parameters.
    """

    # The default terminal SOC reference from IntentService (imported at module top
    # would cause circular import; defined here for use by PhysicalFeasibilityAssert).
    TARGET_TERMINAL_SOC_REFERENCE = 0.6

    # Minimum PV curtailment cost to prevent optimizer from treating it as free.
    MIN_PV_CURTAIL_COST = 0.05

    def __init__(self):
        pass

    def compile(
        self,
        proposal_intent: dict[str, Any],
        site_config: dict[str, Any],
        telemetry_snapshot: dict[str, Any],
        forecast_records: list[dict[str, Any]],
        horizon_steps: int = 96,
    ) -> ControlConfigDictionary:
        """Main entry point. Produces CCD from all upstream sources.

        Steps:
        1. Extract semantic constraints from proposal_intent.
        2. Map semantic constraints to MPC hard constraint parameters.
        3. Populate physical bounds from site config + telemetry.
        4. Compute temporal opportunity cost array if forecast records present.
        5. Set minimum PV curtailment cost.
        6. Return compiled CCD.
        """
        ccd = ControlConfigDictionary()
        ccd.feature_flags = {
            "ccd_enabled": self._env_flag("AGENT_CCD_ENABLED"),
            "assert_enabled": self._env_flag("AGENT_ASSERT_ENABLED"),
            "contextual_cost": self._env_flag("AGENT_CONTEXTUAL_COST"),
        }

        # --- Step 1: Physical bounds ---
        self._populate_physical_bounds(ccd, site_config, telemetry_snapshot)

        # --- Step 2: Mode ---
        ccd.mode = str(proposal_intent.get("mode") or "profit")
        if ccd.mode not in {"profit", "profit_maximization", "peak_shaving", "weather_reserve",
        "islanding_emergency", "islanding_critical_soc", "battery_lifetime",
        "self_consumption", "balanced",
        "negative_price", "zero_export", "carbon_avoidance",
        "vpp_tracking", "reactive_power", "export_limit", "anti_arbitrage",
        "power_quality", "lifetime", "debug"}:
            ccd.mode = "profit"
            ccd.warnings.append(f"Unrecognized mode '{proposal_intent.get('mode')}', defaulting to 'profit'.")
        ccd.field_sources["mode"] = "proposal_intent"

        # --- Step 3: Semantic constraints ---
        objectives = self._normalize_objectives(proposal_intent)
        constraints = proposal_intent.get("constraints") if isinstance(proposal_intent.get("constraints"), dict) else {}
        if "grid_charge_allowed" not in constraints and "grid_charge_allowed" in proposal_intent:
            constraints = dict(constraints)
            constraints["grid_charge_allowed"] = proposal_intent.get("grid_charge_allowed")
        ccd.grid_charge_policy = self._map_grid_charge_policy(constraints, objectives)
        ccd.pv_utilization_priority = self._map_pv_utilization(objectives, proposal_intent.get("secondary_focus"))
        ccd.temporal_opportunity_mode = self._map_temporal_mode(objectives, constraints)
        ccd.field_sources["grid_charge_policy"] = "proposal_intent.constraints"
        ccd.field_sources["pv_utilization_priority"] = "proposal_intent.objectives"
        ccd.field_sources["temporal_opportunity_mode"] = "proposal_intent.objectives"

        # --- Step 4: Risk / safety ---
        ccd.battery_preference = str(proposal_intent.get("battery_preference") or "normal")
        ccd.risk_preference = str(proposal_intent.get("risk_preference") or "medium")
        reserve = self._first_number(
            proposal_intent.get("reserve_minimum_pct"),
            constraints.get("reserve_minimum_pct"),
        )
        if reserve is not None:
            ccd.reserve_minimum_ratio = self._to_ratio(reserve, percent=True)
            ccd.field_sources["reserve_minimum_ratio"] = "proposal_intent"
        max_discharge = self._first_number(
            proposal_intent.get("maximum_discharge_pct"),
            constraints.get("maximum_discharge_pct"),
        )
        if max_discharge is not None:
            ccd.maximum_discharge_depth_ratio = self._to_ratio(max_discharge, percent=True)
            ccd.field_sources["maximum_discharge_depth_ratio"] = "proposal_intent"

        # --- Step 5: Terminal SOC ---
        target_soc = self._first_number(
            proposal_intent.get("target_terminal_soc"),
            constraints.get("target_terminal_soc"),
        )
        if target_soc is not None:
            ccd.target_terminal_soc = self._to_ratio(target_soc, percent=target_soc > 1.0)
            ccd.field_sources["target_terminal_soc"] = "proposal_intent"
        elif ccd.mode == "lifetime":
            ccd.target_terminal_soc = self.TARGET_TERMINAL_SOC_REFERENCE
            ccd.field_sources["target_terminal_soc"] = "mode_default_lifetime"
        else:
            ccd.target_terminal_soc = None
        hard_min = self._first_number(
            proposal_intent.get("terminal_soc_hard_min_ratio"),
        )
        if hard_min is not None:
            ccd.terminal_soc_hard_min_ratio = float(hard_min)

        # --- Step 6: PV curtailment cost (Problem 2 fix) ---
        ccd.pv_curtail_cost_per_kwh = self.MIN_PV_CURTAIL_COST
        ccd.field_sources["pv_curtail_cost_per_kwh"] = "compiler_minimum"
        if ccd.pv_utilization_priority == PVUtilizationPriority.MAXIMUM:
            ccd.pv_curtail_cost_per_kwh = max(ccd.pv_curtail_cost_per_kwh, 0.08)
            ccd.warnings.append(
                f"PV utilization priority is MAXIMUM; "
                f"set pv_curtail_cost={ccd.pv_curtail_cost_per_kwh}/kWh."
            )

        # --- Step 7: Grid import/export caps ---
        import_cap = self._first_number(proposal_intent.get("grid_import_cap_kw"))
        if import_cap is not None:
            ccd.p_grid_buy_max_kw = min(float(import_cap), ccd.p_grid_buy_max_kw)
            ccd.field_sources["p_grid_buy_max_kw"] = "proposal_intent"
        export_cap = self._first_number(proposal_intent.get("grid_export_cap_kw"))
        if export_cap is not None:
            ccd.p_grid_sell_max_kw = min(float(export_cap), ccd.p_grid_sell_max_kw)
            ccd.field_sources["p_grid_sell_max_kw"] = "proposal_intent"

        # --- Step 8: Demand charge ---
        demand = self._first_number(proposal_intent.get("demand_charge_rate"))
        if demand is not None:
            ccd.demand_charge_rate = float(demand)
            ccd.field_sources["demand_charge_rate"] = "proposal_intent"

        # --- Step 9: Policies ---
        ccd.negative_price_policy = dict(proposal_intent.get("negative_price_policy") or {})
        ccd.self_consumption_policy = dict(proposal_intent.get("self_consumption_policy") or {})
        ccd.pv_headroom_policy = dict(proposal_intent.get("pv_headroom_policy") or {})
        ccd.profit_aggressiveness = proposal_intent.get("profit_aggressiveness")

        # --- Step 10: Control window ---
        ccd.control_window = proposal_intent.get("control_window") or {"start": "00:00", "end": "23:59", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}

        # --- Step 11: Horizon ---
        ccd.horizon_steps = horizon_steps

        # --- Step 12: Dynamic objective weights (from mode preset) ---
        self._set_mode_weights(ccd)

        # --- Step 13: Per-step settlement price (Problem 2 & 4 core) ---
        if forecast_records:
            ccd.per_step_settlement_price = self._compute_per_step_prices(
                forecast_records,
                ccd.temporal_opportunity_mode,
                ccd.grid_charge_policy,
                ccd.horizon_steps,
            )

        return ccd

    # ------------------------------------------------------------------
    # Physical bounds
    # ------------------------------------------------------------------

    def _populate_physical_bounds(
        self,
        ccd: ControlConfigDictionary,
        site_config: dict[str, Any],
        telemetry: dict[str, Any],
    ) -> None:
        """Populate physical parameters from site config and telemetry."""
        # Site config fields
        ccd.battery_capacity_kwh = float(site_config.get("battery_capacity_kwh") or 100.0)
        ccd.soc_min = float(site_config.get("soc_min_default") or 0.2)
        ccd.soc_max = float(site_config.get("soc_max_default") or 0.9)
        ccd.p_ch_max_kw = float(site_config.get("p_ch_max_kw") or 50.0)
        ccd.p_dis_max_kw = float(site_config.get("p_dis_max_kw") or 50.0)
        ccd.p_grid_buy_max_kw = float(site_config.get("grid_import_limit_kw") or 100.0)
        ccd.p_grid_sell_max_kw = float(site_config.get("grid_export_limit_kw") or 100.0)
        ccd.field_sources.update({
            "battery_capacity_kwh": "site_config",
            "soc_min": "site_config",
            "soc_max": "site_config",
            "p_ch_max_kw": "site_config",
            "p_dis_max_kw": "site_config",
            "p_grid_buy_max_kw": "site_config",
            "p_grid_sell_max_kw": "site_config",
        })

        # Telemetry fields
        soc = telemetry.get("soc")
        if soc is not None:
            ccd.soc_init = float(soc)
            ccd.field_sources["soc_init"] = "telemetry"
        telemetry_ch = telemetry.get("p_ch_available_kw")
        if telemetry_ch is not None:
            ccd.p_ch_max_kw = min(ccd.p_ch_max_kw, float(telemetry_ch))
        telemetry_dis = telemetry.get("p_dis_available_kw")
        if telemetry_dis is not None:
            ccd.p_dis_max_kw = min(ccd.p_dis_max_kw, float(telemetry_dis))

    # ------------------------------------------------------------------
    # Constraint mapping (Problem 1)
    # ------------------------------------------------------------------

    @staticmethod
    def _map_grid_charge_policy(
        constraints: dict[str, Any],
        objectives: list[str],
    ) -> GridChargePolicy:
        """Map semantic constraints to grid charge policy enum.

        Priority:
        1. Explicit grid_charge_allowed=false  -> BLOCK
        2. forbid_low_price_charging=true       -> LOW_PRICE_ONLY (only cheap grid)
        3. grid_charge_allowed=true             -> ALLOW
        4. 'maximize_self_consumption' in obj   -> PV_ONLY
        5. Default                              -> ALLOW
        """
        grid_charge = ControlConfigCompiler._bool_value(constraints.get("grid_charge_allowed"), None)
        forbid_low = ControlConfigCompiler._bool_value(constraints.get("forbid_low_price_charging"), False)

        if grid_charge is False:
            return GridChargePolicy.BLOCK
        if forbid_low is True:
            return GridChargePolicy.LOW_PRICE_ONLY
        if grid_charge is True:
            return GridChargePolicy.ALLOW
        if "maximize_self_consumption" in objectives and "cost_optimization" not in objectives:
            return GridChargePolicy.PV_ONLY
        return GridChargePolicy.ALLOW

    @staticmethod
    def _map_pv_utilization(
        objectives: list[str],
        secondary_focus: str | None,
    ) -> PVUtilizationPriority:
        """Map semantic objectives to PV utilization priority."""
        if "maximize_self_consumption" in objectives or "minimize_grid_export" in objectives:
            return PVUtilizationPriority.MAXIMUM
        if str(secondary_focus or "").lower() == "minimize_grid_export":
            return PVUtilizationPriority.MAXIMUM
        if "cost_optimization" in objectives:
            return PVUtilizationPriority.NORMAL
        return PVUtilizationPriority.NORMAL

    @staticmethod
    def _map_temporal_mode(
        objectives: list[str],
        constraints: dict[str, Any],
    ) -> TemporalOpportunityMode:
        """Map semantic objectives to temporal opportunity mode."""
        if constraints.get("temporal_preference") == "pv_preferred":
            return TemporalOpportunityMode.PV_PREFERRED
        if constraints.get("temporal_preference") == "forecast_adaptive":
            return TemporalOpportunityMode.FORECAST_ADAPTIVE
        if any(obj in objectives for obj in ("maximize_self_consumption", "minimize_grid_export")):
            return TemporalOpportunityMode.PV_PREFERRED
        return TemporalOpportunityMode.FORECAST_ADAPTIVE  # default to adaptive

    # ------------------------------------------------------------------
    # Objective weights (Problem 2)
    # ------------------------------------------------------------------

    @classmethod
    def _set_mode_weights(cls, ccd: ControlConfigDictionary) -> None:
        """Set base objective weights from mode preset.

        These are static base weights; ContextualCostAdapter may further
        adjust them based on forecast context.
        """
        mode = ccd.mode
        presets: dict[str, dict[str, float]] = {
            "profit": {
                "w_energy": 1.0, "w_demand": 1.0, "w_degradation": 1.0,
                "w_terminal_soc": 0.0, "w_pv_curtail": 1.0,
            },
            "peak_shaving": {
                "w_energy": 0.9, "w_demand": 3.0, "w_degradation": 1.5,
                "w_terminal_soc": 0.4, "w_pv_curtail": 1.0,
            },
            "balanced": {
                "w_energy": 1.0, "w_demand": 1.0, "w_degradation": 2.0,
                "w_terminal_soc": 0.6, "w_pv_curtail": 1.0,
            },
            "lifetime": {
                "w_energy": 0.6, "w_demand": 1.0, "w_degradation": 8.0,
                "w_terminal_soc": 2.0, "w_pv_curtail": 1.0,
            },
            "debug": {
                "w_energy": 1.0, "w_demand": 1.0, "w_degradation": 1.0,
                "w_terminal_soc": 0.0, "w_pv_curtail": 1.0,
            },
        }
        weights = presets.get(mode, presets["profit"])
        ccd.w_energy = weights["w_energy"]
        ccd.w_demand = weights["w_demand"]
        ccd.w_degradation = weights["w_degradation"]
        ccd.w_terminal_soc = weights["w_terminal_soc"]
        ccd.w_pv_curtail = weights["w_pv_curtail"]
        ccd.field_sources["objective_weights"] = f"mode:{mode}"

    # ------------------------------------------------------------------
    # Per-step settlement price (Problem 2 & 4)
    # ------------------------------------------------------------------

    @classmethod
    def _compute_per_step_prices(
        cls,
        forecast_records: list[dict[str, Any]],
        temporal_mode: TemporalOpportunityMode,
        grid_charge_policy: GridChargePolicy,
        horizon_steps: int,
    ) -> list[float]:
        """Compute per-step internal settlement prices.

        This is the core fix for Problem 2 (cost function imbalance) and
        Problem 4 (static heuristic rules).

        Logic:
        - PV surplus window (pv_kw > load_kw): internal price = 0.0
          This makes the solver prefer charging from PV over grid.
        - Night (pv_kw == 0): internal price = actual buy_price.
        - grid_charge_policy == BLOCK: set buy_price to a high sentinel
          value during low-price night windows, effectively preventing
          the solver from choosing grid charging.
        - grid_charge_policy == PV_ONLY: similar to BLOCK for non-PV periods.
        """
        if temporal_mode == TemporalOpportunityMode.EQUAL:
            # Legacy: use actual prices
            return cls._extract_buy_prices(forecast_records, horizon_steps)

        prices = cls._extract_buy_prices(forecast_records, horizon_steps)
        pv_powers = cls._extract_pv_powers(forecast_records, horizon_steps)
        load_powers = cls._extract_load_powers(forecast_records, horizon_steps)

        if not prices:
            return prices

        max_price = max(prices)
        sentinel_price = max_price * 10.0 if max_price > 0 else 100.0

        for i in range(min(len(prices), len(pv_powers), len(load_powers))):
            pv = pv_powers[i] if i < len(pv_powers) else 0.0
            load = load_powers[i] if i < len(load_powers) else 0.0

            if temporal_mode in (TemporalOpportunityMode.PV_PREFERRED, TemporalOpportunityMode.FORECAST_ADAPTIVE):
                # PV surplus: daytime solar available, treat as "free" energy
                if pv > 0 and load <= pv * 0.5:
                    prices[i] = 0.0
                # Partial PV: reduce effective price proportional to PV coverage
                elif pv > 0 and load > pv * 0.5:
                    coverage = min(1.0, pv / max(load, 1e-6))
                    if coverage > 0.3:
                        prices[i] = prices[i] * (1.0 - coverage * 0.6)

            # Apply grid charge policy AFTER PV discount, but only for non-PV steps.
            # PV-rich steps should still allow "free" charging from surplus.
            has_pv_surplus = pv > 0 and load <= pv * 1.2  # PV covers most of load
            if grid_charge_policy == GridChargePolicy.BLOCK:
                if not has_pv_surplus:
                    prices[i] = sentinel_price
            elif grid_charge_policy == GridChargePolicy.PV_ONLY:
                if pv <= 0.001:
                    prices[i] = sentinel_price
            elif grid_charge_policy == GridChargePolicy.LOW_PRICE_ONLY:
                median_price = sorted(prices)[len(prices) // 2] if prices else 1.0
                if prices[i] > median_price * 0.6 and pv <= 0.001:
                    prices[i] = sentinel_price

        return prices

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_objectives(proposal_intent: dict[str, Any]) -> list[str]:
        objectives = proposal_intent.get("objectives")
        return [str(item) for item in objectives if item] if isinstance(objectives, list) else []

    @staticmethod
    def _extract_buy_prices(records: list[dict[str, Any]], horizon_steps: int) -> list[float]:
        prices: list[float] = []
        for rec in records[:horizon_steps]:
            price = ControlConfigCompiler._record_value(rec, "price_buy", "buy_price", default=0.0)
            try:
                prices.append(float(price))
            except (TypeError, ValueError):
                prices.append(0.0)
        return prices

    @staticmethod
    def _extract_pv_powers(records: list[dict[str, Any]], horizon_steps: int) -> list[float]:
        powers: list[float] = []
        for rec in records[:horizon_steps]:
            pv = ControlConfigCompiler._record_value(rec, "pv_kw", "pv(kW)", default=0.0)
            try:
                powers.append(float(pv))
            except (TypeError, ValueError):
                powers.append(0.0)
        return powers

    @staticmethod
    def _extract_load_powers(records: list[dict[str, Any]], horizon_steps: int) -> list[float]:
        powers: list[float] = []
        for rec in records[:horizon_steps]:
            load = ControlConfigCompiler._record_value(rec, "load_kw", "load(kW)", default=0.0)
            try:
                powers.append(float(load))
            except (TypeError, ValueError):
                powers.append(0.0)
        return powers

    @staticmethod
    def _record_value(record: Any, *names: str, default: Any = None) -> Any:
        for name in names:
            if isinstance(record, dict) and name in record:
                return record.get(name)
            if hasattr(record, name):
                return getattr(record, name)
        return default

    @staticmethod
    def _first_number(*values: Any) -> float | None:
        for value in values:
            if value is None or value == "":
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _bool_value(value: Any, default: Optional[bool]) -> Optional[bool]:
        if value is None or value == "":
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return float(value) > 0.5
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "y", "on", "allow", "allowed"}:
            return True
        if text in {"0", "false", "no", "n", "off", "deny", "denied", "block", "blocked"}:
            return False
        return default

    @staticmethod
    def _to_ratio(value: float, percent: bool = False) -> float:
        number = float(value)
        if percent or number > 1.0:
            return round(max(0.0, min(1.0, number / 100.0)), 6)
        return round(max(0.0, min(1.0, number)), 6)

    @staticmethod
    def _env_flag(name: str) -> bool:
        value = os.getenv(name)
        if value is None:
            return False
        return value.strip().lower() in {"1", "true", "yes", "on", "enabled"}
