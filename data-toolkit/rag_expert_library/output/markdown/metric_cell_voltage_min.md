# 指标定义：cell_voltage_min / Metric definition: cell_voltage_min

- `doc_id`: `metric_cell_voltage_min`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `cell_voltage_min`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
cell_voltage_min 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
cell_voltage_min is a timeseries metric with default query_mode latest.

## 中文内容
cell_voltage_min 的含义是：Minimum cell voltage。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：min_cell_voltage_value。别名包括：min_cell_voltage, cell_voltage_min_value。

## English Content
cell_voltage_min means: Minimum cell voltage. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: min_cell_voltage_value. Aliases: min_cell_voltage, cell_voltage_min_value.

## Keywords ZH
cell_voltage_min, min_cell_voltage, cell_voltage_min_value, Minimum cell voltage

## Keywords EN
cell_voltage_min, min_cell_voltage, cell_voltage_min_value, Minimum cell voltage

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "cell_voltage_min",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
cell_voltage_min

## Related Docs
usage_cell_voltage_min_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
