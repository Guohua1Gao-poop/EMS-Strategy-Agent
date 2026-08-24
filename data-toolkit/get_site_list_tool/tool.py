from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_data_toolkit.adapters import MySQLAdapter
from agent_data_toolkit.config import load_config


SITE_LIST_SCHEMA = {
    "type": "function",
    "function": {
        "name": "get_site_list",
        "description": "获取根站点列表及根站点数量。",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}

TOOL_NAME = "get_site_list"
TOOL_SUMMARY = "获取根站点列表及根站点数量"
TOOL_DESCRIPTION = "一次调用直接返回 device_tree 中根节点对应的站点列表和根站点总数，不支持筛选、分页或搜索。"
TOOL_SPEC_FILE = "GET_SITE_LIST_TOOL_SPEC_CN.md"
TOOL_SCHEMA = SITE_LIST_SCHEMA


class SiteListTool:
    def __init__(self, adapter: MySQLAdapter, database: str) -> None:
        self.adapter = adapter
        self.database = database

    @classmethod
    def from_config(cls, config_path: str | Path, source_name: str = "mysql_main") -> "SiteListTool":
        config = load_config(config_path)
        source = config["sources"][source_name]
        return cls(MySQLAdapter(source_name, source), source["allowed_databases"][0])

    def get_site_list(self) -> dict[str, Any]:
        sql = """
SELECT
    roots.site_code,
    si.station_name,
    si.station_type,
    si.online_status,
    si.organization_name,
    si.primary_region,
    roots.root_device_count
FROM (
    SELECT
        MIN(site_code) AS site_code,
        LOWER(site_code) AS normalized_site_code,
        COUNT(*) AS root_device_count
    FROM device_tree
    WHERE parent_device_id = 'root'
      AND site_code IS NOT NULL
      AND site_code <> ''
    GROUP BY LOWER(site_code)
) roots
LEFT JOIN station_info si
  ON LOWER(si.station_id) = roots.normalized_site_code
ORDER BY roots.normalized_site_code
"""
        result = self.adapter.query_sql(self.database, sql, 1000)
        items = [
            {
                "site_code": row[0],
                "site_name": row[1],
                "station_type": row[2],
                "online_status": row[3],
                "organization_name": row[4],
                "primary_region": row[5],
                "root_device_count": row[6],
            }
            for row in result["rows"]
        ]
        return {"status": "success", "total": len(items), "items": items}

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        return self.get_site_list()
