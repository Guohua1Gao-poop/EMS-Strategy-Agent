"""Thin adapter over the legacy MPC controller module."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from Mpc_contorller import run_hierarchical_from_json


def run_controller_from_json(
    input_json_path: str | Path,
    output_excel_path: str | Path,
    soc_init: float = 0.5,
    soc_min: Optional[float] = None,
    soc_max: Optional[float] = None,
    horizon: Optional[int] = None,
    mode: str = "profit",
    target_terminal_soc: Optional[float] = None,
    terminal_soc_hard_min_ratio: Optional[float] = None,
    p_ch_max_kw: Optional[float] = None,
    p_dis_max_kw: Optional[float] = None,
    p_grid_buy_max_kw: Optional[float] = None,
    p_grid_sell_max_kw: Optional[float] = None,
    demand_charge_rate: Optional[float] = None,
    negative_price_policy: Optional[dict] = None,
    self_consumption_policy: Optional[dict] = None,
    pv_headroom_policy: Optional[dict] = None,
    profit_aggressiveness: Optional[str] = None,
    mode_profile_path: Optional[str | Path] = None,
    per_step_settlement_price: Optional[list] = None,
    reserve_soc_windows: Optional[list] = None,
) -> pd.DataFrame:
    """Run the existing MPC controller from a normalized input JSON file."""

    return run_hierarchical_from_json(
        normalized_json_path=Path(input_json_path),
        output_path=Path(output_excel_path),
        soc_init=soc_init,
        soc_min=soc_min,
        soc_max=soc_max,
        horizon=horizon,
        mode=mode,
        target_terminal_soc=target_terminal_soc,
        terminal_soc_hard_min_ratio=terminal_soc_hard_min_ratio,
        p_ch_max_kw=p_ch_max_kw,
        p_dis_max_kw=p_dis_max_kw,
        p_grid_buy_max_kw=p_grid_buy_max_kw,
        p_grid_sell_max_kw=p_grid_sell_max_kw,
        demand_charge_rate=demand_charge_rate,
        negative_price_policy=negative_price_policy,
        self_consumption_policy=self_consumption_policy,
        pv_headroom_policy=pv_headroom_policy,
        profit_aggressiveness=profit_aggressiveness,
        mode_profile_path=mode_profile_path,
        per_step_settlement_price=per_step_settlement_price,
        reserve_soc_windows=reserve_soc_windows,
    )
