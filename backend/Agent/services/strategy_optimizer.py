from __future__ import annotations

import math
from typing import Any

from ..schemas import ImpactMetrics


class StrategyOptimizer:
    """Score forecast/MPC windows and compose page-compatible strategy slots."""

    BUSINESS_MODES = {
        "profit", "profit_maximization", "peak_shaving", "weather_reserve",
        "islanding_emergency", "islanding_critical_soc", "battery_lifetime",
        "self_consumption", "balanced",
        "negative_price", "zero_export", "carbon_avoidance",
        "vpp_tracking", "reactive_power", "export_limit", "anti_arbitrage",
        "power_quality",
    }

    def build(
        self,
        base_strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
        forecast_insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> dict[str, Any]:
        allowed_modes = self._business_modes(confirmed_intent, forecast_insights)
        weights = self._objective_weights(confirmed_intent)
        candidates = self._dedupe_candidates(
            self._candidate_windows(
                allowed_modes=allowed_modes,
                intent=confirmed_intent,
                page_form_state=page_form_state,
                insights=forecast_insights,
                weights=weights,
            )
        )
        selected = self._select_candidates(candidates, confirmed_intent)
        groups = self._groups_from_candidates(
            selected,
            base_strategy=base_strategy,
            intent=confirmed_intent,
            page_form_state=page_form_state,
            insights=forecast_insights,
            impact=impact,
        )
        return {
            "version": 1,
            "objective_weights": weights,
            "candidate_count": len(candidates),
            "selected_candidates": [self._candidate_public(candidate) for candidate in selected],
            "groups": groups,
            "summary": self._summary(weights, selected),
        }

    @classmethod
    def _candidate_windows(
        cls,
        *,
        allowed_modes: set[str],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        weights: dict[str, float],
    ) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        windows = insights.get("windows") if isinstance(insights.get("windows"), dict) else {}
        candidates.extend(
            cls._requested_window_candidates(
                allowed_modes=allowed_modes,
                intent=intent,
                page_form_state=page_form_state,
                insights=insights,
                weights=weights,
            )
        )
        constraints = intent.get("constraints") if isinstance(intent.get("constraints"), dict) else {}
        forbid_low_price_charging = bool(constraints.get("forbid_low_price_charging"))

        # Mode-agnostic candidate generation: for each allowed mode, generate
        # appropriate charge/discharge candidates based on forecast windows.
        for mode in sorted(allowed_modes):
            if mode in {"peak_shaving", "weather_reserve", "profit", "profit_maximization"}:
                # Charge candidates: valley/cheap windows
                for kind in ("negative_price", "mpc_charge", "low_price"):
                    if forbid_low_price_charging and kind in {"negative_price", "low_price"}:
                        continue
                    for window in cls._windows(windows, kind):
                        if kind == "mpc_charge" and cls._number(window.get("max_pv_surplus_kw")):
                            continue
                        candidates.append(cls._candidate(
                            mode=mode, purpose="valley_charge", operation="charge",
                            source_kind=kind, window=window, intent=intent,
                            page_form_state=page_form_state, insights=insights, weights=weights,
                        ))
                # Discharge candidates: peak/expensive windows
                for kind in ("mpc_discharge", "load_peak", "high_price"):
                    for window in cls._windows(windows, kind):
                        candidates.append(cls._candidate(
                            mode=mode, purpose="peak_discharge", operation="discharge",
                            source_kind=kind, window=window, intent=intent,
                            page_form_state=page_form_state, insights=insights, weights=weights,
                        ))

            elif mode in {"balanced", "self_consumption", "zero_export", "export_limit", "anti_arbitrage"}:
                for kind in ("pv_surplus", "mpc_charge"):
                    for window in cls._windows(windows, kind):
                        candidates.append(cls._candidate(
                            mode=mode, purpose="self_consumption", operation="charge",
                            source_kind=kind, window=window, intent=intent,
                            page_form_state=page_form_state, insights=insights, weights=weights,
                        ))

            elif mode in {"islanding_emergency", "islanding_critical_soc", "power_quality"}:
                # Islanding: discharge only, survive
                for kind in ("mpc_discharge", "load_peak"):
                    for window in cls._windows(windows, kind):
                        candidates.append(cls._candidate(
                            mode=mode, purpose="survival_discharge", operation="discharge",
                            source_kind=kind, window=window, intent=intent,
                            page_form_state=page_form_state, insights=insights, weights=weights,
                        ))

            elif mode in {"battery_lifetime", "carbon_avoidance"}:
                for kind in ("pv_surplus", "low_price"):
                    for window in cls._windows(windows, kind):
                        candidates.append(cls._candidate(
                            mode=mode, purpose="gentle_charge", operation="charge",
                            source_kind=kind, window=window, intent=intent,
                            page_form_state=page_form_state, insights=insights, weights=weights,
                        ))

        if not candidates:
            fallback = cls._fallback_window(intent, page_form_state)
            mode = "balanced" if "balanced" in allowed_modes and "peak_shaving" not in allowed_modes else "peak_shaving"
            purpose = "self_consumption" if mode == "balanced" else "peak_discharge"
            candidates.append(
                cls._candidate(
                    mode=mode,
                    purpose=purpose,
                    operation="charge" if mode == "balanced" else "discharge",
                    source_kind="requested_window",
                    window=fallback,
                    intent=intent,
                    page_form_state=page_form_state,
                    insights=insights,
                    weights=weights,
                )
            )
        return candidates

    @classmethod
    def _requested_window_candidates(
        cls,
        *,
        allowed_modes: set[str],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        weights: dict[str, float],
    ) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        requested = intent.get("requested_windows") if isinstance(intent.get("requested_windows"), list) else []
        for window in requested:
            if not isinstance(window, dict) or window.get("source") != "user_objective":
                continue
            operation = str(window.get("operation") or "").strip().lower()
            if operation not in {"charge", "discharge"}:
                continue
            purpose = str(window.get("purpose") or "").strip().lower()
            if purpose not in {"valley_charge", "peak_discharge", "self_consumption"}:
                purpose = "valley_charge" if operation == "charge" else "peak_discharge"
            mode = "balanced" if purpose == "self_consumption" else "peak_shaving"
            if mode not in cls.BUSINESS_MODES:
                continue
            if mode not in allowed_modes and allowed_modes:
                continue
            candidates.append(
                cls._candidate(
                    mode=mode,
                    purpose=purpose,
                    operation=operation,
                    source_kind="user_requested_window",
                    window=window,
                    intent=intent,
                    page_form_state=page_form_state,
                    insights=insights,
                    weights=weights,
                )
            )
        return candidates

    @classmethod
    def _candidate(
        cls,
        *,
        mode: str,
        purpose: str,
        operation: str,
        source_kind: str,
        window: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        weights: dict[str, float],
    ) -> dict[str, Any]:
        component_scores = cls._component_scores(purpose, operation, source_kind, window, insights, intent)
        total = sum(component_scores[key] * weights.get(key, 0.0) for key in component_scores)
        total += cls._source_bonus(source_kind)
        if cls._explicitly_requested(purpose, intent):
            total += 0.08
        if cls._risk_preference(intent) == "low" and purpose == "valley_charge":
            total += 0.03
        total = round(max(0.0, min(1.0, total)), 6)
        start = str(window.get("start") or "00:00")[:5]
        end = cls._nonzero_end(start, str(window.get("end") or "23:59")[:5], window)
        days = cls._days(window)
        return {
            "id": f"{mode}-{purpose}-{source_kind}-{start}-{end}-{'-'.join(days)}",
            "mode": mode,
            "purpose": purpose,
            "operation": operation,
            "source_kind": source_kind,
            "start": start,
            "end": end,
            "days": days,
            "score": total,
            "component_scores": component_scores,
            "window": dict(window),
            "reason": cls._candidate_reason(purpose, source_kind, window, component_scores),
        }

    @classmethod
    def _component_scores(
        cls,
        purpose: str,
        operation: str,
        source_kind: str,
        window: dict[str, Any],
        insights: dict[str, Any],
        intent: dict[str, Any],
    ) -> dict[str, float]:
        summary = insights.get("summary") if isinstance(insights.get("summary"), dict) else {}
        thresholds = insights.get("thresholds") if isinstance(insights.get("thresholds"), dict) else {}
        max_import = cls._positive(summary.get("max_baseline_import_kw"), window.get("max_baseline_import_kw"), 1.0)
        max_pv_surplus = cls._positive(summary.get("max_pv_surplus_kw"), window.get("max_pv_surplus_kw"), 1.0)
        max_charge = cls._positive(thresholds.get("mpc_charge_kw"), window.get("max_mpc_charge_kw"), 1.0)
        max_discharge = cls._positive(thresholds.get("mpc_discharge_kw"), window.get("max_mpc_discharge_kw"), 1.0)
        high_price = cls._number(thresholds.get("high_price"))
        low_price = cls._number(thresholds.get("low_price"))
        avg_price = cls._number(window.get("avg_price_buy"))

        import_score = cls._ratio(window.get("max_baseline_import_kw"), max_import)
        pv_score = cls._ratio(window.get("max_pv_surplus_kw"), max_pv_surplus)
        mpc_charge = cls._ratio(window.get("max_mpc_charge_kw"), max_charge)
        mpc_discharge = cls._ratio(window.get("max_mpc_discharge_kw"), max_discharge)
        high_price_score = cls._high_price_score(avg_price, high_price, low_price)
        low_price_score = cls._low_price_score(avg_price, high_price, low_price)
        if source_kind == "negative_price":
            low_price_score = 1.0
        soc_safety = cls._soc_safety_score(window, intent)

        if purpose == "self_consumption":
            cost = 0.35 * pv_score + 0.25 * mpc_charge + 0.20 * low_price_score + 0.20 * cls._ratio(window.get("max_mpc_sell_kw"), max_pv_surplus)
            peak = 0.25 * import_score
            self_score = 0.55 * pv_score + 0.30 * mpc_charge + 0.15 * cls._ratio(window.get("avg_pv_surplus_kw"), max_pv_surplus)
            safety = 0.65 * soc_safety + 0.35 * (1.0 - cls._ratio(window.get("max_mpc_discharge_kw"), max_discharge * 1.5))
            mpc = max(mpc_charge, cls._ratio(window.get("max_mpc_sell_kw"), max_pv_surplus))
        elif operation == "charge":
            cost = 0.50 * low_price_score + 0.35 * mpc_charge + 0.15 * pv_score
            peak = 0.20 * import_score
            self_score = 0.25 * pv_score + 0.20 * mpc_charge
            safety = 0.60 * soc_safety + 0.40 * mpc_charge
            mpc = mpc_charge
        else:
            cost = 0.40 * high_price_score + 0.30 * mpc_discharge + 0.20 * import_score + 0.10 * cls._ratio(window.get("max_mpc_sell_kw"), max_import)
            peak = 0.55 * import_score + 0.35 * mpc_discharge + 0.10 * high_price_score
            self_score = 0.05 * pv_score
            safety = 0.70 * soc_safety + 0.30 * (1.0 - min(1.0, mpc_discharge * 0.75))
            mpc = mpc_discharge

        if source_kind.startswith("mpc_"):
            mpc = max(mpc, 0.85)
        return {
            "cost": cls._clamp(cost),
            "peak": cls._clamp(peak),
            "self_consumption": cls._clamp(self_score),
            "safety": cls._clamp(safety),
            "mpc": cls._clamp(mpc),
        }

    @classmethod
    def _select_candidates(cls, candidates: list[dict[str, Any]], intent: dict[str, Any]) -> list[dict[str, Any]]:
        if not candidates:
            return []
        objectives = cls._objectives(intent)
        desired = cls._desired_purposes(objectives)
        threshold = 0.12 if len(candidates) == 1 else 0.20
        selected: list[dict[str, Any]] = []
        for candidate in sorted(
            [item for item in candidates if item.get("source_kind") == "user_requested_window"],
            key=lambda item: (cls._day_order(item), cls._minutes(item.get("start"))),
        ):
            if not cls._conflicts_any(candidate, selected):
                selected.append(candidate)

        for purpose in desired:
            best = cls._best_candidate(candidates, purpose, selected, threshold)
            if best is not None:
                selected.append(best)

        max_total = 5 if "cost_optimization" in objectives else 4
        for candidate in sorted(candidates, key=lambda item: item.get("score", 0), reverse=True):
            if len(selected) >= max_total:
                break
            if candidate in selected:
                continue
            if candidate.get("score", 0) < threshold:
                continue
            if cls._conflicts_any(candidate, selected):
                continue
            if cls._count_mode(selected, str(candidate.get("mode"))) >= 3:
                continue
            selected.append(candidate)

        if not selected:
            selected.append(max(candidates, key=lambda item: item.get("score", 0)))
        return cls._sort_selected(selected)

    @classmethod
    def _groups_from_candidates(
        cls,
        selected: list[dict[str, Any]],
        *,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> list[dict[str, Any]]:
        groups: list[dict[str, Any]] = []
        by_mode: dict[str, list[dict[str, Any]]] = {}
        for candidate in selected:
            by_mode.setdefault(str(candidate.get("mode")), []).append(candidate)

        # Mode → group generator mapping (15 profiles)
        mode_handlers = {
            "profit": ("_profit_group", "利润/套利优先"),
            "profit_maximization": ("_profit_group", "利润/套利优先"),
            "peak_shaving": ("_peak_group", "削峰填谷"),
            "weather_reserve": ("_peak_group", "极端天气防御"),
            "islanding_emergency": ("_islanding_group", "孤岛生存"),
            "islanding_critical_soc": ("_islanding_group", "孤岛生存"),
            "battery_lifetime": ("_battery_life_group", "电池寿命保护"),
            "self_consumption": ("_self_consumption_group", "自发自用"),
            "balanced": ("_self_consumption_group", "综合平衡"),
            "negative_price": ("_profit_group", "负电价强吞"),
            "zero_export": ("_self_consumption_group", "零逆流合规"),
            "carbon_avoidance": ("_self_consumption_group", "碳强度规避"),
            "vpp_tracking": ("_profit_group", "VPP调频"),
            "export_limit": ("_self_consumption_group", "限制消纳"),
            "anti_arbitrage": ("_self_consumption_group", "防套利合规"),
            "power_quality": ("_islanding_group", "电能质量保障"),
        }

        for mode_name, candidates in by_mode.items():
            handler = mode_handlers.get(mode_name)
            if handler is None:
                handler = ("_profit_group", mode_name)
            method_name, title = handler

            if method_name == "_profit_group" and hasattr(cls, "_profit_group"):
                groups.append(cls._profit_group(candidates, base_strategy, intent, page_form_state, insights, title))
            elif method_name == "_peak_group":
                groups.append(cls._peak_group(candidates, base_strategy, intent, page_form_state, insights, impact))
            elif method_name == "_islanding_group" and hasattr(cls, "_islanding_group"):
                groups.append(cls._islanding_group(candidates, base_strategy, intent, page_form_state, insights, title))
            elif method_name == "_battery_life_group" and hasattr(cls, "_battery_life_group"):
                groups.append(cls._battery_life_group(candidates, base_strategy, intent, page_form_state, insights, title))
            elif method_name == "_self_consumption_group":
                groups.append(cls._self_consumption_group(candidates, base_strategy, intent, page_form_state, insights))

        return groups

    @classmethod
    def _peak_group(
        cls,
        candidates: list[dict[str, Any]],
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> dict[str, Any]:
        ordered = sorted(candidates, key=lambda item: (0 if item.get("operation") == "charge" else 1, cls._minutes(item.get("start"))))
        target_power = cls._peak_target_power(base_strategy, intent, page_form_state, insights, impact)
        # For peak shaving (MODE B), terminal SOC should be LOW — the battery discharges deeply
        # during the crisis and recovers to ~50% overnight. Default to 50%, not 60%.
        risk = cls._risk_preference(intent)
        if risk == "high":
            soc_default = 30.0  # aggressive: deep discharge, recover to 30% by next morning
        else:
            soc_default = 50.0  # standard: recover to 50% overnight
        soc_limit = cls._soc_limit_pct(base_strategy, intent, page_form_state, default=soc_default)
        # Identify the crisis window — load peak period where charging is FORBIDDEN.
        crisis_start = None
        crisis_end = None
        load_peaks = insights.get("load_peak_windows") or []
        if load_peaks:
            first_peak = load_peaks[0] if isinstance(load_peaks, list) and load_peaks else {}
            if isinstance(first_peak, dict):
                crisis_start = first_peak.get("start")
                crisis_end = first_peak.get("end")

        slots = []
        for index, candidate in enumerate(ordered):
            window = candidate.get("window") if isinstance(candidate.get("window"), dict) else {}
            operation = str(candidate.get("operation") or "discharge")
            slot_start = candidate.get("start") or "00:00"
            # CRITICAL: during the crisis window, FORCE discharge — NEVER allow charge.
            # This prevents MPC from "reverse charging" during peak overload risk.
            if crisis_start and crisis_end:
                if slot_start >= crisis_start and str(candidate.get("end") or "23:59") <= crisis_end:
                    operation = "discharge"
            # Charge slots: aim high. Discharge slots: use the soc_limit directly.
            slot_soc = max(soc_limit, 95.0) if operation == "charge" else soc_limit
            slots.append(
                {
                    "id": f"peak-slot-{index + 1}",
                    "days": cls._days(candidate),
                    "start": candidate.get("start") or "00:00",
                    "end": candidate.get("end") or "23:59",
                    "operation": operation,
                    "status": operation,
                    "max_power_kw": cls._slot_power(base_strategy, intent, page_form_state, window, "max_mpc_charge_kw" if operation == "charge" else "max_mpc_discharge_kw"),
                    "control_target": "Peak Shaving Power",
                    "target_power_kw": target_power,
                    "allow_grid_charging": True,
                    "soc_limit_pct": slot_soc,
                    "forecast_basis": cls._slot_basis(candidate),
                    "expected_effect": cls._slot_effect(candidate),
                    "optimization_score": candidate.get("score"),
                }
            )
        # For MODE B, widen the control window to cover the full risk period.
        # Use forecast load peak windows if available, otherwise widen slots to cover evening peak.
        forecast_windows = insights.get("load_peak_windows") or []
        control_window = cls._control_window_from_slots(slots)
        if forecast_windows:
            peak_win = forecast_windows[0] if isinstance(forecast_windows, list) and forecast_windows else {}
            if isinstance(peak_win, dict) and peak_win.get("start") and peak_win.get("end"):
                control_window = {
                    "start": peak_win["start"],
                    "end": peak_win["end"],
                    "days": control_window.get("days", ["mon", "tue", "wed", "thu", "fri"]),
                }
        elif slots:
            # Widen to cover full evening: earliest start to latest end, at least 18:00-23:59
            starts = [s.get("start", "23:59") for s in slots]
            ends = [s.get("end", "00:00") for s in slots]
            wide_start = min(starts + ["18:00"])
            wide_end = max(ends + ["23:59"])
            control_window = {
                "start": wide_start,
                "end": wide_end,
                "days": control_window.get("days", ["mon", "tue", "wed", "thu", "fri"]),
            }

        # For MODE B: grid import cap should be FULL transformer rating to allow
        # fast pre-charging. The target_power (e.g. 80kW) is the PEAK SHAVING
        # discharge target, NOT the grid import limit.
        grid_import_cap = cls._first_number(
            base_strategy.get("grid_import_limit_kw"),
            insights.get("grid_import_limit_kw"),
        )
        if grid_import_cap is None or grid_import_cap <= 0:
            grid_import_cap = 200.0  # generous default for pre-charge

        strategy = {
            **base_strategy,
            "mode": "peak_shaving",
            "secondary_focus": cls._secondary_focus(intent, "peak_shaving"),
            "grid_import_cap_kw": grid_import_cap,  # full transformer rating for pre-charge
            "reserve_minimum_pct": cls._reserve_minimum_pct(base_strategy, intent, page_form_state),
            "maximum_discharge_pct": cls._maximum_discharge_pct(base_strategy, intent, page_form_state),
            "target_terminal_soc": cls._pct_to_ratio(soc_limit),
            "control_window": control_window,
            "time_slots": slots,
            "power_control_target_applies_to_all_slots": False,
        }
        return {
            "id": "group-peak-shaving",
            "mode": "peak_shaving",
            "title": "Peak Shaving & Valley Filling",
            "strategy": strategy,
            "forecast_basis": cls._forecast_basis(insights),
            "expected_effect": "Selected by strategy scoring from load, tariff, SOC, and MPC charge/discharge signals.",
            "optimization_score": cls._avg_score(candidates),
            "selected_candidates": [cls._candidate_public(candidate) for candidate in candidates],
        }

    @classmethod
    def _self_consumption_group(
        cls,
        candidates: list[dict[str, Any]],
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
    ) -> dict[str, Any]:
        ordered = sorted(candidates, key=lambda item: cls._minutes(item.get("start")))
        target = cls._self_global_target(intent, page_form_state)
        target_power = cls._self_target_power(base_strategy, intent, page_form_state, target)
        soc_limit = cls._soc_limit_pct(base_strategy, intent, page_form_state, default=70)
        slots = []
        for index, candidate in enumerate(ordered):
            window = candidate.get("window") if isinstance(candidate.get("window"), dict) else {}
            slots.append(
                {
                    "id": f"self-slot-{index + 1}",
                    "days": cls._days(candidate),
                    "start": candidate.get("start") or "08:00",
                    "end": candidate.get("end") or "18:00",
                    "operation": "charge",
                    "status": "active",
                    "max_power_kw": cls._slot_power(base_strategy, intent, page_form_state, window, "max_mpc_charge_kw", fallback_field="max_pv_surplus_kw"),
                    "control_target": target,
                    "target_power_kw": target_power,
                    "allow_grid_charging": cls._allow_grid_charging(intent, page_form_state, default=False),
                    "soc_limit_pct": soc_limit,
                    "forecast_basis": cls._slot_basis(candidate),
                    "expected_effect": cls._slot_effect(candidate),
                    "optimization_score": candidate.get("score"),
                }
            )
        strategy = {
            **base_strategy,
            "mode": "balanced",
            "secondary_focus": cls._secondary_focus(intent, "balanced"),
            "global_power_control_target": target,
            "global_target_power_kw": target_power,
            "power_control_target_applies_to_all_slots": True,
            "reserve_minimum_pct": cls._reserve_minimum_pct(base_strategy, intent, page_form_state),
            "maximum_discharge_pct": cls._maximum_discharge_pct(base_strategy, intent, page_form_state),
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
            "expected_effect": "Selected by strategy scoring from PV surplus, grid export, SOC, and MPC charging signals.",
            "optimization_score": cls._avg_score(candidates),
            "selected_candidates": [cls._candidate_public(candidate) for candidate in candidates],
        }

    @classmethod
    def _profit_group(
        cls,
        candidates: list[dict[str, Any]],
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        title: str = "利润/套利优先",
    ) -> dict[str, Any]:
        """Group for profit/arbitrage modes — charge valley, discharge peak."""
        ordered = sorted(candidates, key=lambda item: (0 if item.get("operation") == "charge" else 1, cls._minutes(item.get("start"))))
        soc_limit = cls._soc_limit_pct(base_strategy, intent, page_form_state, default=30)
        target_power = cls._first_number(
            base_strategy.get("grid_import_limit_kw"),
            insights.get("grid_import_limit_kw"),
            200.0,
        )
        slots = []
        for idx, candidate in enumerate(ordered):
            window = candidate.get("window", {}) if isinstance(candidate.get("window"), dict) else {}
            operation = str(candidate.get("operation") or "charge")
            slots.append({
                "id": f"profit-slot-{idx + 1}",
                "days": cls._days(candidate),
                "start": candidate.get("start", "00:00"),
                "end": candidate.get("end", "23:59"),
                "operation": operation,
                "status": operation,
                "max_power_kw": cls._slot_power(base_strategy, intent, page_form_state, window, "max_mpc_charge_kw" if operation == "charge" else "max_mpc_discharge_kw"),
                "control_target": "Self-Consumption Power",
                "target_power_kw": target_power,
                "allow_grid_charging": True,
                "soc_limit_pct": max(soc_limit, 90.0) if operation == "charge" else soc_limit,
                "forecast_basis": cls._slot_basis(candidate),
                "expected_effect": cls._slot_effect(candidate),
                "optimization_score": candidate.get("score"),
            })
        strategy = {
            **base_strategy,
            "mode": "profit",
            "secondary_focus": cls._secondary_focus(intent, "profit"),
            "grid_import_cap_kw": target_power,
            "reserve_minimum_pct": cls._reserve_minimum_pct(base_strategy, intent, page_form_state),
            "maximum_discharge_pct": cls._maximum_discharge_pct(base_strategy, intent, page_form_state),
            "target_terminal_soc": cls._pct_to_ratio(soc_limit),
            "control_window": cls._control_window_from_slots(slots),
            "time_slots": slots,
            "power_control_target_applies_to_all_slots": True,
        }
        return {
            "id": "group-profit",
            "mode": "profit",
            "title": title,
            "strategy": strategy,
            "forecast_basis": cls._forecast_basis(insights),
            "expected_effect": f"Selected by strategy scoring for {title} optimization.",
            "optimization_score": cls._avg_score(candidates),
            "selected_candidates": [cls._candidate_public(c) for c in candidates],
        }

    @classmethod
    def _islanding_group(
        cls,
        candidates: list[dict[str, Any]],
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        title: str = "孤岛生存",
    ) -> dict[str, Any]:
        """Group for islanding/emergency modes — survive, shed load, zero grid."""
        slots = []
        for idx, candidate in enumerate(candidates):
            slots.append({
                "id": f"island-slot-{idx + 1}",
                "days": cls._days(candidate),
                "start": candidate.get("start", "00:00"),
                "end": candidate.get("end", "23:59"),
                "operation": "discharge",
                "status": "discharge",
                "max_power_kw": cls._first_number(base_strategy.get("p_dis_max_kw"), 80.0),
                "control_target": "Survival Power",
                "target_power_kw": 0.0,
                "allow_grid_charging": False,
                "soc_limit_pct": 15.0,
                "forecast_basis": cls._slot_basis(candidate),
                "expected_effect": "Islanding survival — grid_import=0, shed non-critical load.",
                "optimization_score": candidate.get("score"),
            })
        strategy = {
            **base_strategy,
            "mode": "lifetime",
            "secondary_focus": "survival_first",
            "grid_import_cap_kw": 0.0,
            "grid_export_cap_kw": 0.0,
            "reserve_minimum_pct": 15.0,
            "maximum_discharge_pct": 100.0,
            "target_terminal_soc": None,
            "control_window": cls._control_window_from_slots(slots),
            "time_slots": slots,
            "power_control_target_applies_to_all_slots": False,
        }
        return {
            "id": "group-islanding",
            "mode": "lifetime",
            "title": title,
            "strategy": strategy,
            "forecast_basis": cls._forecast_basis(insights),
            "expected_effect": "Islanding emergency — all economic modes suspended. Survive until grid restoration.",
            "optimization_score": cls._avg_score(candidates),
            "selected_candidates": [cls._candidate_public(c) for c in candidates],
        }

    @classmethod
    def _objective_weights(cls, intent: dict[str, Any]) -> dict[str, float]:
        objectives = cls._objectives(intent)
        weights = {
            "cost": 0.25,
            "peak": 0.20,
            "self_consumption": 0.20,
            "safety": 0.20,
            "mpc": 0.15,
        }
        if "cost_optimization" in objectives:
            weights.update({"cost": 0.42, "peak": 0.18, "self_consumption": 0.18, "safety": 0.12, "mpc": 0.10})
        if "reduce_peak" in objectives:
            weights["peak"] += 0.20
            weights["cost"] += 0.08
        if "valley_filling" in objectives:
            weights["cost"] += 0.10
            weights["mpc"] += 0.05
        if "maximize_self_consumption" in objectives or "minimize_grid_export" in objectives:
            weights["self_consumption"] += 0.25
            weights["cost"] += 0.05
        if "battery_protection" in objectives:
            weights["safety"] += 0.30
            weights["cost"] = max(0.10, weights["cost"] - 0.08)
        risk = cls._risk_preference(intent)
        if risk == "low":
            weights["safety"] += 0.18
            weights["cost"] = max(0.08, weights["cost"] - 0.06)
        elif risk == "high":
            weights["cost"] += 0.10
            weights["peak"] += 0.06
            weights["safety"] = max(0.08, weights["safety"] - 0.08)
        return cls._normalize_weights(weights)

    @classmethod
    def _business_modes(cls, intent: dict[str, Any], insights: dict[str, Any]) -> set[str]:
        objectives = cls._objectives(intent)
        raw_allowed = intent.get("allowed_modes") if isinstance(intent.get("allowed_modes"), list) else []
        modes = {cls._mode_key(item) for item in raw_allowed}
        modes = {mode for mode in modes if mode in cls.BUSINESS_MODES and mode is not None}

        # Map objectives to appropriate modes
        if "cost_optimization" in objectives or "profit" in str(intent.get("mode", "")).lower():
            modes.update({"profit", "profit_maximization", "peak_shaving"})
        if objectives.intersection({"reduce_peak", "valley_filling"}):
            modes.add("peak_shaving")
        if objectives.intersection({"battery_protection", "lifetime"}):
            modes.add("battery_lifetime")
        if objectives.intersection({"maximize_self_consumption", "minimize_grid_export"}):
            modes.update({"self_consumption", "balanced"})
        if "survival" in str(intent.get("mode", "")).lower() or "islanding" in str(intent.get("mode", "")).lower():
            modes.add("islanding_emergency")

        # Primary mode from intent always wins if valid
        mode = cls._mode_key(intent.get("mode"))
        if mode and mode in cls.BUSINESS_MODES:
            modes.add(mode)

        if not modes:
            windows = insights.get("windows") if isinstance(insights.get("windows"), dict) else {}
            if cls._windows(windows, "pv_surplus"):
                modes.update({"self_consumption", "balanced"})
            if cls._windows(windows, "mpc_discharge") or cls._windows(windows, "load_peak"):
                modes.add("peak_shaving")
            if cls._windows(windows, "high_price") and cls._windows(windows, "low_price"):
                modes.add("profit")

        # Return ALL valid business modes — the frontend shows all, with
        # the primary mode highlighted and incompatible modes greyed out.
        if not modes:
            modes = set(cls.BUSINESS_MODES)
        # Always include the detected primary mode
        if mode and mode in cls.BUSINESS_MODES:
            modes.add(mode)
        return modes

    @staticmethod
    def _mode_key(value: Any) -> str | None:
        text = str(value or "").strip().lower()
        # Map all 15 supported modes
        mode_map = {
            "balanced": "balanced", "balance": "balanced",
            "self_consumption": "self_consumption", "self-consumption": "self_consumption",
            "maximize_self_consumption": "self_consumption", "maximise_self_consumption": "self_consumption",
            "peak_shaving": "peak_shaving", "peak-shaving": "peak_shaving", "peak shaving": "peak_shaving",
            "profit": "profit", "profit_maximization": "profit_maximization", "cost": "profit",
            "cost_optimization": "profit", "arbitrage": "profit",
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
        return mode_map.get(text)

    @staticmethod
    def _objectives(intent: dict[str, Any]) -> set[str]:
        return {str(item) for item in intent.get("objectives", []) if item} if isinstance(intent.get("objectives"), list) else set()

    @staticmethod
    def _windows(windows: dict[str, Any], key: str) -> list[dict[str, Any]]:
        values = windows.get(key)
        return [dict(item) for item in values if isinstance(item, dict)] if isinstance(values, list) else []

    @classmethod
    def _dedupe_candidates(cls, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
        for candidate in candidates:
            key = (
                candidate.get("mode"),
                candidate.get("purpose"),
                candidate.get("operation"),
                candidate.get("start"),
                candidate.get("end"),
                tuple(candidate.get("days") or []),
            )
            current = by_key.get(key)
            if current is None or float(candidate.get("score") or 0) > float(current.get("score") or 0):
                by_key[key] = candidate
        return list(by_key.values())

    @classmethod
    def _desired_purposes(cls, objectives: set[str]) -> list[str]:
        purposes: list[str] = []
        if "maximize_self_consumption" in objectives or "minimize_grid_export" in objectives or "cost_optimization" in objectives:
            purposes.append("self_consumption")
        if "cost_optimization" in objectives or "valley_filling" in objectives:
            purposes.append("valley_charge")
        if objectives.intersection({"reduce_peak", "cost_optimization", "valley_filling"}):
            purposes.append("peak_discharge")
        if "battery_protection" in objectives and not purposes:
            purposes.append("valley_charge")
            purposes.append("peak_discharge")
        return list(dict.fromkeys(purposes)) or ["peak_discharge"]

    @classmethod
    def _best_candidate(
        cls,
        candidates: list[dict[str, Any]],
        purpose: str,
        selected: list[dict[str, Any]],
        threshold: float,
    ) -> dict[str, Any] | None:
        matches = [candidate for candidate in candidates if candidate.get("purpose") == purpose and candidate.get("score", 0) >= threshold]
        matches = [candidate for candidate in matches if not cls._conflicts_any(candidate, selected)]
        return max(matches, key=lambda item: item.get("score", 0)) if matches else None

    @classmethod
    def _sort_selected(cls, selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
        purpose_order = {"valley_charge": 0, "self_consumption": 1, "peak_discharge": 2}
        return sorted(selected, key=lambda item: (cls._day_order(item), cls._minutes(item.get("start")), purpose_order.get(str(item.get("purpose")), 9)))

    @classmethod
    def _conflicts_any(cls, candidate: dict[str, Any], selected: list[dict[str, Any]]) -> bool:
        return any(cls._overlaps(candidate, item) for item in selected)

    @classmethod
    def _overlaps(cls, left: dict[str, Any], right: dict[str, Any]) -> bool:
        if not set(left.get("days") or []).intersection(set(right.get("days") or [])):
            return False
        left_start = cls._minutes(left.get("start"))
        left_end = cls._minutes(left.get("end"))
        right_start = cls._minutes(right.get("start"))
        right_end = cls._minutes(right.get("end"))
        return left_start < right_end and right_start < left_end

    @classmethod
    def _nonzero_end(cls, start: str, end: str, window: dict[str, Any] | None = None) -> str:
        start_minute = cls._minutes(start)
        end_minute = cls._minutes(end)
        if end_minute != start_minute:
            return end
        step = cls._first_number((window or {}).get("step_seconds"))
        step_minutes = max(15, round((step or 900) / 60))
        return cls._format_minutes(start_minute + step_minutes)

    @staticmethod
    def _count_mode(selected: list[dict[str, Any]], mode: str) -> int:
        return sum(1 for item in selected if item.get("mode") == mode)

    @staticmethod
    def _source_bonus(kind: str) -> float:
        if kind == "user_requested_window":
            return 0.35
        if kind == "negative_price":
            return 0.09
        if kind.startswith("mpc_"):
            return 0.06
        if kind in {"pv_surplus", "load_peak", "low_price", "high_price"}:
            return 0.03
        return 0.0

    @classmethod
    def _explicitly_requested(cls, purpose: str, intent: dict[str, Any]) -> bool:
        objectives = cls._objectives(intent)
        if purpose == "self_consumption":
            return bool(objectives.intersection({"maximize_self_consumption", "minimize_grid_export"}))
        if purpose == "valley_charge":
            return "valley_filling" in objectives
        if purpose == "peak_discharge":
            return "reduce_peak" in objectives
        return False

    @staticmethod
    def _risk_preference(intent: dict[str, Any]) -> str:
        risk = str(intent.get("risk_preference") or "").strip().lower()
        if risk in {"low", "medium", "high"}:
            return risk
        battery = str(intent.get("battery_preference") or "").strip().lower()
        if battery == "conservative":
            return "low"
        if battery == "aggressive":
            return "high"
        return "medium"

    @classmethod
    def _reserve_minimum_pct(cls, base_strategy: dict[str, Any], intent: dict[str, Any], page_form_state: dict[str, Any]) -> float | None:
        value = cls._first_number(intent.get("reserve_minimum_pct"), page_form_state.get("reserve_minimum_pct"), base_strategy.get("reserve_minimum_pct"))
        if value is None:
            value = 20.0
        if cls._risk_preference(intent) == "low" or "battery_protection" in cls._objectives(intent):
            value = max(value, 35.0)
        elif cls._risk_preference(intent) == "high":
            value = max(value, 15.0)
        return cls._round(max(0.0, min(100.0, value)))

    @classmethod
    def _maximum_discharge_pct(cls, base_strategy: dict[str, Any], intent: dict[str, Any], page_form_state: dict[str, Any]) -> float | None:
        value = cls._first_number(intent.get("maximum_discharge_pct"), page_form_state.get("maximum_discharge_pct"), base_strategy.get("maximum_discharge_pct"))
        reserve = cls._reserve_minimum_pct(base_strategy, intent, page_form_state)
        if value is None and reserve is not None:
            value = 100.0 - reserve
        if value is None:
            value = 80.0
        if cls._risk_preference(intent) == "low" or "battery_protection" in cls._objectives(intent):
            value = min(value, 65.0)
        return cls._round(max(0.0, min(100.0, value)))

    @classmethod
    def _soc_limit_pct(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        default: float,
    ) -> float:
        user_value = cls._first_number(
            intent.get("target_terminal_soc") if intent.get("target_terminal_soc_source") == "user_objective" else None
        )
        if user_value is not None:
            pct = user_value * 100.0 if 0 <= user_value <= 1 else user_value
            return cls._round(max(0.0, min(100.0, pct)))

        recommendation = base_strategy.get("target_terminal_soc_recommendation")
        has_mpc_terminal_soc = (
            isinstance(recommendation, dict)
            and recommendation.get("source") == "mpc_terminal_soc"
            and base_strategy.get("target_terminal_soc") is not None
        )
        # Intent (confirmed by user) takes priority over stale page_form_state.
        # Form may carry old defaults (e.g. 90%) that contradict the confirmed strategy.
        value = cls._first_number(
            base_strategy.get("target_terminal_soc") if has_mpc_terminal_soc else None,
            intent.get("target_terminal_soc"),
            page_form_state.get("target_terminal_soc"),
            base_strategy.get("target_terminal_soc"),
            default,
        )
        if value is None:
            value = default
        pct = value * 100.0 if 0 <= value <= 1 else value
        if has_mpc_terminal_soc:
            return cls._round(max(0.0, min(100.0, pct)))
        if cls._risk_preference(intent) == "low" or "battery_protection" in cls._objectives(intent):
            # Use IntentService reference for consistency (Problem 3 fix)
            try:
                from .intent_service import IntentService
                reference_pct = IntentService.TARGET_TERMINAL_SOC_REFERENCE * 100.0
            except (ImportError, AttributeError):
                reference_pct = 60.0
            pct = max(pct, reference_pct)
        elif cls._risk_preference(intent) == "high":
            pct = max(45.0, pct - 5.0)
        return cls._round(max(0.0, min(100.0, pct)))

    @classmethod
    def _peak_target_power(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        insights: dict[str, Any],
        impact: ImpactMetrics,
    ) -> float:
        if cls._uses_profit_feasibility_cap(intent):
            explicit = cls._first_number(intent.get("grid_import_cap_kw"), base_strategy.get("grid_import_cap_kw"), page_form_state.get("grid_import_cap_kw"))
        else:
            explicit = cls._first_number(intent.get("grid_import_cap_kw"), page_form_state.get("grid_import_cap_kw"), base_strategy.get("grid_import_cap_kw"))
        if explicit is not None:
            return cls._round(explicit)
        summary = insights.get("summary") if isinstance(insights.get("summary"), dict) else {}
        thresholds = insights.get("thresholds") if isinstance(insights.get("thresholds"), dict) else {}
        target = cls._first_number(impact.mpc_peak_kw, thresholds.get("load_peak_kw"), summary.get("max_baseline_import_kw"), 0.0)
        return cls._round(target or 0.0)

    @classmethod
    def _self_target_power(cls, base_strategy: dict[str, Any], intent: dict[str, Any], page_form_state: dict[str, Any], target: str) -> float:
        if target == "Sell-to-Grid Power":
            value = cls._first_number(intent.get("grid_export_cap_kw"), page_form_state.get("grid_export_cap_kw"), base_strategy.get("grid_export_cap_kw"), page_form_state.get("global_target_power_kw"), 0.0)
            return cls._round(value or 0.0)
        if cls._uses_profit_feasibility_cap(intent):
            value = cls._first_number(intent.get("grid_import_cap_kw"), base_strategy.get("grid_import_cap_kw"), page_form_state.get("grid_import_cap_kw"), page_form_state.get("global_target_power_kw"), 0.0)
        else:
            value = cls._first_number(intent.get("grid_import_cap_kw"), page_form_state.get("grid_import_cap_kw"), base_strategy.get("grid_import_cap_kw"), page_form_state.get("global_target_power_kw"), 0.0)
        return cls._round(value or 0.0)

    @classmethod
    def _slot_power(
        cls,
        base_strategy: dict[str, Any],
        intent: dict[str, Any],
        page_form_state: dict[str, Any],
        window: dict[str, Any],
        window_field: str,
        fallback_field: str | None = None,
    ) -> float:
        if cls._uses_profit_feasibility_cap(intent):
            explicit = cls._first_number(page_form_state.get("maximum_discharge_kw"), base_strategy.get("grid_import_cap_kw"), page_form_state.get("grid_import_cap_kw"))
        else:
            explicit = cls._first_number(page_form_state.get("maximum_discharge_kw"), page_form_state.get("grid_import_cap_kw"), base_strategy.get("grid_import_cap_kw"))
        window_value = cls._first_number(window.get(window_field), window.get(fallback_field) if fallback_field else None)
        value = window_value or explicit or 10.0
        return cls._round(max(1.0, value))

    @staticmethod
    def _uses_profit_feasibility_cap(intent: dict[str, Any]) -> bool:
        objectives = {str(item) for item in intent.get("objectives", []) if item} if isinstance(intent.get("objectives"), list) else set()
        mode = str(intent.get("mode") or "").strip().lower()
        return mode == "profit" or bool(objectives.intersection({"cost_optimization", "profit", "maximize_profit"}))

    @classmethod
    def _self_global_target(cls, intent: dict[str, Any], page_form_state: dict[str, Any]) -> str:
        explicit = str(page_form_state.get("global_power_control_target") or "").strip()
        if explicit in {"Peak Shaving Power", "Sell-to-Grid Power"}:
            return explicit
        objectives = cls._objectives(intent)
        if objectives.intersection({"maximize_self_consumption", "minimize_grid_export", "cost_optimization"}):
            return "Sell-to-Grid Power"
        return "Peak Shaving Power"

    @classmethod
    def _allow_grid_charging(cls, intent: dict[str, Any], page_form_state: dict[str, Any], default: bool) -> bool:
        constraints = intent.get("constraints") if isinstance(intent.get("constraints"), dict) else {}
        if constraints.get("allow_grid_charging") is not None:
            return bool(constraints.get("allow_grid_charging"))
        for slot in page_form_state.get("time_slots", []) if isinstance(page_form_state.get("time_slots"), list) else []:
            if isinstance(slot, dict) and slot.get("allow_grid_charging") is not None:
                return bool(slot.get("allow_grid_charging"))
        objectives = cls._objectives(intent)
        if "maximize_self_consumption" in objectives and "cost_optimization" not in objectives:
            return False
        return default

    @staticmethod
    def _secondary_focus(intent: dict[str, Any], mode: str) -> str:
        if intent.get("secondary_focus"):
            return str(intent.get("secondary_focus"))
        objectives = {str(item) for item in intent.get("objectives", []) if item}
        battery = str(intent.get("battery_preference") or "")
        if battery == "conservative" or "battery_protection" in objectives:
            return "protect_battery_health"
        if mode == "balanced":
            return "minimize_grid_export"
        return "reduce_evening_peak"

    @staticmethod
    def _slot_basis(candidate: dict[str, Any]) -> str:
        window = candidate.get("window") if isinstance(candidate.get("window"), dict) else {}
        return (
            f"{candidate.get('source_kind')}: {candidate.get('start')}-{candidate.get('end')}, "
            f"score {candidate.get('score')}, "
            f"baseline import {window.get('max_baseline_import_kw', 0)} kW, "
            f"PV surplus {window.get('max_pv_surplus_kw', 0)} kW, "
            f"MPC charge {window.get('max_mpc_charge_kw', 0)} kW, "
            f"MPC discharge {window.get('max_mpc_discharge_kw', 0)} kW."
        )

    @staticmethod
    def _slot_effect(candidate: dict[str, Any]) -> str:
        purpose = str(candidate.get("purpose") or "")
        if purpose == "valley_charge":
            return "Charge in this high-value preparation window so later discharge or reserve needs have enough energy."
        if purpose == "self_consumption":
            return "Enable self-consumption controls in this PV or MPC-charge window to reduce export or later grid purchase."
        return "Discharge in this peak/high-value window to reduce grid import, demand exposure, or high-price purchase."

    @staticmethod
    def _candidate_reason(purpose: str, source_kind: str, window: dict[str, Any], component_scores: dict[str, float]) -> str:
        strongest = max(component_scores, key=lambda key: component_scores.get(key, 0.0))
        return (
            f"{purpose} selected from {source_kind}; strongest signal is {strongest} "
            f"({round(component_scores.get(strongest, 0.0), 3)}), "
            f"window {window.get('start', '00:00')}-{window.get('end', '23:59')}."
        )

    @staticmethod
    def _forecast_basis(insights: dict[str, Any]) -> dict[str, Any]:
        summary = insights.get("summary") if isinstance(insights.get("summary"), dict) else {}
        return {
            "max_baseline_import_kw": summary.get("max_baseline_import_kw"),
            "max_pv_surplus_kw": summary.get("max_pv_surplus_kw"),
            "min_soc": summary.get("min_soc"),
            "terminal_soc": summary.get("terminal_soc"),
            "records_count": insights.get("records_count"),
        }

    @staticmethod
    def _candidate_public(candidate: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": candidate.get("id"),
            "mode": candidate.get("mode"),
            "purpose": candidate.get("purpose"),
            "operation": candidate.get("operation"),
            "start": candidate.get("start"),
            "end": candidate.get("end"),
            "days": candidate.get("days"),
            "score": candidate.get("score"),
            "component_scores": candidate.get("component_scores"),
            "source_kind": candidate.get("source_kind"),
            "reason": candidate.get("reason"),
        }

    @staticmethod
    def _summary(weights: dict[str, float], selected: list[dict[str, Any]]) -> str:
        if not selected:
            return "No scored strategy candidate was selected."
        slots = ", ".join(f"{item.get('purpose')} {item.get('start')}-{item.get('end')}" for item in selected)
        dominant = max(weights, key=lambda key: weights.get(key, 0.0))
        return f"Selected {len(selected)} scored strategy window(s); dominant objective weight is {dominant}. Windows: {slots}."

    @staticmethod
    def _fallback_window(intent: dict[str, Any], page_form_state: dict[str, Any]) -> dict[str, Any]:
        for source in (intent.get("control_window"), page_form_state.get("control_window")):
            if isinstance(source, dict):
                return {
                    "start": str(source.get("start") or "00:00")[:5],
                    "end": str(source.get("end") or "23:59")[:5],
                    "days": list(source.get("days") or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]),
                    "kind": "requested_window",
                }
        return {"start": "00:00", "end": "23:59", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "kind": "requested_window"}

    @staticmethod
    def _days(window: dict[str, Any]) -> list[str]:
        valid = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        days = [str(day).strip().lower() for day in window.get("days", []) if str(day).strip().lower() in valid]
        return list(dict.fromkeys(days)) or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

    @staticmethod
    def _day_order(candidate: dict[str, Any]) -> int:
        order = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
        days = candidate.get("days") if isinstance(candidate.get("days"), list) else []
        return min((order.get(str(day), 9) for day in days), default=9)

    @staticmethod
    def _minutes(value: Any) -> int:
        text = str(value or "00:00")[:5]
        try:
            hour, minute = text.split(":", 1)
            return int(hour) * 60 + int(minute)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _format_minutes(value: int) -> str:
        value = value % (24 * 60)
        return f"{value // 60:02d}:{value % 60:02d}"

    @staticmethod
    def _control_window_from_slots(slots: list[dict[str, Any]]) -> dict[str, Any]:
        if not slots:
            return {"start": "00:00", "end": "23:59", "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}
        return {
            "start": slots[0].get("start") or "00:00",
            "end": slots[-1].get("end") or "23:59",
            "days": list(dict.fromkeys(day for slot in slots for day in slot.get("days", []))),
        }

    @staticmethod
    def _pct_to_ratio(value: Any) -> float:
        number = float(value or 0.0)
        return round(number / 100.0 if number > 1 else number, 6)

    @staticmethod
    def _normalize_weights(weights: dict[str, float]) -> dict[str, float]:
        total = sum(max(0.0, float(value)) for value in weights.values())
        if total <= 0:
            return weights
        return {key: round(max(0.0, float(value)) / total, 6) for key, value in weights.items()}

    @staticmethod
    def _source_text(value: Any) -> str:
        return str(value or "").strip()

    @staticmethod
    def _soc_safety_score(window: dict[str, Any], intent: dict[str, Any]) -> float:
        min_soc = StrategyOptimizer._first_number(window.get("min_soc"), window.get("end_soc"), window.get("terminal_soc"))
        if min_soc is None:
            return 0.65
        soc = min_soc * 100.0 if 0 <= min_soc <= 1 else min_soc
        reserve = StrategyOptimizer._first_number(intent.get("reserve_minimum_pct"), 30.0) or 30.0
        return StrategyOptimizer._clamp((soc - reserve + 25.0) / 60.0)

    @staticmethod
    def _high_price_score(avg_price: float | None, high_price: float | None, low_price: float | None) -> float:
        if avg_price is None:
            return 0.0
        if high_price is None or low_price is None or high_price <= low_price:
            return 0.5
        return StrategyOptimizer._clamp((avg_price - low_price) / (high_price - low_price))

    @staticmethod
    def _low_price_score(avg_price: float | None, high_price: float | None, low_price: float | None) -> float:
        if avg_price is None:
            return 0.0
        if high_price is None or low_price is None or high_price <= low_price:
            return 0.5
        return StrategyOptimizer._clamp((high_price - avg_price) / (high_price - low_price))

    @staticmethod
    def _ratio(value: Any, scale: Any) -> float:
        number = StrategyOptimizer._number(value) or 0.0
        denominator = abs(StrategyOptimizer._number(scale) or 0.0)
        if denominator <= 1e-9:
            return 0.0
        return StrategyOptimizer._clamp(number / denominator)

    @staticmethod
    def _positive(*values: Any) -> float:
        clean = [abs(float(value)) for value in values if StrategyOptimizer._number(value) is not None and abs(float(value)) > 1e-9]
        return max(clean) if clean else 1.0

    @staticmethod
    def _first_number(*values: Any) -> float | None:
        for value in values:
            number = StrategyOptimizer._number(value)
            if number is not None:
                return number
        return None

    @staticmethod
    def _number(value: Any) -> float | None:
        if value is None or value == "":
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    @staticmethod
    def _round(value: Any) -> float:
        number = StrategyOptimizer._number(value)
        return round(number or 0.0, 6)

    @staticmethod
    def _clamp(value: Any) -> float:
        number = StrategyOptimizer._number(value) or 0.0
        return round(max(0.0, min(1.0, number)), 6)

    @staticmethod
    def _avg_score(candidates: list[dict[str, Any]]) -> float:
        if not candidates:
            return 0.0
        return round(sum(float(candidate.get("score") or 0.0) for candidate in candidates) / len(candidates), 6)
