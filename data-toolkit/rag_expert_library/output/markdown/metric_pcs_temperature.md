# 指标定义：pcs_temperature / Metric definition: pcs_temperature

- `doc_id`: `metric_pcs_temperature`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `pcs_temperature`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
pcs_temperature 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
pcs_temperature is a timeseries metric with default query_mode latest.

## 中文内容
pcs_temperature 的含义是：PCS temperature。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：pcs_temperature。别名包括：pcs_temp。

## English Content
pcs_temperature means: PCS temperature. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: pcs_temperature. Aliases: pcs_temp.

## Keywords ZH
pcs_temperature, pcs_temp, PCS temperature

## Keywords EN
pcs_temperature, pcs_temp, PCS temperature

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_temperature",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pcs_temperature

## Related Docs
usage_pcs_temperature_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
