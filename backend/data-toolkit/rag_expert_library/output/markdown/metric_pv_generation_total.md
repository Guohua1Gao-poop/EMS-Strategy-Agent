# 指标定义：pv_generation_total / Metric definition: pv_generation_total

- `doc_id`: `metric_pv_generation_total`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `pv_generation_total`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
pv_generation_total 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
pv_generation_total is a timeseries metric with default query_mode latest.

## 中文内容
pv_generation_total 的含义是：Total PV generation。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：pv_total_generation, pvcon_total_generation。别名包括：pv_total_generation, total_generation。

## English Content
pv_generation_total means: Total PV generation. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: pv_total_generation, pvcon_total_generation. Aliases: pv_total_generation, total_generation.

## Keywords ZH
pv_generation_total, pv_total_generation, total_generation, Total PV generation

## Keywords EN
pv_generation_total, pv_total_generation, total_generation, Total PV generation

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pv_generation_total",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pv_generation_total

## Related Docs
usage_pv_generation_total_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
