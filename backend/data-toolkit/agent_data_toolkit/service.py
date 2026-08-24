from __future__ import annotations

import json
import re
from collections import defaultdict, deque
from pathlib import Path
from time import perf_counter
from typing import Any

from .adapters import MySQLAdapter, TDengineHTTPAdapter
from .models import ToolRequest, ToolResponse


class DataQueryToolkit:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.max_limit = config.get("defaults", {}).get("max_limit", 1000)
        self.preview_limit = config.get("defaults", {}).get("preview_limit", 5)
        self.query_limit = config.get("defaults", {}).get("query_limit", 100)
        self.sources = self._build_sources(config.get("sources", {}))
        self.metric_catalog = self._load_metric_catalog()
        self.metric_alias_index = self._build_metric_alias_index()

    def _build_sources(self, sources_config: dict[str, dict[str, Any]]):
        adapters = {}
        for source_name, source_config in sources_config.items():
            source_type = source_config["type"]
            if source_type == "mysql":
                adapters[source_name] = MySQLAdapter(source_name, source_config)
            elif source_type == "tdengine_http":
                adapters[source_name] = TDengineHTTPAdapter(source_name, source_config)
            else:
                raise ValueError(f"Unsupported source type: {source_type}")
        return adapters

    def _load_metric_catalog(self) -> dict[str, Any]:
        metric_catalog = self.config.get("metric_catalog")
        if isinstance(metric_catalog, dict):
            return metric_catalog

        metric_catalog_path = self.config.get("metric_catalog_path")
        if not metric_catalog_path:
            return {}

        base_dir = Path(self.config.get("__base_dir__", "."))
        path = (base_dir / metric_catalog_path).resolve()
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def _build_metric_alias_index(self) -> dict[str, str]:
        alias_index: dict[str, str] = {}
        for metric_name, metric_spec in self.metric_catalog.items():
            alias_index[metric_name.lower()] = metric_name
            for alias in metric_spec.get("aliases", []):
                alias_index[str(alias).lower()] = metric_name
        return alias_index

    def handle(self, request: ToolRequest) -> ToolResponse:
        started = perf_counter()
        try:
            data = self._dispatch(request.tool, request.args)
            elapsed_ms = int((perf_counter() - started) * 1000)
            return ToolResponse(
                ok=True,
                data=data,
                meta={"elapsed_ms": elapsed_ms},
                request_id=request.request_id,
            )
        except Exception as exc:
            elapsed_ms = int((perf_counter() - started) * 1000)
            return ToolResponse(
                ok=False,
                error={"code": exc.__class__.__name__, "message": str(exc)},
                meta={"elapsed_ms": elapsed_ms},
                request_id=request.request_id,
            )

    def _get_source(self, source_name: str):
        if source_name not in self.sources:
            raise ValueError(f"Unknown source: {source_name}")
        return self.sources[source_name]

    def _dispatch(self, tool: str, args: dict[str, Any]) -> Any:
        if tool == "list_sources":
            return self.list_sources()
        if tool == "list_databases":
            return self.list_databases(args["source"])
        if tool == "list_tables":
            return self.list_tables(
                args["source"],
                args["database"],
                args.get("table_kind", "all"),
                args.get("page", 1),
                args.get("page_size", 100),
            )
        if tool == "describe_table":
            return self.describe_table(args["source"], args["database"], args["table"])
        if tool == "preview_table":
            return self.preview_table(
                args["source"],
                args["database"],
                args["table"],
                args.get("limit", self.preview_limit),
                args.get("order_by"),
            )
        if tool == "query_sql":
            return self.query_sql(
                args["source"],
                args["database"],
                args["sql"],
                args.get("limit", self.query_limit),
            )
        if tool == "get_data":
            return self.get_data(args)
        if tool == "query_table":
            return self.query_table(args)
        if tool == "query_timeseries":
            return self.query_timeseries(args)
        if tool == "get_device_topology":
            return self.get_device_topology(
                site_code=args.get("site_code"),
                device_id=args.get("device_id"),
                include_children=args.get("include_children", True),
                include_parents=args.get("include_parents", False),
                max_depth=args.get("max_depth", 10),
                source_name=args.get("source", "mysql_main"),
                database=args.get("database", "emscloud"),
            )
        raise ValueError(f"Unsupported tool: {tool}")

    def list_sources(self) -> list[dict[str, Any]]:
        return [
            {
                "source": source_name,
                "type": adapter.config["type"],
                "allowed_databases": adapter.allowed_databases,
            }
            for source_name, adapter in self.sources.items()
        ]

    def list_databases(self, source_name: str) -> list[dict[str, Any]]:
        return self._get_source(source_name).list_databases()

    def list_tables(
        self,
        source_name: str,
        database: str,
        table_kind: str,
        page: int,
        page_size: int,
    ) -> dict[str, Any]:
        page_size = min(page_size, self.max_limit)
        tables = self._get_source(source_name).list_tables(database, table_kind=table_kind)
        start = max(page - 1, 0) * page_size
        end = start + page_size
        sliced = tables[start:end]
        return {
            "items": sliced,
            "page": page,
            "page_size": page_size,
            "has_more": end < len(tables),
            "total": len(tables),
        }

    def describe_table(self, source_name: str, database: str, table: str) -> dict[str, Any]:
        columns = self._get_source(source_name).describe_table(database, table)
        return {
            "database": database,
            "table": table,
            "columns": columns,
        }

    def preview_table(
        self,
        source_name: str,
        database: str,
        table: str,
        limit: int,
        order_by: str | None,
    ) -> dict[str, Any]:
        limit = min(limit, 20)
        result = self._get_source(source_name).preview_table(database, table, limit, order_by=order_by)
        return {
            "database": database,
            "table": table,
            **result,
        }

    def query_sql(self, source_name: str, database: str, sql: str, limit: int) -> dict[str, Any]:
        limit = min(limit, self.max_limit)
        result = self._get_source(source_name).query_sql(database, sql, limit)
        return {
            "database": database,
            **result,
        }

    def query_table(self, args: dict[str, Any]) -> dict[str, Any]:
        source_name = args["source"]
        database = args["database"]
        table = args["table"]
        columns = args.get("columns") or ["*"]
        filters = args.get("filters", [])
        order_by = args.get("order_by", [])
        limit = min(args.get("limit", self.query_limit), self.max_limit)
        offset = max(args.get("offset", 0), 0)

        select_clause = ", ".join(columns)
        where_parts = []
        for item in filters:
            field = item["field"]
            operator = item["op"].upper()
            value = self._format_value(item["value"], operator)
            if operator == "BETWEEN":
                where_parts.append(f"{field} BETWEEN {value[0]} AND {value[1]}")
            elif operator == "IN":
                where_parts.append(f"{field} IN ({', '.join(value)})")
            else:
                where_parts.append(f"{field} {operator} {value}")
        sql = f"SELECT {select_clause} FROM {table}"
        if where_parts:
            sql += " WHERE " + " AND ".join(where_parts)
        if order_by:
            ordering = ", ".join(f"{item['field']} {item.get('direction', 'ASC').upper()}" for item in order_by)
            sql += f" ORDER BY {ordering}"
        sql += f" LIMIT {limit} OFFSET {offset}"
        return self.query_sql(source_name, database, sql, limit)

    def query_timeseries(self, args: dict[str, Any]) -> dict[str, Any]:
        source_name = args["source"]
        database = args["database"]
        table = args["table"]
        time_field = args.get("time_field", "ts")
        columns = args.get("columns", [time_field])
        start_time = args["start_time"]
        end_time = args["end_time"]
        limit = min(args.get("limit", 500), 5000)
        order = args.get("order", "ASC").upper()
        aggregate = args.get("aggregate")
        interval = args.get("interval")

        select_clause = ", ".join(columns)
        if aggregate and interval:
            aggregated_columns = ", ".join(
                f"{aggregate.upper()}({column}) AS {aggregate.lower()}_{column}"
                for column in columns
                if column != time_field
            )
            select_clause = f"_wstart AS {time_field}"
            if aggregated_columns:
                select_clause += f", {aggregated_columns}"
            sql = (
                f"SELECT {select_clause} FROM {table} "
                f"WHERE {time_field} >= '{start_time}' AND {time_field} <= '{end_time}' "
                f"INTERVAL({interval})"
            )
        else:
            sql = (
                f"SELECT {select_clause} FROM {table} "
                f"WHERE {time_field} >= '{start_time}' AND {time_field} <= '{end_time}' "
                f"ORDER BY {time_field} {order}"
            )
        sql += f" LIMIT {limit}"
        return self.query_sql(source_name, database, sql, limit)

    def get_data(self, args: dict[str, Any]) -> dict[str, Any]:
        requested_metric = args["metric"]
        metric_name = self.metric_alias_index.get(str(requested_metric).lower())
        if not metric_name:
            raise ValueError(f"Unknown metric: {requested_metric}")
        query_mode = args.get("query_mode")
        filters = args.get("filters", [])
        fields = args.get("fields")
        source_hint = args.get("source_hint")
        entity_id = args.get("entity_id")
        limit = args.get("limit")

        metric_spec = self.metric_catalog[metric_name]

        category = metric_spec["category"]
        source = source_hint or metric_spec["source"]
        database = metric_spec["database"]
        query_mode = query_mode or metric_spec.get("default_query_mode", "latest")

        if category == "timeseries":
            return self._get_timeseries_metric(
                metric_name=metric_name,
                metric_spec=metric_spec,
                source=source,
                database=database,
                query_mode=query_mode,
                args=args,
                limit=limit,
                entity_id=entity_id,
                requested_fields=fields,
            )
        if category == "table":
            return self._get_table_metric(
                metric_name=metric_name,
                metric_spec=metric_spec,
                source=source,
                database=database,
                query_mode=query_mode,
                filters=filters,
                fields=fields,
                limit=limit,
                entity_id=entity_id,
            )
        raise ValueError(f"Unsupported metric category: {category}")

    def get_device_topology(
        self,
        site_code: str | None = None,
        device_id: str | None = None,
        include_children: bool = True,
        include_parents: bool = False,
        max_depth: int = 10,
        source_name: str = "mysql_main",
        database: str = "emscloud",
    ) -> dict[str, Any]:
        if not site_code and not device_id:
            raise ValueError("site_code or device_id must be provided")
        if max_depth < 0:
            raise ValueError("max_depth must be >= 0")

        adapter = self._get_source(source_name)
        if not hasattr(adapter, "fetch_device_topology_rows"):
            raise ValueError("get_device_topology requires a MySQL source")

        normalized_site = site_code.lower() if site_code else None
        normalized_device_id = device_id.strip() if device_id else None

        rows = adapter.fetch_device_topology_rows(
            database=database,
            site_code=normalized_site,
            device_id=normalized_device_id,
            include_children=include_children,
            include_parents=include_parents,
            max_depth=max_depth,
        )
        if not rows:
            raise ValueError("No topology data found for the given site_code or device_id")

        normalized_rows = [self._normalize_topology_row(row) for row in rows]
        site_candidates = [row["site_code"] for row in normalized_rows if row.get("site_code")]
        result_site_code = site_code or (site_candidates[0] if site_candidates else None)

        roots, included_ids = self._build_topology_forest(
            normalized_rows,
            requested_device_id=normalized_device_id,
            include_children=include_children,
            include_parents=include_parents,
            max_depth=max_depth,
        )
        if not roots:
            raise ValueError("Unable to construct topology roots from query result")

        if len(roots) == 1:
            root_payload: dict[str, Any] = roots[0]
        else:
            root_payload = {
                "device_id": "__virtual_root__",
                "device_name": result_site_code or "root",
                "type": "SITE",
                "role": None,
                "parent_device_id": None,
                "sort_no": 0,
                "children": roots,
            }

        return {
            "status": "success",
            "topology": {"root": root_payload},
            "site_code": result_site_code,
            "total_device_count": len(included_ids),
        }

    def _get_timeseries_metric(
        self,
        metric_name: str,
        metric_spec: dict[str, Any],
        source: str,
        database: str,
        query_mode: str,
        args: dict[str, Any],
        limit: int | None,
        entity_id: str | None,
        requested_fields: list[str] | None,
    ) -> dict[str, Any]:
        table, field = self._resolve_metric_target(metric_spec, source, database, entity_id=entity_id)
        time_field = metric_spec.get("time_field", "ts")
        order = args.get("order", metric_spec.get("default_order", "DESC"))
        selected_fields = [field]
        if requested_fields:
            selected_fields = requested_fields
        elif metric_spec.get("default_fields"):
            selected_fields = metric_spec["default_fields"]

        if time_field in selected_fields:
            selected_fields = [name for name in selected_fields if name != time_field]
        query_columns = [time_field, *selected_fields]

        if query_mode == "latest":
            query_args = {
                "source": source,
                "database": database,
                "table": table,
                "time_field": time_field,
                "start_time": metric_spec.get("default_start_time", "1970-01-01T00:00:00Z"),
                "end_time": metric_spec.get("default_end_time", "2100-01-01T00:00:00Z"),
                "columns": query_columns,
                "limit": 1,
                "order": order,
            }
        elif query_mode == "range":
            if "start_time" not in args or "end_time" not in args:
                raise ValueError("range query requires start_time and end_time")
            query_args = {
                "source": source,
                "database": database,
                "table": table,
                "time_field": time_field,
                "start_time": args["start_time"],
                "end_time": args["end_time"],
                "columns": query_columns,
                "limit": min(limit or metric_spec.get("default_limit", 100), 5000),
                "order": order,
            }
        else:
            raise ValueError(f"Unsupported query_mode for timeseries metric: {query_mode}")

        result = self.query_timeseries(query_args)
        return {
            "metric": metric_name,
            "query_mode": query_mode,
            "source": source,
            "database": database,
            "table": table,
            "field": field,
            **result,
        }

    def _get_table_metric(
        self,
        metric_name: str,
        metric_spec: dict[str, Any],
        source: str,
        database: str,
        query_mode: str,
        filters: list[dict[str, Any]],
        fields: list[str] | None,
        limit: int | None,
        entity_id: str | None,
    ) -> dict[str, Any]:
        if query_mode not in {"list", "latest", "snapshot"}:
            raise ValueError(f"Unsupported query_mode for table metric: {query_mode}")

        table = metric_spec["table"]
        query_filters = list(filters)
        entity_field = metric_spec.get("entity_field")
        if entity_id and entity_field:
            query_filters.append({"field": entity_field, "op": "=", "value": entity_id})

        query_args = {
            "source": source,
            "database": database,
            "table": table,
            "columns": fields or metric_spec.get("default_fields") or ["*"],
            "filters": query_filters,
            "limit": min(limit or metric_spec.get("default_limit", self.query_limit), self.max_limit),
            "offset": 0,
        }

        order_field = metric_spec.get("default_order_field")
        order_direction = metric_spec.get("default_order_direction")
        if order_field:
            query_args["order_by"] = [{"field": order_field, "direction": order_direction or "ASC"}]

        result = self.query_table(query_args)
        return {
            "metric": metric_name,
            "query_mode": query_mode,
            "source": source,
            "database": database,
            "table": table,
            **result,
        }

    def _resolve_metric_target(
        self,
        metric_spec: dict[str, Any],
        source: str,
        database: str,
        entity_id: str | None = None,
    ) -> tuple[str, str]:
        available = self.list_tables(source, database, "all", 1, self.max_limit)["items"]
        available_names = {item["table_name"] for item in available}
        table_candidates = metric_spec.get("table_candidates", [])
        field_candidates = metric_spec.get("field_candidates", [])

        resolved_tables = []
        for candidate in table_candidates:
            if "*" in candidate:
                prefix = candidate.split("*", 1)[0]
                resolved_tables.extend(sorted(name for name in available_names if name.startswith(prefix)))
            elif candidate in available_names:
                resolved_tables.append(candidate)

        if entity_id:
            entity_id_lower = entity_id.lower()
            resolved_tables.sort(key=lambda name: (entity_id_lower not in name.lower(), name))

        for table in resolved_tables:
            schema = self.describe_table(source, database, table)["columns"]
            column_names = [column["name"] for column in schema]
            for field in field_candidates:
                if field in column_names:
                    return table, field

        raise ValueError(f"Could not resolve table/field for metric spec in database '{database}'")

    def _build_topology_forest(
        self,
        rows: list[dict[str, Any]],
        requested_device_id: str | None,
        include_children: bool,
        include_parents: bool,
        max_depth: int,
    ) -> tuple[list[dict[str, Any]], set[str]]:
        row_by_id = {row["device_id"]: row for row in rows}
        children_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            children_map[row["parent_device_id"]].append(row)
        for siblings in children_map.values():
            siblings.sort(key=lambda item: (item.get("sort_no") is None, item.get("sort_no", 0), item["device_id"]))

        included_ids: set[str] = set()

        if requested_device_id:
            anchor = row_by_id.get(requested_device_id)
            if not anchor:
                raise ValueError(f"Device '{requested_device_id}' not found")
            root_id = requested_device_id
            if include_parents:
                current = anchor
                while current and current["parent_device_id"] in row_by_id:
                    current = row_by_id[current["parent_device_id"]]
                    root_id = current["device_id"]
            root = self._materialize_topology_node(
                root_id=root_id,
                row_by_id=row_by_id,
                children_map=children_map,
                included_ids=included_ids,
                max_depth=max_depth,
                depth=0,
                path=[],
                include_children=include_children,
                strict_anchor=requested_device_id if not include_parents else None,
            )
            return [root], included_ids

        root_rows = children_map.get("root", [])
        roots = [
            self._materialize_topology_node(
                root_id=row["device_id"],
                row_by_id=row_by_id,
                children_map=children_map,
                included_ids=included_ids,
                max_depth=max_depth,
                depth=0,
                path=[],
                include_children=include_children,
                strict_anchor=None,
            )
            for row in root_rows
        ]
        return roots, included_ids

    def _materialize_topology_node(
        self,
        root_id: str,
        row_by_id: dict[str, dict[str, Any]],
        children_map: dict[str, list[dict[str, Any]]],
        included_ids: set[str],
        max_depth: int,
        depth: int,
        path: list[str],
        include_children: bool,
        strict_anchor: str | None,
    ) -> dict[str, Any]:
        row = row_by_id[root_id]
        siblings = children_map.get(row["parent_device_id"], [])
        sibling_index = next((idx for idx, item in enumerate(siblings) if item["device_id"] == root_id), 0)
        inferred_indices = self._infer_indices(row, path, sibling_index)

        node = {
            "device_id": row["device_id"],
            "device_name": row["device_name"],
            "type": row["type"],
            "role": row["role"],
            "parent_device_id": row["parent_device_id"],
            "sort_no": row["sort_no"],
            "children": [],
        }
        if inferred_indices:
            node["inferred_indices"] = inferred_indices

        included_ids.add(root_id)
        if not include_children:
            return node
        if strict_anchor and root_id != strict_anchor and depth > 0:
            return node
        if depth >= max_depth:
            return node

        next_path = [*path, row["device_id"]]
        children = []
        for child in children_map.get(root_id, []):
            child_node = self._materialize_topology_node(
                root_id=child["device_id"],
                row_by_id=row_by_id,
                children_map=children_map,
                included_ids=included_ids,
                max_depth=max_depth,
                depth=depth + 1,
                path=next_path,
                include_children=include_children,
                strict_anchor=None,
            )
            children.append(child_node)
        node["children"] = children
        return node

    @staticmethod
    def _normalize_topology_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "site_code": str(row.get("site_code") or "").lower(),
            "device_id": row.get("device_id"),
            "device_name": row.get("device_name") or row.get("device_id"),
            "type": row.get("type"),
            "role": row.get("role"),
            "parent_device_id": row.get("parent_device_id") or "root",
            "sort_no": row.get("sort_no", 0),
        }

    @staticmethod
    def _infer_indices(row: dict[str, Any], path: list[str], sibling_index: int) -> dict[str, Any]:
        device_id = str(row["device_id"])
        device_type = str(row.get("type") or "").upper()
        parts = device_id.split("_")
        numeric_parts = []
        for part in parts[2:]:
            if re.fullmatch(r"\d+", part):
                numeric_parts.append(int(part))

        indices: dict[str, Any] = {}
        inferred_by_order = False

        if device_type == "EMS":
            if numeric_parts:
                indices["ems_index"] = max(numeric_parts[0] - 1, 0)
            else:
                indices["ems_index"] = sibling_index
                inferred_by_order = True
        elif device_type in {"CABINET", "CAB"}:
            if len(numeric_parts) >= 2:
                indices["cabinet_index"] = max(numeric_parts[1] - 4, 0)
            elif numeric_parts:
                indices["cabinet_index"] = max(numeric_parts[-1] - 1, 0)
            else:
                indices["cabinet_index"] = sibling_index
                inferred_by_order = True
        elif device_type == "EMU":
            if len(numeric_parts) >= 2:
                indices["cabinet_index"] = max(numeric_parts[1] - 4, 0)
            if len(numeric_parts) >= 3:
                indices["emu_index"] = max(numeric_parts[2] - 1, 0)
            else:
                indices["emu_index"] = sibling_index
                inferred_by_order = True
        elif device_type == "BMS":
            if len(numeric_parts) >= 2:
                indices["cabinet_index"] = max(numeric_parts[1] - 4, 0)
            if len(numeric_parts) >= 4:
                indices["bmu_common_index"] = max(numeric_parts[3] - 2, 0)
            else:
                indices["bmu_common_index"] = sibling_index
                inferred_by_order = True
        elif device_type == "PCS":
            if len(numeric_parts) >= 2:
                indices["cabinet_index"] = max(numeric_parts[1] - 4, 0)
            if len(numeric_parts) >= 4:
                indices["pcs_index"] = max(numeric_parts[3] - 3, 0)
            else:
                indices["pcs_index"] = sibling_index
                inferred_by_order = True
        elif device_type in {"METER", "GRID_METER"}:
            if len(numeric_parts) >= 4:
                indices["grid_meter_index"] = max(numeric_parts[3] - 1, 0)
            elif numeric_parts:
                indices["grid_meter_index"] = sibling_index
                inferred_by_order = True
        elif device_type in {"INVERTER", "PV"}:
            if len(numeric_parts) >= 3:
                indices["pv_index"] = max(numeric_parts[2] - 3, 0)
            else:
                indices["pv_index"] = sibling_index
                inferred_by_order = True
        elif device_type == "PVCON":
            if numeric_parts:
                indices["pvcon_index"] = max(numeric_parts[-1] - 1, 0)
            else:
                indices["pvcon_index"] = sibling_index
                inferred_by_order = True
        elif device_type == "TMS":
            if numeric_parts:
                indices["tms_index"] = max(numeric_parts[-1] - 1, 0)
            else:
                indices["tms_index"] = sibling_index
                inferred_by_order = True

        if inferred_by_order:
            indices["inferred_by_order"] = True
        return indices

    @staticmethod
    def _format_value(value: Any, operator: str):
        if operator == "BETWEEN":
            if not isinstance(value, list) or len(value) != 2:
                raise ValueError("BETWEEN filters require a list of two values.")
            return tuple(DataQueryToolkit._quote(v) for v in value)
        if operator == "IN":
            if not isinstance(value, list) or not value:
                raise ValueError("IN filters require a non-empty list.")
            return [DataQueryToolkit._quote(v) for v in value]
        return DataQueryToolkit._quote(value)

    @staticmethod
    def _quote(value: Any) -> str:
        if value is None:
            return "NULL"
        if isinstance(value, (int, float)):
            return str(value)
        text = str(value).replace("'", "''")
        return f"'{text}'"
