from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolRequest:
    tool: str
    args: dict[str, Any]
    request_id: str | None = None


@dataclass
class ToolResponse:
    ok: bool
    data: Any = None
    error: dict[str, Any] | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    request_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "data": self.data,
            "error": self.error,
            "meta": self.meta,
            "request_id": self.request_id,
        }
