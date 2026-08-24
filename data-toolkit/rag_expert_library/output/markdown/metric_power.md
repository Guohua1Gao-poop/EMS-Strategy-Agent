# 指标定义：power / Metric definition: power

- `doc_id`: `metric_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `high`

## 中文摘要
power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
power is a timeseries metric with default query_mode latest.

## 中文内容
power 的含义是：Preferred power metric。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_total_active_power, total_power, battery_total_power, pcs_grid_side_total_active_power。别名包括：active_power, 总功率。

## English Content
power means: Preferred power metric. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_total_active_power, total_power, battery_total_power, pcs_grid_side_total_active_power. Aliases: active_power, 总功率.

## Keywords ZH
power, active_power, 总功率, Preferred power metric

## Keywords EN
power, active_power, 总功率, Preferred power metric

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
power

## Related Docs
usage_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
