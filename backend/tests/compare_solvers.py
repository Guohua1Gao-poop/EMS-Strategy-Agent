"""新老 MPC 求解器对比 + StrategyGuardrail 验证

场景: 套利模式 + 21:00-24:00 SOC >= 70%
对比: legacy solver vs new cvxpy solver
验证: StrategyGuardrail 硬约束检查
"""

from __future__ import annotations

import json, os, sys, time
from pathlib import Path
from typing import Any

# ---- Paths ----
PROJECT_ROOT = Path(os.getcwd())  # backend/
TRANSPLANT = Path(r"c:\Users\admin\Desktop\移植后端ai")

sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "mpc_controller" / "src"))
sys.path.insert(0, str(TRANSPLANT))

import pandas as pd
import numpy as np

from mpc_controller.src.mpc import (
    BESSMPCController, BatteryConfig, MPCConfig, MPCWeights,
    ForecastHorizon, UserIntent, ReserveSOCIntent,
    validate_mpc_result, GuardrailReport,
    solve_validated_input_data, StandardizedInputData,
    PipelineConfig,
)
from mpc_controller.src.mpc.schemas import StandardizedOutputData


def build_battery_from_site_config() -> BatteryConfig:
    """从 HFHYZHEMSV3 站点配置构建电池参数."""
    cfg_path = PROJECT_ROOT.parent / "config" / "site_configs" / "HFHYZHEMSV3.json"
    with open(cfg_path) as f:
        site = json.load(f)
    cap_kwh = site.get("battery_capacity_kwh", 100.0)
    # 假设 500V 标称电压
    voltage_v = 500.0
    cap_ah = cap_kwh * 1000.0 / voltage_v
    return BatteryConfig(
        nominal_capacity_ah=cap_ah,
        nominal_voltage_v=voltage_v,
        soc_min=site.get("soc_min_default", 0.10),
        soc_max=min(site.get("soc_max_default", 1.0), 0.95),
        charge_current_max_a=site.get("p_ch_max_kw", 50.0) * 1000.0 / voltage_v,
        discharge_current_max_a=site.get("p_dis_max_kw", 50.0) * 1000.0 / voltage_v,
        eta_charge=0.95,
        eta_discharge=0.95,
    )


def load_demo_forecast() -> tuple[list[float], list[float], list[float], list[float]]:
    """从最新的 demo EU JSON 加载预报数据."""
    import glob as _glob
    json_files = sorted(
        _glob.glob(str(TRANSPLANT / "var" / "demo_eu_*.json")),
        key=os.path.getmtime, reverse=True,
    )
    with open(json_files[0]) as f:
        data = json.load(f)
    records = data["records"]
    buy_price = [r["price_buy"] for r in records]
    sell_price = [r["price_sell"] for r in records]
    pv_kw = [r["pv_kw"] for r in records]
    load_kw = [r["load_kw"] for r in records]
    return buy_price, sell_price, pv_kw, load_kw


