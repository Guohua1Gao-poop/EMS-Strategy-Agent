"""
Telemetry Reset Engine — Deterministic context-clearing on state change.

Every user request passes through this engine BEFORE reaching the LLM.
It extracts the physical state fingerprint from the input text, compares
it with the previous request's fingerprint, and if the state has changed
significantly, injects a hard reset directive that forces the LLM to
abandon all prior context.

This is NOT prompt engineering — this is a deterministic state machine
that runs BEFORE the LLM call.

Feature flag: AGENT_TELEMETRY_RESET_ENABLED (default 1 — always on).
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TelemetryFingerprint:
    """Immutable snapshot of physical state extracted from user input."""
    grid_status: str      # "connected" | "disconnected" | "unknown"
    soc_bucket: str       # "critical(<30%)" | "low(30-50%)" | "normal(50-80%)" | "high(>80%)" | "unknown"
    pv_status: str        # "available" | "none" | "unknown"
    time_bucket: str      # "night(0-6)" | "morning(6-12)" | "afternoon(12-18)" | "evening(18-24)" | "unknown"
    has_islanding: bool
    has_storm: bool
    has_price_spike: bool

    def hash(self) -> str:
        """Short hash for comparison."""
        raw = f"{self.grid_status}|{self.soc_bucket}|{self.pv_status}|{self.time_bucket}|{self.has_islanding}|{self.has_storm}|{self.has_price_spike}"
        return hashlib.md5(raw.encode()).hexdigest()[:8]

    def changed_from(self, other: "TelemetryFingerprint | None") -> list[str]:
        """Return list of fields that changed from the previous fingerprint."""
        if other is None:
            return ["INITIAL"]
        changes = []
        if self.grid_status != other.grid_status:
            changes.append(f"grid: {other.grid_status} → {self.grid_status}")
        if self.soc_bucket != other.soc_bucket:
            changes.append(f"soc: {other.soc_bucket} → {self.soc_bucket}")
        if self.pv_status != other.pv_status:
            changes.append(f"pv: {other.pv_status} → {self.pv_status}")
        if self.time_bucket != other.time_bucket:
            changes.append(f"time: {other.time_bucket} → {self.time_bucket}")
        if self.has_islanding != other.has_islanding:
            changes.append(f"islanding: {other.has_islanding} → {self.has_islanding}")
        return changes

    def needs_reset(self, other: "TelemetryFingerprint | None") -> bool:
        """Does this fingerprint require a context reset?"""
        if other is None:
            return True
        # Reset if grid status changed OR SOC bucket changed
        return (
            self.grid_status != other.grid_status
            or self.soc_bucket != other.soc_bucket
            or self.pv_status != other.pv_status
            or self.has_islanding != other.has_islanding
        )

    @staticmethod
    def from_text(user_objective: str) -> "TelemetryFingerprint":
        """Extract physical state fingerprint from user text."""
        text = user_objective.lower()

        # --- Grid status ---
        grid_disconnected = any(kw in text for kw in (
            "孤岛", "断网", "断电", "电网故障", "并网点断开", "poi断开",
            "islanding", "off-grid", "grid disconnected", "blackout",
            "雷击", "电网断开", "poi open", "开关强开", "开关断开",
        ))
        grid_connected = any(kw in text for kw in (
            "并网运行", "已并网", "电网正常", "电网可用",
            "市电正常", "电网已恢复", "电网在线",
            "grid connected", "on-grid", "utility connected",
        ))

        if grid_disconnected and not grid_connected:
            grid_status = "disconnected"
        elif grid_connected and not grid_disconnected:
            grid_status = "connected"
        elif grid_disconnected and grid_connected:
            # Both appear — use the LAST mention as current state
            pos_dis = max((text.find(kw) for kw in ("孤岛","断电","电网故障") if kw in text), default=-1)
            pos_con = max((text.find(kw) for kw in ("并网运行","已并网","电网正常","电网在线") if kw in text), default=-1)
            grid_status = "connected" if pos_con > pos_dis else "disconnected"
        else:
            grid_status = "unknown"

        # --- SOC bucket ---
        soc_match = re.search(
            r"(?:soc|SOC|电量|剩余电量)\s*(?:仅|只|只有|仅剩|只剩|又掉到|掉到|为|是|约|大约|已降至|降至|降到)?\s*(\d{1,2})\s*%",
            text,
        )
        if not soc_match:
            soc_match = re.search(r"(\d{1,2})\s*%\s*(?:的)?\s*(?:soc|SOC|电量)", text)
        if soc_match:
            soc_val = int(soc_match.group(1))
            if soc_val < 30:
                soc_bucket = "critical(<30%)"
            elif soc_val < 50:
                soc_bucket = "low(30-50%)"
            elif soc_val < 80:
                soc_bucket = "normal(50-80%)"
            else:
                soc_bucket = "high(>80%)"
        else:
            soc_bucket = "unknown"

        # --- PV status ---
        has_pv = any(kw in text for kw in ("光伏", "pv", "solar"))
        pv_zero = any(kw in text for kw in (
            "无光伏", "光伏为0", "光伏 0", "光伏0", "没有光伏",
            "pv=0", "pv = 0", "pv 0 kw", "no pv", "no solar",
            "光伏为 0", "光伏为0",
        ))
        if has_pv and pv_zero:
            pv_status = "none"
        elif has_pv:
            pv_status = "available"
        else:
            pv_status = "unknown"

        # --- Time bucket ---
        hour_match = re.search(r"(?:凌晨)?\s*(\d{1,2})\s*[:：]\s*(\d{2})", text)
        if not hour_match:
            hour_match = re.search(r"(\d{1,2})\s*(?:点|时|:)", text)
        if hour_match:
            hour = int(hour_match.group(1))
            if text.find("下午") >= 0 and hour < 12:
                hour += 12
            if hour < 6:
                time_bucket = "night(0-6)"
            elif hour < 12:
                time_bucket = "morning(6-12)"
            elif hour < 18:
                time_bucket = "afternoon(12-18)"
            else:
                time_bucket = "evening(18-24)"
        else:
            time_bucket = "unknown"

        # --- Flags ---
        has_islanding = grid_status == "disconnected"
        has_storm = any(kw in text for kw in ("暴雨", "台风", "storm", "heavy rain"))
        has_price_spike = any(kw in text for kw in ("电价飙升", "price spike", "电价极高"))

        return TelemetryFingerprint(
            grid_status=grid_status,
            soc_bucket=soc_bucket,
            pv_status=pv_status,
            time_bucket=time_bucket,
            has_islanding=has_islanding,
            has_storm=has_storm,
            has_price_spike=has_price_spike,
        )

    def build_reset_directive(self, previous: "TelemetryFingerprint | None") -> str:
        """Build a hard reset directive to inject before the user objective.

        This directive tells the LLM in no uncertain terms to abandon all
        prior context and use ONLY the current state.
        """
        if previous is None:
            return ""

        changes = self.changed_from(previous)
        if not changes:
            return ""

        change_list = "\n".join(f"  - {c}" for c in changes)

        return (
            f"\n\n[⚠️ TELEMETRY RESET — PHYSICAL STATE HAS CHANGED]\n"
            f"The microgrid state is NOW DIFFERENT from the previous request.\n"
            f"ABANDON all prior context, templates, and strategy suggestions.\n"
            f"Use ONLY the CURRENT state described above.\n"
            f"Changes detected:\n{change_list}\n"
            f"Current grid: {self.grid_status.upper()} | "
            f"SOC: {self.soc_bucket} | "
            f"PV: {self.pv_status} | "
            f"Time: {self.time_bucket}\n"
        )


class TelemetryResetEngine:
    """Deterministic state-change detector for context reset.

    Usage in intent_service.py:
        engine = TelemetryResetEngine()
        reset_directive = engine.process(user_objective, session_id)
        if reset_directive:
            user_objective = reset_directive + "\n" + user_objective
    """

    def __init__(self):
        self._store: dict[str, TelemetryFingerprint] = {}

    def process(
        self, user_objective: str, session_id: str = "default"
    ) -> str:
        """Process a user request. Returns a reset directive if needed."""
        current = TelemetryFingerprint.from_text(user_objective)
        previous = self._store.get(session_id)

        # Always store current fingerprint
        self._store[session_id] = current

        if current.needs_reset(previous):
            directive = current.build_reset_directive(previous)
            if directive:
                logger.info(
                    "TELEMETRY RESET [%s]: %s",
                    session_id,
                    ", ".join(current.changed_from(previous)),
                )
                return directive

        return ""

    def clear(self, session_id: str = "default") -> None:
        """Clear stored fingerprint for a session."""
        self._store.pop(session_id, None)
