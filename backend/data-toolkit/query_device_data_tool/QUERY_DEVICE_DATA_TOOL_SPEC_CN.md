# `query_device_data` 工具说明

## 1. 概述

`query_device_data` 是一个面向储能系统与光伏系统的标准化时序数据查询工具，用于查询指定站点、指定设备的最新实时值或历史时序数据。

该工具适合接入 Agent、插件或工具编排层。调用方无需直接了解 TDengine 的超级表结构、字段名称或标签过滤规则，只需按照标准参数传入查询条件即可。

工具内部遵循以下原则：

- 基于超级表查询
- 使用标签字段过滤设备
- 按时间范围筛选数据
- 使用 `LIMIT` 控制返回条数
- 默认返回与业务语义对应的核心字段
- 支持返回部分故障码和故障状态字段

## 2. 工具名称

```json
{
  "name": "query_device_data"
}
```

## 3. 工具描述

查询储能/光伏系统中指定设备的最新实时值或历史时序数据。支持电池 SOC、电池总压、电池温度、电池状态、单体电压列表、单体温度列表、电网功率、PCS 功率、光伏功率、表计数据、温控系统数据、机柜状态与能量数据等。调用时需提供站点标识、设备索引、数据类型以及可选时间范围。工具会自动映射到对应 TDengine 超级表并返回标准化结果。

## 4. 输入参数

### 4.1 参数结构

```json
{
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
        "emu_commands"
      ]
    },
    "station_id": {
      "type": "string"
    },
    "device_index": {
      "type": "string"
    },
    "start_time": {
      "type": "string",
      "format": "date-time"
    },
    "end_time": {
      "type": "string",
      "format": "date-time"
    },
    "limit": {
      "type": "integer",
      "minimum": 1,
      "maximum": 1000,
      "default": 1
    },
    "fields": {
      "type": "array",
      "items": {
        "type": "string"
      }
    }
  },
  "required": ["data_type", "station_id", "device_index"],
  "additionalProperties": false
}
```

### 4.2 字段说明

- `data_type`
  业务数据类型。决定查询使用的超级表、必需索引键和默认返回字段。
- `station_id`
  站点标识，例如 `client002`、`HFHYZHEMSV3`。
- `device_index`
  设备索引组合，格式为 `key:value,key:value`。用于构造 TDengine 标签过滤条件。
- `start_time`
  查询起始时间，ISO8601 格式。未提供时默认查询最新一条记录。
- `end_time`
  查询结束时间，ISO8601 格式。未提供时默认查询最新一条记录。
- `limit`
  历史范围查询时的最大返回条数，范围为 `1-1000`。最新值查询时固定返回 `1` 条。
- `fields`
  可选。用于覆盖默认返回字段，按需指定要返回的字段列表。

## 5. `device_index` 说明

`device_index` 用于表达设备标签过滤条件，格式必须为：

```text
key1:value1,key2:value2
```

示例：

- `ems_index:0`
- `pcs_index:0`
- `pv_index:0`
- `pvcon_index:0`
- `grid_meter_index:0`
- `tms_index:0`
- `cabinet_index:0,bmu_common_index:0`
- `cabinet_index:0,emu_index:0`

说明：

- 多个索引键之间使用英文逗号分隔
- 每个索引项必须为 `key:value` 形式
- 不同 `data_type` 对应的必需索引键不同，必须完整提供

## 6. 完整 `data_type` 映射规则

