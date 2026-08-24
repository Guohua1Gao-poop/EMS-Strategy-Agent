from __future__ import annotations

import math
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from Agent.forecast_service.api import ForecastApi
from Agent.mpc_input_builder import BuildRequest, MpcInputBuilder
from Agent.utils.currency import (
    DISPLAY_CURRENCY,
    DISPLAY_PRICE_UNIT,
    require_eur_currency,
    require_eur_price_unit,
    to_display_currency,
)

from ..repositories import AgentStore
from ..schemas import (
    ForecastResponse,
    ImpactMetrics,
    ProposalResponse,
    ProposedChange,
    RiskSummary,
    ValidateStrategyResponse,
)
from .intent_service import IntentService
from .chart_analysis_builder import ChartAnalysisBuilder
from .forecast_insight_service import ForecastInsightService
from .language_service import detect_response_language, is_chinese
from .proposal_explanation_builder import ProposalExplanationBuilder
from .quality_issue_localizer import localize_quality_issues, public_quality_warnings
from .strategy_orchestrator import StrategyOrchestrator
from .time_slot_utils import (
    format_minutes,
    normalize_time_references,
    normalize_time_slot_config,
    sanitize_strategy_bundle,
    sanitize_strategy_time_slots,
    time_to_minutes,
)


class ProposalService:
    DEMAND_CHARGE_BILLING_DAYS = 30.0

    def __init__(
        self,
        store: AgentStore | None = None,
        intent_service: IntentService | None = None,
        mpc_input_builder: MpcInputBuilder | None = None,
        forecast_api: ForecastApi | None = None,
    ) -> None:
        self.store = store or AgentStore()
        self.intent_service = intent_service or IntentService(store=self.store)
        self.mpc_input_builder = mpc_input_builder or MpcInputBuilder()
        self.forecast_api = forecast_api or ForecastApi()
        self.explanation_builder = ProposalExplanationBuilder()
        self.chart_analysis_builder = ChartAnalysisBuilder()
        self.forecast_insight_service = ForecastInsightService()
        self.strategy_orchestrator = StrategyOrchestrator()

    def precheck(self, site_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = self._build_request(site_id, payload, usage_mode="proposal")
        if self._is_debug_strategy(payload.get("confirmed_intent"), payload.get("page_form_state")):
            return {
                "status": "ready",
                "missing_inputs": [],
                "warnings": [],
                "errors": [],
            }
        return self.mpc_input_builder.precheck(request).to_dict()

    def create_proposal(self, site_id: str, payload: dict[str, Any]) -> ProposalResponse:
        confirmed_intent = self._resolve_confirmed_intent(site_id, payload)
        if not confirmed_intent:
            raise ValueError("A confirmed intent is required before creating a strategy proposal.")

        response_language = detect_response_language(
            payload.get("user_objective") or confirmed_intent.get("user_objective"),
            payload.get("response_language") or confirmed_intent.get("response_language"),
        )
        if self._is_debug_strategy(confirmed_intent, payload.get("page_form_state")):
            return self._create_debug_proposal(site_id, payload, confirmed_intent, response_language)

        request_payload = dict(payload)
        request_payload["confirmed_intent"] = confirmed_intent
        request_payload["intent_id"] = confirmed_intent.get("intent_id") or payload.get("intent_id")
        build_request = self._build_request(site_id, request_payload, usage_mode="proposal")

        if bool(payload.get("run_mpc", True)):
            package, mpc_result = self.mpc_input_builder.build_and_run_mpc(build_request)
            mpc_result_dict = mpc_result.to_dict() if hasattr(mpc_result, "to_dict") else dict(mpc_result)
        else:
            package = self.mpc_input_builder.build(build_request)
            mpc_result_dict = {
                "status": "skipped",
                "input_validation": {},
                "output_validation": None,
                "warnings": ["MPC execution was skipped by request."],
                "errors": [],
            }
        artifacts = self._artifacts(package, mpc_result_dict)
        mpc_config = self._read_json(package.mpc_config_path)
        input_payload = self._read_json(package.input_json_path)
        output_payload = self._read_json(mpc_result_dict.get("output_json_path"))
        manifest_payload = self._read_json(package.source_manifest_path)
        field_sources = self._as_dict(manifest_payload.get("field_sources", {}))
        currency = self._currency_from_manifest(manifest_payload)
        cost_unit = currency
        price_unit = f"{currency}/kWh"
        missing_inputs = [item.to_dict() for item in package.missing_inputs]
        public_warnings = public_quality_warnings(package.warnings)
        public_mpc_warnings = public_quality_warnings(list(mpc_result_dict.get("warnings", [])))
        public_quality_status = self._public_package_status(
            package.status,
            public_warnings,
            package.errors,
            missing_inputs,
        )
        public_mpc_result_dict = {
            **mpc_result_dict,
            "warnings": public_mpc_warnings,
        }
        quality_issues = localize_quality_issues(
            warnings=public_warnings,
            errors=package.errors,
            missing_inputs=missing_inputs,
            language=response_language,
        )

        impact = self._impact_metrics(
            input_payload,
            output_payload,
            mpc_config,
            demand_charge_rate=self._site_demand_charge_rate(site_id),
        )
        proposed_strategy = self._strategy_from_config(mpc_config)
        proposed_strategy["secondary_focus"] = self._secondary_focus(confirmed_intent, proposed_strategy)
        field_sources.setdefault("secondary_focus", "confirmed_intent")
        self._apply_terminal_soc_recommendation(proposed_strategy, impact, field_sources)
        page_form_state = self._as_dict(payload.get("page_form_state", {}))
        recommended_strategy = self._page_strategy_from_proposal(
            proposed_strategy,
            confirmed_intent,
            page_form_state,
        )
        chart_data = self._chart_data(
            input_payload,
            output_payload,
            mpc_config,
            manifest_payload=manifest_payload,
            horizon_hours=build_request.horizon_hours,
            horizon_minutes=build_request.effective_horizon_minutes(),
            horizon_end_time=build_request.horizon_end_time,
            horizon_source=build_request.horizon_source,
            generated_at=package.generated_at,
            currency=currency,
        )
        hourly_summary = self._hourly_summary(input_payload, output_payload)
        forecast_insights = self.forecast_insight_service.build(
            input_payload=input_payload,
            output_payload=output_payload,
            chart_data=chart_data,
            confirmed_intent=confirmed_intent,
            page_form_state=page_form_state,
        )
        intent_mode = str(confirmed_intent.get("mode") or "").lower()
        # For islanding/emergency: skip orchestrator entirely — it can't generate these groups.
        if "islanding" in intent_mode or "emergency" in intent_mode:
            orchestrated = {
                "recommended_strategy": recommended_strategy,
                "strategy_bundle": {"groups": [], "active_mode": intent_mode},
            }
        else:
            orchestrated = self.strategy_orchestrator.build(
                recommended_strategy,
                confirmed_intent,
                page_form_state,
                forecast_insights,
                impact,
            )
            # Ensure the active strategy's mode matches the confirmed intent.
            # The orchestrator may pick groups[0] with a different mode (e.g. "self_consumption"
            # for a "profit" intent). When this happens, use the pre-built recommended_strategy
            # which was correctly aligned by _page_strategy_from_proposal.
            orch_mode = str(orchestrated.get("recommended_strategy", {}).get("mode", "")).lower()
            if orch_mode and orch_mode != intent_mode and intent_mode not in ("balanced",):
                orchestrated["recommended_strategy"] = recommended_strategy
        recommended_strategy = sanitize_strategy_time_slots(orchestrated["recommended_strategy"])
        strategy_bundle = sanitize_strategy_bundle(orchestrated["strategy_bundle"])
        # Filter strategy groups to only those matching the confirmed intent mode.
        # Prevents showing "自发自用" + "削峰填谷" cards when user confirmed "profit".
        if "islanding" not in intent_mode and "emergency" not in intent_mode and intent_mode not in ("balanced",):
            filtered_groups = [
                g for g in strategy_bundle.get("groups", [])
                if str(g.get("mode", "")).lower() == intent_mode
                or str(self._page_strategy_mode(g.get("mode", ""))).lower() == intent_mode
            ]
            if filtered_groups:
                strategy_bundle["groups"] = filtered_groups
                strategy_bundle["active_mode"] = intent_mode
            else:
                # No matching group found — create a synthetic one from the recommended strategy.
                strategy_bundle["groups"] = [{
                    "id": f"group-{intent_mode}",
                    "mode": intent_mode,
                    "title": ProposalService._page_mode_label(intent_mode),
                    "strategy": recommended_strategy,
                    "forecast_basis": {},
                    "expected_effect": "",
                    "optimization_score": 1.0,
                    "selected_candidates": [],
                }]
                strategy_bundle["active_mode"] = intent_mode
        review_cards = self._build_review_cards(
            recommended_strategy,
            confirmed_intent,
            page_form_state,
            impact,
            response_language,
            strategy_bundle=strategy_bundle,
        )
        changes = self._build_changes(
            page_form_state,
            recommended_strategy,
            response_language,
        )
        risk = self._risk(public_quality_status, public_warnings, package.errors, public_mpc_result_dict)
        risk.reasons = self._localized_risk_reasons(risk, quality_issues, response_language)
        status = self._proposal_status(public_quality_status, public_mpc_result_dict)
        blocked_reason = self._blocked_reason(
            status=status,
            mpc_result=public_mpc_result_dict,
            mpc_config=mpc_config,
            input_payload=input_payload,
            language=response_language,
        )
        if blocked_reason:
            public_mpc_result_dict["blocked_reason"] = blocked_reason
            risk.level = "high"
            risk.reasons = [blocked_reason, *[item for item in risk.reasons if item != blocked_reason]][:5]
        chart_analysis = self.chart_analysis_builder.build(
            language=response_language,
            chart_data=chart_data,
            impact=impact,
            risk=risk,
            quality_issues=quality_issues,
            strategy=recommended_strategy,
            strategy_bundle=strategy_bundle,
        )
        proposal_explanation = self.explanation_builder.build(
            language=response_language,
            currency=currency,
            confirmed_intent=confirmed_intent,
            proposed_strategy=recommended_strategy,
            changes=changes,
            impact=impact,
            field_sources=field_sources,
            quality_issues=quality_issues,
        )
        if blocked_reason:
            proposal_explanation["summary"] = blocked_reason
            proposal_explanation["blocked_reason"] = blocked_reason
            proposal_explanation["tradeoffs"] = [
                blocked_reason,
                *[
                    item
                    for item in proposal_explanation.get("tradeoffs", [])
                    if str(item).strip() and str(item).strip() != blocked_reason
                ],
            ][:4]
        self._apply_rationales_to_changes(changes, proposal_explanation)
        reason = str(proposal_explanation.get("summary") or self._reason(confirmed_intent, impact, public_quality_status, response_language))
        next_suggestion = self._next_suggestion(risk, public_warnings, response_language)

        proposal_id = self.store.new_id("proposal")
        response = ProposalResponse(
            proposal_id=proposal_id,
            status=status,
            response_language=response_language,
            currency=currency,
            cost_unit=cost_unit,
            price_unit=price_unit,
            site_id=site_id,
            intent_id=confirmed_intent.get("intent_id"),
            run_id=package.run_id,
            recommended_strategy=recommended_strategy,
            proposed_strategy=recommended_strategy,
            strategy_bundle=strategy_bundle,
            forecast_insights=forecast_insights,
            review_cards=review_cards,
            proposed_changes=changes,
            reason=reason,
            next_suggestion=next_suggestion,
            impact_metrics=impact,
            risk=risk,
            data_quality={
                "status": public_quality_status,
                "language": response_language,
                "currency": currency,
                "cost_unit": cost_unit,
                "price_unit": price_unit,
                "issues": quality_issues,
                "warnings": public_warnings,
                "errors": package.errors,
                "missing_inputs": missing_inputs,
                "quality_report_path": package.quality_report_path,
            },
            proposal_explanation=proposal_explanation,
            chart_data=chart_data,
            hourly_summary=hourly_summary,
            chart_analysis=chart_analysis,
            mpc_run=public_mpc_result_dict,
            artifacts=artifacts,
            feedback_report=package.metadata.get("feedback_report") if hasattr(package, "metadata") else None,
            warnings=public_warnings + public_mpc_warnings,
            errors=package.errors + list(mpc_result_dict.get("errors", [])),
        )
        self.store.put_proposal(proposal_id, response.model_dump(mode="json"))
        self.store.append_audit("proposal_created", response.model_dump(mode="json"))
        return response

    def validate_strategy(self, site_id: str, payload: dict[str, Any]) -> ValidateStrategyResponse:
        proposal_id = payload.get("proposal_id")
        if proposal_id:
            proposal = self.store.get_proposal(str(proposal_id))
            if proposal.get("site_id") != site_id:
                raise ValueError("Proposal does not belong to this site.")
            status = proposal.get("status")
            issues = []
            if status not in {"ready", "warning"}:
                issues.append({"severity": "error", "reason": "Proposal is not ready to apply."})
            return ValidateStrategyResponse(
                status="warning" if status == "warning" else ("pass" if not issues else "fail"),
                issues=issues,
                warnings=list(proposal.get("warnings", [])),
                errors=list(proposal.get("errors", [])),
            )

        request = self._build_request(site_id, payload, usage_mode="proposal")
        precheck = self.mpc_input_builder.precheck(request)
        status = "pass" if precheck.passed else "missing_required_inputs"
        return ValidateStrategyResponse(
            status=status,
            issues=[item.to_dict() for item in precheck.missing_inputs],
            warnings=precheck.warnings,
            errors=precheck.errors,
        )

    def forecast(
        self,
        site_id: str,
        horizon_hours: int = 24,
        horizon_minutes: int | None = None,
        horizon_end_time: str | None = None,
        horizon_source: str = "duration",
        timezone: str = "Asia/Shanghai",
        force_refresh: bool = False,
    ) -> ForecastResponse:
        effective_minutes = int(horizon_minutes) if horizon_minutes is not None else int(horizon_hours) * 60
        effective_hours = max(1, math.ceil(effective_minutes / 60))
        created = self.forecast_api.create_forecast(
            site_id,
            {
                "horizon_hours": effective_hours,
                "horizon_minutes": effective_minutes,
                "horizon_end_time": horizon_end_time,
                "horizon_source": horizon_source,
                "resolution_seconds": 900,
                "timezone": timezone,
                "usage_mode": "preview",
                "force_refresh": force_refresh,
            },
        )
        latest = self.forecast_api.get_forecast(str(created["forecast_id"]))

        quality = latest.get("quality_report") if isinstance(latest.get("quality_report"), dict) else {}
        records = latest.get("records") if isinstance(latest.get("records"), list) else []
        public_warnings = public_quality_warnings(list(quality.get("warnings", [])))
        errors = list(quality.get("errors", []))
        public_quality_status = self._public_forecast_quality_status(
            str(quality.get("status") or "pass"),
            public_warnings,
            errors,
        )
        public_forecast = dict(latest)
        if isinstance(public_forecast.get("quality_report"), dict):
            public_forecast["quality_report"] = {
                **public_forecast["quality_report"],
                "status": public_quality_status,
                "warnings": public_warnings,
            }
        audit_context = public_forecast.get("audit_context") if isinstance(public_forecast.get("audit_context"), dict) else {}
        weather_summary = public_forecast.get("weather_summary")
        if not isinstance(weather_summary, dict):
            weather_summary = audit_context.get("weather_summary") if isinstance(audit_context, dict) else None
        weather_summary = self._english_weather_summary(weather_summary)
        if weather_summary:
            public_forecast["weather_summary"] = weather_summary
            if isinstance(audit_context, dict):
                audit_context["weather_summary"] = weather_summary
                public_forecast["audit_context"] = audit_context
        weather_series = public_forecast.get("weather_series")
        if not isinstance(weather_series, list):
            weather_series = []
        return ForecastResponse(
            site_id=site_id,
            status="ready" if public_quality_status != "fail" else "failed",
            forecast_id=str(latest.get("forecast_id")),
            horizon_hours=int(latest.get("horizon_hours", effective_hours)),
            horizon_minutes=int(latest.get("horizon_minutes", effective_minutes)),
            horizon_end_time=latest.get("horizon_end_time") if latest.get("horizon_end_time") is not None else None,
            horizon_source=str(latest.get("horizon_source") or horizon_source),
            resolution_seconds=int(latest.get("resolution_seconds", 900)),
            records_count=len(records),
            generated_at=str(latest.get("generated_at")),
            quality_status=public_quality_status,
            warnings=public_warnings,
            errors=errors,
            weather_summary=weather_summary if isinstance(weather_summary, dict) else None,
            weather_series=[item for item in weather_series if isinstance(item, dict)],
            forecast=public_forecast,
        )

    @staticmethod
    def _should_refresh_forecast(site_id: str, latest: dict[str, Any]) -> bool:
        if ProposalService._forecast_age_seconds(latest) > 60:
            return True
        audit_context = latest.get("audit_context") if isinstance(latest.get("audit_context"), dict) else {}
        if not isinstance(audit_context.get("telemetry_snapshot"), dict):
            return True
        telemetry_snapshot = audit_context.get("telemetry_snapshot") if isinstance(audit_context.get("telemetry_snapshot"), dict) else {}
        if telemetry_snapshot.get("soc") is None and telemetry_snapshot.get("current_grid_kw") is None and telemetry_snapshot.get("current_pv_kw") is None:
            return True
        return ProposalService._should_refresh_forecast_for_local_site_config(site_id, latest)

    @staticmethod
    def _forecast_age_seconds(latest: dict[str, Any]) -> float:
        generated_at = latest.get("generated_at")
        if not generated_at:
            return float("inf")
        try:
            parsed = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
        except ValueError:
            return float("inf")
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(parsed.tzinfo) - parsed).total_seconds())

    @staticmethod
    def _should_refresh_forecast_for_local_site_config(site_id: str, latest: dict[str, Any]) -> bool:
        if not ProposalService._local_site_config_exists(site_id):
            return False
        quality = latest.get("quality_report") if isinstance(latest.get("quality_report"), dict) else {}
        warnings = quality.get("warnings") if isinstance(quality.get("warnings"), list) else []
        if any(
            "PCS availability is inferred from cloud pcs_status" in str(item)
            or "PCS power is loaded for quality context" in str(item)
            or "Weather source is unavailable; PV forecast falls back to historical or synthetic curves." in str(item)
            for item in warnings
        ):
            return True
        source_versions = latest.get("source_versions") if isinstance(latest.get("source_versions"), dict) else {}
        if str(source_versions.get("weather") or "") == "weather_unavailable":
            return True
        site_source = str(source_versions.get("site_config") or "")
        if site_source.startswith("site_config_file"):
            return False
        if site_source.startswith("site_config_cloud_partial") or site_source.startswith("site_config_demo"):
            return True
        return any("asset capacity is only partially mapped" in str(item) for item in warnings)

    @staticmethod
    def _local_site_config_exists(site_id: str) -> bool:
        configured_root = os.getenv("AGENT_SITE_CONFIG_DIR")
        config_root = Path(configured_root) if configured_root else Path(__file__).resolve().parents[1] / "config" / "site_configs"
        safe_site_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(site_id)).strip("_")
        return any(
            (config_root / f"{name}.json").exists()
            for name in {safe_site_id, safe_site_id.lower(), safe_site_id.upper()}
            if name
        )

    def _build_request(self, site_id: str, payload: dict[str, Any], usage_mode: str) -> BuildRequest:
        confirmed_intent = payload.get("confirmed_intent") if isinstance(payload.get("confirmed_intent"), dict) else {}
        confirmed_intent = self._mpc_confirmed_intent(confirmed_intent)
        horizon_minutes = self._int_or_none(payload.get("horizon_minutes"))
        if horizon_minutes is None:
            horizon_minutes = self._int_or_none(confirmed_intent.get("horizon_minutes"))
        horizon_hours = self._int_or_none(payload.get("horizon_hours"))
        if horizon_hours is None:
            horizon_hours = self._int_or_none(confirmed_intent.get("horizon_hours"))
        if horizon_minutes is None and horizon_hours is not None:
            horizon_minutes = horizon_hours * 60
        if horizon_minutes is None:
            horizon_minutes = 24 * 60
        horizon_hours = max(1, math.ceil(horizon_minutes / 60))
        horizon_end_time = payload.get("horizon_end_time") or confirmed_intent.get("horizon_end_time")
        horizon_source = str(payload.get("horizon_source") or confirmed_intent.get("horizon_source") or "default")

        return BuildRequest(
            site_id=site_id,
            run_id=payload.get("run_id"),
            horizon_hours=horizon_hours,
            horizon_minutes=horizon_minutes,
            horizon_end_time=horizon_end_time,
            horizon_source=horizon_source,
            resolution_seconds=int(payload.get("resolution_seconds", 900)),
            generated_at=payload.get("generated_at"),
            timezone=payload.get("timezone", "Asia/Shanghai"),
            forecast_version=payload.get("forecast_version"),
            usage_mode=usage_mode,
            intent_id=payload.get("intent_id"),
            confirmed_intent=confirmed_intent,
            user_objective=payload.get("user_objective"),
            page_form_state=self._as_dict(payload.get("page_form_state", {})),
            telemetry_snapshot=self._as_dict(payload.get("telemetry_snapshot", {})),
            allow_demo_site_config=bool(payload.get("allow_demo_site_config", True)),
            allow_demo_telemetry=bool(payload.get("allow_demo_telemetry", True)),
        )

    def _resolve_confirmed_intent(self, site_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        direct = payload.get("confirmed_intent")
        if isinstance(direct, dict) and direct:
            return direct
        intent_id = payload.get("intent_id")
        if not intent_id:
            return None
        return self.intent_service.get_confirmed_intent(site_id, str(intent_id))

    def _create_debug_proposal(
        self,
        site_id: str,
        payload: dict[str, Any],
        confirmed_intent: dict[str, Any],
        response_language: str,
    ) -> ProposalResponse:
        page_form_state = self._as_dict(payload.get("page_form_state", {}))
        debug_config = self._debug_config_from_state(confirmed_intent, page_form_state)
        recommended_strategy = {
            "mode": "debug",
            "secondary_focus": self._secondary_focus(confirmed_intent, {"mode": "debug"}),
            "debug_mode": debug_config,
            "debug_operation": debug_config["operation"],
            "phase_a_power_kw": debug_config["phase_a_power_kw"],
            "phase_b_power_kw": debug_config["phase_b_power_kw"],
            "phase_c_power_kw": debug_config["phase_c_power_kw"],
        }
        impact = ImpactMetrics()
        zh = is_chinese(response_language)
        risk = RiskSummary(
            level="low",
            reasons=[
                "Debug 模式使用手动相功率设置，不需要 MPC 调度。"
                if zh
                else "Debug mode uses manual phase power settings and does not require MPC dispatch."
            ],
        )
        forecast_insights = {}
        strategy_bundle = {
            "version": 1,
            "summary": "Generated Debug Mode group for explicit commissioning or manual testing.",
            "groups": [
                {
                    "id": "group-debug",
                    "mode": "debug",
                    "title": "Debug Mode",
                    "strategy": recommended_strategy,
                    "forecast_basis": {},
                    "expected_effect": (
                        "仅应用手动 Run/Stop 和 A/B/C 三相功率设置。"
                        if zh
                        else "Apply manual Run/Stop and Phase A/B/C power settings only."
                    ),
                    "requires_debug_confirmation": True,
                }
            ],
            "application_order": ["debug"],
            "active_mode": "debug",
            "conflicts": [],
            "forecast_basis": {},
        }
        review_cards = self._build_review_cards(
            recommended_strategy,
            confirmed_intent,
            page_form_state,
            impact,
            response_language,
            strategy_bundle=strategy_bundle,
        )
        recommended_strategy = sanitize_strategy_time_slots(recommended_strategy)
        strategy_bundle = sanitize_strategy_bundle(strategy_bundle)
        changes = self._build_changes(page_form_state, recommended_strategy, response_language)
        chart_data = self._forecast_chart_data_for_proposal(site_id, payload, confirmed_intent)
        hourly_summary: list[dict[str, Any]] = []
        chart_analysis = self.chart_analysis_builder.build(
            language=response_language,
            chart_data=chart_data,
            impact=impact,
            risk=risk,
            quality_issues=[],
            strategy=recommended_strategy,
            strategy_bundle=strategy_bundle,
        )
        reason = (
            "Debug Mode 会保持手动调试策略。应用到页面前，请确认 Run/Stop 状态和 A/B/C 三相功率值。"
            if zh
            else "Debug Mode keeps the strategy in manual testing mode. Review the Run/Stop state and phase power values before applying them to the form."
        )
        proposal_explanation = {
            "language": "zh-CN" if is_chinese(response_language) else "en-US",
            "currency": DISPLAY_CURRENCY,
            "cost_unit": DISPLAY_CURRENCY,
            "price_unit": DISPLAY_PRICE_UNIT,
            "summary": reason,
            "parameter_rationales": [],
            "expected_effects": [
                "确认后，已审核的 Debug Mode 配置会写入页面的 Run/Stop 和 A/B/C 三相功率控件。"
                if zh
                else "The reviewed Debug Mode configuration will write Run/Stop and Phase A/B/C power values into the page only after confirmation."
            ],
            "tradeoffs": [
                "Debug Mode 用于手动测试控制，因此会跳过 MPC 优化。"
                if zh
                else "MPC optimization is skipped for Debug Mode because the page is used for manual testing controls."
            ],
        }

        proposal_id = self.store.new_id("proposal")
        response = ProposalResponse(
            proposal_id=proposal_id,
            status="ready",
            response_language=response_language,
            currency=DISPLAY_CURRENCY,
            cost_unit=DISPLAY_CURRENCY,
            price_unit=DISPLAY_PRICE_UNIT,
            site_id=site_id,
            intent_id=confirmed_intent.get("intent_id"),
            run_id=None,
            recommended_strategy=recommended_strategy,
            proposed_strategy=recommended_strategy,
            strategy_bundle=strategy_bundle,
            forecast_insights=forecast_insights,
            review_cards=review_cards,
            proposed_changes=changes,
            reason=reason,
            next_suggestion=self._next_suggestion(risk, [], response_language),
            impact_metrics=impact,
            risk=risk,
            data_quality={
                "status": "ready",
                "language": response_language,
                "currency": DISPLAY_CURRENCY,
                "cost_unit": DISPLAY_CURRENCY,
                "price_unit": DISPLAY_PRICE_UNIT,
                "issues": [],
                "warnings": [],
                "errors": [],
                "missing_inputs": [],
            },
            proposal_explanation=proposal_explanation,
            chart_data=chart_data,
            hourly_summary=hourly_summary,
            chart_analysis=chart_analysis,
            mpc_run={
                "status": "skipped",
                "input_validation": {"status": "skipped", "passed": True, "errors": []},
                "output_validation": None,
                "warnings": [],
                "errors": [],
            },
            artifacts={},
            feedback_report=None,
            warnings=[],
            errors=[],
        )
        self.store.put_proposal(proposal_id, response.model_dump(mode="json"))
        self.store.append_audit("proposal_created", response.model_dump(mode="json"))
        return response

    @staticmethod
    def _strategy_from_config(config: dict[str, Any]) -> dict[str, Any]:
        if not config:
            return {}
        reserve_soc_windows = ProposalService._normalize_reserve_soc_windows(config.get("reserve_soc_windows"))
        return {
            "mode": config.get("mode"),
            "grid_import_cap_kw": config.get("p_grid_buy_max_kw"),
            "grid_export_cap_kw": config.get("p_grid_sell_max_kw"),
            "reserve_minimum_pct": (
                round(float(config["soc_min_default"]) * 100, 2)
                if config.get("soc_min_default") is not None
                else None
            ),
            "maximum_discharge_pct": (
                round((1 - float(config["soc_min_default"])) * 100, 2)
                if config.get("soc_min_default") is not None
                else None
            ),
            "target_terminal_soc": config.get("target_terminal_soc"),
            "terminal_soc_hard_min_ratio": config.get("terminal_soc_hard_min_ratio"),
            "control_window": config.get("control_window"),
            "reserve_soc_windows": reserve_soc_windows or None,
        }

    @classmethod
    def _page_strategy_from_proposal(
        cls,
        proposed_strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        mode = cls._page_strategy_mode(proposed_strategy.get("mode") or confirmed_intent.get("mode") or page_form_state.get("mode"))
        strategy = dict(proposed_strategy)
        strategy["mode"] = mode
        strategy["secondary_focus"] = strategy.get("secondary_focus") or cls._secondary_focus(confirmed_intent, strategy)
        reserve_soc_windows = cls._reserve_soc_windows(strategy, confirmed_intent, page_form_state)
        if reserve_soc_windows:
            strategy["reserve_soc_windows"] = reserve_soc_windows

        if mode == "debug":
            debug_config = cls._debug_config_from_state(confirmed_intent, page_form_state)
            strategy.update(
                {
                    "debug_mode": debug_config,
                    "debug_operation": debug_config["operation"],
                    "phase_a_power_kw": debug_config["phase_a_power_kw"],
                    "phase_b_power_kw": debug_config["phase_b_power_kw"],
                    "phase_c_power_kw": debug_config["phase_c_power_kw"],
                }
            )
            return strategy

        window = cls._control_window(strategy, confirmed_intent, page_form_state)
        first_slot = cls._first_time_slot(page_form_state)
        soc_limit_pct = cls._soc_limit_pct(strategy, first_slot, page_form_state)
        max_power_kw = cls._first_number(
            first_slot.get("max_power_kw"),
            first_slot.get("maxPowerKw"),
            strategy.get("grid_import_cap_kw"),
            strategy.get("grid_export_cap_kw"),
            page_form_state.get("grid_import_cap_kw"),
            page_form_state.get("grid_export_cap_kw"),
            0,
        )

        if mode == "balanced":
            global_target = str(
                page_form_state.get("global_power_control_target")
                or first_slot.get("control_target")
                or first_slot.get("controlTarget")
                or "Peak Shaving Power"
            )
            if global_target not in {"Peak Shaving Power", "Sell-to-Grid Power"}:
                global_target = "Peak Shaving Power"
            global_target_power = cls._target_power_for_target(global_target, strategy, page_form_state, first_slot)
            slot = {
                "days": window["days"],
                "start": window["start"],
                "end": window["end"],
                "operation": "charge",
                "status": "active",
                "max_power_kw": max_power_kw,
                "control_target": global_target,
                "target_power_kw": global_target_power,
                "allow_grid_charging": cls._bool_from_value(
                    first_slot.get("allow_grid_charging", first_slot.get("allowGridCharging")),
                    False,
                ),
                "soc_limit_pct": soc_limit_pct,
            }
            strategy.update(
                {
                    "global_power_control_target": global_target,
                    "global_target_power_kw": global_target_power,
                    "power_control_target_applies_to_all_slots": True,
                    "time_slots": [slot],
                    "control_window": window,
                    "target_terminal_soc": cls._pct_to_ratio(soc_limit_pct),
                }
            )
            if global_target == "Peak Shaving Power":
                strategy["grid_import_cap_kw"] = global_target_power
            else:
                strategy["grid_export_cap_kw"] = global_target_power
            return strategy

        control_target = str(first_slot.get("control_target") or first_slot.get("controlTarget") or "Peak Shaving Power")
        if control_target not in {"Peak Shaving Power", "Sell-to-Grid Power"}:
            control_target = "Peak Shaving Power"
        target_power = cls._target_power_for_target(control_target, strategy, page_form_state, first_slot)
        operation = str(first_slot.get("operation") or "discharge").lower()
        if operation not in {"charge", "discharge"}:
            operation = "discharge"
        slot = {
            "days": window["days"],
            "start": window["start"],
            "end": window["end"],
            "operation": operation,
            "status": operation,
            "max_power_kw": max_power_kw,
            "control_target": control_target,
            "target_power_kw": target_power,
            "allow_grid_charging": cls._bool_from_value(first_slot.get("allow_grid_charging", first_slot.get("allowGridCharging")), True),
            "soc_limit_pct": soc_limit_pct,
        }
        strategy.update(
            {
                "mode": mode,  # Use the resolved mode, NOT hardcoded "peak_shaving"
                "time_slots": [slot],
                "control_window": window,
                "target_terminal_soc": cls._pct_to_ratio(soc_limit_pct),
                "power_control_target_applies_to_all_slots": False,
            }
        )
        if control_target == "Peak Shaving Power":
            strategy["grid_import_cap_kw"] = target_power
        else:
            strategy["grid_export_cap_kw"] = target_power
        return strategy

    @classmethod
    def _build_review_cards(
        cls,
        strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
        impact: ImpactMetrics,
        language: str,
        strategy_bundle: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if isinstance(strategy_bundle, dict) and isinstance(strategy_bundle.get("groups"), list):
            cards = []
            zh = is_chinese(language)
            for group in strategy_bundle.get("groups", []):
                if not isinstance(group, dict):
                    continue
                group_strategy = group.get("strategy") if isinstance(group.get("strategy"), dict) else {}
                group_cards = cls._build_review_cards(
                    group_strategy,
                    confirmed_intent,
                    page_form_state,
                    impact,
                    language,
                    strategy_bundle=None,
                )
                for card in group_cards:
                    card_id = str(card.get("id") or "")
                    group_id = str(group.get("id") or group.get("mode") or "group")
                    card["id"] = f"{group_id}-{card_id}" if not card_id.startswith(group_id) else card_id
                    card["group_id"] = group_id
                    card["group_mode"] = group.get("mode")
                    card["group_title"] = group.get("title")
                    if group.get("forecast_basis"):
                        card["forecast_basis"] = group.get("forecast_basis")
                    if group.get("expected_effect"):
                        card["expected_effect"] = cls._localized_expected_effect(str(group.get("expected_effect")), language)
                    if zh:
                        card["reason"] = cls._localized_review_text(str(card.get("reason") or ""), language)
                cards.extend(group_cards)
            return cls._sanitize_review_cards(cards)

        mode = cls._page_strategy_mode(strategy.get("mode") or confirmed_intent.get("mode") or page_form_state.get("mode"))
        mode_label = cls._page_mode_label(mode)
        zh = is_chinese(language)
        cards: list[dict[str, Any]] = [
            {
                "id": "optimization-mode",
                "type": "mode",
                "title": "Optimization Mode",
                "config": {
                    "optimization_mode": mode_label,
                    "secondary_focus": cls._secondary_focus_label(strategy.get("secondary_focus")),
                    "grid_export_cap_kw": strategy.get("grid_export_cap_kw"),
                    "reserve_minimum_pct": strategy.get("reserve_minimum_pct"),
                    "maximum_discharge_pct": strategy.get("maximum_discharge_pct"),
                },
                "reason": cls._mode_card_reason(mode, impact, language),
                "expected_effect": (
                    "确认后会先切换到该页面模式，再应用已审核的控制参数。"
                    if zh
                    else "Approval switches the page to this mode before applying the reviewed controls."
                ),
            }
        ]
        if mode == "debug":
            debug_config = strategy.get("debug_mode") if isinstance(strategy.get("debug_mode"), dict) else {}
            cards.append(
                {
                    "id": "debug-mode",
                    "type": "debug_mode",
                    "title": "Debug Mode Configuration",
                    "config": {
                        "operation": strategy.get("debug_operation") or debug_config.get("operation") or "run",
                        "phase_a_power_kw": debug_config.get("phase_a_power_kw", strategy.get("phase_a_power_kw")),
                        "phase_b_power_kw": debug_config.get("phase_b_power_kw", strategy.get("phase_b_power_kw")),
                        "phase_c_power_kw": debug_config.get("phase_c_power_kw", strategy.get("phase_c_power_kw")),
                    },
                    "reason": (
                        "这些值对应 Debug Mode 页面的控件，确认后只会更新 Run/Stop 和 A/B/C 三相功率。"
                        if zh
                        else "These values match the Debug Mode page controls, so approval will update Run/Stop and Phase A/B/C power only."
                    ),
                    "expected_effect": (
                        "Run/Stop 和 A/B/C 三相功率值只会写入 Debug Mode。"
                        if zh
                        else "Run/Stop and Phase A/B/C power values are written to Debug Mode only."
                    ),
                }
            )
            return cls._sanitize_review_cards(cards)

        cards.extend(cls._reserve_soc_review_cards(strategy, confirmed_intent, page_form_state, language))

        slots = strategy.get("time_slots") if isinstance(strategy.get("time_slots"), list) else []
        if mode == "balanced":
            cards.append(
                {
                    "id": "global-power-target",
                    "type": "global_target",
                    "title": "Power control target",
                    "config": {
                        "global_power_control_target": strategy.get("global_power_control_target") or "Peak Shaving Power",
                        "global_target_power_kw": strategy.get("global_target_power_kw"),
                    },
                    "reason": (
                        "该全局目标对应自发自用页面的 Power control target，并会作用于所有启用的时间段。"
                        if zh
                        else "This global target mirrors the Maximise Self-consumption page control and applies to all active time slots."
                    ),
                    "expected_effect": (
                        "所有自发自用时间段都会使用这个页面级功率目标。"
                        if zh
                        else "All self-consumption slots will use this single page-level power target."
                    ),
                }
            )
        for index, slot in enumerate(slots):
            if not isinstance(slot, dict):
                continue
            if mode == "balanced":
                config = {
                    "days": slot.get("days"),
                    "start": slot.get("start"),
                    "end": slot.get("end"),
                    "allow_grid_charging": cls._bool_from_value(slot.get("allow_grid_charging"), False),
                    "max_power_kw": slot.get("max_power_kw"),
                    "soc_limit_pct": slot.get("soc_limit_pct"),
                }
            else:
                config = {
                    "days": slot.get("days"),
                    "start": slot.get("start"),
                    "end": slot.get("end"),
                    "operation": slot.get("operation") or "discharge",
                    "max_power_kw": slot.get("max_power_kw"),
                    "control_target": slot.get("control_target") or "Peak Shaving Power",
                    "target_power_kw": slot.get("target_power_kw"),
                    "soc_limit_pct": slot.get("soc_limit_pct"),
                }
            config = cls._normalize_time_slot_config(config, slot)
            slot_for_reason = {**slot, **config}
            cards.append(
                {
                    "id": f"time-slot-{index + 1}",
                    "type": "time_slot",
                    "title": f"Time Slot {index + 1}",
                    "config": config,
                    "reason": cls._slot_card_reason(mode, slot_for_reason, impact, language),
                    "forecast_basis": slot.get("forecast_basis"),
                    "expected_effect": slot.get("expected_effect"),
                }
            )
        return cls._sanitize_review_cards(cards)

    @classmethod
    def _reserve_soc_review_cards(
        cls,
        strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
        language: str,
    ) -> list[dict[str, Any]]:
        windows = cls._reserve_soc_windows(strategy, confirmed_intent, page_form_state)
        if not windows:
            return []
        zh = is_chinese(language)
        cards: list[dict[str, Any]] = []
        for index, window in enumerate(windows):
            cards.append(
                {
                    "id": f"reserve-soc-{index + 1}",
                    "type": "reserve_soc",
                    "title": "SOC Reserve Window",
                    "config": {
                        "days": window.get("days"),
                        "start": window.get("start"),
                        "end": window.get("end"),
                        "soc_min_pct": window.get("soc_min_pct"),
                    },
                    "reason": (
                        "用户明确要求该时间段保持 SOC 不低于该值，因此它作为硬约束进入 MPC。"
                        if zh
                        else "The user explicitly requested this SOC floor in the window, so MPC treats it as a hard reserve constraint."
                    ),
                    "expected_effect": (
                        "审核时会单独保留该 SOC 窗口，避免被全天默认时段覆盖。"
                        if zh
                        else "Approval keeps this SOC window separate so it is not hidden by the default all-day slot."
                    ),
                }
            )
        return cards

    @staticmethod
    def _is_debug_strategy(confirmed_intent: Any, page_form_state: Any) -> bool:
        intent = confirmed_intent if isinstance(confirmed_intent, dict) else {}
        form = page_form_state if isinstance(page_form_state, dict) else {}
        mode = str(intent.get("mode") or form.get("mode") or "").strip().lower()
        if mode not in {"debug", "debug_mode", "manual_debug"}:
            return False
        allowed_modes = {
            ProposalService._page_strategy_mode(item)
            for item in intent.get("allowed_modes", [])
            if item is not None
        } if isinstance(intent.get("allowed_modes"), list) else set()
        objectives = {str(item) for item in intent.get("objectives", []) if item} if isinstance(intent.get("objectives"), list) else set()
        has_business_mode = bool(allowed_modes.intersection({"balanced", "peak_shaving"}))
        has_business_objective = bool(
            objectives.intersection(
                {
                    "maximize_self_consumption",
                    "minimize_grid_export",
                    "reduce_peak",
                    "valley_filling",
                    "cost_optimization",
                    "battery_protection",
                }
            )
        )
        return not has_business_mode and not has_business_objective

    @staticmethod
    def _mpc_confirmed_intent(confirmed_intent: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(confirmed_intent, dict):
            return {}
        mode = str(confirmed_intent.get("mode") or "").strip().lower()
        if mode not in {"debug", "debug_mode", "manual_debug"}:
            return confirmed_intent
        allowed_modes = confirmed_intent.get("allowed_modes") if isinstance(confirmed_intent.get("allowed_modes"), list) else []
        for candidate in allowed_modes:
            normalized = ProposalService._page_strategy_mode(candidate)
            if normalized == "balanced":
                return {**confirmed_intent, "mode": "balanced"}
            if normalized == "peak_shaving":
                return {**confirmed_intent, "mode": "peak_shaving"}
        return confirmed_intent

    @staticmethod
    def _page_strategy_mode(value: Any) -> str:
        text = str(value or "").strip().lower()
        MODE_MAPPING = {
            # Emergency / Survival (Level 3)
            "islanding_emergency": "islanding_emergency",
            "islanding_critical_soc": "islanding_emergency",
            "survival_first": "islanding_emergency",
            "load_shedding_active": "islanding_emergency",
            "power_quality": "power_quality",
            # Defense (Level 2 / Level 1)
            "peak_shaving": "peak_shaving",
            "weather_reserve": "weather_reserve",
            # Economic (Level 0)
            "profit": "profit_maximization",
            "profit_maximization": "profit_maximization",
            "negative_price": "negative_price",
            # Self-consumption / ESG
            "balanced": "balanced",
            "balance": "balanced",
            "self_consumption": "self_consumption",
            "self-consumption": "self_consumption",
            "maximize_self_consumption": "self_consumption",
            "maximise_self_consumption": "self_consumption",
            "zero_export": "zero_export",
            "carbon_avoidance": "carbon_avoidance",
            # Battery / Lifetime
            "battery_lifetime": "battery_lifetime",
            "lifetime": "battery_lifetime",
            "battery_protection": "battery_lifetime",
            # Ancillary services
            "vpp_tracking": "vpp_tracking",
            "reactive_power": "reactive_power",
            # Compliance
            "export_limit": "export_limit",
            "anti_arbitrage": "anti_arbitrage",
            # Debug
            "debug": "debug",
            "debug_mode": "debug",
            "manual_debug": "debug",
        }
        sanitized = MODE_MAPPING.get(text)
        if sanitized:
            return sanitized
        # Unknown mode — log and safe-fallback, never silently map to peak_shaving
        import logging
        logging.getLogger(__name__).warning(
            "Unknown mode '%s' in _page_strategy_mode — passing through as-is. "
            "If this is a valid new mode, add it to MODE_MAPPING.", text
        )
        return text if text else "peak_shaving"

    @staticmethod
    def _page_mode_label(mode: str) -> str:
        labels = {
            "balanced": "Maximize self-consumption",
            "self_consumption": "Maximize self-consumption",
            "debug": "Debug mode",
            "peak_shaving": "Peak shaving",
            "weather_reserve": "Extreme Weather Defense",
            "profit": "Profit / Arbitrage",
            "profit_maximization": "Profit / Arbitrage",
            "battery_lifetime": "Battery Lifetime Protection",
            "islanding_emergency": "Islanding Emergency",
            "negative_price": "Negative Price Arbitrage",
            "zero_export": "Zero Export Compliance",
            "carbon_avoidance": "Carbon Avoidance",
            "vpp_tracking": "VPP Frequency Tracking",
            "reactive_power": "Reactive Power Control",
            "export_limit": "Export Limit Compliance",
            "anti_arbitrage": "Anti-Arbitrage Compliance",
            "power_quality": "Power Quality Protection",
        }
        return labels.get(mode, mode.replace("_", " ").title())

    @staticmethod
    def _secondary_focus_label(value: Any) -> str | None:
        labels = {
            "reduce_evening_peak": "Reduce evening peak",
            "protect_battery_health": "Protect battery health",
            "minimize_grid_export": "Minimize grid export",
        }
        text = str(value or "").strip()
        return labels.get(text, text or None)

    @classmethod
    def _control_window(
        cls,
        strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> dict[str, Any]:
        raw = (
            strategy.get("control_window")
            if isinstance(strategy.get("control_window"), dict)
            else confirmed_intent.get("control_window")
            if isinstance(confirmed_intent.get("control_window"), dict)
            else page_form_state.get("control_window")
            if isinstance(page_form_state.get("control_window"), dict)
            else {}
        )
        days = raw.get("days") if isinstance(raw, dict) else None
        normalized_days = cls._normalize_days(days)
        return {
            "start": str(raw.get("start") or "00:00")[:5],
            "end": str(raw.get("end") or "23:59")[:5],
            "days": normalized_days or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        }

    @classmethod
    def _reserve_soc_windows(
        cls,
        strategy: dict[str, Any],
        confirmed_intent: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> list[dict[str, Any]]:
        fallback_days = cls._control_window(strategy, confirmed_intent, page_form_state).get("days")
        for source in (strategy, confirmed_intent, page_form_state):
            if not isinstance(source, dict):
                continue
            windows = cls._normalize_reserve_soc_windows(source.get("reserve_soc_windows"), fallback_days=fallback_days)
            if windows:
                return windows
        return []

    @classmethod
    def _normalize_reserve_soc_windows(
        cls,
        windows: Any,
        fallback_days: Any = None,
    ) -> list[dict[str, Any]]:
        if not isinstance(windows, list):
            return []
        normalized: list[dict[str, Any]] = []
        for window in windows:
            if not isinstance(window, dict):
                continue
            soc_min_pct = cls._float_or_none(
                window.get("soc_min_pct")
                if window.get("soc_min_pct") is not None
                else window.get("soc_min")
                if window.get("soc_min") is not None
                else window.get("soc")
            )
            if soc_min_pct is None:
                continue
            if 0 <= soc_min_pct <= 1:
                soc_min_pct *= 100.0
            start = str(window.get("start") or "00:00")[:5]
            end = str(window.get("end") or "23:59")[:5]
            if time_to_minutes(start) is None:
                start = "00:00"
            if time_to_minutes(end) is None:
                end = "23:59"
            days = cls._normalize_days(window.get("days")) or cls._normalize_days(fallback_days)
            clean = {
                "start": start,
                "end": end,
                "soc_min_pct": round(max(0.0, min(100.0, soc_min_pct)), 6),
            }
            if days:
                clean["days"] = days
            normalized.append(clean)
        return normalized

    @staticmethod
    def _normalize_days(days: Any) -> list[str]:
        if not isinstance(days, list):
            return []
        valid = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}
        normalized = [str(day).strip().lower() for day in days if str(day).strip().lower() in valid]
        return list(dict.fromkeys(normalized))

    @staticmethod
    def _first_time_slot(page_form_state: dict[str, Any]) -> dict[str, Any]:
        slots = page_form_state.get("time_slots")
        if isinstance(slots, list):
            for slot in slots:
                if isinstance(slot, dict):
                    return dict(slot)
        return {}

    @classmethod
    def _target_power_for_target(
        cls,
        control_target: str,
        strategy: dict[str, Any],
        page_form_state: dict[str, Any],
        slot: dict[str, Any],
    ) -> float:
        value = (
            strategy.get("global_target_power_kw")
            if control_target == str(strategy.get("global_power_control_target"))
            else None
        )
        if value is None:
            value = slot.get("target_power_kw", slot.get("targetPowerKw"))
        if value is None and control_target == "Sell-to-Grid Power":
            value = cls._first_number(
                strategy.get("grid_export_cap_kw"),
                page_form_state.get("grid_export_cap_kw"),
                page_form_state.get("global_target_power_kw"),
            )
        if value is None:
            value = cls._first_number(
                strategy.get("grid_import_cap_kw"),
                page_form_state.get("grid_import_cap_kw"),
                page_form_state.get("global_target_power_kw"),
            )
        return cls._first_number(value, 0)

    @classmethod
    def _soc_limit_pct(
        cls,
        strategy: dict[str, Any],
        slot: dict[str, Any],
        page_form_state: dict[str, Any],
    ) -> float:
        return cls._pct_value(
            cls._first_number(
                slot.get("soc_limit_pct"),
                slot.get("socLimitPct"),
                strategy.get("target_terminal_soc"),
                page_form_state.get("target_terminal_soc"),
                90,
            )
        )

    @staticmethod
    def _pct_value(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        if 0 <= number <= 1:
            number *= 100.0
        return round(max(0.0, min(100.0, number)), 6)

    @staticmethod
    def _pct_to_ratio(value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return round(number / 100.0 if number > 1 else number, 6)

    @staticmethod
    def _first_number(*values: Any) -> float:
        for value in values:
            if value in (None, ""):
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                return round(number, 6)
        return 0.0

    @staticmethod
    def _bool_from_value(value: Any, default: bool = False) -> bool:
        if value is None or value == "":
            return default
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"true", "yes", "1", "on"}:
            return True
        if text in {"false", "no", "0", "off"}:
            return False
        return default

    @classmethod
    def _debug_config_from_state(cls, confirmed_intent: dict[str, Any], page_form_state: dict[str, Any]) -> dict[str, Any]:
        debug_mode = page_form_state.get("debug_mode") if isinstance(page_form_state.get("debug_mode"), dict) else {}
        intent_debug = confirmed_intent.get("debug_mode") if isinstance(confirmed_intent.get("debug_mode"), dict) else {}
        operation = str(
            confirmed_intent.get("debug_operation")
            or intent_debug.get("operation")
            or page_form_state.get("debug_operation")
            or debug_mode.get("operation")
            or "run"
        ).strip().lower()
        if operation not in {"run", "stop"}:
            operation = "run"
        return {
            "operation": operation,
            "phase_a_power_kw": cls._first_number(
                confirmed_intent.get("phase_a_power_kw"),
                intent_debug.get("phase_a_power_kw"),
                page_form_state.get("phase_a_power_kw"),
                debug_mode.get("phase_a_power_kw"),
                30,
            ),
            "phase_b_power_kw": cls._first_number(
                confirmed_intent.get("phase_b_power_kw"),
                intent_debug.get("phase_b_power_kw"),
                page_form_state.get("phase_b_power_kw"),
                debug_mode.get("phase_b_power_kw"),
                30,
            ),
            "phase_c_power_kw": cls._first_number(
                confirmed_intent.get("phase_c_power_kw"),
                intent_debug.get("phase_c_power_kw"),
                page_form_state.get("phase_c_power_kw"),
                debug_mode.get("phase_c_power_kw"),
                30,
            ),
        }

    @staticmethod
    def _sanitize_review_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
        allowed_keys = {
            "mode": {
                "optimization_mode",
                "secondary_focus",
                "grid_export_cap_kw",
                "reserve_minimum_pct",
                "maximum_discharge_pct",
            },
            "global_target": {"global_power_control_target", "global_target_power_kw"},
            "time_slot": {
                "days",
                "start",
                "end",
                "operation",
                "allow_grid_charging",
                "max_power_kw",
                "control_target",
                "target_power_kw",
                "soc_limit_pct",
            },
            "reserve_soc": {"days", "start", "end", "soc_min_pct"},
            "debug_mode": {"operation", "phase_a_power_kw", "phase_b_power_kw", "phase_c_power_kw"},
        }
        sanitized = []
        for card in cards:
            card_type = str(card.get("type") or "")
            config = card.get("config") if isinstance(card.get("config"), dict) else {}
            keys = allowed_keys.get(card_type, set())
            clean_config = {key: value for key, value in config.items() if key in keys and value is not None}
            if card_type in {"time_slot", "reserve_soc"}:
                original_start = clean_config.get("start")
                original_end = clean_config.get("end")
                clean_config = ProposalService._normalize_time_slot_config(clean_config, config)
            clean_card = {
                key: value
                for key, value in card.items()
                if key
                in {
                    "id",
                    "type",
                    "title",
                    "reason",
                    "group_id",
                    "group_mode",
                    "group_title",
                    "forecast_basis",
                    "expected_effect",
                    "requires_debug_confirmation",
                }
                and value is not None
            }
            if card_type in {"time_slot", "reserve_soc"}:
                for field in ("reason", "forecast_basis", "expected_effect"):
                    clean_card[field] = normalize_time_references(
                        clean_card.get(field),
                        original_start,
                        original_end,
                        clean_config.get("end"),
                    )
            clean_card["config"] = clean_config
            sanitized.append(clean_card)
        return ProposalService._remove_conflicting_review_cards(sanitized)

    @staticmethod
    def _remove_conflicting_review_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        for index, card in enumerate(cards):
            if str(card.get("type") or "") != "time_slot":
                continue
            config = card.get("config") if isinstance(card.get("config"), dict) else {}
            if ProposalService._review_card_slot_ranges(config):
                candidates.append({"index": index, "card": card, "priority": ProposalService._review_card_priority(card, index)})

        if not candidates:
            return ProposalService._sort_review_cards_for_timeline(cards)

        accepted: list[dict[str, Any]] = []
        for candidate in sorted(candidates, key=lambda item: item["priority"], reverse=True):
            if any(ProposalService._review_cards_overlap(candidate["card"], item["card"]) for item in accepted):
                continue
            accepted.append(candidate)

        accepted_time_indexes = {item["index"] for item in accepted}
        original_time_group_ids = {
            str(item["card"].get("group_id") or "")
            for item in candidates
            if str(item["card"].get("group_mode") or "") not in {"", "debug"}
        }
        kept_time_group_ids = {
            str(item["card"].get("group_id") or "")
            for item in accepted
            if str(item["card"].get("group_mode") or "") not in {"", "debug"}
        }

        filtered: list[dict[str, Any]] = []
        for index, card in enumerate(cards):
            card_type = str(card.get("type") or "")
            group_id = str(card.get("group_id") or "")
            group_mode = str(card.get("group_mode") or "")
            if card_type == "time_slot":
                if index in accepted_time_indexes:
                    filtered.append(card)
                continue
            if group_mode and group_mode != "debug" and group_id in original_time_group_ids and group_id not in kept_time_group_ids:
                continue
            filtered.append(card)
        return ProposalService._sort_review_cards_for_timeline(filtered)

    @staticmethod
    def _sort_review_cards_for_timeline(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
        group_order: dict[str, int] = {}
        group_first_time: dict[str, int] = {}
        for index, card in enumerate(cards):
            group_key = ProposalService._review_card_group_key(card, index)
            group_order.setdefault(group_key, len(group_order))
            if str(card.get("type") or "") in {"time_slot", "reserve_soc"}:
                order = ProposalService._review_card_time_order(card)
                if order is not None:
                    group_first_time[group_key] = min(group_first_time.get(group_key, order), order)

        def sort_key(item: tuple[int, dict[str, Any]]) -> tuple[int, int, int, int, int]:
            index, card = item
            group_key = ProposalService._review_card_group_key(card, index)
            type_order = {"mode": 0, "global_target": 1, "debug_mode": 1, "reserve_soc": 2, "time_slot": 3}.get(str(card.get("type") or ""), 9)
            card_time = ProposalService._review_card_time_order(card)
            if card_time is not None:
                return (
                    card_time,
                    1,
                    group_order.get(group_key, index),
                    type_order,
                    index,
                )
            group_time = group_first_time.get(group_key)
            if group_time is not None:
                return (
                    group_time,
                    0,
                    group_order.get(group_key, index),
                    type_order,
                    index,
                )
            return (
                10_000_000 + group_order.get(group_key, index),
                2,
                group_order.get(group_key, index),
                type_order,
                index,
            )

        return [card for _, card in sorted(enumerate(cards), key=sort_key)]

    @staticmethod
    def _review_card_group_key(card: dict[str, Any], index: int) -> str:
        return str(card.get("group_id") or card.get("group_mode") or "default-review-group")

    @staticmethod
    def _review_card_time_order(card: dict[str, Any]) -> int | None:
        if str(card.get("type") or "") not in {"time_slot", "reserve_soc"}:
            return None
        ranges = ProposalService._review_card_slot_ranges(card.get("config") if isinstance(card.get("config"), dict) else {})
        return min((start for start, _ in ranges), default=None)

    @staticmethod
    def _review_card_priority(card: dict[str, Any], index: int) -> tuple[float, int, int, int]:
        config = card.get("config") if isinstance(card.get("config"), dict) else {}
        text = " ".join(
            str(card.get(field) or "")
            for field in ("forecast_basis", "expected_effect", "reason")
        )
        score_match = re.search(r"\bscore\s+([0-9]+(?:\.[0-9]+)?)", text, flags=re.IGNORECASE)
        score = float(score_match.group(1)) if score_match else 0.0
        operation = str(config.get("operation") or "").strip().lower()
        operation_priority = 2 if operation == "discharge" else 1 if operation in {"", "charge", "active"} else 0
        mode = ProposalService._page_strategy_mode(card.get("group_mode"))
        mode_priority = 2 if mode == "peak_shaving" else 1 if mode == "balanced" else 0
        return (score, operation_priority, mode_priority, -index)

    @staticmethod
    def _review_cards_overlap(left: dict[str, Any], right: dict[str, Any]) -> bool:
        left_config = left.get("config") if isinstance(left.get("config"), dict) else {}
        right_config = right.get("config") if isinstance(right.get("config"), dict) else {}
        return any(
            left_start < right_end and right_start < left_end
            for left_start, left_end in ProposalService._review_card_slot_ranges(left_config)
            for right_start, right_end in ProposalService._review_card_slot_ranges(right_config)
        )

    @staticmethod
    def _review_card_slot_ranges(config: dict[str, Any]) -> list[tuple[int, int]]:
        start = time_to_minutes(config.get("start"))
        end = time_to_minutes(config.get("end"))
        if start is None or end is None:
            return []
        if start == end:
            end = start + 15
        ranges: list[tuple[int, int]] = []
        for day in ProposalService._normalize_days(config.get("days")) or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]:
            day_index = ProposalService._day_index(day)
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
    def _day_index(day: str) -> int | None:
        return {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}.get(str(day).strip().lower())

    @staticmethod
    def _normalize_time_slot_config(config: dict[str, Any], source: dict[str, Any] | None = None) -> dict[str, Any]:
        return normalize_time_slot_config(config, source)

    @staticmethod
    def _time_to_minutes(value: Any) -> int:
        return time_to_minutes(value) or 0

    @staticmethod
    def _format_minutes(value: int) -> str:
        return format_minutes(value)

    @staticmethod
    def _mode_card_reason(mode: str, impact: ImpactMetrics, language: str) -> str:
        if is_chinese(language):
            if mode == "balanced":
                return "对话目标选择了自发自用方向，因此该卡片会使用页面的全局功率目标和启用的时间段控件。"
            if mode == "debug":
                return "对话目标选择了 Debug Mode，因此该卡片只保留手动 Run/Stop 和三相功率控制。"
            if impact.peak_reduction_kw is not None:
                mode_label = ProposalService._page_mode_label(mode) if mode else "优化"
                return f"MPC 试算发现约 {round(float(impact.peak_reduction_kw), 2)} kW 的峰值变化，因此需要审核{mode_label}页面模式。"
            mode_label = ProposalService._page_mode_label(mode) if mode else "削峰填谷"
            return f"对话目标选择了{mode_label}方向，因此该卡片会使用页面的对应控件。"
        if mode == "balanced":
            return "The conversation selected Maximise Self-consumption, so the card uses the page's global power target plus active time-slot controls."
        if mode == "debug":
            return "The conversation selected Debug Mode, so the card limits the proposal to manual Run/Stop and phase power controls."
        if impact.peak_reduction_kw is not None:
            mode_label = ProposalService._page_mode_label(mode) if mode else "Peak shaving"
            return f"MPC trial found about {round(float(impact.peak_reduction_kw), 2)} kW peak movement, so {mode_label} is the page mode to review."
        mode_label = ProposalService._page_mode_label(mode) if mode else "Peak shaving"
        return f"The conversation selected {mode_label}, so the card uses the page's corresponding controls."

    @staticmethod
    def _slot_card_reason(mode: str, slot: dict[str, Any], impact: ImpactMetrics, language: str) -> str:
        start = slot.get("start") or "00:00"
        end = slot.get("end") or "23:59"
        if is_chinese(language):
            if mode == "balanced":
                return f"该启用时间段把自发自用控制限制在 {start}-{end}；是否允许电网充电和 SoC 限制与页面控件保持一致。"
            target = slot.get("target_power_kw")
            target_text = f"，目标功率为 {target} kW" if target is not None else ""
            return f"该时间段把调度集中在 {start}-{end}{target_text}；充放电动作、最大功率和 SoC 限制与页面控件保持一致。"
        if mode == "balanced":
            return f"This active slot limits self-consumption behavior to {start}-{end}; grid charging and SOC limit match the page controls."
        target = slot.get("target_power_kw")
        target_text = f" with target power {target} kW" if target is not None else ""
        return f"This slot focuses dispatch on {start}-{end}{target_text}; operation, max power and SOC limit match the page controls."

    @staticmethod
    def _localized_expected_effect(text: str, language: str) -> str:
        if not is_chinese(language) or not text:
            return text
        return ProposalService._localized_review_text(text, language)

    @staticmethod
    def _localized_review_text(text: str, language: str) -> str:
        if not is_chinese(language) or not text:
            return text
        exact = {
            "Selected by strategy scoring from load, tariff, SOC, and MPC charge/discharge signals.": "该配置由策略评分选出，评分依据包括负荷、电价、SoC 和 MPC 充放电信号。",
            "Selected by strategy scoring from PV surplus, grid export, SOC, and MPC charging signals.": "该配置由策略评分选出，评分依据包括 PV 富余、上网功率、SoC 和 MPC 充电信号。",
            "Approval switches the page to this mode before applying the reviewed controls.": "确认后会先切换到该页面模式，再应用已审核的控制参数。",
            "All self-consumption slots will use this single page-level power target.": "所有自发自用时间段都会使用这个页面级功率目标。",
            "Run/Stop and Phase A/B/C power values are written to Debug Mode only.": "Run/Stop 和 A/B/C 三相功率值只会写入 Debug Mode。",
            "Apply manual Run/Stop and Phase A/B/C power settings only.": "仅应用手动 Run/Stop 和 A/B/C 三相功率设置。",
            "Discharge in this window to reduce forecast import peaks while respecting the SOC limit.": "在该窗口放电以降低预测购电峰值，同时遵守 SOC 限制。",
            "Charge before the peak window so the battery has usable energy for peak shaving.": "在峰值窗口前充电，为后续削峰保留可用电量。",
            "Use forecast high-import windows and MPC discharge tendency to reduce peak demand.": "利用预测高购电窗口和 MPC 放电趋势降低峰值需求。",
            "Keep self-consumption active in this window and limit grid charging according to the page control.": "在该窗口启用自发自用控制，并按页面设置限制电网充电。",
            "Use forecast PV surplus windows to improve local energy consumption before export.": "利用预测 PV 富余窗口提升本地消纳，减少直接上网。",
            "Apply manual Run/Stop and phase power settings only for commissioning or debugging.": "仅应用用于调试或投运测试的手动 Run/Stop 和相功率设置。",
            "Charge in this high-value preparation window so later discharge or reserve needs have enough energy.": "在该高价值准备窗口充电，为后续放电或备用需求保留足够电量。",
            "Enable self-consumption controls in this PV or MPC-charge window to reduce export or later grid purchase.": "在该 PV 或 MPC 充电窗口启用自发自用控制，以减少上网或后续购电。",
            "Discharge in this peak/high-value window to reduce grid import, demand exposure, or high-price purchase.": "在该峰值或高价值窗口放电，以减少购电、需量暴露或高价购电。",
        }
        return exact.get(text, text)

    def _forecast_chart_data_for_proposal(
        self,
        site_id: str,
        payload: dict[str, Any],
        confirmed_intent: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            horizon_minutes = self._int_or_none(payload.get("horizon_minutes") or confirmed_intent.get("horizon_minutes")) or 24 * 60
            horizon_hours = max(1, math.ceil(horizon_minutes / 60))
            forecast = self.forecast(
                site_id,
                horizon_hours=horizon_hours,
                horizon_minutes=horizon_minutes,
                horizon_end_time=payload.get("horizon_end_time") or confirmed_intent.get("horizon_end_time"),
                horizon_source=str(payload.get("horizon_source") or confirmed_intent.get("horizon_source") or "default"),
                timezone=str(payload.get("timezone") or "Asia/Shanghai"),
                force_refresh=bool(payload.get("force_refresh", False)),
            )
        except Exception:
            return {}
        forecast_package = forecast.forecast if isinstance(forecast.forecast, dict) else {}
        records = forecast_package.get("records") if isinstance(forecast_package.get("records"), list) else []
        audit_context = forecast_package.get("audit_context") if isinstance(forecast_package.get("audit_context"), dict) else {}
        source_currency = forecast_package.get("currency") or audit_context.get("currency")
        try:
            currency = require_eur_currency(source_currency, context="forecast chart data")
            price_unit = require_eur_price_unit(
                forecast_package.get("price_unit") or audit_context.get("price_unit") or DISPLAY_PRICE_UNIT,
                context="forecast chart data",
            )
        except ValueError:
            return {}
        soc_reference = self._float_or_none(audit_context.get("current_soc") or audit_context.get("soc"))
        series = []
        for record in records:
            if not isinstance(record, dict):
                continue
            load = self._float_or_none(record.get("load_forecast_kw") if record.get("load_forecast_kw") is not None else record.get("load_kw")) or 0.0
            pv = self._float_or_none(record.get("pv_forecast_kw") if record.get("pv_forecast_kw") is not None else record.get("pv_kw")) or 0.0
            series.append(
                {
                    "time": record.get("time"),
                    "load_kw": load,
                    "pv_kw": pv,
                    "baseline_import_kw": round(max(load - pv, 0.0), 6),
                    "after_import_kw": None,
                    "soc": self._float_or_none(record.get("soc")) or soc_reference,
                    "price_buy": self._display_money_value(record.get("price_buy"), source_currency),
                    "price_sell": self._display_money_value(record.get("price_sell"), source_currency),
                    "confidence": record.get("confidence") if isinstance(record.get("confidence"), dict) else {},
                    "sources": record.get("sources") if isinstance(record.get("sources"), dict) else {},
                    "methods": record.get("methods") if isinstance(record.get("methods"), dict) else {},
                    "is_predicted": record.get("is_predicted") if isinstance(record.get("is_predicted"), dict) else {},
                }
            )
        return {
            "horizon_hours": forecast.horizon_hours,
            "horizon_minutes": forecast.horizon_minutes,
            "horizon_end_time": forecast.horizon_end_time,
            "horizon_source": forecast.horizon_source,
            "generated_at": forecast.generated_at,
            "currency": currency,
            "cost_unit": currency,
            "price_unit": price_unit,
            "source_currency": currency,
            "resolution_seconds": forecast.resolution_seconds or 900,
            "grid_import_cap_kw": None,
            "soc_reference": soc_reference,
            "weather_summary": ProposalService._english_weather_summary(forecast.weather_summary)
            if isinstance(forecast.weather_summary, dict)
            else None,
            "weather_series": [item for item in forecast.weather_series if isinstance(item, dict)]
            if isinstance(forecast.weather_series, list)
            else [],
            "source_versions": forecast_package.get("source_versions") if isinstance(forecast_package.get("source_versions"), dict) else {},
            "series": series,
        }

    @staticmethod
    def _apply_terminal_soc_recommendation(
        proposed_strategy: dict[str, Any],
        impact: ImpactMetrics,
        field_sources: dict[str, str],
    ) -> None:
        terminal_soc = impact.terminal_soc
        if terminal_soc is None:
            return
        try:
            value = float(terminal_soc)
        except (TypeError, ValueError):
            return
        if not math.isfinite(value) or not 0 <= value <= 1:
            return
        recommended = round(value, 6)
        proposed_strategy["target_terminal_soc"] = recommended
        proposed_strategy["target_terminal_soc_recommendation"] = {
            "value": recommended,
            "source": "mpc_terminal_soc",
            "editable": True,
        }
        field_sources["target_terminal_soc"] = "mpc_terminal_soc_recommendation"

    @staticmethod
    def _build_changes(current: dict[str, Any], proposed: dict[str, Any], language: str = "en-US") -> list[ProposedChange]:
        labels = (
            {
                "mode": "优化目标",
                "secondary_focus": "辅助关注点",
                "grid_import_cap_kw": "购电功率上限",
                "grid_export_cap_kw": "上网功率上限",
                "reserve_minimum_pct": "最低备用电量",
                "maximum_discharge_pct": "最大可放电比例",
                "target_terminal_soc": "目标终止 SoC",
                "control_window": "控制窗口",
            }
            if is_chinese(language)
            else {
                "mode": "Optimization mode",
                "secondary_focus": "Secondary focus",
                "grid_import_cap_kw": "Grid import cap",
                "grid_export_cap_kw": "Grid export cap",
                "reserve_minimum_pct": "Reserve minimum",
                "maximum_discharge_pct": "Maximum discharge",
                "target_terminal_soc": "Target terminal SoC",
                "control_window": "Control window",
            }
        )
        changes: list[ProposedChange] = []
        for field, label in labels.items():
            proposed_value = proposed.get(field)
            current_value = current.get(field)
            if not ProposalService._values_equal(field, current_value, proposed_value):
                changes.append(
                    ProposedChange(
                        field=field,
                        current_value=current_value,
                        proposed_value=proposed_value,
                        source="mpc_config",
                        reason=(
                            f"{label} 已按确认目标和 MPC 约束校验结果调整。"
                            if is_chinese(language)
                            else f"{label} is aligned with the confirmed intent and validated MPC constraints."
                        ),
                    )
                )
        return changes

    @staticmethod
    def _values_equal(field: str, current_value: Any, proposed_value: Any) -> bool:
        if current_value == proposed_value:
            return True
        if current_value in (None, "") and proposed_value in (None, ""):
            return True
        if field == "target_terminal_soc":
            current_number = ProposalService._float_or_none(current_value)
            proposed_number = ProposalService._float_or_none(proposed_value)
            if current_number is not None and proposed_number is not None:
                if current_number > 1:
                    current_number /= 100.0
                if proposed_number > 1:
                    proposed_number /= 100.0
                return abs(current_number - proposed_number) < 1e-6
        if field == "control_window":
            return ProposalService._normalize_window_for_compare(current_value) == ProposalService._normalize_window_for_compare(proposed_value)
        current_number = ProposalService._float_or_none(current_value)
        proposed_number = ProposalService._float_or_none(proposed_value)
        if current_number is not None and proposed_number is not None:
            return abs(current_number - proposed_number) < 1e-6
        return False

    @staticmethod
    def _normalize_window_for_compare(value: Any) -> dict[str, Any] | None:
        if not isinstance(value, dict):
            return None
        days = value.get("days")
        return {
            "start": value.get("start") or "",
            "end": value.get("end") or "",
            "days": [str(day).lower() for day in days] if isinstance(days, list) else [],
        }

    @staticmethod
    def _secondary_focus(intent: dict[str, Any], strategy: dict[str, Any]) -> str:
        explicit = intent.get("secondary_focus")
        if explicit:
            return str(explicit)
        battery = str(intent.get("battery_preference") or "")
        mode = str(strategy.get("mode") or intent.get("mode") or "")
        if battery == "conservative" or mode == "lifetime":
            return "protect_battery_health"
        if mode == "profit":
            return "minimize_grid_export"
        if mode == "peak_shaving":
            return "reduce_evening_peak"
        return "reduce_evening_peak"

    @staticmethod
    def _site_demand_charge_rate(site_id: str) -> float | None:
        tariff_path = Path(__file__).resolve().parents[1] / "forecast_service" / "config" / "tariffs" / f"{site_id}.json"
        if not tariff_path.exists():
            return None
        try:
            payload = json.loads(tariff_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        demand_rate = ProposalService._positive_float_or_none(payload.get("demand_charge_rate"))
        if demand_rate is None:
            return None
        try:
            require_eur_currency(payload.get("currency"), context=f"tariff demand charge {tariff_path.name}")
        except ValueError:
            return None
        return round(float(demand_rate), 6)

    @staticmethod
    def _impact_metrics(
        input_payload: dict[str, Any],
        output_payload: dict[str, Any],
        config: dict[str, Any],
        demand_charge_rate: float | None = None,
    ) -> ImpactMetrics:
        input_records = input_payload.get("records") if isinstance(input_payload.get("records"), list) else []
        output_records = output_payload.get("records") if isinstance(output_payload.get("records"), list) else []
        if not input_records or not output_records:
            return ImpactMetrics()

        dt_hours = ProposalService._dt_hours(input_records)
        baseline_grid = []
        baseline_energy_cost = 0.0
        for record in input_records[: len(output_records)]:
            load = float(record.get("load_kw", 0))
            pv = float(record.get("pv_kw", 0))
            price_buy = float(record.get("price_buy", 0))
            price_sell = float(record.get("price_sell", 0))
            net = load - pv
            buy = max(net, 0)
            sell = max(-net, 0)
            baseline_grid.append(buy)
            baseline_energy_cost += dt_hours * (price_buy * buy - price_sell * sell)
        baseline_peak = max(baseline_grid) if baseline_grid else None

        mpc_peak = max(float(record.get("P_buy_kw", 0)) for record in output_records)
        last_output = output_records[-1] if output_records else {}
        raw_mpc_demand_cost = ProposalService._float_or_none(last_output.get("demand_cost"))
        output_demand_rate = (
            raw_mpc_demand_cost / mpc_peak if raw_mpc_demand_cost is not None and mpc_peak > 1e-9 else None
        )
        demand_rate = (
            demand_charge_rate
            if demand_charge_rate is not None and demand_charge_rate > 0
            else output_demand_rate
            if output_demand_rate is not None and output_demand_rate > 0
            else 10.0
        )
        horizon_days = max(dt_hours * min(len(input_records), len(output_records)) / 24.0, 0.0)
        demand_proration_days = horizon_days if horizon_days > 0 else dt_hours / 24.0
        demand_proration = demand_proration_days / ProposalService.DEMAND_CHARGE_BILLING_DAYS
        baseline_demand_cost = (demand_rate * baseline_peak * demand_proration) if baseline_peak is not None else 0.0
        mpc_demand_cost = demand_rate * mpc_peak * demand_proration
        demand_savings_monthly = (demand_rate * (baseline_peak - mpc_peak)) if baseline_peak is not None else None
        demand_savings = demand_savings_monthly * demand_proration if demand_savings_monthly is not None else None

        mpc_energy_cost = ProposalService._float_or_none(last_output.get("energy_cost"))
        mpc_degradation_cost = ProposalService._float_or_none(last_output.get("degradation_cost")) or 0.0
        mpc_pv_curtail_cost = ProposalService._float_or_none(last_output.get("pv_curtail_cost")) or 0.0
        if mpc_energy_cost is None:
            total_values = [
                record.get("total_actual_cost")
                for record in output_records
                if record.get("total_actual_cost") is not None
            ]
            raw_total = float(total_values[-1]) if total_values else None
            mpc_total = raw_total - (raw_mpc_demand_cost or 0.0) + mpc_demand_cost if raw_total is not None else None
        else:
            mpc_total = mpc_energy_cost + mpc_degradation_cost + mpc_pv_curtail_cost + mpc_demand_cost
        baseline_total = baseline_energy_cost + baseline_demand_cost
        energy_savings = baseline_energy_cost - mpc_energy_cost if mpc_energy_cost is not None else None
        soc_values = [float(record.get("SOC", 0)) for record in output_records if record.get("SOC") is not None]
        soc_next_values = [
            float(record.get("SOC_next", 0)) for record in output_records if record.get("SOC_next") is not None
        ]
        terminal_soc = soc_next_values[-1] if soc_next_values else config.get("target_terminal_soc")
        min_soc = min([*soc_values, *soc_next_values]) if soc_values or soc_next_values else None
        reduction = baseline_peak - mpc_peak if baseline_peak is not None else None
        reduction_pct = (reduction / baseline_peak * 100) if baseline_peak and reduction is not None else None

        return ImpactMetrics(
            baseline_peak_kw=round(baseline_peak, 6) if baseline_peak is not None else None,
            mpc_peak_kw=round(mpc_peak, 6),
            peak_reduction_kw=round(reduction, 6) if reduction is not None else None,
            peak_reduction_pct=round(reduction_pct, 4) if reduction_pct is not None else None,
            baseline_energy_cost=round(baseline_energy_cost, 6),
            mpc_energy_cost=round(mpc_energy_cost, 6) if mpc_energy_cost is not None else None,
            energy_savings=round(energy_savings, 6) if energy_savings is not None else None,
            baseline_demand_cost_prorated=round(baseline_demand_cost, 6),
            mpc_demand_cost_prorated=round(mpc_demand_cost, 6),
            demand_savings=round(demand_savings, 6) if demand_savings is not None else None,
            demand_savings_monthly_equivalent=round(demand_savings_monthly, 6)
            if demand_savings_monthly is not None
            else None,
            demand_charge_rate_per_kw_month=round(demand_rate, 6),
            demand_charge_proration_days=round(demand_proration_days, 6),
            mpc_degradation_cost=round(mpc_degradation_cost, 6),
            baseline_total_cost=round(baseline_total, 6),
            mpc_total_cost=round(mpc_total, 6) if mpc_total is not None else None,
            estimated_savings=round(baseline_total - mpc_total, 6) if mpc_total is not None else None,
            min_soc=round(min_soc, 6) if min_soc is not None else None,
            terminal_soc=round(float(terminal_soc), 6) if terminal_soc is not None else None,
        )

    @staticmethod
    def _hourly_summary(input_payload: dict[str, Any], output_payload: dict[str, Any]) -> list[dict[str, Any]]:
        """Build lightweight hourly MPC summary (24 rows instead of 2851)."""
        from statistics import mean
        in_recs = input_payload.get("records") if isinstance(input_payload.get("records"), list) else []
        out_recs = output_payload.get("records") if isinstance(output_payload.get("records"), list) else []
        n = min(len(in_recs), len(out_recs))
        hourly: dict[int, dict[str, list[float]]] = {}
        for i in range(n):
            ts = in_recs[i].get("time", "")
            try: h = int(str(ts)[11:13])
            except (ValueError, IndexError): h = i // 120
            hourly.setdefault(h, {"soc":[],"ch":[],"dis":[],"buy":[],"sell":[],"price":[],"pv":[],"load":[]})
            out = out_recs[i] if i < len(out_recs) else {}
            hourly[h]["soc"].append(float(out.get("SOC", 0)))
            hourly[h]["ch"].append(float(out.get("P_ch_kw", 0)))
            hourly[h]["dis"].append(float(out.get("P_dis_kw", 0)))
            hourly[h]["buy"].append(float(out.get("P_buy_kw", 0)))
            hourly[h]["sell"].append(float(out.get("P_sell_kw", 0)))
            hourly[h]["price"].append(float(in_recs[i].get("price_buy", 0)))
            hourly[h]["pv"].append(float(in_recs[i].get("pv_kw", 0)))
            hourly[h]["load"].append(float(in_recs[i].get("load_kw", 0)))
        def _note(h: int, v: dict) -> str:
            ch, dis, buy, sell, pv, load, soc, price = (
                mean(v["ch"]), mean(v["dis"]), mean(v["buy"]), mean(v["sell"]),
                mean(v["pv"]), mean(v["load"]), mean(v["soc"]), mean(v["price"]),
            )
            if dis > 15 and price > 0.18: return "⚡放电(高价{:.2f})".format(price)
            if dis > 15: return "⚡放电"
            if ch > 15 and pv > load * 0.5: return "☀️PV充电"
            if ch > 15 and buy > 10: return "🔋电网充电"
            if ch > 15: return "🔋充电"
            if sell > pv * 0.3 and pv > 10: return "☀️余量售电"
            if buy > 50 and load > 50: return "电网供负荷"
            if soc < 0.22: return "🔒触底"
            if soc > 0.88: return "接近满电"
            if pv > 10 and ch < 2 and dis < 2: return "PV自用"
            return ""
        return [
            {
                "hour": h, "soc": round(mean(v["soc"]), 4),
                "ch_kw": round(mean(v["ch"]), 1), "dis_kw": round(mean(v["dis"]), 1),
                "buy_kw": round(mean(v["buy"]), 1), "sell_kw": round(mean(v["sell"]), 1),
                "price": round(mean(v["price"]), 4),
                "pv_kw": round(mean(v["pv"]), 1), "load_kw": round(mean(v["load"]), 1),
                "note": _note(h, v),
            }
            for h, v in sorted(hourly.items())
        ]

    @staticmethod
    def _chart_data(
        input_payload: dict[str, Any],
        output_payload: dict[str, Any],
        config: dict[str, Any],
        horizon_hours: int,
        horizon_minutes: int,
        horizon_end_time: str | None,
        horizon_source: str,
        generated_at: str | None,
        currency: str = DISPLAY_CURRENCY,
        manifest_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        input_records = input_payload.get("records") if isinstance(input_payload.get("records"), list) else []
        output_records = output_payload.get("records") if isinstance(output_payload.get("records"), list) else []
        metadata_by_time = ProposalService._forecast_record_metadata_by_time(manifest_payload)
        weather_summary, weather_series = ProposalService._forecast_weather_context(manifest_payload)
        points: list[dict[str, Any]] = []
        for index, record in enumerate(input_records):
            load = ProposalService._float_or_none(record.get("load_kw"))
            pv = ProposalService._float_or_none(record.get("pv_kw"))
            baseline_import = max((load or 0.0) - (pv or 0.0), 0.0)

            output_record = output_records[index] if index < len(output_records) else {}
            after_import = ProposalService._float_or_none(output_record.get("P_buy_kw"))
            grid_export = ProposalService._float_or_none(output_record.get("P_sell_kw"))
            grid_net = ProposalService._float_or_none(output_record.get("P_grid_kw"))
            charge = ProposalService._float_or_none(output_record.get("P_ch_kw"))
            discharge = ProposalService._float_or_none(output_record.get("P_dis_kw"))
            step_cost = ProposalService._float_or_none(output_record.get("step_energy_cost"))
            if step_cost is None:
                step_cost = ProposalService._float_or_none(output_record.get("step_net_grid_energy_cost"))
            if step_cost is None:
                step_cost = ProposalService._float_or_none(output_record.get("cost"))
            soc = ProposalService._float_or_none(
                output_record.get("SOC") if output_record.get("SOC") is not None else output_record.get("SOC_next")
            )
            record_metadata = metadata_by_time.get(str(record.get("time") or ""), {})

            points.append(
                {
                    "time": record.get("time"),
                    "load_kw": load,
                    "pv_kw": pv,
                    "baseline_import_kw": round(baseline_import, 6),
                    "after_import_kw": after_import,
                    "grid_export_kw": grid_export,
                    "grid_net_kw": grid_net,
                    "charge_kw": charge,
                    "discharge_kw": discharge,
                    "net_battery_kw": round((charge or 0.0) - (discharge or 0.0), 6),
                    "step_cost": step_cost,
                    "soc": soc,
                    "price_buy": ProposalService._float_or_none(record.get("price_buy")),
                    "price_sell": ProposalService._float_or_none(record.get("price_sell")),
                    "confidence": record_metadata.get("confidence") if isinstance(record_metadata.get("confidence"), dict) else {},
                    "sources": record_metadata.get("sources") if isinstance(record_metadata.get("sources"), dict) else {},
                    "methods": record_metadata.get("methods") if isinstance(record_metadata.get("methods"), dict) else {},
                    "is_predicted": record_metadata.get("is_predicted") if isinstance(record_metadata.get("is_predicted"), dict) else {},
                }
            )

        return {
            "horizon_hours": horizon_hours,
            "horizon_minutes": horizon_minutes,
            "horizon_end_time": horizon_end_time,
            "horizon_source": horizon_source,
            "generated_at": generated_at,
            "currency": currency,
            "cost_unit": currency,
            "price_unit": f"{currency}/kWh",
            "resolution_seconds": config.get("upper_interval_seconds") or 900,
            "grid_import_cap_kw": ProposalService._float_or_none(config.get("p_grid_buy_max_kw")),
            "weather_summary": weather_summary,
            "weather_series": weather_series,
            "source_versions": manifest_payload.get("source_versions", {}) if isinstance(manifest_payload, dict) else {},
            "series": points,
        }

    @staticmethod
    def _forecast_record_metadata_by_time(manifest_payload: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
        metadata = ProposalService._forecast_metadata_from_manifest(manifest_payload)
        records = metadata.get("record_metadata") if isinstance(metadata.get("record_metadata"), list) else []
        if not records:
            package_payload = ProposalService._forecast_package_from_manifest_metadata(metadata)
            package_records = package_payload.get("records") if isinstance(package_payload.get("records"), list) else []
            records = [
                {
                    "time": item.get("time"),
                    "confidence": item.get("confidence", {}),
                    "sources": item.get("sources", {}),
                    "methods": item.get("methods", {}),
                    "is_predicted": item.get("is_predicted", {}),
                    "prediction_bounds": item.get("prediction_bounds", {}),
                }
                for item in package_records
                if isinstance(item, dict)
            ]
        values: dict[str, dict[str, Any]] = {}
        for item in records:
            if not isinstance(item, dict):
                continue
            key = str(item.get("time") or "")
            if key:
                values[key] = item
        return values

    @staticmethod
    def _forecast_weather_context(manifest_payload: dict[str, Any] | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        metadata = ProposalService._forecast_metadata_from_manifest(manifest_payload)
        audit_context = metadata.get("audit_context") if isinstance(metadata.get("audit_context"), dict) else {}
        package_payload: dict[str, Any] | None = None

        summary = metadata.get("weather_summary")
        if not isinstance(summary, dict):
            summary = audit_context.get("weather_summary")
        if not isinstance(summary, dict):
            package_payload = ProposalService._forecast_package_from_manifest_metadata(metadata)
            summary = package_payload.get("weather_summary") if isinstance(package_payload.get("weather_summary"), dict) else None
            if not isinstance(summary, dict):
                package_audit = package_payload.get("audit_context") if isinstance(package_payload.get("audit_context"), dict) else {}
                summary = package_audit.get("weather_summary") if isinstance(package_audit.get("weather_summary"), dict) else None

        series = metadata.get("weather_series")
        if not isinstance(series, list):
            series = audit_context.get("weather_series")
        if not isinstance(series, list):
            if package_payload is None:
                package_payload = ProposalService._forecast_package_from_manifest_metadata(metadata)
            series = package_payload.get("weather_series") if isinstance(package_payload.get("weather_series"), list) else []

        return (
            ProposalService._english_weather_summary(summary) if isinstance(summary, dict) else None,
            [item for item in series if isinstance(item, dict)],
        )

    @staticmethod
    def _english_weather_summary(summary: Any) -> dict[str, Any] | None:
        if not isinstance(summary, dict):
            return None
        cleaned = dict(summary)
        status = str(cleaned.get("status") or "unknown")
        risk = ProposalService._english_level(cleaned.get("risk_level"))
        pv_impact = ProposalService._english_level(cleaned.get("pv_impact_level"))
        condition = ProposalService._english_weather_condition(cleaned.get("condition_label"))
        cleaned["condition_label"] = condition
        cleaned["risk_level"] = risk
        cleaned["pv_impact_level"] = pv_impact
        cleaned["summary_text"] = ProposalService._english_weather_summary_text(cleaned, condition, risk, pv_impact)
        windows = cleaned.get("affected_windows")
        if isinstance(windows, list):
            cleaned["affected_windows"] = [
                ProposalService._english_weather_window(item)
                for item in windows
                if isinstance(item, dict)
            ]
        if status != "available":
            cleaned["summary_text"] = "Weather forecast is temporarily unavailable; this run uses power forecast and expert rules."
        return cleaned

    @staticmethod
    def _english_weather_condition(value: Any) -> str:
        text = str(value or "").strip().lower()
        mapping = {
            "晴好": "clear",
            "少云到多云": "partly cloudy",
            "多云": "cloudy",
            "大风": "high wind",
            "小雨或零星降水": "light or scattered rain",
            "有降雨": "rain",
            "强降雨": "heavy rain",
            "天气不可用": "weather unavailable",
        }
        if text in {"clear", "partly cloudy", "cloudy", "high wind", "light or scattered rain", "rain", "heavy rain", "weather unavailable"}:
            return text
        return mapping.get(str(value or "").strip(), "weather forecast")

    @staticmethod
    def _english_level(value: Any) -> str:
        text = str(value or "").strip().lower()
        mapping = {
            "低": "low",
            "中等": "medium",
            "高": "high",
            "未知": "unknown",
        }
        if text in {"low", "medium", "high", "unknown"}:
            return text
        return mapping.get(str(value or "").strip(), "unknown")

    @staticmethod
    def _english_weather_window(item: dict[str, Any]) -> dict[str, Any]:
        result = dict(item)
        reason = str(result.get("reason") or "")
        reason_map = {
            "强降雨会提高供电和光伏不确定性": "Heavy rain increases power supply and PV uncertainty.",
            "降雨会降低光伏稳定性": "Rain reduces PV stability.",
            "大风天气会提高运行风险": "High wind increases operating risk.",
            "高云量可能压低光伏出力": "High cloud cover may suppress PV output.",
            "降水天气会影响光伏预测": "Precipitation may affect the PV forecast.",
            "天气风险窗口": "Weather risk window.",
        }
        if reason:
            result["reason"] = reason_map.get(reason, reason if not re.search(r"[\u4e00-\u9fff]", reason) else "Weather risk window.")
        return result

    @staticmethod
    def _english_weather_summary_text(summary: dict[str, Any], condition: str, risk: str, pv_impact: str) -> str:
        pieces = [f"The next-24-hour weather condition is {condition}"]
        precip = summary.get("precip_total_mm")
        cloud = summary.get("cloud_cover_avg_pct")
        wind = summary.get("wind_speed_max_m_s")
        if precip is not None:
            pieces.append(f"total precipitation is about {precip} mm")
        if cloud is not None:
            pieces.append(f"average cloud cover is about {cloud}%")
        if wind is not None:
            pieces.append(f"maximum wind speed is about {wind} m/s")
        windows = summary.get("affected_windows")
        if isinstance(windows, list):
            labels = [
                f"{item.get('start')}-{item.get('end')}"
                for item in windows[:3]
                if isinstance(item, dict) and item.get("start") and item.get("end")
            ]
            if labels:
                pieces.append("main affected windows are " + ", ".join(labels))
        pieces.append(f"weather risk is {risk}")
        pieces.append(f"PV impact is {pv_impact}")
        return ", ".join(pieces) + "."

    @staticmethod
    def _forecast_metadata_from_manifest(manifest_payload: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(manifest_payload, dict):
            return {}
        forecast = manifest_payload.get("forecast") if isinstance(manifest_payload.get("forecast"), dict) else {}
        metadata = forecast.get("metadata") if isinstance(forecast.get("metadata"), dict) else {}
        return metadata

    @staticmethod
    def _forecast_package_from_manifest_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
        package_path = metadata.get("forecast_package_path") if isinstance(metadata, dict) else None
        if not package_path:
            return {}
        path = Path(str(package_path))
        if not path.exists() or not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _int_or_none(value: Any) -> int | None:
        if value is None or value == "":
            return None
        try:
            return int(round(float(value)))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return round(float(value), 6)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _positive_float_or_none(value: Any) -> float | None:
        number = ProposalService._float_or_none(value)
        return number if number is not None and number > 0 else None

    @staticmethod
    def _dt_hours(records: list[dict[str, Any]]) -> float:
        if len(records) < 2:
            return 0.25
        try:
            first = datetime.fromisoformat(str(records[0]["time"]).replace("Z", "+00:00"))
            second = datetime.fromisoformat(str(records[1]["time"]).replace("Z", "+00:00"))
            seconds = max(1, (second - first).total_seconds())
            return seconds / 3600.0
        except Exception:
            return 0.25

    @staticmethod
    def _risk(
        package_status: str,
        warnings: list[str],
        errors: list[str],
        mpc_result: dict[str, Any],
    ) -> RiskSummary:
        reasons = []
        if errors or mpc_result.get("status") == "fail":
            reasons.extend(errors or mpc_result.get("errors", []))
            return RiskSummary(level="high", reasons=[str(item) for item in reasons])
        reasons.extend(warnings[:5])
        if package_status == "warning" or warnings:
            return RiskSummary(level="medium", reasons=[str(item) for item in reasons])
        return RiskSummary(level="low", reasons=["Input package and MPC validators passed."])

    @staticmethod
    def _proposal_status(package_status: str, mpc_result: dict[str, Any]) -> str:
        if package_status == "missing_required_inputs":
            return "missing_required_inputs"
        if package_status == "failed" or mpc_result.get("status") == "fail":
            return "failed"
        if package_status == "warning" or mpc_result.get("status") == "warning":
            return "warning"
        return "ready"

    @staticmethod
    def _public_package_status(
        package_status: str,
        public_warnings: list[str],
        errors: list[str],
        missing_inputs: list[dict[str, Any]],
    ) -> str:
        if package_status == "missing_required_inputs" or missing_inputs:
            return "missing_required_inputs"
        if package_status == "failed" or errors:
            return "failed"
        if public_warnings:
            return "warning"
        return "ready"

    @staticmethod
    def _public_forecast_quality_status(raw_status: str, public_warnings: list[str], errors: list[str]) -> str:
        if raw_status == "fail" or errors:
            return "fail"
        if public_warnings:
            return "warning"
        return "pass"

    @staticmethod
    def _reason(
        confirmed_intent: dict[str, Any],
        impact: ImpactMetrics,
        package_status: str,
        language: str = "zh-CN",
    ) -> str:
        if not is_chinese(language):
            mode = confirmed_intent.get("mode", "balanced")
            if mode == "peak_shaving":
                base = "This proposal was generated for the confirmed peak-shaving objective and trialed with forecast load, PV, price, and battery state."
            elif mode == "lifetime":
                base = "This proposal was generated to protect battery lifetime by limiting aggressive charge/discharge and retaining a safe SoC buffer."
            elif mode == "profit":
                base = "This proposal was generated for cost and profit optimization using price, PV, and load forecasts."
            else:
                base = "This proposal was generated for a balanced objective across return, risk, and battery state."
            if impact.peak_reduction_kw is not None:
                base += f" Trial peak change is about {impact.peak_reduction_kw:.2f} kW."
            if package_status == "warning":
                base += " The input package contains fallback or demo sources, so data quality notes should be reviewed."
            return base

        mode = confirmed_intent.get("mode", "balanced")
        if mode == "peak_shaving":
            base = "该方案按已确认的削峰目标生成，并用预测负荷、PV、电价和电池状态完成 MPC 试算。"
        elif mode == "lifetime":
            base = "该方案按保护电池寿命目标生成，优先限制激进充放电并保留 SoC 安全余量。"
        elif mode == "profit":
            base = "该方案按电费和收益优化目标生成，利用电价、PV 和负荷预测寻找可行充放电计划。"
        else:
            base = "该方案按综合平衡目标生成，在收益、风险和电池状态之间取折中。"
        if impact.peak_reduction_kw is not None:
            base += f" 试算峰值变化约 {impact.peak_reduction_kw:.2f} kW。"
        if package_status == "warning":
            base += " 当前输入包含 fallback/demo 来源，需展示并复核数据质量提示。"
        return base

    @staticmethod
    def _next_suggestion(risk: RiskSummary, warnings: list[str], language: str = "zh-CN") -> str:
        return "点击 Apply to form 后可写入表单。"

    @staticmethod
    def _localized_risk_reasons(
        risk: RiskSummary,
        quality_issues: list[dict[str, Any]],
        language: str,
    ) -> list[str]:
        if quality_issues:
            return [str(issue.get("message") or issue.get("raw_message")) for issue in quality_issues[:5]]
        if is_chinese(language):
            if risk.level == "low":
                return ["输入包和 MPC 校验均已通过。"]
            return ["当前存在需要复核的数据质量或计算风险。"]
        if risk.level == "low":
            return ["Input package and MPC validators passed."]
        return risk.reasons or ["Data quality or calculation risk requires review."]

    @classmethod
    def _blocked_reason(
        cls,
        *,
        status: str,
        mpc_result: dict[str, Any],
        mpc_config: dict[str, Any],
        input_payload: dict[str, Any],
        language: str,
    ) -> str | None:
        errors = [str(item) for item in mpc_result.get("errors", []) if item]
        if status not in {"failed", "missing_required_inputs"} and not errors:
            return None
        joined = " ".join(errors).lower()
        is_infeasible = "infeasible" in joined or "no feasible" in joined
        zh = is_chinese(language)
        details: list[str] = []

        soc_init = cls._float_or_none(mpc_config.get("soc_init"))
        soc_max = cls._float_or_none(mpc_config.get("soc_max_default"))
        soc_min = cls._float_or_none(mpc_config.get("soc_min_default"))
        target_soc = cls._float_or_none(mpc_config.get("target_terminal_soc"))
        if soc_init is not None and soc_max is not None and soc_init > soc_max:
            details.append(
                f"当前 SoC {soc_init * 100:.1f}% 高于站点最高 SoC {soc_max * 100:.1f}%"
                if zh
                else f"current SoC {soc_init * 100:.1f}% is above the site maximum SoC {soc_max * 100:.1f}%"
            )
        if target_soc is not None and soc_min is not None and target_soc < soc_min:
            details.append(
                f"目标终止 SoC {target_soc * 100:.1f}% 低于站点最低 SoC {soc_min * 100:.1f}%"
                if zh
                else f"target terminal SoC {target_soc * 100:.1f}% is below the site minimum SoC {soc_min * 100:.1f}%"
            )

        import_cap = cls._float_or_none(mpc_config.get("p_grid_buy_max_kw"))
        forecast_peak = cls._forecast_net_import_peak(input_payload)
        if import_cap is not None and forecast_peak is not None and import_cap + 1e-6 < forecast_peak:
            details.append(
                f"购电上限 {import_cap:.1f} kW 低于预测净购电峰值 {forecast_peak:.1f} kW"
                if zh
                else f"grid import cap {import_cap:.1f} kW is below the forecast net-import peak {forecast_peak:.1f} kW"
            )

        if details:
            if zh:
                suffix = "，MPC 无可行解。" if is_infeasible else "，策略计算被阻止。"
                return "；".join(details) + suffix
            suffix = ", so MPC has no feasible solution." if is_infeasible else ", so strategy calculation is blocked."
            return "; ".join(details) + suffix

        first_error = next((item for item in errors if item), "")
        if not first_error:
            return None
        if zh:
            return f"MPC 策略计算失败：{first_error}"
        return f"MPC strategy calculation failed: {first_error}"

    @classmethod
    def _forecast_net_import_peak(cls, input_payload: dict[str, Any]) -> float | None:
        records = input_payload.get("records") if isinstance(input_payload.get("records"), list) else []
        peak: float | None = None
        for record in records:
            if not isinstance(record, dict):
                continue
            load = cls._float_or_none(record.get("load_kw"))
            pv = cls._float_or_none(record.get("pv_kw"))
            if load is None or pv is None:
                continue
            net_import = max(0.0, load - pv)
            peak = net_import if peak is None else max(peak, net_import)
        return round(peak, 6) if peak is not None else None

    @staticmethod
    def _apply_rationales_to_changes(changes: list[ProposedChange], explanation: dict[str, Any]) -> None:
        rationales = explanation.get("parameter_rationales")
        if not isinstance(rationales, list):
            return
        by_field = {
            str(item.get("field")): item
            for item in rationales
            if isinstance(item, dict) and item.get("field")
        }
        for change in changes:
            rationale = by_field.get(change.field)
            if not rationale:
                continue
            why = str(rationale.get("why") or "").strip()
            effect = str(rationale.get("effect") or "").strip()
            change.reason = " ".join(part for part in (why, effect) if part)

    @staticmethod
    def _artifacts(package: Any, mpc_result: dict[str, Any]) -> dict[str, Any]:
        return {
            "run_workspace": package.run_workspace,
            "input_json_path": package.input_json_path,
            "mpc_config_path": package.mpc_config_path,
            "quality_report_path": package.quality_report_path,
            "source_manifest_path": package.source_manifest_path,
            "output_json_path": mpc_result.get("output_json_path"),
            "mpc_run_report_path": mpc_result.get("report_path"),
        }

    @staticmethod
    def _read_json(path: str | None) -> dict[str, Any]:
        if not path:
            return {}
        file_path = Path(path)
        if not file_path.exists():
            return {}
        payload = json.loads(file_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _currency_from_manifest(manifest: dict[str, Any]) -> str:
        forecast = manifest.get("forecast") if isinstance(manifest.get("forecast"), dict) else {}
        metadata = forecast.get("metadata") if isinstance(forecast.get("metadata"), dict) else {}
        audit_context = metadata.get("audit_context") if isinstance(metadata.get("audit_context"), dict) else {}
        for value in (
            metadata.get("currency"),
            audit_context.get("currency"),
            manifest.get("currency"),
        ):
            normalized = ProposalService._normalize_currency(value)
            if normalized:
                return require_eur_currency(normalized, context="proposal source manifest")
        return DISPLAY_CURRENCY

    @staticmethod
    def _normalize_currency(value: Any) -> str | None:
        text = str(value or "").strip().upper()
        if not text:
            return None
        return re.sub(r"[^A-Z]", "", text)[:8] or None

    @staticmethod
    def _display_currency(value: Any) -> str:
        return require_eur_currency(value, context="proposal display currency")

    @staticmethod
    def _display_money_value(value: Any, source_currency: Any) -> float | None:
        number = ProposalService._float_or_none(value)
        converted = to_display_currency(number, source_currency)
        return round(converted, 6) if converted is not None else None

    @staticmethod
    def _as_dict(value: Any) -> dict[str, Any]:
        if hasattr(value, "model_dump"):
            return value.model_dump(exclude_none=True)
        if isinstance(value, dict):
            return value
        return {}
