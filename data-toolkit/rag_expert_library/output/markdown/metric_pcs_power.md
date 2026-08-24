# 指标定义：pcs_power / Metric definition: pcs_power

- `doc_id`: `metric_pcs_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `pcs_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
pcs_power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
pcs_power is a timeseries metric with default query_mode latest.

## 中文内容
pcs_power 的含义是：PCS active power。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：pcs_grid_side_total_active_power, dc_side_output_power。别名包括：pcs_active_power, pcs_total_power。

## English Content
pcs_power means: PCS active power. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: pcs_grid_side_total_active_power, dc_side_output_power. Aliases: pcs_active_power, pcs_total_power.

## Keywords ZH
pcs_power, pcs_active_power, pcs_total_power, PCS active power

## Keywords EN
pcs_power, pcs_active_power, pcs_total_power, PCS active power

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "pcs_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
pcs_power

## Related Docs
usage_pcs_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
