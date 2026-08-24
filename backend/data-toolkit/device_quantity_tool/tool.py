from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_data_toolkit.adapters import MySQLAdapter
from agent_data_toolkit.config import load_config


DEVICE_QUANTITY_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_device_quantity",
        "description": "统计站点、设备或指定类型子设备数量。",
        "parameters": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["all_sites", "site", "device", "type"]},
                "site_code": {"type": "string"},
                "device_id": {"type": "string"},
                "device_type": {"type": "string"},
                "include_self": {"type": "boolean", "default": False},
            },
            "required": ["scope"],
            "additionalProperties": False,
        },
    },
}

TOOL_NAME = "get_device_quantity"
TOOL_SUMMARY = "统计站点、设备或指定类型子设备的数量"
TOOL_DESCRIPTION = "用于回答有几个站点、某站点有几个设备、某设备下有几个BMU等问题。"
TOOL_SPEC_FILE = "DEVICE_QUANTITY_TOOL_SPEC_CN.md"
TOOL_SCHEMA = DEVICE_QUANTITY_SCHEMA


class DeviceQuantityTool:
    def __init__(self, adapter: MySQLAdapter, database: str) -> None:
        self.adapter = adapter
        self.database = database

    @classmethod
    def from_config(cls, config_path: str | Path, source_name: str = "mysql_main") -> "DeviceQuantityTool":
        config = load_config(config_path)
        source = config["sources"][source_name]
        return cls(MySQLAdapter(source_name, source), source["allowed_databases"][0])

    def get_device_quantity(
        self,
        scope: str,
        site_code: str | None = None,
        device_id: str | None = None,
        device_type: str | None = None,
        include_self: bool = False,
    ) -> dict[str, Any]:
        if scope == "all_sites":
            sql = "SELECT COUNT(DISTINCT site_code) AS count FROM device_tree WHERE parent_device_id = 'root'"
            return self._run(sql, scope)
        if scope == "site":
            if not site_code:
                return self._error("MISSING_REQUIRED_ARG", "site_scope 需要 site_code", "请提供 site_code")
            sql = "SELECT COUNT(*) AS count FROM device_tree WHERE LOWER(site_code) = LOWER(%s)"
            return self._run(sql, scope, [site_code], site_code=site_code)
        if scope in {"device", "type"}:
            if not device_id:
                return self._error("MISSING_REQUIRED_ARG", "device_scope 需要 device_id", "请提供 device_id")
            if scope == "type" and not device_type:
                return self._error("MISSING_REQUIRED_ARG", "type_scope 需要 device_type", "请提供 device_type")
            sql = """
WITH RECURSIVE down_tree AS (
    SELECT dt.site_code, dt.device_id, dt.parent_device_id, 0 AS depth
    FROM device_tree dt
    WHERE dt.device_id = %s
    UNION ALL
    SELECT child.site_code, child.device_id, child.parent_device_id, down_tree.depth + 1
    FROM device_tree child
    JOIN down_tree ON LOWER(child.site_code) = LOWER(down_tree.site_code)
     AND child.parent_device_id = down_tree.device_id
)
SELECT COUNT(*) AS count
FROM down_tree dt
JOIN device_info di
  ON LOWER(dt.site_code) = LOWER(di.site_code)
 AND dt.device_id = di.device_id
WHERE (%s = 1 OR dt.depth > 0)
"""
            params: list[Any] = [device_id, 1 if include_self else 0]
            if scope == "type":
                sql += " AND UPPER(di.type) = UPPER(%s)"
                params.append(device_type)
            return self._run(sql, scope, params, device_id=device_id, device_type=device_type, include_self=include_self)
        return self._error("INVALID_SCOPE", "不支持的 scope", "scope 只能是 all_sites/site/device/type")

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        return self.get_device_quantity(**kwargs)

    def _run(self, sql: str, scope: str, params: list[Any] | None = None, **extra: Any) -> dict[str, Any]:
        if params:
            sql = sql % tuple(self._quote(v) for v in params)
        result = self.adapter.query_sql(self.database, sql, 1)
        count = result["rows"][0][0] if result["rows"] else 0
        return {"status": "success", "scope": scope, "count": int(count), **extra}

    @staticmethod
    def _quote(value: Any) -> str:
        if value is None:
            return "NULL"
        if isinstance(value, (int, float)):
            return str(value)
        return "'" + str(value).replace("'", "''") + "'"

    @staticmethod
    def _error(code: str, message: str, hint: str) -> dict[str, Any]:
        return {"status": "error", "code": code, "message": message, "hint": hint}
