# 指标定义：soc / Metric definition: soc

- `doc_id`: `metric_soc`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `soc`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `high`

## 中文摘要
soc 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
soc is a timeseries metric with default query_mode latest.

## 中文内容
soc 的含义是：Battery state of charge。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：soc, real_soc, soc_display。别名包括：SOC, battery_soc, state_of_charge。

## English Content
soc means: Battery state of charge. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: soc, real_soc, soc_display. Aliases: SOC, battery_soc, state_of_charge.

## Keywords ZH
soc, SOC, battery_soc, state_of_charge, Battery state of charge

## Keywords EN
soc, SOC, battery_soc, state_of_charge, Battery state of charge

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "soc",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
soc

## Related Docs
usage_soc_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
