# -*- coding: utf-8 -*-
"""
Run LP-based battery MPC from forecast Excel data.

Input template (same directory):
    mpc_input_template.xlsx
Sheet:
    MPC_Input
Required columns:
    time, pv(kW), load(kW), price_buy($/kWh), price_sell($/kWh)
"""

from __future__ import annotations

import argparse
import json
import warnings
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cvxpy as cp
import numpy as np
import pandas as pd

from config.mode_profiles import DEFAULT_PROFILE_PATH, ModeProfileLoader


_SOLVER_PRIORITY = ("CLARABEL", "OSQP", "SCS", "SCIPY")
_SOLVER_DIAGNOSTICS_STACK: List[Dict[str, Any]] = []


def _solver_options(solver: str) -> Dict[str, Any]:
    if solver == "OSQP":
        return {"max_iter": 50000, "eps_abs": 1e-6, "eps_rel": 1e-6, "polish": True}
    if solver == "SCS":
        return {"max_iters": 250000, "eps": 1e-5}
    return {}


def _installed_solver_candidates(explicit_solver: Optional[str] = None) -> Tuple[List[str], List[str]]:
    installed = set(cp.installed_solvers())
    desired = [explicit_solver] if explicit_solver else list(_SOLVER_PRIORITY)
    candidates: List[str] = []
    skipped: List[str] = []
    for solver in desired:
        if not solver:
            continue
        if solver in installed:
            candidates.append(solver)
        else:
            skipped.append(solver)
    return candidates, skipped


def _record_solver_attempt(purpose: str, attempt: Dict[str, Any]) -> None:
    if not _SOLVER_DIAGNOSTICS_STACK:
        return
    current = _SOLVER_DIAGNOSTICS_STACK[-1]
    current.setdefault("attempts", []).append({"purpose": purpose, **attempt})


def _solver_stats(problem: cp.Problem) -> Dict[str, Any]:
    stats = getattr(problem, "solver_stats", None)
    return {
        "solver_name": getattr(stats, "solver_name", None),
        "num_iters": getattr(stats, "num_iters", None),
        "solve_time": getattr(stats, "solve_time", None),
    }


def _solve_problem_with_policy(
    problem: cp.Problem,
    purpose: str,
    solver: Optional[str] = None,
) -> Dict[str, Any]:
    candidates, skipped = _installed_solver_candidates(solver)
    for skipped_solver in skipped:
        _record_solver_attempt(
            purpose,
            {"solver": skipped_solver, "status": "skipped", "reason": "solver is not installed"},
        )
    if not candidates:
        installed = ", ".join(cp.installed_solvers())
        requested = solver or ", ".join(_SOLVER_PRIORITY)
        raise RuntimeError(f"No installed MPC solver is available. requested={requested}; installed={installed}")

    last_error: Exception | None = None
    last_status: str | None = None
    inaccurate_attempts: List[str] = []
    for candidate in candidates:
        options = _solver_options(candidate)
        attempt: Dict[str, Any] = {"solver": candidate, "options": options}
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                problem.solve(solver=candidate, **options)
            attempt.update(
                {
                    "status": problem.status,
                    "value": None if problem.value is None else float(problem.value),
                    "stats": _solver_stats(problem),
                    "warnings": [str(item.message) for item in caught],
                }
            )
            _record_solver_attempt(purpose, attempt)
            last_status = str(problem.status)
            if problem.status == cp.OPTIMAL:
                return attempt
            if problem.status == cp.OPTIMAL_INACCURATE:
                inaccurate_attempts.append(candidate)
                continue
        except Exception as exc:
            last_error = exc
            attempt.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
            _record_solver_attempt(purpose, attempt)

    if inaccurate_attempts:
        raise RuntimeError(
            f"MPC solve reached only inaccurate solutions for {purpose}: {inaccurate_attempts}. "
            f"last_status={last_status}, last_error={last_error}"
        )
    raise RuntimeError(f"MPC solve failed for {purpose}. last_status={last_status}, last_error={last_error}")


def _summarize_solver_diagnostics(raw: Dict[str, Any]) -> Dict[str, Any]:
    attempts = list(raw.get("attempts", []))
    accepted = [
        {
            "purpose": item.get("purpose"),
            "solver": item.get("solver"),
            "status": item.get("status"),
            "stats": item.get("stats"),
        }
        for item in attempts
        if item.get("status") == cp.OPTIMAL
    ]
    statuses = Counter(str(item.get("status")) for item in attempts)
    solver_statuses = Counter(f"{item.get('solver')}:{item.get('status')}" for item in attempts)
    captured_warnings = [
        {
            "purpose": item.get("purpose"),
            "solver": item.get("solver"),
            "warning": warning,
        }
        for item in attempts
        for warning in item.get("warnings", [])
    ]
    upper = [item for item in accepted if str(item.get("purpose", "")).startswith("upper")]
    lower = [item for item in accepted if str(item.get("purpose", "")).startswith("lower")]
    return {
        "policy": {
            "priority": list(_SOLVER_PRIORITY),
            "installed": list(cp.installed_solvers()),
            "accept_statuses": [cp.OPTIMAL],
        },
        "summary": {
            "attempt_count": len(attempts),
            "accepted_count": len(accepted),
            "status_counts": dict(statuses),
            "solver_status_counts": dict(solver_statuses),
            "captured_warning_count": len(captured_warnings),
        },
        "upper": upper,
        "lower": {
            "accepted_count": len(lower),
            "status_counts": dict(Counter(str(item.get("status")) for item in lower)),
            "solvers": dict(Counter(str(item.get("solver")) for item in lower)),
        },
        "captured_warnings": captured_warnings,
        "attempts": attempts,
    }


@contextmanager
def _solver_diagnostics_context() -> Any:
    diagnostics: Dict[str, Any] = {"attempts": []}
    _SOLVER_DIAGNOSTICS_STACK.append(diagnostics)
    try:
        yield diagnostics
    finally:
        _SOLVER_DIAGNOSTICS_STACK.pop()


def _excel_safe_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    columns = []
    converted = []
    for index in range(len(df.columns)):
        series = df.iloc[:, index]
        columns.append(df.columns[index])
        if pd.api.types.is_datetime64_any_dtype(series):
            if getattr(series.dt, "tz", None) is not None:
                series = series.dt.tz_localize(None)
            converted.append(series.reset_index(drop=True))
            continue
        if series.dtype == "object":
            series = series.map(_excel_safe_value)
        converted.append(series.reset_index(drop=True))
    safe = pd.concat(converted, axis=1)
    safe.columns = columns
    return safe


def _excel_safe_value(value: object) -> object:
    if isinstance(value, pd.Timestamp):
        if value.tzinfo is not None:
            return value.tz_localize(None)
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.replace(tzinfo=None)
    return value


def _write_excel_safe(df: pd.DataFrame, output_path: Path) -> None:
    _excel_safe_dataframe(df).to_excel(output_path, index=False)


