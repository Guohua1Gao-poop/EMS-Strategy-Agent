from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from mpc import BatteryConfig, MPCWeights, PipelineConfig, run_full_pipeline


def main() -> None:
    battery = BatteryConfig(
        nominal_capacity_ah=200.0,
        nominal_voltage_v=500.0,
        soc_min=0.3,
        soc_max=0.95,
        charge_current_max_a=200.0,
        discharge_current_max_a=200.0,
        eta_charge=0.95,
        eta_discharge=0.95,
    )
    weights = MPCWeights(
        grid_energy_cost=80.0,
        throughput=0.0,
        smoothness=0.0,
        terminal_soc=5000.0,
        slack=500.0,
    )
    pipeline = PipelineConfig(
        initial_soc=0.45,
        coarse_horizon=96,
        coarse_dt_hours=0.25,
        fine_dt_hours=31.0 / 3600.0,
        grid_import_limit_kw=250.0,
        grid_export_limit_kw=250.0,
        coarse_solver="CLARABEL",
        fine_solver="CLARABEL",
        coarse_terminal_soc_target=0.8,
        coarse_terminal_soc_target_step=96,
        coarse_minimum_soc_from_step=90,
        coarse_minimum_soc_value=0.8,
    )
    artifacts = run_full_pipeline(
        price_xlsx_path=_resolve_existing_path(ROOT / "电价.xlsx", ROOT / "鐢典环.xlsx"),
        pv_load_xlsx_path=_resolve_existing_path(ROOT / "pvandload.xlsx"),
        output_dir=ROOT / "outputs" / "pipeline_demo",
        battery=battery,
        weights=weights,
        pipeline=pipeline,
    )
    for name, path in artifacts.items():
        print(f"{name}={path}")


def _resolve_existing_path(*candidates: Path) -> Path:
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(
        f"None of the expected input files were found: {', '.join(str(path) for path in candidates)}"
    )


if __name__ == "__main__":
    main()
