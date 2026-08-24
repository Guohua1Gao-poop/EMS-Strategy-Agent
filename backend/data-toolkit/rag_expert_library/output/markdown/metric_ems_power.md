# 指标定义：ems_power / Metric definition: ems_power

- `doc_id`: `metric_ems_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `ems_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
ems_power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
ems_power is a timeseries metric with default query_mode latest.

## 中文内容
ems_power 的含义是：EMS total active power。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_total_active_power。别名包括：grid_total_active_power, ems_active_power。

## English Content
ems_power means: EMS total active power. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_total_active_power. Aliases: grid_total_active_power, ems_active_power.

## Keywords ZH
ems_power, grid_total_active_power, ems_active_power, EMS total active power

## Keywords EN
ems_power, grid_total_active_power, ems_active_power, EMS total active power

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "ems_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
ems_power

## Related Docs
usage_ems_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
