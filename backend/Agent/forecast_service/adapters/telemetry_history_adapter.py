from __future__ import annotations

from datetime import datetime, timedelta
import math
import statistics
from typing import Any

from ..models import ForecastRequest, SiteConfig, ensure_datetime
from ..preparation.unit_normalizer import UnitNormalizer
from .cloud_toolkit_client import CloudDataToolkitClient


class TelemetryHistoryAdapter:
    def __init__(self, cloud_client: CloudDataToolkitClient | None = None) -> None:
        self.cloud_client = cloud_client or CloudDataToolkitClient()
        self.unit_normalizer = UnitNormalizer()

    def fetch(
        self,
        request: ForecastRequest,
        site_config: SiteConfig,
        lookback_days: int = 30,
    ) -> list[dict[str, object]]:
        if not self.cloud_client.available:
            return []

        generated_at = request.normalized_generated_at(site_config.timezone)
        start = generated_at - timedelta(days=lookback_days)
        end = generated_at
        interval = self._interval(request.resolution_seconds)
        metric_rows: dict[str, list[dict[str, Any]]] = {}
        site_entity = str(site_config.telemetry_entity_id or request.site_id).strip().lower()
        telemetry_tables = site_config.telemetry_tables or {}

        metric_rows["ems_power"] = self._fetch_range_rows(
            "ems_power",
            site_entity,
            start,
            end,
            interval,
            fields=["grid_total_active_power"],
            table=self._table_name(telemetry_tables, "ems_power"),
        )
        metric_rows["pv_power"] = self._fetch_range_rows(
            "pv_power",
            site_entity,
            start,
            end,
            interval,
            fields=["pv_total_power"],
            fallback_to_default=True,
            table=self._table_name(telemetry_tables, "pv_power"),
        )
        metric_rows["pcs_power"] = self._fetch_range_rows(
            "pcs_power",
            site_entity,
            start,
            end,
            interval,
            fields=["pcs_grid_side_total_active_power", "pcs_isolated_side_total_active_power"],
            fallback_to_default=True,
            table=self._table_name(telemetry_tables, "pcs_power"),
        )
        cabinet_tables = self._table_list(telemetry_tables, "cabinet_status")
        metric_rows["cabinet_power"] = self._fetch_range_rows(
            "cabinet_power",
            site_entity,
            start,
            end,
            interval,
            fields=["total_active_power"],
            table=cabinet_tables[0] if cabinet_tables else None,
        )
        metric_rows["grid_power"] = self._fetch_range_rows(
            "grid_power",
            site_entity,
            start,
            end,
            interval,
            fields=["grid_side_total_active_power"],
            table=self._table_name(telemetry_tables, "grid_power"),
        )
        history = self._merge_history(metric_rows, site_config.timezone)
        return self._resample_history(history, request.resolution_seconds)

    def _fetch_range_rows(
        self,
        metric: str,
        site_entity: str,
        start: datetime,
        end: datetime,
        interval: str,
        fields: list[str] | None = None,
        fallback_to_default: bool = False,
        table: str | None = None,
    ) -> list[dict[str, Any]]:
        if table:
            response = self.cloud_client.handle(
                "query_timeseries",
                {
                    "source": "tdengine_http",
                    "database": "ems_cloud",
                    "table": table,
                    "time_field": "ts",
                    "start_time": generated_at_to_query(start),
                    "end_time": generated_at_to_query(end),
                    "columns": ["ts", *[field for field in (fields or []) if field and field != "ts"]],
                    "limit": 5000,
                    "order": "DESC",
                },
            )
            if not response.get("ok"):
                return []
            return self.cloud_client.rows_as_dicts(response.get("data") if isinstance(response.get("data"), dict) else None)

        response = self.cloud_client.get_data(
            metric,
            query_mode="range",
            entity_id=site_entity,
            start_time=generated_at_to_query(start),
            end_time=generated_at_to_query(end),
            aggregate="avg",
            interval=interval,
            limit=5000,
            **({"fields": fields} if fields else {}),
        )
        if not response.get("ok") and fields and fallback_to_default:
            response = self.cloud_client.get_data(
                metric,
                query_mode="range",
                entity_id=site_entity,
                start_time=generated_at_to_query(start),
                end_time=generated_at_to_query(end),
                aggregate="avg",
                interval=interval,
                limit=5000,
            )
        if not response.get("ok"):
            return []
        payload = response.get("data")
        if not self._payload_matches_site(payload, site_entity):
            return []
        return self.cloud_client.rows_as_dicts(payload)

    def _merge_history(
        self,
        metric_rows: dict[str, list[dict[str, Any]]],
        timezone_name: str,
    ) -> list[dict[str, object]]:
        buckets: dict[datetime, dict[str, float]] = {}
        for metric, rows in metric_rows.items():
            for row in rows:
                timestamp = self._row_time(row, timezone_name)
                if timestamp is None:
                    continue
                bucket = buckets.setdefault(timestamp, {})
                if metric == "ems_power":
                    self._put_kw(bucket, "grid_total_kw", row, "grid_total_active_power")
                elif metric == "grid_power":
                    self._put_kw(bucket, "grid_meter_kw", row, "grid_side_total_active_power")
                elif metric == "pv_power":
                    self._put_kw(bucket, "pv_total_kw", row, "pv_total_power")
                elif metric == "pcs_power":
                    self._put_kw(bucket, "pcs_grid_side_kw", row, "pcs_grid_side_total_active_power")
                    self._put_kw(bucket, "pcs_isolated_side_kw", row, "pcs_isolated_side_total_active_power")
                elif metric == "cabinet_power":
                    self._put_kw(bucket, "cabinet_total_active_kw", row, "total_active_power")

        history: list[dict[str, object]] = []
        for timestamp in sorted(buckets):
            values = buckets[timestamp]
            grid_kw = values.get("grid_total_kw")
            if grid_kw is None:
                grid_kw = values.get("grid_meter_kw")
            pv_kw = max(0.0, values.get("pv_total_kw", 0.0))
            active_power = self._select_load_active_power(values)
            if grid_kw is None and pv_kw <= 0 and active_power["value"] is None:
                continue

            load_kw = max(0.0, float(grid_kw or 0.0) + float(active_power["value"] or 0.0))
            history.append(
                {
                    "time": timestamp,
                    "load_kw": round(load_kw, 6),
                    "pv_kw": round(pv_kw, 6),
                    "load_source": active_power["source"] or "load_formula_grid_plus_active_power_v2",
                    "load_formula_version": "load_grid_plus_active_power_v2",
                    "include_pv_in_load": False,
                    "pv_source": "cloud_pv_history",
                }
            )
        return history

    def _resample_history(
        self,
        history: list[dict[str, object]],
        resolution_seconds: int,
    ) -> list[dict[str, object]]:
        if not history or resolution_seconds <= 0:
            return history

        buckets: dict[datetime, list[dict[str, object]]] = {}
        for row in history:
            timestamp = row.get("time")
            if not isinstance(timestamp, datetime):
                continue
            bucket_time = self._floor_time(timestamp, resolution_seconds)
            buckets.setdefault(bucket_time, []).append(row)

        resampled: list[dict[str, object]] = []
        for timestamp in sorted(buckets):
            rows = buckets[timestamp]
            load_values = self._numeric_values(rows, "load_kw")
            pv_values = self._numeric_values(rows, "pv_kw")
            if not load_values:
                continue
            sources = {
                str(row.get("load_source"))
                for row in rows
                if row.get("load_source")
            }
            resampled.append(
                {
                    "time": timestamp,
                    "load_kw": round(statistics.median(load_values), 6),
                    "pv_kw": round(statistics.median(pv_values), 6) if pv_values else 0.0,
                    "load_source": self._combined_source(sources),
                    "pv_source": "cloud_pv_history",
                    "sample_count": len(load_values),
                    "resample_method": "median_by_forecast_resolution",
                }
            )
        return resampled

    @staticmethod
    def _floor_time(value: datetime, resolution_seconds: int) -> datetime:
        midnight = value.replace(hour=0, minute=0, second=0, microsecond=0)
        elapsed = (value - midnight).total_seconds()
        floored = math.floor(elapsed / resolution_seconds) * resolution_seconds
        return midnight + timedelta(seconds=floored)

    @staticmethod
    def _numeric_values(rows: list[dict[str, object]], field: str) -> list[float]:
        values: list[float] = []
        for row in rows:
            value = row.get(field)
            if value is None:
                continue
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(numeric):
                values.append(numeric)
        return values

    @staticmethod
    def _combined_source(sources: set[str]) -> str:
        if "load_formula_grid_plus_cabinet_active_power_v2" in sources:
            return "load_formula_grid_plus_cabinet_active_power_v2"
        if "load_formula_grid_plus_pcs_isolated_side_v2" in sources:
            return "load_formula_grid_plus_pcs_isolated_side_v2"
        if "load_formula_grid_plus_pcs_grid_side_v2" in sources:
            return "load_formula_grid_plus_pcs_grid_side_v2"
        if "load_formula_grid_plus_active_power_v2" in sources:
            return "load_formula_grid_plus_active_power_v2"
        if "load_formula_grid_pv_selected_pcs_v1" in sources:
            return "load_formula_grid_pv_selected_pcs_v1"
        if sources:
            return "+".join(sorted(sources))
        return "historical_meter_or_proxy"

    def _put_kw(self, bucket: dict[str, float], target: str, row: dict[str, Any], *fields: str) -> None:
        value = self._kw_from_row(row, *fields)
        if value is not None:
            bucket[target] = value

    def _kw_from_row(self, row: dict[str, Any], *fields: str) -> float | None:
        value = self._row_number(row, *fields)
        return self.unit_normalizer.power_to_kw(value)

    @staticmethod
    def _row_number(row: dict[str, Any], *fields: str) -> float | None:
        candidate_fields: list[str] = []
        for field in fields:
            candidate_fields.extend([field, f"avg_{field}", f"mean_{field}", f"sum_{field}"])
        for field in candidate_fields:
            if field in row and row[field] is not None:
                try:
                    return float(row[field])
                except (TypeError, ValueError):
                    continue
        return None

    @staticmethod
    def _select_load_active_power(values: dict[str, float]) -> dict[str, object]:
        cabinet = values.get("cabinet_total_active_kw")
        if cabinet is not None and abs(cabinet) > 1e-9:
            return {
                "value": cabinet,
                "source": "load_formula_grid_plus_cabinet_active_power_v2",
            }
        isolated = values.get("pcs_isolated_side_kw")
        if isolated is not None and abs(isolated) > 1e-9:
            return {
                "value": isolated,
                "source": "load_formula_grid_plus_pcs_isolated_side_v2",
            }
        grid_side = values.get("pcs_grid_side_kw")
        if grid_side is not None:
            return {
                "value": grid_side,
                "source": "load_formula_grid_plus_pcs_grid_side_v2",
            }
        return {
            "value": None,
            "source": None,
        }

    @staticmethod
    def _row_time(row: dict[str, Any], timezone_name: str) -> datetime | None:
        value = row.get("ts") or row.get("time") or row.get("_wstart")
        if value is None:
            return None
        return ensure_datetime(str(value), timezone_name)

    @staticmethod
    def _interval(resolution_seconds: int) -> str:
        if resolution_seconds % 3600 == 0:
            return f"{max(1, resolution_seconds // 3600)}h"
        if resolution_seconds % 60 == 0:
            return f"{max(1, resolution_seconds // 60)}m"
        return f"{max(1, resolution_seconds)}s"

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
    def _payload_matches_site(payload: dict[str, Any] | None, site_entity: str) -> bool:
        if not isinstance(payload, dict):
            return True
        table = payload.get("table")
        if not table:
            return True
        text = str(table).lower()
        entity = site_entity.lower()
        return any(part == entity for part in text.split("_"))


def generated_at_to_query(value: datetime) -> str:
    return value.isoformat(timespec="seconds")
