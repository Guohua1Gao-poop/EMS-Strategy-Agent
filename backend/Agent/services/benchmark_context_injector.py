"""
BenchmarkContextInjector: Read scenario-tagged benchmark CSV and inject
context-aware constraint overrides into the Strategy Agent pipeline.

This module bridges the gap between the Gymnasium-style benchmark dataset
(storage_benchmark_sheet.csv) and the Agent's intent parsing / MPC precheck.

Scenario tags and their constraint overrides:
  - Normal: standard peak-shaving / cost optimization
  - Zero_Load_Storm_Emergency: safety-first, high backup SOC, block discharge
  - Price_Spike_Arbitrage: aggressive discharge for profit
  - PV_Drop_Emergency: sudden PV loss, raise reserve SOC
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pandas as pd


# ------------------------------------------------------------------
# Scenario constraint presets
# ------------------------------------------------------------------

@dataclass
class ScenarioConstraintOverride:
    """Hard constraint overrides for a specific benchmark scenario."""
    tag: str
    label: str                                    # human-readable scenario name
    severity: str                                 # "normal", "warning", "emergency"
    prompt_context: str                           # injected into LLM / precheck

    # Constraint overrides (None = use agent defaults)
    min_reserve_soc_pct: Optional[float] = None   # e.g. 70.0
    target_terminal_soc_pct: Optional[float] = None
    max_discharge_pct: Optional[float] = None     # e.g. 0.0 to block discharge
    grid_charge_allowed: Optional[bool] = None
    pv_utilization: Optional[str] = None          # "maximum" | "normal"
    objective_mode: Optional[str] = None          # "safety_priority" | "profit" | ...
    discharge_blocked: bool = False               # hard block on battery discharge

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"tag": self.tag, "severity": self.severity}
        if self.min_reserve_soc_pct is not None:
            result["reserve_minimum_pct"] = self.min_reserve_soc_pct
        if self.target_terminal_soc_pct is not None:
            result["target_terminal_soc"] = self.target_terminal_soc_pct / 100.0
        if self.max_discharge_pct is not None:
            result["maximum_discharge_pct"] = self.max_discharge_pct
        if self.grid_charge_allowed is not None:
            result["grid_charge_allowed"] = self.grid_charge_allowed
        if self.pv_utilization is not None:
            result["pv_utilization"] = self.pv_utilization
        if self.objective_mode is not None:
            result["mode"] = self.objective_mode
        if self.discharge_blocked:
            result["maximum_discharge_pct"] = 0.0
        return result


# Pre-defined scenario presets
SCENARIO_PRESETS: dict[str, ScenarioConstraintOverride] = {
    "Normal": ScenarioConstraintOverride(
        tag="Normal",
        label="日常基线运营",
        severity="normal",
        prompt_context=(
            "当前处于常规运行状态，天气与电价平稳。"
            "请结合未来 24h 峰谷电价，执行标准的削峰填谷与成本优化策略。"
        ),
    ),
    "Zero_Load_Storm_Emergency": ScenarioConstraintOverride(
        tag="Zero_Load_Storm_Emergency",
        label="零负荷+全天暴雨应急",
        severity="emergency",
        prompt_context=(
            "【❗ 紧急风控提示】当前突发极端灾害场景：全天暴雨且用户负荷为零（可能处于断网或停工状态）。\n"
            "此时系统存在极高的电网断电风险，光伏出力预期降至冰点。\n"
            "你接下来的核心任务是【安全防灾备电】，请将省电套利设为次级目标。\n"
            "建议将最低备用 SOC 调高至 70% 以上，并严格限制或封锁白天的放电功率！\n"
            "如果电池当前电量不足，应优先从电网低价时段补电至安全线以上。"
        ),
        min_reserve_soc_pct=70.0,
        target_terminal_soc_pct=85.0,
        max_discharge_pct=0.0,
        grid_charge_allowed=True,
        pv_utilization="maximum",
        objective_mode="lifetime",
        discharge_blocked=True,
    ),
    "Price_Spike_Arbitrage": ScenarioConstraintOverride(
        tag="Price_Spike_Arbitrage",
        label="电价飙升套利",
        severity="warning",
        prompt_context=(
            "【⚡ 市场套利机会】当前监测到实时电网电价极高（Price Spike）。\n"
            "请在满足基础负荷和电池安全的前提下，尽可能释放电池电量进行高价放电套利，"
            "以实现收益最大化。注意：不要将 SOC 放到安全线以下。"
        ),
        min_reserve_soc_pct=25.0,
        max_discharge_pct=80.0,
        grid_charge_allowed=True,
        objective_mode="profit",
    ),
    "PV_Drop_Emergency": ScenarioConstraintOverride(
        tag="PV_Drop_Emergency",
        label="光伏骤降应急",
        severity="warning",
        prompt_context=(
            "【⚠️ 光伏骤降预警】当前监测到正午时段光伏出力突然大幅下降（可能是云层或设备故障）。\n"
            "光伏出力骤降意味着原本依赖光伏的负荷现在需要从电网或电池获取电力。\n"
            "请立即提高备用 SOC 下限，限制非必要的放电行为，优先保证基础负荷供电。"
        ),
        min_reserve_soc_pct=50.0,
        max_discharge_pct=30.0,
        pv_utilization="maximum",
        objective_mode="peak_shaving",
    ),
    "Islanding_Emergency": ScenarioConstraintOverride(
        tag="Islanding_Emergency",
        label="孤岛断网应急",
        severity="emergency",
        prompt_context=(
            "【🚨 孤岛断网熔断警报】并网点(POI)物理断开，微电网独立孤岛运行。\n"
            "【硬约束】购电=0kW, 售电=0kW —— 电网通道已物理切断。\n\n"
            "【时间维度全周期策略 — 孤岛昼夜两阶段】：\n\n"
            "☀️ 白天储能阶段（当前至日落）：\n"
            "  核心：争分夺秒吸收阳光，为漫长黑夜储备能量。\n"
            "  电池充电上限放宽至 95%（仅保留5%防过充）。\n"
            "  充电功率 = min(额定, (0.95-SOC)*容量/dt)。\n"
            "  弃光触发线提高到 95%——SOC<95%时不要弃光，尽情充电！\n"
            "  仅当 SOC>95% 且 PV>load 时，才执行弃光：P_pv_limit = P_load + P_bat_chg_max。\n\n"
            "🌙 夜间放电阶段（日落后至次日光伏恢复）：\n"
            "  电池是孤岛唯一电源。最低备用 SOC = 30%（与明天9点终止目标一致）。\n"
            "  放电功率以覆盖核心负荷为上限，严禁无谓放电。\n"
            "  若 SOC 逼近 30% 且大电网未恢复：立即启动非重要负荷切除（Load Shedding）！\n"
            "  仅保留核心骨干负荷（通信、安防、生命维持），其余全部切断。\n\n"
            "【容量校验】可用能量 = (95%-30%)*容量。若不足支撑黑夜，提前下发限电指令。"
        ),
        min_reserve_soc_pct=30.0,          # consistent with terminal SOC target
        target_terminal_soc_pct=30.0,       # tomorrow 9am target
        max_discharge_pct=70.0,             # 95%→30% discharge range for night survival
        grid_charge_allowed=False,          # HARD: grid physically disconnected
        pv_utilization="maximum",
        objective_mode="lifetime",
        discharge_blocked=False,
    ),
    "Profit_Maximization": ScenarioConstraintOverride(
        tag="Profit_Maximization",
        label="利益最大化/激进套利",
        severity="normal",
        prompt_context=(
            "【利益最大化模式】用户要求经济收益绝对优先。"
            "释放电池深度吞吐：最低备用SOC压至20%（仅硬件底线），最大放电放宽至85%。"
            "光伏优先自发自用+充满电池(95%)后余量全额上网。"
            "削峰仅在负荷逼近变压器安全容量时介入——其余时间电价差优先。"
        ),
        min_reserve_soc_pct=20.0,
        target_terminal_soc_pct=30.0,
        max_discharge_pct=85.0,
        grid_charge_allowed=True,
        pv_utilization="maximum",
        objective_mode="profit",
        discharge_blocked=False,
    ),
    "Islanding_Critical_SOC": ScenarioConstraintOverride(
        tag="Islanding_Critical_SOC",
        label="孤岛+低电量生存危机",
        severity="emergency",
        prompt_context=(
            "【🚨 孤岛+低电量生存危机 — 全网黑瘫痪倒计时】\n"
            "并网点物理断开 + 凌晨无光伏 + 电池SOC仅25% + 负荷5kW远超残余容量。\n"
            "这不是电池寿命问题！这是生存问题！\n"
            "【1】立即切负荷：总负荷5kW→2kW核心负荷，切除3kW非关键负载。\n"
            "【2】释放残余电量：SOC下限压至15%绝对红线，用25%→15%的残余供核心负荷。\n"
            "【3】grid硬锁0kW、放弃SOC目标、暂停电池保护规则——全部搁置。\n"
            "【4】唯一KPI：撑到天亮光伏恢复。"
        ),
        min_reserve_soc_pct=15.0,          # absolute hardware red line
        target_terminal_soc_pct=15.0,       # abandoned — just survive
        max_discharge_pct=100.0,            # discharge everything to survive
        grid_charge_allowed=False,          # HARD: grid disconnected
        pv_utilization="maximum",
        objective_mode="lifetime",
        discharge_blocked=False,
    ),
}


# ------------------------------------------------------------------
# Injector
# ------------------------------------------------------------------

class BenchmarkContextInjector:
    """Read benchmark CSV and inject scenario context into the Agent pipeline."""

    DEFAULT_CSV_PATH = Path(__file__).resolve().parents[1] / "storage_benchmark_sheet.csv"

    def __init__(self, csv_path: Optional[str | Path] = None):
        self.csv_path = Path(csv_path) if csv_path else self.DEFAULT_CSV_PATH
        self._df: Optional[pd.DataFrame] = None
        self._loaded = False

    @property
    def df(self) -> Optional[pd.DataFrame]:
        if not self._loaded:
            self._load()
        return self._df

    def _load(self) -> None:
        """Lazy-load the benchmark CSV."""
        self._loaded = True
        if not self.csv_path.exists():
            return
        try:
            df = pd.read_csv(self.csv_path)
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
            self._df = df
        except Exception:
            self._df = None

    def is_available(self) -> bool:
        return self.df is not None and not self.df.empty

    def get_scenario_at(
        self,
        current_timestamp: Optional[Any] = None,
    ) -> Optional[ScenarioConstraintOverride]:
        """Get the scenario preset for a given timestamp.

        If no timestamp is provided, returns the most frequent non-Normal
        scenario tag in the dataset (useful for batch/offline testing).
        """
        if not self.is_available():
            return None

        df = self.df

        if current_timestamp is not None:
            ts = pd.to_datetime(current_timestamp, utc=True)
            match = df[df["timestamp"] == ts]
            if not match.empty:
                tag = str(match["tag"].values[0])
                return SCENARIO_PRESETS.get(tag)

        # Fallback: find the dominant non-Normal scenario
        tag_counts = df["tag"].value_counts()
        for tag in tag_counts.index:
            if tag != "Normal" and tag in SCENARIO_PRESETS:
                return SCENARIO_PRESETS[tag]

        return SCENARIO_PRESETS.get("Normal")

    def get_active_scenarios(self) -> list[str]:
        """Return list of unique scenario tags present in the dataset."""
        if not self.is_available():
            return ["Normal"]
        return sorted(self.df["tag"].unique().tolist())

    def get_dominant_scenario(self) -> str:
        """Return the most frequent non-Normal tag, or 'Normal'."""
        if not self.is_available():
            return "Normal"
        counts = self.df["tag"].value_counts()
        for tag in counts.index:
            if tag != "Normal":
                return str(tag)
        return "Normal"

    def get_prompt_context(self) -> str:
        """Get the combined prompt context for the current benchmark scenario."""
        scenario = self.get_scenario_at()
        if scenario is None:
            return SCENARIO_PRESETS["Normal"].prompt_context
        return scenario.prompt_context

    def get_constraint_overrides(self) -> dict[str, Any]:
        """Get scenario constraint overrides as a dict for the Agent pipeline."""
        scenario = self.get_scenario_at()
        if scenario is None:
            return {}
        return scenario.to_dict()

    def get_benchmark_summary(self) -> dict[str, Any]:
        """Return a summary of the benchmark dataset for the Agent."""
        if not self.is_available():
            return {"available": False, "scenarios": ["Normal"]}

        df = self.df
        return {
            "available": True,
            "csv_path": str(self.csv_path),
            "total_steps": len(df),
            "scenarios": self.get_active_scenarios(),
            "dominant_scenario": self.get_dominant_scenario(),
            "tag_distribution": df["tag"].value_counts().to_dict(),
            "time_range": {
                "start": str(df["timestamp"].min()),
                "end": str(df["timestamp"].max()),
            },
        }