| `data_type` | 超级表名 | 必需索引键 | 默认返回字段 | 是否包含故障码 |
| --- | --- | --- | --- | --- |
| `soc` | `bmu_common_snapshot` | `cabinet_index`, `bmu_common_index` | `soc`, `total_voltage`, `total_current`, `charge_enable`, `discharge_enable`, `fault_code`, `system_fault_level` | 是 |
| `battery_voltage` | `bmu_common_snapshot` | `cabinet_index`, `bmu_common_index` | `total_voltage`, `max_cell_voltage_value`, `min_cell_voltage_value`, `fault_code`, `system_fault_level` | 是 |
| `battery_temp` | `bmu_common_snapshot` | `cabinet_index`, `bmu_common_index` | `max_cell_temp_value`, `min_cell_temp_value`, `cell_avg_temp`, `fault_code`, `system_fault_level` | 是 |
| `battery_status` | `bmu_common_snapshot` | `cabinet_index`, `bmu_common_index` | `battery_status`, `charge_discharge_status`, `bms_device_comm_status`, `insulation_resistance`, `fault_code`, `system_fault_level` | 是 |
| `cell_voltages` | `bmu_snapshot` | `cabinet_index`, `bmu_common_index` | `cell_voltage_list_json` | 否 |
| `cell_temps` | `bmu_snapshot` | `cabinet_index`, `bmu_common_index` | `cell_temp_list_json` | 否 |
| `grid_power` | `ems_snapshot` | `ems_index` | `grid_total_active_power`, `grid_total_reactive_power`, `grid_total_energy_import`, `grid_total_energy_export`, `ems_fault_code_1`, `ems_pv_inverter_comm_fault_1` | 是 |
| `grid_phase` | `ems_snapshot` | `ems_index` | `grid_phase_a_voltage`, `grid_phase_a_current`, `grid_phase_a_active_power`, `grid_phase_b_voltage`, `grid_phase_b_current`, `grid_phase_b_active_power`, `grid_phase_c_voltage`, `grid_phase_c_current`, `grid_phase_c_active_power`, `ems_fault_code_1`, `ems_pv_inverter_comm_fault_1` | 是 |
| `pcs_power` | `pcs_snapshot` | `pcs_index` | `dc_side_output_power`, `pcs_grid_side_total_active_power`, `pcs_ac_accumulated_charge_energy`, `pcs_ac_accumulated_discharge_energy`, `pcs_fault_code_1 ~ pcs_fault_code_13` | 是 |
| `pcs_status` | `pcs_snapshot` | `pcs_index` | `pcs_run_status`, `pcs_run_mode`, `pcs_temperature`, `device_comm_status`, `pcs_fault_code_1 ~ pcs_fault_code_13` | 是 |
| `pcs_grid_side` | `pcs_snapshot` | `pcs_index` | `pcs_grid_side_a_voltage`, `pcs_grid_side_a_current`, `pcs_grid_side_a_active_power`, `pcs_grid_side_b_voltage`, `pcs_grid_side_b_current`, `pcs_grid_side_b_active_power`, `pcs_grid_side_c_voltage`, `pcs_grid_side_c_current`, `pcs_grid_side_c_active_power`, `pcs_fault_code_1 ~ pcs_fault_code_13` | 是 |
| `pv_power` | `pv_snapshot` | `pv_index` | `pv_total_power`, `pv_daily_generation`, `pv_total_generation`, `device_fault_code`, `pv_inverter_comm_error` | 是 |
| `pv_detail` | `pv_snapshot` | `pv_index` | `pv_count_detail_json`, `device_fault_code`, `pv_inverter_comm_error` | 是 |
| `third_pv_power` | `third_pv_snapshot` | `pv_index` | `pv_total_power`, `pv_daily_generation`, `pv_total_generation`, `device_fault_code` | 是 |
| `pvcon_power` | `pvcon_snapshot` | `pvcon_index` | `pvcon_total_power`, `pvcon_daily_generation`, `pvcon_total_generation` | 否 |
| `pvcon_detail` | `pvcon_snapshot` | `pvcon_index` | `pvcon_power_list_json` | 否 |
| `grid_meter` | `grid_meter_snapshot` | `grid_meter_index` | `grid_side_total_active_power`, `grid_side_total_energy_import`, `grid_side_total_energy_export`, `pv_meter_comm_fault_1`, `cabinet_meter_comm_error` | 是 |
| `grid_meter_phase` | `grid_meter_snapshot` | `grid_meter_index` | `grid_side_a_voltage`, `grid_side_a_current`, `grid_side_a_active_power`, `pv_meter_comm_fault_1`, `cabinet_meter_comm_error` | 是 |
| `tms` | `tms_snapshot` | `tms_index` | `tms_outlet_temp`, `tms_inlet_temp`, `tms_compressor1_freq`, `tms_pump1_freq`, `tms_heater_status`, `tms_fault_code`, `tms_comm_error` | 是 |
| `cabinet_status` | `emu_snapshot` | `cabinet_index`, `emu_index` | `ac_contactor1_status`, `ac_breaker_status`, `total_active_power`, `device_comm_status`, `pcs_run_mode`, `fault_code_1`, `bmu_comm_error`, `emu_comm_error` | 是 |
| `cabinet_energy` | `emu_snapshot` | `cabinet_index`, `emu_index` | `cabinet_total_charge_energy`, `cabinet_total_discharge_energy`, `fault_code_1`, `bmu_comm_error`, `emu_comm_error` | 是 |
| `emu_commands` | `emu_snapshot` | `cabinet_index`, `emu_index` | `pcs_start_stop_command`, `total_active_power_command`, `fault_reset_command`, `fault_code_1`, `bmu_comm_error`, `emu_comm_error` | 是 |

