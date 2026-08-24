from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent_tool_manager.prompt_builder import build_router_prompt


def main() -> None:
    prompt = build_router_prompt(Path(__file__).resolve().parent.parent)
    assert "get_device_quantity" in prompt
    assert "get_device_topology" in prompt
    assert "query_device_data" in prompt
    assert "{{TOOL_LIST}}" not in prompt
    print("prompt_builder tests passed")


if __name__ == "__main__":
    main()
