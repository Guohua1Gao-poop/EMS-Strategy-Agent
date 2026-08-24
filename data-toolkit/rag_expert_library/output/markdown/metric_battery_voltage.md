# 指标定义：battery_voltage / Metric definition: battery_voltage

- `doc_id`: `metric_battery_voltage`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `battery_voltage`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
battery_voltage 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
battery_voltage is a timeseries metric with default query_mode latest.

## 中文内容
battery_voltage 的含义是：Battery total voltage。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：total_voltage, bus_output_voltage。别名包括：total_voltage, battery_total_voltage。

## English Content
battery_voltage means: Battery total voltage. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: total_voltage, bus_output_voltage. Aliases: total_voltage, battery_total_voltage.

## Keywords ZH
battery_voltage, total_voltage, battery_total_voltage, Battery total voltage

## Keywords EN
battery_voltage, total_voltage, battery_total_voltage, Battery total voltage

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_voltage",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
battery_voltage

## Related Docs
usage_battery_voltage_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
