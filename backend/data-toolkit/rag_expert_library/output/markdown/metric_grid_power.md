# 指标定义：grid_power / Metric definition: grid_power

- `doc_id`: `metric_grid_power`
- `doc_type`: `metric_definition`
- `tool`: `get_data`
- `metric`: `grid_power`
- `query_mode`: `latest`
- `category`: `timeseries`
- `priority`: `medium`

## 中文摘要
grid_power 是一个 timeseries 类 metric，默认查询模式为 latest。

## English Summary
grid_power is a timeseries metric with default query_mode latest.

## 中文内容
grid_power 的含义是：Grid-side active power。默认从 tdengine_http / ems_cloud 中定位表与字段。候选字段按优先级依次尝试：grid_side_total_active_power, pcs_grid_side_total_active_power。别名包括：grid_active_power, grid_side_power。

## English Content
grid_power means: Grid-side active power. By default it resolves tables and fields from tdengine_http / ems_cloud.Candidate fields are tried in priority order: grid_side_total_active_power, pcs_grid_side_total_active_power. Aliases: grid_active_power, grid_side_power.

## Keywords ZH
grid_power, grid_active_power, grid_side_power, Grid-side active power

## Keywords EN
grid_power, grid_active_power, grid_side_power, Grid-side active power

## Example Request
```json
{
  "tool": "get_data",
  "args": {
    "metric": "grid_power",
    "query_mode": "latest"
  }
}
```

## Example Response
```json
null
```

## Related Metrics
grid_power

## Related Docs
usage_grid_power_latest

## Source Files
metric_catalog.json, DATA_METRIC_GUIDE.md, METRIC_CATALOG_CN.md
