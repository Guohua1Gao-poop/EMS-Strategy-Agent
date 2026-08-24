from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent_tool_manager import AgentToolManager


def main() -> None:
    manager = AgentToolManager(Path(__file__).resolve().parent.parent)

    registry = manager.discover_tools()
    assert "get_device_quantity" in registry
    assert "get_device_topology" in registry
    assert "query_device_data" in registry

    tools = manager.list_tools()
    names = {item["name"] for item in tools}
    assert {"get_device_quantity", "get_device_topology", "query_device_data"} <= names

    spec = manager.get_tool_spec("get_device_quantity")
    assert spec["name"] == "get_device_quantity"
    assert "scope" in spec["content"]

    print("agent_tool_manager tests passed")


if __name__ == "__main__":
    main()
