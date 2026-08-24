from __future__ import annotations

from pathlib import Path

from agent_data_toolkit.adapters import TDengineHTTPAdapter
from agent_data_toolkit.config import load_config


PCS_FAULT_FIELDS = [f"pcs_fault_code_{i}" for i in range(1, 14)]


QUERY_DEVICE_DATA_SCHEMA = {
    "type": "function",
    "function": {
        "name": "query_device_data",
        "description": "查询储能/光伏系统中指定设备的最新实时值或历史时序数据。",
        "parameters": {
            "type": "object",
            "properties": {
                "data_type": {
                    "type": "string",
                    "enum": [
                        "soc",
                        "battery_voltage",
                        "battery_temp",
                        "battery_status",
                        "cell_voltages",
                        "cell_temps",
                        "grid_power",
                        "grid_phase",
                        "pcs_power",
                        "pcs_status",
                        "pcs_grid_side",
                        "pv_power",
                        "pv_detail",
                        "third_pv_power",
                        "pvcon_power",
                        "pvcon_detail",
                        "grid_meter",
                        "grid_meter_phase",
                        "tms",
                        "cabinet_status",
                        "cabinet_energy",
                        "emu_commands",
                    ],
                },
                "station_id": {"type": "string"},
                "device_index": {"type": "string"},
                "start_time": {"type": "string", "format": "date-time"},
                "end_time": {"type": "string", "format": "date-time"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 1},
                "fields": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["data_type", "station_id", "device_index"],
            "additionalProperties": False,
        },
    },
}

TOOL_NAME = "query_device_data"
TOOL_SUMMARY = "查询指定设备的最新值或历史时序数据"
TOOL_DESCRIPTION = "面向储能和光伏设备，按数据类型和设备索引查询实时或历史数据。"
TOOL_SPEC_FILE = "QUERY_DEVICE_DATA_TOOL_SPEC_CN.md"
TOOL_SCHEMA = QUERY_DEVICE_DATA_SCHEMA


MAPPING = {
    "soc": {
        "table": "bmu_common_snapshot",
        "required_keys": ["cabinet_index", "bmu_common_index"],
        "fields": ["soc", "total_voltage", "total_current", "charge_enable", "discharge_enable", "fault_code", "system_fault_level"],
    },
    "battery_voltage": {
        "table": "bmu_common_snapshot",
        "required_keys": ["cabinet_index", "bmu_common_index"],
        "fields": ["total_voltage", "max_cell_voltage_value", "min_cell_voltage_value", "fault_code", "system_fault_level"],
    },
    "battery_temp": {
        "table": "bmu_common_snapshot",
        "required_keys": ["cabinet_index", "bmu_common_index"],
        "fields": ["max_cell_temp_value", "min_cell_temp_value", "cell_avg_temp", "fault_code", "system_fault_level"],
    },
    "battery_status": {
        "table": "bmu_common_snapshot",
        "required_keys": ["cabinet_index", "bmu_common_index"],
        "fields": ["battery_status", "charge_discharge_status", "bms_device_comm_status", "insulation_resistance", "fault_code", "system_fault_level"],
    },
    "cell_voltages": {
        "table": "bmu_snapshot",
        "required_keys": ["cabinet_index", "bmu_common_index"],
        "fields": ["cell_voltage_list_json"],
    },
    "cell_temps": {
        "table": "bmu_snapshot",
        "required_keys": ["cabinet_index", "bmu_common_index"],
        "fields": ["cell_temp_list_json"],
    },
    "grid_power": {
        "table": "ems_snapshot",
        "required_keys": ["ems_index"],
        "fields": [
            "grid_total_active_power",
            "grid_total_reactive_power",
            "grid_total_energy_import",
            "grid_total_energy_export",
            "ems_fault_code_1",
            "ems_pv_inverter_comm_fault_1",
        ],
    },
    "grid_phase": {
        "table": "ems_snapshot",
        "required_keys": ["ems_index"],
        "fields": [
            "grid_phase_a_voltage",
            "grid_phase_a_current",
            "grid_phase_a_active_power",
            "grid_phase_b_voltage",
            "grid_phase_b_current",
            "grid_phase_b_active_power",
            "grid_phase_c_voltage",
            "grid_phase_c_current",
            "grid_phase_c_active_power",
            "ems_fault_code_1",
            "ems_pv_inverter_comm_fault_1",
        ],
    },
    "pcs_power": {
        "table": "pcs_snapshot",
        "required_keys": ["pcs_index"],
        "fields": ["dc_side_output_power", "pcs_grid_side_total_active_power", "pcs_ac_accumulated_charge_energy", "pcs_ac_accumulated_discharge_energy", *PCS_FAULT_FIELDS],
    },
    "pcs_status": {
        "table": "pcs_snapshot",
        "required_keys": ["pcs_index"],
        "fields": ["pcs_run_status", "pcs_run_mode", "pcs_temperature", "device_comm_status", *PCS_FAULT_FIELDS],
    },
    "pcs_grid_side": {
        "table": "pcs_snapshot",
        "required_keys": ["pcs_index"],
        "fields": [
            "pcs_grid_side_a_voltage",
            "pcs_grid_side_a_current",
            "pcs_grid_side_a_active_power",
            "pcs_grid_side_b_voltage",
            "pcs_grid_side_b_current",
            "pcs_grid_side_b_active_power",
            "pcs_grid_side_c_voltage",
            "pcs_grid_side_c_current",
            "pcs_grid_side_c_active_power",
            *PCS_FAULT_FIELDS,
        ],
    },
    "pv_power": {
        "table": "pv_snapshot",
        "required_keys": ["pv_index"],
        "fields": ["pv_total_power", "pv_daily_generation", "pv_total_generation", "device_fault_code", "pv_inverter_comm_error"],
    },
    "pv_detail": {
        "table": "pv_snapshot",
        "required_keys": ["pv_index"],
        "fields": ["pv_count_detail_json", "device_fault_code", "pv_inverter_comm_error"],
    },
    "third_pv_power": {
        "table": "third_pv_snapshot",
        "required_keys": ["pv_index"],
        "fields": ["pv_total_power", "pv_daily_generation", "pv_total_generation", "device_fault_code"],
    },
    "pvcon_power": {
        "table": "pvcon_snapshot",
        "required_keys": ["pvcon_index"],
        "fields": ["pvcon_total_power", "pvcon_daily_generation", "pvcon_total_generation"],
    },
    "pvcon_detail": {
        "table": "pvcon_snapshot",
        "required_keys": ["pvcon_index"],
        "fields": ["pvcon_power_list_json"],
    },
    "grid_meter": {
        "table": "grid_meter_snapshot",
        "required_keys": ["grid_meter_index"],
        "fields": ["grid_side_total_active_power", "grid_side_total_energy_import", "grid_side_total_energy_export", "pv_meter_comm_fault_1", "cabinet_meter_comm_error"],
    },
    "grid_meter_phase": {
        "table": "grid_meter_snapshot",
        "required_keys": ["grid_meter_index"],
        "fields": ["grid_side_a_voltage", "grid_side_a_current", "grid_side_a_active_power", "pv_meter_comm_fault_1", "cabinet_meter_comm_error"],
    },
    "tms": {
        "table": "tms_snapshot",
        "required_keys": ["tms_index"],
        "fields": ["tms_outlet_temp", "tms_inlet_temp", "tms_compressor1_freq", "tms_pump1_freq", "tms_heater_status", "tms_fault_code", "tms_comm_error"],
    },
    "cabinet_status": {
        "table": "emu_snapshot",
        "required_keys": ["cabinet_index", "emu_index"],
        "fields": ["ac_contactor1_status", "ac_breaker_status", "total_active_power", "device_comm_status", "pcs_run_mode", "fault_code_1", "bmu_comm_error", "emu_comm_error"],
    },
    "cabinet_energy": {
        "table": "emu_snapshot",
        "required_keys": ["cabinet_index", "emu_index"],
        "fields": ["cabinet_total_charge_energy", "cabinet_total_discharge_energy", "fault_code_1", "bmu_comm_error", "emu_comm_error"],
    },
    "emu_commands": {
        "table": "emu_snapshot",
        "required_keys": ["cabinet_index", "emu_index"],
        "fields": ["pcs_start_stop_command", "total_active_power_command", "fault_reset_command", "fault_code_1", "bmu_comm_error", "emu_comm_error"],
    },
}


class DeviceDataQueryTool:
    def __init__(self, adapter: TDengineHTTPAdapter, database: str) -> None:
        self.adapter = adapter
        self.database = database

    @classmethod
    def from_config(cls, config_path: str | Path, source_name: str = "tdengine_http") -> "DeviceDataQueryTool":
        config = load_config(config_path)
        source = config["sources"][source_name]
        database = source["allowed_databases"][0]
        return cls(TDengineHTTPAdapter(source_name, source), database)

    def query_device_data(
        self,
        data_type: str,
        station_id: str,
        device_index: str,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int = 1,
        fields: list[str] | None = None,
    ) -> dict:
        cfg = MAPPING.get(data_type)
        if not cfg:
            return self._error("INVALID_DATA_TYPE", "不支持的数据类型", "参考 schema 中的 data_type 枚举值")
        tags = self._parse_device_index(device_index)
        if "status" in tags:
            return tags
        for key in cfg["required_keys"]:
            if key not in tags:
                return self._error("MISSING_DEVICE_INDEX", f"缺少必需索引键 {key}", f"请补充 {key}")
        if limit < 1 or limit > 1000:
            return self._error("INVALID_LIMIT", "limit 超出范围", "limit 取值范围为 1-1000")
        sql = self._build_sql(fields or cfg["fields"], cfg["table"], station_id, tags, start_time, end_time, limit)
        result = self.adapter.query_sql(self.database, sql, 1 if start_time is None or end_time is None else limit)
        records = [dict(zip(result["columns"], row)) for row in result["rows"]]
        return {
            "status": "success",
            "data_type": data_type,
            "station_id": station_id,
            "device_index": device_index,
            "records": records,
            "query_info": {
                "super_table": cfg["table"],
                "time_range": "latest" if start_time is None or end_time is None else f"{start_time} - {end_time}",
                "limit": 1 if start_time is None or end_time is None else limit,
            },
        }

    def invoke(self, **kwargs) -> dict:
        return self.query_device_data(**kwargs)

    def _build_sql(
        self,
        fields: list[str],
        table: str,
        station_id: str,
        tags: dict[str, str],
        start_time: str | None,
        end_time: str | None,
        limit: int,
    ) -> str:
        field_sql = ", ".join(fields)
        tag_sql = " AND ".join(f"{key} = {self._quote(value)}" for key, value in tags.items())
        if start_time is None or end_time is None:
            return (
                f"SELECT ts, {field_sql} FROM {table} "
                f"WHERE station_id = {self._quote(station_id)} AND {tag_sql} AND ts > NOW - 7d "
                f"ORDER BY ts DESC LIMIT 1"
            )
        return (
            f"SELECT ts, {field_sql} FROM {table} "
            f"WHERE station_id = {self._quote(station_id)} AND {tag_sql} "
            f"AND ts >= {self._quote(start_time)} AND ts <= {self._quote(end_time)} "
            f"ORDER BY ts ASC LIMIT {limit}"
        )

    @staticmethod
    def _parse_device_index(device_index: str) -> dict:
        tags = {}
        try:
            for pair in device_index.split(","):
                key, value = pair.split(":", 1)
                key = key.strip()
                value = value.strip()
                if not key or not value:
                    raise ValueError
                tags[key] = value
        except ValueError:
            return {
                "status": "error",
                "code": "INVALID_DEVICE_INDEX",
                "message": "设备索引格式错误，应为 'key:value' 对，用逗号分隔",
                "hint": "示例: 'cabinet_index:0,bmu_common_index:0'",
            }
        return tags

    @staticmethod
    def _quote(value: str) -> str:
        text = str(value).replace("'", "''")
        return text if text.replace(".", "", 1).isdigit() else f"'{text}'"

    @staticmethod
    def _error(code: str, message: str, hint: str) -> dict:
        return {"status": "error", "code": code, "message": message, "hint": hint}
