from .controller import BESSMPCController
from .core import run_multiscale_schedule
from .ingest import (
    ParsedPriceWorkbook,
    ParsedPvLoadWorkbook,
    build_standardized_input_data,
    ingest_xlsx_to_input_data,
    ingest_xlsx_to_input_json,
    parse_price_workbook,
    parse_pv_load_workbook,
    validate_parsed_price_workbook,
    validate_parsed_pv_load_workbook,
)
from .intent_io import load_user_intent_from_json, user_intent_from_dict
from .model import MPCModel, build_mpc_model
from .schemas import (
    PipelineConfig,
    StandardizedInputData,
    StandardizedOutputData,
    load_input_json,
    load_output_json,
    save_input_json,
    save_output_json,
)
from .solver import solve_validated_input_data, solve_validated_input_json
from .simulator import simulate_receding_horizon
from .types import (
    BatteryConfig,
    ChargeWindowIntent,
    DischargeWindowIntent,
    ExportCapIntent,
    ForecastHorizon,
    MPCConfig,
    MPCStepResult,
    MPCWeights,
    PeakShavingIntent,
    ReferenceTrackingIntent,
    ReserveSOCIntent,
    SimulationResult,
    SelfConsumptionIntent,
    StepWindow,
    TerminalSOCTargetIntent,
    UserIntent,
)
from .validation import validate_input_data, validate_input_json, validate_output_data, validate_output_json
from .validation import (
    ValidationError,
    ValidationIssue,
    ValidationReport,
    input_validation_report_from_json,
    output_validation_report_from_json,
    validate_input_payload,
    validate_output_payload,
)

from .fallback import (
    FALLBACK_IDLE,
    FALLBACK_LAST_KNOWN_GOOD,
    FALLBACK_PV_SELF_CONSUMPTION,
    FallbackHandler,
    FallbackResult,
    FallbackStrategy,
    InstructionDebouncer,
    SafeMPCDispatcher,
    TimeoutSolver,
)
from .digital_twin import (
    ALL_SCENARIOS,
    SCENARIO_CLEAR_DAY,
    SCENARIO_CLOUDY_SURPRISE,
    SCENARIO_COMBINED_STRESS,
    SCENARIO_LOAD_SURGE,
    SCENARIO_NEGATIVE_PRICE_SURPRISE,
    SCENARIO_PRICE_SPIKE,
    AnnualSimulationResult,
    BenchmarkComparison,
    DigitalTwinResult,
    DigitalTwinStep,
    ForecastErrorModel,
    ScenarioConfig,
    compare_to_oracle,
    run_annual_simulation,
    run_digital_twin,
    run_oracle_benchmark,
)
from .guardrail import (
    FeasibilityCheck,
    GuardedMPCController,
    GuardrailExceededError,
    GuardrailReport,
    GuardrailViolation,
    check_instruction_feasibility,
    clip_to_hardware_limits,
    validate_mpc_result,
    validate_simulation_result,
)

try:
    from .pipeline import run_full_pipeline, run_simulation_from_input_json
except ModuleNotFoundError:
    run_full_pipeline = None
    run_simulation_from_input_json = None

try:
    from .plotting import plot_simulation_overview
except ModuleNotFoundError:
    plot_simulation_overview = None

try:
    from .visualization import plot_json_results
    from .visualization import plot_input_json, plot_input_json_file, plot_output_json, plot_output_json_file
except ModuleNotFoundError:
    plot_json_results = None
    plot_input_json = None
    plot_input_json_file = None
    plot_output_json = None
    plot_output_json_file = None

__all__ = [
    "BESSMPCController",
    "BatteryConfig",
    "ChargeWindowIntent",
    "FeasibilityCheck",
    "GuardedMPCController",
    "GuardrailExceededError",
    "GuardrailReport",
    "GuardrailViolation",
    "check_instruction_feasibility",
    "clip_to_hardware_limits",
    "DischargeWindowIntent",
    "ExportCapIntent",
    "ForecastHorizon",
    "MPCConfig",
    "MPCModel",
    "MPCStepResult",
    "MPCWeights",
    "ParsedPriceWorkbook",
    "ParsedPvLoadWorkbook",
    "PipelineConfig",
    "PeakShavingIntent",
    "StandardizedInputData",
    "StandardizedOutputData",
    "plot_simulation_overview",
    "plot_input_json",
    "plot_input_json_file",
    "plot_json_results",
    "plot_output_json",
    "plot_output_json_file",
    "ReferenceTrackingIntent",
    "ReserveSOCIntent",
    "SimulationResult",
    "SelfConsumptionIntent",
    "StepWindow",
    "TerminalSOCTargetIntent",
    "UserIntent",
    "ValidationError",
    "ValidationIssue",
    "ValidationReport",
    "build_standardized_input_data",
    "input_validation_report_from_json",
    "build_mpc_model",
    "ingest_xlsx_to_input_data",
    "ingest_xlsx_to_input_json",
    "load_input_json",
    "load_output_json",
    "output_validation_report_from_json",
    "parse_price_workbook",
    "parse_pv_load_workbook",
    "load_user_intent_from_json",
    "run_full_pipeline",
    "run_multiscale_schedule",
    "run_simulation_from_input_json",
    "save_input_json",
    "save_output_json",
    "solve_validated_input_data",
    "solve_validated_input_json",
    "simulate_receding_horizon",
    "user_intent_from_dict",
    "validate_mpc_result",
    "validate_simulation_result",
    "validate_parsed_price_workbook",
    "validate_parsed_pv_load_workbook",
    "validate_input_data",
    "validate_input_json",
    "validate_input_payload",
    "validate_output_data",
    "validate_output_json",
    "validate_output_payload",
]
