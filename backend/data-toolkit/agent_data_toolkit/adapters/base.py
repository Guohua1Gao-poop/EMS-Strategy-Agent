from abc import ABC, abstractmethod
from typing import Any


class BaseAdapter(ABC):
    def __init__(self, source_name: str, config: dict[str, Any]) -> None:
        self.source_name = source_name
        self.config = config

    @property
    def allowed_databases(self) -> list[str]:
        return self.config.get("allowed_databases", [])

    @abstractmethod
    def list_databases(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def list_tables(self, database: str, table_kind: str = "all") -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def describe_table(self, database: str, table: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def preview_table(
        self,
        database: str,
        table: str,
        limit: int,
        order_by: str | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def query_sql(self, database: str, sql: str, limit: int) -> dict[str, Any]:
        raise NotImplementedError
