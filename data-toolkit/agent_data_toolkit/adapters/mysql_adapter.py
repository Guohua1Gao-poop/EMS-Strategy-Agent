from __future__ import annotations

from typing import Any

import pymysql

from .base import BaseAdapter
from ..sql_guard import apply_limit, ensure_read_only_sql


class MySQLAdapter(BaseAdapter):
    SYSTEM_DATABASES = {"information_schema", "mysql", "performance_schema", "sys"}

    def _connect(self, database: str | None = None):
        return pymysql.connect(
            host=self.config["host"],
            port=self.config.get("port", 3306),
            user=self.config["user"],
            password=self.config["password"],
            database=database,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.Cursor,
        )

    def _validate_database(self, database: str) -> None:
        if self.allowed_databases and database not in self.allowed_databases:
            raise ValueError(f"Database '{database}' is not allowed for source '{self.source_name}'.")

    def list_databases(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW DATABASES;")
                databases = [row[0] for row in cur.fetchall()]
        filtered = [
            db for db in databases if (not self.allowed_databases or db in self.allowed_databases) and db not in self.SYSTEM_DATABASES
        ]
        return [{"database": db} for db in filtered]

    def list_tables(self, database: str, table_kind: str = "all") -> list[dict[str, Any]]:
        self._validate_database(database)
        with self._connect(database=database) as conn:
            with conn.cursor() as cur:
                cur.execute("SHOW TABLES;")
                tables = [row[0] for row in cur.fetchall()]
        return [{"table_name": table, "table_kind": "table"} for table in tables]

    def describe_table(self, database: str, table: str) -> list[dict[str, Any]]:
        self._validate_database(database)
        with self._connect(database=database) as conn:
            with conn.cursor() as cur:
                cur.execute(f"DESCRIBE `{table}`;")
                rows = cur.fetchall()
        return [
            {
                "name": row[0],
                "type": row[1],
                "nullable": row[2] == "YES",
                "key": row[3],
                "default": row[4],
                "extra": row[5],
            }
            for row in rows
        ]

    def preview_table(
        self,
        database: str,
        table: str,
        limit: int,
        order_by: str | None = None,
    ) -> dict[str, Any]:
        self._validate_database(database)
        sql = f"SELECT * FROM `{table}`"
        if order_by:
            sql += f" ORDER BY {order_by}"
        sql += f" LIMIT {limit}"
        return self.query_sql(database, sql, limit)

    def query_sql(self, database: str, sql: str, limit: int) -> dict[str, Any]:
        self._validate_database(database)
        guarded_sql = apply_limit(ensure_read_only_sql(sql), limit)
        with self._connect(database=database) as conn:
            with conn.cursor() as cur:
                cur.execute(guarded_sql)
                rows = list(cur.fetchall())
                columns = [desc[0] for desc in cur.description] if cur.description else []
        return {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
        }

    def fetch_device_topology_rows(
        self,
        database: str,
        site_code: str | None,
        device_id: str | None,
        include_children: bool,
        include_parents: bool,
        max_depth: int,
    ) -> list[dict[str, Any]]:
        self._validate_database(database)
        params: list[Any] = []

        if device_id:
            if include_children:
                cte_sql = """
WITH RECURSIVE down_tree AS (
    SELECT
        dt.site_code,
        dt.device_id,
        dt.parent_device_id,
        dt.sort_no,
        0 AS depth
    FROM device_tree dt
    WHERE dt.device_id = %s

    UNION ALL

    SELECT
        child.site_code,
        child.device_id,
        child.parent_device_id,
        child.sort_no,
        down_tree.depth + 1 AS depth
    FROM device_tree child
    JOIN down_tree
      ON LOWER(child.site_code) = LOWER(down_tree.site_code)
     AND child.parent_device_id = down_tree.device_id
    WHERE down_tree.depth < %s
),
up_tree AS (
    SELECT
        dt.site_code,
        dt.device_id,
        dt.parent_device_id,
        dt.sort_no,
        0 AS depth
    FROM device_tree dt
    WHERE dt.device_id = %s

    UNION ALL

    SELECT
        parent.site_code,
        parent.device_id,
        parent.parent_device_id,
        parent.sort_no,
        up_tree.depth + 1 AS depth
    FROM device_tree parent
    JOIN up_tree
      ON LOWER(parent.site_code) = LOWER(up_tree.site_code)
     AND parent.device_id = up_tree.parent_device_id
    WHERE up_tree.depth < %s
),
selected_nodes AS (
    SELECT site_code, device_id, parent_device_id, sort_no, depth FROM down_tree
    UNION
    SELECT site_code, device_id, parent_device_id, sort_no, depth FROM up_tree WHERE %s = 1
)
SELECT
    selected_nodes.site_code,
    selected_nodes.device_id,
    selected_nodes.parent_device_id,
    selected_nodes.sort_no,
    di.device_name,
    di.type,
    di.role,
    selected_nodes.depth
FROM selected_nodes
LEFT JOIN device_info di
  ON LOWER(selected_nodes.site_code) = LOWER(di.site_code)
 AND selected_nodes.device_id = di.device_id
ORDER BY selected_nodes.depth, selected_nodes.sort_no, selected_nodes.device_id
"""
                params = [device_id, max_depth, device_id, max_depth, 1 if include_parents else 0]
            else:
                cte_sql = """
SELECT
    dt.site_code,
    dt.device_id,
    dt.parent_device_id,
    dt.sort_no,
    di.device_name,
    di.type,
    di.role,
    0 AS depth
FROM device_tree dt
LEFT JOIN device_info di
  ON LOWER(dt.site_code) = LOWER(di.site_code)
 AND dt.device_id = di.device_id
WHERE dt.device_id = %s
"""
                params = [device_id]
        else:
            cte_sql = """
WITH RECURSIVE site_tree AS (
    SELECT
        dt.site_code,
        dt.device_id,
        dt.parent_device_id,
        dt.sort_no,
        0 AS depth
    FROM device_tree dt
    WHERE LOWER(dt.site_code) = LOWER(%s)
      AND dt.parent_device_id = 'root'

    UNION ALL

    SELECT
        child.site_code,
        child.device_id,
        child.parent_device_id,
        child.sort_no,
        site_tree.depth + 1 AS depth
    FROM device_tree child
    JOIN site_tree
      ON LOWER(child.site_code) = LOWER(site_tree.site_code)
     AND child.parent_device_id = site_tree.device_id
    WHERE site_tree.depth < %s
)
SELECT
    site_tree.site_code,
    site_tree.device_id,
    site_tree.parent_device_id,
    site_tree.sort_no,
    di.device_name,
    di.type,
    di.role,
    site_tree.depth
FROM site_tree
LEFT JOIN device_info di
  ON LOWER(site_tree.site_code) = LOWER(di.site_code)
 AND site_tree.device_id = di.device_id
ORDER BY site_tree.depth, site_tree.sort_no, site_tree.device_id
"""
            params = [site_code, max_depth]

        with self._connect(database=database) as conn:
            with conn.cursor() as cur:
                cur.execute(cte_sql, params)
                rows = cur.fetchall()
                columns = [desc[0] for desc in cur.description] if cur.description else []

        return [dict(zip(columns, row)) for row in rows]