def _bool_value(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on", "enabled"}:
        return True
    if text in {"0", "false", "no", "n", "off", "disabled"}:
        return False
    return default


def _price_vector_for_horizon(
    values: Optional[List[float]],
    horizon: int,
    fallback: Any,
    label: str,
) -> Any:
    if not values:
        return fallback
    try:
        prices = [float(item) for item in values]
    except (TypeError, ValueError) as exc:
        warnings.warn(f"Ignoring invalid {label}: {exc}")
        return fallback
    if len(prices) != horizon:
        warnings.warn(f"Ignoring {label}: expected {horizon} values, got {len(prices)}.")
        return fallback
    return prices


def _slice_price_vector(values: Optional[List[float]], start: int, length: int) -> Optional[List[float]]:
    if not values:
        return None
    try:
        prices = [float(item) for item in values]
    except (TypeError, ValueError) as exc:
        warnings.warn(f"Ignoring invalid per_step_settlement_price: {exc}")
        return None
    end = start + length
    if start < 0 or length <= 0 or end > len(prices):
        warnings.warn(
            f"Ignoring per_step_settlement_price segment: start={start}, length={length}, available={len(prices)}."
        )
        return None
    return prices[start:end]


def _lower_plan_settlement_prices(values: Optional[List[float]], plan_steps: int) -> Optional[List[float]]:
    if not values:
        return None
    try:
        prices = [float(item) for item in values]
    except (TypeError, ValueError) as exc:
        warnings.warn(f"Ignoring invalid per_step_settlement_price for lower layer: {exc}")
        return None
    if len(prices) < plan_steps:
        warnings.warn(
            "Ignoring per_step_settlement_price for lower layer: "
            f"expected at least {plan_steps} lower-step values, got {len(prices)}."
        )
        return None
    if len(prices) > plan_steps:
        return prices[:plan_steps]
    return prices


def _high_pv_indices(pv_kw: List[float], threshold_kw: Optional[float] = None) -> List[int]:
    if not pv_kw:
        return []
    values = [max(0.0, float(value)) for value in pv_kw]
    max_pv = max(values)
    if max_pv <= 0:
        return []
    if threshold_kw is None:
        positive = [value for value in values if value > 0]
        if not positive:
            return []
        threshold_kw = max(0.5 * max_pv, float(np.percentile(positive, 70)))
    return [idx for idx, value in enumerate(values) if value >= float(threshold_kw)]


def _pv_headroom_target_steps(
    pv_kw: List[float],
    *,
    dt_hours: float,
    lookahead_hours: float,
    threshold_kw: Optional[float],
) -> List[int]:
    high = _high_pv_indices(pv_kw, threshold_kw)
    if not high or dt_hours <= 0 or lookahead_hours <= 0:
        return []
    lookahead_steps = max(1, int(round(lookahead_hours / dt_hours)))
    targets: set[int] = set()
    n = len(pv_kw)
    window_starts: List[int] = []
    previous = None
    for idx in high:
        if previous is None or idx != previous + 1:
            window_starts.append(idx)
        previous = idx
    for start_idx in window_starts:
        start = max(0, start_idx - lookahead_steps)
        for step in range(start, start_idx):
            if 0 <= step < n:
                targets.add(step + 1)
    return sorted(targets)


def _net_executable_battery_power(charge_kw: float, discharge_kw: float) -> Tuple[float, float]:
    net_discharge = max(0.0, float(discharge_kw)) - max(0.0, float(charge_kw))
    if net_discharge > 1e-9:
        return 0.0, net_discharge
    if net_discharge < -1e-9:
        return -net_discharge, 0.0
    return 0.0, 0.0


def _sanitize_dispatch_step(
    *,
    load_kw: float,
    pv_kw: float,
    price_buy: float,
    price_sell: float,
    p_ch_kw: float,
    p_dis_kw: float,
    soc_now: float,
    params: "MPCParams",
    negative_price_policy: Optional["NegativePricePolicy"] = None,
) -> Dict[str, float]:
    p_ch, p_dis = _net_executable_battery_power(p_ch_kw, p_dis_kw)
    p_ch = min(max(0.0, p_ch), float(params.p_ch_max_kw))
    p_dis = min(max(0.0, p_dis), float(params.p_dis_max_kw))
    if p_ch > 0 and params.dt_hours > 0:
        max_charge_by_soc = max(0.0, (float(params.soc_max) - float(soc_now)) * params.capacity_kwh / (params.eta_c * params.dt_hours))
        p_ch = min(p_ch, max_charge_by_soc)
    if p_dis > 0 and params.dt_hours > 0:
        max_dis_by_soc = max(0.0, (float(soc_now) - float(params.soc_min)) * params.eta_d * params.capacity_kwh / params.dt_hours)
        p_dis = min(p_dis, max_dis_by_soc)

    neg_policy = negative_price_policy or NegativePricePolicy()
    sell_cap = float(params.p_grid_sell_max_kw)
    if neg_policy.enabled:
        if float(price_sell) <= 0 and not neg_policy.export_when_sell_price_negative:
            sell_cap = 0.0
        elif float(price_buy) < 0 and not neg_policy.allow_grid_resale_arbitrage:
            pv_surplus_limit = max(0.0, float(pv_kw) - float(load_kw))
            sell_cap = min(sell_cap, pv_surplus_limit + p_dis)

    # Battery discharge cannot be curtailed. If netting would create more non-PV
    # surplus than the export channel can absorb, reduce discharge first.
    p_dis = min(p_dis, max(0.0, float(load_kw) + p_ch + sell_cap))

    soc_next = float(soc_now) + params.eta_c * p_ch * params.dt_hours / params.capacity_kwh
    soc_next -= p_dis * params.dt_hours / (params.eta_d * params.capacity_kwh)
    soc_next = min(max(soc_next, float(params.soc_min)), float(params.soc_max))

    net_load_after_battery = float(load_kw) - p_dis + p_ch
    pv_available = max(0.0, float(pv_kw))
    if net_load_after_battery >= pv_available:
        p_pv_used = pv_available
        p_pv_curt = 0.0
        p_sell = 0.0
        p_buy = net_load_after_battery - pv_available
    elif net_load_after_battery >= 0:
        pv_surplus = pv_available - net_load_after_battery
        p_sell = min(max(0.0, sell_cap), pv_surplus)
        p_pv_used = net_load_after_battery + p_sell
        p_pv_curt = pv_available - p_pv_used
        p_buy = 0.0
    else:
        non_pv_surplus = -net_load_after_battery
        p_sell = min(max(0.0, sell_cap), non_pv_surplus + pv_available)
        p_pv_used = min(pv_available, max(0.0, p_sell - non_pv_surplus))
        p_pv_curt = pv_available - p_pv_used
        p_buy = 0.0

    return {
        "P_ch_kw": max(0.0, p_ch),
        "P_dis_kw": max(0.0, p_dis),
        "P_buy_kw": max(0.0, p_buy),
        "P_sell_kw": max(0.0, p_sell),
        "P_pv_used_kw": max(0.0, p_pv_used),
        "P_pv_curt_kw": max(0.0, p_pv_curt),
        "P_grid_kw": max(0.0, p_buy) - max(0.0, p_sell),
        "SOC_next": soc_next,
        "P_bat_kw": max(0.0, p_dis) - max(0.0, p_ch),
    }


@dataclass
class MPCParams:
    dt_hours: float = 0.25
    capacity_kwh: float = 100.0
    soc_min: float = 0.2
    soc_max: float = 0.9
    p_ch_max_kw: float = 50.0
    p_dis_max_kw: float = 50.0
    p_grid_buy_max_kw: float = 100.0
    p_grid_sell_max_kw: float = 100.0
    eta_c: float = 0.95
    eta_d: float = 0.95
    alpha: float = 0.01
    c_demand: float = 10.0
    demand_base_kw: float = 0.0
    c_pv_curtail: float = 0.05
    action_threshold_kw: float = 0.01
    # Per-window SOC reserve constraints: [(start_hour, end_hour, min_soc_ratio), ...]
    reserve_soc_windows: list = None

    def __post_init__(self):
        if self.reserve_soc_windows is None:
            self.reserve_soc_windows = []


@dataclass
class ObjectiveConfig:
    mode: str = "profit"
    w_energy: float = 1.0
    w_demand: float = 1.0
    w_degradation: float = 1.0
    w_terminal_soc: float = 0.0
    w_pv_curtail: float = 1.0
    target_terminal_soc: Optional[float] = None
    soc_min_override: Optional[float] = None
    soc_max_override: Optional[float] = None
    alpha_scale: float = 1.0
    demand_scale: float = 1.0

    @staticmethod
    def from_mode(mode: str, profile_path: Optional[str | Path] = None) -> "ObjectiveConfig":
        mode_l = mode.lower()
        profile = ModeProfileLoader.get(mode_l, profile_path or DEFAULT_PROFILE_PATH)
        if profile is not None:
            return ObjectiveConfig(
                mode=profile.mode,
                w_energy=profile.w_energy,
                w_demand=profile.w_demand,
                w_degradation=profile.w_degradation,
                w_terminal_soc=profile.w_terminal_soc,
                w_pv_curtail=profile.w_pv_curtail,
                target_terminal_soc=profile.target_terminal_soc,
                soc_min_override=profile.soc_min_override,
                soc_max_override=profile.soc_max_override,
                alpha_scale=profile.alpha_scale,
                demand_scale=profile.demand_scale,
            )
        return ObjectiveConfig._legacy_from_mode(mode_l)

    @staticmethod
    def _legacy_from_mode(mode: str) -> "ObjectiveConfig":
        presets = {
            # Profit first: keep economics terms active, degradation as base alpha.
            "profit": ObjectiveConfig(
                mode="profit",
                w_energy=1.0,
                w_demand=1.0,
                w_degradation=1.0,
                w_terminal_soc=0.0,
                w_pv_curtail=1.0,
                target_terminal_soc=None,
            ),
            # Lifetime first: strongly suppress throughput and keep SOC reserve.
            "lifetime": ObjectiveConfig(
                mode="lifetime",
                w_energy=0.6,
                w_demand=1.0,
                w_degradation=8.0,
                w_terminal_soc=2.0,
                w_pv_curtail=1.0,
                target_terminal_soc=0.6,
            ),
            # Balanced: moderate tradeoff.
            "balanced": ObjectiveConfig(
                mode="balanced",
                w_energy=1.0,
                w_demand=1.0,
                w_degradation=2.0,
                w_terminal_soc=0.6,
                w_pv_curtail=1.0,
                target_terminal_soc=0.5,
            ),
            # Peak shaving priority.
            "peak_shaving": ObjectiveConfig(
                mode="peak_shaving",
                w_energy=0.9,
                w_demand=3.0,
                w_degradation=1.5,
                w_terminal_soc=0.4,
                w_pv_curtail=1.0,
                target_terminal_soc=0.5,
            ),
        }
        if mode not in presets:
            supported = ", ".join(sorted(presets))
            raise ValueError(f"Unsupported mode '{mode}'. Supported: {supported}")
        return presets[mode]


@dataclass
class NegativePricePolicy:
    enabled: bool = False
    allow_grid_charging: bool = True
    target_soc_max: float = 0.9
    block_discharge_during_negative_price: bool = True
    allow_grid_resale_arbitrage: bool = False
    export_when_sell_price_negative: bool = False
    target_soc_weight: float = 0.6
    charge_to_soc: Optional[float] = None
    min_charge_kw: float = 0.0
    min_charge_kw_ratio: float = 0.0
    force_charge_when_negative: bool = False
    charge_priority_weight: float = 0.0

    @staticmethod
    def from_payload(payload: Optional[Dict[str, Any]]) -> "NegativePricePolicy":
        if not isinstance(payload, dict) or not _bool_value(payload.get("enabled"), False):
            return NegativePricePolicy()
        target_soc = max(0.0, min(1.0, float(payload.get("target_soc_max", 0.9))))
        charge_to_soc_raw = payload.get("charge_to_soc", payload.get("negative_price_target_soc", target_soc))
        charge_to_soc = max(0.0, min(1.0, float(charge_to_soc_raw)))
        return NegativePricePolicy(
            enabled=True,
            allow_grid_charging=_bool_value(payload.get("allow_grid_charging"), True),
            target_soc_max=target_soc,
            block_discharge_during_negative_price=_bool_value(
                payload.get("block_discharge_during_negative_price"), True
            ),
            allow_grid_resale_arbitrage=_bool_value(payload.get("allow_grid_resale_arbitrage"), False),
            export_when_sell_price_negative=_bool_value(payload.get("export_when_sell_price_negative"), False),
            target_soc_weight=max(0.0, float(payload.get("target_soc_weight", 0.6))),
            charge_to_soc=charge_to_soc,
            min_charge_kw=max(0.0, float(payload.get("min_charge_kw", 0.0) or 0.0)),
            min_charge_kw_ratio=max(0.0, float(payload.get("min_charge_kw_ratio", 0.0) or 0.0)),
            force_charge_when_negative=_bool_value(payload.get("force_charge_when_negative"), False),
            charge_priority_weight=max(0.0, float(payload.get("charge_priority_weight", 0.0) or 0.0)),
        )


@dataclass
class SelfConsumptionPolicy:
    enabled: bool = False
    export_penalty_weight: float = 0.0
    pv_curtail_penalty: float = 0.0
    grid_charge_allowed: bool = True  # False = forbid grid charging globally

    @staticmethod
    def from_payload(payload: Optional[Dict[str, Any]]) -> "SelfConsumptionPolicy":
        if not isinstance(payload, dict) or not _bool_value(payload.get("enabled"), False):
            return SelfConsumptionPolicy()
        return SelfConsumptionPolicy(
            enabled=True,
            export_penalty_weight=max(0.0, float(payload.get("export_penalty_weight", 0.0) or 0.0)),
            pv_curtail_penalty=max(0.0, float(payload.get("pv_curtail_penalty", 0.0) or 0.0)),
            grid_charge_allowed=_bool_value(payload.get("grid_charge_allowed"), True),
        )


@dataclass
class PVHeadroomPolicy:
    enabled: bool = False
    lookahead_hours: float = 4.0
    target_headroom_soc: float = 0.6
    headroom_weight: float = 80.0
    pv_window_threshold_kw: Optional[float] = None

    @staticmethod
    def from_payload(payload: Optional[Dict[str, Any]]) -> "PVHeadroomPolicy":
        if not isinstance(payload, dict) or not _bool_value(payload.get("enabled"), False):
            return PVHeadroomPolicy()
        threshold = payload.get("pv_window_threshold_kw")
        return PVHeadroomPolicy(
            enabled=True,
            lookahead_hours=max(0.0, float(payload.get("lookahead_hours", 4.0) or 4.0)),
            target_headroom_soc=max(0.0, min(1.0, float(payload.get("target_headroom_soc", 0.6) or 0.6))),
            headroom_weight=max(0.0, float(payload.get("headroom_weight", 80.0) or 80.0)),
            pv_window_threshold_kw=None if threshold in (None, "") else max(0.0, float(threshold)),
        )


@dataclass
class HierarchicalConfig:
    # Upper layer (planning)
    upper_interval_seconds: int = 900  # 15 min
    upper_horizon_steps: Optional[int] = 96  # 24h at 15 min
    # Lower layer (tracking/execution)
    lower_interval_seconds: int = 30
    lower_horizon_steps: int = 20  # 10 min at 30 s
    lower_exec_steps: Optional[int] = None
    # Tracking/smoothing weights
    w_track_power: float = 2.0
    w_track_soc: float = 0.2
    w_smooth: float = 0.8
    # Optional deadband to avoid tiny actions
    action_deadband_kw: float = 0.2


class MPCController:
    def __init__(self, params: MPCParams):
        self.params = params

    def solve(
        self,
        pv_kw: List[float],
        load_kw: List[float],
        price_buy: List[float],
        price_sell: List[float],
        soc_init: float,
        objective_cfg: Optional[ObjectiveConfig] = None,
        terminal_soc_min: Optional[float] = None,
        terminal_soc_max: Optional[float] = None,
        solver: Optional[str] = None,
        negative_price_policy: Optional[NegativePricePolicy] = None,
        self_consumption_policy: Optional[SelfConsumptionPolicy] = None,
        pv_headroom_policy: Optional[PVHeadroomPolicy] = None,
        per_step_settlement_price: Optional[List[float]] = None,
        time_index: Optional[List[Any]] = None,
    ) -> Dict[str, List[float]]:
        n = len(pv_kw)
        if n == 0:
            raise ValueError("Input forecast is empty.")
        if not (len(load_kw) == len(price_buy) == len(price_sell) == n):
            raise ValueError("Input lengths mismatch.")
        if not (self.params.soc_min <= soc_init <= self.params.soc_max):
            raise ValueError("soc_init is out of SOC limits.")
        cfg = objective_cfg or ObjectiveConfig.from_mode("profit")
        neg_policy = negative_price_policy or NegativePricePolicy()
        self_policy = self_consumption_policy or SelfConsumptionPolicy()
        headroom_policy = pv_headroom_policy or PVHeadroomPolicy()

        base_limit = float(self.params.p_grid_buy_max_kw)
        try:
            return self._solve_inner(
                pv_kw=pv_kw, load_kw=load_kw,
                price_buy=price_buy, price_sell=price_sell,
                soc_init=soc_init, cfg=cfg,
                terminal_soc_min=terminal_soc_min,
                terminal_soc_max=terminal_soc_max,
                solver=solver,
                neg_policy=neg_policy,
                self_policy=self_policy,
                headroom_policy=headroom_policy,
                per_step_settlement_price=per_step_settlement_price,
                grid_buy_limit=base_limit,
                purpose=f"upper_plan_g{base_limit:.0f}",
                time_index=time_index,
            )
        except RuntimeError as exc:
            raise RuntimeError(
                f"MPC solve failed with grid import hard cap kept at {base_limit:.0f} kW. "
                f"last_error={exc}"
            ) from exc

    def _solve_inner(
        self,
        pv_kw, load_kw, price_buy, price_sell, soc_init,
        cfg, terminal_soc_min, terminal_soc_max, solver,
        neg_policy, self_policy, headroom_policy,
        per_step_settlement_price, grid_buy_limit, purpose, time_index,
    ):
        n = len(pv_kw)
        p = self.params

        p_ch = cp.Variable(n, nonneg=True)
        p_dis = cp.Variable(n, nonneg=True)
        p_buy = cp.Variable(n, nonneg=True)
        p_sell = cp.Variable(n, nonneg=True)
        p_pv_used = cp.Variable(n, nonneg=True)
        p_pv_curt = cp.Variable(n, nonneg=True)
        soc = cp.Variable(n + 1)
        d_peak = cp.Variable(nonneg=True)

        negative_soc_gap = None
        negative_charge_gap = None
        if (
            neg_policy.enabled
            and any(float(value) < 0 for value in price_buy)
            and (neg_policy.target_soc_weight > 0 or neg_policy.charge_priority_weight > 0 or neg_policy.force_charge_when_negative)
        ):
            negative_soc_gap = cp.Variable(n, nonneg=True)
            if neg_policy.charge_priority_weight > 0 or neg_policy.force_charge_when_negative:
                negative_charge_gap = cp.Variable(n, nonneg=True)
        headroom_gap = None
        headroom_target_steps = _pv_headroom_target_steps(
            pv_kw, dt_hours=p.dt_hours,
            lookahead_hours=headroom_policy.lookahead_hours,
            threshold_kw=headroom_policy.pv_window_threshold_kw,
        ) if headroom_policy.enabled and headroom_policy.headroom_weight > 0 else []
        if headroom_target_steps:
            headroom_gap = cp.Variable(len(headroom_target_steps), nonneg=True)

        constraints = [
            soc[0] == soc_init,
            soc[1:] >= p.soc_min,
            soc[1:] <= p.soc_max,
            d_peak >= p.demand_base_kw,
        ]
        if terminal_soc_min is not None:
            constraints.append(soc[n] >= float(terminal_soc_min))
        if terminal_soc_max is not None:
            constraints.append(soc[n] <= float(terminal_soc_max))

        for k in range(n):
            constraints += [
                p_buy[k] - p_sell[k] == load_kw[k] - p_pv_used[k] - p_dis[k] + p_ch[k],
                p_pv_used[k] + p_pv_curt[k] == pv_kw[k],
                soc[k + 1] == soc[k] + p.eta_c * p_ch[k] * p.dt_hours / p.capacity_kwh - p_dis[k] * p.dt_hours / (p.eta_d * p.capacity_kwh),
                p_ch[k] <= p.p_ch_max_kw,
                p_dis[k] <= p.p_dis_max_kw,
                p_buy[k] <= grid_buy_limit,
                p_sell[k] <= p.p_grid_sell_max_kw,
                d_peak >= p_buy[k],
            ]
            reserve_floor = _reserve_soc_floor_for_step(
                getattr(p, "reserve_soc_windows", None),
                time_index=time_index,
                step_index=k,
                step_hours=p.dt_hours,
            )
            if reserve_floor is not None:
                constraints.append(soc[k + 1] >= reserve_floor)
            if neg_policy.enabled:
                pv_surplus_limit = max(0.0, float(pv_kw[k]) - float(load_kw[k]))
                if price_buy[k] < 0 and neg_policy.block_discharge_during_negative_price:
                    constraints.append(p_dis[k] <= 0)
                if price_buy[k] < 0 and not neg_policy.allow_grid_charging:
                    constraints.append(p_ch[k] <= pv_surplus_limit)
                if price_buy[k] < 0 and negative_soc_gap is not None:
                    target_soc = float(neg_policy.charge_to_soc or neg_policy.target_soc_max)
                    constraints.append(soc[k + 1] <= max(target_soc, float(soc_init)))
                    constraints.append(negative_soc_gap[k] >= target_soc - soc[k + 1])
                    if negative_charge_gap is not None:
                        min_charge_kw = max(float(neg_policy.min_charge_kw), float(neg_policy.min_charge_kw_ratio) * float(p.p_ch_max_kw))
                        if min_charge_kw > 0 and float(soc_init) < target_soc:
                            desired_charge = min(float(p.p_ch_max_kw), min_charge_kw)
                            constraints.append(negative_charge_gap[k] >= desired_charge - p_ch[k])
                if price_sell[k] <= 0 and not neg_policy.export_when_sell_price_negative:
                    constraints.append(p_sell[k] <= 0)
                elif price_buy[k] < 0 and not neg_policy.allow_grid_resale_arbitrage:
                    constraints.append(p_sell[k] <= pv_surplus_limit + p_dis[k])
        # Self-consumption: global grid charging block (all hours, not just negative prices)
        if self_policy.enabled and not self_policy.grid_charge_allowed:
            for k in range(n):
                pv_surplus = max(0.0, float(pv_kw[k]) - float(load_kw[k]))
                constraints.append(p_ch[k] <= pv_surplus)
        if headroom_gap is not None:
            for gap_index, soc_step in enumerate(headroom_target_steps):
                target = max(float(p.soc_min), min(float(p.soc_max), float(headroom_policy.target_headroom_soc)))
                constraints.append(headroom_gap[gap_index] >= soc[soc_step] - target)

        effective_buy_price = _price_vector_for_horizon(
            per_step_settlement_price,
            n,
            price_buy,
            "upper per_step_settlement_price",
        )
        energy_term = p.dt_hours * cp.sum(cp.multiply(effective_buy_price, p_buy) - cp.multiply(price_sell, p_sell))
        demand_term = p.c_demand * d_peak
        degradation_term = p.dt_hours * p.alpha * cp.sum(p_ch + p_dis)
        effective_pv_curtail_cost = max(float(p.c_pv_curtail), float(self_policy.pv_curtail_penalty))
        pv_curtail_term = p.dt_hours * effective_pv_curtail_cost * cp.sum(p_pv_curt)
        export_penalty_term = p.dt_hours * float(self_policy.export_penalty_weight) * cp.sum(p_sell)
        negative_charge_reward_term = 0.0
        if neg_policy.enabled and neg_policy.allow_grid_charging and neg_policy.charge_priority_weight > 0:
            negative_charge_indices = [idx for idx, value in enumerate(price_buy) if float(value) < 0]
            if negative_charge_indices:
                negative_charge_reward_term = -p.dt_hours * float(neg_policy.charge_priority_weight) * cp.sum(p_ch[negative_charge_indices]) / max(float(p.p_ch_max_kw), 1e-6)

        terminal_soc_term = 0.0
        if cfg.target_terminal_soc is not None and cfg.w_terminal_soc > 0:
            terminal_soc_term = cp.square(soc[n] - cfg.target_terminal_soc)
        negative_soc_target_term = 0.0
        if negative_soc_gap is not None:
            negative_soc_target_term = neg_policy.target_soc_weight * cp.sum_squares(negative_soc_gap)
        negative_charge_priority_term = 0.0
        if negative_charge_gap is not None:
            weight = float(neg_policy.charge_priority_weight)
            if neg_policy.force_charge_when_negative and weight <= 0: weight = 1.0
            negative_charge_priority_term = weight * cp.sum_squares(negative_charge_gap)
        pv_headroom_term = 0.0
        if headroom_gap is not None:
            pv_headroom_term = float(headroom_policy.headroom_weight) * cp.sum_squares(headroom_gap)

        objective = cp.Minimize(
            cfg.w_energy * energy_term + cfg.w_demand * demand_term
            + cfg.w_degradation * degradation_term + cfg.w_terminal_soc * terminal_soc_term
            + cfg.w_pv_curtail * pv_curtail_term + export_penalty_term
            + negative_charge_reward_term + negative_soc_target_term
            + negative_charge_priority_term + pv_headroom_term
        )

        problem = cp.Problem(objective, constraints)
        _solve_problem_with_policy(problem, purpose=purpose, solver=solver)

        p_ch_v = p_ch.value.tolist()
        p_dis_v = p_dis.value.tolist()
        p_buy_v = p_buy.value.tolist()
        p_sell_v = p_sell.value.tolist()
        p_pv_used_v = p_pv_used.value.tolist()
        p_pv_curt_v = p_pv_curt.value.tolist()
        soc_v = soc.value.tolist()
        p_grid_v = [p_buy_v[k] - p_sell_v[k] for k in range(n)]
        d_peak_val = float(d_peak.value)
        soc_end = float(soc_v[-1])

        energy_cost = p.dt_hours * sum(
            price_buy[k] * p_buy_v[k] - price_sell[k] * p_sell_v[k] for k in range(n)
        )
        degradation_cost = p.dt_hours * p.alpha * sum(
            p_ch_v[k] + p_dis_v[k] for k in range(n)
        )
        demand_cost = p.c_demand * d_peak_val
        pv_curtail_cost = p.dt_hours * effective_pv_curtail_cost * sum(p_pv_curt_v)
        total_actual_cost = energy_cost + degradation_cost + demand_cost + pv_curtail_cost
        total_profit = -total_actual_cost
        terminal_soc_penalty = 0.0
        if cfg.target_terminal_soc is not None and cfg.w_terminal_soc > 0:
            terminal_soc_penalty = cfg.w_terminal_soc * (
                (soc_end - cfg.target_terminal_soc) ** 2
            )

        return {
            "P_ch": p_ch_v,
            "P_dis": p_dis_v,
            "P_buy": p_buy_v,
            "P_sell": p_sell_v,
            "P_pv_used": p_pv_used_v,
            "P_pv_curt": p_pv_curt_v,
            "P_pv_forecast": pv_kw,
            "P_grid": p_grid_v,
            "SOC": soc_v,
            "D_peak": [d_peak_val] * n,
            "objective_cost": [float(problem.value)] * n,
            "energy_cost": [energy_cost] * n,
            "degradation_cost": [degradation_cost] * n,
            "demand_cost": [demand_cost] * n,
            "pv_curtail_cost": [pv_curtail_cost] * n,
            "total_actual_cost": [total_actual_cost] * n,
            "total_profit": [total_profit] * n,
            "terminal_soc": [soc_end] * n,
            "terminal_soc_penalty": [terminal_soc_penalty] * n,
            "mode": [cfg.mode] * n,
        }

    def build_schedule(
        self, time_index: List[pd.Timestamp], raw: Dict[str, List[float]]
    ) -> pd.DataFrame:
        states = []
        powers = []
        pv_states = []
        for ch, dis in zip(raw["P_ch"], raw["P_dis"]):
            if ch > self.params.action_threshold_kw and dis <= self.params.action_threshold_kw:
                states.append("charge")
                powers.append(ch)
            elif dis > self.params.action_threshold_kw and ch <= self.params.action_threshold_kw:
                states.append("discharge")
                powers.append(dis)
            else:
                states.append("idle")
                powers.append(0.0)
        for pv_f, pv_u, pv_c in zip(raw["P_pv_forecast"], raw["P_pv_used"], raw["P_pv_curt"]):
            if pv_f <= self.params.action_threshold_kw:
                pv_states.append("no_pv")
            elif pv_c <= self.params.action_threshold_kw:
                pv_states.append("pv_full_use")
            elif pv_u <= self.params.action_threshold_kw:
                pv_states.append("pv_all_curtailed")
            else:
                pv_states.append("pv_partial_curtail")

        df = pd.DataFrame(
            {
                "time": time_index,
                "state": states,
                "power_kw": powers,
                "pv_state": pv_states,
                "P_pv_forecast_kw": raw["P_pv_forecast"],
                "P_pv_used_kw": raw["P_pv_used"],
                "P_pv_curt_kw": raw["P_pv_curt"],
                "P_ch_kw": raw["P_ch"],
                "P_dis_kw": raw["P_dis"],
                "P_buy_kw": raw["P_buy"],
                "P_sell_kw": raw["P_sell"],
                "P_grid_kw": raw["P_grid"],
                "SOC": raw["SOC"][:-1],
                "SOC_next": raw["SOC"][1:],
                "D_peak_kw": raw["D_peak"],
                "objective_cost": raw["objective_cost"],
                "energy_cost": raw["energy_cost"],
                "degradation_cost": raw["degradation_cost"],
                "demand_cost": raw["demand_cost"],
                "pv_curtail_cost": raw["pv_curtail_cost"],
                "total_actual_cost": raw["total_actual_cost"],
                "total_profit": raw["total_profit"],
                "terminal_soc": raw["terminal_soc"],
                "terminal_soc_penalty": raw["terminal_soc_penalty"],
                "mode": raw["mode"],
            }
        )
        return df


def load_forecast(excel_path: Path, horizon: Optional[int] = None) -> Tuple[List[pd.Timestamp], Dict[str, List[float]]]:
    df = pd.read_excel(excel_path, sheet_name="MPC_Input")
    required_cols = ["time", "pv(kW)", "load(kW)", "price_buy($/kWh)", "price_sell($/kWh)"]
    missing = [c for c in required_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing columns in MPC_Input: {missing}")

    if horizon is not None:
        if horizon <= 0:
            raise ValueError("horizon must be positive.")
        df = df.iloc[:horizon].copy()

    df["time"] = pd.to_datetime(df["time"])
    data = {
        "pv": df["pv(kW)"].astype(float).tolist(),
        "load": df["load(kW)"].astype(float).tolist(),
        "price_buy": df["price_buy($/kWh)"].astype(float).tolist(),
        "price_sell": df["price_sell($/kWh)"].astype(float).tolist(),
    }
    return df["time"].tolist(), data


def _resample_power_series(
    df: pd.DataFrame,
    time_col: str,
    value_col: str,
    freq: str,
    method: str = "interpolate",
) -> pd.DataFrame:
    d = df[[time_col, value_col]].copy()
    d[time_col] = pd.to_datetime(d[time_col], errors="coerce")
    d[value_col] = pd.to_numeric(d[value_col], errors="coerce")
    d = d.dropna(subset=[time_col]).sort_values(time_col)
    d = d.drop_duplicates(subset=[time_col], keep="last")
    d = d.set_index(time_col)
    out = d.resample(freq).mean()
    if method == "interpolate":
        out[value_col] = out[value_col].interpolate(method="time").ffill().bfill()
    elif method == "ffill":
        out[value_col] = out[value_col].ffill().bfill()
    else:
        raise ValueError(f"Unsupported method: {method}")
    return out.reset_index()


def _pick_column(df: pd.DataFrame, candidates: List[str], field_name: str) -> str:
    cols = {str(c).strip().lower(): str(c) for c in df.columns}
    for c in candidates:
        key = c.strip().lower()
        if key in cols:
            return cols[key]
    raise ValueError(f"{field_name} column not found. Available columns: {list(df.columns)}")


def load_forecast_from_three_excels(
    price_path: Path,
    pv_path: Path,
    load_path: Path,
    interval_seconds: int = 30,
    pv_scale: Optional[float] = None,
    load_scale: Optional[float] = None,
    horizon: Optional[int] = None,
) -> Tuple[List[pd.Timestamp], Dict[str, List[float]], pd.DataFrame]:
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be positive.")
    freq = f"{interval_seconds}s"

    # Price file: date + time + buy_price + sell_price
    price_df = pd.read_excel(price_path, sheet_name=0)
    col_date = _pick_column(price_df, ["date", "日期"], "price date")
    col_time = _pick_column(price_df, ["time", "时间"], "price time")
    col_buy = _pick_column(price_df, ["buy_price", "买入价", "purchase_price"], "buy price")
    col_sell = _pick_column(price_df, ["sell_price", "卖出价", "sale_price"], "sell price")

    date_str = pd.to_datetime(price_df[col_date], errors="coerce").dt.strftime("%Y-%m-%d")
    time_str = price_df[col_time].astype(str).str.strip()
    ts_merge = pd.to_datetime(date_str + " " + time_str, errors="coerce")
    ts_fallback = pd.to_datetime(price_df[col_date], errors="coerce")
    price_df["timestamp"] = ts_merge.fillna(ts_fallback)
    price_df["buy_price"] = pd.to_numeric(price_df[col_buy], errors="coerce")
    price_df["sell_price"] = pd.to_numeric(price_df[col_sell], errors="coerce")
    price_df = (
        price_df[["timestamp", "buy_price", "sell_price"]]
        .dropna(subset=["timestamp"])
        .sort_values("timestamp")
        .drop_duplicates(subset=["timestamp"], keep="last")
        .set_index("timestamp")
        .resample(freq)
        .ffill()
        .bfill()
        .reset_index()
    )

    # PV file: time + PV_Pw
    pv_df_raw = pd.read_excel(pv_path, sheet_name=0)
    pv_time_col = _pick_column(pv_df_raw, ["time", "时间", "timestamp"], "pv time")
    pv_power_col = _pick_column(pv_df_raw, ["pv_pw", "pv_p", "pv", "pv_kw", "pv功率", "光伏功率"], "pv power")
    # Keep compatibility with old files using exact PV_Pw.
    if "PV_Pw" in pv_df_raw.columns and pv_power_col.lower() != "pv_pw":
        pv_power_col = "PV_Pw"
    pv_df = _resample_power_series(
        pv_df_raw,
        time_col=pv_time_col,
        value_col=pv_power_col,
        freq=freq,
        method="interpolate",
    ).rename(columns={pv_time_col: "timestamp", pv_power_col: "pv_kw"})

    # Load file: 时间 + load
    load_df_raw = pd.read_excel(load_path, sheet_name=0)
    load_time_col = _pick_column(load_df_raw, ["时间", "time", "timestamp"], "load time")
    load_power_col = _pick_column(
        load_df_raw,
        ["load", "load_pw", "load_p", "load_kw", "负荷", "负载", "负载功率"],
        "load power",
    )
    load_df = _resample_power_series(
        load_df_raw,
        time_col=load_time_col,
        value_col=load_power_col,
        freq=freq,
        method="interpolate",
    ).rename(columns={load_time_col: "timestamp", load_power_col: "load_kw"})

    # Align by overlap window
    start = max(
        price_df["timestamp"].min(),
        pv_df["timestamp"].min(),
        load_df["timestamp"].min(),
    )
    end = min(
        price_df["timestamp"].max(),
        pv_df["timestamp"].max(),
        load_df["timestamp"].max(),
    )
    if pd.isna(start) or pd.isna(end) or start >= end:
        raise ValueError("No overlapping time range among price/pv/load files.")

    base_index = pd.DataFrame({"timestamp": pd.date_range(start=start, end=end, freq=freq)})
    merged = (
        base_index.merge(price_df, on="timestamp", how="left")
        .merge(pv_df, on="timestamp", how="left")
        .merge(load_df, on="timestamp", how="left")
        .sort_values("timestamp")
        .reset_index(drop=True)
    )
    merged["buy_price"] = merged["buy_price"].ffill().bfill()
    merged["sell_price"] = merged["sell_price"].ffill().bfill()
    merged["pv_kw"] = merged["pv_kw"].interpolate(method="linear").ffill().bfill()
    merged["load_kw"] = merged["load_kw"].interpolate(method="linear").ffill().bfill()

    # Optional/auto scale for power units.
    # If source is in W, convert to kW by x0.001.
    if pv_scale is None:
        pv_scale = 0.001 if merged["pv_kw"].quantile(0.99) > 1000 else 1.0
    if load_scale is None:
        load_scale = 0.001 if merged["load_kw"].quantile(0.99) > 1000 else 1.0
    merged["pv_kw"] = merged["pv_kw"] * float(pv_scale)
    merged["load_kw"] = merged["load_kw"] * float(load_scale)

    merged = merged.dropna(subset=["buy_price", "sell_price", "pv_kw", "load_kw"])

    if horizon is not None:
        if horizon <= 0:
            raise ValueError("horizon must be positive.")
        merged = merged.iloc[:horizon].copy()

    time_index = merged["timestamp"].tolist()
    data = {
        "pv": merged["pv_kw"].astype(float).tolist(),
        "load": merged["load_kw"].astype(float).tolist(),
        "price_buy": merged["buy_price"].astype(float).tolist(),
        "price_sell": merged["sell_price"].astype(float).tolist(),
    }
    return time_index, data, merged


def run_once(
    excel_path: Path,
    output_path: Path,
    soc_init: float = 0.5,
    horizon: Optional[int] = None,
    mode: str = "profit",
    w_energy: Optional[float] = None,
    w_demand: Optional[float] = None,
    w_degradation: Optional[float] = None,
    w_terminal_soc: Optional[float] = None,
    w_pv_curtail: Optional[float] = None,
    target_terminal_soc: Optional[float] = None,
    mode_profile_path: Optional[str | Path] = None,
    c_pv_curtail: Optional[float] = None,
    p_ch_max_kw: Optional[float] = None,
    p_dis_max_kw: Optional[float] = None,
    p_grid_buy_max_kw: Optional[float] = None,
    p_grid_sell_max_kw: Optional[float] = None,
    demand_charge_rate: Optional[float] = None,
    terminal_soc_hard_min: Optional[float] = None,
    terminal_soc_hard_max: Optional[float] = None,
) -> pd.DataFrame:
    time_index, data = load_forecast(excel_path, horizon=horizon)
    params = MPCParams()
    if c_pv_curtail is not None:
        params.c_pv_curtail = float(c_pv_curtail)
    if demand_charge_rate is not None:
        params.c_demand = float(demand_charge_rate)
    if p_ch_max_kw is not None:
        params.p_ch_max_kw = float(p_ch_max_kw)
    if p_dis_max_kw is not None:
        params.p_dis_max_kw = float(p_dis_max_kw)
    if p_grid_buy_max_kw is not None:
        params.p_grid_buy_max_kw = float(p_grid_buy_max_kw)
    if p_grid_sell_max_kw is not None:
        params.p_grid_sell_max_kw = float(p_grid_sell_max_kw)
    controller = MPCController(params)
    cfg = ObjectiveConfig.from_mode(mode, profile_path=mode_profile_path)
    if w_energy is not None:
        cfg.w_energy = float(w_energy)
    if w_demand is not None:
        cfg.w_demand = float(w_demand)
    if w_degradation is not None:
        cfg.w_degradation = float(w_degradation)
    if w_terminal_soc is not None:
        cfg.w_terminal_soc = float(w_terminal_soc)
    if w_pv_curtail is not None:
        cfg.w_pv_curtail = float(w_pv_curtail)
    if target_terminal_soc is not None:
        cfg.target_terminal_soc = float(target_terminal_soc)
    _apply_mode_on_params(params, cfg)

    raw = controller.solve(
        pv_kw=data["pv"],
        load_kw=data["load"],
        price_buy=data["price_buy"],
        price_sell=data["price_sell"],
        soc_init=soc_init,
        objective_cfg=cfg,
        terminal_soc_min=terminal_soc_hard_min,
        terminal_soc_max=terminal_soc_hard_max,
    )
    schedule = controller.build_schedule(time_index=time_index, raw=raw)
    _write_excel_safe(schedule, output_path)
    return schedule


def run_once_from_sources(
    price_path: Path,
    pv_path: Path,
    load_path: Path,
    output_path: Path,
    soc_init: float = 0.5,
    interval_seconds: int = 30,
    pv_scale: Optional[float] = None,
    load_scale: Optional[float] = None,
    soc_min: Optional[float] = None,
    soc_max: Optional[float] = None,
    horizon: Optional[int] = None,
    mode: str = "profit",
    mode_profile_path: Optional[str | Path] = None,
    w_energy: Optional[float] = None,
    w_demand: Optional[float] = None,
    w_degradation: Optional[float] = None,
    w_terminal_soc: Optional[float] = None,
    w_pv_curtail: Optional[float] = None,
    target_terminal_soc: Optional[float] = None,
    c_pv_curtail: Optional[float] = None,
    p_ch_max_kw: Optional[float] = None,
    p_dis_max_kw: Optional[float] = None,
    p_grid_buy_max_kw: Optional[float] = None,
    p_grid_sell_max_kw: Optional[float] = None,
    demand_charge_rate: Optional[float] = None,
    terminal_soc_hard_min: Optional[float] = None,
    terminal_soc_hard_max: Optional[float] = None,
) -> pd.DataFrame:
    time_index, data, merged = load_forecast_from_three_excels(
        price_path=price_path,
        pv_path=pv_path,
        load_path=load_path,
        interval_seconds=interval_seconds,
        pv_scale=pv_scale,
        load_scale=load_scale,
        horizon=horizon,
    )
    params = MPCParams(dt_hours=interval_seconds / 3600.0)
    _apply_soc_bounds_on_params(params, soc_init=soc_init, soc_min=soc_min, soc_max=soc_max)
    if c_pv_curtail is not None:
        params.c_pv_curtail = float(c_pv_curtail)
    if demand_charge_rate is not None:
        params.c_demand = float(demand_charge_rate)
    if p_ch_max_kw is not None:
        params.p_ch_max_kw = float(p_ch_max_kw)
    if p_dis_max_kw is not None:
        params.p_dis_max_kw = float(p_dis_max_kw)

    # Auto enlarge grid limits for source mode when users do not specify limits.
    # This avoids infeasibility from dataset peaks far above default 100 kW.
    auto_buy = max(100.0, float(merged["load_kw"].max()) * 1.05)
    auto_sell = max(100.0, float(merged["pv_kw"].max()) * 1.05)
    params.p_grid_buy_max_kw = (
        float(p_grid_buy_max_kw) if p_grid_buy_max_kw is not None else auto_buy
    )
    params.p_grid_sell_max_kw = (
        float(p_grid_sell_max_kw) if p_grid_sell_max_kw is not None else auto_sell
    )
    controller = MPCController(params)
    cfg = ObjectiveConfig.from_mode(mode, profile_path=mode_profile_path)
    if w_energy is not None:
        cfg.w_energy = float(w_energy)
    if w_demand is not None:
        cfg.w_demand = float(w_demand)
    if w_degradation is not None:
        cfg.w_degradation = float(w_degradation)
    if w_terminal_soc is not None:
        cfg.w_terminal_soc = float(w_terminal_soc)
    if w_pv_curtail is not None:
        cfg.w_pv_curtail = float(w_pv_curtail)
    if target_terminal_soc is not None:
        cfg.target_terminal_soc = float(target_terminal_soc)
    _apply_mode_on_params(params, cfg)

    raw = controller.solve(
        pv_kw=data["pv"],
        load_kw=data["load"],
        price_buy=data["price_buy"],
        price_sell=data["price_sell"],
        soc_init=soc_init,
        objective_cfg=cfg,
        terminal_soc_min=terminal_soc_hard_min,
        terminal_soc_max=terminal_soc_hard_max,
    )
    schedule = controller.build_schedule(time_index=time_index, raw=raw)
    _write_excel_safe(schedule, output_path)

    merged_out = output_path.with_name(f"{output_path.stem}_aligned_input_30s.xlsx")
    merged_export = merged.rename(
        columns={
            "timestamp": "time",
            "buy_price": "price_buy",
            "sell_price": "price_sell",
            "pv_kw": "pv(kW)",
            "load_kw": "load(kW)",
        }
    )
    _write_excel_safe(merged_export, merged_out)
    return schedule


def _apply_mode_on_params(params: MPCParams, cfg_obj: ObjectiveConfig) -> None:
    # Keep mode behavior consistent with ObjectiveConfig, but for lower layer
    # we mainly scale alpha / demand costs directly on params.
    if cfg_obj.soc_min_override is not None:
        params.soc_min = max(float(params.soc_min), float(cfg_obj.soc_min_override))
    if cfg_obj.soc_max_override is not None:
        params.soc_max = min(float(params.soc_max), float(cfg_obj.soc_max_override))
    params.alpha *= float(cfg_obj.alpha_scale)
    params.c_demand *= float(cfg_obj.demand_scale)


def _apply_profit_aggressiveness(
    params: MPCParams,
    cfg: ObjectiveConfig,
    aggressiveness: Optional[str],
) -> None:
    value = str(aggressiveness or "").strip().lower()
    if value not in {"aggressive", "bold", "high", "max"}:
        return
    params.alpha *= 0.5
    cfg.w_degradation *= 0.5
    cfg.w_terminal_soc *= 0.5
    cfg.w_energy = max(float(cfg.w_energy), 1.2)


def _reserve_soc_floor_for_step(
    windows: Any,
    *,
    time_index: Optional[List[Any]],
    step_index: int,
    step_hours: float,
) -> Optional[float]:
    if not isinstance(windows, list) or not windows:
        return None
    hour = _step_hour(time_index, step_index, step_hours)
    floors: List[float] = []
    for window in windows:
        parsed = _parse_reserve_soc_window(window)
        if parsed is None:
            continue
        start_hour, end_hour, soc_floor = parsed
        if _hour_in_window(hour, start_hour, end_hour):
            floors.append(soc_floor)
    return max(floors) if floors else None


def _parse_reserve_soc_window(window: Any) -> Optional[Tuple[float, float, float]]:
    if isinstance(window, dict):
        start = _hour_value(window.get("start") or window.get("start_time") or window.get("start_hour"))
        end = _hour_value(window.get("end") or window.get("end_time") or window.get("end_hour"))
        soc_raw = (
            window.get("soc_min_pct")
            if window.get("soc_min_pct") is not None
            else window.get("min_soc_pct")
            if window.get("min_soc_pct") is not None
            else window.get("reserve_minimum_pct")
            if window.get("reserve_minimum_pct") is not None
            else window.get("min_soc")
            if window.get("min_soc") is not None
            else window.get("soc_floor")
        )
    elif isinstance(window, (list, tuple)) and len(window) >= 3:
        start = _hour_value(window[0])
        end = _hour_value(window[1])
        soc_raw = window[2]
    else:
        return None
    soc_floor = _soc_ratio_value(soc_raw)
    if start is None or end is None or soc_floor is None:
        return None
    return start, end, soc_floor


def _step_hour(time_index: Optional[List[Any]], step_index: int, step_hours: float) -> float:
    if time_index is not None and step_index < len(time_index):
        try:
            value = pd.to_datetime(time_index[step_index])
            return float(value.hour) + float(value.minute) / 60.0 + float(value.second) / 3600.0
        except (TypeError, ValueError):
            pass
    return (float(step_index) * float(step_hours)) % 24.0


def _hour_value(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value) % 24.0
    text = str(value).strip()
    if ":" in text:
        try:
            hour_text, minute_text = text.split(":", 1)
            return (float(hour_text) + float(minute_text[:2]) / 60.0) % 24.0
        except ValueError:
            return None
    try:
        return float(text) % 24.0
    except ValueError:
        return None


def _soc_ratio_value(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        number = float(str(value).strip().replace("%", ""))
    except ValueError:
        return None
    if number > 1.0:
        number = number / 100.0
    return max(0.0, min(1.0, number))


def _hour_in_window(hour: float, start_hour: float, end_hour: float) -> bool:
    if start_hour == end_hour:
        return True
    if start_hour < end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def _resample_settlement_prices_for_upper(
    merged_30s: pd.DataFrame,
    upper: pd.DataFrame,
    freq_upper: str,
    per_step_settlement_price: Optional[List[float]],
) -> Optional[List[float]]:
    if not per_step_settlement_price:
        return None
    try:
        prices = [float(item) for item in per_step_settlement_price]
    except (TypeError, ValueError) as exc:
        warnings.warn(f"Ignoring invalid per_step_settlement_price for upper layer: {exc}")
        return None
    if len(prices) == len(upper):
        return prices
    if len(prices) != len(merged_30s):
        warnings.warn(
            "Ignoring per_step_settlement_price for upper layer: "
            f"expected {len(upper)} upper-step or {len(merged_30s)} lower-step values, got {len(prices)}."
        )
        return None
    price_df = merged_30s[["timestamp"]].copy()
    price_df["_settlement_price"] = prices
    resampled = (
        price_df.set_index("timestamp")["_settlement_price"]
        .resample(freq_upper)
        .mean()
        .dropna()
        .reset_index()
    )
    aligned = pd.merge(upper[["timestamp"]], resampled, on="timestamp", how="left")
    if aligned["_settlement_price"].isna().any():
        warnings.warn("Ignoring per_step_settlement_price for upper layer: timestamps could not be fully aligned.")
        return None
    return aligned["_settlement_price"].astype(float).tolist()


def _apply_soc_bounds_on_params(
    params: MPCParams,
    soc_init: float,
    soc_min: Optional[float] = None,
    soc_max: Optional[float] = None,
) -> None:
    if soc_min is not None:
        params.soc_min = float(soc_min)
    if soc_max is not None:
        params.soc_max = float(soc_max)
    params.soc_min = min(float(params.soc_min), float(soc_init))
    params.soc_max = max(float(params.soc_max), float(soc_init))


def _build_upper_references(
    merged_30s: pd.DataFrame,
    params_base: MPCParams,
    cfg_obj: ObjectiveConfig,
    hcfg: HierarchicalConfig,
    soc_init: float,
    terminal_soc_min: Optional[float] = None,
    terminal_soc_max: Optional[float] = None,
    negative_price_policy: Optional[NegativePricePolicy] = None,
    self_consumption_policy: Optional[SelfConsumptionPolicy] = None,
    pv_headroom_policy: Optional[PVHeadroomPolicy] = None,
    per_step_settlement_price: Optional[List[float]] = None,
) -> Tuple[pd.DataFrame, Dict[str, List[float]]]:
    freq_upper = f"{hcfg.upper_interval_seconds}s"
    d = merged_30s.copy()
    d = d.set_index("timestamp")
    upper = (
        d[["buy_price", "sell_price", "pv_kw", "load_kw"]]
        .resample(freq_upper)
        .mean()
        .dropna()
        .reset_index()
    )
    if hcfg.upper_horizon_steps is not None:
        upper = upper.iloc[: hcfg.upper_horizon_steps].copy()
    if upper.empty:
        raise ValueError("Upper-layer resampled data is empty.")

    upper_settlement_price = _resample_settlement_prices_for_upper(
        merged_30s=merged_30s,
        upper=upper,
        freq_upper=freq_upper,
        per_step_settlement_price=per_step_settlement_price,
    )
    p_up = MPCParams(**params_base.__dict__)
    p_up.dt_hours = hcfg.upper_interval_seconds / 3600.0
    controller_up = MPCController(p_up)
    raw_up = controller_up.solve(
        pv_kw=upper["pv_kw"].tolist(),
        load_kw=upper["load_kw"].tolist(),
        price_buy=upper["buy_price"].tolist(),
        price_sell=upper["sell_price"].tolist(),
        soc_init=soc_init,
        objective_cfg=cfg_obj,
        terminal_soc_min=terminal_soc_min,
        terminal_soc_max=terminal_soc_max,
        negative_price_policy=negative_price_policy,
        self_consumption_policy=self_consumption_policy,
        pv_headroom_policy=pv_headroom_policy,
        per_step_settlement_price=upper_settlement_price,
        time_index=upper["timestamp"].tolist(),
    )
    p_ch_ref: List[float] = []
    p_dis_ref: List[float] = []
    for ch_value, dis_value in zip(raw_up["P_ch"], raw_up["P_dis"]):
        ch_clean, dis_clean = _net_executable_battery_power(float(ch_value), float(dis_value))
        p_ch_ref.append(ch_clean)
        p_dis_ref.append(dis_clean)
    upper["P_ch_ref_kw"] = p_ch_ref
    upper["P_dis_ref_kw"] = p_dis_ref
    upper["P_bat_ref_kw"] = upper["P_dis_ref_kw"] - upper["P_ch_ref_kw"]
    upper["SOC_ref"] = raw_up["SOC"][:-1]
    upper["SOC_ref_next"] = raw_up["SOC"][1:]
    return upper, raw_up


def _expand_upper_refs_to_lower(
    upper: pd.DataFrame,
    merged_30s: pd.DataFrame,
    hcfg: HierarchicalConfig,
) -> pd.DataFrame:
    # Time-based coupling (independent upper/lower step sizes).
    low = merged_30s.copy().reset_index(drop=True)
    low["timestamp"] = pd.to_datetime(low["timestamp"])
    up = upper[["timestamp", "P_bat_ref_kw", "SOC_ref", "SOC_ref_next"]].copy()
    up["timestamp"] = pd.to_datetime(up["timestamp"])
    up = up.sort_values("timestamp").reset_index(drop=True)
    low = low.sort_values("timestamp").reset_index(drop=True)

    # Power reference: step-hold from latest upper reference.
    low = pd.merge_asof(
        low,
        up[["timestamp", "P_bat_ref_kw"]],
        on="timestamp",
        direction="backward",
    )
    low["P_bat_ref_kw"] = low["P_bat_ref_kw"].ffill().bfill()

    # SOC reference: linear interpolation on upper anchor points.
    if len(up) == 1:
        low["SOC_ref"] = float(up.iloc[0]["SOC_ref"])
        return low

    dt_up = pd.to_timedelta(hcfg.upper_interval_seconds, unit="s")
    anchor_t = list(up["timestamp"])
    anchor_s = list(up["SOC_ref"])
    anchor_t.append(up["timestamp"].iloc[-1] + dt_up)
    anchor_s.append(float(up["SOC_ref_next"].iloc[-1]))

    x = pd.to_datetime(anchor_t).astype("int64").to_numpy(dtype=float)
    y = np.asarray(anchor_s, dtype=float)
    xq = low["timestamp"].astype("int64").to_numpy(dtype=float)
    low["SOC_ref"] = np.interp(xq, x, y)
    return low


def _solve_lower_tracking_mpc(
    seg: pd.DataFrame,
    params: MPCParams,
    hcfg: HierarchicalConfig,
    soc_init: float,
    p_bat_prev: float,
    negative_price_policy: Optional[NegativePricePolicy] = None,
    self_consumption_policy: Optional[SelfConsumptionPolicy] = None,
    purpose: str = "lower_tracking",
    per_step_settlement_price: Optional[List[float]] = None,
    terminal_soc_min: Optional[float] = None,
) -> Dict[str, float]:
    n = len(seg)
    if n == 0:
        raise ValueError("Empty lower-layer segment.")

    p_ch = cp.Variable(n, nonneg=True)
    p_dis = cp.Variable(n, nonneg=True)
    p_buy = cp.Variable(n, nonneg=True)
    p_sell = cp.Variable(n, nonneg=True)
    p_pv_used = cp.Variable(n, nonneg=True)
    p_pv_curt = cp.Variable(n, nonneg=True)
    soc = cp.Variable(n + 1)
    d_peak = cp.Variable(nonneg=True)
    neg_policy = negative_price_policy or NegativePricePolicy()
    self_policy = self_consumption_policy or SelfConsumptionPolicy()
    negative_soc_gap = None
    negative_charge_gap = None
    if (
        neg_policy.enabled
        and any(float(value) < 0 for value in seg["buy_price"].tolist())
        and (
            neg_policy.target_soc_weight > 0
            or neg_policy.charge_priority_weight > 0
            or neg_policy.force_charge_when_negative
        )
    ):
        negative_soc_gap = cp.Variable(n, nonneg=True)
        if neg_policy.charge_priority_weight > 0 or neg_policy.force_charge_when_negative:
            negative_charge_gap = cp.Variable(n, nonneg=True)

    cons = [
        soc[0] == soc_init,
        soc[1:] >= params.soc_min,
        soc[1:] <= params.soc_max,
        d_peak >= params.demand_base_kw,
    ]
    # Apply per-window reserve SOC constraints (same parser as upper level).
    seg_time_index = seg["timestamp"].tolist() if "timestamp" in seg.columns else None
    seg_start_hour = float(seg["timestamp"].iloc[0].hour + seg["timestamp"].iloc[0].minute / 60.0)
    for k in range(n):
        reserve_floor = _reserve_soc_floor_for_step(
            getattr(params, "reserve_soc_windows", None),
            time_index=seg_time_index,
            step_index=k,
            step_hours=params.dt_hours,
        )
        if reserve_floor is not None:
            cons.append(soc[k + 1] >= reserve_floor)

    cons += [
    ]

    for k in range(n):
        cons += [
            p_buy[k] - p_sell[k] == seg["load_kw"].iloc[k] - p_pv_used[k] - p_dis[k] + p_ch[k],
            p_pv_used[k] + p_pv_curt[k] == seg["pv_kw"].iloc[k],
            soc[k + 1]
            == soc[k]
            + params.eta_c * p_ch[k] * params.dt_hours / params.capacity_kwh
            - p_dis[k] * params.dt_hours / (params.eta_d * params.capacity_kwh),
            p_ch[k] <= params.p_ch_max_kw,
            p_dis[k] <= params.p_dis_max_kw,
            p_buy[k] <= params.p_grid_buy_max_kw,
            p_sell[k] <= params.p_grid_sell_max_kw,
            d_peak >= p_buy[k],
        ]
        price_buy_k = float(seg["buy_price"].iloc[k])
        price_sell_k = float(seg["sell_price"].iloc[k])
        if neg_policy.enabled:
            pv_surplus_limit = max(0.0, float(seg["pv_kw"].iloc[k]) - float(seg["load_kw"].iloc[k]))
            if price_buy_k < 0 and neg_policy.block_discharge_during_negative_price:
                cons.append(p_dis[k] <= 0)
            if price_buy_k < 0 and not neg_policy.allow_grid_charging:
                cons.append(p_ch[k] <= pv_surplus_limit)
            if price_buy_k < 0 and negative_soc_gap is not None:
                target_soc = float(neg_policy.charge_to_soc or neg_policy.target_soc_max)
                cons.append(soc[k + 1] <= max(target_soc, float(soc_init)))
                cons.append(negative_soc_gap[k] >= target_soc - soc[k + 1])
                if negative_charge_gap is not None:
                    min_charge_kw = max(
                        float(neg_policy.min_charge_kw),
                        float(neg_policy.min_charge_kw_ratio) * float(params.p_ch_max_kw),
                    )
                    if min_charge_kw > 0 and float(soc_init) < target_soc:
                        desired_charge = min(float(params.p_ch_max_kw), min_charge_kw)
                        cons.append(negative_charge_gap[k] >= desired_charge - p_ch[k])
            if price_sell_k <= 0 and not neg_policy.export_when_sell_price_negative:
                cons.append(p_sell[k] <= 0)
            elif price_buy_k < 0 and not neg_policy.allow_grid_resale_arbitrage:
                cons.append(p_sell[k] <= pv_surplus_limit + p_dis[k])

    # Self-consumption: global grid charging block (all hours)
    if self_policy.enabled and not self_policy.grid_charge_allowed:
        for k in range(n):
            pv_surplus = max(0.0, float(seg["pv_kw"].iloc[k]) - float(seg["load_kw"].iloc[k]))
            cons.append(p_ch[k] <= pv_surplus)

    # Terminal SOC hard constraint (user-specified, system floor takes priority)
    # Only apply when the segment reaches near end-of-day to avoid infeasibility
    if terminal_soc_min is not None:
        seg_end_hour = (seg_start_hour + n * params.dt_hours) % 24
        near_terminal = seg_end_hour >= 22.0 or seg_end_hour < 1.0  # last 2 hours of day
        if near_terminal:
            feasible_min = max(float(params.soc_min), min(float(params.soc_max),
                float(soc_init) + params.eta_c * params.p_ch_max_kw * n * params.dt_hours / params.capacity_kwh))
            effective_min = max(float(params.soc_min), min(feasible_min, float(terminal_soc_min)))
            cons.append(soc[-1] >= effective_min)

    p_bat = p_dis - p_ch
    p_ref = seg["P_bat_ref_kw"].to_numpy()
    soc_ref = seg["SOC_ref"].to_numpy()

    effective_buy_lower = _price_vector_for_horizon(
        per_step_settlement_price,
        n,
        seg["buy_price"].to_numpy(),
        "lower per_step_settlement_price",
    )
    energy_term = params.dt_hours * cp.sum(
        cp.multiply(effective_buy_lower, p_buy)
        - cp.multiply(seg["sell_price"].to_numpy(), p_sell)
    )
    demand_term = params.c_demand * d_peak
    degr_term = params.dt_hours * params.alpha * cp.sum(p_ch + p_dis)
    effective_pv_curtail_cost = max(float(params.c_pv_curtail), float(self_policy.pv_curtail_penalty))
    curtail_term = params.dt_hours * effective_pv_curtail_cost * cp.sum(p_pv_curt)
    export_penalty_term = params.dt_hours * float(self_policy.export_penalty_weight) * cp.sum(p_sell)
    negative_charge_reward_term = 0.0
    if neg_policy.enabled and neg_policy.allow_grid_charging and neg_policy.charge_priority_weight > 0:
        negative_charge_indices = [idx for idx, value in enumerate(seg["buy_price"].tolist()) if float(value) < 0]
        if negative_charge_indices:
            negative_charge_reward_term = (
                -params.dt_hours
                * float(neg_policy.charge_priority_weight)
                * cp.sum(p_ch[negative_charge_indices])
                / max(float(params.p_ch_max_kw), 1e-6)
            )

    track_p_term = cp.sum_squares(p_bat - p_ref)
    track_soc_term = cp.sum_squares(soc[1:] - soc_ref)
    smooth_term = cp.sum_squares(p_bat[1:] - p_bat[:-1]) + cp.square(p_bat[0] - p_bat_prev)
    negative_soc_target_term = 0.0
    if negative_soc_gap is not None:
        negative_soc_target_term = neg_policy.target_soc_weight * cp.sum_squares(negative_soc_gap)
    negative_charge_priority_term = 0.0
    if negative_charge_gap is not None:
        weight = float(neg_policy.charge_priority_weight)
        if neg_policy.force_charge_when_negative and weight <= 0:
            weight = 1.0
        negative_charge_priority_term = weight * cp.sum_squares(negative_charge_gap)

    obj = cp.Minimize(
        energy_term
        + demand_term
        + degr_term
        + curtail_term
        + export_penalty_term
        + negative_charge_reward_term
        + hcfg.w_track_power * track_p_term
        + hcfg.w_track_soc * track_soc_term
        + hcfg.w_smooth * smooth_term
        + negative_soc_target_term
        + negative_charge_priority_term
    )
    prob = cp.Problem(obj, cons)
    _solve_problem_with_policy(prob, purpose=purpose)

    p_ch0 = float(p_ch.value[0])
    p_dis0 = float(p_dis.value[0])
    p_buy0 = float(p_buy.value[0])
    p_sell0 = float(p_sell.value[0])
    p_pv_used0 = float(p_pv_used.value[0])
    p_pv_curt0 = float(p_pv_curt.value[0])
    soc1 = float(soc.value[1])
    p_bat0 = p_dis0 - p_ch0
    sanitized = _sanitize_dispatch_step(
        load_kw=float(seg["load_kw"].iloc[0]),
        pv_kw=float(seg["pv_kw"].iloc[0]),
        price_buy=float(seg["buy_price"].iloc[0]),
        price_sell=float(seg["sell_price"].iloc[0]),
        p_ch_kw=p_ch0,
        p_dis_kw=p_dis0,
        soc_now=soc_init,
        params=params,
        negative_price_policy=neg_policy,
    )
    p_ch0 = sanitized["P_ch_kw"]
    p_dis0 = sanitized["P_dis_kw"]
    p_buy0 = sanitized["P_buy_kw"]
    p_sell0 = sanitized["P_sell_kw"]
    p_pv_used0 = sanitized["P_pv_used_kw"]
    p_pv_curt0 = sanitized["P_pv_curt_kw"]
    soc1 = sanitized["SOC_next"]
    p_bat0 = sanitized["P_bat_kw"]

    # Deadband to suppress tiny toggles
    if abs(p_bat0) < hcfg.action_deadband_kw:
        p_ch0 = 0.0
        p_dis0 = 0.0
        sanitized = _sanitize_dispatch_step(
            load_kw=float(seg["load_kw"].iloc[0]),
            pv_kw=float(seg["pv_kw"].iloc[0]),
            price_buy=float(seg["buy_price"].iloc[0]),
            price_sell=float(seg["sell_price"].iloc[0]),
            p_ch_kw=0.0,
            p_dis_kw=0.0,
            soc_now=soc_init,
            params=params,
            negative_price_policy=neg_policy,
        )
        p_buy0 = sanitized["P_buy_kw"]
        p_sell0 = sanitized["P_sell_kw"]
        p_pv_used0 = sanitized["P_pv_used_kw"]
        p_pv_curt0 = sanitized["P_pv_curt_kw"]
        soc1 = sanitized["SOC_next"]
        p_bat0 = 0.0

    return {
        "P_ch_kw": p_ch0,
        "P_dis_kw": p_dis0,
        "P_buy_kw": p_buy0,
        "P_sell_kw": p_sell0,
        "P_pv_used_kw": p_pv_used0,
        "P_pv_curt_kw": p_pv_curt0,
        "P_grid_kw": p_buy0 - p_sell0,
        "SOC_next": soc1,
        "P_bat_kw": p_bat0,
    }


def run_hierarchical_from_sources(
    price_path: Path,
    pv_path: Path,
    load_path: Path,
    output_path: Path,
    soc_init: float = 0.5,
    interval_seconds: int = 30,
    pv_scale: Optional[float] = None,
    load_scale: Optional[float] = None,
    soc_min: Optional[float] = None,
    soc_max: Optional[float] = None,
    horizon: Optional[int] = None,
    mode: str = "profit",
    w_energy: Optional[float] = None,
    w_demand: Optional[float] = None,
    w_degradation: Optional[float] = None,
    w_terminal_soc: Optional[float] = None,
    w_pv_curtail: Optional[float] = None,
    target_terminal_soc: Optional[float] = None,
    c_pv_curtail: Optional[float] = None,
    p_ch_max_kw: Optional[float] = None,
    p_dis_max_kw: Optional[float] = None,
    p_grid_buy_max_kw: Optional[float] = None,
    p_grid_sell_max_kw: Optional[float] = None,
    demand_charge_rate: Optional[float] = None,
    terminal_soc_hard_min: Optional[float] = None,
    terminal_soc_hard_max: Optional[float] = None,
    terminal_soc_hard_min_ratio: Optional[float] = None,
    upper_interval_seconds: int = 900,
    upper_horizon_steps: Optional[int] = 96,
    lower_horizon_steps: int = 20,
    lower_exec_steps: Optional[int] = None,
    w_track_power: float = 2.0,
    w_track_soc: float = 0.2,
    w_smooth: float = 0.8,
    negative_price_policy: Optional[Dict[str, Any]] = None,
    self_consumption_policy: Optional[Dict[str, Any]] = None,
    pv_headroom_policy: Optional[Dict[str, Any]] = None,
    profit_aggressiveness: Optional[str] = None,
    mode_profile_path: Optional[str | Path] = None,
    per_step_settlement_price: Optional[List[float]] = None,
) -> pd.DataFrame:
    time_index, _, merged = load_forecast_from_three_excels(
        price_path=price_path,
        pv_path=pv_path,
        load_path=load_path,
        interval_seconds=interval_seconds,
        pv_scale=pv_scale,
        load_scale=load_scale,
        horizon=None,
    )
    merged = merged.copy().reset_index(drop=True)
    merged["timestamp"] = pd.to_datetime(merged["timestamp"])

    params = MPCParams(dt_hours=interval_seconds / 3600.0)
    _apply_soc_bounds_on_params(params, soc_init=soc_init, soc_min=soc_min, soc_max=soc_max)
    if c_pv_curtail is not None:
        params.c_pv_curtail = float(c_pv_curtail)
    if demand_charge_rate is not None:
        params.c_demand = float(demand_charge_rate)
    if p_ch_max_kw is not None:
        params.p_ch_max_kw = float(p_ch_max_kw)
    if p_dis_max_kw is not None:
        params.p_dis_max_kw = float(p_dis_max_kw)
    auto_buy = max(100.0, float(merged["load_kw"].max()) * 1.05)
    auto_sell = max(100.0, float(merged["pv_kw"].max()) * 1.05)
    params.p_grid_buy_max_kw = float(p_grid_buy_max_kw) if p_grid_buy_max_kw is not None else auto_buy
    params.p_grid_sell_max_kw = float(p_grid_sell_max_kw) if p_grid_sell_max_kw is not None else auto_sell
    neg_policy = NegativePricePolicy.from_payload(negative_price_policy)
    self_policy = SelfConsumptionPolicy.from_payload(self_consumption_policy)
    headroom_policy = PVHeadroomPolicy.from_payload(pv_headroom_policy)

    cfg_obj = ObjectiveConfig.from_mode(mode, profile_path=mode_profile_path)
    if w_energy is not None:
        cfg_obj.w_energy = float(w_energy)
    if w_demand is not None:
        cfg_obj.w_demand = float(w_demand)
    if w_degradation is not None:
        cfg_obj.w_degradation = float(w_degradation)
    if w_terminal_soc is not None:
        cfg_obj.w_terminal_soc = float(w_terminal_soc)
    if w_pv_curtail is not None:
        cfg_obj.w_pv_curtail = float(w_pv_curtail)
    if target_terminal_soc is not None:
        cfg_obj.target_terminal_soc = float(target_terminal_soc)
    _apply_mode_on_params(params, cfg_obj)
    _apply_profit_aggressiveness(params, cfg_obj, profit_aggressiveness)

    terminal_soc_min_eff = terminal_soc_hard_min
    if terminal_soc_hard_min_ratio is not None:
        if cfg_obj.target_terminal_soc is None:
            raise ValueError("terminal_soc_hard_min_ratio requires target_terminal_soc.")
        ratio_min = float(terminal_soc_hard_min_ratio) * float(cfg_obj.target_terminal_soc)
        terminal_soc_min_eff = max(terminal_soc_min_eff, ratio_min) if terminal_soc_min_eff is not None else ratio_min

    hcfg = HierarchicalConfig(
        upper_interval_seconds=upper_interval_seconds,
        upper_horizon_steps=upper_horizon_steps,
        lower_interval_seconds=interval_seconds,
        lower_horizon_steps=lower_horizon_steps,
        lower_exec_steps=lower_exec_steps,
        w_track_power=w_track_power,
        w_track_soc=w_track_soc,
        w_smooth=w_smooth,
    )

    upper_df, _ = _build_upper_references(
        merged_30s=merged,
        params_base=params,
        cfg_obj=cfg_obj,
        hcfg=hcfg,
        soc_init=soc_init,
        terminal_soc_min=terminal_soc_min_eff,
        terminal_soc_max=terminal_soc_hard_max,
        negative_price_policy=neg_policy,
        self_consumption_policy=self_policy,
        pv_headroom_policy=headroom_policy,
        per_step_settlement_price=per_step_settlement_price,
    )
    lower_with_ref = _expand_upper_refs_to_lower(upper=upper_df, merged_30s=merged, hcfg=hcfg)

    # Default execution window follows the upper-layer planning horizon.
    plan_start = pd.to_datetime(upper_df["timestamp"].iloc[0])
    plan_end = pd.to_datetime(upper_df["timestamp"].iloc[-1]) + pd.to_timedelta(
        hcfg.upper_interval_seconds, unit="s"
    )
    lower_with_ref = lower_with_ref[
        (pd.to_datetime(lower_with_ref["timestamp"]) >= plan_start)
        & (pd.to_datetime(lower_with_ref["timestamp"]) < plan_end)
    ].copy()
    lower_settlement_price = _lower_plan_settlement_prices(
        per_step_settlement_price,
        len(lower_with_ref),
    )

    # Optional override for shorter run length.
    exec_steps = lower_exec_steps if lower_exec_steps is not None else horizon
    if exec_steps is not None:
        if exec_steps <= 0:
            raise ValueError("lower execution steps must be positive.")
        lower_with_ref = lower_with_ref.iloc[:exec_steps].copy()
        if lower_settlement_price is not None:
            lower_settlement_price = lower_settlement_price[: len(lower_with_ref)]

    records: List[Dict[str, object]] = []
    soc_now = soc_init
    p_bat_prev = 0.0
    n = len(lower_with_ref)
    for t in range(n):
        seg = lower_with_ref.iloc[t : min(t + hcfg.lower_horizon_steps, n)].copy().reset_index(drop=True)
        settlement_seg = _slice_price_vector(lower_settlement_price, t, len(seg))
        out = _solve_lower_tracking_mpc(
            seg=seg,
            params=params,
            hcfg=hcfg,
            soc_init=soc_now,
            p_bat_prev=p_bat_prev,
            negative_price_policy=neg_policy,
            self_consumption_policy=self_policy,
            purpose=f"lower_tracking_step_{t}",
            per_step_settlement_price=settlement_seg,
            terminal_soc_min=terminal_soc_min_eff,
        )
        p_ch = out["P_ch_kw"]
        p_dis = out["P_dis_kw"]
        if p_ch > params.action_threshold_kw and p_dis <= params.action_threshold_kw:
            state = "charge"
            power = p_ch
        elif p_dis > params.action_threshold_kw and p_ch <= params.action_threshold_kw:
            state = "discharge"
            power = p_dis
        else:
            state = "idle"
            power = 0.0
        pv_f = float(lower_with_ref.loc[t, "pv_kw"])
        pv_u = out["P_pv_used_kw"]
        pv_c = out["P_pv_curt_kw"]
        if pv_f <= params.action_threshold_kw:
            pv_state = "no_pv"
        elif pv_c <= params.action_threshold_kw:
            pv_state = "pv_full_use"
        elif pv_u <= params.action_threshold_kw:
            pv_state = "pv_all_curtailed"
        else:
            pv_state = "pv_partial_curtail"

        rec = {
            "time": lower_with_ref.loc[t, "timestamp"],
            "state": state,
            "power_kw": power,
            "pv_state": pv_state,
            "P_pv_forecast_kw": pv_f,
            "P_pv_used_kw": pv_u,
            "P_pv_curt_kw": pv_c,
            "P_ch_kw": p_ch,
            "P_dis_kw": p_dis,
            "P_buy_kw": out["P_buy_kw"],
            "P_sell_kw": out["P_sell_kw"],
            "P_grid_kw": out["P_grid_kw"],
            "SOC": soc_now,
            "SOC_next": out["SOC_next"],
            "P_bat_ref_kw": float(lower_with_ref.loc[t, "P_bat_ref_kw"]),
            "SOC_ref": float(lower_with_ref.loc[t, "SOC_ref"]),
            "mode": mode,
            "architecture": "hierarchical",
        }
        records.append(rec)
        soc_now = out["SOC_next"]
        p_bat_prev = out["P_bat_kw"]

    schedule = pd.DataFrame(records)
    # Post-calc costs and summary columns to keep compatibility with previous outputs.
    step_h = interval_seconds / 3600.0
    schedule["objective_cost"] = np.nan
    schedule["energy_cost_step"] = (
        lower_with_ref["buy_price"].to_numpy() * schedule["P_buy_kw"].to_numpy()
        - lower_with_ref["sell_price"].to_numpy() * schedule["P_sell_kw"].to_numpy()
    ) * step_h
    schedule["degradation_cost_step"] = (
        params.alpha * (schedule["P_ch_kw"] + schedule["P_dis_kw"]) * step_h
    )
    schedule["demand_cost_step"] = 0.0
    d_peak = float(schedule["P_buy_kw"].max())
    total_energy = float(schedule["energy_cost_step"].sum())
    total_deg = float(schedule["degradation_cost_step"].sum())
    total_dem = float(params.c_demand * d_peak)
    effective_pv_curtail_cost = max(float(params.c_pv_curtail), float(self_policy.pv_curtail_penalty))
    total_pv_curt = float(effective_pv_curtail_cost * step_h * schedule["P_pv_curt_kw"].sum())
    total = total_energy + total_deg + total_dem + total_pv_curt
    schedule["D_peak_kw"] = d_peak
    schedule["energy_cost"] = total_energy
    schedule["degradation_cost"] = total_deg
    schedule["demand_cost"] = total_dem
    schedule["pv_curtail_cost"] = total_pv_curt
    schedule["total_actual_cost"] = total
    schedule["total_profit"] = -total
    schedule["terminal_soc"] = float(schedule["SOC_next"].iloc[-1])
    schedule["terminal_soc_penalty"] = 0.0

    _write_excel_safe(schedule, output_path)
    merged_out = output_path.with_name(f"{output_path.stem}_aligned_input_30s.xlsx")
    merged_export = lower_with_ref.rename(
        columns={
            "timestamp": "time",
            "buy_price": "price_buy",
            "sell_price": "price_sell",
            "pv_kw": "pv(kW)",
            "load_kw": "load(kW)",
        }
    )
    _write_excel_safe(merged_export, merged_out)
    upper_out = output_path.with_name(f"{output_path.stem}_upper_plan_15m.xlsx")
    _write_excel_safe(upper_df, upper_out)
    return schedule


def _load_normalized_input_json(json_path: Path) -> pd.DataFrame:
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    records = payload.get("records", [])
    if not records:
        raise ValueError("标准输入 JSON 中没有 records 数据。")
    merged = pd.DataFrame(records).rename(columns={"time": "timestamp"})
    required = ["timestamp", "price_buy", "price_sell", "pv_kw", "load_kw"]
    missing = [c for c in required if c not in merged.columns]
    if missing:
        raise ValueError(f"标准输入 JSON 缺少字段：{missing}")
    merged["timestamp"] = pd.to_datetime(merged["timestamp"])
    for col in ["price_buy", "price_sell", "pv_kw", "load_kw"]:
        merged[col] = pd.to_numeric(merged[col], errors="coerce")
    merged = merged.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)
    if merged.empty:
        raise ValueError("标准输入 JSON 解析后为空。")
    merged["buy_price"] = merged["price_buy"]
    merged["sell_price"] = merged["price_sell"]
    return merged


def _run_hierarchical_from_json_impl(
    normalized_json_path: Path,
    output_path: Path,
    soc_init: float = 0.5,
    soc_min: Optional[float] = None,
    soc_max: Optional[float] = None,
    horizon: Optional[int] = None,
    mode: str = "profit",
    w_energy: Optional[float] = None,
    w_demand: Optional[float] = None,
    w_degradation: Optional[float] = None,
    w_terminal_soc: Optional[float] = None,
    w_pv_curtail: Optional[float] = None,
    target_terminal_soc: Optional[float] = None,
    mode_profile_path: Optional[str | Path] = None,
    c_pv_curtail: Optional[float] = None,
    p_ch_max_kw: Optional[float] = None,
    p_dis_max_kw: Optional[float] = None,
    p_grid_buy_max_kw: Optional[float] = None,
    p_grid_sell_max_kw: Optional[float] = None,
    demand_charge_rate: Optional[float] = None,
    terminal_soc_hard_min: Optional[float] = None,
    terminal_soc_hard_max: Optional[float] = None,
    terminal_soc_hard_min_ratio: Optional[float] = None,
    upper_interval_seconds: int = 900,
    upper_horizon_steps: Optional[int] = 96,
    lower_horizon_steps: int = 20,
    lower_exec_steps: Optional[int] = None,
    w_track_power: float = 2.0,
    w_track_soc: float = 0.2,
    w_smooth: float = 0.8,
    negative_price_policy: Optional[Dict[str, Any]] = None,
    self_consumption_policy: Optional[Dict[str, Any]] = None,
    pv_headroom_policy: Optional[Dict[str, Any]] = None,
    profit_aggressiveness: Optional[str] = None,
    per_step_settlement_price: Optional[List[float]] = None,
    reserve_soc_windows: Optional[list] = None,
) -> pd.DataFrame:
    merged = _load_normalized_input_json(normalized_json_path)
    merged = merged.copy().reset_index(drop=True)
    interval_seconds = 30
    if len(merged) >= 2:
        interval_seconds = int((merged["timestamp"].iloc[1] - merged["timestamp"].iloc[0]).total_seconds())
    if interval_seconds <= 0:
        interval_seconds = 30

    params = MPCParams(dt_hours=interval_seconds / 3600.0)
    if reserve_soc_windows:
        params.reserve_soc_windows = list(reserve_soc_windows)
    _apply_soc_bounds_on_params(params, soc_init=soc_init, soc_min=soc_min, soc_max=soc_max)
    if c_pv_curtail is not None:
        params.c_pv_curtail = float(c_pv_curtail)
    if demand_charge_rate is not None:
        params.c_demand = float(demand_charge_rate)
    if p_ch_max_kw is not None:
        params.p_ch_max_kw = float(p_ch_max_kw)
    if p_dis_max_kw is not None:
        params.p_dis_max_kw = float(p_dis_max_kw)
    auto_buy = max(100.0, float(merged["load_kw"].max()) * 1.05)
    auto_sell = max(100.0, float(merged["pv_kw"].max()) * 1.05)
    params.p_grid_buy_max_kw = float(p_grid_buy_max_kw) if p_grid_buy_max_kw is not None else auto_buy
    params.p_grid_sell_max_kw = float(p_grid_sell_max_kw) if p_grid_sell_max_kw is not None else auto_sell
    neg_policy = NegativePricePolicy.from_payload(negative_price_policy)
    self_policy = SelfConsumptionPolicy.from_payload(self_consumption_policy)
    headroom_policy = PVHeadroomPolicy.from_payload(pv_headroom_policy)

    cfg_obj = ObjectiveConfig.from_mode(mode, profile_path=mode_profile_path)
    if w_energy is not None:
        cfg_obj.w_energy = float(w_energy)
    if w_demand is not None:
        cfg_obj.w_demand = float(w_demand)
    if w_degradation is not None:
        cfg_obj.w_degradation = float(w_degradation)
    if w_terminal_soc is not None:
        cfg_obj.w_terminal_soc = float(w_terminal_soc)
    if w_pv_curtail is not None:
        cfg_obj.w_pv_curtail = float(w_pv_curtail)
    if target_terminal_soc is not None:
        cfg_obj.target_terminal_soc = float(target_terminal_soc)
    _apply_mode_on_params(params, cfg_obj)
    _apply_profit_aggressiveness(params, cfg_obj, profit_aggressiveness)

    terminal_soc_min_eff = terminal_soc_hard_min
    if terminal_soc_hard_min_ratio is not None:
        if cfg_obj.target_terminal_soc is None:
            raise ValueError("terminal_soc_hard_min_ratio requires target_terminal_soc.")
        ratio_min = float(terminal_soc_hard_min_ratio) * float(cfg_obj.target_terminal_soc)
        terminal_soc_min_eff = max(terminal_soc_min_eff, ratio_min) if terminal_soc_min_eff is not None else ratio_min

    hcfg = HierarchicalConfig(
        upper_interval_seconds=upper_interval_seconds,
        upper_horizon_steps=upper_horizon_steps,
        lower_interval_seconds=interval_seconds,
        lower_horizon_steps=lower_horizon_steps,
        lower_exec_steps=lower_exec_steps,
        w_track_power=w_track_power,
        w_track_soc=w_track_soc,
        w_smooth=w_smooth,
    )

    upper_df, _ = _build_upper_references(
        merged_30s=merged,
        params_base=params,
        cfg_obj=cfg_obj,
        hcfg=hcfg,
        soc_init=soc_init,
        terminal_soc_min=terminal_soc_min_eff,
        terminal_soc_max=terminal_soc_hard_max,
        negative_price_policy=neg_policy,
        self_consumption_policy=self_policy,
        pv_headroom_policy=headroom_policy,
        per_step_settlement_price=per_step_settlement_price,
    )
    lower_with_ref = _expand_upper_refs_to_lower(upper=upper_df, merged_30s=merged, hcfg=hcfg)

    plan_start = pd.to_datetime(upper_df["timestamp"].iloc[0])
    plan_end = pd.to_datetime(upper_df["timestamp"].iloc[-1]) + pd.to_timedelta(
        hcfg.upper_interval_seconds, unit="s"
    )
    lower_with_ref = lower_with_ref[
        (pd.to_datetime(lower_with_ref["timestamp"]) >= plan_start)
        & (pd.to_datetime(lower_with_ref["timestamp"]) < plan_end)
    ].copy()
    lower_settlement_price = _lower_plan_settlement_prices(
        per_step_settlement_price,
        len(lower_with_ref),
    )

    exec_steps = lower_exec_steps if lower_exec_steps is not None else horizon
    if exec_steps is not None:
        if exec_steps <= 0:
            raise ValueError("lower execution steps must be positive.")
        lower_with_ref = lower_with_ref.iloc[:exec_steps].copy()
        if lower_settlement_price is not None:
            lower_settlement_price = lower_settlement_price[: len(lower_with_ref)]

    records: List[Dict[str, object]] = []
    soc_now = soc_init
    p_bat_prev = 0.0
    n = len(lower_with_ref)
    for t in range(n):
        seg = lower_with_ref.iloc[t : min(t + hcfg.lower_horizon_steps, n)].copy().reset_index(drop=True)
        settlement_seg = _slice_price_vector(lower_settlement_price, t, len(seg))
        out = _solve_lower_tracking_mpc(
            seg=seg,
            params=params,
            hcfg=hcfg,
            soc_init=soc_now,
            p_bat_prev=p_bat_prev,
            negative_price_policy=neg_policy,
            self_consumption_policy=self_policy,
            purpose=f"lower_tracking_step_{t}",
            per_step_settlement_price=settlement_seg,
            terminal_soc_min=terminal_soc_min_eff,
        )
        p_ch = out["P_ch_kw"]
        p_dis = out["P_dis_kw"]
        if p_ch > params.action_threshold_kw and p_dis <= params.action_threshold_kw:
            state = "charge"
            power = p_ch
        elif p_dis > params.action_threshold_kw and p_ch <= params.action_threshold_kw:
            state = "discharge"
            power = p_dis
        else:
            state = "idle"
            power = 0.0
        pv_f = float(lower_with_ref.loc[t, "pv_kw"])
        pv_u = out["P_pv_used_kw"]
        pv_c = out["P_pv_curt_kw"]
        if pv_f <= params.action_threshold_kw:
            pv_state = "no_pv"
        elif pv_c <= params.action_threshold_kw:
            pv_state = "pv_full_use"
        elif pv_u <= params.action_threshold_kw:
            pv_state = "pv_all_curtailed"
        else:
            pv_state = "pv_partial_curtail"

        rec = {
            "time": lower_with_ref.loc[t, "timestamp"],
            "state": state,
            "power_kw": power,
            "pv_state": pv_state,
            "P_pv_forecast_kw": pv_f,
            "P_pv_used_kw": out["P_pv_used_kw"],
            "P_pv_curt_kw": out["P_pv_curt_kw"],
            "P_ch_kw": out["P_ch_kw"],
            "P_dis_kw": out["P_dis_kw"],
            "P_buy_kw": out["P_buy_kw"],
            "P_sell_kw": out["P_sell_kw"],
            "P_grid_kw": out["P_grid_kw"],
            "SOC": soc_now,
            "SOC_next": out["SOC_next"],
            "P_bat_ref_kw": float(lower_with_ref.loc[t, "P_bat_ref_kw"]),
            "SOC_ref": float(lower_with_ref.loc[t, "SOC_ref"]),
        }
        records.append(rec)
        soc_now = out["SOC_next"]
        p_bat_prev = out["P_bat_kw"]

    schedule = pd.DataFrame(records)
    if schedule.empty:
        raise ValueError("Hierarchical MPC produced empty schedule.")

    dt_hours = params.dt_hours
    energy_cost = dt_hours * (
        schedule["P_buy_kw"] * lower_with_ref["buy_price"].values
        - schedule["P_sell_kw"] * lower_with_ref["sell_price"].values
    ).sum()
    degradation_cost = dt_hours * params.alpha * (schedule["P_ch_kw"] + schedule["P_dis_kw"]).sum()
    demand_cost = params.c_demand * float(schedule["P_buy_kw"].max())
    effective_pv_curtail_cost = max(float(params.c_pv_curtail), float(self_policy.pv_curtail_penalty))
    pv_curtail_cost = dt_hours * effective_pv_curtail_cost * schedule["P_pv_curt_kw"].sum()
    total_actual_cost = energy_cost + degradation_cost + demand_cost + pv_curtail_cost
    total_profit = -total_actual_cost
    terminal_soc = float(schedule["SOC_next"].iloc[-1])
    terminal_soc_penalty = 0.0
    if cfg_obj.target_terminal_soc is not None and cfg_obj.w_terminal_soc > 0:
        terminal_soc_penalty = cfg_obj.w_terminal_soc * ((terminal_soc - cfg_obj.target_terminal_soc) ** 2)

    schedule["D_peak_kw"] = float(schedule["P_buy_kw"].max())
    schedule["objective_cost"] = total_actual_cost + terminal_soc_penalty
    schedule["energy_cost"] = energy_cost
    schedule["degradation_cost"] = degradation_cost
    schedule["demand_cost"] = demand_cost
    schedule["pv_curtail_cost"] = pv_curtail_cost
    schedule["total_actual_cost"] = total_actual_cost
    schedule["total_profit"] = total_profit
    schedule["terminal_soc"] = terminal_soc
    schedule["terminal_soc_penalty"] = terminal_soc_penalty
    schedule["mode"] = mode

    _write_excel_safe(schedule, output_path)
    merged_out = output_path.with_name(f"{output_path.stem}_aligned_input_30s.xlsx")
    merged_export = merged.rename(
        columns={
            "timestamp": "time",
            "buy_price": "price_buy",
            "sell_price": "price_sell",
            "pv_kw": "pv(kW)",
            "load_kw": "load(kW)",
        }
    )
    _write_excel_safe(merged_export, merged_out)
    upper_out = output_path.with_name(f"{output_path.stem}_upper_plan_15m.xlsx")
    _write_excel_safe(upper_df, upper_out)
    return schedule


def run_hierarchical_from_json(*args: Any, **kwargs: Any) -> pd.DataFrame:
    with _solver_diagnostics_context() as solver_diagnostics:
        schedule = _run_hierarchical_from_json_impl(*args, **kwargs)
        schedule.attrs["solver_diagnostics"] = _summarize_solver_diagnostics(solver_diagnostics)
        return schedule


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LP MPC controller for battery scheduling.")
    parser.add_argument(
        "--input",
        type=str,
        default=None,
        help="Input Excel path. Default: mpc_input_template.xlsx in script directory.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output Excel path. Default: mpc_output_schedule_<mode>.xlsx in script directory.",
    )
    parser.add_argument("--soc-init", type=float, default=0.5, help="Initial SOC in pu.")
    parser.add_argument("--horizon", type=int, default=None, help="Prediction horizon steps.")
    parser.add_argument(
        "--mode",
        type=str,
        default="profit",  ##修改mode
        choices=["profit", "lifetime", "balanced", "peak_shaving"],
        help="Control preference mode.",
    )
    parser.add_argument("--w-energy", type=float, default=None, help="Override weight for energy economics.")
    parser.add_argument("--w-demand", type=float, default=None, help="Override weight for demand charge.")
    parser.add_argument(
        "--w-degradation", type=float, default=None, help="Override weight for battery degradation cost."
    )
    parser.add_argument(
        "--w-terminal-soc", type=float, default=None, help="Override weight for terminal SOC tracking."
    )
    parser.add_argument(
        "--w-pv-curtail", type=float, default=None, help="Override weight for PV curtailment penalty."
    )
    parser.add_argument(
        "--target-terminal-soc", type=float, default=None, help="Target terminal SOC in pu."
    )
    parser.add_argument(
        "--mode-profile-path",
        type=str,
        default=None,
        help="Optional mode profile JSON file or directory. Default uses backend/legacy_mpc_controller/config/mode_profiles/.",
    )
    parser.add_argument(
        "--terminal-soc-hard-min",
        type=float,
        default=None,
        help="Hard lower bound for terminal SOC (pu).",
    )
    parser.add_argument(
        "--terminal-soc-hard-max",
        type=float,
        default=None,
        help="Hard upper bound for terminal SOC (pu).",
    )
    parser.add_argument(
        "--terminal-soc-hard-min-ratio",
        type=float,
        default=None,
        help="Hard lower bound ratio to target_terminal_soc, e.g. 0.95 means SOC_end >= 95%*target.",
    )
    parser.add_argument(
        "--c-pv-curtail",
        type=float,
        default=None,
        help="Unit curtailment penalty in $/kWh (applied to curtailed PV energy).",
    )
    parser.add_argument("--price-file", type=str, default=None, help="Excel path for price data.")
    parser.add_argument("--pv-file", type=str, default=None, help="Excel path for PV data.")
    parser.add_argument("--load-file", type=str, default=None, help="Excel path for load data.")
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=30,
        help="Unified sampling interval in seconds for multi-file input mode.",
    )
    parser.add_argument(
        "--control-arch",
        type=str,
        default="hierarchical",
        choices=["hierarchical", "single"],
        help="Control architecture for three-file mode.",
    )
    parser.add_argument(
        "--upper-interval-seconds",
        type=int,
        default=900,
        help="Upper-layer interval seconds for hierarchical control (default 15min).",
    )
    parser.add_argument(
        "--upper-horizon-steps",
        type=int,
        default=96,
        help="Upper-layer horizon steps (default 96 steps for 24h at 15min).",
    )
    parser.add_argument(
        "--lower-interval-seconds",
        type=int,
        default=None,
        help="Lower-layer interval seconds for hierarchical mode. Default uses --interval-seconds.",
    )
    parser.add_argument(
        "--lower-horizon-steps",
        type=int,
        default=20,
        help="Lower-layer horizon steps (default 20 steps for 10min at 30s).",
    )
    parser.add_argument(
        "--lower-exec-steps",
        type=int,
        default=None,
        help="Lower-layer execution length (steps). If set, overrides --horizon in hierarchical mode.",
    )
    parser.add_argument("--w-track-power", type=float, default=2.0, help="Lower-layer tracking weight for battery power.")
    parser.add_argument("--w-track-soc", type=float, default=0.2, help="Lower-layer tracking weight for SOC.")
    parser.add_argument("--w-smooth", type=float, default=0.8, help="Lower-layer smoothing weight.")
    parser.add_argument(
        "--pv-scale",
        type=float,
        default=None,
        help="Scale factor for PV power. Example: 0.001 converts W to kW. Default: auto.",
    )
    parser.add_argument(
        "--load-scale",
        type=float,
        default=None,
        help="Scale factor for load power. Example: 0.001 converts W to kW. Default: auto.",
    )
    parser.add_argument("--p-ch-max-kw", type=float, default=None, help="Battery max charge power (kW).")
    parser.add_argument("--p-dis-max-kw", type=float, default=None, help="Battery max discharge power (kW).")
    parser.add_argument("--p-grid-buy-max-kw", type=float, default=None, help="Grid max buy power (kW).")
    parser.add_argument("--p-grid-sell-max-kw", type=float, default=None, help="Grid max sell power (kW).")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    base_dir = Path(__file__).resolve().parent
    output_path = (
        Path(args.output)
        if args.output
        else (base_dir / f"mpc_output_schedule_{args.mode}.xlsx")
    )
    use_three_files = all([args.price_file, args.pv_file, args.load_file])
    if use_three_files:
        price_path = Path(args.price_file)
        pv_path = Path(args.pv_file)
        load_path = Path(args.load_file)
        if args.control_arch == "hierarchical":
            lower_interval = args.lower_interval_seconds if args.lower_interval_seconds is not None else args.interval_seconds
            schedule = run_hierarchical_from_sources(
                price_path=price_path,
                pv_path=pv_path,
                load_path=load_path,
                output_path=output_path,
                soc_init=args.soc_init,
                interval_seconds=lower_interval,
                pv_scale=args.pv_scale,
                load_scale=args.load_scale,
                horizon=args.horizon,
                mode=args.mode,
                mode_profile_path=args.mode_profile_path,
                w_energy=args.w_energy,
                w_demand=args.w_demand,
                w_degradation=args.w_degradation,
                w_terminal_soc=args.w_terminal_soc,
                w_pv_curtail=args.w_pv_curtail,
                target_terminal_soc=args.target_terminal_soc,
                c_pv_curtail=args.c_pv_curtail,
                p_ch_max_kw=args.p_ch_max_kw,
                p_dis_max_kw=args.p_dis_max_kw,
                p_grid_buy_max_kw=args.p_grid_buy_max_kw,
                p_grid_sell_max_kw=args.p_grid_sell_max_kw,
                terminal_soc_hard_min=args.terminal_soc_hard_min,
                terminal_soc_hard_max=args.terminal_soc_hard_max,
                terminal_soc_hard_min_ratio=args.terminal_soc_hard_min_ratio,
                upper_interval_seconds=args.upper_interval_seconds,
                upper_horizon_steps=args.upper_horizon_steps,
                lower_horizon_steps=args.lower_horizon_steps,
                lower_exec_steps=args.lower_exec_steps,
                w_track_power=args.w_track_power,
                w_track_soc=args.w_track_soc,
                w_smooth=args.w_smooth,
            )
        else:
            schedule = run_once_from_sources(
                price_path=price_path,
                pv_path=pv_path,
                load_path=load_path,
                output_path=output_path,
                soc_init=args.soc_init,
                interval_seconds=args.interval_seconds,
                pv_scale=args.pv_scale,
                load_scale=args.load_scale,
                horizon=args.horizon,
                mode=args.mode,
                mode_profile_path=args.mode_profile_path,
                w_energy=args.w_energy,
                w_demand=args.w_demand,
                w_degradation=args.w_degradation,
                w_terminal_soc=args.w_terminal_soc,
                w_pv_curtail=args.w_pv_curtail,
                target_terminal_soc=args.target_terminal_soc,
                c_pv_curtail=args.c_pv_curtail,
                p_ch_max_kw=args.p_ch_max_kw,
                p_dis_max_kw=args.p_dis_max_kw,
                p_grid_buy_max_kw=args.p_grid_buy_max_kw,
                p_grid_sell_max_kw=args.p_grid_sell_max_kw,
                terminal_soc_hard_min=args.terminal_soc_hard_min,
                terminal_soc_hard_max=args.terminal_soc_hard_max,
            )
        print(f"Input price: {price_path}")
        print(f"Input pv   : {pv_path}")
        print(f"Input load : {load_path}")
        print(f"Interval   : {(args.lower_interval_seconds if args.lower_interval_seconds is not None else args.interval_seconds)}s")
        print(f"Arch       : {args.control_arch}")
    else:
        input_path = Path(args.input) if args.input else (base_dir / "mpc_input_template.xlsx")
        schedule = run_once(
            excel_path=input_path,
            output_path=output_path,
            soc_init=args.soc_init,
            horizon=args.horizon,
            mode=args.mode,
                mode_profile_path=args.mode_profile_path,
            w_energy=args.w_energy,
            w_demand=args.w_demand,
            w_degradation=args.w_degradation,
            w_terminal_soc=args.w_terminal_soc,
            w_pv_curtail=args.w_pv_curtail,
            target_terminal_soc=args.target_terminal_soc,
            c_pv_curtail=args.c_pv_curtail,
            p_ch_max_kw=args.p_ch_max_kw,
            p_dis_max_kw=args.p_dis_max_kw,
            p_grid_buy_max_kw=args.p_grid_buy_max_kw,
            p_grid_sell_max_kw=args.p_grid_sell_max_kw,
            terminal_soc_hard_min=args.terminal_soc_hard_min,
            terminal_soc_hard_max=args.terminal_soc_hard_max,
        )
        print(f"Input : {input_path}")
    print(f"Output: {output_path}")
    print("")
    print("First 10 MPC actions:")
    print(schedule[["time", "state", "power_kw", "SOC", "SOC_next"]].head(10).to_string(index=False))


if __name__ == "__main__":
    main()
