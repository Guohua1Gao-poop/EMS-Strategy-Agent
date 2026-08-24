"""Main pipeline for data preparation, validation, MPC execution, and plotting."""

from __future__ import annotations

import traceback
from pathlib import Path

from tools.data_tool import export_input_json
from tools.mpc_tool import run_mpc_from_json
from tools.validator_tool import validate_input_json, validate_output_json
from tools.viz_tool import generate_charts


PV_PATH = Path("pv.xlsx")
LOAD_PATH = Path("load.xlsx")
PRICE_PATH = Path("price.xlsx")
INPUT_JSON_PATH = Path("data/processed/input.json")
OUTPUT_JSON_PATH = Path("data/processed/output.json")
PLOT_DIR = Path("data/processed/plots")

# MPC parameters you are likely to tune frequently.
SOC_INIT = 0.5
HORIZON = None
MODE = "profit"
TARGET_TERMINAL_SOC = 0.6
TERMINAL_SOC_HARD_MIN_RATIO = 0.98


def _log(message: str) -> None:
    print(f"[pipeline] {message}")


def run_pipeline() -> None:
    """Run the end-to-end workflow and stop immediately on failure."""

    try:
        _log("Step 1/5: data_tool started")
        input_json = export_input_json(
            pv_path=PV_PATH,
            load_path=LOAD_PATH,
            price_path=PRICE_PATH,
            output_path=INPUT_JSON_PATH,
        )
        _log(f"Step 1/5: data_tool completed -> {input_json}")

        _log("Step 2/5: validator started for input.json")
        input_result = validate_input_json(input_json)
        if not input_result.passed:
            raise RuntimeError(f"Input validation failed: {'; '.join(input_result.errors)}")
        _log("Step 2/5: validator passed for input.json")

        _log("Step 3/5: mpc_tool started")
        output_json = run_mpc_from_json(
            input_json_path=input_json,
            output_json_path=OUTPUT_JSON_PATH,
            soc_init=SOC_INIT,
            horizon=HORIZON,
            mode=MODE,
            target_terminal_soc=TARGET_TERMINAL_SOC,
            terminal_soc_hard_min_ratio=TERMINAL_SOC_HARD_MIN_RATIO,
        )
        _log(f"Step 3/5: mpc_tool completed -> {output_json}")

        _log("Step 4/5: validator started for output.json")
        output_result = validate_output_json(output_json)
        if not output_result.passed:
            raise RuntimeError(f"Output validation failed: {'; '.join(output_result.errors)}")
        _log("Step 4/5: validator passed for output.json")

        _log("Step 5/5: viz_tool started")
        plot_dir = generate_charts(
            input_json_path=input_json,
            output_json_path=output_json,
            output_dir=PLOT_DIR,
        )
        _log(f"Step 5/5: viz_tool completed -> {plot_dir}")
        _log("Pipeline finished successfully")

    except Exception as exc:
        _log(f"Pipeline stopped due to error: {exc}")
        _log(traceback.format_exc())
        raise


if __name__ == "__main__":
    run_pipeline()
