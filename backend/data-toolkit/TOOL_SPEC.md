# Agent Data Toolkit 调用说明

## 1. 概述

本文档定义 `agent_data_toolkit` 的统一调用协议、工具列表、输入输出字段和示例请求。

当前支持的数据源：

- `mysql_main`
- `tdengine_http`

当前支持的工具：

- `get_data`
- `list_sources`
- `list_databases`
- `list_tables`
- `describe_table`
- `preview_table`
- `query_table`
- `query_timeseries`
- `query_sql`

统一调用入口有两种：

- CLI: `python tool_cli.py --tool <tool_name> --args <json>`
- HTTP: `POST /invoke`

HTTP 测试服务启动方式：

```powershell
uvicorn test_api:app --host 127.0.0.1 --port 8000
```

HTTP 文档地址：

- `http://127.0.0.1:8000/docs`

---

## 2. 统一调用协议

### 2.1 请求格式

所有工具统一使用以下请求结构：

```json
{
  "tool": "工具名",
  "args": {},
  "request_id": "可选请求ID"
}
```

字段说明：

- `tool`: 字符串，必填，工具名称
- `args`: 对象，必填，工具参数
- `request_id`: 字符串，可选，用于链路跟踪

### 2.2 成功响应格式

```json
{
  "ok": true,
  "data": {},
  "error": null,
  "meta": {
    "elapsed_ms": 35
  },
  "request_id": null
}
```

字段说明：

- `ok`: 是否成功
- `data`: 工具返回数据
- `error`: 成功时为 `null`
- `meta.elapsed_ms`: 查询耗时，单位毫秒
- `request_id`: 原样回传请求ID

### 2.3 失败响应格式

HTTP 接口失败时返回 `400`，响应体格式如下：

```json
{
  "detail": {
    "ok": false,
    "data": null,
    "error": {
      "code": "ValueError",
      "message": "Only read-only SQL is allowed."
    },
    "meta": {
      "elapsed_ms": 1
    },
    "request_id": null
  }
}
```

字段说明：

- `detail.error.code`: 错误类型
- `detail.error.message`: 错误信息

---

## 3. 工具说明

## 3.0 `get_data`

### 功能

统一语义数据调用入口。外部只需要告诉工具“想查什么指标”，工具会根据指标说明库自动定位数据源、表和字段。

### 适用场景

- 想查询最新 SOC 值
- 想查询某个时间段内的 SOC 变化
- 想查询功率信息
- 想查询设备信息

### 输入

最新 SOC：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "latest"
  }
}
```

时间段 SOC：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "range",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-21T00:00:00Z",
    "limit": 10,
    "order": "ASC"
  }
}
```