def run_new_cvxpy_solver(
    buy_price: list[float],
    sell_price: list[float],
    pv_kw: list[float],
    load_kw: list[float],
    battery: BatteryConfig,
    initial_soc: float = 0.50,
    soc_window_start_step: int = 84,  # 21:00 at 15-min res
    soc_window_min: float = 0.70,
    mode: str = "profit",
) -> tuple[Any, GuardrailReport | None]:
    """用新的 cvxpy 求解器运行 MPC."""
    n = 96  # 24h at 15-min
    dt = 0.25

    # 根据模式调整权重
    if mode == "profit":
        weights = MPCWeights(
            grid_energy_cost=30.0,
            throughput=0.005,
            smoothness=0.02,
            terminal_soc=10.0,
        )
    elif mode == "lifetime":
        weights = MPCWeights(
            grid_energy_cost=10.0,
            throughput=0.05,
            smoothness=0.10,
            terminal_soc=5.0,
        )
    else:
        weights = MPCWeights()

    config = MPCConfig(
        horizon=n,
        dt_hours=dt,
        battery=battery,
        grid_import_limit_kw=500.0,
        grid_export_limit_kw=100.0,
        block_discharge_during_negative_price=True,
        weights=weights,
        solver="OSQP",
    )

    # 截取/填充到 96 步
    def _pad(seq, target):
        if len(seq) >= target:
            return list(seq[:target])
        return list(seq) + [seq[-1]] * (target - len(seq))

    forecast = ForecastHorizon(
        buy_price=_pad(buy_price, n),
        sell_price=_pad(sell_price, n),
        pv_kw=_pad(pv_kw, n),
        load_kw=_pad(load_kw, n),
    )

    controller = BESSMPCController(config)

    t0 = time.monotonic()
    result = controller.solve_horizon(
        forecast=forecast,
        initial_soc=initial_soc,
        minimum_soc_from_step_override=soc_window_start_step,
        minimum_soc_value_override=soc_window_min,
        terminal_soc_hard_constraint=True,
        terminal_soc_target_override=soc_window_min,
        terminal_soc_target_step_override=n,
    )
    elapsed = time.monotonic() - t0

    # Guardrail 验证
    windows = [(soc_window_start_step, n + 1, 0.70 - 1e-4)]  # 允许 1e-4 的浮点容差
    report = validate_mpc_result(
        result=result,
        config=config,
        forecast=forecast,
        initial_soc=initial_soc,
        user_soc_windows=windows,
    )

    return result, report, elapsed, config


def run_legacy_solver(
    buy_price: list[float],
    sell_price: list[float],
    pv_kw: list[float],
    load_kw: list[float],
    initial_soc: float = 0.50,
) -> pd.DataFrame:
    """用 legacy MPC 求解器运行（当前生产环境）."""
    import importlib.util
    # legacy solver is in 移植后端ai project
    legacy_path = Path(r"c:\Users\admin\Desktop\移植后端ai\Mpc_contorller.py")
    spec = importlib.util.spec_from_file_location("Mpc_contorller", legacy_path)
    mpc_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mpc_mod)
    _run_hierarchical_from_json_impl = mpc_mod._run_hierarchical_from_json_impl

    # 构建最小化 kwargs
    n = 96
    kwargs = {
        "soc_init": initial_soc,
        "soc_min": 0.10,
        "soc_max": 0.95,
        "p_ch_max_kw": 50.0,
        "p_dis_max_kw": 50.0,
        "p_grid_buy_max_kw": 500.0,
        "p_grid_sell_max_kw": 100.0,
        "mode": "profit",
        "horizon": n * 15,  # minutes
        "upper_interval_seconds": 900,
        "upper_horizon_steps": n,
        "w_energy": 1.0,
        "w_smooth": 0.8,
        "w_track_power": 2.0,
        "w_track_soc": 0.2,
        "target_terminal_soc": 0.70,
        "terminal_soc_hard_min_ratio": 0.70,
        "reserve_soc_windows": [{
            "start": "21:00", "end": "24:00",
            "soc_min_pct": 70.0,
        }],
    }
    t0 = time.monotonic()
    df = _run_hierarchical_from_json_impl(**kwargs)
    elapsed = time.monotonic() - t0
    return df, elapsed


