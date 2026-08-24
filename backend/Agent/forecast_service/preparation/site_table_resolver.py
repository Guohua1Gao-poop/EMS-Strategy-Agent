from __future__ import annotations

from ..models import ForecastRequest, SiteConfig


class SiteTableResolver:
    def resolve(self, request: ForecastRequest, site_config: SiteConfig) -> dict[str, str]:
        tables = site_config.telemetry_tables or {}
        if tables:
            resolved: dict[str, str] = {
                "site_id": request.site_id,
                "source_version": "site_table_mapping_site_config_v1",
                "status": "configured",
            }
            for key, value in tables.items():
                if isinstance(value, list):
                    resolved[str(key)] = "+".join(str(item) for item in value)
                else:
                    resolved[str(key)] = str(value)
            if site_config.telemetry_entity_id:
                resolved["telemetry_entity_id"] = str(site_config.telemetry_entity_id)
            return resolved
        return {
            "site_id": request.site_id,
            "source_version": "site_table_mapping_unresolved",
            "status": "warning",
        }
