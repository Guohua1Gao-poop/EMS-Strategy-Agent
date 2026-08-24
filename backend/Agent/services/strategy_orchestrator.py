from __future__ import annotations

import math
from typing import Any

from ..schemas import ImpactMetrics
from .strategy_optimizer import StrategyOptimizer


class StrategyOrchestrator:
    """Turn intent plus forecast insights into page-compatible mode groups."""

    def __init__(self, optimizer: StrategyOptimizer | None = None) -> None:
        self.optimizer = optimizer or StrategyOptimizer()

    def build(
        self,
        base_strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
        forecast_insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> dict[str, Any]:
        optimization = self.optimizer.build(
            base_strategy,
            confirmed_intent,
            page_form_state,
            forecast_insights,
            impact,
        )
        groups = list(optimization.get("groups", []))
        groups = [group for group in groups if group.get("strategy")]
        if self._debug_requested(confirmed_intent):
            groups.append(self._debug_group(confirmed_intent, page_form_state))
        if not groups:
            groups = [self._make_default_group(base_strategy, confirmed_intent, page_form_state, forecast_insights, impact)]
        groups = self._resolve_group_time_conflicts(groups)
        if not groups:
            fallback_groups = [self._make_default_group(base_strategy, confirmed_intent, page_form_state, forecast_insights, impact)]
            groups = self._resolve_group_time_conflicts(fallback_groups) or fallback_groups

        conflicts = self._conflicts(groups)
        active_group = groups[0]
        mode_strategies = {group["mode"]: group["strategy"] for group in groups}
        raw_selected_candidates = optimization.get("selected_candidates", [])
        selected_candidates = self._selected_candidates_from_groups(groups, raw_selected_candidates)
        summary = optimization.get("summary") or self._bundle_summary(groups, forecast_insights)
        if isinstance(raw_selected_candidates, list) and len(selected_candidates) != len(raw_selected_candidates):
            summary = self._bundle_summary(groups, forecast_insights)
        recommended_strategy = {
            **active_group["strategy"],
            "active_mode": active_group["mode"],
            "mode_strategies": mode_strategies,
        }
        return {
            "recommended_strategy": recommended_strategy,
            "strategy_bundle": {
                "version": 1,
                "summary": summary,
                "groups": groups,
                "application_order": [group["mode"] for group in groups],
                "active_mode": active_group["mode"],
                "conflicts": conflicts,
                "forecast_basis": self._forecast_basis(forecast_insights),
                "optimization": {
                    "version": optimization.get("version"),
                    "objective_weights": optimization.get("objective_weights", {}),
                    "candidate_count": optimization.get("candidate_count", 0),
                    "selected_candidates": selected_candidates,
                },
            },
        }

    @classmethod
    def _debug_requested(cls, intent: dict[str, Any]) -> bool:
        return bool(
            intent.get("debug_requested_explicitly")
            or intent.get("requires_debug")
            or cls._mode_key(intent.get("mode")) == "debug"
        )

    @classmethod
    def _target_modes(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        insights: dict[str, Any],
    ) -> list[str]:
        objectives = {str(item) for item in intent.get("objectives", []) if item}
        allowed = [cls._mode_key(item) for item in intent.get("allowed_modes", [])]
        allowed = [item for item in allowed if item]
        modes: list[str] = []
        if "maximize_self_consumption" in objectives or "minimize_grid_export" in objectives:
            modes.append("balanced")
        if objectives.intersection({"reduce_peak", "valley_filling", "cost_optimization", "battery_protection"}):
            modes.append("peak_shaving")
        debug_requested = bool(
            intent.get("debug_requested_explicitly")
            or intent.get("requires_debug")
            or cls._mode_key(intent.get("mode")) == "debug"
        )

        intent_mode = cls._mode_key(intent.get("mode") or base_strategy.get("mode"))
        if not modes and intent_mode and intent_mode != "debug":
            modes.append(intent_mode)
        if not modes:
            if insights.get("recommended_self_consumption_windows"):
                modes.append("balanced")
            if insights.get("recommended_peak_shaving_windows"):
                modes.append("peak_shaving")
        if allowed:
            for mode in allowed:
                if mode != "debug" and mode not in modes:
                    modes.append(mode)
        if debug_requested:
            modes.append("debug")
        # Return ALL valid modes — MasterController decides which are allowed.
        # Old filter only allowed peak_shaving/balanced/debug — killed all new modes.
        return list(dict.fromkeys(modes)) or ["peak_shaving"]

    @staticmethod
    def _mode_key(value: Any) -> str | None:
        text = str(value or "").strip().lower()
        # 18-mode mapping — return the actual mode, not a hardcoded fallback
        mapping = {
            "balanced": "balanced", "balance": "balanced",
            "self_consumption": "self_consumption", "self-consumption": "self_consumption",
            "maximize_self_consumption": "self_consumption",
            "debug": "debug", "debug_mode": "debug", "manual_debug": "debug",
            "peak_shaving": "peak_shaving", "peak-shaving": "peak_shaving",
            "peak shaving": "peak_shaving", "peak shaving & valley filling": "peak_shaving",
            "profit": "profit_maximization", "profit_maximization": "profit_maximization",
            "cost": "profit_maximization", "cost_optimization": "profit_maximization",
            "lifetime": "battery_lifetime", "battery_lifetime": "battery_lifetime",
            "battery_protection": "battery_lifetime",
            "weather_reserve": "weather_reserve", "storm": "weather_reserve",
            "islanding_emergency": "islanding_emergency", "islanding": "islanding_emergency",
            "islanding_critical_soc": "islanding_emergency",
            "negative_price": "negative_price", "zero_export": "zero_export",
            "carbon_avoidance": "carbon_avoidance", "vpp_tracking": "vpp_tracking",
            "reactive_power": "reactive_power", "export_limit": "export_limit",
            "anti_arbitrage": "anti_arbitrage", "power_quality": "power_quality",
        }
        return mapping.get(text)

    @classmethod
    @classmethod
    def _make_default_group(cls, base_strategy, confirmed_intent, page_form_state, forecast_insights, impact):
        """Create a default group matching the confirmed_intent mode, not always peak_shaving."""
        mode = str(confirmed_intent.get("mode") or "").strip().lower()
        if mode in ("islanding_emergency", "islanding_critical_soc"):
            return cls._islanding_group(confirmed_intent, page_form_state)
        return cls._peak_group(base_strategy, confirmed_intent, page_form_state, forecast_insights, impact)

    @classmethod
    def _islanding_group(cls, intent, page_form_state):
        """Minimal islanding emergency group for fallback."""
        return {
            "id": "group-islanding-fallback",
            "mode": "islanding_emergency",
            "title": "孤岛生存",
            "strategy": {
                "mode": "islanding_emergency",
                "grid_import_cap_kw": 0.0,
                "grid_export_cap_kw": 0.0,
                "reserve_minimum_pct": 15.0,
                "maximum_discharge_pct": 100.0,
                "target_terminal_soc": None,
                "secondary_focus": "survival_first",
                "control_window": {"start": "00:00", "end": "23:59", "days": ["mon","tue","wed","thu","fri","sat","sun"]},
                "time_slots": [],
                "power_control_target_applies_to_all_slots": False,
            },
            "forecast_basis": {},
            "expected_effect": "Islanding emergency — survive until grid restoration.",
            "optimization_score": 1.0,
            "selected_candidates": [],
        }

    def _peak_group(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> dict[str, Any]:
        windows = cls._candidate_windows(insights, "recommended_peak_shaving_windows")
        if not windows:
            windows = [cls._window_from_sources(intent, page_form_state)]
        charge_windows = cls._candidate_windows(insights, "recommended_charge_windows")
        target_power = cls._target_power(base_strategy, intent, page_form_state, insights, "Peak Shaving Power")
        max_power = cls._max_power(base_strategy, intent, page_form_state, windows, "max_mpc_discharge_kw")
        soc_limit = cls._soc_limit_pct(base_strategy, intent, page_form_state, default=60)
        slots = []
        for index, window in enumerate(windows[:2]):
            slots.append(
                {
                    "id": f"peak-slot-{index + 1}",
                    "days": cls._days(window),
                    "start": window.get("start") or "18:00",
                    "end": window.get("end") or "22:00",
                    "operation": "discharge",
                    "status": "discharge",
                    "max_power_kw": max_power,
                    "control_target": "Peak Shaving Power",
                    "target_power_kw": target_power,
                    "allow_grid_charging": True,
                    "soc_limit_pct": soc_limit,
                    "forecast_basis": cls._window_basis(window, "load peak or MPC discharge"),
                    "expected_effect": "Discharge in this window to reduce forecast import peaks while respecting the SOC limit.",
                }
            )
        if cls._wants_valley_filling(intent) and charge_windows:
            charge = charge_windows[0]
            slots.insert(
                0,
                {
                    "id": "peak-charge-slot-1",
                    "days": cls._days(charge),
                    "start": charge.get("start") or "00:00",
                    "end": charge.get("end") or "06:00",
                    "operation": "charge",
                    "status": "charge",
                    "max_power_kw": cls._max_power(base_strategy, intent, page_form_state, [charge], "max_mpc_charge_kw"),
                    "control_target": "Peak Shaving Power",
                    "target_power_kw": target_power,
                    "allow_grid_charging": True,
                    "soc_limit_pct": max(soc_limit, 80),
                    "forecast_basis": cls._window_basis(charge, "low price or MPC charge"),
                    "expected_effect": "Charge before the peak window so the battery has usable energy for peak shaving.",
                },
            )
        strategy = {
            **base_strategy,
            "mode": "peak_shaving",
            "secondary_focus": base_strategy.get("secondary_focus") or intent.get("secondary_focus") or "reduce_evening_peak",
            "grid_import_cap_kw": target_power,
            "target_terminal_soc": cls._pct_to_ratio(soc_limit),
            "control_window": cls._control_window_from_slots(slots),
            "time_slots": slots,
            "power_control_target_applies_to_all_slots": False,
        }
        return {
            "id": "group-peak-shaving",
            "mode": "peak_shaving",
            "title": "Peak Shaving & Valley Filling",
            "strategy": strategy,
            "forecast_basis": cls._forecast_basis(insights),
            "expected_effect": "Use forecast high-import windows and MPC discharge tendency to reduce peak demand.",
        }

    @classmethod
    def _self_consumption_group(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> dict[str, Any]:
        windows = cls._candidate_windows(insights, "recommended_self_consumption_windows")
        if not windows:
            windows = [cls._window_from_sources(intent, page_form_state)]
        target = cls._self_global_target(intent, page_form_state)
        target_power = cls._target_power(base_strategy, intent, page_form_state, insights, target)
        max_power = cls._max_power(base_strategy, intent, page_form_state, windows, "max_mpc_charge_kw")
        soc_limit = cls._soc_limit_pct(base_strategy, intent, page_form_state, default=70)
        slots = []
        for index, window in enumerate(windows[:2]):
            slots.append(
                {
                    "id": f"self-slot-{index + 1}",
                    "days": cls._days(window),
                    "start": window.get("start") or "08:00",
                    "end": window.get("end") or "18:00",
                    "operation": "charge",
                    "status": "active",
                    "max_power_kw": max_power,
                    "control_target": target,
                    "target_power_kw": target_power,
                    "allow_grid_charging": cls._allow_grid_charging(intent, page_form_state),
                    "soc_limit_pct": soc_limit,
                    "forecast_basis": cls._window_basis(window, "PV surplus or MPC charge"),
                    "expected_effect": "Keep self-consumption active in this window and limit grid charging according to the page control.",
                }
            )
        strategy = {
            **base_strategy,
            "mode": "balanced",
            "secondary_focus": base_strategy.get("secondary_focus") or intent.get("secondary_focus") or "minimize_grid_export",
            "global_power_control_target": target,
            "global_target_power_kw": target_power,
            "power_control_target_applies_to_all_slots": True,
            "target_terminal_soc": cls._pct_to_ratio(soc_limit),
            "control_window": cls._control_window_from_slots(slots),
            "time_slots": slots,
        }
        if target == "Sell-to-Grid Power":
            strategy["grid_export_cap_kw"] = target_power
        else:
            strategy["grid_import_cap_kw"] = target_power
        return {
            "id": "group-self-consumption",
            "mode": "balanced",
            "title": "Maximise Self-consumption",
            "strategy": strategy,
            "forecast_basis": cls._forecast_basis(insights),
            "expected_effect": "Use forecast PV surplus windows to improve local energy consumption before export.",
        }

    @classmethod
    def _debug_group(cls, intent: dict[str, Any], page_form_state: dict[str, Any]) -> dict[str, Any]:
        debug_mode = page_form_state.get("debug_mode") if isinstance(page_form_state.get("debug_mode"), dict) else {}
        intent_debug = intent.get("debug_mode") if isinstance(intent.get("debug_mode"), dict) else {}
        operation = str(intent.get("debug_operation") or intent_debug.get("operation") or page_form_state.get("debug_operation") or debug_mode.get("operation") or "run").lower()
        if operation not in {"run", "stop"}:
            operation = "run"
        config = {
            "operation": operation,
            "phase_a_power_kw": cls._first_number(intent.get("phase_a_power_kw"), intent_debug.get("phase_a_power_kw"), page_form_state.get("phase_a_power_kw"), debug_mode.get("phase_a_power_kw"), 30),
            "phase_b_power_kw": cls._first_number(intent.get("phase_b_power_kw"), intent_debug.get("phase_b_power_kw"), page_form_state.get("phase_b_power_kw"), debug_mode.get("phase_b_power_kw"), 30),
            "phase_c_power_kw": cls._first_number(intent.get("phase_c_power_kw"), intent_debug.get("phase_c_power_kw"), page_form_state.get("phase_c_power_kw"), debug_mode.get("phase_c_power_kw"), 30),
        }
        strategy = {
            "mode": "debug",
            "secondary_focus": intent.get("secondary_focus") or "minimize_grid_export",
            "debug_mode": config,
            "debug_operation": config["operation"],
            "phase_a_power_kw": config["phase_a_power_kw"],
            "phase_b_power_kw": config["phase_b_power_kw"],
            "phase_c_power_kw": config["phase_c_power_kw"],
        }
        return {
            "id": "group-debug",
            "mode": "debug",
            "title": "Debug Mode",
            "strategy": strategy,
            "forecast_basis": {},
            "expected_effect": "Apply manual Run/Stop and phase power settings only for commissioning or debugging.",
            "requires_debug_confirmation": True,
        }

    @staticmethod
    def _candidate_windows(insights: dict[str, Any], key: str) -> list[dict[str, Any]]:
        windows = insights.get(key)
        return [dict(item) for item in windows if isinstance(item, dict)] if isinstance(windows, list) else []

    @staticmethod
    def _window_from_sources(intent: dict[str, Any], page_form_state: dict[str, Any]) -> dict[str, Any]:
        for source in (intent.get("control_window"), page_form_state.get("control_window")):
            if isinstance(source, dict):
                return {
                    "start": str(source.get("start") or "00:00")[:5],
                    "end": str(source.get("end") or "23:59")[:5],
                    "days": list(source.get("days") or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]),
                }
        return {"start": "00:00", "end": "23:59", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}

    @staticmethod
    def _days(window: dict[str, Any]) -> list[str]:
        days = [str(day).lower() for day in window.get("days", []) if str(day).lower() in {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}]
        return list(dict.fromkeys(days)) or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

    @classmethod
    def _target_power(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        target: str,
    ) -> float:
        if target == "Sell-to-Grid Power":
            explicit = cls._first_number(
                intent.get("grid_export_cap_kw"),
                page_form_state.get("grid_export_cap_kw"),
                base_strategy.get("grid_export_cap_kw"),
                page_form_state.get("global_target_power_kw"),
            )
            return explicit if explicit is not None else 0.0
        if cls._uses_profit_feasibility_cap(intent):
            explicit = cls._first_number(
                intent.get("grid_import_cap_kw"),
                base_strategy.get("grid_import_cap_kw"),
                page_form_state.get("grid_import_cap_kw"),
                page_form_state.get("global_target_power_kw"),
            )
        else:
            explicit = cls._first_number(
                intent.get("grid_import_cap_kw"),
                page_form_state.get("grid_import_cap_kw"),
                base_strategy.get("grid_import_cap_kw"),
                page_form_state.get("global_target_power_kw"),
            )
        if explicit is not None:
            return explicit
        summary = insights.get("summary") if isinstance(insights.get("summary"), dict) else {}
        threshold = insights.get("thresholds") if isinstance(insights.get("thresholds"), dict) else {}
        return cls._round(cls._first_number(threshold.get("load_peak_kw"), summary.get("max_baseline_import_kw"), 0) or 0.0)

    @classmethod
    def _max_power(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        windows: list[dict[str, Any]],
        window_field: str,
    ) -> float:
        if cls._uses_profit_feasibility_cap(intent):
            explicit = cls._first_number(page_form_state.get("maximum_discharge_kw"), base_strategy.get("grid_import_cap_kw"), page_form_state.get("grid_import_cap_kw"))
        else:
            explicit = cls._first_number(page_form_state.get("maximum_discharge_kw"), page_form_state.get("grid_import_cap_kw"), base_strategy.get("grid_import_cap_kw"))
        window_value = max((cls._first_number(window.get(window_field)) or 0.0 for window in windows), default=0.0)
        value = window_value or explicit or 10.0
        return cls._round(max(1.0, value))

    @staticmethod
    def _uses_profit_feasibility_cap(intent: dict[str, Any]) -> bool:
        objectives = {str(item) for item in intent.get("objectives", []) if item} if isinstance(intent.get("objectives"), list) else set()
        mode = str(intent.get("mode") or "").strip().lower()
        return mode == "profit" or bool(objectives.intersection({"cost_optimization", "profit", "maximize_profit"}))

    @classmethod
    def _soc_limit_pct(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        default: float,
    ) -> float:
        intent_soc = intent.get("target_terminal_soc") if intent.get("target_terminal_soc_source") == "user_objective" else None
        value = cls._first_number(
            intent_soc,
            base_strategy.get("target_terminal_soc"),
            page_form_state.get("target_terminal_soc"),
            intent.get("target_terminal_soc"),
            default,
        )
        if value is None:
            return default
        pct = value * 100 if 0 <= value <= 1 else value
        return cls._round(max(0.0, min(100.0, pct)))

    @staticmethod
    def _pct_to_ratio(value: Any) -> float:
        number = float(value or 0)
        return round(number / 100.0 if number > 1 else number, 6)

    @staticmethod
    def _self_global_target(intent: dict[str, Any], page_form_state: dict[str, Any]) -> str:
        explicit = str(page_form_state.get("global_power_control_target") or "").strip()
        if explicit in {"Peak Shaving Power", "Sell-to-Grid Power"}:
            return explicit
        objectives = {str(item) for item in intent.get("objectives", [])}
        if "minimize_grid_export" in objectives or "maximize_self_consumption" in objectives:
            return "Sell-to-Grid Power"
        return "Peak Shaving Power"

    @staticmethod
    def _allow_grid_charging(intent: dict[str, Any], page_form_state: dict[str, Any]) -> bool:
        for slot in page_form_state.get("time_slots", []) if isinstance(page_form_state.get("time_slots"), list) else []:
            if isinstance(slot, dict) and slot.get("allow_grid_charging") is not None:
                return bool(slot.get("allow_grid_charging"))
        objectives = {str(item) for item in intent.get("objectives", [])}
        return "valley_filling" in objectives or "cost_optimization" in objectives

    @staticmethod
    def _wants_valley_filling(intent: dict[str, Any]) -> bool:
        objectives = {str(item) for item in intent.get("objectives", [])}
        return bool(objectives.intersection({"valley_filling", "cost_optimization", "reduce_peak"}))

    @staticmethod
    def _window_basis(window: dict[str, Any], label: str) -> str:
        return (
            f"{label}: {window.get('start', '00:00')}-{window.get('end', '23:59')}, "
            f"baseline import {window.get('max_baseline_import_kw', 0)} kW, "
            f"PV surplus {window.get('max_pv_surplus_kw', 0)} kW."
        )

    @staticmethod
    def _forecast_basis(insights: dict[str, Any]) -> dict[str, Any]:
        summary = insights.get("summary") if isinstance(insights.get("summary"), dict) else {}
        return {
            "max_baseline_import_kw": summary.get("max_baseline_import_kw"),
            "max_pv_surplus_kw": summary.get("max_pv_surplus_kw"),
            "min_soc": summary.get("min_soc"),
            "records_count": insights.get("records_count"),
        }

    @staticmethod
    def _control_window_from_slots(slots: list[dict[str, Any]]) -> dict[str, Any]:
        if not slots:
            return {"start": "00:00", "end": "23:59", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}
        return {
            "start": slots[0].get("start") or "00:00",
            "end": slots[-1].get("end") or "23:59",
            "days": list(dict.fromkeys(day for slot in slots for day in slot.get("days", []))),
        }

    @classmethod
    def _resolve_group_time_conflicts(cls, groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for group_index, group in enumerate(groups):
            if not isinstance(group, dict) or group.get("mode") == "debug":
                continue
            strategy = group.get("strategy") if isinstance(group.get("strategy"), dict) else {}
            slots = strategy.get("time_slots") if isinstance(strategy.get("time_slots"), list) else []
            for slot_index, slot in enumerate(slots):
                if not isinstance(slot, dict):
                    continue
                candidates.append(
                    {
                        "group_index": group_index,
                        "slot_index": slot_index,
                        "group": group,
                        "slot": slot,
                        "priority": cls._slot_priority(group, slot, group_index, slot_index),
                    }
                )

        accepted: list[dict[str, Any]] = []
        for candidate in sorted(candidates, key=lambda item: item["priority"], reverse=True):
            if any(cls._overlaps(candidate["slot"], item["slot"]) for item in accepted):
                continue
            accepted.append(candidate)

        accepted_by_group: dict[int, set[int]] = {}
        for candidate in accepted:
            accepted_by_group.setdefault(candidate["group_index"], set()).add(candidate["slot_index"])

        clean_groups: list[dict[str, Any]] = []
        for group_index, group in enumerate(groups):
            if not isinstance(group, dict):
                continue
            if group.get("mode") == "debug":
                clean_groups.append(group)
                continue
            strategy = group.get("strategy") if isinstance(group.get("strategy"), dict) else {}
            slots = strategy.get("time_slots") if isinstance(strategy.get("time_slots"), list) else None
            if slots is None:
                clean_groups.append(group)
                continue

            keep_indices = accepted_by_group.get(group_index, set())
            filtered_slots = [
                dict(slot)
                for slot_index, slot in enumerate(slots)
                if isinstance(slot, dict) and slot_index in keep_indices
            ]
            if not filtered_slots:
                continue

            clean_strategy = dict(strategy)
            clean_strategy["time_slots"] = filtered_slots
            clean_strategy["control_window"] = cls._control_window_from_slots(filtered_slots)
            clean_group = dict(group)
            clean_group["strategy"] = clean_strategy
            clean_group["optimization_score"] = cls._avg_slot_score(filtered_slots, group.get("optimization_score"))
            if isinstance(group.get("selected_candidates"), list):
                keep_keys = {cls._slot_key(slot, group.get("mode")) for slot in filtered_slots}
                clean_group["selected_candidates"] = [
                    candidate
                    for candidate in group["selected_candidates"]
                    if cls._slot_key(candidate, group.get("mode")) in keep_keys
                ]
            clean_groups.append(clean_group)
        return clean_groups

    @classmethod
    def _selected_candidates_from_groups(cls, groups: list[dict[str, Any]], candidates: Any) -> list[dict[str, Any]]:
        if not isinstance(candidates, list):
            return []
        keep_keys = {
            cls._slot_key(slot, group.get("mode"))
            for group in groups
            if isinstance(group, dict)
            for slot in (group.get("strategy", {}).get("time_slots", []) if isinstance(group.get("strategy"), dict) else [])
            if isinstance(slot, dict)
        }
        if not keep_keys:
            return []
        return [
            candidate
            for candidate in candidates
            if isinstance(candidate, dict) and cls._slot_key(candidate, candidate.get("mode")) in keep_keys
        ]

    @classmethod
    def _slot_priority(cls, group: dict[str, Any], slot: dict[str, Any], group_index: int, slot_index: int) -> tuple[float, int, int, int, int]:
        score = cls._first_number(slot.get("optimization_score"), group.get("optimization_score"), 0.0) or 0.0
        operation = str(slot.get("operation") or slot.get("status") or "").strip().lower()
        operation_priority = 2 if operation == "discharge" else 1 if operation == "charge" else 0
        mode = cls._mode_key(group.get("mode") or slot.get("mode"))
        mode_priority = 2 if mode == "peak_shaving" else 1 if mode == "balanced" else 0
        return (score, operation_priority, mode_priority, -group_index, -slot_index)

    @classmethod
    def _slot_key(cls, slot: dict[str, Any], mode: Any = None) -> tuple[Any, ...]:
        normalized_mode = cls._mode_key(mode or slot.get("mode")) or str(mode or slot.get("mode") or "")
        operation = str(slot.get("operation") or slot.get("status") or "").strip().lower()
        if operation == "active":
            operation = "charge"
        return (
            normalized_mode,
            str(slot.get("start") or "")[:5],
            str(slot.get("end") or "")[:5],
            operation,
            tuple(cls._valid_days(slot.get("days"))),
        )

    @classmethod
    def _avg_slot_score(cls, slots: list[dict[str, Any]], fallback: Any = None) -> float:
        scores = [cls._first_number(slot.get("optimization_score")) for slot in slots]
        scores = [score for score in scores if score is not None]
        if scores:
            return round(sum(scores) / len(scores), 6)
        return cls._round(fallback)

    @classmethod
    def _conflicts(cls, groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
        conflicts: list[dict[str, Any]] = []
        business_groups = [group for group in groups if group.get("mode") != "debug"]
        debug = next((group for group in groups if group.get("mode") == "debug"), None)
        if debug and business_groups:
            conflicts.append(
                {
                    "severity": "warning",
                    "reason": "Debug Mode is a manual testing mode. Confirm commissioning intent before applying it with normal strategy groups.",
                }
            )
        business_slots: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for group in business_groups:
            slots = group.get("strategy", {}).get("time_slots", [])
            for slot in slots if isinstance(slots, list) else []:
                if isinstance(slot, dict):
                    business_slots.append((group, slot))
        for left_index, (left_group, left) in enumerate(business_slots):
            for right_group, right in business_slots[left_index + 1 :]:
                if cls._overlaps(left, right):
                    conflicts.append(
                        {
                            "severity": "warning",
                            "mode": left_group.get("mode"),
                            "other_mode": right_group.get("mode"),
                            "reason": f"Time slots {left.get('start')}-{left.get('end')} and {right.get('start')}-{right.get('end')} overlap.",
                        }
                    )
        return conflicts

    @classmethod
    def _overlaps(cls, left: dict[str, Any], right: dict[str, Any]) -> bool:
        return any(
            left_start < right_end and right_start < left_end
            for left_start, left_end in cls._slot_ranges(left)
            for right_start, right_end in cls._slot_ranges(right)
        )

    @classmethod
    def _slot_ranges(cls, slot: dict[str, Any]) -> list[tuple[int, int]]:
        start = cls._minutes(slot.get("start"))
        end = cls._minutes(slot.get("end"))
        if start is None or end is None:
            return []
        if start == end:
            end = start + 15
        ranges: list[tuple[int, int]] = []
        for day in cls._valid_days(slot.get("days")):
            day_index = cls._day_index(day)
            if day_index is None:
                continue
            base = day_index * 1440
            if end > start and end <= 1440:
                ranges.append((base + start, base + end))
                continue
            wrapped_end = end % 1440
            ranges.append((base + start, base + 1440))
            if wrapped_end > 0:
                next_base = ((day_index + 1) % 7) * 1440
                ranges.append((next_base, next_base + wrapped_end))
        return ranges

    @staticmethod
    def _valid_days(days: Any) -> list[str]:
        valid = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        normalized = [str(day).strip().lower() for day in days] if isinstance(days, list) else []
        normalized = [day for day in normalized if day in valid]
        return list(dict.fromkeys(normalized)) or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

    @staticmethod
    def _day_index(day: str) -> int | None:
        order = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
        return order.get(str(day).strip().lower())

    @staticmethod
    def _minutes(value: Any) -> int | None:
        text = str(value or "")[:5]
        if ":" not in text:
            return None
        try:
            hour, minute = text.split(":", 1)
            return int(hour) * 60 + int(minute)
        except ValueError:
            return None

    @staticmethod
    def _bundle_summary(groups: list[dict[str, Any]], insights: dict[str, Any]) -> str:
        titles = ", ".join(group["title"] for group in groups)
        count = insights.get("records_count") or 0
        return f"Generated {len(groups)} mode group(s) from user intent and {count} forecast/MPC records: {titles}."

    @staticmethod
    def _first_number(*values: Any) -> float | None:
        for value in values:
            if value is None or value == "":
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                return round(number, 6)
        return None

    @staticmethod
    def _round(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return round(number, 6)
