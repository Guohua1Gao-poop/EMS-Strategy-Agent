# 指标定义：battery_current / Metric definition: battery_current

- `doc_id`: `metric_battery_current`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `battery_current`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
battery_current 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
battery_current is a timeseries metric with default query_mode latest.

## 中文内容
battery_current 的含义是：Battery total current。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：total_current。别名包括：total_current, battery_total_current。

## English Content
battery_current means: Battery total current. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: total_current. Aliases: total_current, battery_total_current.

## Keywords ZH
battery_current, total_current, battery_total_current, Battery total current

## Keywords EN
battery_current, total_current, battery_total_current, Battery total current

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "battery_current",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
battery_current

## Related Docs
usage_battery_current_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
