import argparse
import json
from pathlib import Path

from agent_data_toolkit.config import load_config
from agent_data_toolkit.models import ToolRequest
from agent_data_toolkit.service import DataQueryToolkit


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent data toolkit CLI")
    parser.add_argument("--config", default="toolkit_config.json", help="Path to toolkit config JSON.")
    parser.add_argument("--tool", required=True, help="Tool name to invoke.")
    parser.add_argument(
        "--args",
        default="{}",
        help="JSON object string or path to a JSON file containing tool args.",
    )
    parser.add_argument("--args-file", default=None, help="Path to a JSON file containing tool args.")
    parser.add_argument("--request-id", default=None, help="Optional request id.")
    args = parser.parse_args()

    config = load_config(args.config)
    toolkit = DataQueryToolkit(config)

    if args.args_file:
        tool_args = json.loads(Path(args.args_file).read_text(encoding="utf-8"))
    else:
        args_value = args.args
        args_path = Path(args_value)
        if args_path.exists():
            tool_args = json.loads(args_path.read_text(encoding="utf-8"))
        else:
            tool_args = json.loads(args_value)

    request = ToolRequest(tool=args.tool, args=tool_args, request_id=args.request_id)
    response = toolkit.handle(request)
    print(json.dumps(response.to_dict(), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
