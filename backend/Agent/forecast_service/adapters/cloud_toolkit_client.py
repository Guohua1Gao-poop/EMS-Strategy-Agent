from __future__ import annotations

import os
import json
import sys
from pathlib import Path
from typing import Any


class CloudDataToolkitClient:
    """Optional read-only boundary for the external cloud data toolkit.

    ForecastService should not know MySQL or TDengine details directly. This
    client keeps the production dependency optional and exposes semantic toolkit
    calls to the source adapters. Query failures are returned as structured
    responses so callers can downgrade to fallback data and record warnings.
    """

    def __init__(
        self,
        toolkit: object | None = None,
        toolkit_home: str | Path | None = None,
        config_path: str | Path | None = None,
    ) -> None:
        self._toolkit = toolkit
        self._tool_request_cls: Any | None = None
        self._toolkit_home = Path(toolkit_home) if toolkit_home else None
        self._config_path = Path(config_path) if config_path else None
        self._load_attempted = toolkit is not None
        self._last_error: str | None = None

    @property
    def available(self) -> bool:
        return self._ensure_loaded()

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def get_data(self, metric: str, **kwargs: Any) -> dict[str, Any]:
        args = {"metric": metric, **kwargs}
        return self.handle("get_data", args)

    def get_device_topology(self, site_code: str, **kwargs: Any) -> dict[str, Any]:
        args = {"site_code": site_code, **kwargs}
        return self.handle("get_device_topology", args)

    def handle(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        if not self._ensure_loaded():
            return {
                "ok": False,
                "data": None,
                "error": {
                    "code": "CloudToolkitUnavailable",
                    "message": self._last_error or "agent_data_toolkit is not configured.",
                },
                "meta": {},
            }

        assert self._toolkit is not None
        assert self._tool_request_cls is not None
        response = self._toolkit.handle(self._tool_request_cls(tool=tool, args=args))
        if hasattr(response, "to_dict"):
            return response.to_dict()
        return {
            "ok": bool(getattr(response, "ok", False)),
            "data": getattr(response, "data", None),
            "error": getattr(response, "error", None),
            "meta": getattr(response, "meta", {}),
        }

    def first_row(self, data: dict[str, Any] | None) -> dict[str, Any] | None:
        rows = self.rows_as_dicts(data)
        return rows[0] if rows else None

    @staticmethod
    def rows_as_dicts(data: dict[str, Any] | None) -> list[dict[str, Any]]:
        if not data:
            return []
        rows = data.get("rows") or []
        columns = data.get("columns") or []
        normalized: list[dict[str, Any]] = []
        for row in rows:
            if isinstance(row, dict):
                normalized.append(dict(row))
            elif isinstance(row, (list, tuple)):
                normalized.append(dict(zip(columns, row)))
            else:
                normalized.append({"value": row})
        return normalized

    @staticmethod
    def first_numeric(row: dict[str, Any] | None, excluded: set[str] | None = None) -> float | None:
        if not row:
            return None
        excluded = excluded or {"ts", "time", "_wstart"}
        for key, value in row.items():
            if key in excluded or value is None:
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def source_version(data: dict[str, Any] | None, fallback: str) -> str:
        if not data:
            return fallback
        parts = [
            data.get("source"),
            data.get("database"),
            data.get("table"),
            data.get("field"),
        ]
        values = [str(part) for part in parts if part]
        return ":".join(values) if values else fallback

    def _ensure_loaded(self) -> bool:
        if self._toolkit is not None and self._tool_request_cls is not None:
            return True
        if self._toolkit is not None and self._tool_request_cls is None:
            try:
                from agent_data_toolkit.models import ToolRequest

                self._tool_request_cls = ToolRequest
                return True
            except Exception as exc:  # pragma: no cover - defensive path
                self._last_error = self._sanitize_error(exc)
                return False
        if self._load_attempted:
            return False

        self._load_attempted = True
        try:
            config_path = self._resolve_config_path()
            toolkit_home = config_path.parent
            if str(toolkit_home) not in sys.path:
                sys.path.insert(0, str(toolkit_home))

            from agent_data_toolkit import DataQueryToolkit
            from agent_data_toolkit.config import load_config
            from agent_data_toolkit.models import ToolRequest

            config = load_config(config_path)
            self._toolkit = DataQueryToolkit(config)
            self._tool_request_cls = ToolRequest
            self._last_error = None
            return True
        except Exception as exc:
            self._last_error = self._sanitize_error(exc)
            return False

    def _resolve_config_path(self) -> Path:
        if self._config_path:
            return self._config_path.resolve()

        env_config = os.environ.get("AGENT_DATA_TOOLKIT_CONFIG")
        if env_config:
            return Path(env_config).resolve()

        home = self._toolkit_home
        env_home = os.environ.get("AGENT_DATA_TOOLKIT_HOME")
        if env_home:
            home = Path(env_home)
        if home:
            return (home / "toolkit_config.json").resolve()

        discovered = self._discover_toolkit_home()
        if discovered:
            return (discovered / "toolkit_config.json").resolve()

        raise FileNotFoundError(
            "agent_data_toolkit was not found. Set AGENT_DATA_TOOLKIT_HOME or AGENT_DATA_TOOLKIT_CONFIG."
        )

    def _discover_toolkit_home(self) -> Path | None:
        candidates: list[Path] = []
        for parent in Path(__file__).resolve().parents:
            for candidate in self._safe_iter_dirs(parent):
                if (
                    (candidate / "agent_data_toolkit" / "__init__.py").exists()
                    and (candidate / "toolkit_config.json").exists()
                ):
                    candidates.append(candidate)
        if not candidates:
            return None
        return sorted(candidates, key=self._candidate_score, reverse=True)[0]

    def _candidate_score(self, candidate: Path) -> tuple[int, int, str]:
        required_metrics = {
            "soc",
            "grid_power",
            "pv_power",
            "pcs_power",
            "site_configuration",
            "station_info",
        }
        preferred_metrics = {"pcs_status", "battery_power"}
        catalog = self._load_metric_catalog(candidate / "metric_catalog.json")
        metric_names = set(catalog)
        required_score = len(required_metrics & metric_names)
        preferred_score = len(preferred_metrics & metric_names)
        return (required_score, preferred_score, str(candidate))

    @staticmethod
    def _load_metric_catalog(path: Path) -> dict[str, Any]:
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            return payload if isinstance(payload, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _safe_iter_dirs(path: Path) -> list[Path]:
        try:
            return [item for item in path.iterdir() if item.is_dir()]
        except OSError:
            return []

    @staticmethod
    def _sanitize_error(exc: Exception) -> str:
        text = str(exc)
        if not text:
            return exc.__class__.__name__
        return text.replace("\\", "/")
