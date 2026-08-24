from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mpc import plot_output_json_file


def main() -> None:
    output_json = ROOT / "outputs" / "pipeline_demo" / "strategy_output.json"
    output_png = ROOT / "outputs" / "output_json_overview.png"
    saved = plot_output_json_file(output_json, output_png)
    print(f"plot={saved}")


if __name__ == "__main__":
    main()
