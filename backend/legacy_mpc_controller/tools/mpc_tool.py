"""Wrappers that convert normalized input JSON into MPC output JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from core.mpc_controller import run_controller_from_json


DEFAULT_INPUT_PATH = Path("data/processed/input.json")
DEFAULT_OUTPUT_PATH = Path("data/processed/output.json")


def _schedule_dataframe_to_payload(df: pd.DataFrame) -> Dict[str, Any]:
    """Convert MPC schedule dataframe into a JSON-friendly payload."""

    records = []
    for row in df.itertuples(index=False):
        item: Dict[str, Any] = {}
        for column in df.columns:
            value = getattr(row, column)
            if isinstance(value, pd.Timestamp):
                item[column] = value.isoformat()
            elif pd.isna(value):
                item[column] = None
            elif hasattr(value, "item"):
                item[column] = value.item()
            else:
                item[column] = value
        records.append(item)
    return {"records": records}


def _write_solver_diagnostics(df: pd.DataFrame, output_json: Path) -> Path | None:
    diagnostics = df.attrs.get("solver_diagnostics")
    if not isinstance(diagnostics, dict):
        return None
    diagnostics_path = output_json.with_name("solver_diagnostics.json")
    diagnostics_path.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8")
    return diagnostics_path


def run_mpc_from_json(
    input_json_path: str | Path = DEFAULT_INPUT_PATH,
    output_json_path: str | Path = DEFAULT_OUTPUT_PATH,
    temp_excel_path: Optional[str | Path] = None,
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
    negative_price_policy: Optional[dict[str, Any]] = None,
    self_consumption_policy: Optional[dict[str, Any]] = None,
    pv_headroom_policy: Optional[dict[str, Any]] = None,
    profit_aggressiveness: Optional[str] = None,
    mode_profile_path: Optional[str | Path] = None,
    per_step_settlement_price: Optional[List[float]] = None,
    reserve_soc_windows: Optional[list] = None,
) -> Path:
    """Run the legacy MPC controller and export the result as JSON."""

    output_json = Path(output_json_path)
    output_json.parent.mkdir(parents=True, exist_ok=True)

    excel_output = (
        Path(temp_excel_path)
        if temp_excel_path is not None
        else output_json.with_suffix(".xlsx")
    )
    excel_output.parent.mkdir(parents=True, exist_ok=True)

    schedule = run_controller_from_json(
        input_json_path=input_json_path,
        output_excel_path=excel_output,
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

    payload = _schedule_dataframe_to_payload(schedule)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_solver_diagnostics(schedule, output_json)
    return output_json


__all__ = [
    "DEFAULT_INPUT_PATH",
    "DEFAULT_OUTPUT_PATH",
    "run_mpc_from_json",
]
