from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from agent_data_toolkit.adapters import MySQLAdapter
from agent_data_toolkit.config import load_config


DEVICE_TOPOLOGY_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_device_topology",
        "description": "获取指定站点或设备的完整设备拓扑树，包含父子关系、设备类型、角色、排序号以及可推断的索引信息。",
        "parameters": {
            "type": "object",
            "properties": {
                "site_code": {
                    "type": "string",
                    "description": "站点标识，如 client002 或 HFHYZHEMSV3。与 device_id 二选一。",
                },
                "device_id": {
                    "type": "string",
                    "description": "设备 ID，如 EMS_hfhyzhemsv3_1。如果提供，则返回以此设备为根的子树。",
                },
                "include_children": {
                    "type": "boolean",
                    "description": "是否递归包含所有子设备，默认 true。",
                },
                "include_parents": {
                    "type": "boolean",
                    "description": "是否向上包含父设备链，默认 false，仅当指定 device_id 时有效。",
                },
                "max_depth": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "最大递归深度，默认 10。",
                },
            },
            "oneOf": [
                {"required": ["site_code"]},
                {"required": ["device_id"]},
            ],
            "additionalProperties": False,
        },
    },
}

TOOL_NAME = "get_device_topology"
TOOL_SUMMARY = "获取站点或设备的完整设备拓扑树"
TOOL_DESCRIPTION = "返回设备父子关系、设备类型、角色、排序以及可推断的索引信息。"
TOOL_SPEC_FILE = "GET_DEVICE_TOPOLOGY_TOOL_SPEC_CN.md"
TOOL_SCHEMA = DEVICE_TOPOLOGY_SCHEMA


class DeviceTopologyTool:
    def __init__(self, adapter: MySQLAdapter, database: str) -> None:
        self.adapter = adapter
        self.database = database

    @classmethod
    def from_config(
        cls,
        config_path: str | Path,
        source_name: str = "mysql_main",
    ) -> "DeviceTopologyTool":
        config = load_config(config_path)
        source = config["sources"][source_name]
        database = source["allowed_databases"][0]
        return cls(MySQLAdapter(source_name, source), database)

    def get_device_topology(
        self,
        site_code: str | None = None,
        device_id: str | None = None,
        include_children: bool = True,
        include_parents: bool = False,
        max_depth: int = 10,
    ) -> dict[str, Any]:
        if not site_code and not device_id:
            return self._error("MISSING_REQUIRED_ARG", "site_code 和 device_id 必须提供一个", "请至少提供 site_code 或 device_id")
        if max_depth < 0:
            return self._error("INVALID_MAX_DEPTH", "max_depth 不能小于 0", "请传入大于等于 0 的 max_depth")

        normalized_site = site_code.lower() if site_code else None
        normalized_device_id = device_id.strip() if device_id else None
        rows = self.adapter.fetch_device_topology_rows(
            database=self.database,
            site_code=normalized_site,
            device_id=normalized_device_id,
            include_children=include_children,
            include_parents=include_parents,
            max_depth=max_depth,
        )
        if not rows:
            return self._error("TOPOLOGY_NOT_FOUND", "未找到符合条件的设备拓扑", "请确认 site_code 或 device_id 是否正确")

        normalized_rows = [self._normalize_topology_row(row) for row in rows]
        result_site_code = site_code or next((row["site_code"] for row in normalized_rows if row.get("site_code")), None)

        try:
            roots, included_ids = self._build_topology_forest(
                normalized_rows,
                requested_device_id=normalized_device_id,
                include_children=include_children,
                include_parents=include_parents,
                max_depth=max_depth,
            )
        except ValueError as exc:
            return self._error("TOPOLOGY_BUILD_FAILED", str(exc), "请检查设备树数据是否完整")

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

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        return self.get_device_topology(**kwargs)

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
                raise ValueError(f"设备 {requested_device_id} 不存在")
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
                include_children=include_children,
                strict_anchor=requested_device_id if not include_parents else None,
            )
            return [root], included_ids

        roots = [
            self._materialize_topology_node(
                root_id=row["device_id"],
                row_by_id=row_by_id,
                children_map=children_map,
                included_ids=included_ids,
                max_depth=max_depth,
                depth=0,
                include_children=include_children,
                strict_anchor=None,
            )
            for row in children_map.get("root", [])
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
        include_children: bool,
        strict_anchor: str | None,
    ) -> dict[str, Any]:
        row = row_by_id[root_id]
        siblings = children_map.get(row["parent_device_id"], [])
        sibling_index = next((idx for idx, item in enumerate(siblings) if item["device_id"] == root_id), 0)
        inferred_indices = self._infer_indices(row, sibling_index)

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

        node["children"] = [
            self._materialize_topology_node(
                root_id=child["device_id"],
                row_by_id=row_by_id,
                children_map=children_map,
                included_ids=included_ids,
                max_depth=max_depth,
                depth=depth + 1,
                include_children=include_children,
                strict_anchor=None,
            )
            for child in children_map.get(root_id, [])
        ]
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
    def _infer_indices(row: dict[str, Any], sibling_index: int) -> dict[str, Any]:
        device_id = str(row["device_id"])
        device_type = str(row.get("type") or "").upper()
        numeric_parts = [int(part) for part in device_id.split("_")[2:] if re.fullmatch(r"\d+", part)]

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
            else:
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
    def _error(code: str, message: str, hint: str) -> dict[str, Any]:
        return {
            "status": "error",
            "code": code,
            "message": message,
            "hint": hint,
        }
