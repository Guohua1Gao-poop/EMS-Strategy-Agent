from __future__ import annotations

import re
from typing import Any

from ..repositories import AgentStore
from ..schemas import ApplyDraftResponse, SaveStrategyResponse
from .time_slot_utils import control_window_from_slots, sanitize_strategy_time_slots, time_to_minutes


DEFAULT_STRATEGY: dict[str, Any] = {
    "mode": "balanced",
    "grid_import_cap_kw": None,
    "grid_export_cap_kw": None,
    "reserve_minimum_pct": 20,
    "maximum_discharge_pct": 85,
    "target_terminal_soc": 0.5,
    "terminal_soc_hard_min_ratio": 0.9,
    "control_window": {
        "start": "00:00",
        "end": "23:59",
        "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    },
}


class StrategyService:
    def __init__(self, store: AgentStore | None = None) -> None:
        self.store = store or AgentStore()

    def current_strategy(self, site_id: str) -> dict[str, Any]:
        return {
            "site_id": site_id,
            "strategy": dict(DEFAULT_STRATEGY),
            "draft": self.store.latest_draft(site_id),
            "saved": self.store.latest_save(site_id),
        }

    def apply_draft(
        self,
        site_id: str,
        proposal_id: str,
        apply_confirmed: bool,
        user_id: str | None = None,
        approved_card_ids: list[str] | None = None,
        approved_group_modes: list[str] | None = None,
        debug_confirmed: bool = False,
    ) -> ApplyDraftResponse:
        if not apply_confirmed:
            raise ValueError("Draft apply requires apply_confirmed=true.")
        proposal = self.store.get_proposal(proposal_id)
        if proposal.get("site_id") != site_id:
            raise ValueError("Proposal does not belong to this site.")
        if proposal.get("status") not in {"ready", "warning"}:
            raise ValueError("Only ready or warning proposals can be applied to draft.")

        draft_id = self.store.new_id("draft")
        draft_strategy = self._approved_strategy(
            proposal,
            approved_card_ids=approved_card_ids,
            approved_group_modes=approved_group_modes,
            debug_confirmed=debug_confirmed,
        )
        draft_strategy = sanitize_strategy_time_slots(draft_strategy)
        draft = {
            "draft_id": draft_id,
            "proposal_id": proposal_id,
            "site_id": site_id,
            "status": "draft_applied",
            "draft_strategy": draft_strategy,
            "applied_changes": proposal.get("proposed_changes", []),
            "approved_card_ids": approved_card_ids,
            "approved_group_modes": approved_group_modes,
            "run_id": proposal.get("run_id"),
            "intent_id": proposal.get("intent_id"),
            "applied_by": user_id,
        }
        self.store.put_draft(draft_id, draft)
        audit_path = self.store.append_audit("draft_applied", draft)
        return ApplyDraftResponse(
            draft_id=draft_id,
            proposal_id=proposal_id,
            site_id=site_id,
            status="draft_applied",
            applied_changes=proposal.get("proposed_changes", []),
            draft_strategy=draft_strategy,
            audit_path=audit_path,
        )

    @classmethod
    def _approved_strategy(
        cls,
        proposal: dict[str, Any],
        approved_card_ids: list[str] | None = None,
        approved_group_modes: list[str] | None = None,
        debug_confirmed: bool = False,
    ) -> dict[str, Any]:
        if approved_card_ids is None and approved_group_modes is None:
            return cls._sanitize_without_time_conflicts(proposal.get("recommended_strategy") or proposal.get("proposed_strategy", {}))

        cards = proposal.get("review_cards") if isinstance(proposal.get("review_cards"), list) else []
        approved_cards = {str(card_id) for card_id in approved_card_ids or []}
        approved_modes = {str(mode) for mode in approved_group_modes or []}
        if not approved_cards and not approved_modes:
            raise ValueError("At least one reviewed card or mode group must be approved.")

        bundle = proposal.get("strategy_bundle") if isinstance(proposal.get("strategy_bundle"), dict) else {}
        groups = bundle.get("groups") if isinstance(bundle.get("groups"), list) else []
        selected_groups = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            group_id = str(group.get("id") or "")
            group_mode = str(group.get("mode") or "")
            group_card_ids = {
                str(card.get("id"))
                for card in cards
                if isinstance(card, dict) and str(card.get("group_id") or "") == group_id
            }
            if group_mode in approved_modes or group_card_ids.intersection(approved_cards):
                selected_groups.append(group)

        if not selected_groups:
            return cls._sanitize_without_time_conflicts(proposal.get("recommended_strategy") or proposal.get("proposed_strategy", {}))
        if any(group.get("mode") == "debug" for group in selected_groups) and not debug_confirmed:
            raise ValueError("Debug Mode requires debug_confirmed=true before applying reviewed debug controls.")

        mode_strategies = {}
        for group in selected_groups:
            mode = str(group.get("mode") or "")
            strategy = cls._strategy_for_approved_cards(
                group,
                cards,
                approved_cards=approved_cards,
                approved_modes=approved_modes,
                card_filter_active=approved_card_ids is not None and bool(approved_cards),
            )
            if not mode or not strategy:
                continue
            mode_strategies[mode] = strategy
        mode_strategies = cls._remove_conflicting_mode_strategy_slots(mode_strategies)
        if not mode_strategies:
            raise ValueError("Approved cards do not include any applicable strategy configuration.")
        first_mode = next(iter(mode_strategies))
        return cls._sanitize_without_time_conflicts({
            **mode_strategies[first_mode],
            "active_mode": first_mode,
            "mode_strategies": mode_strategies,
        })

    @classmethod
    def _strategy_for_approved_cards(
        cls,
        group: dict[str, Any],
        cards: list[Any],
        approved_cards: set[str],
        approved_modes: set[str],
        card_filter_active: bool,
    ) -> dict[str, Any]:
        mode = str(group.get("mode") or "")
        strategy = dict(group.get("strategy")) if isinstance(group.get("strategy"), dict) else {}
        group_id = str(group.get("id") or "")
        group_cards = [
            card
            for card in cards
            if isinstance(card, dict) and str(card.get("group_id") or "") == group_id
        ]
        if not card_filter_active:
            return strategy
        if mode == "debug":
            debug_selected = any(
                str(card.get("id")) in approved_cards and str(card.get("type")) == "debug_mode"
                for card in group_cards
            )
            return strategy if debug_selected or mode in approved_modes and not group_cards else {}

        selected_slot_indices = [
            index
            for index, card in enumerate(card for card in group_cards if str(card.get("type")) == "time_slot")
            if str(card.get("id")) in approved_cards
        ]
        slots = strategy.get("time_slots") if isinstance(strategy.get("time_slots"), list) else []
        filtered_slots = [
            slot
            for index, slot in enumerate(slots)
            if index in selected_slot_indices and isinstance(slot, dict)
        ]
        if not filtered_slots:
            return {}
        strategy["time_slots"] = filtered_slots
        return sanitize_strategy_time_slots(strategy)

    @staticmethod
    def _control_window_from_slots(slots: list[dict[str, Any]], fallback: Any = None) -> dict[str, Any]:
        return control_window_from_slots(slots, fallback)

    @classmethod
    def _sanitize_without_time_conflicts(cls, strategy: Any) -> dict[str, Any]:
        clean = sanitize_strategy_time_slots(strategy if isinstance(strategy, dict) else {})
        mode_strategies = clean.get("mode_strategies") if isinstance(clean.get("mode_strategies"), dict) else None
        if mode_strategies:
            filtered = cls._remove_conflicting_mode_strategy_slots(mode_strategies)
            if filtered:
                active_mode = str(clean.get("active_mode") or "")
                if active_mode not in filtered:
                    active_mode = next(iter(filtered))
                return sanitize_strategy_time_slots({
                    **filtered[active_mode],
                    "active_mode": active_mode,
                    "mode_strategies": filtered,
                })
        slots = clean.get("time_slots") if isinstance(clean.get("time_slots"), list) else None
        if slots is not None:
            filtered_slots = cls._remove_conflicting_slots([slot for slot in slots if isinstance(slot, dict)])
            clean["time_slots"] = filtered_slots
            if filtered_slots:
                clean["control_window"] = control_window_from_slots(filtered_slots, clean.get("control_window"))
        return sanitize_strategy_time_slots(clean)

    @classmethod
    def _remove_conflicting_mode_strategy_slots(cls, mode_strategies: dict[str, Any]) -> dict[str, dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        normalized: dict[str, dict[str, Any]] = {}
        for mode_index, (mode, strategy) in enumerate(mode_strategies.items()):
            if not isinstance(strategy, dict):
                continue
            clean_strategy = sanitize_strategy_time_slots(strategy)
            normalized[str(mode)] = clean_strategy
            slots = clean_strategy.get("time_slots") if isinstance(clean_strategy.get("time_slots"), list) else None
            if slots is None:
                continue
            for slot_index, slot in enumerate(slots):
                if isinstance(slot, dict):
                    candidates.append(
                        {
                            "mode": str(mode),
                            "slot": slot,
                            "slot_index": slot_index,
                            "priority": cls._slot_priority(str(mode), slot, mode_index, slot_index),
                        }
                    )

        accepted: list[dict[str, Any]] = []
        for candidate in sorted(candidates, key=lambda item: item["priority"], reverse=True):
            if any(cls._slots_overlap(candidate["slot"], item["slot"]) for item in accepted):
                continue
            accepted.append(candidate)

        accepted_by_mode: dict[str, set[int]] = {}
        for item in accepted:
            accepted_by_mode.setdefault(item["mode"], set()).add(item["slot_index"])

        filtered: dict[str, dict[str, Any]] = {}
        for mode, strategy in normalized.items():
            slots = strategy.get("time_slots") if isinstance(strategy.get("time_slots"), list) else None
            if slots is None:
                filtered[mode] = strategy
                continue
            keep_indices = accepted_by_mode.get(mode, set())
            clean_slots = [
                dict(slot)
                for index, slot in enumerate(slots)
                if index in keep_indices and isinstance(slot, dict)
            ]
            if not clean_slots:
                continue
            clean_strategy = dict(strategy)
            clean_strategy["time_slots"] = clean_slots
            clean_strategy["control_window"] = control_window_from_slots(clean_slots, clean_strategy.get("control_window"))
            filtered[mode] = sanitize_strategy_time_slots(clean_strategy)
        return filtered

    @classmethod
    def _remove_conflicting_slots(cls, slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
        accepted: list[dict[str, Any]] = []
        candidates = [
            {"slot": slot, "priority": cls._slot_priority("", slot, 0, index)}
            for index, slot in enumerate(slots)
            if cls._slot_ranges(slot)
        ]
        for candidate in sorted(candidates, key=lambda item: item["priority"], reverse=True):
            if any(cls._slots_overlap(candidate["slot"], slot) for slot in accepted):
                continue
            accepted.append(candidate["slot"])
        return sorted(accepted, key=lambda slot: cls._slot_display_order(slot))

    @classmethod
    def _slot_priority(cls, mode: str, slot: dict[str, Any], mode_index: int, slot_index: int) -> tuple[float, int, int, int, int]:
        score = cls._slot_score(slot)
        operation = str(slot.get("operation") or slot.get("status") or "").strip().lower()
        operation_priority = 2 if operation == "discharge" else 1 if operation in {"", "charge", "active"} else 0
        mode_priority = 2 if mode == "peak_shaving" else 1 if mode == "balanced" else 0
        return (score, operation_priority, mode_priority, -mode_index, -slot_index)

    @staticmethod
    def _slot_score(slot: dict[str, Any]) -> float:
        value = slot.get("optimization_score")
        try:
            number = float(value)
            return number if number == number else 0.0
        except (TypeError, ValueError):
            pass
        text = " ".join(str(slot.get(field) or "") for field in ("forecast_basis", "expected_effect", "reason"))
        match = re.search(r"\bscore\s+([0-9]+(?:\.[0-9]+)?)", text, flags=re.IGNORECASE)
        return float(match.group(1)) if match else 0.0

    @classmethod
    def _slots_overlap(cls, left: dict[str, Any], right: dict[str, Any]) -> bool:
        return any(
            left_start < right_end and right_start < left_end
            for left_start, left_end in cls._slot_ranges(left)
            for right_start, right_end in cls._slot_ranges(right)
        )

    @classmethod
    def _slot_ranges(cls, slot: dict[str, Any]) -> list[tuple[int, int]]:
        start = time_to_minutes(slot.get("start"))
        end = time_to_minutes(slot.get("end"))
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

    @classmethod
    def _slot_display_order(cls, slot: dict[str, Any]) -> int:
        days = cls._valid_days(slot.get("days"))
        first_day = min((cls._day_index(day) for day in days if cls._day_index(day) is not None), default=0)
        return first_day * 1440 + (time_to_minutes(slot.get("start")) or 0)

    @staticmethod
    def _valid_days(days: Any) -> list[str]:
        valid = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        normalized = [str(day).strip().lower() for day in days] if isinstance(days, list) else []
        normalized = [day for day in normalized if day in valid]
        return list(dict.fromkeys(normalized)) or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

    @staticmethod
    def _day_index(day: str) -> int | None:
        return {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}.get(str(day).strip().lower())

    def save_strategy(
        self,
        site_id: str,
        draft_id: str,
        strong_confirmation: bool,
        user_id: str | None = None,
        page_form_state: Any | None = None,
    ) -> SaveStrategyResponse:
        if not strong_confirmation:
            raise ValueError("Strategy save requires strong_confirmation=true.")
        draft = self.store.get_draft(draft_id)
        if draft.get("site_id") != site_id:
            raise ValueError("Draft does not belong to this site.")

        save_id = self.store.new_id("save")
        saved_strategy = self._strategy_with_user_overrides(
            draft.get("draft_strategy", {}),
            self._as_dict(page_form_state),
        )
        saved_strategy = sanitize_strategy_time_slots(saved_strategy)
        save = {
            "save_id": save_id,
            "draft_id": draft_id,
            "site_id": site_id,
            "status": "saved",
            "saved_strategy": saved_strategy,
            "proposal_id": draft.get("proposal_id"),
            "run_id": draft.get("run_id"),
            "intent_id": draft.get("intent_id"),
            "saved_by": user_id,
        }
        self.store.put_save(save_id, save)
        audit_path = self.store.append_audit("strategy_saved", save)
        return SaveStrategyResponse(
            save_id=save_id,
            draft_id=draft_id,
            site_id=site_id,
            status="saved",
            saved_strategy=save.get("saved_strategy", {}),
            audit_path=audit_path,
        )

    @classmethod
    def _strategy_with_user_overrides(cls, draft_strategy: Any, page_form_state: dict[str, Any]) -> dict[str, Any]:
        strategy = dict(draft_strategy) if isinstance(draft_strategy, dict) else {}
        if not page_form_state:
            return sanitize_strategy_time_slots(strategy)

        for field in (
            "mode",
            "secondary_focus",
            "grid_import_cap_kw",
            "grid_export_cap_kw",
            "reserve_minimum_pct",
            "maximum_discharge_pct",
            "terminal_soc_hard_min_ratio",
            "global_power_control_target",
            "global_target_power_kw",
            "power_control_target_applies_to_all_slots",
            "time_slots",
            "debug_mode",
            "debug_operation",
            "phase_a_power_kw",
            "phase_b_power_kw",
            "phase_c_power_kw",
        ):
            if page_form_state.get(field) is not None:
                strategy[field] = page_form_state[field]

        if page_form_state.get("target_terminal_soc") is not None:
            target_terminal_soc = cls._ratio(page_form_state["target_terminal_soc"], "target_terminal_soc")
            previous = strategy.get("target_terminal_soc")
            strategy["target_terminal_soc"] = target_terminal_soc
            recommendation = strategy.get("target_terminal_soc_recommendation")
            if isinstance(recommendation, dict):
                recommendation = dict(recommendation)
                recommendation["editable"] = True
                recommendation["user_adjusted"] = previous is not None and abs(float(previous) - target_terminal_soc) > 1e-6
                recommendation["user_confirmed_value"] = target_terminal_soc
                strategy["target_terminal_soc_recommendation"] = recommendation

        control_window = page_form_state.get("control_window")
        if isinstance(control_window, dict):
            strategy["control_window"] = control_window
        return sanitize_strategy_time_slots(strategy)

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, dict):
            return value
        if hasattr(value, "model_dump"):
            payload = value.model_dump(mode="json", exclude_none=True)
            return payload if isinstance(payload, dict) else {}
        return {}

    @staticmethod
    def _ratio(value: Any, field_name: str) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} must be numeric.") from exc
        if number > 1:
            number = number / 100.0
        if not 0 <= number <= 1:
            raise ValueError(f"{field_name} must be in [0, 1].")
        return round(number, 6)
