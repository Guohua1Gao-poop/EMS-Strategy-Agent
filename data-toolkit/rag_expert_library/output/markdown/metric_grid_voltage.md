# 指标定义：grid_voltage / Metric definition: grid_voltage

- `doc_id`: `metric_grid_voltage`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `grid_voltage`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
grid_voltage 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
grid_voltage is a timeseries metric with default query_mode latest.

## 中文内容
grid_voltage 的含义是：Grid phase voltages。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_phase_a_voltage, grid_side_a_voltage, pcs_grid_side_a_voltage。别名包括：voltage, grid_phase_voltage。

## English Content
grid_voltage means: Grid phase voltages. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_phase_a_voltage, grid_side_a_voltage, pcs_grid_side_a_voltage. Aliases: voltage, grid_phase_voltage.

## Keywords ZH
grid_voltage, voltage, grid_phase_voltage, Grid phase voltages

## Keywords EN
grid_voltage, voltage, grid_phase_voltage, Grid phase voltages

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_voltage",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_voltage

## Related Docs
usage_grid_voltage_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
