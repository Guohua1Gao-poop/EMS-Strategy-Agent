from __future__ import annotations

from Agent.utils.currency import DISPLAY_CURRENCY, DISPLAY_PRICE_UNIT, require_eur_currency, require_eur_price_unit

from ..models import InputRecord, MpcConfig


class PackageValidator:
    """Builder-side schema/range checks before handing JSON to legacy MPC."""

    REQUIRED_INPUT_FIELDS = ("time", "price_buy", "price_sell", "pv_kw", "load_kw")

    def validate_input_records(self, records: list[InputRecord]) -> list[str]:
        errors: list[str] = []
        if not records:
            return ["input.json records must not be empty."]

        previous_time = ""
        for index, record in enumerate(records):
            item = record.to_dict()
            missing = [field for field in self.REQUIRED_INPUT_FIELDS if field not in item]
            if missing:
                errors.append(f"records[{index}] missing fields: {missing}")
            if previous_time and str(item["time"]) <= previous_time:
                errors.append(f"records[{index}].time must be strictly increasing.")
            previous_time = str(item["time"])
            for field_name in ("price_buy", "price_sell", "pv_kw", "load_kw"):
                value = item[field_name]
                if not isinstance(value, (int, float)):
                    errors.append(f"records[{index}].{field_name} must be numeric.")
                elif field_name in {"pv_kw", "load_kw"} and value < 0:
                    errors.append(f"records[{index}].{field_name} must be non-negative.")
        return errors

    def validate_mpc_config(self, config: MpcConfig | None) -> list[str]:
        if config is None:
            return ["mpc_config.json cannot be built."]

        errors: list[str] = []
        payload = config.to_dict()
        required = (
            "mode",
            "soc_init",
            "target_terminal_soc",
            "terminal_soc_hard_min_ratio",
            "p_ch_max_kw",
            "p_dis_max_kw",
            "p_grid_buy_max_kw",
            "p_grid_sell_max_kw",
            "control_window",
        )
        missing = [field for field in required if field not in payload or payload[field] is None]
        if missing:
            errors.append(f"mpc_config missing fields: {missing}")
        for field_name in ("soc_init", "target_terminal_soc", "terminal_soc_hard_min_ratio"):
            value = payload.get(field_name)
            if not isinstance(value, (int, float)) or not 0 <= float(value) <= 1:
                errors.append(f"mpc_config.{field_name} must be in [0, 1].")
        for field_name in ("p_ch_max_kw", "p_dis_max_kw", "p_grid_buy_max_kw", "p_grid_sell_max_kw"):
            value = payload.get(field_name)
            if not isinstance(value, (int, float)):
                errors.append(f"mpc_config.{field_name} must be a number.")
            elif float(value) < 0:
                errors.append(f"mpc_config.{field_name} must be non-negative.")
            elif float(value) == 0:
                # grid_buy=0 and grid_sell=0 are VALID for islanding/emergency modes
                mode = str(payload.get("mode") or "")
                if field_name in ("p_grid_buy_max_kw", "p_grid_sell_max_kw"):
                    if "islanding" not in mode and "emergency" not in mode:
                        errors.append(f"mpc_config.{field_name} is zero (allowed only in islanding/emergency).")
                elif field_name in ("p_ch_max_kw", "p_dis_max_kw"):
                    errors.append(f"mpc_config.{field_name} must be positive.")
        if payload.get("mode") not in {"profit", "profit_maximization", "peak_shaving", "weather_reserve",
        "islanding_emergency", "islanding_critical_soc", "battery_lifetime",
        "self_consumption", "balanced",
        "negative_price", "zero_export", "carbon_avoidance",
        "vpp_tracking", "reactive_power", "export_limit", "anti_arbitrage",
        "power_quality", "lifetime", "debug"}:
            errors.append("mpc_config.mode is unsupported.")
        if not isinstance(payload.get("control_window"), dict):
            errors.append("mpc_config.control_window must be an object.")
        if payload.get("profit_aggressiveness") not in (None, "aggressive"):
            errors.append("mpc_config.profit_aggressiveness is unsupported.")
        for policy_name in ("negative_price_policy", "self_consumption_policy", "pv_headroom_policy"):
            policy = payload.get(policy_name)
            if policy is not None and not isinstance(policy, dict):
                errors.append(f"mpc_config.{policy_name} must be an object.")
        try:
            require_eur_currency(payload.get("currency") or DISPLAY_CURRENCY, context="mpc_config")
            require_eur_price_unit(payload.get("price_unit") or DISPLAY_PRICE_UNIT, context="mpc_config")
        except ValueError as exc:
            errors.append(str(exc))
        return errors