def compare_and_print(
    new_result: Any,
    legacy_df: pd.DataFrame,
    new_report: GuardrailReport,
    forecast: Any,
    initial_soc: float,
    target_start: int = 84,
    target_min: float = 0.70,
) -> None:
    """打印对比结果."""

    # ---- 新求解器 hourly summary ----
    new_soc = new_result.soc
    new_ch = new_result.charge_power_kw
    new_dis = new_result.discharge_power_kw
    new_buy = new_result.grid_import_kw
    new_sell = new_result.grid_export_kw

    # ---- Legacy hourly summary ----
    # Aggregate 15-min to hourly
    l_soc = []
    l_ch = []
    l_dis = []
    l_buy = []
    l_sell = []
    time_col = [c for c in legacy_df.columns if 'time' in c.lower()][0]
    for hour in range(15, 24):
        mask = legacy_df[time_col].apply(lambda t: pd.to_datetime(t).hour == hour)
        h_df = legacy_df[mask]
        if len(h_df) > 0:
            l_soc.append(float(h_df['SOC'].iloc[-1]))
            l_ch.append(float(h_df['P_ch_kw'].mean()))
            l_dis.append(float(h_df['P_dis_kw'].mean()))
            l_buy.append(float(h_df['P_buy_kw'].mean()))
            l_sell.append(float(h_df['P_sell_kw'].mean()))
        else:
            l_soc.append(0)
            l_ch.append(0); l_dis.append(0); l_buy.append(0); l_sell.append(0)

    # Aggregate new solver 15-min to hourly (4 steps per hour)
    new_h_soc = []
    new_h_ch = []
    new_h_dis = []
    new_h_buy = []
    new_h_sell = []
    for hour in range(15, 24):
        start_idx = hour * 4
        end_idx = min(start_idx + 4, 96)
        new_h_soc.append(new_soc[end_idx] if end_idx <= len(new_soc) else new_soc[-1])
        new_h_ch.append(np.mean(new_ch[start_idx:end_idx]) if start_idx < len(new_ch) else 0)
        new_h_dis.append(np.mean(new_dis[start_idx:end_idx]) if start_idx < len(new_dis) else 0)
        new_h_buy.append(np.mean(new_buy[start_idx:end_idx]) if start_idx < len(new_buy) else 0)
        new_h_sell.append(np.mean(new_sell[start_idx:end_idx]) if start_idx < len(new_sell) else 0)

    print()
    print("=" * 100)
    print("  新老 MPC 求解器对比: 套利模式 + SOC >= 70% @ 21:00-24:00")
    print("=" * 100)
    print()
    print(f"{'Hour':>6s} | {'LEGACY (当前生产)':>45s} | {'NEW cvxpy (带Guardrail)':>45s}")
    print(f"{'':>6s} | {'SOC':>6s} {'Chg':>6s} {'Dis':>6s} {'Buy':>6s} {'Sell':>6s} {'':>6s} | {'SOC':>6s} {'Chg':>6s} {'Dis':>6s} {'Buy':>6s} {'Sell':>6s} {'Guard':>6s}")
    print("-" * 100)

    for i, hour in enumerate(range(15, 24)):
        marker = "←" if hour == 21 else ""
        # Check new solver SOC against constraint
        new_soc_val = new_h_soc[i] if i < len(new_h_soc) else 0
        guard_flag = "OK" if new_soc_val >= target_min else "FAIL"

        print(
            f"{hour:>2d}:00 {marker:>2s} | "
            f"{l_soc[i]:>6.3f} {l_ch[i]:>6.1f} {l_dis[i]:>6.1f} {l_buy[i]:>6.1f} {l_sell[i]:>6.1f}       | "
            f"{new_soc_val:>6.3f} {new_h_ch[i]:>6.1f} {new_h_dis[i]:>6.1f} {new_h_buy[i]:>6.1f} {new_h_sell[i]:>6.1f} "
            f"{guard_flag:>6s}"
        )

    print("-" * 100)
    print()

    # Guardrail summary
    print("=" * 60)
    print("  StrategyGuardrail 验证结果 (新求解器)")
    print("=" * 60)
    print(f"  {new_report.summary()}")
    if new_report.violations:
        for v in new_report.violations:
            print(f"    [{v.severity.upper()}] {v.path}: {v.message[:120]}")
    print()

    # 关键对比
    l_soc_21 = l_soc[6] if len(l_soc) > 6 else 0  # 21:00 is index 6 (hours 15..23)
    n_soc_21 = new_h_soc[6] if len(new_h_soc) > 6 else 0
    print("=" * 60)
    print("  关键指标对比")
    print("=" * 60)
    print(f"  21:00 SOC (要求 >= 70%):")
    print(f"    Legacy:  {l_soc_21:.1%} {'PASS' if l_soc_21 >= 0.70 else 'FAIL - violation!'}")
    print(f"    New:     {n_soc_21:.1%} {'PASS' if n_soc_21 >= 0.70 else 'FAIL - violation!'}")

    # 计算 17:00-20:00 期间的总买电量
    l_total_buy = sum(l_buy[:4]) * 0.25  # kWh (hourly avg kW * 0.25h per 15-min step * 4 steps)
    n_total_buy = sum(new_h_buy[:4]) * 0.25
    # Actually, hourly avg * 1h = kWh
    l_total_buy_kwh = sum(l_buy[:4])  # 17-20, 4 hours
    n_total_buy_kwh = sum(new_h_buy[:4])
    l_total_dis_kwh = sum(l_dis[:4])
    n_total_dis_kwh = sum(new_h_dis[:4])

    print(f"\n  17:00-20:00 行为对比:")
    print(f"    Legacy  买电: {l_total_buy_kwh:.0f} kWh, 放电: {l_total_dis_kwh:.0f} kWh")
    print(f"    New     买电: {n_total_buy_kwh:.0f} kWh, 放电: {n_total_dis_kwh:.0f} kWh")
    print(f"    差异:        {n_total_buy_kwh - l_total_buy_kwh:+.0f} kWh 买电, "
          f"{n_total_dis_kwh - l_total_dis_kwh:+.0f} kWh 放电")


