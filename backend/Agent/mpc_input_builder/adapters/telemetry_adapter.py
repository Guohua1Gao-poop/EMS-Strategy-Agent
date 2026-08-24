from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..models import BuildRequest, MissingInput, SourceResult


DEMO_TELEMETRY: dict[str, Any] = {
    "soc": 0.5,
    "pcs_available": True,
    "battery_available": True,
    "alarms": [],
    "p_ch_available_kw": None,
    "p_dis_available_kw": None,
}


class TelemetryAdapter:
    """Load a real-time telemetry snapshot or explicit MVP demo telemetry."""

    def fetch(self, request: BuildRequest, forecast: SourceResult | None = None) -> SourceResult:
        warnings: list[str] = []
        errors: list[str] = []
        missing_inputs: list[MissingInput] = []

        if request.telemetry_snapshot:
            snapshot = dict(request.telemetry_snapshot)
            source_version = str(snapshot.get("source_version") or "telemetry_snapshot_request_v1")
            source_type = str(snapshot.get("source_type") or "request_telemetry_snapshot")
        elif forecast is not None and self._forecast_telemetry_snapshot(forecast):
            snapshot = self._forecast_telemetry_snapshot(forecast)
            source_version = str(snapshot.get("source_version") or "telemetry_snapshot_forecast_service_v1")
            source_type = str(snapshot.get("source_type") or "forecast_service_realtime")
        elif request.allow_demo_telemetry:
            snapshot = dict(DEMO_TELEMETRY)
            source_version = "telemetry_snapshot_demo_default_v1"
            source_type = "demo_default"
            warnings.append(
                "Realtime telemetry uses explicit Builder MVP demo defaults; latest BMS/PCS snapshot is not connected."
            )
        else:
            snapshot = {}
            source_version = "telemetry_snapshot_missing"
            source_type = "missing"
            errors.append("Realtime telemetry is missing and demo telemetry is not allowed.")

        if forecast is not None:
            forecast_versions = forecast.metadata.get("source_versions") or {}
            forecast_telemetry_version = forecast_versions.get("telemetry_snapshot")
            if forecast_telemetry_version:
                warnings.append(f"ForecastService telemetry source is {forecast_telemetry_version}.")

        soc = self._number(snapshot.get("soc"))
        if soc is None:
            missing_inputs.append(
                MissingInput(
                    field="soc_init",
                    category="realtime_telemetry",
                    required_for="mpc_config",
                    source_policy="database_only",
                    editable_by=[],
                    ui_action="check_telemetry_connection",
                    reason="Latest BMS SoC is missing.",
                )
            )
        elif not 0 <= soc <= 1:
            errors.append("Telemetry SoC must be in [0, 1].")

        if snapshot.get("pcs_available") is False:
            errors.append("Telemetry indicates PCS is unavailable.")

        generated_at = str(snapshot.get("generated_at") or datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return SourceResult(
            source="telemetry_adapter",
            version=source_version,
            generated_at=generated_at,
            status="ok" if not errors and not missing_inputs else "missing_required_inputs",
            records=[],
            warnings=warnings,
            errors=errors,
            metadata={
                "snapshot": snapshot,
                "source_version": source_version,
                "source_type": source_type,
                "telemetry_age_seconds": self._int_or_none(snapshot.get("telemetry_age_seconds")),
                "missing_inputs": [item.to_dict() for item in missing_inputs],
            },
        )

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number:
            return None
        return number

    @staticmethod
    def _int_or_none(value: Any) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _forecast_telemetry_snapshot(forecast: SourceResult) -> dict[str, Any]:
        audit_context = forecast.metadata.get("audit_context") if isinstance(forecast.metadata, dict) else {}
        if not isinstance(audit_context, dict):
            return {}
        snapshot = audit_context.get("telemetry_snapshot")
        if isinstance(snapshot, dict) and snapshot:
            return dict(snapshot)
        if audit_context.get("current_soc") is not None:
            return {
                "soc": audit_context.get("current_soc"),
                "current_grid_kw": audit_context.get("current_grid_kw"),
                "current_pv_kw": audit_context.get("current_pv_kw"),
                "current_pcs_kw": audit_context.get("current_pcs_kw"),
                "current_load_proxy_kw": audit_context.get("current_load_proxy_kw"),
                "load_formula": audit_context.get("load_formula"),
                "load_formula_version": audit_context.get("load_formula_version"),
                "include_pv_in_load": audit_context.get("include_pv_in_load"),
                "current_load_active_power_kw": audit_context.get("current_load_active_power_kw"),
                "load_active_power_source": audit_context.get("load_active_power_source"),
                "current_grid_total_kw": audit_context.get("current_grid_total_kw"),
                "current_pv_total_kw": audit_context.get("current_pv_total_kw"),
                "current_pv_active_kw": audit_context.get("current_pv_active_kw"),
                "current_pcs_grid_side_kw": audit_context.get("current_pcs_grid_side_kw"),
                "current_pcs_isolated_side_kw": audit_context.get("current_pcs_isolated_side_kw"),
                "current_cabinet_total_active_kw": audit_context.get("current_cabinet_total_active_kw"),
                "pcs_power_mode": audit_context.get("pcs_power_mode"),
                "pcs_power_source": audit_context.get("pcs_power_source"),
                "source_version": "telemetry_snapshot_forecast_audit_context_v1",
                "source_type": "forecast_service_realtime",
            }
        return {}
