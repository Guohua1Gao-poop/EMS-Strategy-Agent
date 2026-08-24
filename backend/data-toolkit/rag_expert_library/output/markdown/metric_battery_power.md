# 指标定义：battery_power / Metric definition: battery_power

- `doc_id`: `metric_battery_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `battery_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
battery_power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
battery_power is a timeseries metric with default query_mode latest.

## 中文内容
battery_power 的含义是：Battery power。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：battery_total_power, total_power。别名包括：battery_total_power, battery_active_power。

## English Content
battery_power means: Battery power. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: battery_total_power, total_power. Aliases: battery_total_power, battery_active_power.

## Keywords ZH
battery_power, battery_total_power, battery_active_power, Battery power

## Keywords EN
battery_power, battery_total_power, battery_active_power, Battery power

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
battery_power

## Related Docs
usage_battery_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
