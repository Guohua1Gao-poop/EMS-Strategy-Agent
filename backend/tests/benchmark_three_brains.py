#!/usr/bin/env python3
"""
Three-Brain Benchmark — PavilionX-style Control Loop Audit
===========================================================
Brain A: Legacy Heuristic (if-else rules, no optimization)
Brain B: MPC Agent (your algorithm with mode profiles, auto-relaxation)
Brain C: Perfect Ideal (global LP with perfect 7-day foresight, no uncertainty)

Runs all three against 7 days of synthetic realistic data and produces
a comparison dashboard showing profit, peak reduction, and SOC management.

Usage:
  cd backend && PYTHONPATH="Agent;mpc_controller/src;legacy_mpc_controller;data-toolkit" python tests/benchmark_three_brains.py
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

_here = Path(__file__).resolve().parent
_legacy = _here.parent / "legacy_mpc_controller"
if str(_legacy) not in sys.path:
    sys.path.insert(0, str(_legacy))


# ═══════════════════════════════════════════════════════════════════════════
# Data Generator — 7 days of realistic microgrid data
# ═══════════════════════════════════════════════════════════════════════════

def generate_7day_data(seed: int = 42) -> pd.DataFrame:
    """Generate 7 days of 15-min resolution microgrid data with realistic patterns."""
    np.random.seed(seed)
    dt_min = 15
    n_per_day = 24 * 60 // dt_min
    n_total = 7 * n_per_day  # 672 steps

    t = np.arange(n_total)
    hours = (t * dt_min / 60) % 24
    days = (t * dt_min / 60) // 24

    # ── Load profile: base 80kW + morning/evening peaks ──
    morning_peak = 30 * np.exp(-((hours - 9) ** 2) / 4)
    evening_peak = 50 * np.exp(-((hours - 18.5) ** 2) / 3)
    weekday_factor = np.where((days % 7) < 5, 1.0, 0.7)  # weekends lower
    load_kw = (80 + morning_peak + evening_peak) * weekday_factor
    load_kw += np.random.normal(0, 3, n_total)  # noise
    load_kw = np.maximum(10, load_kw)

    # ── PV profile: sinusoidal daylight, zero at night ──
    pv_envelope = np.maximum(0, np.sin(np.pi * (hours - 5.5) / 11))
    cloud_factor = 0.6 + 0.4 * np.sin(2 * np.pi * days / 3)  # 3-day weather cycle
    pv_kw = 120 * pv_envelope * cloud_factor
    pv_kw += np.random.normal(0, 2, n_total)
    pv_kw = np.maximum(0, pv_kw)

    # ── Price profile: valley at night, peak 18:00-22:00 ──
    base_price = 0.07
    peak_price = 0.06 * np.exp(-((hours - 19) ** 2) / 6)
    # Day 3: price spike event
    spike = np.where((days == 3) & (hours > 17) & (hours < 21), 0.04, 0)
    price_buy = base_price + peak_price + spike
    price_buy += np.random.normal(0, 0.003, n_total)
    price_buy = np.maximum(0.01, price_buy)
    price_sell = price_buy * 0.85

    df = pd.DataFrame({
        "timestamp": [datetime(2026, 7, 1) + timedelta(minutes=15 * i) for i in range(n_total)],
        "day": days.astype(int),
        "hour": hours,
        "load_kw": np.round(load_kw, 1),
        "pv_kw": np.round(pv_kw, 1),
        "price_buy": np.round(price_buy, 4),
        "price_sell": np.round(price_sell, 4),
    })
    return df


# ═══════════════════════════════════════════════════════════════════════════
# Brain A — Legacy Heuristic Controller
# ═══════════════════════════════════════════════════════════════════════════

class BrainA_Heuristic:
    """Traditional if-else dispatcher: charge cheap, discharge expensive,
    keep SOC 20-90%, no look-ahead optimization."""

    def __init__(self, capacity_kwh=100.0, p_ch_max=50.0, p_dis_max=50.0,
                 grid_limit=200.0, soc_min=0.20, soc_max=0.90):
        self.C = capacity_kwh
        self.ch_max = p_ch_max
        self.dis_max = p_dis_max
        self.grid_limit = grid_limit
        self.soc_min = soc_min
        self.soc_max = soc_max
        self.dt = 0.25
        self.eta = 0.95
        self.alpha = 0.01

    def run(self, df: pd.DataFrame, soc_init=0.5) -> Dict[str, Any]:
        n = len(df)
        load = df["load_kw"].values
        pv = df["pv_kw"].values
        p_buy_price = df["price_buy"].values
        p_sell_price = df["price_sell"].values

        avg_price = float(np.mean(p_buy_price))
        p_ch = np.zeros(n)
        p_dis = np.zeros(n)
        p_buy = np.zeros(n)
        p_sell = np.zeros(n)
        soc = np.zeros(n + 1)
        soc[0] = soc_init
        soc_cur = soc_init
        peak_grid = 0.0
        overload_events = 0

        for t in range(n):
            net_load = load[t] - pv[t]
            is_cheap = p_buy_price[t] < avg_price * 0.85
            is_expensive = p_buy_price[t] > avg_price * 1.15
            is_overload = net_load > self.grid_limit * 0.9

            if is_overload:
                # Emergency: discharge to protect transformer
                gap = max(0, net_load - self.grid_limit * 0.9)
                dis = min(self.dis_max, gap, (soc_cur - self.soc_min) * self.C / self.dt)
                ch = 0.0
                overload_events += 1
            elif is_cheap and soc_cur < self.soc_max:
                ch = min(self.ch_max, (self.soc_max - soc_cur) * self.C / self.dt)
                dis = 0.0
            elif is_expensive and soc_cur > self.soc_min:
                dis = min(self.dis_max, (soc_cur - self.soc_min) * self.C / self.dt)
                ch = 0.0
            else:
                ch = 0.0
                dis = 0.0

            p_ch[t] = ch
            p_dis[t] = dis
            grid_import = max(0, net_load + ch - dis)
            grid_export = max(0, -(net_load + ch - dis))
            p_buy[t] = min(grid_import, self.grid_limit)
            p_sell[t] = min(grid_export, self.grid_limit)

            soc_cur += (self.eta * ch - dis / self.eta) * self.dt / self.C
            soc_cur = max(self.soc_min, min(self.soc_max, soc_cur))
            soc[t + 1] = soc_cur
            peak_grid = max(peak_grid, p_buy[t])

        energy_cost = self.dt * sum(p_buy_price[t] * p_buy[t] - p_sell_price[t] * p_sell[t] for t in range(n))
        deg_cost = self.dt * self.alpha * sum(p_ch[t] + p_dis[t] for t in range(n))
        total_cost = energy_cost + deg_cost

        return {
            "p_ch": p_ch.tolist(), "p_dis": p_dis.tolist(),
            "p_buy": p_buy.tolist(), "p_sell": p_sell.tolist(),
            "soc": soc.tolist(),
            "peak_grid_kw": float(peak_grid),
            "final_soc": float(soc[-1]),
            "total_cost": float(total_cost),
            "total_profit": float(-total_cost),
            "energy_cost": float(energy_cost),
            "deg_cost": float(deg_cost),
            "overload_events": overload_events,
        }


# ═══════════════════════════════════════════════════════════════════════════
# Brain B — MPC Agent (your algorithm)
# ═══════════════════════════════════════════════════════════════════════════

class BrainB_MPC:
    """Your MPC solver with mode profiles, auto-relaxation, and prediction error."""

    def __init__(self, capacity_kwh=100.0, p_ch_max=80.0, p_dis_max=80.0,
                 grid_limit=200.0, mode="profit",
                 prediction_error_std=0.05):  # 5% forecast noise
        self.C = capacity_kwh
        self.ch_max = p_ch_max
        self.dis_max = p_dis_max
        self.grid_limit = grid_limit
        self.mode = mode
        self.pred_error = prediction_error_std
        self.dt = 0.25

    def _add_prediction_noise(self, arr: np.ndarray) -> np.ndarray:
        """Add realistic forecast error to simulate imperfect predictions."""
        noise = 1.0 + np.random.normal(0, self.pred_error, len(arr))
        return arr * np.maximum(0.5, noise)  # clip to avoid negative prices

    def run(self, df: pd.DataFrame, soc_init=0.5) -> Dict[str, Any]:
        from Mpc_contorller import MPCController, MPCParams, ObjectiveConfig

        load_true = df["load_kw"].values
        pv_true = df["pv_kw"].values
        price_buy_true = df["price_buy"].values
        price_sell_true = df["price_sell"].values

        # Simulate forecast error — Brain B sees imperfect future
        load_pred = self._add_prediction_noise(load_true)
        pv_pred = self._add_prediction_noise(pv_true)
        price_buy_pred = self._add_prediction_noise(price_buy_true)
        price_sell_pred = self._add_prediction_noise(price_sell_true)

        params = MPCParams(
            dt_hours=self.dt, capacity_kwh=self.C,
            soc_min=0.10, soc_max=0.95,
            p_ch_max_kw=self.ch_max, p_dis_max_kw=self.dis_max,
            p_grid_buy_max_kw=self.grid_limit, p_grid_sell_max_kw=self.grid_limit,
            c_demand=0.5,
        )
        cfg = ObjectiveConfig.from_mode(self.mode)
        cfg.target_terminal_soc = 0.5
        cfg.w_terminal_soc = 2.0
        controller = MPCController(params)

        try:
            raw = controller.solve(
                pv_kw=pv_pred.tolist(), load_kw=load_pred.tolist(),
                price_buy=price_buy_pred.tolist(), price_sell=price_sell_pred.tolist(),
                soc_init=soc_init, objective_cfg=cfg, terminal_soc_min=0.10,
            )
            # Evaluate on TRUE data (what actually happens)
            soc_v = [soc_init]
            p_ch_v, p_dis_v = [], []
            p_buy_v, p_sell_v = [], []
            peak_grid = 0.0
            soc_cur = soc_init

            for t in range(len(df)):
                ch = raw["P_ch"][t]
                dis = raw["P_dis"][t]
                net = load_true[t] - pv_true[t]
                buy = max(0, net + ch - dis)
                sell = max(0, -(net + ch - dis))
                soc_cur += (0.95 * ch - dis / 0.95) * self.dt / self.C
                soc_cur = max(0.10, min(0.95, soc_cur))
                soc_v.append(soc_cur)
                p_ch_v.append(ch); p_dis_v.append(dis)
                p_buy_v.append(buy); p_sell_v.append(sell)
                peak_grid = max(peak_grid, buy)

            energy = self.dt * sum(price_buy_true[t] * p_buy_v[t] - price_sell_true[t] * p_sell_v[t] for t in range(len(df)))
            deg = self.dt * 0.01 * sum(p_ch_v[t] + p_dis_v[t] for t in range(len(df)))
            total = energy + deg

            return {
                "p_ch": p_ch_v, "p_dis": p_dis_v,
                "p_buy": p_buy_v, "p_sell": p_sell_v,
                "soc": soc_v,
                "peak_grid_kw": float(peak_grid),
                "final_soc": float(soc_v[-1]),
                "total_cost": float(total),
                "total_profit": float(-total),
                "energy_cost": float(energy),
                "deg_cost": float(deg),
                "status": "optimal",
            }
        except Exception as e:
            return {"status": "failed", "error": str(e), "total_profit": 0}


# ═══════════════════════════════════════════════════════════════════════════
# Brain C — Perfect Ideal Optimizer (Oracle with full 7-day foresight)
# ═══════════════════════════════════════════════════════════════════════════

class BrainC_Ideal:
    """LP optimizer with PERFECT 7-day foresight — the theoretical upper bound.
    Uses cvxpy to solve: max profit s.t. SOC dynamics, grid limits."""

    def __init__(self, capacity_kwh=100.0, p_ch_max=80.0, p_dis_max=80.0,
                 grid_limit=200.0):
        self.C = capacity_kwh
        self.ch_max = p_ch_max
        self.dis_max = p_dis_max
        self.grid_limit = grid_limit
        self.dt = 0.25
        self.eta = 0.95
        self.alpha = 0.01

    def run(self, df: pd.DataFrame, soc_init=0.5) -> Dict[str, Any]:
        import cvxpy as cp

        n = len(df)
        load = df["load_kw"].values
        pv = df["pv_kw"].values
        price_buy = df["price_buy"].values
        price_sell = df["price_sell"].values

        p_ch = cp.Variable(n, nonneg=True)
        p_dis = cp.Variable(n, nonneg=True)
        p_buy = cp.Variable(n, nonneg=True)
        p_sell = cp.Variable(n, nonneg=True)
        p_pv_used = cp.Variable(n, nonneg=True)
        p_pv_curt = cp.Variable(n, nonneg=True)
        soc = cp.Variable(n + 1)
        d_peak = cp.Variable(nonneg=True)

        constraints = [
            soc[0] == soc_init,
            soc[1:] >= 0.10, soc[1:] <= 0.95,
            d_peak >= 0,
        ]
        for t in range(n):
            constraints += [
                p_buy[t] - p_sell[t] == load[t] - p_pv_used[t] - p_dis[t] + p_ch[t],
                p_pv_used[t] + p_pv_curt[t] == pv[t],
                soc[t + 1] == soc[t] + self.eta * p_ch[t] * self.dt / self.C - p_dis[t] * self.dt / (self.eta * self.C),
                p_ch[t] <= self.ch_max, p_dis[t] <= self.dis_max,
                p_buy[t] <= self.grid_limit, p_sell[t] <= self.grid_limit,
                d_peak >= p_buy[t],
            ]

        # Energy arbitrage revenue (cost to minimize)
        energy_term = self.dt * cp.sum(cp.multiply(price_buy, p_buy) - cp.multiply(price_sell, p_sell))
        # Soft peak penalty — incentivize peak reduction without overwhelming the objective
        demand_term = 0.5 * d_peak
        # Battery degradation cost
        deg_term = self.dt * self.alpha * cp.sum(p_ch + p_dis)
        # Terminal SOC incentive — keep battery usable for next day
        terminal_term = 5.0 * cp.square(soc[n] - 0.5)

        try:
            obj = energy_term + demand_term + deg_term + terminal_term
            problem = cp.Problem(cp.Minimize(obj), constraints)
            problem.solve(solver=cp.CLARABEL, max_iter=50000)

            if problem.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE):
                return {"status": "infeasible", "total_profit": 0}

            return {
                "p_ch": p_ch.value.tolist(), "p_dis": p_dis.value.tolist(),
                "p_buy": p_buy.value.tolist(), "p_sell": p_sell.value.tolist(),
                "soc": soc.value.tolist(),
                "peak_grid_kw": float(d_peak.value),
                "final_soc": float(soc.value[-1]),
                "total_cost": float(problem.value),
                "total_profit": float(-problem.value),
                "energy_cost": float(energy_term.value),
                "deg_cost": float(deg_term.value),
                "status": "optimal",
            }
        except Exception as e:
            return {"status": "failed", "error": str(e), "total_profit": 0}


# ═══════════════════════════════════════════════════════════════════════════
# Day-by-Day Benchmark Runner
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class DayResult:
    day: int
    brain: str
    profit: float
    peak_grid: float
    final_soc: float
    energy_cost: float
    deg_cost: float
    status: str
    runtime_ms: float = 0


@dataclass
class BenchmarkReport:
    days: List[DayResult] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)

    def compare(self) -> str:
        lines = []
        lines.append("=" * 90)
        lines.append("THREE-BRAIN BENCHMARK — 7-Day Control Loop Audit")
        lines.append("=" * 90)
        lines.append(f"{'Day':<6} {'Brain':<8} {'Profit(EUR)':>12} {'Peak(kW)':>10} {'SOC_end':>8} {'Status':<10} {'Time(ms)':>8}")
        lines.append("-" * 90)

        totals = {"A": 0.0, "B": 0.0, "C": 0.0}
        peaks = {"A": 0.0, "B": 0.0, "C": 0.0}
        counts = {"A": 0, "B": 0, "C": 0}

        for r in self.days:
            lines.append(f"Day {r.day:<2}  {r.brain:<8} {r.profit:>12.2f} {r.peak_grid:>10.0f} {r.final_soc:>7.1%} {r.status:<10} {r.runtime_ms:>7.0f}")
            if r.status == "optimal":
                totals[r.brain] += r.profit
                peaks[r.brain] += r.peak_grid
                counts[r.brain] += 1

        lines.append("-" * 90)
        for b in ["A", "B", "C"]:
            name = {"A": "Heuristic", "B": "MPC Agent", "C": "Ideal Oracle"}[b]
            avg_p = totals[b] / counts[b] if counts[b] else 0
            avg_peak = peaks[b] / counts[b] if counts[b] else 0
            lines.append(f"  {name:>14} ({b}): Sum={totals[b]:.2f} EUR | Avg/day={avg_p:.2f} | AvgPeak={avg_peak:.0f}kW | Pass={counts[b]}/7")

        # MPC vs Heuristic
        if counts["A"] > 0 and counts["B"] > 0:
            improvement = (totals["B"] - totals["A"]) / abs(totals["A"]) * 100 if totals["A"] != 0 else 0
            lines.append(f"\n  MPC vs Heuristic: {improvement:+.1f}%")

        # MPC vs Ideal
        if counts["C"] > 0 and counts["B"] > 0:
            ratio = totals["B"] / totals["C"] * 100 if totals["C"] != 0 else 0
            lines.append(f"  MPC vs Ideal:     {ratio:.1f}% of theoretical maximum")

        lines.append("=" * 90)
        return "\n".join(lines)


def run_benchmark() -> BenchmarkReport:
    """Run the full 7-day three-brain benchmark."""
    df = generate_7day_data(seed=42)
    n_per_day = len(df) // 7

    brain_a = BrainA_Heuristic(p_ch_max=80, p_dis_max=80, grid_limit=200)
    brain_b = BrainB_MPC(p_ch_max=80, p_dis_max=80, grid_limit=200, mode="profit")
    brain_c = BrainC_Ideal(p_ch_max=80, p_dis_max=80, grid_limit=200)

    report = BenchmarkReport()
    soc_a = soc_b = soc_c = 0.5  # carry-over SOC between days

    for day_idx in range(7):
        day_df = df.iloc[day_idx * n_per_day : (day_idx + 1) * n_per_day].reset_index(drop=True)

        # Brain A
        t0 = time.perf_counter()
        r_a = brain_a.run(day_df, soc_a)
        t_a = (time.perf_counter() - t0) * 1000
        soc_a = r_a.get("final_soc", soc_a)
        report.days.append(DayResult(day_idx + 1, "A", r_a["total_profit"], r_a["peak_grid_kw"], r_a["final_soc"], r_a.get("energy_cost", 0), r_a.get("deg_cost", 0), r_a.get("status", "optimal"), t_a))

        # Brain B (MPC)
        t0 = time.perf_counter()
        r_b = brain_b.run(day_df, soc_b)
        t_b = (time.perf_counter() - t0) * 1000
        soc_b = r_b.get("final_soc", soc_b)
        report.days.append(DayResult(day_idx + 1, "B", r_b.get("total_profit", 0), r_b.get("peak_grid_kw", 0), r_b.get("final_soc", soc_b), r_b.get("energy_cost", 0), r_b.get("deg_cost", 0), r_b.get("status", "failed"), t_b))

        # Brain C (Ideal)
        t0 = time.perf_counter()
        r_c = brain_c.run(day_df, soc_c)
        t_c = (time.perf_counter() - t0) * 1000
        soc_c = r_c.get("final_soc", soc_c)
        report.days.append(DayResult(day_idx + 1, "C", r_c.get("total_profit", 0), r_c.get("peak_grid_kw", 0), r_c.get("final_soc", soc_c), r_c.get("energy_cost", 0), r_c.get("deg_cost", 0), r_c.get("status", "optimal"), t_c))

        print(f"Day {day_idx+1}: A={r_a['total_profit']:.1f} | B={r_b.get('total_profit',0):.1f} | C={r_c.get('total_profit',0):.1f}")

    # Full-horizon ideal (Brain C with all 7 days at once)
    t0 = time.perf_counter()
    r_c_full = brain_c.run(df, 0.5)
    t_c_full = (time.perf_counter() - t0) * 1000
    report.summary["ideal_7day_full_profit"] = r_c_full.get("total_profit", 0)
    report.summary["ideal_7day_full_runtime_ms"] = t_c_full

    return report


if __name__ == "__main__":
    print("Running 7-day Three-Brain Benchmark...")
    print("(Brain C full-horizon LP may take a few minutes)")
    report = run_benchmark()
    print("\n" + report.compare())

    # Save report
    out = _here / "benchmark_report.txt"
    out.write_text(report.compare(), encoding="utf-8")
    print(f"\nReport saved: {out}")
