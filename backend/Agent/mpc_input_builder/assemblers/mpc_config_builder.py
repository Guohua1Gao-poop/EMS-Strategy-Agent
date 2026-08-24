from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from Agent.utils.currency import DISPLAY_CURRENCY, DISPLAY_PRICE_UNIT, require_eur_currency, require_eur_price_unit

from ..models import InputRecord, MissingInput, MpcConfig, SourceResult


@dataclass
class MpcConfigBuildResult:
    config: MpcConfig | None
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    missing_inputs: list[MissingInput] = field(default_factory=list)
    field_sources: dict[str, str] = field(default_factory=dict)


class MpcConfigBuilder:
    VALID_MODES = {"profit", "profit_maximization", "peak_shaving", "weather_reserve",
        "islanding_emergency", "islanding_critical_soc", "battery_lifetime",
        "self_consumption", "balanced",
        "negative_price", "zero_export", "carbon_avoidance",
        "vpp_tracking", "reactive_power", "export_limit", "anti_arbitrage",
        "power_quality", "lifetime", "debug"}

    def build(
        self,
        site_config: SourceResult,
        telemetry: SourceResult,
        strategy: SourceResult,
        horizon_steps: int,
        records: list[InputRecord] | None = None,
        ccd: Any = None,
    ) -> MpcConfigBuildResult:
        warnings: list[str] = []
        errors: list[str] = []
        missing_inputs: list[MissingInput] = []
        field_sources: dict[str, str] = {}

        site = dict(site_config.metadata.get("config") or {})
        forecast_metadata = dict(site_config.metadata.get("forecast_metadata") or {})
        try:
            currency, price_unit = self._forecast_price_unit(forecast_metadata, site)
        except ValueError as exc:
            currency, price_unit = DISPLAY_CURRENCY, DISPLAY_PRICE_UNIT
            errors.append(str(exc))
        snapshot = dict(telemetry.metadata.get("snapshot") or {})
        strategy_payload = dict(strategy.metadata.get("strategy") or {})
        strategy_sources = dict(strategy.metadata.get("field_sources") or {})

        missing_inputs.extend(self._missing_from_source(site_config))
        missing_inputs.extend(self._missing_from_source(telemetry))
        missing_inputs.extend(self._missing_from_source(strategy))
        warnings.extend(site_config.warnings)
        warnings.extend(telemetry.warnings)
        warnings.extend(strategy.warnings)
        errors.extend(site_config.errors)
        errors.extend(telemetry.errors)
        errors.extend(strategy.errors)

        mode = str(strategy_payload.get("mode") or "").strip().lower()
        if mode not in self.VALID_MODES:
            errors.append(f"mode must be one of {sorted(self.VALID_MODES)}.")

        soc_init = self._number(snapshot.get("soc"))
        pre_charge_soc = self._number(strategy_payload.get("soc_pct") or strategy_payload.get("current_soc"))
        if mode == "peak_shaving":
            if soc_init is not None and soc_init < 0.80:
                warnings.append(
                    f"peak_shaving: telemetry SOC={soc_init*100:.0f}% is below pre-charge target. "
                    "MPC will not assume pre-charge was already completed. "
                    "Execute a separate pre-charge action before the peak window if required."
                )
            elif soc_init is None and pre_charge_soc is not None:
                soc_init = pre_charge_soc
        if soc_init is None:
            fallback_soc = strategy_payload.get("soc_pct") or strategy_payload.get("current_soc")
            if fallback_soc is not None:
                fallback_soc = float(fallback_soc)
                if fallback_soc > 1:
                    fallback_soc = fallback_soc / 100.0
                soc_init = fallback_soc
                warnings.append(
                    f"BMS SOC unavailable — using user-provided SOC {soc_init*100:.0f}%. "
                    "Verify on-site before executing discharge."
                )
                field_sources["soc_init"] = "user_strategy_fallback"
            else:
                missing_inputs.append(
                    MissingInput(
                        field="soc_init",
                        category="telemetry",
                        required_for="mpc_config",
                        source_policy="bms_telemetry_or_user_verified_soc",
                        editable_by=["operator", "engineer"],
                        ui_action="refresh_telemetry_or_enter_current_soc",
                        reason="BMS SOC is unavailable and no user-verified current SOC was provided.",
                    )
                )
        elif not 0 <= soc_init <= 1:
            errors.append("soc_init must be in [0, 1].")
        if soc_init is not None:
            field_sources.setdefault("soc_init", telemetry.metadata.get("source_version", telemetry.version))

        if snapshot.get("pcs_available") is False:
            errors.append("PCS is unavailable; MPC must not run.")
        alarms = snapshot.get("alarms") or []
        if alarms:
            warnings.append(f"Telemetry alarms are present: {alarms}")

        p_ch_max = self._positive(site.get("p_ch_max_kw"))
        p_dis_max = self._positive(site.get("p_dis_max_kw"))
        grid_import_limit = self._positive(site.get("grid_import_limit_kw"))
        grid_export_limit = self._positive(site.get("grid_export_limit_kw"))
        battery_capacity = self._positive(site.get("battery_capacity_kwh"))
        # demand_charge_rate from forecast tariff context, defined early for MODE B check
        demand_charge_rate = self._positive(
            self._tariff_context(forecast_metadata).get("demand_charge_rate")
        )

        for field_name, value in (
            ("battery_capacity_kwh", battery_capacity),
            ("p_ch_max_kw", p_ch_max),
            ("p_dis_max_kw", p_dis_max),
            ("grid_import_limit_kw", grid_import_limit),
            ("grid_export_limit_kw", grid_export_limit),
        ):
            if value is None:
                missing_inputs.append(
                    MissingInput(
                        field=field_name,
                        category="professional_config",
                        required_for="mpc_config",
                        source_policy="site_settings_only",
                        editable_by=["engineer", "admin"],
                        ui_action="open_site_commissioning",
                        reason=f"{field_name} must come from site equipment configuration.",
                    )
                )
            field_sources[field_name] = site_config.metadata.get("source_version", site_config.version)

        p_ch_available = self._positive(snapshot.get("p_ch_available_kw"))
        p_dis_available = self._positive(snapshot.get("p_dis_available_kw"))
        if p_ch_max is not None and p_ch_available is not None:
            p_ch_max = min(p_ch_max, p_ch_available)
            field_sources["p_ch_max_kw"] = "min(site_config.p_ch_max_kw, telemetry.p_ch_available_kw)"
        if p_dis_max is not None and p_dis_available is not None:
            p_dis_max = min(p_dis_max, p_dis_available)
            field_sources["p_dis_max_kw"] = "min(site_config.p_dis_max_kw, telemetry.p_dis_available_kw)"

        user_import_cap = self._positive(strategy_payload.get("grid_import_cap_kw"))
        user_export_cap = self._positive(strategy_payload.get("grid_export_cap_kw"))
        p_grid_buy = self._clip_cap(
            requested=user_import_cap,
            hard_limit=grid_import_limit,
            field_name="grid_import_cap_kw",
            warnings=warnings,
        )
        p_grid_sell = self._clip_cap(
            requested=user_export_cap,
            hard_limit=grid_export_limit,
            field_name="grid_export_cap_kw",
            warnings=warnings,
        )
        if mode == "peak_shaving":
            if demand_charge_rate is None or demand_charge_rate <= 0:
                demand_charge_rate = 1.5  # moderate penalty for peak import

        field_sources["p_grid_buy_max_kw"] = (
            strategy_sources.get("grid_import_cap_kw")
            if user_import_cap is not None
            else site_config.metadata.get("source_version", site_config.version)
        )
        field_sources["p_grid_sell_max_kw"] = (
            strategy_sources.get("grid_export_cap_kw")
            if user_export_cap is not None
            else site_config.metadata.get("source_version", site_config.version)
        )

        p_grid_buy = self._profit_import_cap_with_feasibility_floor(
            mode=mode,
            value=p_grid_buy,
            requested=user_import_cap,
            source=field_sources.get("p_grid_buy_max_kw"),
            site_limit=grid_import_limit,
            records=records,
            field_sources=field_sources,
            warnings=warnings,
        )

        target_terminal_soc = self._number(strategy_payload.get("target_terminal_soc"))
        hard_min_ratio = self._number(strategy_payload.get("terminal_soc_hard_min_ratio"))
        user_specified_target = target_terminal_soc is not None
        if not user_specified_target:
            # Load-adaptive default: higher evening load → higher target SOC
            evening_loads = [self._record_load_kw(r) for r in records if self._record_hour(r) >= 18]
            if evening_loads:
                avg_evening_load = sum(evening_loads) / len(evening_loads)
                max_load = max(self._record_load_kw(r) for r in records) if records else 100
                # Scale: low evening load (20% of max) → 0.30, high (80%) → 0.60
                ratio = min(0.8, max(0.2, avg_evening_load / max(max_load, 1)))
                target_terminal_soc = round(0.20 + ratio * 0.50, 2)
            else:
                target_terminal_soc = 0.30
            field_sources["target_terminal_soc"] = "load_adaptive_default"
        else:
            field_sources["target_terminal_soc"] = strategy_sources.get("target_terminal_soc", strategy.source)
        if hard_min_ratio is None:
            # Mode-appropriate default: peak_shaving allows deep discharge (15%),
            # other modes use conservative 98% to preserve battery.
            if mode == "peak_shaving":
                hard_min_ratio = 0.15
            else:
                hard_min_ratio = 0.98
            field_sources["terminal_soc_hard_min_ratio"] = "builder_mvp_strategy_default_v1"
        else:
            field_sources["terminal_soc_hard_min_ratio"] = strategy_sources.get(
                "terminal_soc_hard_min_ratio", strategy.source
            )
        if target_terminal_soc is not None and not 0 <= float(target_terminal_soc) <= 1:
            errors.append("target_terminal_soc must be in [0, 1].")
        if not 0 <= float(hard_min_ratio) <= 1:
            errors.append("terminal_soc_hard_min_ratio must be in [0, 1].")

        soc_min_default = self._soc_min_default(
            strategy_payload=strategy_payload,
            site=site,
            strategy_sources=strategy_sources,
            site_source=site_config.metadata.get("source_version", site_config.version),
            field_sources=field_sources,
            warnings=warnings,
        )
        soc_max_default = self._number(site.get("soc_max_default"))
        if (
            soc_init is not None
            and soc_max_default is not None
            and float(soc_init) > float(soc_max_default)
        ):
            warnings.append(
                "feasibility_context:soc_init_above_site_max "
                f"current SoC {float(soc_init) * 100:.1f}% is above site maximum SoC "
                f"{float(soc_max_default) * 100:.1f}%; MPC will allow the initial state and avoid treating "
                "this as a user-editable page setting."
            )
        if target_terminal_soc is not None:
            target_terminal_soc = self._target_terminal_soc_with_site_floor(
                value=float(target_terminal_soc),
                soc_min_default=soc_min_default,
                soc_max_default=soc_max_default,
                field_sources=field_sources,
                warnings=warnings,
            )

        control_window = strategy_payload.get("control_window")
        if not self._valid_control_window(control_window):
            control_window = {
                "start": "00:00",
                "end": "23:59",
                "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
            }
            warnings.append("control_window is missing; Builder uses full-day MVP control window.")
            field_sources["control_window"] = "builder_mvp_strategy_default_v1"
        else:
            field_sources["control_window"] = strategy_sources.get("control_window", strategy.source)

        field_sources["mode"] = strategy_sources.get("mode", strategy.source)
        if demand_charge_rate is not None:
            field_sources["demand_charge_rate"] = "forecast.tariff_context.demand_charge_rate"
        negative_price_policy = self._negative_price_policy(
            site=site,
            forecast_metadata=forecast_metadata,
            strategy_payload=strategy_payload,
            warnings=warnings,
        )
        if negative_price_policy:
            field_sources["negative_price_policy"] = "forecast.tariff_context+site_config+strategy"
        self_consumption_policy = self._self_consumption_policy(
            strategy_payload=strategy_payload,
            site=site,
        )
        if self_consumption_policy:
            field_sources["self_consumption_policy"] = "strategy+site_config"
        pv_headroom_policy = self._pv_headroom_policy(
            strategy_payload=strategy_payload,
            site=site,
            records=records,
        )
        if pv_headroom_policy:
            field_sources["pv_headroom_policy"] = "forecast_records+strategy+site_config"
        profit_aggressiveness = self._profit_aggressiveness(strategy_payload)
        if profit_aggressiveness:
            field_sources["profit_aggressiveness"] = strategy_sources.get("profit_aggressiveness", "strategy_intent")
        field_sources["currency"] = "forecast.metadata.currency"
        field_sources["price_unit"] = "forecast.metadata.price_unit"

        # Hard errors always block. Missing inputs trigger graceful degradation.
        if errors:
            return MpcConfigBuildResult(
                config=None,
                warnings=warnings,
                errors=errors,
                missing_inputs=missing_inputs,
                field_sources=field_sources,
            )

        if missing_inputs:
            warnings.append(
                f"MPC config blocked by {len(missing_inputs)} missing field(s): "
                + ", ".join(mi.field for mi in missing_inputs)
                + ". No synthetic SOC, PCS, battery, or grid capacity defaults were applied."
            )
            return MpcConfigBuildResult(
                config=None,
                warnings=warnings,
                errors=errors,
                missing_inputs=missing_inputs,
                field_sources=field_sources,
            )

        # Resolve mode profile path based on scenario
        mode_profile_path = self._resolve_mode_profile(mode, strategy_payload)
        if mode_profile_path:
            field_sources["mode_profile_path"] = "mode_profile_config"

        # --- Hard physics constraint injection ---
        # When islanding/emergency, grid import/export MUST be 0 regardless of other settings.
        gc = snapshot.get("grid_status") or strategy_payload.get("grid_status") or "UNKNOWN"
        is_islanding = (gc == "DISCONNECTED" or mode in ("islanding_emergency", "islanding_critical_soc"))
        if is_islanding:
            p_grid_buy = 0.0
            p_grid_sell = 0.0
            field_sources["p_grid_buy_max_kw"] = "physics_hard_override_islanding"
            field_sources["p_grid_sell_max_kw"] = "physics_hard_override_islanding"
            warnings.append("PHYSICS HARD LOCK: grid_import=0, grid_export=0 — islanding mode active.")

        config = MpcConfig(
            mode=mode,
            soc_init=round(float(soc_init), 6),
            target_terminal_soc=round(float(target_terminal_soc), 6),
            terminal_soc_hard_min_ratio=round(float(hard_min_ratio), 6),
            p_ch_max_kw=round(float(p_ch_max), 6),
            p_dis_max_kw=round(float(p_dis_max), 6),
            p_grid_buy_max_kw=round(float(p_grid_buy), 6),
            p_grid_sell_max_kw=round(float(p_grid_sell), 6),
            control_window=control_window,
            currency=currency,
            price_unit=price_unit,
            battery_capacity_kwh=round(float(battery_capacity), 6),
            soc_min_default=soc_min_default,
            soc_max_default=soc_max_default,
            demand_charge_rate=round(float(demand_charge_rate), 6) if demand_charge_rate is not None else None,
            horizon_steps=horizon_steps,
            negative_price_policy=negative_price_policy,
            self_consumption_policy=self_consumption_policy,
            pv_headroom_policy=pv_headroom_policy,
            profit_aggressiveness=profit_aggressiveness,
            per_step_settlement_price=list(ccd.per_step_settlement_price) if ccd is not None and ccd.per_step_settlement_price else [],
            mode_profile_path=mode_profile_path,
            reserve_soc_windows=list(strategy_payload.get("reserve_soc_windows", [])),
        )
        return MpcConfigBuildResult(
            config=config,
            warnings=warnings,
            errors=errors,
            missing_inputs=missing_inputs,
            field_sources=field_sources,
        )

    @staticmethod
    def _missing_from_source(result: SourceResult) -> list[MissingInput]:
        values = result.metadata.get("missing_inputs") or []
        missing: list[MissingInput] = []
        for item in values:
            if isinstance(item, MissingInput):
                missing.append(item)
            elif isinstance(item, dict):
                missing.append(MissingInput(**item))
        return missing

    @staticmethod
    def _resolve_mode_profile(mode: str, strategy_payload: dict[str, Any]) -> str | None:
        """Resolve the mode profile JSON path for the given operating mode."""
        import os
        from pathlib import Path

        # Map scenarios to profile names — covers all 12 sub-modes from the business mode table
        scenario_to_profile = {
            # 1. 极致经济收益
            "profit": "profit_maximization",
            "profit_maximization": "profit_maximization",
            "negative_price": "negative_price",
            # 2. 严格零逆流合规
            "zero_export": "zero_export",
            "peak_shaving": "peak_shaving",
            # 3. 企业ESG减碳
            "self_consumption": "self_consumption",
            "carbon_avoidance": "carbon_avoidance",
            # 4. 辅助服务与调频
            "vpp_tracking": "vpp_tracking",
            "reactive_power": "reactive_power",
            # 5. 政策与法案合规
            "export_limit": "export_limit",
            "anti_arbitrage": "anti_arbitrage",
            "battery_lifetime": "battery_lifetime",
            # 6. 极端微网应急
            "islanding_emergency": "islanding_emergency",
            "islanding_critical_soc": "islanding_emergency",
            "weather_reserve": "weather_reserve",
            "power_quality": "power_quality",
            # defaults
            "balanced": "profit_maximization",
        }
        profile_name = scenario_to_profile.get(mode, "profit_maximization")

        # Check strategy_payload for explicit override
        explicit = strategy_payload.get("mode_profile")
        if explicit:
            profile_name = str(explicit)

        # Resolve path relative to legacy_mpc_controller config directory
        candidate_paths = [
            Path(__file__).resolve().parents[3] / "legacy_mpc_controller" / "config" / "mode_profiles" / f"{profile_name}.json",
            Path(__file__).resolve().parents[3] / "Agent" / "config" / "mode_profiles" / f"{profile_name}.json",
        ]
        for candidate in candidate_paths:
            if candidate.exists():
                return str(candidate)

        return None

    @staticmethod
    def _record_hour(record: Any) -> int:
        try:
            ts = str((record.get("time") if isinstance(record, dict) else getattr(record, "time", "")) or "")
            return int(ts[11:13])
        except (ValueError, IndexError):
            return 0

    @staticmethod
    def _record_load_kw(record: Any) -> float:
        try:
            value = record.get("load_kw") if isinstance(record, dict) else getattr(record, "load_kw", 0.0)
            return float(value or 0.0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number != number:
            return None
        return number

    @staticmethod
    def _tariff_context(forecast_metadata: dict[str, Any]) -> dict[str, Any]:
        audit_context = forecast_metadata.get("audit_context")
        if not isinstance(audit_context, dict):
            return {}
        tariff_context = audit_context.get("tariff_context")
        return tariff_context if isinstance(tariff_context, dict) else {}

    @staticmethod
    def _forecast_price_unit(
        forecast_metadata: dict[str, Any],
        site: dict[str, Any],
    ) -> tuple[str, str]:
        audit_context = forecast_metadata.get("audit_context")
        if not isinstance(audit_context, dict):
            audit_context = {}
        currency_value = (
            forecast_metadata.get("currency")
            or audit_context.get("currency")
            or site.get("currency")
            or DISPLAY_CURRENCY
        )
        price_unit_value = (
            forecast_metadata.get("price_unit")
            or audit_context.get("price_unit")
            or DISPLAY_PRICE_UNIT
        )
        currency = require_eur_currency(currency_value, context="mpc_config forecast metadata")
        price_unit = require_eur_price_unit(price_unit_value, context="mpc_config forecast metadata")
        return currency, price_unit

    @classmethod
    def _negative_price_policy(
        cls,
        *,
        site: dict[str, Any],
        forecast_metadata: dict[str, Any],
        strategy_payload: dict[str, Any],
        warnings: list[str],
    ) -> dict[str, Any]:
        tariff_context = cls._tariff_context(forecast_metadata)
        site_policy = site.get("negative_price_policy") if isinstance(site.get("negative_price_policy"), dict) else {}
        strategy_policy = (
            strategy_payload.get("negative_price_policy")
            if isinstance(strategy_payload.get("negative_price_policy"), dict)
            else {}
        )
        negative_count = cls._int_value(tariff_context.get("negative_price_count"))
        negative_windows = tariff_context.get("negative_price_windows")
        has_negative_buy = bool(negative_count and negative_count > 0)
        enabled = cls._bool_value(site_policy.get("enabled"), True)
        if "enabled" in strategy_policy:
            enabled = cls._bool_value(strategy_policy.get("enabled"), enabled)
        if not enabled or not has_negative_buy:
            return {}

        target_soc = cls._number(
            strategy_policy.get("target_soc_max")
            or strategy_policy.get("negative_price_target_soc")
            or strategy_policy.get("charge_to_soc")
            or site_policy.get("target_soc_max")
            or site_policy.get("negative_price_target_soc")
            or site_policy.get("charge_to_soc")
        )
        if target_soc is None:
            target_soc = 0.9
        target_soc = max(0.0, min(1.0, float(target_soc)))
        target_soc_weight = cls._number(
            strategy_policy.get("target_soc_weight")
            or strategy_policy.get("negative_price_target_soc_weight")
            or site_policy.get("target_soc_weight")
            or site_policy.get("negative_price_target_soc_weight")
        )
        if target_soc_weight is None:
            target_soc_weight = 8.0
        target_soc_weight = max(0.0, float(target_soc_weight))
        min_charge_kw_ratio = cls._number(
            strategy_policy.get("min_charge_kw_ratio")
            or site_policy.get("min_charge_kw_ratio")
        )
        if min_charge_kw_ratio is None:
            min_charge_kw_ratio = 0.5
        min_charge_kw = cls._number(strategy_policy.get("min_charge_kw") or site_policy.get("min_charge_kw"))
        charge_priority_weight = cls._number(
            strategy_policy.get("charge_priority_weight")
            or site_policy.get("charge_priority_weight")
        )
        if charge_priority_weight is None:
            charge_priority_weight = 20.0

        warnings.append(
            "Negative-price windows detected; MPC will apply charge-first safeguards and block default grid-resale arbitrage."
        )
        return {
            "enabled": True,
            "negative_price_count": negative_count,
            "negative_price_windows": negative_windows if isinstance(negative_windows, list) else [],
            "allow_grid_charging": cls._bool_value(
                strategy_policy.get("allow_grid_charging", site_policy.get("allow_grid_charging", True)),
                True,
            ),
            "target_soc_max": round(target_soc, 6),
            "charge_to_soc": round(target_soc, 6),
            "target_soc_weight": round(target_soc_weight, 6),
            "min_charge_kw": round(float(min_charge_kw), 6) if min_charge_kw is not None else 0.0,
            "min_charge_kw_ratio": round(max(0.0, float(min_charge_kw_ratio)), 6),
            "force_charge_when_negative": cls._bool_value(
                strategy_policy.get(
                    "force_charge_when_negative",
                    site_policy.get("force_charge_when_negative", True),
                ),
                True,
            ),
            "charge_priority_weight": round(max(0.0, float(charge_priority_weight)), 6),
            "block_discharge_during_negative_price": cls._bool_value(
                strategy_policy.get(
                    "block_discharge_during_negative_price",
                    site_policy.get("block_discharge_during_negative_price", True),
                ),
                True,
            ),
            "allow_grid_resale_arbitrage": cls._bool_value(
                strategy_policy.get(
                    "allow_grid_resale_arbitrage",
                    site_policy.get("allow_grid_resale_arbitrage", False),
                ),
                False,
            ),
            "export_when_sell_price_negative": cls._bool_value(
                strategy_policy.get(
                    "export_when_sell_price_negative",
                    site_policy.get("export_when_sell_price_negative", False),
                ),
                False,
            ),
        }

    @classmethod
    def _self_consumption_policy(
        cls,
        *,
        strategy_payload: dict[str, Any],
        site: dict[str, Any],
    ) -> dict[str, Any]:
        explicit = (
            strategy_payload.get("self_consumption_policy")
            if isinstance(strategy_payload.get("self_consumption_policy"), dict)
            else {}
        )
        site_policy = site.get("self_consumption_policy") if isinstance(site.get("self_consumption_policy"), dict) else {}
        objectives = cls._objectives(strategy_payload)
        secondary = str(strategy_payload.get("secondary_focus") or "").lower()
        enabled = cls._bool_value(explicit.get("enabled", site_policy.get("enabled", False)), False)
        if objectives.intersection({"maximize_self_consumption", "minimize_grid_export"}) or secondary in {
            "minimize_grid_export",
            "self_consumption",
            "maximize_self_consumption",
        }:
            enabled = True
        # Read grid_charge_allowed from top-level AND constraints sub-object (where LLM puts it)
        grid_charge_allowed_value = explicit.get("grid_charge_allowed")
        if grid_charge_allowed_value is None:
            grid_charge_allowed_value = strategy_payload.get("grid_charge_allowed")
        if grid_charge_allowed_value is None:
            constraints = strategy_payload.get("constraints")
            if isinstance(constraints, dict):
                grid_charge_allowed_value = constraints.get("grid_charge_allowed")
        grid_charge_allowed_bool = cls._bool_value(grid_charge_allowed_value, True)
        # Enable self-consumption policy if grid charging is explicitly blocked
        if not grid_charge_allowed_bool:
            enabled = True

        if not enabled:
            return {}
        export_penalty = cls._number(explicit.get("export_penalty_weight") or site_policy.get("export_penalty_weight"))
        if export_penalty is None:
            export_penalty = 0.02
        pv_curtail_penalty = cls._number(explicit.get("pv_curtail_penalty") or site_policy.get("pv_curtail_penalty"))
        if pv_curtail_penalty is None:
            pv_curtail_penalty = 0.05
        return {
            "enabled": True,
            "export_penalty_weight": round(max(0.0, float(export_penalty)), 6),
            "pv_curtail_penalty": round(max(0.0, float(pv_curtail_penalty)), 6),
            "grid_charge_allowed": grid_charge_allowed_bool,
        }

    @classmethod
    def _pv_headroom_policy(
        cls,
        *,
        strategy_payload: dict[str, Any],
        site: dict[str, Any],
        records: list[InputRecord] | None,
    ) -> dict[str, Any]:
        explicit = (
            strategy_payload.get("pv_headroom_policy")
            if isinstance(strategy_payload.get("pv_headroom_policy"), dict)
            else {}
        )
        site_policy = site.get("pv_headroom_policy") if isinstance(site.get("pv_headroom_policy"), dict) else {}
        objectives = cls._objectives(strategy_payload)
        secondary = str(strategy_payload.get("secondary_focus") or "").lower()
        enabled = cls._bool_value(explicit.get("enabled", site_policy.get("enabled", False)), False)
        if objectives.intersection({"maximize_self_consumption", "minimize_grid_export"}) or secondary in {
            "minimize_grid_export",
            "self_consumption",
            "maximize_self_consumption",
        }:
            enabled = True
        if not enabled or not cls._has_meaningful_pv(records):
            return {}
        lookahead = cls._number(explicit.get("lookahead_hours") or site_policy.get("lookahead_hours"))
        if lookahead is None:
            lookahead = 4.0
        target_soc = cls._number(explicit.get("target_headroom_soc") or site_policy.get("target_headroom_soc"))
        if target_soc is None:
            target_soc = 0.6
        weight = cls._number(explicit.get("headroom_weight") or site_policy.get("headroom_weight"))
        if weight is None:
            weight = 80.0
        threshold = cls._number(explicit.get("pv_window_threshold_kw") or site_policy.get("pv_window_threshold_kw"))
        payload = {
            "enabled": True,
            "lookahead_hours": round(max(0.0, float(lookahead)), 6),
            "target_headroom_soc": round(max(0.0, min(1.0, float(target_soc))), 6),
            "headroom_weight": round(max(0.0, float(weight)), 6),
        }
        if threshold is not None:
            payload["pv_window_threshold_kw"] = round(max(0.0, float(threshold)), 6)
        return payload

    @classmethod
    def _profit_aggressiveness(cls, strategy_payload: dict[str, Any]) -> str | None:
        raw = str(
            strategy_payload.get("profit_aggressiveness")
            or strategy_payload.get("aggressiveness")
            or ""
        ).strip().lower()
        objectives = cls._objectives(strategy_payload)
        if raw in {"aggressive", "bold", "high", "max", "maximum"}:
            return "aggressive"
        if objectives.intersection({"maximize_profit", "high_profit", "aggressive_profit"}):
            return "aggressive"
        return None

    @staticmethod
    def _objectives(strategy_payload: dict[str, Any]) -> set[str]:
        raw = strategy_payload.get("objectives")
        if not isinstance(raw, list):
            return set()
        return {str(item).strip().lower() for item in raw if str(item).strip()}

    @staticmethod
    def _has_meaningful_pv(records: list[InputRecord] | None) -> bool:
        if not records:
            return False
        return max((float(getattr(record, "pv_kw", 0.0) or 0.0) for record in records), default=0.0) > 0.01

    @staticmethod
    def _int_value(value: Any) -> int | None:
        try:
            number = int(value)
        except (TypeError, ValueError):
            return None
        return number

    @classmethod
    def _positive(cls, value: Any) -> float | None:
        number = cls._number(value)
        if number is None or number <= 0:
            return None
        return number

    @staticmethod
    def _bool_value(value: Any, default: bool) -> bool:
        if value is None or value == "":
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return float(value) > 0.5
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "y", "on", "allow", "allowed"}:
            return True
        if text in {"0", "false", "no", "n", "off", "deny", "denied", "block", "blocked"}:
            return False
        return default

    @staticmethod
    def _valid_control_window(value: Any) -> bool:
        if not isinstance(value, dict):
            return False
        start = str(value.get("start") or "").strip()
        end = str(value.get("end") or "").strip()
        days = value.get("days")
        if not start or not end:
            return False
        if not isinstance(days, list) or not days:
            return False
        return True

    @staticmethod
    def _clip_cap(
        requested: float | None,
        hard_limit: float | None,
        field_name: str,
        warnings: list[str],
    ) -> float | None:
        if hard_limit is None:
            return None
        if requested is None:
            return hard_limit
        if requested > hard_limit:
            warnings.append(f"{field_name}={requested} exceeds site limit {hard_limit}; clipped to site limit.")
            return hard_limit
        return requested

    @classmethod
    def _profit_import_cap_with_feasibility_floor(
        cls,
        *,
        mode: str,
        value: float | None,
        requested: float | None,
        source: str | None,
        site_limit: float | None,
        records: list[InputRecord] | None,
        field_sources: dict[str, str],
        warnings: list[str],
    ) -> float | None:
        if mode != "profit" or value is None:
            return value
        forecast_peak = cls._forecast_net_import_peak(records)
        if forecast_peak is None or forecast_peak <= 0 or value >= forecast_peak:
            return value
        warnings.append(
            "feasibility_diagnostic:grid_import_cap_kw "
            f"requested cap {float(value):.3f} kW is below forecast net import peak "
            f"{float(forecast_peak):.3f} kW. Keeping the hard cap unchanged."
        )
        field_sources["p_grid_buy_max_kw"] = source or field_sources.get("p_grid_buy_max_kw", "strategy_draft")
        return value

    @classmethod
    def _forecast_net_import_peak(cls, records: list[InputRecord] | None) -> float | None:
        if not records:
            return None
        peak: float | None = None
        for record in records:
            load = cls._number(getattr(record, "load_kw", None))
            pv = cls._number(getattr(record, "pv_kw", None))
            if load is None or pv is None:
                continue
            net_import = max(0.0, float(load) - float(pv))
            peak = net_import if peak is None else max(peak, net_import)
        return round(peak, 6) if peak is not None else None

    @staticmethod
    def _target_terminal_soc_with_site_floor(
        *,
        value: float,
        soc_min_default: float | None,
        soc_max_default: float | None,
        field_sources: dict[str, str],
        warnings: list[str],
    ) -> float:
        corrected = float(value)
        original = corrected
        if soc_min_default is not None and corrected < float(soc_min_default):
            corrected = float(soc_min_default)
            warnings.append(
                "feasibility_correction:target_terminal_soc "
                f"raised from {original * 100:.1f}% to {corrected * 100:.1f}% because site minimum SoC is "
                f"{float(soc_min_default) * 100:.1f}%."
            )
            field_sources["target_terminal_soc"] = (
                f"feasibility_correction({field_sources.get('target_terminal_soc', 'strategy_draft')}, "
                "site_config.soc_min_default)"
            )
        if soc_max_default is not None and corrected > float(soc_max_default):
            previous = corrected
            corrected = float(soc_max_default)
            warnings.append(
                "feasibility_correction:target_terminal_soc "
                f"lowered from {previous * 100:.1f}% to {corrected * 100:.1f}% because site maximum SoC is "
                f"{float(soc_max_default) * 100:.1f}%."
            )
            field_sources["target_terminal_soc"] = (
                f"feasibility_correction({field_sources.get('target_terminal_soc', 'strategy_draft')}, "
                "site_config.soc_max_default)"
            )
        return corrected

    @classmethod
    def _soc_min_default(
        cls,
        *,
        strategy_payload: dict[str, Any],
        site: dict[str, Any],
        strategy_sources: dict[str, str],
        site_source: str,
        field_sources: dict[str, str],
        warnings: list[str],
    ) -> float | None:
        reserve_pct = cls._number(strategy_payload.get("reserve_minimum_pct"))
        max_discharge_pct = cls._number(strategy_payload.get("maximum_discharge_pct"))
        if reserve_pct is None and max_discharge_pct is not None:
            reserve_pct = 100.0 - max_discharge_pct
            field_sources["soc_min_default"] = strategy_sources.get("maximum_discharge_pct", "strategy_draft_adapter")
        elif reserve_pct is not None:
            field_sources["soc_min_default"] = strategy_sources.get("reserve_minimum_pct", "strategy_draft_adapter")
        else:
            field_sources["soc_min_default"] = site_source
            return cls._number(site.get("soc_min_default"))

        reserve_pct = max(0.0, min(100.0, float(reserve_pct)))
        site_min = cls._number(site.get("soc_min_default"))
        site_max = cls._number(site.get("soc_max_default"))
        reserve_ratio = reserve_pct / 100.0
        if site_min is not None and reserve_ratio < site_min:
            warnings.append(
                f"reserve_minimum_pct={reserve_pct} is below site minimum {site_min * 100:.1f}%; clipped to site minimum."
            )
            reserve_ratio = site_min
        if site_max is not None and reserve_ratio > site_max:
            warnings.append(
                f"reserve_minimum_pct={reserve_pct} exceeds site maximum {site_max * 100:.1f}%; clipped to site maximum."
            )
            reserve_ratio = site_max
        return round(reserve_ratio, 6)
