from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any


class AgentToolManager:
    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.registry: dict[str, dict[str, Any]] = {}

    def discover_tools(self) -> dict[str, dict[str, Any]]:
        registry: dict[str, dict[str, Any]] = {}
        for metadata_path in sorted(self.root_dir.glob("*/metadata.json")):
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            tool_dir = metadata_path.parent
            metadata["tool_dir"] = str(tool_dir)
            metadata["metadata_path"] = str(metadata_path)
            metadata["spec_path"] = str((tool_dir / metadata["spec_file"]).resolve())
            metadata["schema"] = self._load_schema(metadata["entrypoint"], metadata["schema_attr"])
            registry[metadata["name"]] = metadata
        self.registry = registry
        return registry

    def list_tools(self) -> list[dict[str, Any]]:
        if not self.registry:
            self.discover_tools()
        return [
            {
                "name": item["name"],
                "summary": item["summary"],
                "description": item.get("description"),
                "tags": item.get("tags", []),
            }
            for item in self.registry.values()
        ]

    def get_tool_spec(self, tool_name: str) -> dict[str, Any]:
        metadata = self._get_tool(tool_name)
        spec_path = Path(metadata["spec_path"])
        return {
            "name": metadata["name"],
            "summary": metadata["summary"],
            "spec_file": str(spec_path),
            "content": spec_path.read_text(encoding="utf-8"),
        }

    def invoke_tool(self, tool_name: str, args: dict[str, Any], config_path: str = "toolkit_config.json") -> Any:
        metadata = self._get_tool(tool_name)
        tool_cls = self._load_attr(metadata["entrypoint"])
        factory_name = metadata.get("factory_method", "from_config")
        method_name = metadata.get("method", "invoke")

        if hasattr(tool_cls, factory_name):
            instance = getattr(tool_cls, factory_name)(config_path)
        else:
            instance = tool_cls()
        return getattr(instance, method_name)(**args)

    def _get_tool(self, tool_name: str) -> dict[str, Any]:
        if not self.registry:
            self.discover_tools()
        if tool_name not in self.registry:
            raise ValueError(f"Unknown tool: {tool_name}")
        return self.registry[tool_name]

    def _load_schema(self, entrypoint: str, schema_attr: str) -> Any:
        module_path, _class_name = entrypoint.split(":", 1)
        module = importlib.import_module(module_path)
        return getattr(module, schema_attr)

    @staticmethod
    def _load_attr(entrypoint: str) -> Any:
        module_path, attr_name = entrypoint.split(":", 1)
        module = importlib.import_module(module_path)
        return getattr(module, attr_name)
