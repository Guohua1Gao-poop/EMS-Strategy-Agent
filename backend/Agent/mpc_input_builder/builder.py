from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .adapters import (
    ForecastAdapter,
    MpcRunnerAdapter,
    SiteConfigAdapter,
    StrategyDraftAdapter,
    TelemetryAdapter,
)
from .assemblers import (
    InputJsonBuilder,
    MpcConfigBuilder,
    ProvenanceBuilder,
    QualityReportBuilder,
)
from .models import BuildPrecheckResult, BuildRequest, MissingInput, MpcInputPackage, MpcRunResult, SourceResult
from .normalizers import TimeSeriesAligner
from .validators import PackageValidator


class MpcInputBuilder:
    """Build auditable MPC input packages from Agent/forecast context."""

    def __init__(
        self,
        forecast_adapter: ForecastAdapter | None = None,
        site_config_adapter: SiteConfigAdapter | None = None,
        telemetry_adapter: TelemetryAdapter | None = None,
        strategy_draft_adapter: StrategyDraftAdapter | None = None,
        mpc_runner_adapter: MpcRunnerAdapter | None = None,
        run_root: str | Path | None = None,
    ) -> None:
        agent_dir = Path(__file__).resolve().parents[1]
        self.run_root = Path(run_root) if run_root else agent_dir / "var" / "runs"
        self.forecast_adapter = forecast_adapter or ForecastAdapter()
        self.site_config_adapter = site_config_adapter or SiteConfigAdapter()
        self.telemetry_adapter = telemetry_adapter or TelemetryAdapter()
        self.strategy_draft_adapter = strategy_draft_adapter or StrategyDraftAdapter()
        self.input_json_builder = InputJsonBuilder()
        self.mpc_config_builder = MpcConfigBuilder()
        self.quality_report_builder = QualityReportBuilder()
        self.provenance_builder = ProvenanceBuilder()
        self.time_series_aligner = TimeSeriesAligner()
        self.package_validator = PackageValidator()
        self.mpc_runner_adapter = mpc_runner_adapter or MpcRunnerAdapter()

    def precheck(self, request: BuildRequest) -> BuildPrecheckResult:
        missing_inputs: list[MissingInput] = []
        warnings: list[str] = []
        errors: list[str] = []
        horizon_minutes = request.effective_horizon_minutes()

        if not request.site_id or not str(request.site_id).strip():
            missing_inputs.append(
                MissingInput(
                    field="site_id",
                    category="user_strategy_input",
                    required_for="build_request",
                    source_policy="agent_api_required",
                    editable_by=["current_user"],
                    ui_action="select_site",
                    reason="site_id is required.",
                )
            )
        if horizon_minutes <= 0:
            errors.append("horizon_minutes must be positive.")
        if request.resolution_seconds <= 0:
            errors.append("resolution_seconds must be positive.")
        if request.usage_mode not in {"preview", "proposal", "scheduled", "backtest"}:
            warnings.append(f"Unknown usage_mode={request.usage_mode}; Builder treats it as preview-quality.")
        if request.usage_mode == "proposal" and not request.confirmed_intent:
            missing_inputs.append(
                MissingInput(
                    field="confirmed_intent",
                    category="user_strategy_input",
                    required_for="proposal_build",
                    source_policy="confirmed_intent_only",
                    editable_by=["current_user"],
                    ui_action="confirm_intent",
                    reason="Proposal build requires a user-confirmed ProposalIntent.",
                )
            )

        status = "ready" if not missing_inputs and not errors else "missing_required_inputs"
        return BuildPrecheckResult(status=status, missing_inputs=missing_inputs, warnings=warnings, errors=errors)

    def build(self, request: BuildRequest) -> MpcInputPackage:
        warnings = []   # Define BEFORE any conditional warnings.append() calls below
        errors = []     # Define BEFORE any conditional errors.append() calls below
        missing_inputs = []  # Define BEFORE any conditional usage below
        generated_at = self._iso_now(request.generated_at, request.timezone)
        precheck = self.precheck(request)
        if not precheck.passed:
            return MpcInputPackage(
                run_id=request.run_id or "",
                site_id=request.site_id,
                generated_at=generated_at,
                timezone=request.timezone or "Asia/Shanghai",
                horizon_hours=request.horizon_hours,
                horizon_minutes=request.effective_horizon_minutes(),
                horizon_end_time=request.horizon_end_time,
                horizon_source=request.horizon_source,
                resolution_seconds=request.resolution_seconds,
                status="missing_required_inputs",
                warnings=precheck.warnings,
                errors=precheck.errors,
                missing_inputs=precheck.missing_inputs,
            )

        run_id = request.run_id or self._new_run_id(request.site_id, generated_at)
        request = replace(request, run_id=run_id)
        run_workspace = Path(request.run_root) if request.run_root else self.run_root / run_id
        run_workspace.mkdir(parents=True, exist_ok=True)

        forecast = self._safe_fetch_forecast(request)
        site_config = self.site_config_adapter.fetch(request, forecast)
        telemetry = self.telemetry_adapter.fetch(request, forecast)
        strategy = self.strategy_draft_adapter.fetch(request)

        # --- CCD compilation (opt-in via AGENT_CCD_ENABLED) ---
        ccd = None
        if os.getenv("AGENT_CCD_ENABLED") in ("1", "true", "yes", "on"):
            try:
                from .assemblers.control_config_compiler import ControlConfigCompiler
                compiler = ControlConfigCompiler()
                confirmed_intent = request.confirmed_intent if isinstance(request.confirmed_intent, dict) else {}
                ccd = compiler.compile(
                    proposal_intent=confirmed_intent,
                    site_config=site_config.metadata.get("config") if isinstance(site_config.metadata, dict) else {},
                    telemetry_snapshot=telemetry.metadata.get("snapshot") if isinstance(telemetry.metadata, dict) else {},
                    forecast_records=forecast.records or [],
                    horizon_steps=0,  # filled below after alignment
                )
            except Exception as exc:
                warnings.append(f"CCD compilation skipped: {exc}")

        # --- Contextual cost adaptation (opt-in via AGENT_CONTEXTUAL_COST) ---
        contextual_cost = None
        if os.getenv("AGENT_CONTEXTUAL_COST") in ("1", "true", "yes", "on"):
            try:
                from .adapters.contextual_cost_adapter import ContextualCostAdapter
                cost_adapter = ContextualCostAdapter()
                if ccd is not None:
                    contextual_cost = cost_adapter.compute(ccd, forecast.records or [])
                    # Apply to CCD
                    ccd.w_energy = contextual_cost.w_energy
                    ccd.w_demand = contextual_cost.w_demand
                    ccd.w_degradation = contextual_cost.w_degradation
                    ccd.w_terminal_soc = contextual_cost.w_terminal_soc
                    ccd.w_pv_curtail = contextual_cost.w_pv_curtail
                    ccd.pv_curtail_cost_per_kwh = contextual_cost.pv_curtail_cost_per_kwh
                    if contextual_cost.per_step_settlement_price:
                        ccd.per_step_settlement_price = contextual_cost.per_step_settlement_price
            except Exception as exc:
                warnings.append(f"Contextual cost adaptation skipped: {exc}")

        # --- Physical feasibility assertion (opt-in via AGENT_ASSERT_ENABLED) ---
        if os.getenv("AGENT_ASSERT_ENABLED") in ("1", "true", "yes", "on") and ccd is not None:
            try:
                from .validators.physical_feasibility_assert import PhysicalFeasibilityAssert
                assertion = PhysicalFeasibilityAssert(
                    battery_capacity_kwh=ccd.battery_capacity_kwh,
                )
                feasibility_report = assertion.assert_feasible(ccd, forecast.records or [])
                if feasibility_report.has_warnings() or feasibility_report.has_errors():
                    for violation in feasibility_report.violations:
                        if violation.severity == "error":
                            errors.append(f"[{violation.code}] {violation.message}")
                        else:
                            warnings.append(f"[{violation.code}] {violation.message}")
            except Exception as exc:
                warnings.append(f"Physical feasibility assertion skipped: {exc}")

        alignment = self.time_series_aligner.align(
            forecast.records,
            horizon_hours=request.horizon_hours,
            horizon_minutes=request.effective_horizon_minutes(),
            resolution_seconds=request.resolution_seconds,
        )
        records = alignment.records
        input_payload = self.input_json_builder.build(
            records,
            currency=str(forecast.metadata.get("currency") or "EUR"),
            price_unit=str(forecast.metadata.get("price_unit") or "EUR/kWh"),
        )
        input_path = run_workspace / "input.json"
        self._write_json(input_path, input_payload)

        horizon_steps = len(records)

        # Update CCD horizon after alignment
        if ccd is not None:
            ccd.horizon_steps = horizon_steps
            if not ccd.per_step_settlement_price and forecast.records:
                try:
                    from .assemblers.control_config_compiler import ControlConfigCompiler

                    ccd.per_step_settlement_price = ControlConfigCompiler._compute_per_step_prices(
                        forecast.records,
                        ccd.temporal_opportunity_mode,
                        ccd.grid_charge_policy,
                        horizon_steps,
                    )
                except Exception as exc:
                    warnings.append(f"CCD per-step settlement price skipped: {exc}")

        config_result = self.mpc_config_builder.build(
            site_config=site_config,
            telemetry=telemetry,
            strategy=strategy,
            horizon_steps=horizon_steps,
            records=records,
            ccd=ccd,
        )
        mpc_config_path: Path | None = None
        if config_result.config is not None:
            mpc_config_path = run_workspace / "mpc_config.json"
            config_dict = config_result.config.to_dict()
            self._write_json(mpc_config_path, config_dict)

        warnings.extend(precheck.warnings)
        warnings.extend(forecast.warnings)
        warnings.extend(alignment.warnings)
        warnings.extend(config_result.warnings)
        errors.extend(precheck.errors)
        errors.extend(forecast.errors)
        errors.extend(alignment.errors)
        errors.extend(config_result.errors)
        missing_inputs.extend(precheck.missing_inputs)
        missing_inputs.extend(config_result.missing_inputs)

        errors.extend(self.package_validator.validate_input_records(records))
        errors.extend(self.package_validator.validate_mpc_config(config_result.config))

        sources = [forecast, site_config, telemetry, strategy]
        quality_report = self.quality_report_builder.build(
            records=records,
            sources=sources,
            warnings=warnings,
            errors=errors,
            missing_inputs=missing_inputs,
        )
        quality_report_path = run_workspace / "quality_report.json"
        self._write_json(quality_report_path, quality_report.to_dict())

        manifest = self.provenance_builder.build(
            request=request,
            generated_at=generated_at,
            forecast=forecast,
            site_config=site_config,
            telemetry=telemetry,
            strategy=strategy,
            source_versions=quality_report.source_versions,
            field_sources=config_result.field_sources,
        )
        source_manifest_path = run_workspace / "source_manifest.json"
        self._write_json(source_manifest_path, manifest.to_dict())

        status = self._package_status(quality_report.status, missing_inputs)
        package_metadata: dict[str, Any] = {}
        if ccd is not None:
            package_metadata["_ccd"] = ccd
        return MpcInputPackage(
            run_id=run_id,
            site_id=request.site_id,
            generated_at=generated_at,
            timezone=str(forecast.metadata.get("timezone") or request.timezone or "Asia/Shanghai"),
            horizon_hours=request.horizon_hours,
            horizon_minutes=request.effective_horizon_minutes(),
            horizon_end_time=request.horizon_end_time,
            horizon_source=request.horizon_source,
            resolution_seconds=request.resolution_seconds,
            status=status,
            warnings=quality_report.warnings,
            errors=quality_report.errors,
            missing_inputs=missing_inputs,
            records_count=len(records),
            run_workspace=str(run_workspace),
            input_json_path=str(input_path),
            mpc_config_path=str(mpc_config_path) if mpc_config_path else None,
            quality_report_path=str(quality_report_path),
            source_manifest_path=str(source_manifest_path),
            metadata=package_metadata,
        )

    def run_mpc(self, package: MpcInputPackage) -> Any:
        if package.status not in {"ready", "warning"}:
            return self._blocked_mpc_result(package)
        result = self.mpc_runner_adapter.run(package)
        if result.output_json_path:
            package.mpc_output_json_path = result.output_json_path
        if result.report_path:
            package.mpc_run_report_path = result.report_path

        # --- MPC feedback loop (opt-in via AGENT_FEEDBACK_LOOP) ---
        if os.getenv("AGENT_FEEDBACK_LOOP") in ("1", "true", "yes", "on"):
            try:
                ccd = package.metadata.get("_ccd")
                if ccd is not None and result.output_json_path:
                    from .adapters.mpc_feedback_adapter import MPCFeedbackAdapter
                    import json as _json
                    feedback = MPCFeedbackAdapter()
                    output_data = _json.loads(Path(result.output_json_path).read_text(encoding="utf-8"))
                    mpc_records = output_data.get("records", [])
                    feedback_report = feedback.analyze(
                        ccd=ccd,
                        mpc_schedule=mpc_records,
                        run_id=package.run_id,
                    )
                    package.metadata["feedback_report"] = {
                        "run_id": feedback_report.run_id,
                        "status": feedback_report.status,
                        "summary": feedback_report.summary,
                        "constraint_results": [
                            {
                                "field": r.field,
                                "constraint_type": r.constraint_type,
                                "satisfied": r.satisfied,
                                "message": r.message,
                            }
                            for r in feedback_report.constraint_results
                        ],
                        "suggested_adjustments": feedback_report.suggested_adjustments,
                    }
            except Exception:
                pass  # Feedback is best-effort, never block the pipeline

        return result

    def build_and_run_mpc(self, request: BuildRequest) -> tuple[MpcInputPackage, Any]:
        package = self.build(request)
        return package, self.run_mpc(package)

    def _safe_fetch_forecast(self, request: BuildRequest) -> SourceResult:
        try:
            return self.forecast_adapter.fetch(request)
        except Exception as exc:
            return SourceResult(
                source="forecast_service",
                version=request.forecast_version or "forecast_unavailable",
                generated_at="",
                status="fail",
                records=[],
                errors=[f"ForecastAdapter failed: {exc}"],
            )

    def _blocked_mpc_result(self, package: MpcInputPackage) -> MpcRunResult:
        return MpcRunResult(
            status="blocked",
            input_validation={"status": "blocked", "passed": False, "errors": []},
            errors=[
                f"MPC run is blocked because input package status is {package.status}."
            ],
            warnings=[],
        )

    @staticmethod
    def _package_status(quality_status: str, missing_inputs: list[MissingInput]) -> str:
        if missing_inputs:
            return "missing_required_inputs"
        if quality_status == "fail":
            return "failed"
        if quality_status == "warning":
            return "warning"
        return "ready"

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def _new_run_id(cls, site_id: str, generated_at: str) -> str:
        safe_site = re.sub(r"[^A-Za-z0-9_-]+", "_", site_id).strip("_") or "site"
        timestamp = cls._timestamp_for_id(generated_at)
        return f"mpc_run_{safe_site}_{timestamp}"

    @staticmethod
    def _timestamp_for_id(value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = datetime.now(timezone.utc)
        return parsed.strftime("%Y%m%d_%H%M%S")

    @classmethod
    def _iso_now(cls, value: datetime | str | None, timezone_name: str | None) -> str:
        tz = cls._timezone(timezone_name)
        if value is None:
            return datetime.now(tz).isoformat(timespec="seconds")
        if isinstance(value, datetime):
            parsed = value
        else:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=tz)
        return parsed.astimezone(tz).isoformat(timespec="seconds")

    @staticmethod
    def _timezone(name: str | None) -> timezone:
        timezone_name = name or "Asia/Shanghai"
        try:
            return ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            if timezone_name == "Asia/Shanghai":
                return timezone(timedelta(hours=8), name="Asia/Shanghai")
            return timezone.utc
