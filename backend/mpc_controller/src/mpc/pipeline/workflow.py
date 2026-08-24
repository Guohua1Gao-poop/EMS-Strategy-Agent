from __future__ import annotations

from pathlib import Path

from ..ingest.xlsx import ingest_xlsx_to_input_data
from ..schemas.contracts import (
    PipelineConfig,
    StandardizedOutputData,
    load_input_json,
    save_input_json,
    save_output_json,
)
from ..solver import solve_validated_input_data
from ..types import BatteryConfig, MPCWeights
from ..validation.json_validation import (
    validate_input_data,
    validate_input_json,
    validate_output_data,
    validate_output_json,
)
from ..visualization.json_plotting import plot_json_results


def run_simulation_from_input_json(
    input_json_path: str | Path,
    output_json_path: str | Path,
) -> StandardizedOutputData:
    """Validate input JSON, run the MPC workflow, and save output JSON."""

    input_data = validate_input_json(input_json_path)
    output_data = validate_output_data(solve_validated_input_data(input_data))
    save_output_json(output_data, output_json_path)
    return output_data


def run_full_pipeline(
    price_xlsx_path: str | Path,
    pv_load_xlsx_path: str | Path,
    output_dir: str | Path,
    battery: BatteryConfig,
    weights: MPCWeights,
    pipeline: PipelineConfig,
) -> dict[str, Path]:
    """Run the full xlsx -> input json -> validation -> simulation -> output json -> plot flow."""

    output_root = Path(output_dir)
    input_json_path = output_root / "standardized_input.json"
    output_json_path = output_root / "strategy_output.json"
    plot_path = output_root / "strategy_overview.png"

    input_data = ingest_xlsx_to_input_data(
        price_xlsx_path=price_xlsx_path,
        pv_load_xlsx_path=pv_load_xlsx_path,
        battery=battery,
        weights=weights,
        pipeline=pipeline,
    )
    validate_input_data(input_data)
    save_input_json(input_data, input_json_path)
    input_data = load_input_json(input_json_path)
    output_data = run_simulation_from_input_json(input_json_path=input_json_path, output_json_path=output_json_path)
    validate_output_json(output_json_path)
    plot_json_results(input_data=input_data, output_data=output_data, output_path=plot_path)
    return {
        "input_json": input_json_path,
        "output_json": output_json_path,
        "plot": plot_path,
    }