## 7. 查询模式

工具支持两种查询模式。

### 7.1 最新值查询

当 `start_time` 或 `end_time` 未提供时，工具执行最新值查询。

查询特征：

- 自动按 `ts DESC` 排序
- 自动 `LIMIT 1`
- 自动附加 `ts > NOW - 7d`
- 返回最近 7 天内最新的一条数据

### 7.2 历史范围查询

当同时提供 `start_time` 和 `end_time` 时，工具执行历史范围查询。

查询特征：

- 条件为 `ts >= start_time AND ts <= end_time`
- 按 `ts ASC` 升序返回
- 返回条数受 `limit` 控制

## 8. 输出格式

### 8.1 成功响应：最新一条数据

```json
{
  "status": "success",
  "data_type": "soc",
  "station_id": "client002",
  "device_index": "cabinet_index:0,bmu_common_index:0",
  "records": [
    {
      "ts": "2026-05-19T10:23:45.123Z",
      "soc": 85.6,
      "total_voltage": 768.2,
      "total_current": 12.5,
      "fault_code": 0,
      "system_fault_level": 0
    }
  ],
  "query_info": {
    "super_table": "bmu_common_snapshot",
    "time_range": "latest",
    "limit": 1
  }
}
```

### 8.2 成功响应：历史范围数据

```json
{
  "status": "success",
  "data_type": "grid_power",
  "station_id": "client002",
  "device_index": "ems_index:0",
  "records": [
    {
      "ts": "2026-05-19T08:00:00Z",
      "grid_total_active_power": 50.2,
      "ems_fault_code_1": 0
    },
    {
      "ts": "2026-05-19T08:00:10Z",
      "grid_total_active_power": 51.3,
      "ems_fault_code_1": 0
    }
  ],
  "query_info": {
    "super_table": "ems_snapshot",
    "time_range": "2026-05-19T08:00:00Z - 2026-05-19T09:00:00Z",
    "limit": 1000
  }
}
```

### 8.3 错误响应

```json
{
  "status": "error",
  "code": "INVALID_DEVICE_INDEX",
  "message": "设备索引格式错误，应为 'key:value' 对，用逗号分隔",
  "hint": "示例: 'cabinet_index:0,bmu_common_index:0'"
}
```

## 9. 返回字段说明

- `status`
  调用状态，取值为 `success` 或 `error`。
- `data_type`
  实际查询的数据类型。
- `station_id`
  实际查询的站点标识。
- `device_index`
  实际使用的设备索引条件。
- `records`
  查询结果记录列表。每条记录包含时间戳 `ts` 和对应业务字段。
- `query_info.super_table`
  实际查询的 TDengine 超级表名。
- `query_info.time_range`
  查询时间范围描述，可能为 `latest` 或具体时间段。
- `query_info.limit`
  实际生效的返回条数限制。

## 10. 调用示例

### 10.1 查询最新 SOC

```json
{
  "tool": "query_device_data",
  "args": {
    "data_type": "soc",
    "station_id": "client002",
    "device_index": "cabinet_index:0,bmu_common_index:0"
  }
}
```

### 10.2 查询过去 1 小时并网点总有功功率

