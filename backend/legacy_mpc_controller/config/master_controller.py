"""
Master Controller — State Machine Gate + Profile Mask Matrix
=============================================================
Implements Pavilion8-style hierarchical control:
  Layer 1: Physics Gate reads extracted state → enforces hard constraints
  Layer 2: Profile Mask Matrix disables incompatible modes
  Layer 3: Passes the selected profile + constraints to MPC solver

Safety always beats economics. The gate CANNOT be bypassed by LLM text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


# ═══════════════════════════════════════════════════════════════════════════
# Physics State — extracted from user input / telemetry
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class PhysicsState:
    """Ground-truth physical state extracted from user input and telemetry."""
    grid_connected: bool = True
    grid_status: str = "CONNECTED"  # CONNECTED | DISCONNECTED | UNKNOWN
    weather_risk: bool = False
    peak_overload_risk: bool = False
    battery_degraded: bool = False
    soc_pct: Optional[float] = None
    soc_critical: bool = False  # SOC < 20%
    load_ratio: Optional[float] = None  # transformer load ratio 0-1
    islanding: bool = False
    storm_warning: bool = False

    def safety_level(self) -> int:
        """0=normal, 1=elevated, 2=critical, 3=emergency"""
        # Level 3 ONLY when grid is CONFIRMED disconnected, not just UNKNOWN
        if self.islanding or self.grid_status == "DISCONNECTED":
            return 3
        if self.soc_critical or (self.load_ratio is not None and self.load_ratio >= 0.95):
            return 2
        if self.weather_risk or self.peak_overload_risk or self.storm_warning:
            return 1
        return 0


# ═══════════════════════════════════════════════════════════════════════════
# Profile Mask Matrix — which modes are ALLOWED per safety level
# ═══════════════════════════════════════════════════════════════════════════

# Safety Level → allowed profiles (all others are MASKED = multiplied by 0)
PROFILE_MASK: Dict[int, List[str]] = {
    0: [  # NORMAL — all economic profiles available
        "profit_maximization", "negative_price", "self_consumption",
        "peak_shaving", "zero_export", "carbon_avoidance",
        "battery_lifetime", "vpp_tracking", "reactive_power",
        "export_limit", "anti_arbitrage", "balanced",
    ],
    1: [  # ELEVATED — economic profiles restricted, safety profiles enabled
        "peak_shaving", "weather_reserve", "power_quality",
        "self_consumption", "battery_lifetime", "zero_export",
        "balanced",
    ],
    2: [  # CRITICAL — only defense profiles
        "peak_shaving", "weather_reserve", "power_quality",
        "battery_lifetime",
    ],
    3: [  # EMERGENCY — only survival profiles
        "islanding_emergency", "power_quality",
    ],
}

# Safety Level → exponential penalty multiplier for constraint violations
SAFETY_PENALTY: Dict[int, float] = {
    0: 1.0,       # normal
    1: 100.0,     # elevated
    2: 10000.0,   # critical
    3: 100000.0,  # emergency — exponential escalation
}


@dataclass
class MasterControlDecision:
    """Output of the Master Controller — the authoritative strategy directive."""
    safety_level: int
    allowed_modes: List[str]
    primary_mode: str
    safety_penalty_multiplier: float
    hard_constraints: Dict[str, Any] = field(default_factory=dict)
    blocked_actions: List[str] = field(default_factory=list)
    signals: Dict[str, str] = field(default_factory=dict)  # GRID, SAFETY, LIFE
    reason: str = ""


class MasterController:
    """Top-level controller that gates all downstream decisions.

    Usage:
        state = PhysicsState(grid_connected=False, islanding=True)
        decision = MasterController.evaluate(state, requested_mode="profit")
        # decision.primary_mode → "islanding_emergency"
        # decision.allowed_modes → ["islanding_emergency", "power_quality"]
        # decision.safety_penalty_multiplier → 100000.0
    """

    @staticmethod
    def evaluate(
        state: PhysicsState,
        requested_mode: str = "profit",
        user_objective: str = "",
    ) -> MasterControlDecision:
        level = state.safety_level()
        allowed = PROFILE_MASK.get(level, ["balanced"])
        penalty = SAFETY_PENALTY.get(level, 1.0)

        # Select primary mode: best match within allowed profiles
        primary = MasterController._select_primary(requested_mode, allowed, state)

        # Build hard constraints based on physics state
        constraints, blocked = MasterController._build_constraints(state)

        # Build signal lights
        signals = {
            "GRID": "RED" if (state.grid_status == "DISCONNECTED" or state.islanding) else ("YELLOW" if state.grid_status == "UNKNOWN" else "GREEN"),
            "SAFETY": "RED" if level >= 2 else ("YELLOW" if level >= 1 else "GREEN"),
            "LIFE": "YELLOW" if state.battery_degraded else "GREEN",
        }

        # Reason
        reasons = []
        if level >= 3:
            reasons.append("电网断开/孤岛 — 生存模式激活, 所有经济配置已被屏蔽")
        elif level >= 2:
            reasons.append("临界安全风险 — 仅防御配置文件可用")
        elif level >= 1:
            reasons.append("安全风险升高 — 经济配置受限")
        else:
            reasons.append("正常运行 — 全部配置文件可用")

        return MasterControlDecision(
            safety_level=level,
            allowed_modes=allowed,
            primary_mode=primary,
            safety_penalty_multiplier=penalty,
            hard_constraints=constraints,
            blocked_actions=blocked,
            signals=signals,
            reason="; ".join(reasons),
        )

    @staticmethod
    def _select_primary(
        requested: str, allowed: List[str], state: PhysicsState,
    ) -> str:
        """Select the best mode within allowed profiles."""
        if requested in allowed:
            return requested

        # Priority order for forced overrides
        if state.islanding or state.grid_status == "DISCONNECTED":
            return "islanding_emergency"
        if state.load_ratio is not None and state.load_ratio >= 0.90:
            return "peak_shaving"
        if state.weather_risk or state.storm_warning:
            return "weather_reserve"
        if state.battery_degraded:
            return "battery_lifetime"

        # First available in allowed list
        return allowed[0] if allowed else "balanced"

    @staticmethod
    def _build_constraints(state: PhysicsState) -> Tuple[Dict[str, Any], List[str]]:
        """Build hard physics constraints that CANNOT be overridden."""
        constraints: Dict[str, Any] = {}
        blocked: List[str] = []

        # DISCONNECTED = hard physics. UNKNOWN = warn but don't block.
        if state.grid_status == "DISCONNECTED" or state.islanding:
            constraints["grid_import_cap_kw"] = 0
            constraints["grid_export_cap_kw"] = 0
            constraints["grid_charge_allowed"] = False
            blocked.append("grid_charge")
            blocked.append("grid_export")
            blocked.append("arbitrage")

        if state.soc_critical:
            constraints["min_reserve_soc_pct"] = 15
            blocked.append("deep_discharge")

        if state.load_ratio is not None and state.load_ratio >= 0.90:
            constraints["charge_blocked_during_crisis"] = True
            blocked.append("grid_charge_during_peak")

        if state.battery_degraded:
            constraints["max_discharge_pct"] = 50
            constraints["max_charge_pct"] = 50
            blocked.append("aggressive_cycling")

        return constraints, blocked

    @staticmethod
    def resolve_profile(mode: str) -> str:
        """Resolve the profile JSON filename from a mode name."""
        return f"{mode}.json"

    @staticmethod
    def get_safety_penalty(level: int) -> float:
        """Get the exponential safety penalty for a given safety level."""
        return SAFETY_PENALTY.get(level, 1.0)
