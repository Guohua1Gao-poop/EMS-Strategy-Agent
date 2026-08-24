from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ..models import ForecastRequest, SiteConfig, TelemetrySnapshot, ensure_datetime, isoformat_seconds
from ..preparation.unit_normalizer import UnitNormalizer
from .cloud_toolkit_client import CloudDataToolkitClient


class TelemetrySnapshotAdapter:
    LOAD_FORMULA = "grid_total_active_power + active_power"
    LOAD_FORMULA_VERSION = "load_grid_plus_active_power_v2"

    def __init__(self, cloud_client: CloudDataToolkitClient | None = None) -> None:
        self.cloud_client = cloud_client or CloudDataToolkitClient()
        self.unit_normalizer = UnitNormalizer()

    def fetch(self, request: ForecastRequest, site_config: SiteConfig) -> TelemetrySnapshot:
        if self.cloud_client.available:
            snapshot = self._fetch_cloud_snapshot(request, site_config)
            if snapshot.has_realtime_data:
                return snapshot
            return snapshot
        warnings = [
            "Realtime telemetry is unavailable; forecast uses conservative fallback assumptions."
        ]
        if self.cloud_client.last_error:
            warnings.append(f"Cloud telemetry toolkit is unavailable: {self.cloud_client.last_error}")
        return TelemetrySnapshot(
            warnings=warnings,
        )

    def _fetch_cloud_snapshot(self, request: ForecastRequest, site_config: SiteConfig) -> TelemetrySnapshot:
        site_entity = self._telemetry_entity(request, site_config)
        telemetry_tables = site_config.telemetry_tables or {}
        metric_payloads: dict[str, dict[str, Any] | None] = {}
        rows: dict[str, dict[str, Any] | None] = {}
        warnings: list[str] = []

        rows["soc"] = self._fetch_metric_row(
            "soc",
            site_entity,
            metric_payloads,
            warnings,
            fields=["soc"],
            table=self._table_name(telemetry_tables, "soc"),
        )
        rows["ems_power"] = self._fetch_metric_row(
            "ems_power",
            site_entity,
            metric_payloads,
            warnings,
            fields=["grid_total_active_power"],
            table=self._table_name(telemetry_tables, "ems_power"),
        )
        rows["pv_power"] = self._fetch_metric_row(
            "pv_power",
            site_entity,
            metric_payloads,
            warnings,
            fields=["pv_total_power"],
            fallback_to_default=True,
            table=self._table_name(telemetry_tables, "pv_power"),
        )
        rows["pcs_power"] = self._fetch_metric_row(
            "pcs_power",
            site_entity,
            metric_payloads,
            warnings,
            fields=["pcs_grid_side_total_active_power", "pcs_isolated_side_total_active_power"],
            fallback_to_default=True,
            table=self._table_name(telemetry_tables, "pcs_power"),
        )
        rows["pcs_status"] = self._fetch_metric_row(
            "pcs_status",
            site_entity,
            metric_payloads,
            warnings,
            fields=["pcs_run_status"],
            table=self._table_name(telemetry_tables, "pcs_status") or self._table_name(telemetry_tables, "pcs_power"),
        )
        rows["pcs_mode"] = self._fetch_optional_mode_row(
            self._table_name(telemetry_tables, "pcs_status") or self._table_name(telemetry_tables, "pcs_power")
        )
        rows["grid_power"] = self._fetch_metric_row(
            "grid_power",
            site_entity,
            metric_payloads,
            warnings,
            fields=["grid_side_total_active_power"],
            table=self._table_name(telemetry_tables, "grid_power"),
            warn=False,
        )
        cabinet_row, cabinet_source = self._fetch_latest_cabinet_power(
            site_entity,
            site_config.timezone,
            self._table_list(telemetry_tables, "cabinet_status"),
        )
        rows["cabinet_power"] = cabinet_row

        timestamps = [
            self._row_time(row, site_config.timezone)
            for row in rows.values()
            if row is not None
        ]
        timestamps = [item for item in timestamps if item is not None]
        telemetry_time = max(timestamps) if timestamps else None
        telemetry_age_seconds = None
        if telemetry_time is not None:
            reference = request.normalized_generated_at(site_config.timezone)
            telemetry_age_seconds = max(0, int((reference - telemetry_time).total_seconds()))

        soc = self.unit_normalizer.percent_to_ratio(self._row_number(rows.get("soc"), "soc"))
        grid_total_kw = self._kw_from_row(rows.get("ems_power"), "grid_total_active_power")
        legacy_grid_kw = self._kw_from_row(rows.get("grid_power"), "grid_side_total_active_power")
        pv_total_kw = self._kw_from_row(rows.get("pv_power"), "pv_total_power")
        pcs_grid_side_kw = self._kw_from_row(rows.get("pcs_power"), "pcs_grid_side_total_active_power")
        pcs_isolated_side_kw = self._kw_from_row(rows.get("pcs_power"), "pcs_isolated_side_total_active_power")
        cabinet_total_active_kw = self._kw_from_row(rows.get("cabinet_power"), "total_active_power")
        pcs_status = self._row_number(rows.get("pcs_status"), "pcs_run_status")
        pcs_run_mode = self._row_number(rows.get("pcs_mode"), "pcs_run_mode")
        onoffgrid_switch_mode = self._row_number(rows.get("pcs_mode"), "onoffgrid_switch_mode")
        grid_mode = self._infer_grid_mode(
            pcs_run_mode=pcs_run_mode,
            onoffgrid_switch_mode=onoffgrid_switch_mode,
            isolated_side_kw=pcs_isolated_side_kw,
            grid_side_kw=pcs_grid_side_kw,
        )
        pcs_selection = self._select_pcs_by_grid_mode(
            grid_side_kw=pcs_grid_side_kw,
            isolated_side_kw=pcs_isolated_side_kw,
            grid_mode=grid_mode,
        )
        active_power_selection = self._select_load_active_power(
            grid_side_kw=pcs_grid_side_kw,
            isolated_side_kw=pcs_isolated_side_kw,
            cabinet_total_active_kw=cabinet_total_active_kw,
            grid_mode=grid_mode,
            site_config=site_config,
        )
        pcs_available = self._pcs_available(pcs_status)
        alarms: list[str] = []

        if grid_total_kw is None and legacy_grid_kw is not None:
            grid_total_kw = legacy_grid_kw
            warnings.append("EMS grid_total_active_power is unavailable; load formula uses grid meter grid_side_total_active_power fallback.")
        if pcs_selection["warning"]:
            warnings.append(str(pcs_selection["warning"]))
        if active_power_selection["warning"]:
            warnings.append(str(active_power_selection["warning"]))
        if pcs_status is None:
            warnings.append("PCS status is unavailable; PCS availability remains assumed until Builder telemetry validation.")
        elif not pcs_available:
            warnings.append(
                f"PCS availability is inferred from cloud pcs_status={int(pcs_status)}; site-specific status dictionary is not connected."
            )
            alarms.append(f"pcs_status={int(pcs_status)}")
            warnings.append("PCS status indicates the converter may be unavailable.")

        source_versions = [
            self.cloud_client.source_version(payload, f"{metric}_unavailable")
            for metric, payload in metric_payloads.items()
        ]
        if cabinet_source:
            source_versions.append(cabinet_source)
        if telemetry_time is None:
            warnings.append("Realtime telemetry rows are unavailable; forecast uses conservative fallback assumptions.")

        return TelemetrySnapshot(
            generated_at=isoformat_seconds(telemetry_time) if telemetry_time else None,
            soc=soc,
            current_grid_kw=grid_total_kw,
            current_pv_kw=pv_total_kw,
            current_pcs_kw=pcs_selection["value"],
            current_grid_total_kw=grid_total_kw,
            current_pv_total_kw=pv_total_kw,
            current_pv_active_kw=pv_total_kw,
            current_pcs_grid_side_kw=pcs_grid_side_kw,
            current_pcs_isolated_side_kw=pcs_isolated_side_kw,
            current_cabinet_total_active_kw=cabinet_total_active_kw,
            current_load_active_power_kw=active_power_selection["value"],
            load_active_power_source=active_power_selection["source"],
            load_formula_version=self.LOAD_FORMULA_VERSION,
            include_pv_in_load=False,
            pcs_power_mode=pcs_selection["mode"],
            pcs_power_source=pcs_selection["source"],
            pcs_available=pcs_available,
            alarms=alarms,
            telemetry_age_seconds=telemetry_age_seconds,
            source_version="|".join(["telemetry_snapshot_cloud_v1", *source_versions]),
            warnings=warnings,
        )

    def _fetch_metric_row(
        self,
        metric: str,
        site_entity: str,
        metric_payloads: dict[str, dict[str, Any] | None],
        warnings: list[str],
        fields: list[str] | None = None,
        fallback_to_default: bool = False,
        warn: bool = True,
        table: str | None = None,
    ) -> dict[str, Any] | None:
        if table:
            response, payload, row = self._fetch_latest_table_row(metric, table, fields or [])
            metric_payloads[metric] = payload
            if not response.get("ok"):
                if warn:
                    warnings.append(self._response_warning(metric, response))
                return None
            if not row and warn:
                warnings.append(f"Cloud telemetry metric {metric} returned no rows from configured table {table}.")
            return row

        response = self.cloud_client.get_data(
            metric,
            query_mode="latest",
            entity_id=site_entity,
            limit=1,
            **({"fields": fields} if fields else {}),
        )
        if not response.get("ok") and fields and fallback_to_default:
            response = self.cloud_client.get_data(
                metric,
                query_mode="latest",
                entity_id=site_entity,
                limit=1,
            )
        if not response.get("ok"):
            if warn:
                warnings.append(self._response_warning(metric, response))
            metric_payloads[metric] = None
            return None

        payload = response.get("data")
        if not self._payload_matches_site(payload, site_entity):
            if warn:
                table_name = self._payload_table(payload) or "unknown"
                warnings.append(
                    f"Cloud telemetry metric {metric} returned table {table_name}, which does not match site entity {site_entity}."
                )
            metric_payloads[metric] = None
            return None
        row = self.cloud_client.first_row(payload)
        metric_payloads[metric] = payload
        if not row and warn:
            warnings.append(f"Cloud telemetry metric {metric} returned no rows.")
        return row

    def _fetch_latest_table_row(
        self,
        metric: str,
        table: str,
        fields: list[str],
    ) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
        columns = ["ts", *[field for field in fields if field and field != "ts"]]
        response = self.cloud_client.handle(
            "query_timeseries",
            {
                "source": "tdengine_http",
                "database": "ems_cloud",
                "table": table,
                "time_field": "ts",
                "start_time": "1970-01-01T00:00:00Z",
                "end_time": "2100-01-01T00:00:00Z",
                "columns": columns,
                "limit": 1,
                "order": "DESC",
            },
        )
        if not response.get("ok"):
            return response, None, None
        payload = self._annotated_payload(response.get("data"), table, fields)
        return response, payload, self.cloud_client.first_row(payload)

    def _fetch_latest_cabinet_power(
        self,
        site_entity: str,
        timezone_name: str,
        configured_tables: list[str] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if configured_tables:
            return self._fetch_latest_cabinet_power_from_tables(configured_tables, timezone_name)

        metric_response = self.cloud_client.get_data(
            "cabinet_status",
            query_mode="latest",
            entity_id=site_entity,
            limit=1,
            fields=["total_active_power"],
        )
        if metric_response.get("ok"):
            payload = metric_response.get("data")
            if not self._payload_matches_site(payload, site_entity):
                return None, None
            return self.cloud_client.first_row(payload), self.cloud_client.source_version(
                payload, "cabinet_status_unavailable"
            )

        table_response = self.cloud_client.handle(
            "list_tables",
            {
                "source": "tdengine_http",
                "database": "ems_cloud",
                "table_kind": "all",
                "page": 1,
                "page_size": 1000,
            },
        )
        if not table_response.get("ok"):
            return None, None
        data = table_response.get("data") if isinstance(table_response.get("data"), dict) else {}
        pattern = self._entity_table_pattern(f"emu_{site_entity}")
        tables = [
            str(item.get("table_name"))
            for item in data.get("items", [])
            if isinstance(item, dict)
            and pattern.match(str(item.get("table_name", "")).lower())
        ]
        if not tables:
            return None, None

        return self._fetch_latest_cabinet_power_from_tables(tables, timezone_name)

    def _fetch_latest_cabinet_power_from_tables(
        self,
        tables: list[str],
        timezone_name: str,
    ) -> tuple[dict[str, Any] | None, str | None]:
        total = 0.0
        timestamps: list[datetime] = []
        used_tables: list[str] = []
        for table in tables:
            response = self.cloud_client.handle(
                "query_timeseries",
                {
                    "source": "tdengine_http",
                    "database": "ems_cloud",
                    "table": table,
                    "time_field": "ts",
                    "start_time": "1970-01-01T00:00:00Z",
                    "end_time": "2100-01-01T00:00:00Z",
                    "columns": ["ts", "total_active_power"],
                    "limit": 1,
                    "order": "DESC",
                },
            )
            if not response.get("ok"):
                continue
            payload = response.get("data")
            row = self.cloud_client.first_row(payload if isinstance(payload, dict) else None)
            value = self._kw_from_row(row, "total_active_power")
            if row is None or value is None:
                continue
            total += value
            used_tables.append(table)
            row_time = self._row_time(row, timezone_name)
            if row_time is not None:
                timestamps.append(row_time)

        if not used_tables:
            return None, None
        timestamp = max(timestamps) if timestamps else None
        row: dict[str, Any] = {"total_active_power": total}
        if timestamp is not None:
            row["ts"] = isoformat_seconds(timestamp)
        return row, f"tdengine_http:ems_cloud:{'+'.join(used_tables)}:total_active_power"

    def _fetch_optional_mode_row(self, table: str | None) -> dict[str, Any] | None:
        if not table:
            return None
        for field in ("pcs_run_mode", "onoffgrid_switch_mode"):
            response, _, row = self._fetch_latest_table_row("pcs_mode", table, [field])
            if response.get("ok") and row:
                return row
        return None

    @staticmethod
    def _telemetry_entity(request: ForecastRequest, site_config: SiteConfig) -> str:
        return str(site_config.telemetry_entity_id or request.site_id).strip().lower()

    @staticmethod
    def _table_name(tables: dict[str, Any], key: str) -> str | None:
        value = tables.get(key)
        if isinstance(value, str):
            text = value.strip()
            return text or None
        if isinstance(value, list):
            for item in value:
                text = str(item).strip()
                if text:
                    return text
        return None

    @staticmethod
    def _table_list(tables: dict[str, Any], key: str) -> list[str]:
        value = tables.get(key)
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []

    @staticmethod
    def _annotated_payload(data: Any, table: str, fields: list[str]) -> dict[str, Any] | None:
        if not isinstance(data, dict):
            return None
        payload = dict(data)
        payload.setdefault("source", "tdengine_http")
        payload.setdefault("database", "ems_cloud")
        payload["table"] = table
        payload["field"] = "+".join(fields) if fields else "value"
        return payload

    @staticmethod
    def _payload_table(payload: dict[str, Any] | None) -> str | None:
        if not isinstance(payload, dict):
            return None
        table = payload.get("table")
        return str(table) if table else None

    @classmethod
    def _payload_matches_site(cls, payload: dict[str, Any] | None, site_entity: str) -> bool:
        table = cls._payload_table(payload)
        if not table:
            return True
        return bool(cls._entity_table_pattern(site_entity).search(table.lower()))

    @staticmethod
    def _entity_table_pattern(site_entity: str) -> re.Pattern[str]:
        return re.compile(rf"(?:^|_){re.escape(site_entity.lower())}(?:_|$)")

    def _kw_from_row(self, row: dict[str, Any] | None, *fields: str) -> float | None:
        value = self._row_number(row, *fields)
        return self.unit_normalizer.power_to_kw(value)

    @staticmethod
    def _row_number(row: dict[str, Any] | None, *fields: str) -> float | None:
        if not row:
            return None
        candidate_fields: list[str] = []
        for field in fields:
            candidate_fields.extend([field, f"avg_{field}", f"mean_{field}", f"sum_{field}"])
        for field in candidate_fields:
            if field in row and row[field] is not None:
                try:
                    return float(row[field])
                except (TypeError, ValueError):
                    continue
        if fields:
            return None
        return CloudDataToolkitClient.first_numeric(row)

    @staticmethod
    def _select_load_active_power(
        grid_side_kw: float | None,
        isolated_side_kw: float | None,
        cabinet_total_active_kw: float | None,
        grid_mode: str,
        site_config: SiteConfig,
    ) -> dict[str, Any]:
        policy = site_config.load_power_policy or {}
        priority = policy.get("active_power_priority")
        if not isinstance(priority, list) or not priority:
            priority = ["cabinet_total_active_power", "pcs_by_grid_mode"]

        for source in priority:
            text = str(source).strip()
            if (
                text == "cabinet_total_active_power"
                and cabinet_total_active_kw is not None
                and abs(cabinet_total_active_kw) > 1e-9
            ):
                return {
                    "value": cabinet_total_active_kw,
                    "mode": f"{grid_mode}_cabinet_meter",
                    "source": "cabinet_total_active_power",
                    "warning": None,
                }
            if text == "pcs_by_grid_mode":
                selected = TelemetrySnapshotAdapter._select_pcs_by_grid_mode(
                    grid_side_kw=grid_side_kw,
                    isolated_side_kw=isolated_side_kw,
                    grid_mode=grid_mode,
                )
                if selected["value"] is not None:
                    return selected

        fallback = TelemetrySnapshotAdapter._select_pcs_by_grid_mode(
            grid_side_kw=grid_side_kw,
            isolated_side_kw=isolated_side_kw,
            grid_mode=grid_mode,
        )
        if fallback["value"] is not None:
            if cabinet_total_active_kw is not None and abs(cabinet_total_active_kw) <= 1e-9:
                fallback = dict(fallback)
                fallback["warning"] = (
                    "Cabinet meter total_active_power is zero; using PCS power by grid mode for load active_power."
                )
            return fallback
        if cabinet_total_active_kw is not None and abs(cabinet_total_active_kw) > 1e-9:
            return {
                "value": cabinet_total_active_kw,
                "mode": f"{grid_mode}_cabinet_meter_fallback",
                "source": "cabinet_total_active_power",
                "warning": "PCS side power is unavailable; using cabinet meter total_active_power as fallback.",
            }
        return {
            "value": None,
            "mode": "unknown",
            "source": None,
            "warning": None,
        }

    @staticmethod
    def _select_pcs_by_grid_mode(
        grid_side_kw: float | None,
        isolated_side_kw: float | None,
        grid_mode: str,
    ) -> dict[str, Any]:
        if grid_mode == "offgrid" and isolated_side_kw is not None:
            return {
                "value": isolated_side_kw,
                "mode": "offgrid",
                "source": "pcs_isolated_side_total_active_power",
                "warning": None,
            }
        if grid_mode == "ongrid" and grid_side_kw is not None:
            return {
                "value": grid_side_kw,
                "mode": "ongrid",
                "source": "pcs_grid_side_total_active_power",
                "warning": None,
            }
        if isolated_side_kw is not None and abs(isolated_side_kw) > 1e-9:
            return {
                "value": isolated_side_kw,
                "mode": "offgrid_inferred",
                "source": "pcs_isolated_side_total_active_power",
                "warning": "Grid mode status is unavailable; inferred offgrid from isolated-side PCS power.",
            }
        if grid_side_kw is not None:
            return {
                "value": grid_side_kw,
                "mode": "ongrid_inferred",
                "source": "pcs_grid_side_total_active_power",
                "warning": None,
            }
        return {
            "value": None,
            "mode": "unknown",
            "source": None,
            "warning": None,
        }

    @staticmethod
    def _infer_grid_mode(
        pcs_run_mode: float | None,
        onoffgrid_switch_mode: float | None,
        isolated_side_kw: float | None,
        grid_side_kw: float | None,
    ) -> str:
        for value in (pcs_run_mode, onoffgrid_switch_mode):
            if value is None:
                continue
            try:
                code = int(value)
            except (TypeError, ValueError):
                continue
            if code in {2, 4, 5}:
                return "offgrid"
            if code in {1, 3, 6}:
                return "ongrid"
        if isolated_side_kw is not None and abs(isolated_side_kw) > 1e-9:
            return "unknown"
        if grid_side_kw is not None:
            return "ongrid"
        return "unknown"

    @staticmethod
    def _response_warning(metric: str, response: dict[str, Any]) -> str:
        error = response.get("error") or {}
        message = error.get("message") or "unknown error"
        return f"Cloud telemetry metric {metric} query failed: {message}"

    @staticmethod
    def _row_time(row: dict[str, Any] | None, timezone_name: str) -> datetime | None:
        if not row:
            return None
        value = row.get("ts") or row.get("time") or row.get("_wstart")
        if value is None:
            return None
        return ensure_datetime(str(value), timezone_name)

    @staticmethod
    def _pcs_available(status: float | None) -> bool:
        if status is None:
            return True
        try:
            status_code = int(status)
        except (TypeError, ValueError):
            return True
        return status_code not in {0, -1, 99}
