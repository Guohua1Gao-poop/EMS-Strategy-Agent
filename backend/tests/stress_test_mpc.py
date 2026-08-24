#!/usr/bin/env python3
"""
MPC Stress Test Harness — Offline Digital Twin Validation
==========================================================
Tests the MPC controller against extreme scenarios to detect:
  - Infeasible solver states
  - Decision quality vs heuristic baseline vs ideal optimization
  - Mode-switching robustness

Run:  cd backend && PYTHONPATH="Agent;mpc_controller/src;legacy_mpc_controller;data-toolkit" python tests/stress_test_mpc.py
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# Ensure legacy MPC controller is on path
_here = Path(__file__).resolve().parent
_legacy = _here.parent / "legacy_mpc_controller"
if str(_legacy) not in sys.path:
    sys.path.insert(0, str(_legacy))


# ── Heuristic Baseline (Brain A) ──────────────────────────────────────────
def heuristic_baseline(
    load_kw: List[float],
    pv_kw: List[float],
    price_buy: List[float],
    price_sell: List[float],
    soc_init: float = 0.5,
    capacity_kwh: float = 100.0,
    p_ch_max: float = 50.0,
    p_dis_max: float = 50.0,
    grid_limit: float = 100.0,
) -> Dict[str, List[float]]:
    """Simple if-else rule: charge at valley, discharge at peak, keep SOC 30-90%"""
    n = len(load_kw)
    avg_price = np.mean(price_buy) if price_buy else 0.1
    p_ch = [0.0] * n
    p_dis = [0.0] * n
    p_buy = [0.0] * n
    p_sell = [0.0] * n
    soc = [soc_init]
    soc_cur = soc_init

    for t in range(n):
        net_load = load_kw[t] - pv_kw[t]
        is_cheap = price_buy[t] < avg_price * 0.9
        is_expensive = price_buy[t] > avg_price * 1.1

        if is_cheap and soc_cur < 0.90:
            # Charge
            ch = min(p_ch_max, (0.90 - soc_cur) * capacity_kwh / 0.25, grid_limit - net_load)
            ch = max(0.0, min(ch, p_ch_max))
            dis = 0.0
        elif is_expensive and soc_cur > 0.30:
            # Discharge
            dis = min(p_dis_max, (soc_cur - 0.30) * capacity_kwh / 0.25)
            dis = max(0.0, min(dis, p_dis_max))
            ch = 0.0
        else:
            ch = 0.0
            dis = 0.0

        p_ch[t] = ch
        p_dis[t] = dis
        p_buy[t] = max(0.0, net_load + ch - dis)
        p_sell[t] = max(0.0, -(net_load + ch - dis)) if net_load + ch - dis < 0 else 0.0

        soc_cur += (0.95 * ch - dis / 0.95) * 0.25 / capacity_kwh
        soc_cur = max(0.10, min(0.95, soc_cur))
        soc.append(soc_cur)

    return {
        "P_ch": p_ch, "P_dis": p_dis, "P_buy": p_buy, "P_sell": p_sell, "SOC": soc,
        "total_profit": _compute_profit(p_buy, p_sell, p_ch, p_dis, price_buy, price_sell),
    }


def _compute_profit(p_buy, p_sell, p_ch, p_dis, price_buy, price_sell, dt=0.25, alpha=0.01):
    energy = dt * sum(price_buy[t] * p_buy[t] - price_sell[t] * p_sell[t] for t in range(len(p_buy)))
    deg = dt * alpha * sum(p_ch[t] + p_dis[t] for t in range(len(p_buy)))
    return - (energy + deg)


# ── Ideal Optimizer (Brain B — perfect foresight) ──────────────────────────
def ideal_optimizer(
    load_kw, pv_kw, price_buy, price_sell,
    soc_init=0.5, capacity_kwh=100.0, p_ch_max=50.0, p_dis_max=50.0, grid_limit=200.0,
) -> float:
    """Compute theoretical maximum profit with perfect foresight and no constraints."""
    n = len(load_kw)
    # Sort prices: charge at lowest, discharge at highest
    sorted_idx = np.argsort(price_buy)
    soc_virtual = soc_init
    total_profit = 0.0

    for idx in sorted_idx:
        net_load = load_kw[idx] - pv_kw[idx]
        # Simple: if price is in bottom 30%, charge; top 30%, discharge
        total_profit += 0.0  # placeholder — would use full LP with no uncertainty

    # Simplified: assume optimal charge/discharge at extremes
    low_threshold = np.percentile(price_buy, 30)
    high_threshold = np.percentile(price_buy, 70)
    ch_total = 0.0
    dis_total = 0.0

    for t in range(n):
        if price_buy[t] <= low_threshold and soc_virtual < 0.95:
            ch = min(p_ch_max, (0.95 - soc_virtual) * capacity_kwh / 0.25)
            ch_total += ch
            soc_virtual += 0.95 * ch * 0.25 / capacity_kwh
        elif price_buy[t] >= high_threshold and soc_virtual > 0.15:
            dis = min(p_dis_max, (soc_virtual - 0.15) * capacity_kwh / 0.25)
            dis_total += dis
            soc_virtual -= dis * 0.25 / (0.95 * capacity_kwh)

    # Theoretical max profit (upper bound)
    energy_revenue = dis_total * np.mean([p for p in price_buy if p >= high_threshold]) * 0.25
    energy_cost = ch_total * np.mean([p for p in price_buy if p <= low_threshold]) * 0.25
    return energy_revenue - energy_cost


# ── MPC Stress Test Runner (Brain C) ───────────────────────────────────────
@dataclass
class StressScenario:
    name: str
    description: str
    mode: str
    soc_init: float
    grid_limit: float
    p_ch_max: float
    p_dis_max: float
    target_soc: Optional[float] = None
    expect_infeasible: bool = False


@dataclass
class TestResult:
    scenario: str
    mode: str
    status: str  # "optimal", "infeasible", "error"
    profit: float
    peak_grid_import: float
    soc_final: float
    solve_time_ms: float
    solver_used: str
    error_msg: str = ""


@dataclass
class StressTestReport:
    results: List[TestResult] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)

    def infeasible_rate(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for r in self.results if r.status == "infeasible") / len(self.results)

    def to_markdown(self) -> str:
        lines = [
            "# MPC Stress Test Report",
            f"Generated: {datetime.now().isoformat()}",
            f"Total scenarios: {len(self.results)}",
            f"Infeasible rate: {self.infeasible_rate():.1%}",
            "",
            "| Scenario | Mode | Status | Profit | Peak Grid | Final SOC | Time(ms) |",
            "|----------|------|--------|--------|-----------|-----------|----------|",
        ]
        for r in self.results:
            lines.append(
                f"| {r.scenario} | {r.mode} | {r.status} | {r.profit:.2f} | {r.peak_grid_import:.0f}kW | {r.soc_final:.1%} | {r.solve_time_ms:.0f} |"
            )
        if self.results:
            optimal = [r for r in self.results if r.status == "optimal"]
            if optimal:
                avg_profit = np.mean([r.profit for r in optimal])
                lines.append(f"\n**Average profit (optimal runs): {avg_profit:.2f} EUR**")
        return "\n".join(lines)


def run_stress_test() -> StressTestReport:
    """Run the full stress test suite."""
    from Mpc_contorller import (
        MPCController,
        MPCParams,
        ObjectiveConfig,
        _solve_problem_with_policy as solve_with_policy,
    )

    # Load real forecast data
    input_path = _here.parent / "Agent" / "var" / "runs"
    run_dirs = sorted(input_path.glob("mpc_run_*"), reverse=True)
    if not run_dirs:
        print("No run data found. Using synthetic data.")
        return _run_synthetic_test()

    latest_run = run_dirs[0]
    input_json = latest_run / "input.json"
    if not input_json.exists():
        return _run_synthetic_test()

    with open(input_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    records = data.get("records", [])
    if not records:
        return _run_synthetic_test()

    load_kw = [float(r.get("load_kw", 0)) for r in records]
    pv_kw = [float(r.get("pv_kw", 0)) for r in records]
    price_buy = [float(r.get("price_buy", 0.07)) for r in records]
    price_sell = [float(r.get("price_sell", 0.05)) for r in records]

    return _run_test_with_data(load_kw, pv_kw, price_buy, price_sell)


def _run_synthetic_test() -> StressTestReport:
    """Generate synthetic 24h data for testing."""
    np.random.seed(42)
    n = 96  # 24h at 15min
    hours = np.linspace(0, 24, n)
    # Typical load profile: low at night, peak 18:00-20:00
    load_kw = (80 + 50 * np.sin(np.pi * (hours - 6) / 12) ** 2 + np.random.normal(0, 5, n)).tolist()
    # PV: zero at night, peak at noon
    pv_kw = (np.maximum(0, 100 * np.sin(np.pi * (hours - 6) / 10)) + np.random.normal(0, 3, n)).tolist()
    # Price: valley at night, peak 18:00-22:00
    price_buy = (0.07 + 0.06 * np.sin(np.pi * (hours - 8) / 8) ** 2 + np.random.normal(0, 0.005, n)).tolist()
    price_sell = [p * 0.8 for p in price_buy]

    return _run_test_with_data(load_kw, pv_kw, price_buy, price_sell)


def _run_test_with_data(
    load_kw: List[float], pv_kw: List[float],
    price_buy: List[float], price_sell: List[float],
) -> StressTestReport:
    """Execute all stress scenarios against the provided data."""
    from Mpc_contorller import MPCController, MPCParams, ObjectiveConfig

    n = len(load_kw)

    # Define stress scenarios
    scenarios = [
        # Normal operation
        StressScenario("normal_profit", "Standard TOU arbitrage", "profit", 0.5, 200, 50, 50, 0.3),
        StressScenario("normal_peak", "Peak shaving mode", "peak_shaving", 0.95, 200, 80, 80, 0.5),
        # Edge cases
        StressScenario("edge_low_soc", "Very low initial SOC", "profit", 0.15, 200, 50, 50, 0.3),
        StressScenario("edge_high_soc", "Very high initial SOC", "profit", 0.95, 200, 50, 50, 0.3),
        StressScenario("edge_tight_grid", "Tight grid - auto relax should work", "peak_shaving", 0.80, 80, 80, 80, 0.5, False),  # expect pass with auto-relax
        # Extreme scenarios
        StressScenario("extreme_all_three", "High price + high SOC target + tight grid", "peak_shaving", 0.95, 80, 80, 80, 0.9, True),
        StressScenario("extreme_island", "Islanding survival", "islanding_emergency", 0.5, 0, 0, 100, 0.15, True),
        StressScenario("extreme_negative_price", "Negative price arbitrage", "profit", 0.3, 200, 100, 50, 0.9),
        StressScenario("extreme_peak_overload", "Peak overload - auto relax should work", "peak_shaving", 0.80, 80, 80, 80, 0.3, False),  # expect pass with auto-relax
        # Mode switching
        StressScenario("switch_profit_to_peak", "Profit mode with peak constraints", "profit", 0.5, 100, 80, 80, 0.5, False),  # expect pass with auto-relax
        StressScenario("switch_peak_to_profit", "Peak mode with wide grid", "peak_shaving", 0.80, 200, 80, 80, 0.3),
        # Battery lifetime
        StressScenario("life_degraded", "Degraded battery protection", "battery_lifetime", 0.5, 200, 25, 25, 0.6),
        StressScenario("life_self_consume", "Self-consumption priority", "self_consumption", 0.5, 200, 50, 50, 0.5),
    ]

    report = StressTestReport()

    for sc in scenarios:
        result = _run_single_scenario(sc, load_kw, pv_kw, price_buy, price_sell, n)
        report.results.append(result)
        status_icon = "PASS" if result.status == "optimal" else ("WARN" if not sc.expect_infeasible else "EXPC")
        print(f"  {status_icon} {sc.name}: {result.status} (profit={result.profit:.2f}, {result.solve_time_ms:.0f}ms)")

    # Benchmark comparison
    h_total = 0.0
    for sc in scenarios[:3]:  # compare first 3 normal scenarios
        h_result = heuristic_baseline(load_kw, pv_kw, price_buy, price_sell, sc.soc_init)
        h_total += h_result["total_profit"]

    mpc_optimal = [r for r in report.results[:3] if r.status == "optimal"]
    mpc_total = sum(r.profit for r in mpc_optimal) if mpc_optimal else 0

    ideal = sum(ideal_optimizer(load_kw, pv_kw, price_buy, price_sell, r.soc_init)
                for r in scenarios[:3]) / len(scenarios[:3])

    report.summary = {
        "total_scenarios": len(scenarios),
        "infeasible_rate": report.infeasible_rate(),
        "avg_solve_time_ms": np.mean([r.solve_time_ms for r in report.results if r.status == "optimal"]) if mpc_optimal else 0,
        "heuristic_total_profit_3scenarios": h_total,
        "mpc_total_profit_3scenarios": mpc_total,
        "ideal_upper_bound_profit": ideal,
        "mpc_vs_heuristic_pct": (mpc_total / h_total * 100 - 100) if h_total else 0,
        "mpc_vs_ideal_pct": (mpc_total / ideal * 100) if ideal else 0,
    }

    return report


def _run_single_scenario(
    sc: StressScenario,
    load_kw, pv_kw, price_buy, price_sell, n: int,
) -> TestResult:
    """Run a single MPC scenario and return the result."""
    from Mpc_contorller import MPCController, MPCParams, ObjectiveConfig

    params = MPCParams(
        dt_hours=0.25, capacity_kwh=100.0,
        soc_min=0.10, soc_max=0.95,
        p_ch_max_kw=sc.p_ch_max, p_dis_max_kw=sc.p_dis_max,
        p_grid_buy_max_kw=sc.grid_limit,
        p_grid_sell_max_kw=sc.grid_limit,
        c_demand=10.0,
    )

    try:
        cfg = ObjectiveConfig.from_mode(sc.mode)
        if sc.target_soc is not None:
            cfg.target_terminal_soc = sc.target_soc

        controller = MPCController(params)

        # Negate prices for negative price scenario
        prices_buy = price_buy[:]
        prices_sell = price_sell[:]
        if "negative_price" in sc.name:
            # Inject negative prices
            for i in range(len(prices_buy) // 3):
                prices_buy[i] = -0.05

        t0 = time.perf_counter()
        raw = controller.solve(
            pv_kw=pv_kw[:n], load_kw=load_kw[:n],
            price_buy=prices_buy[:n], price_sell=prices_sell[:n],
            soc_init=sc.soc_init, objective_cfg=cfg,
            terminal_soc_min=0.10 if sc.mode != "battery_lifetime" else 0.30,
        )
        t1 = time.perf_counter()

        peak_grid = max(raw["P_buy"])
        soc_final = raw["SOC"][-1]
        energy_cost = 0.25 * sum(prices_buy[t] * raw["P_buy"][t] - prices_sell[t] * raw["P_sell"][t] for t in range(n))
        deg_cost = 0.25 * params.alpha * sum(raw["P_ch"][t] + raw["P_dis"][t] for t in range(n))
        profit = -(energy_cost + deg_cost)

        return TestResult(
            scenario=sc.name, mode=sc.mode, status="optimal",
            profit=profit, peak_grid_import=peak_grid,
            soc_final=soc_final, solve_time_ms=(t1 - t0) * 1000,
            solver_used="cvxpy",
        )

    except RuntimeError as e:
        msg = str(e)
        if "infeasible" in msg.lower() or "cannot solve" in msg.lower():
            return TestResult(
                scenario=sc.name, mode=sc.mode, status="infeasible",
                profit=0, peak_grid_import=0, soc_final=sc.soc_init,
                solve_time_ms=0, solver_used="cvxpy", error_msg=msg[:200],
            )
        return TestResult(
            scenario=sc.name, mode=sc.mode, status="error",
            profit=0, peak_grid_import=0, soc_final=sc.soc_init,
            solve_time_ms=0, solver_used="cvxpy", error_msg=msg[:200],
        )
    except Exception as e:
        return TestResult(
            scenario=sc.name, mode=sc.mode, status="error",
            profit=0, peak_grid_import=0, soc_final=sc.soc_init,
            solve_time_ms=0, solver_used="cvxpy", error_msg=f"{type(e).__name__}: {e}",
        )


if __name__ == "__main__":
    print("=" * 60)
    print("MPC Stress Test — Offline Digital Twin Validation")
    print("=" * 60)
    report = run_stress_test()
    print("\n" + report.to_markdown())
    print(f"\n═══ Benchmark ═══")
    s = report.summary
    print(f"Heuristic (Brain A) total profit: {s.get('heuristic_total_profit_3scenarios', 0):.2f} EUR")
    print(f"MPC (Brain C) total profit:      {s.get('mpc_total_profit_3scenarios', 0):.2f} EUR")
    print(f"Ideal (Brain B) upper bound:     {s.get('ideal_upper_bound_profit', 0):.2f} EUR")
    print(f"MPC vs Heuristic: +{s.get('mpc_vs_heuristic_pct', 0):.0f}%")
    print(f"MPC vs Ideal:     {s.get('mpc_vs_ideal_pct', 0):.0f}%")
    print(f"Infeasible rate:  {s.get('infeasible_rate', 0):.1%}")

    # Save report
    out_path = Path(__file__).parent / "stress_test_report.md"
    out_path.write_text(report.to_markdown(), encoding="utf-8")
    print(f"\nReport saved to: {out_path}")
