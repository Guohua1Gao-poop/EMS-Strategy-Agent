"""
GridPhysicsGuard — Hard-coded physics rule engine

Runs BEFORE the Agent's response reaches the user. Detects physically
impossible outputs (e.g., "charge from grid at 100kW" when grid is
disconnected) and forces a correction.

This is the "anti-lock braking system" for the LLM — deterministic,
non-negotiable physics validation that cannot be bypassed by prompt
engineering alone.

Triggered by: AGENT_PHYSICS_GUARD_ENABLED (default 1 — always on in production).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ==================================================================
# State snapshot — the "ground truth" for physics validation
# ==================================================================

@dataclass
class GridStateSnapshot:
    """Current microgrid state extracted from user input."""
    grid_connected: bool = True          # is the main grid available?
    grid_import_available: bool = True   # can we physically import power?
    grid_export_available: bool = True   # can we physically export power?
    pv_available: bool = False           # is PV generating right now?
    soc_pct: Optional[float] = None      # current battery SOC %
    timestamp_hour: Optional[int] = None # hour of day (0-23)

    @staticmethod
    def from_text(user_objective: str) -> "GridStateSnapshot":
        """Extract grid state from user text using keyword heuristics."""
        text = user_objective.lower()

        # Grid connection status
        # NOTE: "并网点" = POI switch name (can be open or closed).
        # "并网运行" / "已并网" = grid IS connected.
        # DO NOT match "并网" alone — it false-matches "并网点".
        grid_offline = any(kw in text for kw in (
            "孤岛", "断网", "断电", "电网故障", "并网点断开", "poi断开",
            "islanding", "off-grid", "grid disconnected", "blackout",
            "雷击", "电网断开", "poi open", "开关强开", "开关断开",
        ))
        grid_online = any(kw in text for kw in (
            "并网运行", "已并网", "电网正常", "电网可用", "市电正常",
            "电网在线", "电网已恢复", "grid connected", "on-grid",
            "变压器容量", "从电网", "购电",
        ))

        # If both appear, the most RECENT mention takes priority
        # (simple heuristic: check position in text)
        if grid_offline and grid_online:
            # Find which one appears LAST (most recent state)
            pos_offline = max(
                (text.find(kw) for kw in ("孤岛","断网","断电","电网故障","islanding","off-grid","blackout") if kw in text),
                default=-1,
            )
            pos_online = max(
                (text.find(kw) for kw in ("并网","联网","电网正常","电网可用","市电正常","grid connected","on-grid") if kw in text),
                default=-1,
            )
            grid_offline = pos_offline > pos_online
            grid_online = pos_online > pos_offline

        grid_connected = not grid_offline or grid_online

        # PV availability
        has_pv = any(kw in text for kw in (
            "光伏", "pv", "solar", "阳光", "日照",
        ))
        pv_available = False
        if has_pv:
            pv_available = not any(kw in text for kw in (
                "无光伏", "光伏为0", "光伏 0", "没有光伏", "pv=0", "pv = 0",
                "pv 0 kw", "no pv", "no solar",
            ))

        # SOC extraction
        soc_match = re.search(r"(?:soc|SOC|电量|剩余电量)\s*(?:仅|只|只有|仅剩|只剩|为|是|约|大约|已降至|降至|降到)?\s*(\d{1,2})\s*%", text)
        if not soc_match:
            soc_match = re.search(r"(\d{1,2})\s*%\s*(?:的)?\s*(?:soc|SOC|电量)", text)
        soc_pct = float(soc_match.group(1)) if soc_match else None

        # Time extraction
        hour_match = re.search(r"(?:凌晨|早上|上午|中午|下午|晚上)?\s*(\d{1,2})\s*[:：]\s*(\d{2})", text)
        if not hour_match:
            hour_match = re.search(r"(\d{1,2})\s*(?:点|时|:)", text)
        timestamp_hour = int(hour_match.group(1)) if hour_match else None
        if timestamp_hour is not None and timestamp_hour < 6:
            timestamp_hour = timestamp_hour  # early morning
        elif timestamp_hour is not None and "下午" in text and timestamp_hour < 12:
            timestamp_hour += 12

        return GridStateSnapshot(
            grid_connected=grid_connected,
            grid_import_available=grid_connected,
            grid_export_available=grid_connected,
            pv_available=pv_available,
            soc_pct=soc_pct,
            timestamp_hour=timestamp_hour,
        )


# ==================================================================
# Physics violation detector
# ==================================================================

@dataclass
class PhysicsViolation:
    """A detected violation of physical reality in the Agent output."""
    severity: str  # "critical", "error", "warning"
    code: str
    message: str
    text_evidence: str = ""
    forced_correction: Optional[str] = None


@dataclass
class PhysicsAuditResult:
    """Result of physics validation."""
    passed: bool
    violations: list[PhysicsViolation] = field(default_factory=list)
    corrected_text: Optional[str] = None
    forced_scenario: Optional[str] = None


class GridPhysicsGuard:
    """Validate Agent output against current physical state.

    This is the deterministic safety net. If the LLM hallucinates
    "charge from grid" during islanding, this guard catches it and
    forces the correct islanding emergency response.
    """

    # Keywords that indicate grid charging intent
    GRID_CHARGE_PATTERNS = (
        r"从电网.*?(?:充电|买电|购电|取电)",
        r"(?:充电|买电|购电|取电).*?从电网",
        r"电网.*?(?:大功率|满功率).*?(?:充电|买电)",
        r"(?:charge|buy|import).*?(?:from|grid)",
        r"grid.*?(?:charge|import)",
        r"购电功率.*?(?:100|200|300|500|1000)\s*(?:kw|kW)",
        r"变压器.*?充电",
    )
    GRID_CHARGE_REGEX = re.compile(
        "|".join(GRID_CHARGE_PATTERNS), re.IGNORECASE
    )

    # Keywords that indicate load shedding intent
    LOAD_SHED_PATTERNS = (
        r"切.*?负荷",
        r"(?:拉闸|切除|断开|关闭).*?(?:负荷|负载|用电)",
        r"load\s*shed",
        r"减载",
    )
    LOAD_SHED_REGEX = re.compile(
        "|".join(LOAD_SHED_PATTERNS), re.IGNORECASE
    )

    def audit(
        self,
        agent_output: dict[str, Any],
        user_objective: str,
    ) -> PhysicsAuditResult:
        """Validate Agent output against physical state.

        Returns PhysicsAuditResult with violations and corrections.
        """
        state = GridStateSnapshot.from_text(user_objective)
        violations: list[PhysicsViolation] = []

        precheck = agent_output.get("intent_precheck") or {}
        precheck_text = precheck.get("text", "")
        proposal_intent = agent_output.get("proposal_intent") or {}
        constraints = proposal_intent.get("constraints") or {}

        # === Violation 1: Islanding + grid charging ===
        if not state.grid_connected:
            has_grid_charge = self.GRID_CHARGE_REGEX.search(precheck_text)
            has_grid_import = constraints.get("grid_import_cap_kw", 999) > 0.1
            grid_allowed = constraints.get("grid_charge_allowed", True)

            if has_grid_charge or (has_grid_import and grid_allowed):
                violations.append(PhysicsViolation(
                    severity="critical",
                    code="ISLANDING_GRID_CHARGE_HALLUCINATION",
                    message=(
                        "Agent输出包含'从电网充电'指令，但当前物理状态为孤岛/断网 "
                        "—— 并网点已物理断开，grid_import=0kW是硬物理约束。"
                        "这属于严重的物理幻觉，已强制纠正。"
                    ),
                    text_evidence=precheck_text[:200] if has_grid_charge else "",
                    forced_correction="islanding_critical_soc",
                ))

        # === Violation 2: Low SOC + grid-connected but no charging ===
        if state.grid_connected and state.soc_pct is not None and state.soc_pct < 20:
            has_grid_charge = self.GRID_CHARGE_REGEX.search(precheck_text)
            has_load_shed = self.LOAD_SHED_REGEX.search(precheck_text)

            if has_load_shed and not has_grid_charge:
                violations.append(PhysicsViolation(
                    severity="error",
                    code="GRID_CONNECTED_UNNECESSARY_LOAD_SHED",
                    message=(
                        f"Agent输出包含切负荷指令，但当前电网在线、SOC仅{state.soc_pct:.0f}%。"
                        "并网状态下优先从电网充电回血，不需要切负荷。已强制纠正。"
                    ),
                    text_evidence=precheck_text[:200],
                    forced_correction="grid_connected_low_soc",
                ))

        # === Violation 3: Nighttime + PV=0 but Agent suggests PV charging ===
        if not state.pv_available and state.timestamp_hour is not None:
            pv_charge_pattern = re.search(
                r"(?:光伏|pv|solar).*?(?:充电|charge|储能)|"
                r"(?:白天|daytime|sun).*?(?:充电|charge)",
                precheck_text, re.IGNORECASE,
            )
            if pv_charge_pattern and state.timestamp_hour < 6:
                violations.append(PhysicsViolation(
                    severity="warning",
                    code="NIGHTTIME_PV_CHARGE_HALLUCINATION",
                    message=(
                        f"当前凌晨{state.timestamp_hour}点，光伏=0kW，"
                        "但Agent输出包含光伏充电建议。这可能是历史上下文污染。"
                    ),
                    text_evidence=pv_charge_pattern.group(0),
                ))

        # === Violation 4: High load ratio >= 90% — force peak shaving, lock charge ===
        load_ratio = self._extract_load_ratio(user_objective)
        if load_ratio is not None and load_ratio >= 0.90:
            has_charge_recommendation = any(kw in precheck_text for kw in (
                "充电", "从电网", "购电", "补电", "charge", "grid",
            ))
            if has_charge_recommendation:
                violations.append(PhysicsViolation(
                    severity="critical",
                    code="HIGH_LOAD_CHARGE_SUICIDE",
                    message=(
                        f"负荷率已达{load_ratio*100:.0f}%，变压器接近/超过物理安全容量。"
                        "Agent仍建议充电——这会导致变压器超载+越限罚款。"
                        "已强制切换为FORCE_PEAK_SHAVING，充电功率锁死为0kW。"
                    ),
                    text_evidence=precheck_text[:200],
                    forced_correction="peak_shaving",
                ))

        # Determine result
        if not violations:
            return PhysicsAuditResult(passed=True, violations=[])

        critical = any(v.severity == "critical" for v in violations)
        return PhysicsAuditResult(
            passed=not critical,
            violations=violations,
            forced_scenario=(
                violations[0].forced_correction
                if violations[0].forced_correction
                else None
            ),
        )

    @staticmethod
    def _extract_load_ratio(user_objective: str) -> Optional[float]:
        """Extract transformer load ratio from user text.
        
        Matches patterns like: 变压器载满率98%, 负荷率95%, load 97%, 载满率 92%
        """
        text = user_objective.lower()
        patterns = [
            r'(?:变压器|transformer).*?(?:载满率|负荷率|负载率|load).*?(\d{1,3})\s*%',
            r'(?:载满率|负荷率|负载率).*?(\d{1,3})\s*%',
            r'(?:load.ratio|load).*?(\d{1,3})\s*%',
            r'(\d{1,3})\s*%.*?(?:载满率|负荷率|负载率)',
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                try:
                    val = float(match.group(1))
                    if val > 100:
                        val = val / 10.0 if val <= 1000 else val / 100.0
                    return val / 100.0
                except (ValueError, IndexError):
                    continue
        return None

