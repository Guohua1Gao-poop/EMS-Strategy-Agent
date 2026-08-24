# 指标定义：pv_power / Metric definition: pv_power

- `doc_id`: `metric_pv_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `pv_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
pv_power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
pv_power is a timeseries metric with default query_mode latest.

## 中文内容
pv_power 的含义是：PV total power。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：pv_total_power, active_power。别名包括：pv_total_power, 光伏功率。

## English Content
pv_power means: PV total power. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: pv_total_power, active_power. Aliases: pv_total_power, 光伏功率.

## Keywords ZH
pv_power, pv_total_power, 光伏功率, PV total power

## Keywords EN
pv_power, pv_total_power, 光伏功率, PV total power

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pv_power

## Related Docs
usage_pv_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