最新功率：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "power",
    "query_mode": "latest"
  }
}
```

设备信息：

```json
{
  "tool": "get_data",
  "args": {
    "metric": "device_info",
    "query_mode": "list",
    "limit": 5
  }
}
```

### 输入字段

- `metric`: 字符串，必填。当前已支持 `soc`、`power`、`device_info`
- `query_mode`: 字符串，可选。常见值：`latest`、`range`、`list`
- `start_time`: 字符串。范围查询必填
- `end_time`: 字符串。范围查询必填
- `limit`: 整数，可选
- `filters`: 数组，可选。适用于表数据筛选
- `fields`: 数组，可选。指定返回字段
- `source_hint`: 字符串，可选。给工具一个优先数据源提示
- `entity_id`: 字符串，可选。按设备或实体筛选
- `order`: 字符串，可选。`ASC` / `DESC`

### 输出

最新 SOC 示例：

```json
{
  "ok": true,
  "data": {
    "metric": "soc",
    "query_mode": "latest",
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table": "bmu_common_client002_0_0_0_0",
    "field": "soc",
    "columns": ["ts", "soc"],
    "rows": [
      ["2026-03-27T07:08:31.220Z", 0]
    ],
    "row_count": 1
  },
  "error": null,
  "meta": {
    "elapsed_ms": 259
  },
  "request_id": null
}
```

### 输出字段

- `metric`: 实际查询的指标名
- `query_mode`: 实际查询模式
- `source`: 实际使用的数据源
- `database`: 实际使用的数据库
- `table`: 实际使用的表
- `field`: 实际使用的字段
- `columns`: 返回字段名列表
- `rows`: 返回数据
- `row_count`: 返回条数

### 当前指标说明

- `soc`
  - 最新 SOC：`{"metric":"soc","query_mode":"latest"}`
  - 时间段 SOC：`{"metric":"soc","query_mode":"range","start_time":"...","end_time":"..."}`
- `soh`
  - 最新 SOH：`{"metric":"soh","query_mode":"latest"}`
- `battery_voltage`
  - 最新电池总电压：`{"metric":"battery_voltage","query_mode":"latest"}`
- `battery_current`
  - 最新电池总电流：`{"metric":"battery_current","query_mode":"latest"}`
- `battery_power`
  - 最新电池功率：`{"metric":"battery_power","query_mode":"latest"}`
- `charge_energy`
  - 最新累计充电能量：`{"metric":"charge_energy","query_mode":"latest"}`
- `discharge_energy`
  - 最新累计放电能量：`{"metric":"discharge_energy","query_mode":"latest"}`
- `cell_voltage_max`
  - 最新最高电芯电压：`{"metric":"cell_voltage_max","query_mode":"latest"}`
- `cell_voltage_min`
  - 最新最低电芯电压：`{"metric":"cell_voltage_min","query_mode":"latest"}`
- `cell_temp_max`
  - 最新最高电芯温度：`{"metric":"cell_temp_max","query_mode":"latest"}`
- `cell_temp_min`
  - 最新最低电芯温度：`{"metric":"cell_temp_min","query_mode":"latest"}`
- `cell_temp_avg`
  - 最新平均电芯温度：`{"metric":"cell_temp_avg","query_mode":"latest"}`
- `insulation_resistance`
  - 最新绝缘值：`{"metric":"insulation_resistance","query_mode":"latest"}`
- `power`
  - 最新功率：`{"metric":"power","query_mode":"latest"}`
- `ems_power`
  - 最新 EMS 功率：`{"metric":"ems_power","query_mode":"latest"}`
- `pcs_power`
  - 最新 PCS 功率：`{"metric":"pcs_power","query_mode":"latest"}`
- `pv_power`
  - 最新光伏功率：`{"metric":"pv_power","query_mode":"latest"}`
- `pvcon_power`
  - 最新变流器功率：`{"metric":"pvcon_power","query_mode":"latest"}`
- `grid_power`
  - 最新并网功率：`{"metric":"grid_power","query_mode":"latest"}`
- `grid_energy_import`
  - 最新电网输入电量：`{"metric":"grid_energy_import","query_mode":"latest"}`
- `grid_energy_export`
  - 最新电网输出电量：`{"metric":"grid_energy_export","query_mode":"latest"}`
- `grid_voltage`
  - 最新电网电压：`{"metric":"grid_voltage","query_mode":"latest"}`
- `grid_current`
  - 最新电网电流：`{"metric":"grid_current","query_mode":"latest"}`
- `frequency`
  - 最新频率：`{"metric":"frequency","query_mode":"latest"}`
- `pcs_temperature`
  - 最新 PCS 温度：`{"metric":"pcs_temperature","query_mode":"latest"}`
- `tms_outlet_temp`
  - 最新 TMS 出口温度：`{"metric":"tms_outlet_temp","query_mode":"latest"}`
- `tms_inlet_temp`
  - 最新 TMS 入口温度：`{"metric":"tms_inlet_temp","query_mode":"latest"}`
- `pv_generation_daily`
  - 最新日发电量：`{"metric":"pv_generation_daily","query_mode":"latest"}`
- `pv_generation_total`
  - 最新总发电量：`{"metric":"pv_generation_total","query_mode":"latest"}`
- `fault_code`
  - 最新故障码：`{"metric":"fault_code","query_mode":"latest"}`
- `device_info`
  - 设备列表：`{"metric":"device_info","query_mode":"list","limit":5}`
- `device_tree`
  - 设备树：`{"metric":"device_tree","query_mode":"list","limit":50}`
- `station_info`
  - 站点信息：`{"metric":"station_info","query_mode":"list","limit":20}`
- `site_configuration`
  - 站点配置：`{"metric":"site_configuration","query_mode":"list","limit":20}`
- `optimization_config`
  - 优化配置：`{"metric":"optimization_config","query_mode":"list","limit":20}`
- `general_config`
  - 用户通用配置：`{"metric":"general_config","query_mode":"list","limit":20}`
- `alarm_snapshot`
  - 告警快照：`{"metric":"alarm_snapshot","query_mode":"list","limit":50}`
- `alarm_dict`
  - 告警字典：`{"metric":"alarm_dict","query_mode":"list","limit":100}`
- `work_order`
  - 工单信息：`{"metric":"work_order","query_mode":"list","limit":50}`
- `work_order_attachment`
  - 工单附件：`{"metric":"work_order_attachment","query_mode":"list","limit":50}`
- `export_record`
  - 导出记录：`{"metric":"export_record","query_mode":"list","limit":50}`
- `config_sync_log`
  - 配置同步日志：`{"metric":"config_sync_log","query_mode":"list","limit":50}`
- `system_user`
  - 系统用户：`{"metric":"system_user","query_mode":"list","limit":50}`
- `system_role`
  - 系统角色：`{"metric":"system_role","query_mode":"list","limit":50}`
- `system_department`
  - 系统部门：`{"metric":"system_department","query_mode":"list","limit":50}`
- `system_config`
  - 系统配置：`{"metric":"system_config","query_mode":"list","limit":100}`
- `dict_type`
  - 字典类型：`{"metric":"dict_type","query_mode":"list","limit":100}`
- `dict_data`
  - 字典数据：`{"metric":"dict_data","query_mode":"list","limit":100}`
- `system_job`
  - 定时任务定义：`{"metric":"system_job","query_mode":"list","limit":100}`
- `system_job_log`
  - 定时任务日志：`{"metric":"system_job_log","query_mode":"list","limit":100}`
- `login_log`
  - 登录日志：`{"metric":"login_log","query_mode":"list","limit":100}`
- `operation_log`
  - 操作审计日志：`{"metric":"operation_log","query_mode":"list","limit":100}`
- `system_menu`
  - 菜单信息：`{"metric":"system_menu","query_mode":"list","limit":100}`
- `system_post`
  - 岗位信息：`{"metric":"system_post","query_mode":"list","limit":100}`

---

## 3.1 `list_sources`

### 功能

列出当前可用的数据源。

### 输入

```json
{
  "tool": "list_sources",
  "args": {}
}
```

### 输入字段

- 无

### 输出

```json
{
  "ok": true,
  "data": [
    {
      "source": "mysql_main",
      "type": "mysql",
      "allowed_databases": ["emscloud"]
    },
    {
      "source": "tdengine_http",
      "type": "tdengine_http",
      "allowed_databases": ["ems_cloud"]
    }
  ],
  "error": null,
  "meta": {
    "elapsed_ms": 0
  },
  "request_id": null
}
```

### 输出字段

- `source`: 数据源名称
- `type`: 数据源类型
- `allowed_databases`: 允许访问的数据库列表

---

## 3.2 `list_databases`

### 功能

列出指定数据源下允许访问的数据库。

### 输入

```json
{
  "tool": "list_databases",
  "args": {
    "source": "mysql_main"
  }
}
```

### 输入字段

- `source`: 字符串，必填，数据源名称

### 输出

```json
{
  "ok": true,
  "data": [
    {
      "database": "emscloud"
    }
  ],
  "error": null,
  "meta": {
    "elapsed_ms": 927
  },
  "request_id": null
}
```

### 输出字段

- `database`: 数据库名称

---

## 3.3 `list_tables`

### 功能

分页列出数据库中的表或超级表。

### 输入

```json
{
  "tool": "list_tables",
  "args": {
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table_kind": "all",
    "page": 1,
    "page_size": 20
  }
}
```

### 输入字段

- `source`: 字符串，必填，数据源名称
- `database`: 字符串，必填，数据库名称
- `table_kind`: 字符串，可选，`all` / `table` / `stable`
- `page`: 整数，可选，页码，默认 `1`
- `page_size`: 整数，可选，每页条数，默认 `100`

### 输出

```json
{
  "ok": true,
  "data": {
    "items": [
      {
        "table_name": "bmu_snapshot",
        "table_kind": "stable"
      },
      {
        "table_name": "bmu_common_client002_0_0_0_0",
        "table_kind": "table"
      }
    ],
    "page": 1,
    "page_size": 20,
    "has_more": true,
    "total": 58
  },
  "error": null,
  "meta": {
    "elapsed_ms": 149
  },
  "request_id": null
}
```

### 输出字段

- `items`: 表项列表
- `items[].table_name`: 表名
- `items[].table_kind`: 表类型
- `page`: 当前页码
- `page_size`: 当前每页数量
- `has_more`: 是否还有下一页
- `total`: 总数

---

## 3.4 `describe_table`

### 功能

返回指定表的字段结构。

### 输入

```json
{
  "tool": "describe_table",
  "args": {
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table": "ems_client002_0"
  }
}
```

### 输入字段

- `source`: 字符串，必填
- `database`: 字符串，必填
- `table`: 字符串，必填

### 输出

TDengine 示例：

```json
{
  "ok": true,
  "data": {
    "database": "ems_cloud",
    "table": "ems_client002_0",
    "columns": [
      {
        "name": "ts",
        "type": "TIMESTAMP",
        "length": 8,
        "note": "",
        "compress": "delta-i",
        "encode": "lz4",
        "level": "medium"
      }
    ]
  },
  "error": null,
  "meta": {
    "elapsed_ms": 66
  },
  "request_id": null
}
```

### 输出字段

TDengine 输出字段：

- `name`: 字段名
- `type`: 字段类型
- `length`: 长度
- `note`: 备注，TAG 字段通常会显示 `TAG`
- `compress`: 压缩方式
- `encode`: 编码方式
- `level`: 压缩级别

MySQL 输出字段：

- `name`
- `type`
- `nullable`
- `key`
- `default`
- `extra`

---

## 3.5 `preview_table`

### 功能

返回指定表的少量样例数据。

### 输入

```json
{
  "tool": "preview_table",
  "args": {
    "source": "mysql_main",
    "database": "emscloud",
    "table": "device_info",
    "limit": 2
  }
}
```

### 输入字段

- `source`: 字符串，必填
- `database`: 字符串，必填
- `table`: 字符串，必填
- `limit`: 整数，可选，默认 `5`，最大 `20`
- `order_by`: 字符串，可选，例如 `ts DESC`

### 输出

```json
{
  "ok": true,
  "data": {
    "database": "emscloud",
    "table": "device_info",
    "columns": [
      "site_code",
      "ems_id",
      "device_id"
    ],
    "rows": [
      [
        "client002",
        "EMS-LOCAL-0001",
        "BMS_client002_1_4_1_2"
      ]
    ],
    "row_count": 1
  },
  "error": null,
  "meta": {
    "elapsed_ms": 1261
  },
  "request_id": null
}
```

### 输出字段

- `database`: 数据库名
- `table`: 表名
- `columns`: 返回字段名列表
- `rows`: 数据行列表
- `row_count`: 返回行数

---

## 3.6 `query_table`

### 功能

按结构化条件查询表数据，不需要直接写 SQL。

### 输入

```json
{
  "tool": "query_table",
  "args": {
    "source": "mysql_main",
    "database": "emscloud",
    "table": "device_info",
    "columns": ["site_code", "ems_id", "device_id"],
    "filters": [
      {
        "field": "site_code",
        "op": "=",
        "value": "client002"
      }
    ],
    "order_by": [
      {
        "field": "device_id",
        "direction": "ASC"
      }
    ],
    "limit": 10,
    "offset": 0
  }
}
```

### 输入字段

- `source`: 字符串，必填
- `database`: 字符串，必填
- `table`: 字符串，必填
- `columns`: 数组，可选，不填默认 `["*"]`
- `filters`: 数组，可选
- `filters[].field`: 字段名
- `filters[].op`: 操作符
- `filters[].value`: 条件值
- `order_by`: 数组，可选
- `order_by[].field`: 排序字段
- `order_by[].direction`: `ASC` / `DESC`
- `limit`: 整数，可选
- `offset`: 整数，可选

### 支持的操作符

- `=`
- `!=`
- `>`
- `>=`
- `<`
- `<=`
- `IN`
- `BETWEEN`

### 输出

```json
{
  "ok": true,
  "data": {
    "database": "emscloud",
    "columns": ["site_code", "ems_id", "device_id"],
    "rows": [
      ["client002", "EMS-LOCAL-0001", "BMS_client002_1_4_1_2"]
    ],
    "row_count": 1
  },
  "error": null,
  "meta": {
    "elapsed_ms": 42
  },
  "request_id": null
}
```

### 输出字段

- `database`
- `columns`
- `rows`
- `row_count`

---

## 3.7 `query_timeseries`

### 功能

按时间范围查询时序数据，适合 TDengine 数据读取。

### 输入

```json
{
  "tool": "query_timeseries",
  "args": {
    "source": "tdengine_http",
    "database": "ems_cloud",
    "table": "ems_client002_0",
    "time_field": "ts",
    "start_time": "2026-03-20T00:00:00Z",
    "end_time": "2026-03-21T00:00:00Z",
    "columns": ["ts", "grid_total_active_power"],
    "limit": 3,
    "order": "ASC"
  }
}
```

### 输入字段

- `source`: 字符串，必填
- `database`: 字符串，必填
- `table`: 字符串，必填
- `time_field`: 字符串，可选，默认 `ts`
- `start_time`: 字符串，必填
- `end_time`: 字符串，必填
- `columns`: 数组，可选
- `limit`: 整数，可选，默认 `500`
- `order`: 字符串，可选，`ASC` / `DESC`
- `aggregate`: 字符串，可选，例如 `avg`
- `interval`: 字符串，可选，例如 `5m`

### 输出

```json
{
  "ok": true,
  "data": {
    "database": "ems_cloud",
    "columns": [
      "ts",
      "grid_total_active_power"
    ],
    "rows": [
      [
        "2026-03-20T09:17:30.477Z",
        110
      ]
    ],
    "row_count": 1
  },
  "error": null,
  "meta": {
    "elapsed_ms": 56
  },
  "request_id": null
}
```

### 输出字段

- `database`
- `columns`
- `rows`
- `row_count`

---

## 3.8 `query_sql`

### 功能

执行只读 SQL 查询，适合作为保底工具。

### 输入

```json
{
  "tool": "query_sql",
  "args": {
    "source": "mysql_main",
    "database": "emscloud",
    "sql": "SELECT site_code, ems_id FROM device_info LIMIT 5",
    "limit": 5
  }
}
```

### 输入字段

- `source`: 字符串，必填
- `database`: 字符串，必填
- `sql`: 字符串，必填
- `limit`: 整数，可选

### 输出

```json
{
  "ok": true,
  "data": {
    "database": "emscloud",
    "columns": ["site_code", "ems_id"],
    "rows": [
      ["client002", "EMS-LOCAL-0001"]
    ],
    "row_count": 1
  },
  "error": null,
  "meta": {
    "elapsed_ms": 23
  },
  "request_id": null
}
```

### 输出字段

- `database`
- `columns`
- `rows`
- `row_count`

### 限制

只允许以下只读语句前缀：

- `SELECT`
- `SHOW`
- `DESCRIBE`
- `DESC`
- `EXPLAIN`

禁止：

- `INSERT`
- `UPDATE`
- `DELETE`
- `DROP`
- `ALTER`
- `TRUNCATE`
- `CREATE`
- 多语句执行

---

## 4. 测试建议

推荐测试顺序：

1. `GET /health`
2. `GET /tools`
3. `POST /invoke` 调用 `list_sources`
4. `POST /invoke` 调用 `list_databases`
5. `POST /invoke` 调用 `list_tables`
6. `POST /invoke` 调用 `describe_table`
7. `POST /invoke` 调用 `preview_table`
8. `POST /invoke` 调用 `query_timeseries`

---

## 5. 示例文件位置

现成示例请求位于：

- [examples](./examples)

例如：

- `examples/list_mysql_databases.json`
- `examples/list_td_tables.json`
- `examples/preview_mysql_device_info.json`
- `examples/describe_td_table.json`
- `examples/query_td_timeseries.json`

---

## 6. 当前版本说明

当前版本已实现并验证：

- MySQL 数据访问
- TDengine HTTP 数据访问
- 统一协议输出
- 基础只读安全限制

当前未纳入：

- TDengine TCP 原生驱动访问
- 字段脱敏策略
- 完整认证鉴权
