from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..models import BuildRequest, MissingInput, SourceResult


DEMO_SITE_CONFIG: dict[str, Any] = {
    "battery_capacity_kwh": 100.0,
    "p_ch_max_kw": 50.0,
    "p_dis_max_kw": 50.0,
    "grid_import_limit_kw": 500.0,
    "grid_export_limit_kw": 100.0,
    "soc_min_default": 0.2,
    "soc_max_default": 0.9,
    "timezone": "Asia/Shanghai",
}


class SiteConfigAdapter:
    """Load professional site constraints or explicit MVP demo constraints."""

    REQUIRED_FIELDS = (
        "battery_capacity_kwh",
        "p_ch_max_kw",
        "p_dis_max_kw",
        "grid_import_limit_kw",
        "grid_export_limit_kw",
    )

    def __init__(self, config_root: str | Path | None = None) -> None:
        agent_root = Path(__file__).resolve().parents[2]
        configured_root = config_root or os.getenv("AGENT_SITE_CONFIG_DIR")
        self.config_root = Path(configured_root) if configured_root else agent_root / "config" / "site_configs"

    def fetch(self, request: BuildRequest, forecast: SourceResult | None = None) -> SourceResult:
        warnings: list[str] = []
        errors: list[str] = []
        missing_inputs: list[MissingInput] = []
        local_config, local_error, local_path = self._load_local_config(request.site_id)

        if request.site_config:
            config = dict(request.site_config)
            source_version = str(config.get("source_version") or "site_config_request_v1")
            source_type = str(config.get("source_type") or "request_site_config")
            professional = bool(config.get("is_professional_config", True))
        elif local_error:
            config = {}
            source_version = "site_config_file_invalid"
            source_type = "local_file_invalid"
            professional = False
            errors.append(local_error)
        elif local_config is not None:
            config = dict(local_config)
            source_version = str(
                config.get("source_version")
                or f"site_config_file:{local_path.name if local_path else request.site_id}"
            )
            source_type = str(config.get("source_type") or "local_site_config")
            professional = bool(config.get("is_professional_config", True))
            if not professional:
                warnings.append(
                    f"Local site config {local_path.name if local_path else request.site_id} is not marked professional."
                )
        elif request.allow_demo_site_config:
            config = dict(DEMO_SITE_CONFIG)
            source_version = "site_config_demo_default_v1"
            source_type = "demo_default"
            professional = False
            warnings.append(
                "Site capability limits use explicit Builder MVP demo defaults; replace with professional site config before production proposal."
            )
        else:
            config = {}
            source_version = "site_config_missing"
            source_type = "missing"
            professional = False
            errors.append("Professional site config is missing and demo site config is not allowed.")

        if forecast is not None:
            forecast_versions = forecast.metadata.get("source_versions") or {}
            forecast_site_version = forecast_versions.get("site_config")
            if forecast_site_version and source_version == "site_config_demo_default_v1":
                warnings.append(f"ForecastService site_config source is {forecast_site_version}.")

        for field_name in self.REQUIRED_FIELDS:
            if self._positive(config.get(field_name)) is None:
                missing_inputs.append(
                    MissingInput(
                        field=field_name,
                        category="professional_config",
                        required_for="mpc_config",
                        source_policy="site_settings_only",
                        editable_by=["engineer", "admin"],
                        ui_action="open_site_commissioning",
                        reason=f"{field_name} must come from asset/site configuration.",
                    )
                )

        config["site_id"] = config.get("site_id") or request.site_id
        config["timezone"] = config.get("timezone") or request.timezone or "Asia/Shanghai"
        return SourceResult(
            source="site_config_adapter",
            version=source_version,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            status="ok" if not errors and not missing_inputs else "missing_required_inputs",
            records=[],
            warnings=warnings,
            errors=errors,
            metadata={
                "config": config,
                "source_version": source_version,
                "source_type": source_type,
                "is_professional_config": professional,
                "missing_inputs": [item.to_dict() for item in missing_inputs],
                "forecast_metadata": dict(forecast.metadata) if forecast is not None else {},
            },
        )

    def _load_local_config(self, site_id: str) -> tuple[dict[str, Any] | None, str | None, Path | None]:
        for path in self._config_path_candidates(site_id):
            if not path.exists():
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                return None, f"Local site config {path} is invalid JSON: {exc}", path
            if not isinstance(payload, dict):
                return None, f"Local site config {path} must be a JSON object.", path
            return payload, None, path
        return None, None, None

    def _config_path_candidates(self, site_id: str) -> list[Path]:
        safe_site_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(site_id)).strip("_")
        names = [safe_site_id, safe_site_id.lower(), safe_site_id.upper()]
        candidates: list[Path] = []
        for name in names:
            if not name:
                continue
            path = self.config_root / f"{name}.json"
            if path not in candidates:
                candidates.append(path)
        return candidates

    @staticmethod
    def _positive(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number or number <= 0:
            return None
        return number
