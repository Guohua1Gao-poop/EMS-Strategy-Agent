import json
from pathlib import Path
from typing import Any


def load_config(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as file:
        config = json.load(file)
    config["__base_dir__"] = str(path.parent.resolve())
    return config
