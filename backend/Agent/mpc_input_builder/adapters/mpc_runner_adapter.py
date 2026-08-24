from __future__ import annotations

import json
import os
import sys
import warnings
from pathlib import Path
from typing import Any

from ..models import MpcInputPackage, MpcRunResult
from ..engines import MpcControlAdapter, audit_mpc_schedule


class MpcRunnerAdapter:
    """Run the selected MPC engine from a package workspace."""

    def __init__(
        self,
        controller_root: str | Path | None = None,
        mpc_control_root: str | Path | None = None,
        engine: str | None = None,
    ) -> None:
        workspace_root = Path(__file__).resolve().parents[3]
        self.controller_root = self._resolve_legacy_controller_root(controller_root, workspace_root)
        self.mpc_control_adapter = MpcControlAdapter(
            mpc_control_root
            or os.getenv("MPC_CONTROL_ROOT")
            or workspace_root / "MPC_Control"
        )
        self.engine = self._normalize_engine(engine or os.getenv("MPC_ENGINE") or "legacy")

    def run(self, package: MpcInputPackage) -> MpcRunResult:
        if not package.input_json_path or not package.mpc_config_path or not package.run_workspace:
            return MpcRunResult(
                status="fail",
                input_validation={"status": "fail", "passed": False, "errors": ["Package paths are incomplete."]},
                errors=["Package paths are incomplete."],
            )

        if self.engine == "new":
            return self._run_new(package)
        return self._run_legacy(package, run_dual_compare=self.engine == "dual_compare")

    def _run_legacy(self, package: MpcInputPackage, *, run_dual_compare: bool = False) -> MpcRunResult:
        self._ensure_import_path()
        from tools.mpc_tool import run_mpc_from_json
        from tools.validator_tool import validate_input_json, validate_output_json

        input_result = validate_input_json(package.input_json_path)
        if not input_result.passed:
            result = MpcRunResult(
                status="fail",
                input_validation=input_result.to_dict(),
                errors=input_result.errors,
            )
            self._write_report(package, result)
            return result

        config = self._read_json(Path(package.mpc_config_path))
        output_path = Path(package.run_workspace) / "output.json"
        excel_path = Path(package.run_workspace) / "output.xlsx"
        solver_diagnostics_path = Path(package.run_workspace) / "solver_diagnostics.json"
        soc_init = float(config["soc_init"])
        soc_min = config.get("soc_min_default")
        soc_max = config.get("soc_max_default")
        if soc_min is not None:
            soc_min = min(float(soc_min), soc_init)
        if soc_max is not None:
            soc_max = max(float(soc_max), soc_init)

        try:
            with warnings.catch_warnings(record=True) as caught_warnings:
                warnings.simplefilter("always")
                # Build kwargs for the production legacy controller.
                mpc_kwargs = dict(
                    input_json_path=package.input_json_path,
                    output_json_path=output_path,
                    temp_excel_path=excel_path,
                    soc_init=soc_init,
                    soc_min=soc_min,
                    soc_max=soc_max,
                    horizon=config.get("horizon_steps"),
                    mode=str(config["mode"]),
                    target_terminal_soc=config.get("target_terminal_soc"),
                    terminal_soc_hard_min_ratio=config.get("terminal_soc_hard_min_ratio"),
                    p_ch_max_kw=config.get("p_ch_max_kw"),
                    p_dis_max_kw=config.get("p_dis_max_kw"),
                    p_grid_buy_max_kw=config.get("p_grid_buy_max_kw"),
                    p_grid_sell_max_kw=config.get("p_grid_sell_max_kw"),
                    demand_charge_rate=config.get("demand_charge_rate"),
                    negative_price_policy=config.get("negative_price_policy"),
                    self_consumption_policy=config.get("self_consumption_policy"),
                    pv_headroom_policy=config.get("pv_headroom_policy"),
                    profit_aggressiveness=config.get("profit_aggressiveness"),
                    mode_profile_path=config.get("mode_profile_path"),
                    per_step_settlement_price=config.get("per_step_settlement_price"),
                    reserve_soc_windows=config.get("reserve_soc_windows"),
                )
                run_mpc_from_json(**mpc_kwargs)
        except Exception as exc:
            error_msg = str(exc)
            # Islanding infeasibility is expected — provide actionable feedback
            if "infeasible" in error_msg.lower() and config.get("p_grid_buy_max_kw") == 0:
                result = MpcRunResult(
                    status="infeasible_islanding",
                    input_validation=input_result.to_dict(),
                    errors=[f"孤岛运行物理不可行: {error_msg[:200]}"],
                    warnings=[
                        "孤岛模式: 电池+光伏无法满足全天负荷。",
                        "建议切除非核心负荷，或接受部分时段停电。",
                    ],
                )
            else:
                result = MpcRunResult(
                    status="fail",
                    input_validation=input_result.to_dict(),
                    errors=[f"MPC runner failed: {exc}"],
                )
            self._write_report(package, result)
            return result

        solver_diagnostics = self._read_optional_json(solver_diagnostics_path)
        runtime_warnings = [str(item.message) for item in caught_warnings]
        if runtime_warnings:
            solver_diagnostics["runtime_warnings"] = runtime_warnings

        output_result = validate_output_json(output_path)
        physical_audit = audit_mpc_schedule(
            input_json_path=package.input_json_path,
            output_json_path=output_path,
            mpc_config_path=package.mpc_config_path,
            controller="legacy",
        )
        if physical_audit.get("status") != "pass":
            solver_diagnostics["physical_audit_errors"] = physical_audit.get("errors", [])
        solver_diagnostics["physical_audit"] = physical_audit

        dual_compare = None
        dual_warnings: list[str] = []
        if run_dual_compare:
            dual_compare = self._run_dual_compare(package, legacy_output_path=output_path)
            solver_diagnostics["dual_compare"] = dual_compare
            dual_warnings = [str(item) for item in dual_compare.get("warnings", [])]

        status = "pass" if output_result.passed else "fail"
        errors = [] if output_result.passed else list(output_result.errors)
        if physical_audit.get("status") != "pass":
            errors.extend(str(item) for item in physical_audit.get("errors", []))
            status = "fail"
        result = MpcRunResult(
            status=status,
            input_validation=input_result.to_dict(),
            output_validation=output_result.to_dict(),
            output_json_path=str(output_path),
            solver_diagnostics=solver_diagnostics,
            errors=errors,
            warnings=dual_warnings,
        )
        self._write_report(package, result)
        return result

    def _run_new(self, package: MpcInputPackage) -> MpcRunResult:
        self._ensure_import_path()
        from tools.validator_tool import validate_input_json, validate_output_json

        input_result = validate_input_json(package.input_json_path)
        if not input_result.passed:
            result = MpcRunResult(
                status="fail",
                input_validation=input_result.to_dict(),
                errors=input_result.errors,
            )
            self._write_report(package, result)
            return result

        new_result = self.mpc_control_adapter.run(
            package_input_json_path=package.input_json_path,
            package_mpc_config_path=package.mpc_config_path,
            run_workspace=package.run_workspace,
            compatible_output_name="output.json",
        )
        output_path = Path(str(new_result.compatible_output_path or ""))
        output_result = validate_output_json(output_path) if output_path.exists() else None
        status = "pass" if new_result.passed and output_result is not None and output_result.passed else "fail"
        errors = list(new_result.errors)
        if output_result is not None and not output_result.passed:
            errors.extend(output_result.errors)
        result = MpcRunResult(
            status=status,
            input_validation=input_result.to_dict(),
            output_validation=output_result.to_dict() if output_result is not None else new_result.output_validation,
            output_json_path=str(output_path) if output_path.exists() else None,
            solver_diagnostics={
                "engine": "mpc_control",
                "mpc_control": new_result.to_dict(),
                "physical_audit": new_result.physical_audit,
            },
            errors=errors,
            warnings=list(new_result.warnings),
        )
        self._write_report(package, result)
        return result

    def _run_dual_compare(self, package: MpcInputPackage, *, legacy_output_path: Path) -> dict[str, Any]:
        new_result = self.mpc_control_adapter.run(
            package_input_json_path=package.input_json_path,
            package_mpc_config_path=package.mpc_config_path,
            run_workspace=package.run_workspace,
            compatible_output_name="output_mpc_control_compatible.json",
        )
        compare = {
            "status": "pass" if new_result.passed else "warning",
            "primary_engine": "legacy",
            "shadow_engine": "mpc_control",
            "mpc_control": new_result.to_dict(),
            "warnings": list(new_result.warnings),
            "errors": list(new_result.errors),
        }
        if new_result.compatible_output_path:
            compare["metrics"] = self._compare_outputs(
                legacy_output_path=legacy_output_path,
                new_output_path=Path(new_result.compatible_output_path),
            )
        compare_path = Path(str(package.run_workspace)) / "mpc_engine_compare.json"
        compare_path.write_text(json.dumps(compare, ensure_ascii=False, indent=2), encoding="utf-8")
        compare["report_path"] = str(compare_path)
        return compare

    def _ensure_import_path(self) -> None:
        root = str(self.controller_root)
        if root not in sys.path:
            sys.path.insert(0, root)

    @staticmethod
    def _resolve_legacy_controller_root(
        controller_root: str | Path | None,
        workspace_root: Path,
    ) -> Path:
        candidates = [
            controller_root,
            os.getenv("MPC_LEGACY_CONTROLLER_ROOT"),
            os.getenv("MPC_CONTROLLER_ROOT"),
            workspace_root / "legacy_mpc_controller",
            workspace_root / "MPC控制器主体",
        ]
        for candidate in candidates:
            if not candidate:
                continue
            path = Path(candidate)
            if (path / "tools" / "mpc_tool.py").exists():
                return path
        return Path(controller_root or os.getenv("MPC_LEGACY_CONTROLLER_ROOT") or workspace_root / "legacy_mpc_controller")

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Expected JSON object in {path}")
        return payload

    @staticmethod
    def _read_optional_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _write_report(package: MpcInputPackage, result: MpcRunResult) -> None:
        if not package.run_workspace:
            return
        report_path = Path(package.run_workspace) / "mpc_run_report.json"
        result.report_path = str(report_path)
        report_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _normalize_engine(value: str) -> str:
        normalized = str(value or "").strip().lower()
        aliases = {
            "legacy": "legacy",
            "old": "legacy",
            "mpc_control": "new",
            "new": "new",
            "dual": "dual_compare",
            "dual_compare": "dual_compare",
            "shadow": "dual_compare",
        }
        return aliases.get(normalized, "legacy")

    @staticmethod
    def _compare_outputs(*, legacy_output_path: Path, new_output_path: Path) -> dict[str, Any]:
        legacy = MpcRunnerAdapter._read_json(legacy_output_path)
        new = MpcRunnerAdapter._read_json(new_output_path)
        legacy_records = legacy.get("records") if isinstance(legacy.get("records"), list) else []
        new_records = new.get("records") if isinstance(new.get("records"), list) else []
        n = min(len(legacy_records), len(new_records))
        if n < 1:
            return {"records_compared": 0}

        def series(records: list[Any], field: str) -> list[float]:
            values: list[float] = []
            for item in records[:n]:
                if not isinstance(item, dict):
                    values.append(0.0)
                    continue
                try:
                    values.append(float(item.get(field) or 0.0))
                except (TypeError, ValueError):
                    values.append(0.0)
            return values

        def max_abs(left: list[float], right: list[float]) -> float:
            return max(abs(a - b) for a, b in zip(left, right)) if left and right else 0.0

        def total(records: list[Any], field: str) -> float:
            return sum(series(records, field))

        return {
            "records_compared": n,
            "max_abs_soc_next_delta": max_abs(series(legacy_records, "SOC_next"), series(new_records, "SOC_next")),
            "max_abs_p_buy_delta_kw": max_abs(series(legacy_records, "P_buy_kw"), series(new_records, "P_buy_kw")),
            "max_abs_p_sell_delta_kw": max_abs(series(legacy_records, "P_sell_kw"), series(new_records, "P_sell_kw")),
            "max_abs_p_ch_delta_kw": max_abs(series(legacy_records, "P_ch_kw"), series(new_records, "P_ch_kw")),
            "max_abs_p_dis_delta_kw": max_abs(series(legacy_records, "P_dis_kw"), series(new_records, "P_dis_kw")),
            "legacy_total_buy_kw_steps": total(legacy_records, "P_buy_kw"),
            "new_total_buy_kw_steps": total(new_records, "P_buy_kw"),
            "legacy_total_sell_kw_steps": total(legacy_records, "P_sell_kw"),
            "new_total_sell_kw_steps": total(new_records, "P_sell_kw"),
        }
