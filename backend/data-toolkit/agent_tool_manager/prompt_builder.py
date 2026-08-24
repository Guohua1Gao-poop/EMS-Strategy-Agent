from __future__ import annotations

from pathlib import Path

from .manager import AgentToolManager


def build_router_prompt(root_dir: str | Path, template_path: str | Path | None = None) -> str:
    manager = AgentToolManager(root_dir)
    tools = manager.list_tools()
    tool_lines = []
    for item in tools:
        tags = ", ".join(item.get("tags", []))
        line = f"- {item['name']}: {item['summary']}"
        if item.get("description"):
            line += f"；{item['description']}"
        if tags:
            line += f"；标签: {tags}"
        tool_lines.append(line)

    template_file = Path(template_path) if template_path else Path(__file__).with_name("ROUTER_PROMPT_TEMPLATE_CN.md")
    template = template_file.read_text(encoding="utf-8")
    return template.replace("{{TOOL_LIST}}", "\n".join(tool_lines))
