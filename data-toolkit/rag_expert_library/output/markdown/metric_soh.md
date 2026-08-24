# 指标定义：soh / Metric definition: soh

- `doc_id`: `metric_soh`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `soh`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
soh 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
soh is a timeseries metric with default query_mode latest.

## 中文内容
soh 的含义是：Battery state of health。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：soh。别名包括：SOH, battery_soh。

## English Content
soh means: Battery state of health. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: soh. Aliases: SOH, battery_soh.

## Keywords ZH
soh, SOH, battery_soh, Battery state of health

## Keywords EN
soh, SOH, battery_soh, Battery state of health

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "soh",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
soh

## Related Docs
usage_soh_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
