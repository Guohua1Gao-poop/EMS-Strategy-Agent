from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any

from .physical_audit import audit_mpc_schedule


@dataclass
class MpcControlRunResult:
    status: str
    input_json_path: str | None = None
    standardized_output_path: str | None = None
    compatible_output_path: str | None = None
    report_path: str | None = None
    input_validation: dict[str, Any] = field(default_factory=dict)
    output_validation: dict[str, Any] = field(default_factory=dict)
    physical_audit: dict[str, Any] = field(default_factory=dict)
    solver_summary: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.status == "pass"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "input_json_path": self.input_json_path,
            "standardized_output_path": self.standardized_output_path,
            "compatible_output_path": self.compatible_output_path,
            "report_path": self.report_path,
            "input_validation": self.input_validation,
            "output_validation": self.output_validation,
            "physical_audit": self.physical_audit,
            "solver_summary": self.solver_summary,
            "warnings": self.warnings,
            "errors": self.errors,
        }


class MpcControlAdapter:
    """Adapter from Agent legacy MPC package files to the modular MPC_Control engine."""

    DEFAULT_NOMINAL_VOLTAGE_V = 500.0

    def __init__(self, controller_root: str | Path | None = None) -> None:
        workspace_root = Path(__file__).resolve().parents[3]
        self.controller_root = Path(controller_root or os.getenv("MPC_CONTROL_ROOT") or workspace_root / "MPC_Control")

    def run(
        self,
        *,
        package_input_json_path: str | Path,
        package_mpc_config_path: str | Path,
        run_workspace: str | Path,
        compatible_output_name: str = "output_mpc_control_compatible.json",
    ) -> MpcControlRunResult:
        run_root = Path(run_workspace)
        result = MpcControlRunResult(status="fail")
        try:
            self._ensure_import_path()
            from mpc.schemas.contracts import save_input_json
            from mpc.schemas.contracts import save_output_json
            from mpc.solver import solve_validated_input_json
            from mpc.validation.json_validation import (
                input_validation_report_from_json,
                output_validation_report_from_json,
            )

            legacy_input = self._read_json(Path(package_input_json_path))
            config = self._read_json(Path(package_mpc_config_path))
            standardized_input = self._build_standardized_input(legacy_input, config)
            standardized_input_path = run_root / "mpc_control_input.json"
            standardized_output_path = run_root / "mpc_control_output.json"
            compatible_output_path = run_root / compatible_output_name

            save_input_json(standardized_input, standardized_input_path)
            input_report = input_validation_report_from_json(standardized_input_path)
            result.input_json_path = str(standardized_input_path)
            result.input_validation = self._validation_report_to_dict(input_report)
            if not input_report.is_valid:
                result.errors.extend(self._validation_errors(input_report))
                self._write_report(run_root, result)
                return result

            output_data = solve_validated_input_json(standardized_input_path)
            save_output_json(output_data, standardized_output_path)
            output_report = output_validation_report_from_json(standardized_output_path)
            result.standardized_output_path = str(standardized_output_path)
            result.output_validation = self._validation_report_to_dict(output_report)
            if not output_report.is_valid:
                result.errors.extend(self._validation_errors(output_report))

            compatible_payload = self._to_legacy_compatible_payload(
                legacy_input=legacy_input,
                config=config,
                standardized_output=output_data.to_dict(),
            )
            compatible_output_path.write_text(
                json.dumps(compatible_payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            result.compatible_output_path = str(compatible_output_path)
            result.solver_summary = dict(output_data.summary)
            result.physical_audit = audit_mpc_schedule(
                input_json_path=package_input_json_path,
                output_json_path=compatible_output_path,
                mpc_config_path=package_mpc_config_path,
                controller="mpc_control",
            )
            if result.physical_audit.get("status") != "pass":
                result.errors.extend(str(item) for item in result.physical_audit.get("errors", []))
            result.warnings.extend(self._compatibility_warnings(standardized_input.metadata))
            result.warnings.extend(str(item) for item in result.physical_audit.get("warnings", []))
            result.status = "pass" if not result.errors else "fail"
            self._write_report(run_root, result)
            return result
        except Exception as exc:
            result.errors.append(f"MPC_Control adapter failed: {exc}")
            self._write_report(run_root, result)
            return result

    def _ensure_import_path(self) -> None:
        root = str(self.controller_root / "src")
        if root not in sys.path:
            sys.path.insert(0, root)

    def _build_standardized_input(self, legacy_input: dict[str, Any], config: dict[str, Any]):
        self._ensure_import_path()
        from mpc.schemas.contracts import INPUT_SCHEMA_VERSION, PipelineConfig, StandardizedInputData
        from mpc.types import BatteryConfig, MPCWeights

        records = legacy_input.get("records")
        if not isinstance(records, list) or not records:
            raise ValueError("legacy input records are missing.")
        config_horizon = int(config.get("horizon_steps") or len(records))
        records = records[:config_horizon]

        dt_hours = self._infer_dt_hours(records)
        battery_capacity_kwh = self._positive_float(config.get("battery_capacity_kwh")) or 100.0
        nominal_voltage_v = self._positive_float(config.get("nominal_voltage_v")) or self.DEFAULT_NOMINAL_VOLTAGE_V
        nominal_capacity_ah = self._positive_float(config.get("nominal_capacity_ah"))
        if nominal_capacity_ah is None:
            nominal_capacity_ah = battery_capacity_kwh * 1000.0 / nominal_voltage_v

        soc_init = float(config["soc_init"])
        soc_min = self._float_or_none(config.get("soc_min_default"))
        soc_max = self._float_or_none(config.get("soc_max_default"))
        if soc_min is None:
            soc_min = 0.2
        if soc_max is None:
            soc_max = 1.0
        soc_min = min(float(soc_min), soc_init)
        soc_max = max(float(soc_max), soc_init)

        p_ch_max_kw = self._positive_float(config.get("p_ch_max_kw")) or 50.0
        p_dis_max_kw = self._positive_float(config.get("p_dis_max_kw")) or 50.0
        mode = str(config.get("mode") or "profit").lower()
        weights = self._weights_for_mode(mode)
        negative_policy = config.get("negative_price_policy") if isinstance(config.get("negative_price_policy"), dict) else {}
        self_policy = config.get("self_consumption_policy") if isinstance(config.get("self_consumption_policy"), dict) else {}
        negative_target_soc = None
        negative_target_weight = 0.0
        block_negative_discharge = False
        if negative_policy.get("enabled"):
            negative_target_soc = self._float_or_none(
                negative_policy.get("charge_to_soc", negative_policy.get("target_soc_max"))
            )
            negative_target_weight = self._float_or_none(negative_policy.get("target_soc_weight")) or 0.0
            if negative_policy.get("force_charge_when_negative"):
                negative_target_weight = max(negative_target_weight, self._float_or_none(negative_policy.get("charge_priority_weight")) or 0.0)
            block_negative_discharge = bool(negative_policy.get("block_discharge_during_negative_price", True))
        demand_charge_rate = self._float_or_none(config.get("demand_charge_rate")) or 0.0

        terminal_soc = self._float_or_none(config.get("target_terminal_soc"))
        if terminal_soc is None:
            terminal_soc = soc_init
        hard_ratio = self._float_or_none(config.get("terminal_soc_hard_min_ratio")) or 1.0
        terminal_soc = max(soc_min, min(soc_max, terminal_soc))
        coarse_min_soc = max(soc_min, min(soc_max, terminal_soc * hard_ratio))

        buy_price = [float(record["price_buy"]) for record in records]
        sell_price = [float(record["price_sell"]) for record in records]
        pv_kw = [max(0.0, float(record["pv_kw"])) for record in records]
        load_kw = [max(0.0, float(record["load_kw"])) for record in records]

        return StandardizedInputData(
            schema_version=INPUT_SCHEMA_VERSION,
            source_day=str(records[0].get("time", ""))[:10],
            battery=BatteryConfig(
                nominal_capacity_ah=nominal_capacity_ah,
                nominal_voltage_v=nominal_voltage_v,
                soc_min=soc_min,
                soc_max=soc_max,
                charge_current_max_a=p_ch_max_kw * 1000.0 / nominal_voltage_v,
                discharge_current_max_a=p_dis_max_kw * 1000.0 / nominal_voltage_v,
                eta_charge=self._float_or_none(config.get("eta_charge")) or 0.95,
                eta_discharge=self._float_or_none(config.get("eta_discharge")) or 0.95,
            ),
            weights=weights,
            pipeline=PipelineConfig(
                initial_soc=soc_init,
                coarse_horizon=len(records),
                coarse_dt_hours=dt_hours,
                fine_dt_hours=dt_hours,
                grid_import_limit_kw=self._positive_float(config.get("p_grid_buy_max_kw")) or 250.0,
                grid_export_limit_kw=self._positive_float(config.get("p_grid_sell_max_kw")) or 250.0,
                coarse_solver=str(config.get("coarse_solver") or "CLARABEL"),
                fine_solver=str(config.get("fine_solver") or "CLARABEL"),
                coarse_terminal_soc_target=terminal_soc,
                coarse_terminal_soc_target_step=len(records),
                coarse_minimum_soc_from_step=len(records),
                coarse_minimum_soc_value=coarse_min_soc,
                demand_charge_rate=demand_charge_rate,
                demand_charge_weight=self._demand_charge_weight_for_mode(mode),
                export_penalty_weight=(
                    self._float_or_none(self_policy.get("export_penalty_weight"))
                    if self_policy.get("enabled")
                    else self._export_penalty_for_mode(mode)
                ) or 0.0,
                pv_curtailment_penalty=(
                    self._float_or_none(self_policy.get("pv_curtail_penalty"))
                    if self_policy.get("enabled")
                    else 1e-5
                ) or 1e-5,
                negative_price_target_soc=negative_target_soc,
                negative_price_target_weight=negative_target_weight,
                block_discharge_during_negative_price=block_negative_discharge,
            ),
            buy_price_15min=buy_price,
            sell_price_15min=sell_price,
            pv_15min_avg_kw=pv_kw,
            load_15min_avg_kw=load_kw,
            pv_by_block_kw=[[value] for value in pv_kw],
            load_by_block_kw=[[value] for value in load_kw],
            metadata={
                "source": "agent_legacy_input_adapter",
                "mode": mode,
                "currency": config.get("currency") or legacy_input.get("currency") or "EUR",
                "price_unit": config.get("price_unit") or legacy_input.get("price_unit") or "EUR/kWh",
                "nominal_voltage_assumption": (
                    "site_config_or_mpc_config"
                    if config.get("nominal_voltage_v") or config.get("nominal_capacity_ah")
                    else f"default_{self.DEFAULT_NOMINAL_VOLTAGE_V:g}V"
                ),
                "legacy_config": {
                    "demand_charge_rate": config.get("demand_charge_rate"),
                    "negative_price_policy": negative_policy,
                    "self_consumption_policy": self_policy,
                    "pv_headroom_policy": config.get("pv_headroom_policy"),
                    "profit_aggressiveness": config.get("profit_aggressiveness"),
                    "battery_capacity_kwh": battery_capacity_kwh,
                },
                "mpc_control_extensions": {
                    "demand_charge_rate": demand_charge_rate,
                    "negative_price_target_soc": negative_target_soc,
                    "negative_price_target_weight": negative_target_weight,
                    "block_discharge_during_negative_price": block_negative_discharge,
                },
                "units": {
                    "buy_price_15min": "currency_per_kwh",
                    "sell_price_15min": "currency_per_kwh",
                    "pv_15min_avg_kw": "kW",
                    "load_15min_avg_kw": "kW",
                    "pv_by_block_kw": "kW",
                    "load_by_block_kw": "kW",
                },
                "alignment": {
                    "coarse_step_count": len(records),
                    "coarse_dt_hours": dt_hours,
                    "fine_dt_hours_nominal": dt_hours,
                    "price_series_alignment": "legacy input records order",
                    "pv_load_alignment": "one fine sample per legacy input record",
                },
            },
        )

    def _weights_for_mode(self, mode: str):
        from mpc.types import MPCWeights

        presets = {
            "profit": MPCWeights(grid_energy_cost=20.0, throughput=0.01, smoothness=0.02, terminal_soc=8.0, slack=1000.0),
            "peak_shaving": MPCWeights(grid_energy_cost=14.0, throughput=0.02, smoothness=0.05, terminal_soc=12.0, slack=2000.0),
            "balanced": MPCWeights(grid_energy_cost=16.0, throughput=0.05, smoothness=0.05, terminal_soc=14.0, slack=1000.0),
            "lifetime": MPCWeights(grid_energy_cost=10.0, throughput=0.2, smoothness=0.08, terminal_soc=25.0, slack=1000.0),
        }
        return presets.get(mode, presets["balanced"])

    @staticmethod
    def _demand_charge_weight_for_mode(mode: str) -> float:
        if mode == "peak_shaving":
            return 3.0
        if mode == "lifetime":
            return 1.0
        return 1.0

    @staticmethod
    def _export_penalty_for_mode(mode: str) -> float:
        if mode in {"balanced", "lifetime"}:
            return 0.002
        return 0.0

    def _to_legacy_compatible_payload(
        self,
        *,
        legacy_input: dict[str, Any],
        config: dict[str, Any],
        standardized_output: dict[str, Any],
    ) -> dict[str, Any]:
        input_records = legacy_input.get("records") if isinstance(legacy_input.get("records"), list) else []
        refined = standardized_output.get("refined_plan") if isinstance(standardized_output.get("refined_plan"), dict) else {}
        n = min(len(input_records), len(refined.get("charge_power_kw") or []))
        buy_price = refined.get("buy_price") or []
        sell_price = refined.get("sell_price") or []
        pv_forecast = refined.get("pv_kw") or []
        load_kw = refined.get("load_kw") or []
        p_ch = refined.get("charge_power_kw") or []
        p_dis = refined.get("discharge_power_kw") or []
        p_buy = refined.get("grid_import_kw") or []
        p_sell = refined.get("grid_export_kw") or []
        pv_curt = refined.get("pv_curtail_kw") or [0.0] * n
        soc = refined.get("soc") or []

        records: list[dict[str, Any]] = []
        total_energy_cost = 0.0
        dt_hours = self._infer_dt_hours(input_records)
        capacity_kwh = self._positive_float(config.get("battery_capacity_kwh")) or 100.0
        eta_charge = self._float_or_none(config.get("eta_charge")) or 0.95
        eta_discharge = self._float_or_none(config.get("eta_discharge")) or 0.95
        soc_cursor = self._float_or_none(config.get("soc_init")) or self._at(soc, 0, 0.0)
        for index in range(n):
            source = input_records[index] if isinstance(input_records[index], dict) else {}
            pv_value = self._at(pv_forecast, index, source.get("pv_kw"), 0.0)
            load_value = self._at(load_kw, index, source.get("load_kw"), 0.0)
            raw_charge = max(0.0, self._at(p_ch, index, 0.0))
            raw_discharge = max(0.0, self._at(p_dis, index, 0.0))
            charge, discharge = self._net_executable_battery_power(raw_charge, raw_discharge)
            raw_net_grid = self._at(p_buy, index, 0.0) - self._at(p_sell, index, 0.0)
            net_grid = load_value - pv_value - discharge + charge
            if abs(raw_net_grid - net_grid) > 1e-6:
                net_grid = load_value - pv_value - discharge + charge
            buy = max(0.0, net_grid)
            sell = max(0.0, -net_grid)
            pv_surplus = max(0.0, pv_value + discharge - load_value - charge)
            export_cap = self._positive_float(config.get("p_grid_sell_max_kw")) or float("inf")
            if sell > export_cap:
                curt_extra = sell - export_cap
                sell = export_cap
                pv_surplus = max(pv_surplus, curt_extra)
            curt_value = min(pv_value, max(0.0, self._at(pv_curt, index, 0.0), pv_surplus - sell))
            pv_used = max(0.0, pv_value - curt_value)
            buy = max(0.0, load_value - pv_used - discharge + charge + sell)
            soc_now = soc_cursor
            soc_next = soc_now + eta_charge * charge * dt_hours / capacity_kwh
            soc_next -= discharge * dt_hours / (eta_discharge * capacity_kwh)
            soc_next = min(max(soc_next, 0.0), 1.0)
            soc_cursor = soc_next
            state = "idle"
            power_kw = 0.0
            if charge > discharge and charge > 0.01:
                state = "charge"
                power_kw = charge
            elif discharge > charge and discharge > 0.01:
                state = "discharge"
                power_kw = discharge
            step_energy_cost = (
                self._at(buy_price, index, source.get("price_buy"), 0.0) * buy
                - self._at(sell_price, index, source.get("price_sell"), 0.0) * sell
            ) * dt_hours
            total_energy_cost += step_energy_cost
            records.append(
                {
                    "time": source.get("time"),
                    "state": state,
                    "power_kw": power_kw,
                    "pv_state": "pv_curtail" if curt_value > 0.01 else "pv_full_use",
                    "P_pv_forecast_kw": pv_value,
                    "P_pv_used_kw": pv_used,
                    "P_pv_curt_kw": curt_value,
                    "P_ch_kw": charge,
                    "P_dis_kw": discharge,
                    "P_buy_kw": buy,
                    "P_sell_kw": sell,
                    "P_grid_kw": buy - sell,
                    "SOC": soc_now,
                    "SOC_next": soc_next,
                    "P_bat_ref_kw": discharge - charge,
                    "SOC_ref": soc_now,
                    "D_peak_kw": max([max(0.0, self._at(p_buy, i, 0.0)) for i in range(n)] or [0.0]),
                    "objective_cost": standardized_output.get("summary", {}).get("refined_total_net_grid_energy_cost", 0.0),
                    "energy_cost": total_energy_cost,
                    "degradation_cost": 0.0,
                    "demand_cost": (self._float_or_none(config.get("demand_charge_rate")) or 0.0)
                    * max([max(0.0, self._at(p_buy, i, 0.0)) for i in range(n)] or [0.0]),
                    "pv_curtail_cost": 0.0,
                    "total_actual_cost": total_energy_cost,
                    "total_profit": -total_energy_cost,
                    "terminal_soc": self._at(soc, n, soc_next),
                    "terminal_soc_penalty": 0.0,
                    "mode": config.get("mode") or "profit",
                    "controller": "mpc_control",
                }
            )

        return {"records": records}

    @staticmethod
    def _net_executable_battery_power(charge_kw: float, discharge_kw: float) -> tuple[float, float]:
        net_discharge_kw = discharge_kw - charge_kw
        if net_discharge_kw > 1e-9:
            return 0.0, net_discharge_kw
        if net_discharge_kw < -1e-9:
            return -net_discharge_kw, 0.0
        return 0.0, 0.0

    def _write_report(self, run_root: Path, result: MpcControlRunResult) -> None:
        report_path = run_root / "mpc_control_report.json"
        result.report_path = str(report_path)
        report_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _validation_report_to_dict(report: Any) -> dict[str, Any]:
        return {
            "status": "pass" if report.is_valid else "fail",
            "passed": bool(report.is_valid),
            "errors": [
                {
                    "path": issue.path,
                    "message": issue.message,
                    "code": issue.code,
                }
                for issue in report.errors()
            ],
            "warnings": [
                {
                    "path": issue.path,
                    "message": issue.message,
                    "code": issue.code,
                }
                for issue in report.warnings()
            ],
        }

    @staticmethod
    def _validation_errors(report: Any) -> list[str]:
        return [f"{issue.path}: {issue.message}" for issue in report.errors()]

    @classmethod
    def _compatibility_warnings(cls, metadata: dict[str, Any]) -> list[str]:
        assumption = metadata.get("nominal_voltage_assumption")
        if isinstance(assumption, str) and assumption.startswith("default_"):
            return [
                "MPC_Control used default nominal voltage to convert kWh/kW into Ah/A; "
                "add nominal_voltage_v or nominal_capacity_ah to site config for exact current limits."
            ]
        return []

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Expected JSON object in {path}")
        return payload

    @staticmethod
    def _infer_dt_hours(records: Any) -> float:
        if isinstance(records, list) and len(records) > 1:
            try:
                from pandas import to_datetime

                left = to_datetime(records[0].get("time"))
                right = to_datetime(records[1].get("time"))
                seconds = (right - left).total_seconds()
                if seconds > 0:
                    return float(seconds / 3600.0)
            except Exception:
                pass
        return 0.25

    @staticmethod
    def _at(values: Any, index: int, *fallbacks: Any) -> float:
        if isinstance(values, list) and 0 <= index < len(values):
            parsed = MpcControlAdapter._float_or_none(values[index])
            if parsed is not None:
                return parsed
        for value in fallbacks:
            parsed = MpcControlAdapter._float_or_none(value)
            if parsed is not None:
                return parsed
        return 0.0

    @staticmethod
    def _float_or_none(value: Any) -> float | None:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        if parsed != parsed:
            return None
        return parsed

    @classmethod
    def _positive_float(cls, value: Any) -> float | None:
        parsed = cls._float_or_none(value)
        if parsed is None or parsed <= 0:
            return None
        return parsed

    @staticmethod
    def _mean(values: list[float]) -> float:
        return float(mean(values)) if values else 0.0
