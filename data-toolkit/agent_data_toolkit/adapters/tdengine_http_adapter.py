from __future__ import annotations

import json
from typing import Any

import requests
from requests.auth import HTTPBasicAuth

from .base import BaseAdapter
from ..sql_guard import apply_limit, ensure_read_only_sql


class TDengineHTTPAdapter(BaseAdapter):
    SYSTEM_DATABASES = {"information_schema", "performance_schema", "log"}

    def _request(self, sql: str, database: str | None = None) -> dict[str, Any]:
        url = self.config["base_url"]
        if database:
            url = f"{url}/{database}"

        response = requests.post(
            url,
            data=sql,
            auth=HTTPBasicAuth(self.config["user"], self.config["password"]),
            timeout=self.config.get("timeout_seconds", 20),
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 0:
            raise RuntimeError(f"TDengine HTTP query failed: {json.dumps(payload, ensure_ascii=False)}")
        return payload

    def _validate_database(self, database: str) -> None:
        if self.allowed_databases and database not in self.allowed_databases:
            raise ValueError(f"Database '{database}' is not allowed for source '{self.source_name}'.")

    def _rows(self, sql: str, database: str | None = None) -> list[list[Any]]:
        return self._request(sql, database=database).get("data", [])

    def list_databases(self) -> list[dict[str, Any]]:
        databases = [row[0] for row in self._rows("SHOW DATABASES;")]
        filtered = [
            db for db in databases if (not self.allowed_databases or db in self.allowed_databases) and db not in self.SYSTEM_DATABASES
        ]
        return [{"database": db} for db in filtered]

    def list_tables(self, database: str, table_kind: str = "all") -> list[dict[str, Any]]:
        self._validate_database(database)
        results: list[dict[str, Any]] = []
        if table_kind in {"all", "stable"}:
            for row in self._rows("SHOW STABLES;", database=database):
                results.append({"table_name": row[0], "table_kind": "stable"})
        if table_kind in {"all", "table"}:
            for row in self._rows("SHOW TABLES;", database=database):
                results.append({"table_name": row[0], "table_kind": "table"})
        return results

    def describe_table(self, database: str, table: str) -> list[dict[str, Any]]:
        self._validate_database(database)
        rows = self._rows(f"DESCRIBE {table};", database=database)
        return [
            {
                "name": row[0],
                "type": row[1],
                "length": row[2],
                "note": row[3],
                "compress": row[4],
                "encode": row[5],
                "level": row[6],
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
        sql = f"SELECT * FROM {table}"
        if order_by:
            sql += f" ORDER BY {order_by}"
        sql += f" LIMIT {limit}"
        return self.query_sql(database, sql, limit)

    def query_sql(self, database: str, sql: str, limit: int) -> dict[str, Any]:
        self._validate_database(database)
        guarded_sql = apply_limit(ensure_read_only_sql(sql), limit)
        payload = self._request(guarded_sql, database=database)
        columns = [column[0] for column in payload.get("column_meta", [])]
        rows = payload.get("data", [])
        return {
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
        }
