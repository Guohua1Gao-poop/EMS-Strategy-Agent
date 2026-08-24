# 指标定义：pv_generation_daily / Metric definition: pv_generation_daily

- `doc_id`: `metric_pv_generation_daily`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `pv_generation_daily`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
pv_generation_daily 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
pv_generation_daily is a timeseries metric with default query_mode latest.

## 中文内容
pv_generation_daily 的含义是：Daily PV generation。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：pv_daily_generation, pvcon_daily_generation。别名包括：pv_daily_generation, daily_generation。

## English Content
pv_generation_daily means: Daily PV generation. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: pv_daily_generation, pvcon_daily_generation. Aliases: pv_daily_generation, daily_generation.

## Keywords ZH
pv_generation_daily, pv_daily_generation, daily_generation, Daily PV generation

## Keywords EN
pv_generation_daily, pv_daily_generation, daily_generation, Daily PV generation

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_generation_daily",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pv_generation_daily

## Related Docs
usage_pv_generation_daily_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
