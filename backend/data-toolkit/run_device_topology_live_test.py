from pathlib import Path
import json

from agent_data_toolkit.config import load_config
from agent_data_toolkit.models import ToolRequest
from agent_data_toolkit.service import DataQueryToolkit


def main() -> None:
    toolkit = DataQueryToolkit(load_config(Path("toolkit_config.json")))
    response = toolkit.handle(
        ToolRequest(
            tool="get_device_topology",
            args={"site_code": "HFHYZHEMSV3", "include_children": True, "max_depth": 10},
        )
    )
    print(json.dumps(response.to_dict(), ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
