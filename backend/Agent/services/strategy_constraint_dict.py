"""
Strategy Constraint Dictionary — Industrial Hard Constraints Per Mode

This is the SINGLE SOURCE OF TRUTH for all microgrid control parameters.
Each mode is COMPLETELY ISOLATED — no cross-contamination between modes.
When a mode is selected, ONLY its constraints are loaded.

Architecture:
  Classifier Node (_scenario) → selects mode
  Strategy Mapper (this module) → loads isolated constraint dict
  Parameter Filler (precheck builder) → fills slots from dict

Industrial Iron Law priority:
  MODE_A (Islanded Survival) > MODE_B (Peak Shaving/Overload) > MODE_C (Arbitrage)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class ControlPeriod:
    """A time-bounded control instruction with hard constraints."""
    period_label: str                      # e.g., "15:00-17:00 (Pre-Crisis Window)"
    target_charge_power_kw: str            # "MAX_PCS_POWER" or numeric
    target_soc_upper_limit: float          # 0-100%
    min_backup_soc_limit: float            # 0-100%
    max_discharge_power_kw: str            # "MAX_PCS_POWER" or numeric
    grid_charge_allowed: bool
    grid_import_limit_kw: str              # "0" or "transformer_rating * 0.9"
    grid_export_allowed: bool
    pv_curtailment_enabled: bool
    load_shed_required: bool


@dataclass(frozen=True)
class StrategyMode:
    """Complete hard constraint set for a single operating mode.

    IMMUTABLE — once loaded, cannot be accidentally modified by LLM text.
    """
    mode_id: str                           # "islanded_survival" | "peak_overload_defense" | "normal_arbitrage"
    scenario_label: str                    # human-readable Chinese label
    priority: int                          # 1=highest (islanded), 2=medium (peak), 3=normal (arbitrage)

    # Core parameters
    core_objective: str                    # what we're optimizing for
    industrial_ledger: str                 # the economic truth: penalty >> cost >> arbitrage

    # Hard numerical constraints (these CANNOT be overridden by LLM)
    min_reserve_soc_pct: float             # absolute hardware floor
    max_discharge_pct: float               # max depth of discharge
    target_terminal_soc_pct: Optional[float]  # tomorrow's target (None = abandoned)
    grid_charge_allowed: bool
    grid_import_cap_kw: Optional[float]    # None = no cap
    grid_export_cap_kw: Optional[float]    # None = no cap
    pv_utilization: str                    # "maximum" | "normal"
    battery_preference: str                # "aggressive" | "conservative" | "normal"
    risk_preference: str                   # "high" | "low" | "medium"

    # Action rules
    pre_crisis_action: str                 # what to do BEFORE the crisis
    during_crisis_action: str              # what to do DURING the crisis
    load_shed_required: bool               # must we shed non-critical load?

    # Control periods (time-structured)
    control_periods: list[ControlPeriod] = field(default_factory=list)

    # Math formula (for survival time)
    survival_formula: str = ""

    def to_proposal_overrides(self) -> dict[str, Any]:
        """Convert to dict for injection into proposal_intent."""
        return {
            "mode": self._mode_for_mpc(),
            "objectives": self._objectives(),
            "constraints": {
                "reserve_minimum_pct": self.min_reserve_soc_pct,
                "maximum_discharge_pct": self.max_discharge_pct,
                "grid_charge_allowed": self.grid_charge_allowed,
                "pv_utilization": self.pv_utilization,
                "grid_import_cap_kw": self.grid_import_cap_kw,
                "grid_export_cap_kw": self.grid_export_cap_kw,
                "islanding_mode": self.mode_id == "islanded_survival",
                "discharge_blocked": False,
            },
            "battery_preference": self.battery_preference,
            "risk_preference": self.risk_preference,
            "target_terminal_soc": (
                self.target_terminal_soc_pct / 100.0
                if self.target_terminal_soc_pct is not None else None
            ),
        }

    def _mode_for_mpc(self) -> str:
        if self.mode_id == "islanded_survival":
            return "lifetime"
        if self.mode_id == "peak_overload_defense":
            return "peak_shaving"
        return "profit"

    def _objectives(self) -> list[str]:
        if self.mode_id == "islanded_survival":
            return ["battery_protection"]
        if self.mode_id == "peak_overload_defense":
            return ["reduce_peak", "battery_protection", "cost_optimization"]
        return ["cost_optimization", "maximize_self_consumption"]


# ==================================================================
# THE HARD CONSTRAINT DICTIONARY — Three Modes, Completely Isolated
# ==================================================================

STRATEGY_DICT: dict[str, StrategyMode] = {
    # ------------------------------------------------------------------
    # MODE A: ISLANDED SURVIVAL — HIGHEST PRIORITY (1)
    # Grid physically disconnected. Survive until PV/grid restoration.
    # ALL economic and battery-health rules are SUSPENDED.
    # ------------------------------------------------------------------
    "islanded_survival": StrategyMode(
        mode_id="islanded_survival",
        scenario_label="离网生存模式",
        priority=1,
        core_objective="核心负荷保供，防止全网黑瘫痪",
        industrial_ledger="生存 > 一切。电网断开=物理硬约束，任何'从电网充电'的指令都是幻觉。",
        min_reserve_soc_pct=15.0,            # absolute hardware redline
        max_discharge_pct=100.0,             # use everything to survive
        target_terminal_soc_pct=None,         # ABANDONED — survive first
        grid_charge_allowed=False,            # HARD: grid physically disconnected
        grid_import_cap_kw=0.0,              # HARD: POI open
        grid_export_cap_kw=0.0,              # HARD: POI open
        pv_utilization="maximum",
        battery_preference="aggressive",
        risk_preference="high",
        pre_crisis_action="立即执行切负荷，切除所有非核心负载。",
        during_crisis_action="电池深放至15%红线，全力供应核心负荷。等待光伏黑启动或电网恢复。",
        load_shed_required=True,
        survival_formula="可支撑时间(h) = 电池容量(kWh) × (当前SOC - 0.15) ÷ 核心负荷功率(kW)",
        control_periods=[
            ControlPeriod(
                period_label="立即 — 电网恢复前 (生存期)",
                target_charge_power_kw="0 (无电网) / MAX_PCS_POWER (有光伏时)",
                target_soc_upper_limit=100,
                min_backup_soc_limit=15,
                max_discharge_power_kw="MAX_PCS_POWER (仅供核心负荷)",
                grid_charge_allowed=False,
                grid_import_limit_kw="0",
                grid_export_allowed=False,
                pv_curtailment_enabled=False,
                load_shed_required=True,
            ),
        ],
    ),

    # ------------------------------------------------------------------
    # MODE B: PEAK OVERLOAD DEFENSE — PRIORITY 2
    # Grid connected, but storm/peak load warning active.
    # Transformer overload penalty >> pre-charge cost >> arbitrage.
    # Pre-charge aggressively before crisis; discharge fully during crisis.
    # ------------------------------------------------------------------
    "peak_overload_defense": StrategyMode(
        mode_id="peak_overload_defense",
        scenario_label="重载防越限/暴风雨预警模式",
        priority=2,
        core_objective="死守变压器红线，避免超载罚款（这本身就是最大的利益最大化）",
        industrial_ledger="变压器越限罚款(数万-数十万) >> 提前充电电费(数百) >> 常规套利收益(数十)",
        min_reserve_soc_pct=15.0,            # during crisis: discharge deep
        max_discharge_pct=100.0,             # during crisis: full power
        target_terminal_soc_pct=50.0,        # after crisis: recover to 50%
        grid_charge_allowed=True,            # pre-charge from grid
        grid_import_cap_kw=None,             # NO cap during pre-crisis — charge at max
        grid_export_cap_kw=None,
        pv_utilization="maximum",
        battery_preference="aggressive",
        risk_preference="high",
        pre_crisis_action="战前强补：无视电价，光伏+电网联合满功率充电，SOC强补至95%-100%。",
        during_crisis_action="尖峰决战：最低SOC下调至15%，电池全力大功率放电，死守变压器超载红线。",
        load_shed_required=False,
        control_periods=[
            ControlPeriod(
                period_label="当前 — 风险发生前 (战前强补期)",
                target_charge_power_kw="MAX_PCS_POWER",
                target_soc_upper_limit=100,
                min_backup_soc_limit=95,
                max_discharge_power_kw="0 (战前不放电，全力储能)",
                grid_charge_allowed=True,
                grid_import_limit_kw="变压器额定容量",
                grid_export_allowed=True,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
            ControlPeriod(
                period_label="风险发生时 (尖峰决战期)",
                target_charge_power_kw="0",
                target_soc_upper_limit=100,
                min_backup_soc_limit=15,
                max_discharge_power_kw="MAX_PCS_POWER",
                grid_charge_allowed=False,
                grid_import_limit_kw="变压器额定容量 × 0.3 (仅保核心)",
                grid_export_allowed=False,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
        ],
    ),

    # ------------------------------------------------------------------
    # MODE C: NORMAL ARBITRAGE — PRIORITY 3
    # Standard TOU arbitrage + PV self-consumption.
    # Charge at valley/cheap, discharge at peak/expensive.
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Grid Recharge Recovery — low SOC + grid available + cheap power
    # Emergency recharge: pull max power from grid to escape danger zone.
    # ------------------------------------------------------------------
    "grid_recharge_recovery": StrategyMode(
        mode_id="grid_recharge_recovery",
        scenario_label="并网低电量回血模式",
        priority=3,
        core_objective="大功率从电网充电，快速脱离深度放电危险区",
        industrial_ledger="谷电低价充电(十元级) << 电池深度老化损失(万元级) — 充电回血是最高优先级。",
        min_reserve_soc_pct=20.0,
        max_discharge_pct=85.0,
        target_terminal_soc_pct=75.0,        # charge to 70-80% for recovery
        grid_charge_allowed=True,
        grid_import_cap_kw=None,              # no cap — use full transformer capacity
        grid_export_cap_kw=None,
        pv_utilization="maximum",
        battery_preference="aggressive",
        risk_preference="medium",
        pre_crisis_action="",
        during_crisis_action="",
        load_shed_required=False,
        control_periods=[
            ControlPeriod(
                period_label="立即 — SOC恢复至50%+ (紧急充电期)",
                target_charge_power_kw="MAX_PCS",
                target_soc_upper_limit=80,
                min_backup_soc_limit=20,
                max_discharge_power_kw="0 (不放电，全力回血)",
                grid_charge_allowed=True,
                grid_import_limit_kw="变压器额定容量",
                grid_export_allowed=True,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
            ControlPeriod(
                period_label="白天 — 光伏+尖峰套利 (正常运营期)",
                target_charge_power_kw="MAX_PCS (光伏优先)",
                target_soc_upper_limit=95,
                min_backup_soc_limit=20,
                max_discharge_power_kw="MAX_PCS (尖峰时段放电)",
                grid_charge_allowed=True,
                grid_import_limit_kw="变压器额定容量",
                grid_export_allowed=True,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
        ],
    ),

    # ------------------------------------------------------------------
    # Battery Lifetime Protection — degraded battery, conservative cycling
    # ------------------------------------------------------------------
    "battery_lifetime_protection": StrategyMode(
        mode_id="battery_lifetime_protection",
        scenario_label="电池寿命保护模式",
        priority=3,
        core_objective="降低充放电深度和功率，延长剩余电池寿命",
        industrial_ledger="牺牲30-40%套利收益以换取电池剩余寿命延长——SOH<70%时每次深循环都是不可逆损伤。",
        min_reserve_soc_pct=35.0,            # higher floor to avoid deep discharge
        max_discharge_pct=50.0,              # limit discharge depth
        target_terminal_soc_pct=60.0,         # keep mid-range SOC
        grid_charge_allowed=True,
        grid_import_cap_kw=None,
        grid_export_cap_kw=None,
        pv_utilization="normal",
        battery_preference="conservative",
        risk_preference="low",
        pre_crisis_action="",
        during_crisis_action="",
        load_shed_required=False,
        control_periods=[
            ControlPeriod(
                period_label="全天 — 保守循环 (保护优先)",
                target_charge_power_kw="50% PCS额定 (限功率充电)",
                target_soc_upper_limit=80,
                min_backup_soc_limit=35,
                max_discharge_power_kw="50% PCS额定 (限功率放电)",
                grid_charge_allowed=True,
                grid_import_limit_kw="变压器额定容量",
                grid_export_allowed=True,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
        ],
    ),

    "normal_arbitrage": StrategyMode(
        mode_id="normal_arbitrage",
        scenario_label="日常峰谷套利模式",
        priority=3,
        core_objective="峰谷电价差套利 + 光伏自发自用最大化",
        industrial_ledger="电价差套利 = 主要收益来源。削峰仅作保险机制。",
        min_reserve_soc_pct=20.0,            # hardware floor only
        max_discharge_pct=85.0,              # deep but not extreme
        target_terminal_soc_pct=30.0,         # leave room for next day's charge
        grid_charge_allowed=True,
        grid_import_cap_kw=None,
        grid_export_cap_kw=None,
        pv_utilization="maximum",
        battery_preference="aggressive",
        risk_preference="high",
        pre_crisis_action="",
        during_crisis_action="",
        load_shed_required=False,
        control_periods=[
            ControlPeriod(
                period_label="谷电/光伏大发时段 (充电期)",
                target_charge_power_kw="MAX_PCS_POWER",
                target_soc_upper_limit=95,
                min_backup_soc_limit=20,
                max_discharge_power_kw="0",
                grid_charge_allowed=True,
                grid_import_limit_kw="变压器额定容量",
                grid_export_allowed=True,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
            ControlPeriod(
                period_label="尖峰/高峰电价时段 (放电期)",
                target_charge_power_kw="0",
                target_soc_upper_limit=95,
                min_backup_soc_limit=20,
                max_discharge_power_kw="MAX_PCS_POWER",
                grid_charge_allowed=False,
                grid_import_limit_kw="0",
                grid_export_allowed=True,
                pv_curtailment_enabled=False,
                load_shed_required=False,
            ),
        ],
    ),
}


# ==================================================================
# Mode Selector — maps scenario strings to StrategyMode
# ==================================================================

SCENARIO_TO_MODE: dict[str, str] = {
    "islanding_critical_soc": "islanded_survival",
    "islanding_emergency": "islanded_survival",
    "weather_reserve": "peak_overload_defense",
    "peak_shaving": "peak_overload_defense",
    "profit_maximization": "normal_arbitrage",
    "cost_with_soc_guard": "normal_arbitrage",
    "grid_connected_low_soc": "grid_recharge_recovery",
    "no_load_planning": "normal_arbitrage",
    "self_consumption": "normal_arbitrage",
    "balanced": "normal_arbitrage",
    "battery_lifetime": "battery_lifetime_protection",
}


def get_strategy_for_scenario(scenario: str) -> StrategyMode:
    """Get the isolated StrategyMode for a given scenario."""
    mode_id = SCENARIO_TO_MODE.get(scenario, "normal_arbitrage")
    return STRATEGY_DICT[mode_id]


def get_mode_by_priority() -> list[StrategyMode]:
    """Return all modes sorted by priority (highest first)."""
    return sorted(STRATEGY_DICT.values(), key=lambda m: m.priority)
