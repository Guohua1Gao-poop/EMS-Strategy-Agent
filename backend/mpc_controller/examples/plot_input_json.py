from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mpc import plot_input_json_file


def main() -> None:
    input_json = ROOT / "examples" / "standardized_input_example.json"
    output_png = ROOT / "outputs" / "input_json_overview.png"
    saved = plot_input_json_file(input_json, output_png)
    print(f"plot={saved}")


if __name__ == "__main__":
    main()