```json
{
  "tool": "query_device_data",
  "args": {
    "data_type": "grid_power",
    "station_id": "client002",
    "device_index": "ems_index:0",
    "start_time": "2026-05-19T08:00:00Z",
    "end_time": "2026-05-19T09:00:00Z",
    "limit": 1000
  }
}
```

### 10.3 查询 PCS 功率及故障码

```json
{
  "tool": "query_device_data",
  "args": {
    "data_type": "pcs_power",
    "station_id": "client002",
    "device_index": "pcs_index:0"
  }
}
```

### 10.4 查询电池状态

```json
{
  "tool": "query_device_data",
  "args": {
    "data_type": "battery_status",
    "station_id": "client002",
    "device_index": "cabinet_index:0,bmu_common_index:0"
  }
}
```

### 10.5 查询单体电压列表

```json
{
  "tool": "query_device_data",
  "args": {
    "data_type": "cell_voltages",
    "station_id": "client002",
    "device_index": "cabinet_index:0,bmu_common_index:0"
  }
}
```

### 10.6 指定返回字段

```json
{
  "tool": "query_device_data",
  "args": {
    "data_type": "pv_power",
    "station_id": "client002",
    "device_index": "pv_index:0",
    "fields": ["pv_total_power", "device_fault_code"]
  }
}
```

## 11. 错误码说明

| 错误码 | 含义 | 说明 |
| --- | --- | --- |
| `INVALID_DATA_TYPE` | 数据类型不支持 | `data_type` 不在支持范围内 |
| `INVALID_DEVICE_INDEX` | 设备索引格式错误 | `device_index` 不是合法的 `key:value` 结构 |
| `MISSING_DEVICE_INDEX` | 缺少必需索引键 | 传入的 `device_index` 未包含当前 `data_type` 所需全部索引 |
| `INVALID_LIMIT` | 返回条数不合法 | `limit` 不在 `1-1000` 范围内 |

如果底层 TDengine 查询失败，工具会继续向上抛出数据库层错误，供 Agent 或插件框架统一处理。

## 12. 故障信息支持说明

该工具当前不仅支持运行测点查询，也支持部分故障信息查询。

支持方式分为两类：

- 直接返回故障码字段
  例如 `fault_code`、`system_fault_level`、`pcs_fault_code_1`、`device_fault_code`、`tms_fault_code`
- 返回通信故障或异常状态字段
  例如 `bmu_comm_error`、`emu_comm_error`、`pv_inverter_comm_error`、`tms_comm_error`

需要注意：

- 不是所有 `data_type` 都有故障码字段
- `cell_voltages`、`cell_temps`、`pvcon_power`、`pvcon_detail` 不包含独立故障码字段
- JSON 字段如 `cell_voltage_list_json`、`pv_count_detail_json`、`pvcon_power_list_json` 需要由客户端自行解析

## 13. 内部实现规则

工具内部实现遵循以下固定规则：

- 使用 `data_type` 映射到超级表名、必需索引键和默认字段
- 将 `device_index` 解析为标签字典
- 以 `station_id` 和标签条件构造 `WHERE` 过滤
- 未提供完整时间范围时查询最近 7 天内最新一条
- 提供完整时间范围时按升序查询历史数据
- 如传入 `fields`，则优先使用 `fields` 覆盖默认字段
- 查询结果统一转换为 `records` 列表

## 14. Agent 使用建议

- 优先从用户问题中抽取 `station_id`
- 再根据设备对象确定 `device_index`
- 根据查询意图映射 `data_type`
- 如果用户表达的是“最新值”，不要传时间范围
- 如果用户表达的是“过去一小时”“某个时间段”，应补充 `start_time`、`end_time` 和合理的 `limit`
- 如果用户明确要求故障码，优先选择包含故障字段的 `data_type`
- 如果用户只关心部分字段，可显式传入 `fields`

## 15. 适合作为插件文档时的说明语

可将该工具描述为：

> 用于查询储能系统和光伏系统设备实时值、历史时序数据及部分故障字段的标准工具。支持按站点、设备索引和时间范围访问 TDengine 中的标准业务测点，返回统一 JSON 结果，适合 Agent 自动调用。