if __name__ == "__main__":
    print("加载数据...")
    battery = build_battery_from_site_config()
    buy_price, sell_price, pv_kw, load_kw = load_demo_forecast()
    print(f"  电池: {battery.nominal_energy_kwh:.0f} kWh, "
          f"{battery.charge_current_max_a * battery.nominal_voltage_v / 1000:.0f} kW 充放电")
    print(f"  预报: {len(buy_price)} 步 x 15min = {len(buy_price)*15/60:.1f}h")
    print(f"  初始 SOC: 50%")
    print(f"  约束: 21:00-24:00 SOC >= 70% (steps 84-96)")

    # 新求解器
    print("\n[1/2] 运行新 cvxpy 求解器...")
    new_result, report, new_elapsed, config = run_new_cvxpy_solver(
        buy_price, sell_price, pv_kw, load_kw, battery,
        initial_soc=0.50, soc_window_start_step=84, soc_window_min=0.70,
    )
    print(f"  求解状态: {new_result.solver_status}")
    print(f"  耗时: {new_elapsed:.2f}s")
    print(f"  目标值: {new_result.objective_value:.2f}")

    # Legacy 求解器
    print("\n[2/2] 运行 legacy 求解器...")
    try:
        legacy_df, legacy_elapsed = run_legacy_solver(
            buy_price, sell_price, pv_kw, load_kw, initial_soc=0.50,
        )
        print(f"  耗时: {legacy_elapsed:.2f}s")
    except Exception as e:
        print(f"  Legacy 求解器失败: {e}")
        print("  使用汇总表格（从上次 Gateway 运行缓存）")
        import glob as _glob2
        xlsx_files = sorted(
            _glob2.glob(str(TRANSPLANT / "var" / "mpc_output_*.xlsx")),
            key=os.path.getmtime, reverse=True,
        )
        main_files = [f for f in xlsx_files if '_aligned' not in f and '_upper' not in f]
        print(f"  从缓存加载: {main_files[0]}")
        legacy_df = pd.read_excel(main_files[0])
        legacy_elapsed = 0

    # 对比
    compare_and_print(new_result, legacy_df, report, None, 0.50)
